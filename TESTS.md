# Tests

Run: `.venv/Scripts/pytest -x -q` · In CI: not yet, the repository has no workflow ·
Map check: `python scripts/check_tests_map.py`

All tests use invented data. The ActivityWatch tests replace the local server with fixed HTTP
replies, so a green run does not show that a real server answers that way or that the assigned
sites are right.

Put a test under an existing property when one covers it; "Pull requests" in `AGENTS.md` says what
deserves a new one.

## Properties

### P1 — The client connects only to ActivityWatch on this machine, without proxies or redirects

- `test_accepts_loopback_urls` — the three local host names are accepted *(edge)*
- `test_rejects_non_loopback_urls` — other hosts, `https` and user info are refused before any request *(edge)*
- `test_ignores_environment_proxies` — the HTTP client is set to ignore proxy variables
- `test_does_not_follow_redirects` — a redirect is an error after one request *(edge)*
- `test_events_request_shape` — a bucket id cannot change the request path *(edge)*

### P2 — Of a web address only the site name is kept

- `test_only_host_name_is_retained` — everything but the host is dropped, other addresses give no site *(edge)*

### P3 — Errors and printed objects show no recorded data or inbox text, and ingestion writes no logs

- `test_errors_do_not_expose_recorded_values` — no error text, attribute or traceback quotes them *(edge)*
- `test_model_repr_hides_recorded_values` — printing any model, nested ones included, hides them
- `test_unencodable_bucket_id_stays_one_request` — a malformed bucket id raises no error that would quote it *(edge)*
- `test_errors_do_not_quote_content` — text from read and skipped inbox files appears in no error or printed object *(edge)*
- `test_no_logs_are_written` — reading and skipping inbox files logs nothing

### P4 — No stretch of time is counted twice

- `test_overlaps_are_trimmed` — overlapping and contained events *(edge)*
- `test_alternating_activities_give_overlapping_sessions` — session spans overlap, active time does not
- `test_short_interruption_does_not_split_visit` — the interruption is not added to the active time

### P5 — Time in sessions plus discarded time equals the input time once overlaps are removed

- `test_discarded_totals_balance` — overlaps and zero durations *(edge)*
- `test_rapid_alternation_is_reported_as_discarded` — fast switching is lost but reported *(edge)*
- `test_empty_input` — nothing in, nothing out *(edge)*

### P6 — When the site is ambiguous, the event gets none

- `test_ambiguous_sites_give_no_domain` — same title on two sites *(edge)*
- `test_ambiguous_match_drops_given_domain` — a site the event already had is removed too *(edge)*
- `test_domain_inheritance_limits` — neighbours that disagree, are far or different pass no site *(edge)*
- `test_given_domain_is_not_passed_on` — only a site found by a match passes to a neighbour *(edge)*

### P7 — For the same data, its order changes neither the sites nor the sessions

- `test_attribution_is_independent_of_input_order` — all orders give the same sites
- `test_result_is_independent_of_input_order` — all orders give the same sessions, equal times included *(edge)*

### P8 — A failing ActivityWatch gives a specific error without retries, one bad event blocks nothing

- `test_timeouts_raise_domain_error` — every kind of timeout *(edge)*
- `test_timeout_is_applied` — requests carry the default or configured timeout
- `test_transport_failures_raise_unavailable` — refused or broken connection *(edge)*
- `test_invalid_responses_raise` — error status, broken or deeply nested JSON *(edge)*
- `test_unexpected_response_shapes_raise` — valid JSON of the wrong shape *(edge)*
- `test_invalid_window_bucket_raises` — a malformed window bucket *(edge)*
- `test_oversized_bucket_id_raises_domain_error` — an id too long for a request, not quoted *(edge)*
- `test_missing_window_bucket_raises` — no matching window bucket *(edge)*
- `test_failed_requests_are_not_retried` — one attempt per failing request *(edge)*
- `test_invalid_events_are_skipped_and_counted` — bad events are counted, good ones kept *(edge)*
- `test_invalid_events_outside_the_range_are_counted` — also outside the requested range *(edge)*
- `test_only_invalid_events_raises` — a response with no usable event is an error *(edge)*
- `test_extra_fields_are_ignored` — unknown fields do no harm

### P9 — Activity that is too short is discarded, and one resumed within ten minutes stays in one session

