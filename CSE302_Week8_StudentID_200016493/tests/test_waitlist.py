"""Week 6 – CR-01 waitlist tests. Each test name starts with the acceptance criterion it checks.
CSE302-2 has capacity 1 in the seed data, so it is full after one registration."""
from regsys import db, rules, seed, service


def fill(con):
    """S-002 takes the only seat of CSE302-2."""
    assert service.register(con, "S-002", "CSE302-2").decision.accepted


def add_student(con, sid, completed=(("COMP 101", "B"), ("CSE 308", "B"))):
    con.execute("BEGIN")
    con.execute("INSERT INTO student VALUES (?,?,?)", (sid, sid + " (fictional)", 3))
    for code, g in completed:
        con.execute("INSERT INTO completed_course VALUES (?,?,?,?)", (sid, code, "F26", g))
    con.execute("COMMIT")


# ---------------- positive tests ----------------
def test_ac1_join_when_full_and_eligible(con):
    fill(con)
    r = service.join_waitlist(con, "S-005", "CSE302-2")
    assert r.decision.accepted and r.position == 1
    assert (r.queue_before, r.queue_after) == (0, 1)


def test_ac4_drop_promotes_first_waiting_student(con):
    fill(con)
    service.join_waitlist(con, "S-005", "CSE302-2")
    r = service.drop(con, "S-002", "CSE302-2")
    assert r.promoted == [("S-005", "PROMOTED", "")]
    assert [e["section_id"] for e in service.view_enrollment(con, "S-005")] == ["CSE302-2"]
    assert service.view_waitlist(con, "CSE302-2") == []
    assert r.seats_after == 1                                   # seat given at once, never left empty


def test_ac4_fifo_order(con):
    fill(con)
    add_student(con, "S-007")
    service.join_waitlist(con, "S-005", "CSE302-2", at="2027-02-03T10:00")
    service.join_waitlist(con, "S-007", "CSE302-2", at="2027-02-03T10:05")
    assert [e["student_id"] for e in service.view_waitlist(con, "CSE302-2")] == ["S-005", "S-007"]
    r = service.drop(con, "S-002", "CSE302-2")
    assert [p[0] for p in r.promoted] == ["S-005"]
    assert [e["student_id"] for e in service.view_waitlist(con, "CSE302-2")] == ["S-007"]


def test_ac5_promotion_rechecks_rules_and_skips(con):
    fill(con)
    add_student(con, "S-007")
    service.join_waitlist(con, "S-005", "CSE302-2", at="2027-02-03T10:00")
    service.join_waitlist(con, "S-007", "CSE302-2", at="2027-02-03T10:05")
    service.set_policy(con, max_credits=3)
    service.register(con, "S-005", "CSE401-1")                  # S-005 now has 3 credits = limit
    r = service.drop(con, "S-002", "CSE302-2")
    assert r.promoted[0][0:2] == ("S-005", "SKIPPED") and "CREDIT_LIMIT" in r.promoted[0][2]
    assert r.promoted[1] == ("S-007", "PROMOTED", "")


def test_ac6_leave_waitlist(con):
    fill(con)
    service.join_waitlist(con, "S-005", "CSE302-2")
    r = service.leave_waitlist(con, "S-005", "CSE302-2")
    assert r.decision.accepted and r.queue_after == 0
    d = service.drop(con, "S-002", "CSE302-2")
    assert d.promoted == []                                     # nobody is promoted


def test_ac7_capacity_increase_promotes(con):
    fill(con)
    add_student(con, "S-007")
    service.join_waitlist(con, "S-005", "CSE302-2")
    service.join_waitlist(con, "S-007", "CSE302-2")
    r = service.set_capacity(con, "CSE302-2", 3)
    assert [p[0] for p in r.promoted] == ["S-005", "S-007"]
    assert r.seats_after == 3


def test_ac9_view_waitlist_positions(con):
    fill(con)
    service.join_waitlist(con, "S-005", "CSE302-2")
    assert [e["student_id"] for e in service.view_waitlist(con, "CSE302-2")] == ["S-005"]


# ---------------- negative tests ----------------
def test_ac2_cannot_join_when_seat_available(con):
    r = service.join_waitlist(con, "S-005", "CSE302-2")
    assert r.decision.codes() == ["SEAT_AVAILABLE"]


def test_ac2_not_eligible_cannot_join(con):
    fill(con)
    r = service.join_waitlist(con, "S-001", "CSE302-2")          # missing CSE 308
    assert r.decision.codes() == ["MISSING_PREREQUISITE"]
    assert r.queue_after == 0


def test_ac2_time_conflict_cannot_join(con):
    fill(con)
    add_student(con, "S-007")
    service.add_section(con, "CSE401-3", "CSE 401", 30, [{"day": "Wed", "start": "14:00", "end": "15:00"}])
    service.register(con, "S-007", "CSE401-3")                   # clashes with CSE302-2 (Wed 13:00-14:30)
    assert service.join_waitlist(con, "S-007", "CSE302-2").decision.codes() == ["TIME_CONFLICT"]


