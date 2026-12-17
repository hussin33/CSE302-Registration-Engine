"""Week 7 – Verification & Validation test matrix.

Every test is one row of the matrix in docs/test_matrix.csv (same TC ID).
Unit = rules.py only (pure functions). Integration = service + SQLite with the seed data.
Acceptance = the real command-line program, run as a separate process (what a user does).
Each test calls record(TC, actual) so the matrix shows the ACTUAL result, not only PASS/FAIL."""
import os
import subprocess
import sys
import time

import pytest

from regsys import db, rules, seed, service

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

POLICY = {"reg_open": "2027-02-01T09:00", "reg_close": "2027-02-14T17:00", "max_credits": 18,
          "passing_grade": "D", "allow_repeat_passed": False, "waitlist_enabled": True, "waitlist_max": 5}
NOW = "2027-02-03T10:00"


def ctx(**kw):
    """A registration request that passes every rule. Each test changes only one thing."""
    c = {"course_code": "CSE 302", "prerequisites": ["CSE 308"], "credits": 3,
         "completed": [{"course_code": "CSE 308", "grade": "B"}], "enrolled": [],
         "slots": [{"day": "Tue", "start": "09:00", "end": "10:30"}], "seats_taken": 0, "capacity": 30}
    c.update(kw)
    return c


def enrolled(credits=3, day="Tue", start="10:30", end="12:00", course="CSE 401", sec="CSE401-2"):
    return {"section_id": sec, "course_code": course, "credits": credits,
            "slots": [{"day": day, "start": start, "end": end}]}


def show(d):
    return d.status if d.accepted else "REJECTED " + ", ".join(d.codes())


def snapshot(con):
    """Every row of every table. Used to prove that a failed request changed NOTHING."""
    tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' "
                                        "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    return {t: sorted(tuple(r) for r in con.execute(f"SELECT * FROM {t}")) for t in tables}


# =====================================================================
# UNIT TESTS (rule logic)
# =====================================================================
def test_tc01_credit_exactly_at_limit(record):
    d = rules.validate_registration(ctx(enrolled=[enrolled(credits=15)]), POLICY, NOW)
    record("TC-01", show(d) + " (15 + 3 = 18)")
    assert d.accepted


def test_tc02_credit_over_limit(record):
    d = rules.validate_registration(ctx(enrolled=[enrolled(credits=16)]), POLICY, NOW)
    record("TC-02", show(d) + " (16 + 3 = 19)")
    assert d.codes() == ["CREDIT_LIMIT"]


def test_tc03_last_seat(record):
    d = rules.validate_registration(ctx(seats_taken=29), POLICY, NOW)
    record("TC-03", show(d) + " (29/30 -> 30/30)")
    assert d.accepted


def test_tc04_section_full(record):
    d = rules.validate_registration(ctx(seats_taken=30), POLICY, NOW)
    record("TC-04", show(d))
    assert d.codes() == ["SECTION_FULL"]


def test_tc05_partial_overlap(record):
    d = rules.validate_registration(ctx(enrolled=[enrolled(start="10:00", end="11:30", sec="CSE401-1")]), POLICY, NOW)
    record("TC-05", show(d))
    assert d.codes() == ["TIME_CONFLICT"]


def test_tc06_adjacent_meetings(record):
    d = rules.validate_registration(ctx(enrolled=[enrolled(start="10:30", end="12:00")]), POLICY, NOW)
    record("TC-06", show(d) + " (10:30 end = 10:30 start)")
    assert d.accepted


def test_tc07_window_close_boundary(record):
    at_close = rules.validate_registration(ctx(), POLICY, "2027-02-14T17:00")
    after = rules.validate_registration(ctx(), POLICY, "2027-02-14T17:01")
    record("TC-07", f"17:00 {show(at_close)} / 17:01 {show(after)}")
    assert at_close.accepted and after.codes() == ["OUT_OF_PERIOD"]


def test_tc08_window_not_open_yet(record):
    d = rules.validate_registration(ctx(), POLICY, "2027-02-01T08:59")
    record("TC-08", show(d))
    assert d.codes() == ["OUT_OF_PERIOD"]


