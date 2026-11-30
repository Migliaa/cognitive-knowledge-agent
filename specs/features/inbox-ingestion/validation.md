# Validation: inbox ingestion

Test files: `tests/test_inbox_reading.py` (R), `tests/test_cleaning.py` (C),
`tests/test_sections.py` (S). Inboxes are built in `tmp_path` with invented content.

| Req | Check | Expected result |
|---|---|---|
| R1 | R `test_selects_supported_files`, `test_skips_hidden_entries`, `test_skips_links`, `test_missing_root_raises` | `.md`, `.TXT` and files in nested folders are read; `.pdf` is `UNSUPPORTED`; a hidden file and the content of a hidden folder are `HIDDEN` or not read; a file symlink and a directory junction pointing to readable files are `LINK` and their targets are not read through them; a missing root raises `InboxNotFoundError`. |
| R2 | R `test_decoding_failures_are_skipped` | A file with BOM is read; Latin-1 bytes give `NOT_UTF8`; a file that cannot be opened gives `UNREADABLE`; valid files around them are returned. |
| R3 | R `test_header_is_parsed`, `test_other_header_keys_are_ignored`, `test_quotes_around_header_values_are_removed`, `test_malformed_headers_are_skipped` | Both date forms are parsed and returned in UTC, and the header is absent from the body. Other keys, with indented values and lists, change nothing, and quotes around used values are removed. Missing closing line, a line that is no key line and belongs to no ignored key, repeated key, empty value, invalid date and date and time without offset each give `MALFORMED_HEADER`. |
| R4 | R `test_header_fallbacks` | Without a header, source is the relative path, date the modification time in UTC, title the first heading; a heading only inside a code block is ignored; no heading gives the file name. Partial headers fall back key by key. |
| R5 | C `test_cleaning_rules`, `test_code_blocks_are_untouched`, `test_cleaning_is_stable` | Input and output pairs for each rule; a code block with trailing spaces and blank lines keeps them; cleaning twice equals cleaning once, and the non-whitespace text is unchanged apart from the removed characters and NFC, on generated inputs. |
| R6 | R `test_empty_after_cleaning_is_skipped` | Files of whitespace, of invisible characters only, and with a header and no body are `EMPTY`. |
| R7 | R `test_identical_texts_are_merged`, `test_result_is_repeatable` | Two files differing only in whitespace give one text with the expected SHA-256 id, the first file's header values, both paths in `files` and `duplicates` 1; texts follow path order; two calls give equal results. |
| R8 | S `test_short_body_is_one_section`, `test_split_priority`, `test_sections_rebuild_body`, `test_rejects_small_limit` | A body at the limit is one section; bodies that need headings, subheadings, paragraphs, sentences, line breaks and a hard cut are cut at the expected places; on generated bodies every section fits and the joined sections equal the body; 999 raises `ValueError`. |
| R9 | S `test_heading_paths` | Sections under `#`, `##` and `###`, and a section before the first heading, have the expected index and path. |
| R10 | S `test_context_after_forced_cut`, `test_no_context_at_headings` | After a paragraph cut the context is the last two sentences; a longer pair is shortened to 300 characters from the start; sections starting at a heading and the first section have none. |
| R11 | R `test_inbox_is_unchanged`, plus an autouse fixture in R, C and S that fails on socket connection | Bytes and modification times of every file, and the list of files under `tmp_path`, are identical before and after a call that skips and reads files. |
| R12 | R `test_errors_do_not_quote_content`, `test_no_logs_are_written` | A marker string placed in the content of skipped and read files appears in no error text or repr; `caplog` records nothing from the package. |

## Local check

After implementation, step 6 of `plan.md` is run on the author's machine. The PR states only
whether it passed.

## Gate

All pass:

```
.venv/Scripts/ruff check .
.venv/Scripts/ruff format --check .
.venv/Scripts/mypy
.venv/Scripts/pytest -x -q
```
