"""Registration Service (application layer).
Collects the data, asks the rules engine, and writes ONLY if the decision is ACCEPTED.
Every request runs in one transaction (BEGIN IMMEDIATE), so it is all-or-nothing."""
from dataclasses import dataclass, field
from datetime import datetime

from . import db, rules


@dataclass
class Result:
    decision: rules.Decision
    seats_before: int
    seats_after: int
    enrollments_before: int
    enrollments_after: int
    promoted: list = field(default_factory=list)      # CR-01: [(student_id, "PROMOTED"/"SKIPPED", note)]


def _context(con, student_id, section_id, policy):
    sec = db.get_section(con, section_id)
    course = sec["course_code"]
    return {
        "course_code": course,
        "prerequisites": db.get_prerequisites(con, course),
        "credits": db.credits_of(con, course, policy["default_credit_hours"]),
        "completed": db.get_completed(con, student_id),
        "enrolled": db.enrolled_sections(con, student_id, policy["default_credit_hours"]),
        "slots": db.get_slots(con, section_id),
        "seats_taken": db.seats_taken(con, section_id),
        "capacity": sec["capacity"],
    }


def _time(at, policy):
    """Week 7 fix D-08: a time given with --at must be a real date and time.
    It is stored in one format (YYYY-MM-DDTHH:MM) so the window comparison is always correct."""
    if at is None:
        return policy["simulated_now"]
    try:
        return datetime.fromisoformat(at).strftime("%Y-%m-%dT%H:%M")
    except (ValueError, TypeError):
        raise ValueError(f"invalid timestamp {at!r} (use YYYY-MM-DDTHH:MM)") from None


def _check_ids(con, student_id, section_id):
    if db.get_student(con, student_id) is None:
        raise ValueError(f"unknown student {student_id}")
    if db.get_section(con, section_id) is None:
        raise ValueError(f"unknown section {section_id}")


def register(con, student_id, section_id, at=None):
    _check_ids(con, student_id, section_id)
    con.execute("BEGIN IMMEDIATE")                     # take the write lock first
    try:
        policy = db.get_policy(con)
        at = _time(at, policy)
        before, e_before = db.seats_taken(con, section_id), db.count_enrollments(con)
        decision = rules.validate_registration(_context(con, student_id, section_id, policy), policy, at)
        if decision.accepted:
            con.execute("INSERT INTO enrollment (student_id, section_id, status, created_at) "
                        "VALUES (?,?,'ENROLLED',?)", (student_id, section_id, at))
            con.execute("COMMIT")
        else:
            con.execute("ROLLBACK")                    # nothing changes
    except Exception:
        con.execute("ROLLBACK")
        raise
    return Result(decision, before, db.seats_taken(con, section_id), e_before, db.count_enrollments(con))


def drop(con, student_id, section_id, at=None):
    _check_ids(con, student_id, section_id)
    con.execute("BEGIN IMMEDIATE")
    try:
        policy = db.get_policy(con)
        at = _time(at, policy)
        before, e_before = db.seats_taken(con, section_id), db.count_enrollments(con)
        enrolled_ids = {e["section_id"] for e in db.enrolled_sections(con, student_id, 3)}
        decision = rules.validate_drop(at, policy, enrolled_ids, section_id)
        if decision.accepted:
            con.execute("UPDATE enrollment SET status = 'DROPPED', dropped_at = ? "
                        "WHERE student_id = ? AND section_id = ? AND status = 'ENROLLED'",
                        (at, student_id, section_id))
            promoted = _promote(con, section_id, at, policy)  # CR-01: same transaction as the drop
            con.execute("COMMIT")
        else:
            promoted = []
            con.execute("ROLLBACK")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return Result(decision, before, db.seats_taken(con, section_id), e_before, db.count_enrollments(con), promoted)


def view_enrollment(con, student_id):
    policy = db.get_policy(con)
    return db.enrolled_sections(con, student_id, policy["default_credit_hours"])


def add_section(con, section_id, course_code, capacity, slots):
    if db.get_course(con, course_code) is None:
        raise ValueError(f"unknown course {course_code}")
    if db.get_section(con, section_id) is not None:
        raise ValueError(f"section {section_id} already exists")
    check = rules.validate_section(capacity, slots)            # Week 7 fix D-06, D-07
    if not check.accepted:
        raise ValueError("invalid section: " + "; ".join(str(r) for r in check.reasons))
    policy = db.get_policy(con)
    con.execute("BEGIN IMMEDIATE")
    try:
        db.add_section(con, section_id, course_code, policy["term_id"], capacity, slots)
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")                                 # never leave a transaction open
        raise


