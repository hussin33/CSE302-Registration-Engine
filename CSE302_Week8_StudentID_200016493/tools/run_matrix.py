"""Runs the Week 7 matrix and writes the executed matrix.

    python tools/run_matrix.py LABEL

Outputs: docs/evidence/week7/LABEL_pytest.txt, LABEL_junit.xml, LABEL_actual.json
         docs/test_matrix.csv  (only for the final run: LABEL = final)"""
import csv
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from matrix_cases import CASES  # noqa: E402

label = sys.argv[1] if len(sys.argv) > 1 else "final"
ev = os.path.join(ROOT, "docs", "evidence", "week7")
os.makedirs(ev, exist_ok=True)
junit, actual = os.path.join(ev, f"{label}_junit.xml"), os.path.join(ev, f"{label}_actual.json")
env = dict(os.environ, MATRIX_ACTUAL=actual)
cmd = [sys.executable, "-m", "pytest", "tests/test_week7_matrix.py", "-v", "-p", "no:cacheprovider",
       f"--junitxml={junit}"]
p = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True)
with open(os.path.join(ev, f"{label}_pytest.txt"), "w") as f:
    f.write("$ python -m pytest tests/test_week7_matrix.py -v\n" + p.stdout + p.stderr)

status = {}
for tc in ET.parse(junit).getroot().iter("testcase"):
    m = re.search(r"\[(TC-\d+)\]", tc.get("name")) or re.match(r"test_tc(\d+)_", tc.get("name"))
    tid = m.group(1) if m.group(1).startswith("TC") else f"TC-{m.group(1)}"
    bad = tc.find("failure") is not None or tc.find("error") is not None
    status[tid] = "FAIL" if bad else "PASS"
acts = json.load(open(actual)) if os.path.exists(actual) else {}

rows = []
for tid, lvl, fr, pre, data, exp in CASES:
    act = acts.get(tid, "(no result - test stopped with an error, see pytest output)")
    rows.append([tid, lvl, fr, pre, data, exp, act, status.get(tid, "NOT RUN"),
                 f"tests/test_week7_matrix.py; {label}_pytest.txt"])
out = os.path.join(ROOT, "docs", "test_matrix.csv" if label == "final" else f"evidence/week7/{label}_matrix.csv")
with open(out, "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["ID", "Level", "Linked requirement", "Precondition", "Test data", "Expected", "Actual", "Status", "Evidence"])
    w.writerows(rows)
n_pass = sum(r[7] == "PASS" for r in rows)
print(f"{label}: {len(rows)} cases, {n_pass} PASS, {len(rows) - n_pass} FAIL -> {os.path.relpath(out, ROOT)}")
for r in rows:
    if r[7] != "PASS":
        print("  ", r[0], r[7], "-", r[6][:110])
