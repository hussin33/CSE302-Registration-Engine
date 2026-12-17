"""Rules Engine (domain layer).

Pure functions only: no database, no printing, no clock.
Every check returns a list of Reason objects. An empty list means the check passed.
"""
from dataclasses import dataclass, field

GRADE_ORDER = ["A", "B", "C", "D", "F"]
NOT_COMPLETED = {"W", "I"}          # withdrawn / incomplete


@dataclass(frozen=True)
class Reason:
    code: str
    detail: str = ""

    def __str__(self):
        return f"{self.code}: {self.detail}" if self.detail else self.code


@dataclass
class Decision:
    status: str                       # "ACCEPTED" or "REJECTED"
    reasons: list = field(default_factory=list)

    @property
    def accepted(self):
        return self.status == "ACCEPTED"

    def codes(self):
        return [r.code for r in self.reasons]


# ---------- helpers ----------
def is_passing(grade, passing_grade):
    if grade in NOT_COMPLETED or grade not in GRADE_ORDER:
        return False
    return GRADE_ORDER.index(grade) <= GRADE_ORDER.index(passing_grade)


def passed_courses(completed, passing_grade):
    return {c["course_code"] for c in completed if is_passing(c["grade"], passing_grade)}


def failed_courses(completed, passing_grade):
    """Courses with a real failing grade. W and I are not completed, so they are not here (SIM-02)."""
    return {c["course_code"] for c in completed
            if c["grade"] in GRADE_ORDER and not is_passing(c["grade"], passing_grade)}


