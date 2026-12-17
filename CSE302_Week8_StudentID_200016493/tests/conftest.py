import pytest

from regsys import seed


@pytest.fixture
def con(tmp_path):
    """A fresh database built from the seed files for every test."""
    c, n, m, errors = seed.build(str(tmp_path / "test.db"))
    assert errors == []
    yield c
    c.close()


# ---------------- Week 7: test matrix support ----------------
import json
import os

ACTUAL = {}


@pytest.fixture
def record():
    """record("TC-05", "TIME_CONFLICT") saves the ACTUAL result of a matrix case.
    tools/run_matrix.py writes these values into docs/test_matrix.csv."""
    def _rec(tc, text):
        ACTUAL[tc] = str(text)
    return _rec


def pytest_sessionfinish(session, exitstatus):
    out = os.environ.get("MATRIX_ACTUAL")
    if out:
        with open(out, "w", encoding="utf-8") as f:
            json.dump(ACTUAL, f, indent=1, sort_keys=True)
