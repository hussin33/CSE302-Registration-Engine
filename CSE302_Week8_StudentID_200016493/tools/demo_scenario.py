"""Week 8 end-to-end demonstration (fictional data only).

    python tools/demo_scenario.py            # live demo, waits for Enter between steps
    python tools/demo_scenario.py --no-pause # same steps without stopping (used for the evidence file)

It uses its own database file (demo.db), so it never touches regsys.db.
Every step runs the real command-line program, exactly like a user would."""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(ROOT, "demo.db")
PAUSE = "--no-pause" not in sys.argv

STEPS = [
    ("0. Start from a clean database", [["init"]],
     "Seed data rebuilt: 20 courses, 8 fictional students, 22 sections."),
    ("1. Browse the catalog", [["courses"], ["course", "CSE 302"]],
     "CSE 302 needs CSE 308 (source column = CSE study plan)."),
    ("2. S-002 has completed CSE 308", [["history", "S-002"]],
     "Grade C is a pass (passing grade D = simulation setting)."),
    ("3. Accepted: S-002 registers CSE 302", [["register", "S-002", "CSE302-1"], ["enrollment", "S-002"]],
     "ACCEPTED, enrollment 0 -> 1, 3 credits."),
    ("4. Rejected: CSE 308 is missing", [["history", "S-001"], ["register", "S-001", "CSE302-1"]],
     "MISSING_PREREQUISITE: CSE 308 and the database is NOT changed."),
    ("5. Rejected: section is full", [["register", "S-021", "CSE302-2"], ["register", "S-005", "CSE302-2"]],
     "CSE302-2 has 1 seat. S-021 takes it, S-005 gets SECTION_FULL (seats 1 -> 1)."),
    ("6. Rejected: time conflict (and adjacency is allowed)",
     [["register", "S-002", "CSE401-1"], ["register", "S-002", "CSE401-2"]],
     "CSE401-1 Tue 10:00 overlaps CSE302-1 Tue 09:00-10:30 -> TIME_CONFLICT. CSE401-2 starts 10:30 -> ACCEPTED."),
    ("7. Controlled change CR-01: waitlist",
     [["waitlist-join", "S-005", "CSE302-2"], ["waitlist", "CSE302-2"], ["drop", "S-021", "CSE302-2"],
      ["enrollment", "S-005"]],
     "S-005 waits in position 1. When S-021 drops, S-005 is re-checked and PROMOTED in the same transaction."),
]


def run(args):
    env = dict(os.environ, REGSYS_DB=DB)
    p = subprocess.run([sys.executable, "-m", "regsys.cli", *args], cwd=ROOT, env=env, capture_output=True, text=True)
    shown = " ".join(f'"{a}"' if " " in a else a for a in args)
    return f"$ python -m regsys.cli {shown}\n{(p.stdout + p.stderr).rstrip()}\n"


def main():
    out = []
    for title, cmds, expect in STEPS:
        block = ["=" * 70, title, "=" * 70] + [run(c) for c in cmds] + [f"Expected: {expect}", ""]
        text = "\n".join(block)
        print(text)
        out.append(text)
        if PAUSE:
            input("Press Enter for the next step...")
    if os.path.exists(DB):
        os.remove(DB)
    return "\n".join(out)


if __name__ == "__main__":
    main()
