"""Unit tests for the pure rules engine (no database)."""
from regsys import rules

POLICY = {"reg_open": "2027-02-01T09:00", "reg_close": "2027-02-14T17:00", "passing_grade": "D",
          "allow_repeat_passed": False, "allow_repeat_failed": True, "max_credits": 18}
NOW = "2027-02-03T10:00"


def ctx(**kw):
    base = {"course_code": "CSE 302", "prerequisites": ["CSE 308"], "credits": 3,
            "completed": [{"course_code": "CSE 308", "grade": "C"}], "enrolled": [],
            "slots": [{"day": "Tue", "start": "09:00", "end": "10:30"}], "seats_taken": 0, "capacity": 30}
    base.update(kw)
    return base


# --- grades / prerequisites (Sprint 1)
def test_passing_grades():
    assert rules.is_passing("D", "D") and rules.is_passing("A", "D")
    assert not rules.is_passing("F", "D")


def test_w_and_i_are_not_completed():
    assert not rules.is_passing("W", "D") and not rules.is_passing("I", "D")


def test_prerequisite_passed():
    assert rules.check_prerequisites("CSE 302", ["CSE 308"], [{"course_code": "CSE 308", "grade": "C"}], "D") == []


def test_prerequisite_missing():
    r = rules.check_prerequisites("CSE 302", ["CSE 308"], [], "D")
    assert [x.code for x in r] == ["MISSING_PREREQUISITE"]


def test_failed_prerequisite_is_missing():
    r = rules.check_prerequisites("CSE 302", ["CSE 308"], [{"course_code": "CSE 308", "grade": "F"}], "D")
    assert r[0].code == "MISSING_PREREQUISITE"


# --- window (boundaries)
def test_window_open_and_close_are_inclusive():
    assert rules.check_window("2027-02-01T09:00", POLICY["reg_open"], POLICY["reg_close"]) == []
    assert rules.check_window("2027-02-14T17:00", POLICY["reg_open"], POLICY["reg_close"]) == []


def test_window_one_minute_outside():
    assert rules.check_window("2027-02-01T08:59", POLICY["reg_open"], POLICY["reg_close"])[0].code == "OUT_OF_PERIOD"
    assert rules.check_window("2027-02-14T17:01", POLICY["reg_open"], POLICY["reg_close"])[0].code == "OUT_OF_PERIOD"


# --- credit load (boundaries)
def test_credit_equal_to_limit_is_ok():
    assert rules.check_credit_load(15, 3, 18) == []


def test_credit_over_limit():
    assert rules.check_credit_load(16, 3, 18)[0].code == "CREDIT_LIMIT"


# --- time conflicts
def test_partial_overlap_is_conflict():
    a = {"day": "Tue", "start": "09:00", "end": "10:30"}
    assert rules.slots_overlap(a, {"day": "Tue", "start": "10:00", "end": "11:30"})


def test_one_minute_overlap_is_conflict():
    a = {"day": "Tue", "start": "09:00", "end": "10:30"}
    assert rules.slots_overlap(a, {"day": "Tue", "start": "10:29", "end": "11:00"})


def test_adjacent_slots_do_not_conflict():
    a = {"day": "Tue", "start": "09:00", "end": "10:30"}
    assert not rules.slots_overlap(a, {"day": "Tue", "start": "10:30", "end": "12:00"})


def test_different_days_do_not_conflict():
    assert not rules.slots_overlap({"day": "Tue", "start": "09:00", "end": "10:30"},
                                   {"day": "Wed", "start": "09:00", "end": "10:30"})


# --- capacity (boundaries)
def test_last_seat_is_free():
    assert rules.check_capacity(29, 30) == []


def test_full_section():
    assert rules.check_capacity(30, 30)[0].code == "SECTION_FULL"


# --- full validation
def test_valid_request_is_accepted():
    assert rules.validate_registration(ctx(), POLICY, NOW).status == "ACCEPTED"


def test_all_reasons_are_returned():
    d = rules.validate_registration(ctx(completed=[], seats_taken=30), POLICY, "2027-03-01T10:00")
    assert d.codes() == ["OUT_OF_PERIOD", "MISSING_PREREQUISITE", "SECTION_FULL"]


def test_already_passed():
    d = rules.validate_registration(ctx(completed=[{"course_code": "CSE 308", "grade": "C"},
                                                   {"course_code": "CSE 302", "grade": "B"}]), POLICY, NOW)
    assert "ALREADY_PASSED" in d.codes()


def test_drop_not_enrolled():
    assert rules.validate_drop(NOW, POLICY, set(), "CSE302-1").codes() == ["NOT_ENROLLED"]
