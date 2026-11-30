# Tests

Run: `.venv/Scripts/pytest -x -q` · In CI: not yet, the repository has no workflow ·
Map check: `python scripts/check_tests_map.py`

The ActivityWatch tests use invented data and replace the local server with fixed HTTP replies, so
a green run does not show that a real server answers that way or that the assigned sites are right.

## Properties

### P1 — The client connects only to ActivityWatch on this machine, without proxies or redirects

- `test_accepts_loopback_urls` — the three local host names are accepted *(edge)*
- `test_rejects_non_loopback_urls` — other hosts, `https` and user info are refused before any request *(edge)*
- `test_ignores_environment_proxies` — the HTTP client is set to ignore proxy variables
- `test_does_not_follow_redirects` — a redirect is an error after one request *(edge)*
- `test_events_request_shape` — a bucket id cannot change the request path *(edge)*

### P2 — Of a web address only the site name is kept

- `test_only_host_name_is_retained` — everything but the host is dropped, other addresses give no site *(edge)*

### P3 — Errors and printed objects show no titles, apps, sites or bucket names

- `test_errors_do_not_expose_recorded_values` — no error text, attribute or traceback quotes them *(edge)*
- `test_model_repr_hides_recorded_values` — printing any model, nested ones included, hides them
- `test_unencodable_bucket_id_stays_one_request` — a malformed bucket id raises no error that would quote it *(edge)*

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

## Other checks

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

Repository: `test_private_data_is_ignored`, `test_same_named_source_directory_is_tracked`,
`test_subpackage_is_importable`, `test_map_names_every_test`,
`test_map_check_reads_first_capture_group`.

## Not covered

- A real ActivityWatch server and the quality of site assignment: checked by hand on the author's
  machine (step 5 of the `activitywatch-client` plan), with results kept on that machine.
- Network blocking is enforced only in `tests/test_activitywatch_client.py`.

## Mutation check

2026-11-28 · files: `client.py`, `sites.py`, `sessions.py`, `models.py` in
`src/cognitive_agent/ingestion/` · 32 hand-made mutations, 30 caught on the first run.

Survivors, both caught after the change:

- `client.py`, web bucket filter reduced to a bare prefix → the test now uses a browser name that
  really starts with `chrome`.
- `sites.py`, a neighbour's given domain passed on → added `test_given_domain_is_not_passed_on`.