- `test_noise_threshold_boundary` — a fragment just under 5 seconds is removed *(edge)*
- `test_min_visit_boundary` — a visit just under 20 seconds is removed *(edge)*
- `test_segment_gap_boundary` — how far apart two pieces can be and still count as one *(edge)*
- `test_fragmented_activity_survives` — many one-second events add up to a kept visit *(edge)*
- `test_longer_interruption_splits_visit` — two short stays around a longer break are both lost *(edge)*
- `test_max_gap_boundary` — ten minutes joins, longer splits *(edge)*
- `test_short_visit_does_not_restart_interval` — a discarded return does not extend the ten minutes *(edge)*
- `test_session_ends_at_last_kept_visit` — time spent elsewhere does not lengthen a session

### P10 — Reading the inbox stays inside `inbox/`, changes nothing and uses no network

The inbox and section tests all run with network connections blocked.

- `test_skips_links` — a file link and a folder junction to outside files are not followed *(edge)*
- `test_skips_hidden_entries` — hidden files and the content of hidden folders are not read *(edge)*
- `test_inbox_is_unchanged` — same files, bytes and modification times after a call *(edge)*

### P11 — Every examined file ends in a text or in the skipped list, and a bad one blocks no other

A hidden or unreadable folder is listed once, without its files.

- `test_every_file_is_listed_exactly_once` — good, duplicate and every kind of bad file together
- `test_selects_supported_files` — `.md` and `.txt` in any case and folder are read, others are listed
- `test_decoding_failures_are_skipped` — not UTF-8 or cannot be opened *(edge)*
- `test_unlistable_folder_is_skipped` — a folder that cannot be opened *(edge)*
- `test_unclassifiable_entry_is_skipped` — an entry whose kind cannot be asked *(edge)*
- `test_malformed_headers_are_skipped` — unclosed header, stray line, repeated key, bad value or date *(edge)*
- `test_empty_after_cleaning_is_skipped` — nothing left once blank and invisible characters go *(edge)*
- `test_missing_root_raises` — no inbox folder, or a file in its place, is an error *(edge)*

### P12 — Every text has a source, a date in UTC and a title, from the header or else the file

- `test_header_is_parsed` — both date forms, either line ending, header kept out of the body
- `test_header_fallbacks` — path, modification time, first heading or file name, key by key *(edge)*
- `test_other_header_keys_are_ignored` — further keys with indented values and lists change nothing *(edge)*
- `test_quotes_around_header_values_are_removed` — one matching pair only *(edge)*

### P13 — Cleaning changes only spacing, invisible characters and accent encoding

Inside code blocks only line endings change, and cleaning twice gives the same result.

- `test_cleaning_rules` — one input and output pair for each rule
- `test_only_a_matching_fence_closes_a_block` — shorter, different, indented or with invisible characters *(edge)*
- `test_code_blocks_are_untouched` — kinds of fences, indented ones and false closing lines *(edge)*
- `test_unclosed_code_block_reaches_the_end` — nothing after an unclosed fence is touched *(edge)*
- `test_closing_fence_is_read_after_nfc` — a closing line that NFC turns into backticks *(edge)*
- `test_cleaning_is_stable` — random inputs: stable, and no visible character lost or added *(edge)*

### P14 — Files with the same cleaned body give one text, and the same inbox the same result

- `test_identical_texts_are_merged` — header excluded; the first path wins and all files are listed
- `test_result_is_repeatable` — two calls give equal results

### P15 — Every section fits the limit, and the sections in order rebuild the cleaned text

- `test_sections_rebuild_body` — random bodies and limits *(edge)*
- `test_split_priority` — headings, then paragraphs, sentences, lines and a hard cut *(edge)*
- `test_short_body_is_one_section` — a body exactly at the limit is not cut *(edge)*
- `test_default_limit_is_8000` — the limit used when none is given *(edge)*
- `test_rejects_small_limit` — a limit under 1000 is refused *(edge)*

### P16 — Each section carries its headings and, after a forced cut, the previous sentences apart

- `test_heading_paths` — enclosing headings, and none before the first one
- `test_code_headings_do_not_cut` — a `#` line inside code is no heading *(edge)*
- `test_context_after_forced_cut` — the last two sentences of the previous section
- `test_long_context_is_shortened_from_the_start` — at most 300 characters, the latest ones *(edge)*
- `test_context_after_every_forced_cut` — also when a cut falls inside a word *(edge)*
- `test_no_context_at_headings` — none at the start or before a heading *(edge)*

### P17 — Forbidden Git commands are refused in the covered forms, and a worktree started from a wrong base is reported

All these tests use throwaway repositories.

