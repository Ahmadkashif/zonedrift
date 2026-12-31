# Status

**Done.** Tests: `40 passed`. Demo: `uv run zonedrift demo` (about 20 seconds, offline).

| Criterion | Evidence |
|---|---|
| 1. Finds and explains | `test_finds_real_changes`, `test_leaves_right_ones_alone`, `test_a_change_that_was_taken_back_is_not_reported` |
| 2. Awkward hours, exact arithmetic | `test_hour_that_never_shows_and_hour_that_shows_twice`, `test_agrees_with_zoneinfo_on_this_computer`, `scripts/check_math.py`: 284,220 times, 0 differ |
| 3. Reads files, lists the rest | `test_sample_calendar`, `test_calendar_oddities`, `test_says_what_it_did_not_read`, `test_repeat_rules_match_dateutil`, `test_table_with_saved_moments` |
| 4. Command line | `test_command_line` |
| 5. Replay | `test_replay_is_the_saved_one`, `study/replay.json` |
| 6. Demo | `test_demo_page`, `test_page_script_agrees_with_python` (needs node, skipped without it) |

## Known gaps

- Clock changes after release 2026f need a rebuild of the history file.
- It assumes that programs had the newest release on the day an event was saved.
- Some repeat rules are not read. They are listed, not guessed.