def test_tc09_duplicate_course(record):
    dup = enrolled(course="CSE 302", sec="CSE302-2", day="Wed", start="13:00", end="14:30")
    d = rules.validate_registration(ctx(enrolled=[dup]), POLICY, NOW)
    record("TC-09", show(d))
    assert d.codes() == ["ALREADY_REGISTERED"]


def test_tc10_passing_grade_boundary(record):
    out = {}
    for g in ("D", "F", "W"):
        out[g] = show(rules.validate_registration(ctx(completed=[{"course_code": "CSE 308", "grade": g}]), POLICY, NOW))
    record("TC-10", " / ".join(f"{g}: {v}" for g, v in out.items()))
    assert out == {"D": "ACCEPTED", "F": "REJECTED MISSING_PREREQUISITE", "W": "REJECTED MISSING_PREREQUISITE"}


def test_tc11_all_reasons_returned(record):
    d = rules.validate_registration(ctx(completed=[], seats_taken=30, enrolled=[enrolled(credits=16)]),
                                    POLICY, "2027-02-15T09:00")
    record("TC-11", show(d))
    assert d.codes() == ["OUT_OF_PERIOD", "MISSING_PREREQUISITE", "CREDIT_LIMIT", "SECTION_FULL"]


def test_tc12_invalid_section_data_rejected(record):
    bad = [{"day": "Sun", "start": "10:00", "end": "09:00"},      # ends before it starts
           {"day": "Funday", "start": "09:00", "end": "10:00"},   # no such day
           {"day": "Mon", "start": "25:00", "end": "26:00"}]      # no such hour
    if not hasattr(rules, "validate_section"):
        record("TC-12", "no section validation exists: the bad data is accepted as it is")
    d = rules.validate_section(-5, bad)
    record("TC-12", show(d))
    assert d.codes() == ["INVALID_CAPACITY", "INVALID_SLOT", "INVALID_SLOT", "INVALID_SLOT"]


# =====================================================================
# INTEGRATION TESTS (service + SQLite + seed data)
# =====================================================================
CHAINS = [  # TC, student, section, expected
    ("TC-13", "S-001", "CSE302-1", "REJECTED MISSING_PREREQUISITE"),   # no CSE 308
    ("TC-14", "S-002", "CSE302-1", "ACCEPTED"),                        # passed CSE 308 (C)
    ("TC-15", "S-002", "CSE503-1", "REJECTED MISSING_PREREQUISITE"),   # no CSE 405
    ("TC-16", "S-021", "CSE503-1", "ACCEPTED"),                        # passed CSE 405 (C)
    ("TC-17", "S-021", "CSE590-1", "REJECTED MISSING_PREREQUISITE"),   # no CSE 503
    ("TC-18", "S-022", "CSE590-1", "ACCEPTED"),                        # passed CSE 503 with D (lowest pass)
]


@pytest.mark.parametrize("tc,student,section,expected", CHAINS, ids=[c[0] for c in CHAINS])
def test_tc13_18_mandated_prerequisite_chains(con, record, tc, student, section, expected):
    before = snapshot(con)
    r = service.register(con, student, section)
    reasons = ", ".join(str(x) for x in r.decision.reasons)
    changed = "DB changed" if snapshot(con) != before else "DB unchanged"
    record(tc, f"{show(r.decision)}{' (' + reasons + ')' if reasons else ''}; {changed}")
    assert show(r.decision) == expected
    assert (snapshot(con) == before) == (not r.decision.accepted)


def test_tc19_rejected_write_leaves_whole_database_unchanged(con, record):
    service.register(con, "S-002", "CSE302-2")                     # fills the only seat
    before = snapshot(con)
    r = service.register(con, "S-001", "CSE302-2")                 # missing prerequisite AND full
    after = snapshot(con)
    record("TC-19", f"{show(r.decision)}; {sum(len(v) for v in before.values())} rows before = "
                    f"{sum(len(v) for v in after.values())} rows after; identical: {before == after}")
    assert not r.decision.accepted and after == before


