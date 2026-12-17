"""Loads the seed files (data/) into a new database.
Running it again always gives the same starting state (reproducible)."""
import csv
import json
import os

from . import db

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


def _int(v):
    return int(v) if v not in (None, "") else None


def load_courses(con, path=os.path.join(DATA, "courses.csv")):
    errors = []
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        if not r["source"].strip():
            errors.append(f"{r['course_code']}: missing source/citation")
        con.execute("INSERT INTO course VALUES (?,?,?,?,?)",
                    (r["course_code"].strip(), r["title"].strip() or None, _int(r["credit_hours"]),
                     _int(r["plan_semester"]), r["source"].strip()))
    for r in rows:
        for p in filter(None, (x.strip() for x in r["prerequisites"].split(";"))):
            if db.get_course(con, p) is None:
                errors.append(f"{r['course_code']}: prerequisite {p} is not in the catalog")
                continue
            con.execute("INSERT INTO prerequisite VALUES (?,?)", (r["course_code"].strip(), p))
    return len(rows), errors


def load_students(con, path=os.path.join(DATA, "students.json")):
    with open(path, encoding="utf-8") as f:
        students = json.load(f)
    for s in students:
        con.execute("INSERT INTO student VALUES (?,?,?)", (s["student_id"], s["name"], s["level"]))
        for c in s["completed"]:
            con.execute("INSERT INTO completed_course VALUES (?,?,?,?)",
                        (s["student_id"], c["course_code"], c["term_id"], c["grade"]))
    return len(students)


def load_settings(con, path=os.path.join(DATA, "settings.json")):
    with open(path, encoding="utf-8") as f:
        s = json.load(f)
    t = s["term"]
    con.execute("INSERT INTO term VALUES (?,?,?,?)", (t["term_id"], t["name"], t["reg_open"], t["reg_close"]))
    con.execute("""INSERT INTO policy (term_id, max_credits, passing_grade, allow_repeat_failed,
                   allow_repeat_passed, default_credit_hours, simulated_now) VALUES (?,?,?,?,?,?,?)""",
                (t["term_id"], s["max_credits"], s["passing_grade"], int(s["allow_repeat_failed"]),
                 int(s["allow_repeat_passed"]), s["default_credit_hours"], s["simulated_now"]))
    # CR-01 settings (SIM-09, SIM-10). Missing keys = Week 5 behaviour (waitlist off).
    con.execute("UPDATE policy SET waitlist_enabled = ?, waitlist_max = ?",
                (int(s.get("waitlist_enabled", False)), s.get("waitlist_max", 5)))
    for sec in s["sections"]:
        db.add_section(con, sec["section_id"], sec["course_code"], t["term_id"], sec["capacity"], sec["slots"])
    return s


def build(path):
    """Build a new database and replace the old one only when the whole build worked.

    The build runs in <path>.building and is moved into place after the COMMIT, so a bad
    settings file or a broken CSV cannot leave the reviewer with no database at all.
    """
    tmp = path + ".building"
    if os.path.exists(tmp):
        os.remove(tmp)
    con = None
    try:
        con = db.connect(tmp)
        db.create_schema(con)
        db.migrate(con)                  # schema v1 -> v2 (CR-01)
        con.execute("BEGIN")
        n, errors = load_courses(con)
        m = load_students(con)
        # Week 8: another settings file can be used without editing data/ (see config/settings.example.json)
        load_settings(con, os.environ.get("REGSYS_SETTINGS", os.path.join(DATA, "settings.json")))
        con.execute("COMMIT")
    except Exception:
        if con is not None:
            try:
                con.execute("ROLLBACK")
            except Exception:
                pass
            con.close()
        if os.path.exists(tmp):
            os.remove(tmp)               # nothing half-built is left behind
        raise
    con.close()
    if os.path.exists(path):
        os.remove(path)
    os.replace(tmp, path)                # the old database is replaced in one step
    return db.connect(path), n, m, errors
