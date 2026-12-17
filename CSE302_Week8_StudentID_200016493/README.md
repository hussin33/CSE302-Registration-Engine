# CSE 302 – Week 8: Final Submission

University Course Registration & Academic Rules Engine – **educational prototype only**.
It is not an official MUST system and uses fictional students only. The catalog and prerequisites
come from the CSE study plan ("Computer and software.pdf", pp. 4–12) and the course briefs.
Capacities, meeting times, credit cap, passing grade, registration window and waitlist size are
**simulation settings**, not MUST regulations.

Version: tag `v1.0-final` (branch `week8-final`).

## 1. Files in this folder

| File / folder | What it is |
|---|---|
| `README.md` | This file: file names, setup, run, tests, demo |
| `requirements.txt` | Only dependency: pytest |
| `regsys/` | Source code – `rules.py` (pure rules engine), `service.py` (use cases + transactions), `db.py` (SQLite schema v2), `seed.py` (loads data), `cli.py` (command line), `gui.py` (Banner-style window, tkinter) |
| `run_gui.bat` | Windows: double-click to open the GUI |
| `data/` | Seed data: `courses.csv` (catalog + source column), `students.json` (fictional), `settings.json` (simulation settings) |
| `config/settings.example.json` | Configuration example (same as `data/settings.json`); copy and edit it, then use `REGSYS_SETTINGS` |
| `tests/` | 96 automated tests: `test_rules.py`, `test_service.py` (Week 5), `test_waitlist.py` (Week 6), `test_week7_matrix.py` (TC-01 … TC-33), `test_week8_config.py`, `test_week8_scenario.py` |
| `tools/demo_scenario.py` | End-to-end demonstration (live or `--no-pause`) |
| `tools/run_matrix.py`, `tools/matrix_cases.py` | Runs the test matrix and writes `docs/test_matrix.csv` |
| `docs/Final_Technical_Report.pdf` | Final technical report (8 pages + appendices) |
| `docs/SRS_v3.0_Final.pdf` | Final SRS (versions 1.0 → 3.0 merged) |
| `docs/diagrams/` | `architecture`, `erd_v2`, `state`, `promotion` (`.dot` source + `.png` + `.svg`) |
| `docs/Backlog_and_Sprint_Log.pdf` | Final product backlog, sprint log, reviews, risk log, change log |
| `docs/CR-01_Change_Request.pdf` | Change request CR-01 (waitlist) |
| `docs/Test_Report_v1.1.pdf` | Test matrix, defect log, retests, traceability |
| `docs/test_matrix.csv`, `docs/defect_log.csv`, `docs/traceability.csv` | The same tables as CSV |
| `docs/Individual_Reflection_and_Self_Check.pdf` | Individual retrospective, Course Concepts Reflection, final self-check |
| `docs/evidence/week8/` | Final evidence: end-to-end demo, full test run, matrix run |
| `docs/evidence/` (01–08, `week7/`) | Week 6 and Week 7 evidence |
| `docs/history/` | Week 6 report, SRS v2.1 and the Week 7 report as submitted |
| `slides/Final_Presentation.pptx` (+ `.pdf`) | 11 slides (title + 10 topics) with speaker notes |

## 2. Environment prerequisites

- Python 3.10 or newer (tested with Python 3.13 on Linux)
- pip and pytest (`requirements.txt`)
- Nothing else: SQLite is part of Python; no server, no internet.

## 3. Install and seed

```
python -m pip install -r requirements.txt
python -m regsys.cli init
```

Expected: `Database built: 20 courses, 8 fictional students, 22 sections` and `Load errors: 0`.
`init` deletes `regsys.db` and rebuilds it from `data/`, so every run starts from the same state.

Other settings without editing `data/`:

```
cp config/settings.example.json my_settings.json      # edit e.g. "max_credits"
REGSYS_SETTINGS=my_settings.json python -m regsys.cli init      # Windows: set REGSYS_SETTINGS=my_settings.json
```

## 4. Launch

```
python -m regsys.cli courses                       # browse the catalog
python -m regsys.cli course "CSE 302"              # prerequisites and source
python -m regsys.cli history S-002                 # fictional completed courses
python -m regsys.cli sections                      # sections, seats, times
python -m regsys.cli register S-002 CSE302-1       # request registration
python -m regsys.cli enrollment S-002              # schedule and total credits
python -m regsys.cli drop S-002 CSE302-1
python -m regsys.cli waitlist-join S-005 CSE302-2  # CR-01
python -m regsys.cli register S-002 CSE302-1 --at 2027-02-14T17:01   # simulated time
```

## 4b. Graphical interface (Banner-style)

```
python -m regsys.cli init      # once: build the database
python -m regsys.gui           # or double-click run_gui.bat on Windows
```

Needs tkinter (included with the python.org installer for Windows and macOS; on Linux: `sudo apt install python3-tk`).
The window follows the Banner "Register for Classes" page. It is a thin layer over the same `service` functions as the command line; no rule is checked in the GUI, and the **Decision** box shows the exact command-line text.

| Banner element | Here |
|---|---|
| Tabs *Find Classes*, *Enter CRNs*, *Schedule and Options* | search all sections / type a section id or course code / week calendar + Summary |
| Summary table (Title, Details, Hours, CRN, Schedule, Status, Action) | one row per section; Status = Pending, Registered, Waitlisted, Errors |
| Add, then **Save** | *Web Register* (or Enter CRN) adds a **Pending** row; **Save** sends all Pending rows to the rules engine |
| "Registration Add Errors" | red band listing Status / Action / CRN / reason for every refused row; the row stays Pending with status Errors until you Remove it |
| Foot strip | Total, Registered and Billing hours, CEU, Min, Max (Max = `max_credits` setting) + Save |
| Action dropdown | Web Register, Remove, Web Drop Course, Join Waitlist, Leave Waitlist (drop and waitlist act immediately) |

