# Validation: notes index

Test files: `tests/test_notes_reading.py` (N), `tests/test_embedding.py` (E),
`tests/test_notes_index.py` (I), `tests/test_notes_cli.py` (L). Notes are built in `tmp_path` with
invented content. Azure is replaced by `httpx.MockTransport`, and the index tests use a fake
embedder that turns text into a fixed vector and counts its calls. An autouse fixture in every
file fails on a socket connection.

| Req | Check | Expected result |
|---|---|---|
| R1 | N `test_notes_follow_inbox_reading_rules`, `test_missing_notes_root_raises`, `test_identical_bodies_stay_two_notes` | Supported, hidden, link, non-UTF-8, malformed-header and empty files give the same notes and skip reasons as `read_inbox` on the same folder; header values and fallbacks match; a missing root raises `NotesNotFoundError`; two files with the same body give two notes with their own paths. |
| R2 | N `test_notes_are_split_into_sections`, `test_notes_reject_small_limit` | A note over 4000 characters gives sections that fit and rebuild the body, with heading paths and contexts as in M2a; 999 raises `ValueError`. |
| R3 | E `test_request_shape`, `test_batches_of_64`, `test_config_errors_name_the_variable`, `test_insecure_endpoint_is_refused_without_quoting_it`, `test_proxies_and_redirects_are_not_used` | The mocked transport sees `POST <endpoint>/openai/v1/embeddings`, the `api-key` header, the deployment as `model` and at most 64 inputs, and vectors come back in input order; each missing or empty variable and an `http` endpoint raise `EmbeddingConfigError` whose text has the variable name and not the value; a proxy variable is not used and a 302 reply is an error after one request. |
| R4 | E `test_transient_errors_are_retried`, `test_retries_are_bounded`, `test_other_errors_are_not_retried`, `test_protocol_and_decoding_errors_are_not_retried` | 429, 503, a timeout and a connection error each succeed on the second or third attempt with waits of 1 and 2 recorded by the replacement wait; a third failure raises `EmbeddingUnavailableError` after exactly three requests; 400, 401, 404, a body that is not the expected shape and a short vector list raise `EmbeddingError` after one request. |
| R5 | I `test_point_ids_depend_on_model_path_and_text`, `test_point_payload`, `test_ids_are_stable_across_runs` | Changing the model name, the path or one character of the text gives another id; the same input gives the same id when computed again, and a fixed input gives a fixed expected UUID; the stored payload has the listed fields. |
| R6 | I `test_sync_embeds_only_new_sections`, `test_second_sync_makes_no_calls`, `test_removed_sections_are_deleted`, `test_changed_metadata_is_refreshed_without_embedding`, `test_section_numbers_follow_inserted_sections`, `test_sync_reports_skipped_files`, `test_identical_sections_in_a_note_are_one_point`, `test_interrupted_sync_resumes`, `test_size_change_between_batches_keeps_finished_batches`, `test_model_change_replaces_points`, `test_size_mismatch_stops_sync` | A first sync embeds every section; editing one note embeds only its changed sections and removes the old ones; deleting a note removes its points; a second sync on unchanged notes gives zero fake-embedder calls and the expected counts; a failure on the second batch leaves the first batch stored and the next sync embeds only the rest; another model name replaces all points; a different vector size raises `IndexMismatchError` and leaves the index as it was. |
| R7 | I `test_rebuild_matches_notes`, `test_rebuild_without_index_directory` | After stale points and a corrupted collection, `rebuild` leaves exactly the current sections; it works when the directory is absent. |
| R8 | I `test_search_orders_by_similarity`, `test_search_limit_and_fields`, `test_search_rejects_bad_arguments`, `test_search_with_another_vector_size_asks_for_rebuild`, `test_search_before_sync_after_a_model_change_asks_for_sync`, `test_search_empty_index` | With a fake embedder whose vectors are constructed, the nearest section is first and scores fall in order; `limit` caps the list and every field is present; blank query and limit 0 raise `ValueError`; a missing or empty index returns `[]`. |
| R9 | L `test_sync_rebuild_search_output`, `test_search_without_matches_says_so`, `test_failures_exit_one_without_traceback`, `test_unusable_index_folder_exits_one_without_traceback`, `test_usage_errors_exit_two` | Run in-process with a fake embedder: each command prints the expected summary or hits and returns 0; a missing notes folder or an embedding error gives exit 1 and a one-line message on standard error; no command or no query gives exit 2. |
| R10 | N `test_notes_are_unchanged`; E `test_errors_do_not_quote_text_or_key`; I `test_errors_and_reprs_hide_content`, `test_index_writes_no_logs` | Bytes and modification times in `notes/` are identical after every operation; a marker string in a note, a query and the key appears in no error text, repr or captured log; the network-refusing fixture is active in all four files. |
| R11 | `python scripts/check_tests_map.py` and a search of the two files (`grep -in "search questions" specs/mission.md`, `grep -n "Anthropic" specs/mission.md`, `grep -n "qdrant-client" specs/tech-stack.md`) | The three lines are present in the PR's diff, and `mission.md` still says that ActivityWatch data never leaves the machine. |

## Local check

After implementation, step 6 of `plan.md` is run on the author's machine with the real
deployment and three invented notes. The PR states only whether the second `sync` made no
embedding call and whether the expected note ranked first.

## Gate

All pass:

```
.venv/Scripts/ruff check .
.venv/Scripts/ruff format --check .
.venv/Scripts/mypy
.venv/Scripts/pytest -x -q
```