- `test_guard_blocks_creation_from_feature_branch` — no explicit base on a feature branch, also after an unsure switch *(edge)*
- `test_guard_blocks_another_base_while_on_main` — a named base other than `main` *(edge)*
- `test_guard_allows_creation_from_main` — no base named while on `main`
- `test_guard_allows_main_as_explicit_base` — `main` or `origin/main` named from a feature branch
- `test_guard_blocks_commit_on_main` — also behind prefixes and after an unsure switch *(edge)*
- `test_guard_blocks_commit_on_master` — `master` is protected too
- `test_guard_blocks_other_commits_on_main` — merge, revert and cherry-pick *(edge)*
- `test_guard_allows_updates_of_main_without_commit` — pull, fast-forward and aborts *(edge)*
- `test_guard_allows_other_commits_on_a_feature` — merge and cherry-pick elsewhere
- `test_guard_blocks_push_from_main` — no branch named while on `main` *(edge)*
- `test_guard_blocks_push_naming_main` — every way of naming it as destination *(edge)*
- `test_guard_blocks_force_push_to_main` — force options and a `+` before the branch
- `test_guard_blocks_hard_reset` — also shortened, chained or split over lines *(edge)*
- `test_guard_blocks_forced_clean` — any forced clean
- `test_guard_allows_safe_commands` — look-alikes, quoted text and heredocs pass *(edge)*
- `test_guard_follows_directory_changes` — the branch is read where Git will run
- `test_guard_reads_the_branch_of_the_target_directory` — a feature folder entered from `main`
- `test_guard_keeps_the_old_branch_after_an_unchained_cd` — the move may have failed *(edge)*
- `test_guard_looks_inside_nested_shells` — another shell, `eval` and quoted substitutions *(edge)*
- `test_guard_looks_inside_powershell_expressions` — the PowerShell forms of the same *(edge)*
- `test_guard_keeps_the_simulated_branch_in_a_nested_shell` — an earlier switch still counts
- `test_guard_looks_past_timeout` — Git started through `timeout` or `xargs` *(edge)*
- `test_guard_expands_configured_aliases` — plain, shell and chained aliases *(edge)*
- `test_guard_stops_on_a_recursive_alias` — an alias naming itself ends the check *(edge)*
- `test_guard_blocks_inline_aliases` — an alias defined in the command itself
- `test_guard_is_not_blinded_by_comments` — apostrophes and `#` do not hide later commands *(edge)*
- `test_guard_ignores_comments` — commented text blocks nothing *(edge)*
- `test_guard_sees_comments_after_an_escaped_quote` — an escaped quote opens no text *(edge)*
- `test_guard_reads_powershell_block_comments` — hidden and commented commands *(edge)*
- `test_guard_checks_powershell_commands` — PowerShell syntax and paths
- `test_guard_ignores_powershell_here_strings` — their text is not run *(edge)*
- `test_guard_checks_assigned_powershell_output` — output kept in a variable *(edge)*
- `test_guard_blocks_unreadable_git_commands` — unbalanced quotes are refused *(edge)*
- `test_guard_allows_unreadable_commands_without_git` — other commands pass *(edge)*
- `test_guard_allows_payload_without_command` — input without a command blocks nothing *(edge)*
- `test_worktree_check_warns_about_branch_from_a_feature` — created from another branch
- `test_worktree_check_warns_about_existing_stacked_branch` — no creation record *(edge)*
- `test_worktree_check_warns_about_detached_commit_off_main` — no branch, commit not on `main`
- `test_worktree_check_warns_when_main_is_missing` — nothing to compare with *(edge)*
- `test_worktree_check_accepts_branch_from_main` — local or remote `main`
- `test_worktree_check_accepts_branch_after_main_moves` — a newer `main` raises no warning *(edge)*
- `test_worktree_check_accepts_a_branch_with_a_child` — a branch created from it raises none *(edge)*
- `test_worktree_check_accepts_main_itself` — a detached `main`
- `test_worktree_check_accepts_own_remote_branch` — resuming its own pushed work *(edge)*
- `test_worktree_check_is_silent_in_main_checkout` — only linked worktrees are checked
- `test_worktree_check_is_silent_outside_a_repository` — no repository, no output *(edge)*

### P18 — Reading notes stays in `notes/` and leaves them unchanged, and nothing shows note text, a question or the key

Azure is reached only over `https`, without proxies or redirects. All these tests run with network
connections blocked, and Azure is replaced by fixed replies.