def set_policy(con, max_credits=None, waitlist_enabled=None):
    if max_credits is not None and max_credits < 0:
        raise ValueError(f"invalid max_credits {max_credits} (use 0 or more)")
    con.execute("BEGIN IMMEDIATE")
    try:
        if max_credits is not None:
            con.execute("UPDATE policy SET max_credits = ?", (max_credits,))
        if waitlist_enabled is not None:                   # CR-01 feature flag (SIM-09)
            con.execute("UPDATE policy SET waitlist_enabled = ?", (int(waitlist_enabled),))
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return db.get_policy(con)


# =====================================================================
# CR-01 (Week 6): waitlist for full sections
# =====================================================================
@dataclass
class WaitResult:
    decision: rules.Decision
    position: int            # position in the queue after the request (0 = not in queue)
    queue_before: int
    queue_after: int


def _position(con, section_id, student_id):
    for i, e in enumerate(db.waiting_queue(con, section_id), start=1):
        if e["student_id"] == student_id:
            return i
    return 0


def _promote(con, section_id, at, policy):
    """Called INSIDE an open transaction. Gives free seats to waiting students, first come first served.
    Each student is checked again with ALL Week 5 rules, because things may have changed since joining.
    A student who is not eligible any more is SKIPPED (with the reasons) and the next one is tried."""
    if not policy["waitlist_enabled"] or rules.check_window(at, policy["reg_open"], policy["reg_close"]):
        return []                                        # flag off, or outside the window: nobody moves
    out = []
    capacity = db.get_section(con, section_id)["capacity"]
    for entry in db.waiting_queue(con, section_id):
        if db.seats_taken(con, section_id) >= capacity:
            break
        sid = entry["student_id"]
        d = rules.validate_registration(_context(con, sid, section_id, policy), policy, at)
        if d.accepted:
            con.execute("INSERT INTO enrollment (student_id, section_id, status, created_at) "
                        "VALUES (?,?,'ENROLLED',?)", (sid, section_id, at))
            db.close_entry(con, entry["entry_id"], "PROMOTED", at)
            out.append((sid, "PROMOTED", ""))
        else:
            note = ", ".join(str(r) for r in d.reasons)
            db.close_entry(con, entry["entry_id"], "SKIPPED", at, note)
            out.append((sid, "SKIPPED", note))
    return out


def join_waitlist(con, student_id, section_id, at=None):
    _check_ids(con, student_id, section_id)
    con.execute("BEGIN IMMEDIATE")
    try:
        policy = db.get_policy(con)
        at = _time(at, policy)
        q_before = len(db.waiting_queue(con, section_id))
        ctx = _context(con, student_id, section_id, policy)
        decision = rules.validate_waitlist_join(ctx, policy, at,
                                                db.waiting_for_course(con, student_id, ctx["course_code"]), q_before)
        if decision.accepted:
            con.execute("INSERT INTO waitlist_entry (student_id, section_id, joined_at, status) "
                        "VALUES (?,?,?,'WAITING')", (student_id, section_id, at))
            con.execute("COMMIT")
        else:
            con.execute("ROLLBACK")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return WaitResult(decision, _position(con, section_id, student_id), q_before, len(db.waiting_queue(con, section_id)))


def leave_waitlist(con, student_id, section_id, at=None):
    _check_ids(con, student_id, section_id)
    con.execute("BEGIN IMMEDIATE")
    try:
        policy = db.get_policy(con)
        at = _time(at, policy)
        q_before = len(db.waiting_queue(con, section_id))
        entry = next((e for e in db.waiting_queue(con, section_id) if e["student_id"] == student_id), None)
        decision = rules.validate_waitlist_leave(at, policy, entry is not None, section_id)
        if decision.accepted:
            db.close_entry(con, entry["entry_id"], "LEFT", at)
            con.execute("COMMIT")
        else:
            con.execute("ROLLBACK")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return WaitResult(decision, 0, q_before, len(db.waiting_queue(con, section_id)))


def view_waitlist(con, section_id):
    return db.waiting_queue(con, section_id)


def set_capacity(con, section_id, new_capacity, at=None):
    """Admin changes the capacity. More seats -> waiting students are promoted in the same transaction."""
    if db.get_section(con, section_id) is None:
        raise ValueError(f"unknown section {section_id}")
    con.execute("BEGIN IMMEDIATE")
    try:
        policy = db.get_policy(con)
        at = _time(at, policy)
        before, e_before = db.seats_taken(con, section_id), db.count_enrollments(con)
        decision = rules.validate_capacity_change(new_capacity, before)
        promoted = []
        if decision.accepted:
            con.execute("UPDATE section SET capacity = ? WHERE section_id = ?", (new_capacity, section_id))
            promoted = _promote(con, section_id, at, policy)
            con.execute("COMMIT")
        else:
            con.execute("ROLLBACK")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return Result(decision, before, db.seats_taken(con, section_id), e_before, db.count_enrollments(con), promoted)