def test_tc20_drop_and_re_add(con, record):
    a = service.register(con, "S-002", "CSE302-1")
    b = service.drop(con, "S-002", "CSE302-1")
    c = service.register(con, "S-002", "CSE302-1")
    rows = con.execute("SELECT status FROM enrollment WHERE student_id='S-002' AND section_id='CSE302-1' "
                       "ORDER BY enrollment_id").fetchall()
    record("TC-20", f"register {a.decision.status}, drop {b.decision.status}, re-add {c.decision.status}; "
                    f"rows = {[r[0] for r in rows]}; seats = {c.seats_after}")
    assert c.decision.accepted and [r[0] for r in rows] == ["DROPPED", "ENROLLED"] and c.seats_after == 1


def test_tc21_duplicate_through_service(con, record):
    service.register(con, "S-002", "CSE302-1")
    before = snapshot(con)
    same = service.register(con, "S-002", "CSE302-1")
    other = service.register(con, "S-002", "CSE302-2")
    record("TC-21", f"same section: {show(same.decision)} / other section: {show(other.decision)}; "
                    f"identical DB: {snapshot(con) == before}")
    assert same.decision.codes() == ["ALREADY_REGISTERED"] == other.decision.codes()
    assert snapshot(con) == before


def test_tc22_invalid_timestamp_rejected(con, record):
    before = snapshot(con)
    try:
        r = service.register(con, "S-002", "CSE302-1", at="2027-02-05T25:99")
        record("TC-22", f"no error: {show(r.decision)}; identical DB: {snapshot(con) == before}")
        pytest.fail("invalid timestamp was used as a real time")
    except ValueError as e:
        record("TC-22", f"ValueError: {e}; identical DB: {snapshot(con) == before}")
    assert snapshot(con) == before


def test_tc23_invalid_section_not_saved(con, record):
    before = snapshot(con)
    msgs = []
    for cap, slot in ((30, {"day": "Sun", "start": "10:00", "end": "09:00"}), (-5, {"day": "Sun", "start": "09:00", "end": "10:00"})):
        try:
            service.add_section(con, "BAD-%d" % len(msgs), "CSE 302", cap, [slot])
            msgs.append(f"capacity {cap}, {slot['start']}-{slot['end']}: SAVED")
        except ValueError as e:
            msgs.append(f"ValueError: {e}")
        except Exception as e:                                   # anything else is a crash
            msgs.append(f"crash {type(e).__name__}: {e}")
    record("TC-23", "; ".join(msgs) + f"; identical DB: {snapshot(con) == before}; open transaction: {con.in_transaction}")
    assert all(m.startswith("ValueError") for m in msgs)
    assert snapshot(con) == before and not con.in_transaction


def test_tc24_cr01_regression_waitlist_promotion(con, record):
    service.register(con, "S-002", "CSE302-2")
    full = service.register(con, "S-005", "CSE302-2")
    join = service.join_waitlist(con, "S-005", "CSE302-2")
    drop = service.drop(con, "S-002", "CSE302-2")
    record("TC-24", f"{show(full.decision)} -> join {join.decision.status} (position {join.position}) -> "
                    f"drop: {drop.promoted}")
    assert full.decision.codes() == ["SECTION_FULL"] and join.decision.accepted
    assert drop.promoted == [("S-005", "PROMOTED", "")] and drop.seats_after == 1


def test_tc25_cr01_flag_off_is_week5_behaviour(con, record):
    service.set_policy(con, waitlist_enabled=False)
    service.register(con, "S-002", "CSE302-2")
    join = service.join_waitlist(con, "S-005", "CSE302-2")
    drop = service.drop(con, "S-002", "CSE302-2")
    record("TC-25", f"join {show(join.decision)}; drop promoted = {drop.promoted}; seats {drop.seats_after}")
    assert join.decision.codes() == ["WAITLIST_DISABLED"] and drop.promoted == [] and drop.seats_after == 0


