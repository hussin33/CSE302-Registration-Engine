"""Integration tests: service + database (Week 4 and Week 5 behaviour).
These are the REGRESSION tests for Week 6: they must still pass after the change."""
from regsys import db, service


def test_seed_loads_without_errors(con):
    assert db.get_course(con, "CSE 302") is not None
    assert db.get_prerequisites(con, "CSE 302") == ["CSE 308"]


# --- prerequisites
def test_missing_prerequisite_rejected(con):
    r = service.register(con, "S-001", "CSE302-1")
    assert r.decision.codes() == ["MISSING_PREREQUISITE"]


def test_prerequisite_passed_accepted(con):
    assert service.register(con, "S-002", "CSE302-1").decision.accepted


def test_failed_prerequisite_rejected(con):
    assert service.register(con, "S-003", "CSE302-1").decision.codes() == ["MISSING_PREREQUISITE"]


# --- credit load
def test_credit_limit_boundary(con):
    service.set_policy(con, max_credits=3)
    assert service.register(con, "S-002", "CSE302-1").decision.accepted          # 3 = 3
    r = service.register(con, "S-002", "CSE401-2")                               # 6 > 3
    assert r.decision.codes() == ["CREDIT_LIMIT"]


# --- time conflicts
def test_time_conflict_rejected(con):
    service.register(con, "S-002", "CSE302-1")                                   # Tue 09:00-10:30
    assert service.register(con, "S-002", "CSE401-1").decision.codes() == ["TIME_CONFLICT"]


def test_adjacent_time_accepted(con):
    service.register(con, "S-002", "CSE302-1")
    assert service.register(con, "S-002", "CSE401-2").decision.accepted          # starts 10:30


# --- capacity
def test_last_seat_then_full(con):
    assert service.register(con, "S-002", "CSE302-2").decision.accepted          # capacity 1
    r = service.register(con, "S-005", "CSE302-2")
    assert r.decision.codes() == ["SECTION_FULL"]


def test_drop_frees_the_seat(con):
    service.register(con, "S-002", "CSE302-2")
    service.drop(con, "S-002", "CSE302-2")
    assert service.register(con, "S-005", "CSE302-2").decision.accepted


# --- rejection atomicity
def test_rejected_request_changes_nothing(con):
    before = db.count_enrollments(con)
    r = service.register(con, "S-001", "CSE302-1")
    assert not r.decision.accepted
    assert r.seats_before == r.seats_after == 0
    assert db.count_enrollments(con) == before


def test_rejected_full_request_keeps_seats(con):
    service.register(con, "S-002", "CSE302-2")
    r = service.register(con, "S-005", "CSE302-2")
    assert r.seats_before == r.seats_after == 1
    assert r.enrollments_before == r.enrollments_after


# --- window
def test_window_close_inclusive(con):
    assert service.register(con, "S-002", "CSE302-1", at="2027-02-14T17:00").decision.accepted


def test_window_after_close(con):
    assert service.register(con, "S-005", "CSE302-1", at="2027-02-14T17:01").decision.codes() == ["OUT_OF_PERIOD"]


# --- duplicates and drop
def test_duplicate_registration(con):
    service.register(con, "S-002", "CSE302-1")
    assert service.register(con, "S-002", "CSE302-1").decision.codes() == ["ALREADY_REGISTERED"]


def test_same_course_other_section(con):
    service.register(con, "S-002", "CSE302-1")
    assert "ALREADY_REGISTERED" in service.register(con, "S-002", "CSE302-2").decision.codes()


def test_drop_not_enrolled(con):
    assert service.drop(con, "S-002", "CSE302-1").decision.codes() == ["NOT_ENROLLED"]


def test_drop_outside_window(con):
    service.register(con, "S-002", "CSE302-1")
    assert "OUT_OF_PERIOD" in service.drop(con, "S-002", "CSE302-1", at="2027-02-15T09:00").decision.codes()


def test_withdrawn_course_can_be_repeated(con):
    assert service.register(con, "S-006", "COMP101-1").decision.accepted


def test_view_enrollment(con):
    service.register(con, "S-002", "CSE302-1")
    rows = service.view_enrollment(con, "S-002")
    assert [r["section_id"] for r in rows] == ["CSE302-1"] and rows[0]["credits"] == 3
