# Phase 5 evidence

Written by `scripts/gate.py`. Don't edit by hand.

- Result: gate open, 758 tests passed, 0 failed, 0 skipped
- Tests: 527 unit, 213 integration, 18 end-to-end
- Time: 73.7s on Python 3.13.18, Linux

| Item | Proven by |
| --- | --- |
| P5.1 The built wheel installs into a clean environment with no dependencies and works from the command line | `e2e/test_install.py::test_it_runs_from_the_command_line`<br>`e2e/test_install.py::test_odd_characters_survive_a_plain_terminal`<br>`e2e/test_install.py::test_only_errlineup_is_installed`<br>`e2e/test_install.py::test_piping_into_head_is_quiet`<br>`e2e/test_install.py::test_the_wheel_is_complete_and_has_no_dependencies` |
| P5.2 Full journey: scan, lineup against an AI server, then read the results in a real browser | `e2e/test_journey.py::test_an_unqualified_model_is_explained_in_the_browser`<br>`e2e/test_journey.py::test_scan_then_lineup_then_browser`<br>`e2e/test_journey.py::test_the_page_follows_the_code` |
| P5.3 A person can play a lineup in the browser and see their score next to the model's | `e2e/test_journey.py::test_taking_the_stand` |
| P5.4 Fixing the messages turns a failing project into a passing one | `e2e/test_journey.py::test_better_words_help_a_reader_that_has_no_answers`<br>`e2e/test_journey.py::test_fixing_the_messages_turns_red_into_green` |
| P5.5 Hostile text in scanned code stays inert in the browser | `e2e/test_journey.py::test_hostile_text_stays_text` |
| P5.6 Works against a real Ollama server running a real model | `e2e/test_real_world.py::test_real_ollama_answers_with_a_letter_every_time`<br>`e2e/test_real_world.py::test_real_openai_compatible_server`<br>`e2e/test_real_world.py::test_the_whole_program_against_a_real_model` |
| P5.7 Scans large real libraries without crashing | `e2e/test_real_world.py::test_large_real_code_does_not_trip_it[purelib]`<br>`e2e/test_real_world.py::test_large_real_code_does_not_trip_it[stdlib]` |