def test_tc26_last_seat_then_full_in_database(con, record):
    a = service.register(con, "S-002", "CSE302-2")                 # capacity 1
    b = service.register(con, "S-005", "CSE302-2")
    record("TC-26", f"1st {show(a.decision)} (seats {a.seats_before}->{a.seats_after}); "
                    f"2nd {show(b.decision)} (seats {b.seats_before}->{b.seats_after})")
    assert a.decision.accepted and b.decision.codes() == ["SECTION_FULL"] and b.seats_after == 1


def test_tc27_decision_time_under_one_second(con, record):
    worst = 0.0
    for _ in range(100):
        t = time.perf_counter()
        r = service.register(con, "S-001", "CSE302-1")            # rejected -> can be repeated
        worst = max(worst, time.perf_counter() - t)
    record("TC-27", f"100 decisions, slowest = {worst * 1000:.1f} ms")
    assert worst < 1.0 and not r.decision.accepted


# =====================================================================
# ACCEPTANCE SCENARIOS (the real CLI, like a user / the TA would run it)
# =====================================================================
def cli(dbfile, *args):
    env = dict(os.environ, REGSYS_DB=str(dbfile))
    p = subprocess.run([sys.executable, "-m", "regsys.cli", *args], cwd=ROOT, env=env,
                       capture_output=True, text=True, timeout=60)
    return p.returncode, p.stdout + p.stderr


@pytest.fixture
def clidb(tmp_path):
    f = tmp_path / "accept.db"
    code, out = cli(f, "init")
    assert code == 0, out
    return f


def test_tc28_as1_student_registers_and_sees_schedule(clidb, record):
    _, reg = cli(clidb, "register", "S-002", "CSE302-1")
    _, view = cli(clidb, "enrollment", "S-002")
    record("TC-28", f"'{reg.splitlines()[1]}'; enrollment shows: '{view.splitlines()[0].strip()}', '{view.splitlines()[-1]}'")
    assert "Result : ACCEPTED" in reg and "CSE302-1" in view and "Total credits: 3" in view


def test_tc29_as2_missing_prerequisite_is_explained(clidb, record):
    _, reg = cli(clidb, "register", "S-001", "CSE302-1")
    record("TC-29", " | ".join(l.strip() for l in reg.splitlines()[1:3]) + " | " + reg.splitlines()[-1])
    assert "MISSING_PREREQUISITE: CSE 308" in reg and "NOT changed" in reg


def test_tc30_as3_clash_rejected_adjacent_accepted(clidb, record):
    cli(clidb, "register", "S-002", "CSE302-1")                     # Tue 09:00-10:30
    _, clash = cli(clidb, "register", "S-002", "CSE401-1")          # Tue 10:00-11:30
    _, adj = cli(clidb, "register", "S-002", "CSE401-2")            # Tue 10:30-12:00
    record("TC-30", f"CSE401-1: {clash.splitlines()[2].strip()} / CSE401-2: {adj.splitlines()[1]}")
    assert "TIME_CONFLICT" in clash and "Result : ACCEPTED" in adj


def test_tc31_as4_waitlist_scenario(clidb, record):
    cli(clidb, "register", "S-002", "CSE302-2")
    _, full = cli(clidb, "register", "S-005", "CSE302-2")
    _, join = cli(clidb, "waitlist-join", "S-005", "CSE302-2")
    _, drop = cli(clidb, "drop", "S-002", "CSE302-2")
    record("TC-31", f"tip shown: {'Tip:' in full}; {join.splitlines()[-2]}; '{drop.splitlines()[-1]}'")
    assert "Tip:" in full and "Position in queue: 1" in join and "Waitlist: S-005 PROMOTED" in drop


def test_tc32_as5_reviewer_runs_cli_before_init(tmp_path, record):
    code, out = cli(tmp_path / "never_initialised.db", "courses")
    record("TC-32", f"exit code {code}; '{out.strip().splitlines()[-1]}'; traceback: {'Traceback' in out}")
    assert code == 1 and "Traceback" not in out and "regsys.cli init" in out


def test_tc33_as6_unknown_student_history(clidb, record):
    code, out = cli(clidb, "history", "S-999")
    record("TC-33", f"exit code {code}; '{out.strip()}'")
    assert code == 1 and "unknown student S-999" in out
