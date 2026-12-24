# Phase 1 evidence

Written by `scripts/gate.py`. Don't edit by hand.

- Result: gate open, 740 tests passed, 0 failed, 0 skipped
- Tests: 527 unit, 213 integration, 0 end-to-end
- Time: 24.8s on Python 3.13.18, Linux

| Item | Proven by |
| --- | --- |
| P1.1 A site's fingerprint survives line moves and changes when its message or condition changes | `unit/test_models.py::test_fingerprint_changes_with_anything_that_matters[change0]`<br>`unit/test_models.py::test_fingerprint_changes_with_anything_that_matters[change1]`<br>`unit/test_models.py::test_fingerprint_changes_with_anything_that_matters[change2]`<br>`unit/test_models.py::test_fingerprint_changes_with_anything_that_matters[change3]`<br>`unit/test_models.py::test_fingerprint_changes_with_anything_that_matters[change4]`<br>`unit/test_models.py::test_fingerprint_survives_line_moves` |
| P1.2 "Same cause" follows the reviewed rule: same condition text means same cause | `unit/test_models.py::test_log_line_before_a_raise_is_one_cause`<br>`unit/test_models.py::test_same_check_with_different_words_elsewhere_is_two_causes`<br>`unit/test_models.py::test_same_words_and_same_condition_are_one_cause`<br>`unit/test_models.py::test_same_words_with_another_condition_are_two_causes` |
| P1.3 Statements show `<value>` and never the variable name | `unit/test_models.py::test_card_says_where_and_when_but_not_the_message_or_file`<br>`unit/test_models.py::test_statement_is_what_a_reader_sees` |
| P1.4 Answers, runs and human plays survive closing and reopening the database | `integration/test_store.py::test_everything_survives_a_reopen`<br>`integration/test_store.py::test_many_threads_can_write`<br>`integration/test_store.py::test_new_folder_is_kept_out_of_git_and_an_existing_one_is_left_alone` |
| P1.5 A database from a newer version, or a file that isn't a database, is refused with a clear error | `integration/test_store.py::test_a_file_that_is_not_a_database_is_refused_and_left_untouched`<br>`integration/test_store.py::test_a_folder_that_cannot_be_created_is_a_clear_error`<br>`integration/test_store.py::test_newer_database_is_refused_and_left_untouched` |
