# Validation: record of processed texts and duplicate marks

Test file: `tests/test_inbox_record.py`. Inboxes and record directories are built in `tmp_path`
with invented content, and the whole file runs with network connections blocked.

| Req | Check | Expected result |
|---|---|---|
| R1 | `test_everything_is_pending_without_a_record` | All texts in inbox order; no file or directory appears. |
| R2 | `test_processed_text_is_not_pending`, `test_unknown_text_cannot_be_marked_processed` | The marked text is gone from `pending`, also through a second record object; a second mark leaves the file identical; an unknown id raises `UnknownTextError` and writes nothing. |
| R3 | `test_marks_follow_content` | After an edit of the body the text is pending; after restoring it, it is not; after a change of title alone it is not. |
| R4 | `test_duplicate_is_hidden_while_original_is_present` | The duplicate is not pending, with the original unprocessed and processed. |
| R5 | `test_duplicate_returns_when_original_is_gone` | With the original edited or removed the duplicate is pending and still listed; when the original returns it is hidden again; a processed duplicate stays out. |
| R6 | `test_invalid_duplicate_marks_are_refused`, `test_duplicate_chains_are_accepted` | Unknown id on either side, itself, a direct loop, a longer loop through an absent text and a second original each raise the stated error and leave the files identical; a repeated pair changes nothing; in a chain only its last original is pending. |
| R7 | `test_marks_can_be_listed_and_removed` | Both listings match the marks made; a removed mark makes the text pending; removal works for an absent text; removing a missing mark raises nothing and writes nothing. |
| R8 | `test_resets_are_independent`, `test_reset_recovers_a_damaged_file`, `test_reset_removes_a_directory_only_when_empty` | Each reset empties its own kind and leaves the other file identical; with the file damaged the reset succeeds and the record reads as empty for that kind; an empty directory in its place is removed, one with content raises `RecordError` and stays. |
| R9 | `test_damaged_record_is_reported`, `test_failed_write_keeps_previous_content` | A directory in place of the file, broken JSON, wrong shape, a string that is no id and a loop each raise `RecordError` with the file name, and the file is unchanged; a replacement made to fail raises `RecordError` and the old content is read back. |
| R10 | `test_only_the_record_directory_changes`, `test_write_does_not_reuse_an_existing_file`, `test_record_holds_only_ids`, `test_default_record_directory`; `test_private_data_is_ignored[local]` | After every mark, removal and reset, inbox and notes files have the same bytes and modification times and no file appears outside the record directory; a link already in the record directory leaves its target unchanged; the files hold ids only; the default directory is `local/record`; `local/` is ignored. |
| R11 | `test_record_errors_do_not_quote_content`, `test_record_writes_no_logs` | A marker placed in a damaged file and passed as an id appears in no error text, repr or traceback; `caplog` records nothing. |

## Gate

All pass:

```
.venv/Scripts/ruff check .
.venv/Scripts/ruff format --check .
.venv/Scripts/mypy
.venv/Scripts/pytest -x -q
```
