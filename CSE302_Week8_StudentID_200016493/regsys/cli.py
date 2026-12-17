"""Command-line interface (presentation layer). It only parses input and prints output.
No business rule is checked here."""
import argparse
import os
import sys

from . import db, seed, service

DB_PATH = os.environ.get("REGSYS_DB",
                         os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "regsys.db"))


def _slots(day, start, end):
    return [{"day": day, "start": start, "end": end}] if day else []


def print_result(action, sid, sec, res):
    d = res.decision
    print(f"{action} {sid} -> {sec}")
    print(f"Result : {d.status}")
    for r in d.reasons:
        print(f"  {r}")
    print(f"Seats in {sec}: {res.seats_before} -> {res.seats_after}")
    changed = "changed" if res.enrollments_before != res.enrollments_after else "NOT changed"
    n_prom = sum(1 for p in getattr(res, "promoted", []) if p[1] == "PROMOTED")
    if n_prom and d.accepted:
        changed = f"changed: {action} + {n_prom} promoted from waitlist"
    print(f"Enrollments in database: {res.enrollments_before} -> {res.enrollments_after} ({changed})")
    for sid2, outcome, note in getattr(res, "promoted", []):          # CR-01
        print(f"Waitlist: {sid2} {outcome}" + (f" ({note})" if note else ""))


def print_wait(action, sid, sec, res):
    d = res.decision
    print(f"{action} {sid} -> {sec}")
    print(f"Result : {d.status}")
    for r in d.reasons:
        print(f"  {r}")
    if d.accepted and res.position:
        print(f"Position in queue: {res.position}")
    print(f"Waitlist size for {sec}: {res.queue_before} -> {res.queue_after}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="regsys", description="Course registration prototype (educational)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="rebuild the database from data/")
    c = sub.add_parser("courses"); c.add_argument("--search")
    c = sub.add_parser("course"); c.add_argument("code")
    c = sub.add_parser("history"); c.add_argument("student")
    sub.add_parser("sections")
    c = sub.add_parser("add-section")
    c.add_argument("section"); c.add_argument("course"); c.add_argument("--capacity", type=int, default=30)
    c.add_argument("--day"); c.add_argument("--start"); c.add_argument("--end")
    for name in ("register", "drop"):
        c = sub.add_parser(name); c.add_argument("student"); c.add_argument("section"); c.add_argument("--at")
    c = sub.add_parser("enrollment"); c.add_argument("student")
    c = sub.add_parser("set-policy"); c.add_argument("--max-credits", type=int)
    c.add_argument("--waitlist", choices=["on", "off"], help="CR-01 feature flag")
    # ---- CR-01 commands
    for name in ("waitlist-join", "waitlist-leave"):
        c = sub.add_parser(name); c.add_argument("student"); c.add_argument("section"); c.add_argument("--at")
    c = sub.add_parser("waitlist"); c.add_argument("section")
    c = sub.add_parser("set-capacity"); c.add_argument("section"); c.add_argument("capacity", type=int)
    c.add_argument("--at")
    a = p.parse_args(argv)

    if a.cmd == "init":
        try:
            con, n, m, errors = seed.build(DB_PATH)
        except Exception as e:                         # a bad settings file or a broken CSV
            print(f"Error: {e}")
            print(f"The database was not changed ({DB_PATH}).")
            return 1
        print(f"Database built: {n} courses, {m} fictional students, {len(db.list_sections(con))} sections")
        print(f"Load errors: {len(errors)}")
        for e in errors:
            print("  " + e)
        return 0

    if not db.is_initialised(DB_PATH):                 # Week 7 fix D-09: clear message, no traceback
        print(f"Error: database not found ({DB_PATH}).")
        print("Run first:  python -m regsys.cli init")
        return 1
    con = db.connect(DB_PATH)
    db.migrate(con)                       # a Week 5 database is upgraded to schema v2 automatically
    try:
        if a.cmd == "courses":
            q = "SELECT * FROM course"
            rows = con.execute(q + " WHERE course_code LIKE ? OR title LIKE ? ORDER BY course_code",
                               (f"%{a.search}%",) * 2) if a.search else con.execute(q + " ORDER BY course_code")
            for r in rows:
                print(f"{r['course_code']:<9} {r['title'] or '-'}")
        elif a.cmd == "course":
            r = db.get_course(con, a.code)
            if not r:
                print("Course not found"); return 1
            print(f"{r['course_code']} - {r['title'] or '-'}")
            print(f"Prerequisites: {', '.join(db.get_prerequisites(con, a.code)) or 'none'}")
            print(f"Source: {r['source']}")
        elif a.cmd == "history":
            if db.get_student(con, a.student) is None:      # Week 7 fix D-10
                raise ValueError(f"unknown student {a.student}")
            for c in db.get_completed(con, a.student):
                print(f"{c['term_id']}  {c['course_code']:<9} {c['grade']}")
        elif a.cmd == "sections":
            for s in db.list_sections(con):
                sl = ", ".join(f"{x['day']} {x['start']}-{x['end']}" for x in db.get_slots(con, s["section_id"]))
                print(f"{s['section_id']:<10} {s['course_code']:<9} seats {db.seats_taken(con, s['section_id'])}/{s['capacity']}  {sl}")
        elif a.cmd == "add-section":
            service.add_section(con, a.section, a.course, a.capacity, _slots(a.day, a.start, a.end))
            print(f"Section {a.section} created for {a.course} (capacity {a.capacity})")
        elif a.cmd == "register":
            res = service.register(con, a.student, a.section, a.at)
            print_result("register", a.student, a.section, res)
            if res.decision.codes() == ["SECTION_FULL"] and db.get_policy(con)["waitlist_enabled"]:
                print(f"Tip: you can join the waitlist:  waitlist-join {a.student} {a.section}")
        elif a.cmd == "drop":
            print_result("drop", a.student, a.section, service.drop(con, a.student, a.section, a.at))
        elif a.cmd == "enrollment":
            if db.get_student(con, a.student) is None:      # the same check as history (D-10)
                raise ValueError(f"unknown student {a.student}")
            rows = service.view_enrollment(con, a.student)
            for e in rows:
                print(f"{e['section_id']:<10} {e['course_code']:<9} {e['credits']} cr")
            print(f"Total credits: {sum(e['credits'] for e in rows)}")
        elif a.cmd == "set-policy":
            flag = None if a.waitlist is None else a.waitlist == "on"
            pol = service.set_policy(con, a.max_credits, flag)
            print(f"max_credits = {pol['max_credits']}, waitlist = {'on' if pol['waitlist_enabled'] else 'off'}")
        elif a.cmd == "waitlist-join":
            print_wait("waitlist-join", a.student, a.section, service.join_waitlist(con, a.student, a.section, a.at))
        elif a.cmd == "waitlist-leave":
            print_wait("waitlist-leave", a.student, a.section, service.leave_waitlist(con, a.student, a.section, a.at))
        elif a.cmd == "waitlist":
            q = service.view_waitlist(con, a.section)
            print(f"Waitlist for {a.section}: {len(q)} waiting")
            for i, e in enumerate(q, start=1):
                print(f"  {i}. {e['student_id']}  (joined {e['joined_at']})")
        elif a.cmd == "set-capacity":
            print_result("set-capacity", "admin", a.section, service.set_capacity(con, a.section, a.capacity, a.at))
    except ValueError as e:
        print(f"Error: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
