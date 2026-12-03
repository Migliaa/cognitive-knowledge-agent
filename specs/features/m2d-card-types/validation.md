# Validation: card types, card writing with undo and index filters

Notes, inboxes, indexes and history directories are built in `tmp_path` with invented content, the
embedder is a fake, and the new test files run with network connections blocked.

| Req | Check | Expected result |
|---|---|---|
| R1 | `tests/test_card_fields.py`: `test_note_fields_are_read`, `test_absent_note_fields_have_defaults`, `test_invalid_note_fields_skip_the_note` | The values are read; the defaults apply; an unknown category or type, each empty field and each repeated field give `MALFORMED_HEADER`, while a repeated unknown key does not. |
| R2 | `test_builtin_types_have_their_sections`, `test_local_template_adds_a_type`, `test_invalid_local_template_is_reported`, `test_templates_and_figures_are_not_notes` | Nine types match the table; a local one allows its notes; a built-in name, a bad name and each bad content are reported and give no type; no skip entry for the folder or images. |
| R3 | `test_links_are_read_from_the_body` | Order and no repeats; nothing from fenced blocks, including Mermaid, or inline code; a missing target is kept. |
| R4 | `tests/test_inbox_reading.py`: `test_inbox_category_is_read_leniently` | Each value read; empty, unknown and block values give none and the file is read; the first recognised one in path order wins. |
| R5 | `tests/test_notes_index.py`: `test_takeaway_is_embedded`, `test_hits_carry_card_fields`, `test_field_change_needs_no_embedding`, `test_m2b_index_is_brought_up_to_date` | The embedded text matches with and without heading path and takeaway; hits carry fields and links; no embedding call for the other three fields; points without the new keys give defaults and `sync` fills them with no call. |
| R6 | `test_search_filters_by_category_and_type`, `test_unknown_category_is_refused`; `tests/test_notes_cli.py`: `test_search_command_filters_and_shows_fields` | Each filter and both together; unsynced points excluded; unknown category raises with no embedding call and exits 2; unknown type gives no matches; the output shows the fields present. |
| R7 | `tests/test_card_writing.py`: `test_written_card_is_read_back`, `test_update_keeps_other_header_keys`, `test_invalid_cards_are_refused` | Values equal, quoted titles included; an update of a note in a subfolder stays there with its other keys; each listed case raises and leaves `notes/` unchanged. |
| R8 | `test_card_sections_follow_the_template`, `test_note_type_takes_any_body` | A subset in order with deeper headings and headings inside code is accepted; unknown, reordered, repeated, empty and no sections, level-1 headings and leading text are refused; a hand-written note that breaks them is read. |
| R9 | `test_written_template_gives_a_type`, `test_image_is_stored_by_hash`, `test_invalid_templates_and_images_are_refused` | The type is available; the file name is the hash; adding it again changes nothing; existing names, other formats and oversize images raise. |
| R10 | `tests/test_change_history.py`: `test_change_is_all_or_nothing`, `test_operations_of_a_change_see_each_other`, `test_changes_are_listed` | An invalid last operation, a double write and a write made to fail leave bytes and listing unchanged; a new template and its card succeed together; the listing matches. |
| R11 | `test_undo_restores_previous_files`, `test_undo_of_interrupted_change`, `test_refused_undo_touches_nothing`, `test_undo_does_not_restore_a_card_without_its_template`, `test_undo_restores_a_type_that_never_had_a_template` | Bytes identical, with BOM and CRLF; created files gone and present in the history; a second undo changes nothing; unknown id, hand edit, later change and used template or image are refused with all files unchanged. |
| R12 | `test_writes_stay_inside_their_directories`, `test_links_are_not_written_through`, `test_damaged_history_is_reported`, `test_write_errors_do_not_quote_content`; `test_private_data_is_ignored[local]` | No file elsewhere, also with a history entry altered to point outside; junctions in `notes/` and the history are refused; `ChangeError` names the entry; markers appear in no error or log; `local/` is ignored. |

## Gate

All pass, and `TESTS.md` and `specs/roadmap.md` are in step with the feature:

```
.venv/Scripts/ruff check .
.venv/Scripts/ruff format --check .
.venv/Scripts/mypy
.venv/Scripts/pytest -x -q
```