def test_ac3_duplicate_entry(con):
    fill(con)
    service.join_waitlist(con, "S-005", "CSE302-2")
    r = service.join_waitlist(con, "S-005", "CSE302-2")
    assert r.decision.codes() == ["ALREADY_WAITLISTED"] and r.queue_after == 1


def test_ac3_one_waitlist_per_course(con):
    fill(con)
    service.join_waitlist(con, "S-005", "CSE302-2")
    service.set_capacity(con, "CSE302-1", 0)                     # make the other section full too
    assert "ALREADY_WAITLISTED" in service.join_waitlist(con, "S-005", "CSE302-1").decision.codes()


def test_ac3_already_enrolled_in_course(con):
    fill(con)
    assert "ALREADY_REGISTERED" in service.join_waitlist(con, "S-002", "CSE302-2").decision.codes()


def test_ac8_waitlist_full(con):
    fill(con)
    for i in range(7, 12):                                       # 5 students = waitlist_max
        add_student(con, f"S-0{i:02d}")
        assert service.join_waitlist(con, f"S-0{i:02d}", "CSE302-2").decision.accepted
    assert service.join_waitlist(con, "S-005", "CSE302-2").decision.codes() == ["WAITLIST_FULL"]


def test_ac8_outside_window(con):
    fill(con)
    r = service.join_waitlist(con, "S-005", "CSE302-2", at="2027-02-14T17:01")
    assert "OUT_OF_PERIOD" in r.decision.codes()


def test_ac6_leave_when_not_waiting(con):
    assert service.leave_waitlist(con, "S-005", "CSE302-2").decision.codes() == ["NOT_WAITLISTED"]


def test_ac7_capacity_below_enrolled_rejected(con):
    fill(con)
    service.register(con, "S-005", "CSE302-1")
    r = service.set_capacity(con, "CSE302-1", 0)
    assert r.decision.codes() == ["CAPACITY_BELOW_ENROLLED"]
    assert db.get_section(con, "CSE302-1")["capacity"] == 30


def test_ac10_flag_off_gives_week5_behaviour(con):
    fill(con)
    service.join_waitlist(con, "S-005", "CSE302-2")
    service.set_policy(con, waitlist_enabled=False)
    assert service.join_waitlist(con, "S-001", "CSE302-2").decision.codes() == ["WAITLIST_DISABLED"]
    r = service.drop(con, "S-002", "CSE302-2")
    assert r.promoted == [] and r.seats_after == 0               # seat simply becomes free (Week 5)


# ---------------- atomicity ----------------
def test_rejected_join_changes_nothing(con):
    fill(con)
    e_before = db.count_enrollments(con)
    service.join_waitlist(con, "S-001", "CSE302-2")
    assert db.count_enrollments(con) == e_before
    assert con.execute("SELECT COUNT(*) FROM waitlist_entry").fetchone()[0] == 0


def test_drop_and_promotion_are_one_transaction(con):
    fill(con)
    service.join_waitlist(con, "S-005", "CSE302-2")
    r = service.drop(con, "S-002", "CSE302-2")
    assert r.enrollments_before == r.enrollments_after == 1      # one out, one in
    assert db.seats_taken(con, "CSE302-2") <= db.get_section(con, "CSE302-2")["capacity"]


# ---------------- pure rule + migration ----------------
def test_rule_only_section_full_is_allowed():
    policy = {"reg_open": "2027-02-01T09:00", "reg_close": "2027-02-14T17:00", "passing_grade": "D",
              "allow_repeat_passed": False, "max_credits": 18, "waitlist_enabled": True, "waitlist_max": 5}
    ctx = {"course_code": "CSE 302", "prerequisites": [], "credits": 3, "completed": [], "enrolled": [],
           "slots": [], "seats_taken": 1, "capacity": 1}
    assert rules.validate_waitlist_join(ctx, policy, "2027-02-03T10:00", None, 0).accepted
    ctx["prerequisites"] = ["CSE 308"]
    assert rules.validate_waitlist_join(ctx, policy, "2027-02-03T10:00", None, 0).codes() == ["MISSING_PREREQUISITE"]


def test_migration_keeps_week5_data(tmp_path):
    """A Week 5 database (no waitlist table) is upgraded without losing rows."""
    path = str(tmp_path / "old.db")
    con = db.connect(path)
    db.create_schema(con)                                         # schema v1 only
    con.execute("BEGIN")
    seed.load_courses(con)
    seed.load_students(con)
    con.execute("INSERT INTO term VALUES ('S27','t','2027-02-01T09:00','2027-02-14T17:00')")
    con.execute("INSERT INTO policy (term_id, max_credits, passing_grade) VALUES ('S27', 18, 'D')")
    con.execute("COMMIT")
    db.migrate(con)
    db.migrate(con)                                               # running twice is safe
    assert con.execute("SELECT COUNT(*) FROM course").fetchone()[0] == 20
    assert db.get_policy(con)["waitlist_enabled"] is False        # old database keeps Week 5 behaviour
    con.execute("SELECT * FROM waitlist_entry")                   # table exists