Not copied from Banner: real CRNs (the section id is shown), instructor, campus, and a Min Hours rule (Min is always 0).

## 5. End-to-end demonstration

```
python tools/demo_scenario.py              # live: press Enter between steps
python tools/demo_scenario.py --no-pause   # all steps at once
```

Steps: clean database → browse → S-002 completed CSE 308 → S-002 accepted in CSE 302 →
S-001 rejected (missing CSE 308) → capacity rejection → time-conflict rejection (and adjacency accepted) →
CR-01: S-005 joins the waitlist and is promoted when a seat is freed.
The demo uses its own `demo.db` and deletes it at the end. Saved output: `docs/evidence/week8/01_end_to_end_demo.txt`.

## 6. Run the tests

```
python -m pytest -v                 # expected: 96 passed
python tools/run_matrix.py final    # expected: final: 33 cases, 33 PASS, 0 FAIL
```

## 7. Fictional accounts and sections

| Student | Completed courses (grade) | Used for |
|---|---|---|
| S-001 | COMP 101 (A) | missing CSE 308 for CSE 302 |
| S-002 | COMP 101 (B), CSE 308 (C) | CSE 302 allowed; missing CSE 405 for CSE 503 |
| S-003 | COMP 101 (C), CSE 308 (F) | failed prerequisite |
| S-004 | none | first-year student |
| S-005 | COMP 101 (B), CSE 308 (B) | capacity and waitlist |
| S-006 | COMP 101 (W) | withdrawn course can be repeated |
| S-021 | COMP 101, CSE 308, CSE 401, CSE 405 (C) | CSE 503 allowed; missing CSE 503 for CSE 590 |
| S-022 | … CSE 405 (B), CSE 503 (D) | CSE 590 allowed (D = lowest pass) |

IDs S-007 to S-019 are created by the Week 6 tests, so the seed file does not use them (defect D-05).

| Section | Course | Capacity | Time |
|---|---|---|---|
| COMP101-1 | COMP 101 | 30 | Sun 09:00-10:30 |
| CSE308-1 | CSE 308 | 30 | Mon 11:00-12:30 |
| CSE302-1 | CSE 302 | 30 | Tue 09:00-10:30 |
| CSE302-2 | CSE 302 | 1 | Wed 13:00-14:30 |
| CSE401-1 | CSE 401 | 30 | Tue 10:00-11:30 (overlaps CSE302-1) |
| CSE401-2 | CSE 401 | 30 | Tue 10:30-12:00 (adjacent to CSE302-1) |
| CSE503-1 | CSE 503 | 30 | Thu 09:00-10:30 |
| CSE590-1 | CSE 590 | 30 | Thu 11:00-12:30 |
| CSE301-1 | CSE 301 | 30 | Sun 11:00-12:30 |
| CSE303-1 | CSE 303 | 30 | Sun 13:00-14:30 |
| CSE307-1 | CSE 307 | 30 | Sat 09:00-10:30 |
| CSE402-1 | CSE 402 | 30 | Wed 09:00-10:30 |
| CSE404-1 | CSE 404 | 30 | Mon 09:00-10:30 |
| CSE405-1 | CSE 405 | 30 | Fri 09:00-10:30 |
| CSE491-1 | CSE 491 | 30 | Sat 11:00-12:30 |
| CSE506-1 | CSE 506 | 30 | Sat 13:00-14:30 |
| CSE586-1 | CSE 586 | 30 | Wed 11:00-12:30 |
| CSE595-1 | CSE 595 | 30 | Thu 13:00-14:30 |
| CSE599A-1 | CSE 599A | 30 | Mon 13:00-14:30 |
| CSE599B-1 | CSE 599B | 30 | Thu 15:00-16:30 |
| ECE203-1 | ECE 203 | 30 | Fri 13:00-14:30 |
| MATH101-1 | MATH 101 | 30 | Fri 11:00-12:30 |

22 sections: every one of the 20 catalog courses has at least one section this term (CSE 302 and CSE 401 have two). The new sections sit in time slots that no other section uses, so they add no conflict of their own.

Simulated clock `2027-02-03T10:00`; window `2027-02-01T09:00` to `2027-02-14T17:00`; max 18 credits.

## 8. Known limitations

- L-1 (closed in Week 8): the catalog now holds all 20 verified courses with title, credit hours and
  prerequisites from the study plan pp. 4-12 (defect D-03 closed). The default of 3 credit hours (ASM-01) remains only as a fallback.
- L-2: no web interface (NFR-07 not met). A desktop GUI (tkinter, Banner-style) now sits on top of the same service layer; the command line still works. The GUI has no automated tests (it was checked by hand and with a scripted run against a stub window).
- L-3: acceptance scenarios were run by me; the TA sign-off fields are empty on purpose.
- L-4: no multi-user load test (safety comes from `BEGIN IMMEDIATE` transactions).
- L-5: no notification when a student is promoted from the waitlist (CR1-8).

## 9. Version control

Tags: `week5-baseline`, `week6-final`, `week7-final`, `v1.0-final`.
Defect IDs: the Week 7 defects D-04 … D-10 were renumbered D-05 … D-11 in the final log because D-04 was
already used in Week 5; `docs/defect_log.csv` keeps the old number in the column "Week 7 ID".
