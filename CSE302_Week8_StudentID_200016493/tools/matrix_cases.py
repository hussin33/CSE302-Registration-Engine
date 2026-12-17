"""Static part of the Week 7 test matrix: what each case checks and what we EXPECT.
The ACTUAL result and the status are filled in by tools/run_matrix.py from a real pytest run."""

POL = "max 18 cr, pass grade D, window 2027-02-01 09:00 to 02-14 17:00"

CASES = [
 # id, level, linked requirement, precondition, test data, expected
 ("TC-01", "Unit", "FR-06", POL, "15 cr registered + 3 cr course", "ACCEPTED (exactly 18)"),
 ("TC-02", "Unit", "FR-06", POL, "16 cr registered + 3 cr course", "REJECTED CREDIT_LIMIT"),
 ("TC-03", "Unit", "FR-08", "capacity 30", "29 seats taken", "ACCEPTED (last seat)"),
 ("TC-04", "Unit", "FR-08", "capacity 30", "30 seats taken", "REJECTED SECTION_FULL"),
 ("TC-05", "Unit", "FR-07", "registered Tue 10:00-11:30", "new Tue 09:00-10:30", "REJECTED TIME_CONFLICT"),
 ("TC-06", "Unit", "FR-07", "registered Tue 10:30-12:00", "new Tue 09:00-10:30", "ACCEPTED (adjacent)"),
 ("TC-07", "Unit", "FR-09", POL, "at 02-14 17:00 and 17:01", "17:00 ACCEPTED / 17:01 OUT_OF_PERIOD"),
 ("TC-08", "Unit", "FR-09", POL, "at 02-01 08:59", "REJECTED OUT_OF_PERIOD"),
 ("TC-09", "Unit", "FR-10", "registered CSE302-2", "request CSE 302 again", "REJECTED ALREADY_REGISTERED"),
 ("TC-10", "Unit", "FR-05", "prerequisite CSE 308", "CSE 308 grade D / F / W", "D ACCEPTED; F, W MISSING_PREREQUISITE"),
 ("TC-11", "Unit", "FR-11", "4 rules broken at once", "no CSE 308, 16 cr, full, after close", "all 4 codes, fixed order"),
 ("TC-12", "Unit", "FR-12", "admin creates a section", "capacity -5; 10:00-09:00; 'Funday'; 25:00", "INVALID_CAPACITY + 3 x INVALID_SLOT"),
 ("TC-13", "Integration", "FR-05 (chain CSE 302 / CSE 308)", "seed DB; S-001 has no CSE 308", "register S-001 CSE302-1", "REJECTED MISSING_PREREQUISITE; DB unchanged"),
 ("TC-14", "Integration", "FR-05 (chain CSE 302 / CSE 308)", "seed DB; S-002 passed CSE 308 (C)", "register S-002 CSE302-1", "ACCEPTED"),
 ("TC-15", "Integration", "FR-05 (chain CSE 503 / CSE 405)", "seed DB; S-002 has no CSE 405", "register S-002 CSE503-1", "REJECTED MISSING_PREREQUISITE; DB unchanged"),
 ("TC-16", "Integration", "FR-05 (chain CSE 503 / CSE 405)", "seed DB; S-021 passed CSE 405 (C)", "register S-021 CSE503-1", "ACCEPTED"),
 ("TC-17", "Integration", "FR-05 (chain CSE 590 / CSE 503)", "seed DB; S-021 has no CSE 503", "register S-021 CSE590-1", "REJECTED MISSING_PREREQUISITE; DB unchanged"),
 ("TC-18", "Integration", "FR-05 (chain CSE 590 / CSE 503)", "seed DB; S-022 passed CSE 503 (D)", "register S-022 CSE590-1", "ACCEPTED"),
 ("TC-19", "Integration", "FR-11, NFR-03", "CSE302-2 full (S-002)", "register S-001 CSE302-2", "REJECTED; every table identical"),
 ("TC-20", "Integration", "FR-08, FR-10", "seed DB", "register, drop, register S-002 CSE302-1", "re-add ACCEPTED; rows DROPPED + ENROLLED; seats 1"),
 ("TC-21", "Integration", "FR-10", "S-002 in CSE302-1", "same section again; CSE302-2", "both ALREADY_REGISTERED; DB unchanged"),
 ("TC-22", "Integration", "FR-09, NFR-03", "seed DB", "--at 2027-02-05T25:99", "error 'invalid timestamp'; DB unchanged"),
 ("TC-23", "Integration", "FR-12", "seed DB", "add-section 10:00-09:00; capacity -5", "error; nothing saved; no open transaction"),
 ("TC-24", "Integration", "FR-13, FR-16 (CR-01 regression)", "CSE302-2 full", "S-005 joins waitlist, S-002 drops", "S-005 PROMOTED in the drop"),
 ("TC-25", "Integration", "NFR-W2 (CR-01 regression)", "waitlist flag off", "join + drop", "WAITLIST_DISABLED; nobody promoted"),
 ("TC-26", "Integration", "FR-08", "CSE302-2 capacity 1", "S-002 then S-005", "1st ACCEPTED, 2nd SECTION_FULL; seats 1->1"),
 ("TC-27", "Integration", "NFR-02", "seed DB", "100 register requests", "each decision < 1 s"),
 ("TC-28", "Acceptance", "US: register + view schedule (FR-11)", "fresh CLI database", "register S-002 CSE302-1; enrollment S-002", "ACCEPTED; schedule shows CSE302-1, 3 cr"),
 ("TC-29", "Acceptance", "US: clear rejection reason (FR-05, NFR-01)", "fresh CLI database", "register S-001 CSE302-1", "MISSING_PREREQUISITE: CSE 308; NOT changed"),
 ("TC-30", "Acceptance", "US: no clash in timetable (FR-07)", "S-002 in CSE302-1 (Tue 09:00-10:30)", "CSE401-1 then CSE401-2", "TIME_CONFLICT / ACCEPTED"),
 ("TC-31", "Acceptance", "CR-01 scenario (FR-13, FR-16)", "fresh CLI database", "register, register, waitlist-join, drop", "tip; position 1; S-005 PROMOTED"),
 ("TC-32", "Acceptance", "README reproducibility", "database not created", "courses (no init)", "exit 1; clear 'run init' message; no traceback"),
 ("TC-33", "Acceptance", "FR-11 (history)", "fresh CLI database", "history S-999", "exit 1; 'unknown student S-999'"),
]
