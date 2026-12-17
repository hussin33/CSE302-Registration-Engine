"""Week 8: the end-to-end demo gives the results promised in the acceptance criteria."""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_end_to_end_demo_matches_acceptance_criteria():
    p = subprocess.run([sys.executable, "tools/demo_scenario.py", "--no-pause"], cwd=ROOT,
                       capture_output=True, text=True, timeout=120)
    out = p.stdout
    assert p.returncode == 0, p.stderr
    steps = out.split("=" * 70)
    expected = [
        "Software Engineering",                               # browse
        "CSE 308   C",                                        # S-002 completed CSE 308
        "Result : ACCEPTED",                                  # S-002 -> CSE 302
        "MISSING_PREREQUISITE: CSE 308",                      # S-001 rejected
        "SECTION_FULL: 1/1 seats taken",                      # capacity
        "TIME_CONFLICT: with CSE302-1",                       # conflict
        "Waitlist: S-005 PROMOTED",                           # CR-01 outcome
    ]
    for text in expected:
        assert text in out, text
    assert out.count("(NOT changed)") == 3                   # every rejection leaves the DB unchanged
    assert not os.path.exists(os.path.join(ROOT, "demo.db"))  # demo cleans up
    assert len(steps) >= 16