- `test_notes_follow_inbox_reading_rules` — the same files, skip reasons, headers and fallbacks as the inbox *(edge)*
- `test_missing_notes_root_raises` — no folder, or a file in its place, is an error *(edge)*
- `test_identical_bodies_stay_two_notes` — unlike inbox texts, two files are two notes *(edge)*
- `test_notes_are_unchanged` — same files, bytes and modification times after reading *(edge)*
- `test_config_errors_name_the_variable` — a missing or empty variable is named, never its value *(edge)*
- `test_insecure_endpoint_is_refused_without_quoting_it` — an `http` address is an error that does not repeat it *(edge)*
- `test_request_shape` — address, key header, deployment name and input order
- `test_proxies_and_redirects_are_not_used` — proxy variables ignored, a redirect is an error after one request *(edge)*
- `test_errors_do_not_quote_text_or_key` — no error, traceback or printed embedder shows them *(edge)*
- `test_errors_and_reprs_hide_content` — no index result, error or printed object shows them *(edge)*
- `test_index_writes_no_logs` — sync, search and rebuild log nothing

### P19 — A passing failure of Azure is tried at most three times in all, any other failure stops at once

- `test_transient_errors_are_retried` — 429, 503, timeout and refused connection, waits of 1 and 2 seconds *(edge)*
- `test_retries_are_bounded` — three attempts, then an unavailable error *(edge)*
- `test_protocol_and_decoding_errors_are_not_retried` — a broken exchange or an undecodable reply stops at once *(edge)*
- `test_other_errors_are_not_retried` — 400, 401, 404, a reply of the wrong shape or with too few vectors *(edge)*

### P20 — The index holds exactly the sections of the notes, `sync` embeds only what is missing, and a change of card fields other than `takeaway` costs no call

- `test_point_ids_depend_on_model_path_and_text` — any change of the three gives another id *(edge)*
- `test_ids_are_stable_across_runs` — a fixed input gives a fixed id
- `test_point_payload` — the stored fields and the text that is embedded
- `test_sync_embeds_only_new_sections` — editing one section embeds and replaces that one only *(edge)*
- `test_second_sync_makes_no_calls` — unchanged notes cost nothing
- `test_identical_sections_in_a_note_are_one_point` — equal text under equal headings is one point, the first one kept *(edge)*
- `test_changed_metadata_is_refreshed_without_embedding` — a new source or date reaches search with no embedding call *(edge)*
- `test_section_numbers_follow_inserted_sections` — a section inserted before the others moves their numbers, not their vectors *(edge)*
- `test_removed_sections_are_deleted` — a deleted note leaves the index
- `test_sync_reports_skipped_files` — files that cannot be read are listed in the report
- `test_interrupted_sync_resumes` — a failure on the second batch keeps the first, the next run does the rest *(edge)*
- `test_size_change_between_batches_keeps_finished_batches` — a service that changes vector size mid-run is a failure like any other *(edge)*
- `test_model_change_replaces_points` — another model name replaces every point
- `test_size_mismatch_stops_sync` — vectors of another size change nothing and ask for a rebuild *(edge)*
- `test_rebuild_matches_notes` — after stale points and a wrong vector size, only current sections remain *(edge)*
- `test_rebuild_without_index_directory` — works before any index exists *(edge)*
- `test_takeaway_is_embedded` — with and without a heading path and a takeaway
- `test_field_change_needs_no_embedding` — a new category, type or validity reaches search with no call *(edge)*
- `test_m2b_index_is_brought_up_to_date` — an older index is searched, then filled with no call *(edge)*

### P21 — Search returns the closest sections first, with what is needed to find the passage, and a filter returns only sections that match it

- `test_search_orders_by_similarity` — constructed vectors, scores in falling order
- `test_search_limit_and_fields` — the cap and every field
- `test_search_rejects_bad_arguments` — a blank question or a limit below 1 spends no call *(edge)*
- `test_search_with_another_vector_size_asks_for_rebuild` — a question embedded by another model is refused *(edge)*
- `test_search_before_sync_after_a_model_change_asks_for_sync` — vectors of another model are never compared *(edge)*
- `test_search_empty_index` — no index, or an empty one, gives nothing *(edge)*
- `test_hits_carry_card_fields` — each hit has the four fields and the links
- `test_search_filters_by_category_and_type` — each filter, both, and an unknown type
- `test_unknown_category_is_refused` — no call is spent on it *(edge)*
- `test_search_command_filters_and_shows_fields` — the same from the command line

### P22 — The command line ends with 0, 1 for a failure with one line of message, or 2 for wrong use