def to_minutes(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def slots_overlap(a, b):
    """Half-open intervals [start, end): 09:00-10:30 and 10:30-12:00 do NOT overlap."""
    if a["day"] != b["day"]:
        return False
    return to_minutes(a["start"]) < to_minutes(b["end"]) and to_minutes(b["start"]) < to_minutes(a["end"])


# ---------- individual checks ----------
def check_window(timestamp, reg_open, reg_close):
    """Window is inclusive at both ends (SIM-03)."""
    if timestamp < reg_open or timestamp > reg_close:
        return [Reason("OUT_OF_PERIOD", f"window is {reg_open} to {reg_close}")]
    return []


def check_already(course_code, completed, enrolled_courses, policy):
    reasons = []
    if course_code in passed_courses(completed, policy["passing_grade"]) and not policy["allow_repeat_passed"]:
        reasons.append(Reason("ALREADY_PASSED", course_code))
    if (course_code in failed_courses(completed, policy["passing_grade"])
            and not policy.get("allow_repeat_failed", True)):
        reasons.append(Reason("ALREADY_FAILED", course_code))
    if course_code in enrolled_courses:
        reasons.append(Reason("ALREADY_REGISTERED", course_code))
    return reasons


def check_prerequisites(course_code, prerequisites, completed, passing_grade):
    passed = passed_courses(completed, passing_grade)
    return [Reason("MISSING_PREREQUISITE", p) for p in prerequisites if p not in passed]


def check_credit_load(current_credits, course_credits, max_credits):
    if current_credits + course_credits > max_credits:
        return [Reason("CREDIT_LIMIT", f"{current_credits} + {course_credits} > {max_credits}")]
    return []


def check_time_conflict(new_slots, enrolled, course_code=None):
    """A section of the same course is skipped: that case is ALREADY_REGISTERED."""
    reasons = []
    for e in enrolled:
        if e["course_code"] == course_code:
            continue
        for s in new_slots:
            if any(slots_overlap(s, o) for o in e["slots"]):
                reasons.append(Reason("TIME_CONFLICT", f"with {e['section_id']}"))
                break
    return reasons


def check_capacity(seats_taken, capacity):
    if seats_taken >= capacity:
        return [Reason("SECTION_FULL", f"{seats_taken}/{capacity} seats taken")]
    return []


# ---------- full validation ----------
def validate_registration(ctx, policy, timestamp):
    """ctx = dict built by the service (student data + section data).
    All six checks always run and all reasons are returned."""
    enrolled = ctx["enrolled"]
    reasons = []
    reasons += check_window(timestamp, policy["reg_open"], policy["reg_close"])                        # 1
    reasons += check_already(ctx["course_code"], ctx["completed"],
                             {e["course_code"] for e in enrolled}, policy)                             # 2
    reasons += check_prerequisites(ctx["course_code"], ctx["prerequisites"],
                                   ctx["completed"], policy["passing_grade"])                          # 3
    reasons += check_credit_load(sum(e["credits"] for e in enrolled), ctx["credits"],
                                 policy["max_credits"])                                                # 4
    reasons += check_time_conflict(ctx["slots"], enrolled, ctx["course_code"])                                           # 5
    reasons += check_capacity(ctx["seats_taken"], ctx["capacity"])                                     # 6
    return Decision("ACCEPTED" if not reasons else "REJECTED", reasons)


def validate_drop(timestamp, policy, enrolled_section_ids, section_id):
    reasons = check_window(timestamp, policy["reg_open"], policy["reg_close"])
    if section_id not in enrolled_section_ids:
        reasons.append(Reason("NOT_ENROLLED", section_id))
    return Decision("ACCEPTED" if not reasons else "REJECTED", reasons)


# ---------- Week 7 fix D-06 / D-07: section data must be valid ----------
DAYS = ("Sat", "Sun", "Mon", "Tue", "Wed", "Thu", "Fri")


def _valid_time(hhmm):
    try:
        h, m = hhmm.split(":")
        return len(h) == 2 and len(m) == 2 and 0 <= int(h) <= 23 and 0 <= int(m) <= 59
    except (ValueError, AttributeError):
        return False


def validate_section(capacity, slots):
    """Checks the data of a new section before it is saved (admin, FR-12)."""
    reasons = []
    if not isinstance(capacity, int) or capacity < 1:
        reasons.append(Reason("INVALID_CAPACITY", f"{capacity} (must be 1 or more)"))
    for s in slots:
        label = f"{s.get('day')} {s.get('start')}-{s.get('end')}"
        if s.get("day") not in DAYS:
            reasons.append(Reason("INVALID_SLOT", f"{label}: unknown day"))
        elif not (_valid_time(s.get("start")) and _valid_time(s.get("end"))):
            reasons.append(Reason("INVALID_SLOT", f"{label}: time must be HH:MM, 00:00-23:59"))
        elif to_minutes(s["end"]) <= to_minutes(s["start"]):
            reasons.append(Reason("INVALID_SLOT", f"{label}: end must be after start"))
    return Decision("ACCEPTED" if not reasons else "REJECTED", reasons)


# ---------- CR-01: waitlist rules (Week 6) ----------
def validate_waitlist_join(ctx, policy, timestamp, waiting_section, queue_length):
    """A student may join the waitlist only if the ONLY problem is SECTION_FULL.
    waiting_section = section this student already waits for in the same course (or None)."""
    reasons = []
    if not policy.get("waitlist_enabled"):
        return Decision("REJECTED", [Reason("WAITLIST_DISABLED")])
    base = validate_registration(ctx, policy, timestamp)
    other = [r for r in base.reasons if r.code != "SECTION_FULL"]
    reasons += other                                     # must be eligible apart from the seat
    if base.accepted:
        reasons.append(Reason("SEAT_AVAILABLE", "register directly"))
    if waiting_section is not None:
        reasons.append(Reason("ALREADY_WAITLISTED", waiting_section))
    if queue_length >= policy.get("waitlist_max", 5):
        reasons.append(Reason("WAITLIST_FULL", f"{queue_length}/{policy.get('waitlist_max', 5)}"))
    return Decision("ACCEPTED" if not reasons else "REJECTED", reasons)


def validate_waitlist_leave(timestamp, policy, is_waiting, section_id):
    reasons = check_window(timestamp, policy["reg_open"], policy["reg_close"])
    if not is_waiting:
        reasons.append(Reason("NOT_WAITLISTED", section_id))
    return Decision("ACCEPTED" if not reasons else "REJECTED", reasons)


def validate_capacity_change(new_capacity, seats_taken):
    if new_capacity < seats_taken:
        return Decision("REJECTED", [Reason("CAPACITY_BELOW_ENROLLED", f"{new_capacity} < {seats_taken} enrolled")])
    return Decision("ACCEPTED", [])
