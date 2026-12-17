"""Persistence layer: SQLite schema (from the Week 3 ERD) and small repository functions."""
import os
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS course (
    course_code   TEXT PRIMARY KEY,
    title         TEXT,
    credit_hours  INTEGER,
    plan_semester INTEGER,
    source        TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS prerequisite (
    course_code TEXT NOT NULL REFERENCES course(course_code),
    prereq_code TEXT NOT NULL REFERENCES course(course_code),
    PRIMARY KEY (course_code, prereq_code)
);
CREATE TABLE IF NOT EXISTS student (
    student_id TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    level      INTEGER
);
CREATE TABLE IF NOT EXISTS completed_course (
    student_id  TEXT NOT NULL REFERENCES student(student_id),
    course_code TEXT NOT NULL REFERENCES course(course_code),
    term_id     TEXT NOT NULL,
    grade       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS term (
    term_id   TEXT PRIMARY KEY,
    name      TEXT,
    reg_open  TEXT NOT NULL,
    reg_close TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS policy (
    term_id              TEXT PRIMARY KEY REFERENCES term(term_id),
    max_credits          INTEGER NOT NULL,
    passing_grade        TEXT NOT NULL,
    allow_repeat_failed  INTEGER NOT NULL DEFAULT 1,
    allow_repeat_passed  INTEGER NOT NULL DEFAULT 0,
    default_credit_hours INTEGER NOT NULL DEFAULT 3,
    simulated_now        TEXT
);
CREATE TABLE IF NOT EXISTS section (
    section_id  TEXT PRIMARY KEY,
    course_code TEXT NOT NULL REFERENCES course(course_code),
    term_id     TEXT NOT NULL REFERENCES term(term_id),
    capacity    INTEGER NOT NULL CHECK (capacity >= 0)
);
CREATE TABLE IF NOT EXISTS meeting (
    section_id TEXT NOT NULL REFERENCES section(section_id),
    day        TEXT NOT NULL,
    start      TEXT NOT NULL,
    end        TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS enrollment (
    enrollment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id    TEXT NOT NULL REFERENCES student(student_id),
    section_id    TEXT NOT NULL REFERENCES section(section_id),
    status        TEXT NOT NULL CHECK (status IN ('ENROLLED', 'DROPPED')),
    created_at    TEXT NOT NULL,
    dropped_at    TEXT
);
"""


# ---------- Week 6 (CR-01): schema v2 = waitlist ----------
WAITLIST_SCHEMA = """
CREATE TABLE IF NOT EXISTS waitlist_entry (
    entry_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id TEXT NOT NULL REFERENCES student(student_id),
    section_id TEXT NOT NULL REFERENCES section(section_id),
    joined_at  TEXT NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('WAITING', 'PROMOTED', 'LEFT', 'SKIPPED')),
    closed_at  TEXT,
    note       TEXT
);
CREATE INDEX IF NOT EXISTS idx_waitlist_queue ON waitlist_entry (section_id, status, joined_at, entry_id);
"""


def migrate(con):
    """Upgrade a Week 5 database (schema v1) to schema v2. Safe to run many times.
    Old tables and rows are not touched; only new things are added."""
    con.executescript(WAITLIST_SCHEMA)
    cols = {r["name"] for r in con.execute("PRAGMA table_info(policy)")}
    if "waitlist_enabled" not in cols:
        con.execute("ALTER TABLE policy ADD COLUMN waitlist_enabled INTEGER NOT NULL DEFAULT 0")
    if "waitlist_max" not in cols:
        con.execute("ALTER TABLE policy ADD COLUMN waitlist_max INTEGER NOT NULL DEFAULT 5")


def is_initialised(path):
    """True only if the file exists, has the tables made by `init`, and holds a loaded term (D-09)."""
    if not os.path.exists(path):
        return False
    con = sqlite3.connect(path)
    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"policy", "term", "student", "course", "section"} <= tables:
            return False
        return con.execute("SELECT 1 FROM policy LIMIT 1").fetchone() is not None
    finally:
        con.close()


def connect(path):
    con = sqlite3.connect(path, isolation_level=None)   # we control transactions ourselves
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def create_schema(con):
    con.executescript(SCHEMA)


# ---------- read helpers ----------
def get_course(con, code):
    return con.execute("SELECT * FROM course WHERE course_code = ?", (code,)).fetchone()


def get_prerequisites(con, code):
    return [r["prereq_code"] for r in con.execute(
        "SELECT prereq_code FROM prerequisite WHERE course_code = ? ORDER BY prereq_code", (code,))]


def get_student(con, sid):
    return con.execute("SELECT * FROM student WHERE student_id = ?", (sid,)).fetchone()


def get_completed(con, sid):
    return [dict(r) for r in con.execute(
        "SELECT course_code, term_id, grade FROM completed_course WHERE student_id = ? ORDER BY term_id", (sid,))]


def get_section(con, section_id):
    return con.execute("SELECT * FROM section WHERE section_id = ?", (section_id,)).fetchone()


def get_slots(con, section_id):
    return [dict(r) for r in con.execute(
        "SELECT day, start, end FROM meeting WHERE section_id = ?", (section_id,))]


def get_policy(con):
    row = con.execute("SELECT p.*, t.reg_open, t.reg_close, t.name AS term_name "
                      "FROM policy p JOIN term t ON t.term_id = p.term_id").fetchone()
    p = dict(row)
    p["allow_repeat_failed"] = bool(p["allow_repeat_failed"])
    p["allow_repeat_passed"] = bool(p["allow_repeat_passed"])
    p["waitlist_enabled"] = bool(p.get("waitlist_enabled", 0))
    return p


def seats_taken(con, section_id):
    """Seats are not stored; they are counted from ENROLLED rows (Week 3 ERD decision)."""
    return con.execute("SELECT COUNT(*) FROM enrollment WHERE section_id = ? AND status = 'ENROLLED'",
                       (section_id,)).fetchone()[0]


def count_enrollments(con):
    return con.execute("SELECT COUNT(*) FROM enrollment WHERE status = 'ENROLLED'").fetchone()[0]


def credits_of(con, course_code, default):
    c = get_course(con, course_code)
    return c["credit_hours"] if c and c["credit_hours"] is not None else default


def enrolled_sections(con, sid, default_credits):
    rows = con.execute("""SELECT e.section_id, s.course_code FROM enrollment e
                          JOIN section s ON s.section_id = e.section_id
                          WHERE e.student_id = ? AND e.status = 'ENROLLED'
                          ORDER BY e.section_id""", (sid,)).fetchall()
    return [{"section_id": r["section_id"], "course_code": r["course_code"],
             "credits": credits_of(con, r["course_code"], default_credits),
             "slots": get_slots(con, r["section_id"])} for r in rows]


def list_sections(con):
    return con.execute("SELECT * FROM section ORDER BY section_id").fetchall()


# ---------- write helpers ----------
def add_section(con, section_id, course_code, term_id, capacity, slots):
    con.execute("INSERT INTO section VALUES (?,?,?,?)", (section_id, course_code, term_id, capacity))
    for s in slots:
        con.execute("INSERT INTO meeting VALUES (?,?,?,?)", (section_id, s["day"], s["start"], s["end"]))


# ---------- waitlist helpers (CR-01) ----------
def waiting_queue(con, section_id):
    """WAITING entries in FIFO order: first joined = first promoted."""
    return [dict(r) for r in con.execute(
        "SELECT * FROM waitlist_entry WHERE section_id = ? AND status = 'WAITING' "
        "ORDER BY joined_at, entry_id", (section_id,))]


def waiting_for_course(con, student_id, course_code):
    """The section the student is waiting for in this course, or None."""
    r = con.execute("""SELECT w.section_id FROM waitlist_entry w JOIN section s ON s.section_id = w.section_id
                       WHERE w.student_id = ? AND s.course_code = ? AND w.status = 'WAITING'""",
                    (student_id, course_code)).fetchone()
    return r["section_id"] if r else None


def close_entry(con, entry_id, status, at, note=""):
    con.execute("UPDATE waitlist_entry SET status = ?, closed_at = ?, note = ? WHERE entry_id = ?",
                (status, at, note, entry_id))