- `test_sync_rebuild_search_output` — the summary of each command and the order of hits
- `test_search_without_matches_says_so` — an empty answer is stated
- `test_failures_exit_one_without_traceback` — missing folder, embedding failure, missing setting, bad limit *(edge)*
- `test_unusable_index_folder_exits_one_without_traceback` — a file in place of the folder, and a folder held by another process *(edge)*
- `test_usage_errors_exit_two` — no command, no question, unknown command, limit that is not a number *(edge)*

### P23 — An inbox text is offered until it is marked as processed, or as duplicate of a text that is present

Each mark can be removed, and the two kinds of mark can be reset independently.

- `test_everything_is_pending_without_a_record` — all texts in inbox order, nothing created *(edge)*
- `test_processed_text_is_not_pending` — also for a new reader, and marking twice writes nothing
- `test_marks_follow_content` — an edited body is offered again, a new title is not *(edge)*
- `test_duplicate_is_hidden_while_original_is_present` — with the original processed or not
- `test_duplicate_returns_when_original_is_gone` — original edited or removed, then back *(edge)*
- `test_duplicate_chains_are_accepted` — only the last original of a chain is offered
- `test_marks_can_be_listed_and_removed` — also for absent texts and missing marks *(edge)*
- `test_resets_are_independent` — each reset leaves the other kind as it was
- `test_reset_recovers_a_damaged_file` — a damaged file can still be reset *(edge)*
- `test_reset_removes_a_directory_only_when_empty` — in place of a file; one with content stays *(edge)*

### P24 — The record keeps only ids on this machine and shows no content, and an error leaves the previous state

All these tests run with network connections blocked.

- `test_unknown_text_cannot_be_marked_processed` — an id that is not in the inbox writes nothing *(edge)*
- `test_invalid_duplicate_marks_are_refused` — unknown id, itself, a loop or a second original *(edge)*
- `test_damaged_record_is_reported` — unreadable file, broken JSON, wrong shape, no id or a loop *(edge)*
- `test_failed_write_keeps_previous_content` — the old file stays when the replacement fails *(edge)*
- `test_only_the_record_directory_changes` — inbox and notes keep bytes and modification times
- `test_write_does_not_reuse_an_existing_file` — a link left in the record directory changes no note *(edge)*
- `test_record_holds_only_ids` — two files with ids and nothing else
- `test_default_record_directory` — `local/record`, which Git ignores
- `test_record_errors_do_not_quote_content` — neither file content nor the id passed in *(edge)*
- `test_record_writes_no_logs` — marks, resets and errors log nothing

### P25 — A capture is read back from the inbox with its link, minute, title and type hint

The capture tests run with network connections blocked and YouTube replaced by fixed answers.

- `test_capture_is_read_back` — with and without the optional values; a second capture replaces nothing *(edge)*
- `test_images_are_stored_by_content` — named by their bytes, a repeated one stored once
- `test_bad_link_or_minute_is_refused` — nothing is written *(edge)*
- `test_bad_image_is_refused` — missing, not an image or too large, and nothing is written *(edge)*
- `test_missing_video_is_refused` — a video that does not exist writes nothing *(edge)*
- `test_command_output_and_exit_codes` — a failed write leaves no file of the capture *(edge)*
- `test_linked_image_is_not_reused` — a link in place of a stored image stops the capture *(edge)*

### P26 — A capture without a transcript is still saved and says why

- `test_missing_transcript_still_saves` — no subtitles, refused or failed request *(edge)*
- `test_minutes_without_transcript_stay_apart` — two moments of one video stay two texts *(edge)*

### P27 — The same text captured with different images is one text holding all of them

- `test_same_text_joins_images` — the lists of identical files in path order, without repeats
- `test_invalid_image_entries_are_ignored` — only existing images under `figures/` are listed *(edge)*

### P28 — A note's card fields, type and links are read as written; a note that breaks the format is skipped and reported, while in the inbox a bad category is only ignored

- `test_note_fields_are_read` — the four values, with or without quotes
- `test_absent_note_fields_have_defaults` — `reference` and nothing else
- `test_invalid_note_fields_skip_the_note` — unknown, empty, repeated or spread over lines *(edge)*
- `test_links_are_read_from_the_body` — nothing from code, missing targets kept *(edge)*
- `test_inbox_category_is_read_leniently` — bad values are ignored, the first good file wins *(edge)*
- `test_builtin_types_have_their_sections` — the nine types and their sections
- `test_local_template_adds_a_type` — also with a BOM and Windows line endings
- `test_invalid_local_template_is_reported` — built-in name, bad name or bad content *(edge)*
- `test_templates_and_figures_are_not_notes` — neither indexed nor reported *(edge)*

