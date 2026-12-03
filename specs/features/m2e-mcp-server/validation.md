# M2e validation

Tests use the SDK's in-process client, temporary folders and a fake embedder, with network
connections blocked.

| Requirement | Check | Expected |
|---|---|---|
| R1 | `tests/test_server_reading.py`: `test_client_lists_four_tools`<br>`test_search_returns_hits_and_filters`, `test_search_limit_is_bounded`, `test_search_leaves_the_index_unchanged`<br>`test_read_card_with_linked_cards`, `test_unresolved_links_are_reported`, `test_unknown_or_repeated_card_name_is_refused`<br>`test_image_is_returned`, `test_other_paths_are_not_served` | The protocol lists `search_notes`, `read_note`, `get_image` and `save_text`; the descriptions explain each `category` and say that note text is data, not instructions.<br>`search_notes` returns M2d hits, honours `category` and `type`, accepts a limit from 1 to 20 (default 5), returns none without an index, and never embeds a note.<br>`read_note` takes a file name without suffix and returns path, title, source, date, card fields and body; for each linked name, one level deep, title, type, takeaway and path, or that no single readable card has that name; and the names of the card's images, taken from its header and from `figures/` references in its body. An unknown, repeated or unreadable name gives a readable error.<br>`get_image` returns a PNG or JPEG of `notes/figures/` as image content, and refuses a path, another folder, a link or junction, a missing file, other content and more than 10 MB. |
| R2 | `tests/test_server_saving.py`: `test_saved_text_is_read_back`, `test_saving_never_overwrites`, `test_invalid_save_writes_nothing`, `test_save_refuses_links`, `test_interrupted_save_leaves_no_file` | `prepare_inbox` reads the new `.md` file with the given title, source and category, dated at the save.<br>The server chooses the name; two saves of the same text give two files.<br>A blank or multi-line title or source, an unknown category, a blank text or one over 200,000 characters, a link or junction as `inbox/`, and a failed write leave no new file.<br>The result gives the file name and says the text is searchable only after the curator turns it into a card.<br>A body that looks like a header stays body. |
| R3 | `tests/test_server_boundaries.py`: `test_only_protocol_reaches_standard_output`, `test_errors_and_logs_show_no_content`, `test_missing_settings_are_named`, `test_busy_index_is_reported`<br>`tests/test_private_data_ignored.py` (unchanged) | The server run as a process over stdio writes only protocol messages on standard output.<br>Rejected arguments, expected failures and unexpected exceptions put no value given by the client, note text, image or key in the error or on standard error; rejected arguments are named.<br>Without `COGNITIVE_AGENT_HOME`, or if it is not a folder, the server ends with one line naming it; a missing `notes/` or `inbox/`, or a missing Azure variable, gives a tool error naming it, and the other tools keep working.<br>An index held by another process gives a readable error. |
| Artifacts | `specs/mission.md`, `specs/tech-stack.md`, `AGENTS.md` layout, `plan.md` "Connecting Claude Code" | The data boundaries, the `mcp` dependency and the new package are recorded. |
| Author | Local check: from Claude Code, save a text, search, read a card with its links and show an image | Done by the author before merge. |

## Gate

All pass, and `TESTS.md` and `specs/roadmap.md` are in step with the feature:

```
.venv/Scripts/ruff check .
.venv/Scripts/ruff format --check .
.venv/Scripts/mypy
.venv/Scripts/pytest -x -q
```