### P29 — The code writes only valid cards, templates and images, only inside the notes and the history; a refused write changes nothing and shows no content

All the writing and history tests run with network connections blocked.

- `test_written_card_is_read_back` — quotes, blanks and look-alike headers survive *(edge)*
- `test_update_keeps_other_header_keys` — the note stays in its folder
- `test_invalid_cards_are_refused` — bad names, values and bodies write nothing *(edge)*
- `test_names_must_identify_one_note` — a taken, missing, repeated or unreadable name *(edge)*
- `test_card_sections_follow_the_template` — some sections, in order, with deeper headings
- `test_card_sections_outside_the_template_are_refused` — a note written by hand is still read *(edge)*
- `test_note_type_takes_any_body` — a type without sections
- `test_written_template_gives_a_type` — the new type is available
- `test_image_is_stored_by_hash` — a repeated image changes nothing, up to 10 MB *(edge)*
- `test_other_bytes_under_an_image_name_are_refused` — an altered image is not overwritten *(edge)*
- `test_invalid_templates_and_images_are_refused` — taken names, other formats, too large *(edge)*
- `test_writes_stay_inside_their_directories` — also with an altered history entry *(edge)*
- `test_links_are_not_written_through` — junctions in the notes and in the history *(edge)*
- `test_links_are_not_undone_through` — a link that appeared after the change *(edge)*
- `test_folders_above_a_relative_root_are_not_links` — a link higher up in the configured path *(edge)*
- `test_damaged_history_is_reported` — the entry is named and the notes stay *(edge)*
- `test_write_errors_do_not_quote_content` — no error, printed object or log *(edge)*

### P30 — A change happens whole or not at all, and undoing it restores the previous files without overwriting a later edit or removing something still in use

- `test_change_is_all_or_nothing` — a bad operation, a double write or a failed write *(edge)*
- `test_operations_of_a_change_see_each_other` — a card of a type created with it
- `test_changes_are_listed` — oldest first, with files and whether undone
- `test_undo_restores_previous_files` — BOM and Windows line endings come back; a copy is kept
- `test_undo_of_interrupted_change` — killed before, between and after the writes *(edge)*
- `test_undo_removes_staging_files_left_by_a_killed_run` — a run stopped without cleaning up *(edge)*
- `test_undo_ignores_a_file_it_would_not_remove` — an image already gone does not block it *(edge)*
- `test_refused_undo_touches_nothing` — unknown id, later edits, template or image in use *(edge)*
- `test_undo_removes_what_only_its_own_files_use` — use by the undone card does not count *(edge)*
- `test_undo_does_not_restore_a_card_without_its_template` — changes undone out of order *(edge)*
- `test_undo_restores_a_type_that_never_had_a_template` — a hand-written note comes back as it was *(edge)*

### P31 — An MCP client can search and read cards and show their figures, changes neither the notes nor the index, and reaches nothing else on disk

The server tests run with network connections blocked, except those that start it as a process.

- `test_client_lists_four_tools` — four tools, with the categories explained and note text called data
- `test_search_returns_hits_and_filters` — by closeness, by category and by type; only the question is embedded
- `test_search_limit_is_bounded` — from 1 to 20, 5 by default; a blank question spends no call *(edge)*
- `test_search_leaves_the_index_unchanged` — no index gives nothing; edited notes wait for `sync` *(edge)*
- `test_searches_made_together_all_answer` — twelve searches sent at once to one server *(edge)*
- `test_read_card_with_linked_cards` — fields, body, linked cards one level deep and image names
- `test_unresolved_links_are_reported` — missing, repeated or unreadable targets *(edge)*
- `test_unknown_or_repeated_card_name_is_refused` — the name must match one readable card exactly *(edge)*
- `test_image_is_returned` — PNG and JPEG as image content
- `test_other_paths_are_not_served` — paths, links, other content and more than 10 MB *(edge)*
- `test_linked_figures_folder_is_not_served` — a junction as `figures/` *(edge)*

### P32 — The server's only write is a new file in `inbox/` that the inbox reader accepts; an invalid or failed save leaves no file, and nothing is overwritten

- `test_saved_text_is_read_back` — title, source, category and date; a look-alike header stays body *(edge)*
- `test_longest_text_is_saved` — exactly 200,000 characters *(edge)*
- `test_saving_never_overwrites` — the same text twice gives two files
- `test_invalid_save_writes_nothing` — blank or multi-line values, unknown category, blank, too long or broken text *(edge)*
- `test_save_refuses_links` — a junction as `inbox/` *(edge)*
- `test_interrupted_save_leaves_no_file` — the disk fills during the write *(edge)*

### P33 — Standard output carries only protocol messages, a failure gives a readable message while the other tools keep working, and no error or log shows note text, queries, saved text, images or keys

- `test_only_protocol_reaches_standard_output` — the server as a process, bad input included *(edge)*
- `test_errors_and_logs_show_no_content` — rejected arguments, expected failures and crashes *(edge)*
- `test_missing_settings_are_named` — project folder, `notes/`, `inbox/` and Azure variables *(edge)*
- `test_busy_index_is_reported` — the index held by another process *(edge)*

## Other checks

Hook registration: `test_hooks_run_in_a_worktree_without_its_own_venv`,
`test_hooks_prefer_the_venv_of_their_checkout`, `test_registered_hooks_exist`.

Reading events: `test_selects_most_recent_window_bucket`, `test_bucket_id_override_wins`, `test_rejects_invalid_range`,
`test_accepts_range_across_repeated_hour`, `test_rejects_range_reversed_by_repeated_hour`,
`test_timestamps_are_normalised_to_utc`, `test_models_normalise_to_utc`,
`test_clips_and_sorts_events`, `test_empty_response`, `test_reads_all_web_buckets_of_browser`,
`test_custom_browser_and_margin`, `test_no_web_bucket`.

Assigning sites: `test_only_browser_events_receive_a_domain`, `test_candidate_rules`,
`test_tolerance_boundary`, `test_longest_title_wins`,
`test_domain_is_taken_from_identical_neighbour`, `test_agreeing_neighbours_pass_their_domain`,
`test_unmatched_duration`, `test_custom_browser_app`.

Building sessions: `test_sessions_are_per_page_by_default`, `test_grouped_sites`,
`test_most_specific_group_wins`, `test_grouping_applies_before_thresholds`, `test_page_times`,
`test_pages_cover_every_kept_visit`.

Invalid parameters: `test_rejects_negative_margin`, `test_rejects_negative_tolerance`,
`test_rejects_negative_thresholds`.

Capturing: `test_link_forms_and_minutes`, `test_body_layout`, `test_transcript_choice`.

Reading notes: `test_notes_are_split_into_sections`, `test_notes_reject_small_limit`.

Calling Azure: `test_batches_of_64`.

Waiting: `test_sleep_is_reported_outside_the_retry_pause`, `test_sleep_is_reported_in_other_functions_of_the_same_file`, `test_event_wait_is_reported_everywhere`,
`test_no_file_waits_without_the_exception`.

Repository: `test_private_data_is_ignored`, `test_same_named_source_directory_is_tracked`,
`test_subpackage_is_importable`, `test_map_names_every_test`,
`test_map_check_reads_first_capture_group`, `test_no_test_module_declares_all`.

## Not covered

- The real YouTube subtitles library against YouTube: checked by hand by the author.
- A real ActivityWatch server and the quality of site assignment: checked by hand on the author's
  machine (step 5 of the `m1-activitywatch-client` plan), with results kept on that machine.
- Network blocking is enforced only in the client, inbox, cleaning, section, notes index, record, card
  and history tests.
- Two processes writing notes at once, and a file edited while a change is being written.
- Two processes writing the record at once can lose a mark.
- The real `inbox/`: only the counts are compared by hand (step 6 of the `m2a-inbox-ingestion` plan).
- A real Azure deployment and the quality of matches on real notes: checked by hand on the author's
  machine (step 6 of the `m2b-notes-index` plan), with only two outcomes kept.
- A corrupted index directory: only a collection of the wrong vector size is tested.
- File links and junctions are tested on Windows; elsewhere a folder symlink replaces the junction.
- A file or folder swapped for a link after it was listed and before it is opened is followed.
  Doing so takes write access to `inbox/` during a run.

- The Git guardrail reads command text and stops mistakes, not evasion: Git run by a script file or
  another program, or named through a variable, is not seen, a heredoc fed to a shell is skipped, and
  contradictory options such as `merge --ff-only --no-ff` are not resolved. Bash `$'...'` quotes
  and comments inside backticks can hide the commands that follow.
  After `timeout` or `xargs` only the first two words that may start a command are checked, the
  second without earlier branch switches.
  The worktree check trusts the branch creation record, so a later rebase onto another branch is
  not reported.

- The MCP server is tested with the SDK's client; a real client such as Claude Code is checked by
  hand by the author.

## Mutation check

2026-11-28 · files: `client.py`, `sites.py`, `sessions.py`, `models.py` in
`src/cognitive_agent/ingestion/` · 32 hand-made mutations, 30 caught on the first run.

Survivors, both caught after the change:

- `client.py`, web bucket filter reduced to a bare prefix → the test now uses a browser name that
  really starts with `chrome`.
- `sites.py`, a neighbour's given domain passed on → added `test_given_domain_is_not_passed_on`.

2026-11-30 · files: `inbox.py`, `markdown.py` in `ingestion/`, `cleaning.py`, `sections.py` in
`processing/`, code as in 01a132f · 29 hand-made mutations, 25 caught on the first
run.

Survivors, all caught after the change:

- `sections.py`, two comparisons with the limit moved by one → added two boundary cases to
  `test_split_priority`.
- `markdown.py`, any fence or any indentation closing a code block → added
  `test_only_a_matching_fence_closes_a_block`.

2026-11-30 · file: `inbox.py`, header parsing, code as in 7c22b0e · 14 mutations, 13 caught on the
first run. Three earlier ones no longer applied; the other 26 were run again and caught.

Survivor, caught after the change:

- `inbox.py`, a list line accepted without a space after the dash → added a case to
  `test_malformed_headers_are_skipped`.

2026-11-30 · files: `inbox.py`, `cleaning.py`, entry selection and fence reading after the pull
request review, code as in 50165e8 · 10 mutations, all caught.

2026-11-30 · files: `guard-git.py`, `check-worktree-base.py` in `.claude/hooks/` · 22 mutations on
the first version, 21 caught on the first run; 8 on the checks added after it, code as in 45be869,
all caught.

2026-11-30 · file: `guard-git.py`, checks added after the pull request review, code as in cf93335
(9 mutations, all caught) and then comment scanning and wrappers, as in 3f124ac (10 mutations,
7 caught on the first run; the 3 survivors are caught by new cases).

Survivor of the first run, caught after the change:

- `guard-git.py`, heredoc bodies kept → added an unquoted heredoc case to
  `test_guard_allows_safe_commands`.

2026-12-02 · files: `embedding.py`, `index.py`, `notes.py` in `processing/`, code not yet committed, on
top of 97e41f5 · 24 hand-made mutations, 19 caught on the first run, one did not apply.

Survivors of the first run:

- `embedding.py`, a 500 reply not retried → added 500 to `test_transient_errors_are_retried`.
- `index.py`, no check of the question's vector size → added
  `test_search_with_another_vector_size_asks_for_rebuild`.
- `index.py`, a repeated section overwriting the first → added
  `test_identical_sections_in_a_note_are_one_point`.
- `embedding.py`, wait of `attempt` replaced by `2 ** (attempt - 1)`: the same values for three
  attempts, so the simpler form is kept.
- `embedding.py`, any status from 400 up refused instead of any other than 200: only a 2xx or 3xx
  reply with a valid body would pass, which Azure does not send; left as it is.

2026-12-02 · file: `processing/record.py`, code not yet committed, on top of 6c8b559 · 16 hand-made
mutations, 15 caught on the first run.

Survivor, caught after the change:

- `record.py`, a second original replacing the first → the case in
  `test_invalid_duplicate_marks_are_refused` also closed a loop; it now closes none.

2026-12-02 · file: `processing/record.py`, again after the pull request review, code not yet
committed, on top of 0a66abe · 19 hand-made mutations, all caught.

2026-12-03 · files: `changes.py`, `cards.py` in `processing/`, code as in ba0b2b1 · 18 hand-made
mutations, 16 caught on the first run.

Survivors, both caught after the change:

- `changes.py`, use of an image checked only when a template is removed too → added the case of an
  image alone to `test_refused_undo_touches_nothing`.
- `cards.py`, a different file under the name of an image accepted → added
  `test_other_bytes_under_an_image_name_are_refused`.

2026-12-04 · files: `ingestion/saving.py`, `server/reading.py` and the containment of errors and logs
in `server/`, code as in 76d2b71 · 21 hand-made mutations, 20 applied at first, 15 caught on the
first run; the one that did not apply was run again and caught.

Survivors:

- `saving.py`, no check of a missing `inbox/`, and the length limit moved by one → the first test
  now asks for the exact message, and `test_longest_text_is_saved` was added.
- `reading.py`, any existing entry taken for an image → the test now asks for the exact message.
- `saving.py`, no check of the category, and `reading.py`, `ValueError` not caught: neither could be
  reached, so both were removed.
