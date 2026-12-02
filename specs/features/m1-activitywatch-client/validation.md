# Validation: ActivityWatch client

Test files: `tests/test_activitywatch_client.py` (C), `tests/test_activitywatch_sites.py` (A),
`tests/test_activitywatch_sessions.py` (S), `tests/test_activitywatch_models.py` (M). HTTP is
simulated with `httpx.MockTransport`. Durations use the default thresholds unless stated.

| Req | Check | Expected result |
|---|---|---|
| R1 | C `test_accepts_loopback_urls`, `test_rejects_non_loopback_urls` | The three hosts are accepted. Remote host, `https`, user info and `localhost.example.com` raise `ValueError` with zero requests. |
| R2 | C `test_ignores_environment_proxies`, `test_does_not_follow_redirects` | With proxy variables set, the internal `httpx` client has `trust_env` false. A 302 raises `ActivityWatchResponseError` after one request. |
| R3 | C `test_only_host_name_is_retained` | User info, port, path, query and fragment are absent from every returned object; the host is lower case. `chrome:`, `file:` and malformed URLs give no domain and do not fail. |
| R4 | C `test_selects_most_recent_window_bucket` | Expected bucket for different dates, missing `last_updated` and ties, in either response order; other prefixes are ignored. |
| R5 | C `test_bucket_id_override_wins` | The older requested bucket is returned. |
| R6 | C `test_missing_window_bucket_raises` | `WindowBucketNotFoundError` for no candidate, an unknown id and an id with another prefix. |
| R7 | C `test_rejects_invalid_range` | For both fetch methods, naive, equal and reversed bounds raise `ValueError` with zero requests. |
| R8 | C `test_events_request_shape` | One events request with UTC `start` and `end` and `limit=-1`; an id containing `/`, `?` and `#` stays one encoded path segment. |
| R9 | C `test_timestamps_are_normalised_to_utc`; M `test_models_normalise_to_utc` | A `+02:00` input yields the same instant with zero UTC offset. |
| R10 | C `test_clips_and_sorts_events`, `test_empty_response` | Events crossing either bound are cut, outside ones removed, zero durations at `start` kept and at `end` removed; order is ascending. |
| R11 | C `test_reads_all_web_buckets_of_browser`, `test_no_web_bucket` | Ids with and without suffix are read, another browser and a longer browser name are not; the range is widened and nothing is clipped; `bucket_count` matches. With no bucket the result is empty. |
| R12 | C `test_invalid_events_are_skipped_and_counted`, `test_only_invalid_events_raises`, `test_extra_fields_are_ignored` | For window and web events, each invalid case mixed with valid ones keeps the valid ones and adds one to `invalid_events`. Only invalid events raise `ActivityWatchResponseError`. Extra fields pass. |
| R13 | C `test_timeouts_raise_domain_error`, `test_timeout_is_applied` | Connect and read timeouts raise `ActivityWatchTimeoutError`; requests carry 5 s by default and the configured value otherwise. |
| R14 | C `test_transport_failures_raise_unavailable` | `ConnectError`, `ReadError` and `RemoteProtocolError` raise `ActivityWatchUnavailableError`. |
| R15 | C `test_invalid_responses_raise` | Every case of R15 raises `ActivityWatchResponseError`, for window and web requests. |
| R16 | C `test_failed_requests_are_not_retried` | A timeout, a connection failure and a 500 each produce one attempt for the failing request. |
| R17 | C `test_errors_do_not_expose_recorded_values` | For each failure type, marker strings placed in the bucket id, hostname, app, title, URL and body are absent from `str`, `repr`, `vars` and the formatted traceback; `__cause__` and `__context__` are `None`. |
| R18 | M `test_model_repr_hides_recorded_values` | Marker strings are absent from `repr` and `str` of every model, nested ones included. |
| R19 | A `test_only_browser_events_receive_a_domain` | Other apps are unchanged even with a matching web event; count, times and durations are preserved. |
| R20 | A `test_candidate_rules`, `test_tolerance_boundary` | Exact title and ` - ` suffix match. A bare prefix, incognito, no domain and empty title do not. 5 s apart matches on either side, more does not. |
| R21 | A `test_longest_title_wins`, `test_ambiguous_sites_give_no_domain` | The longer title decides. Equal titles on two sites give no domain; on one site they give it. |
| R22 | A `test_domain_is_taken_from_identical_neighbour`, `test_domain_inheritance_limits` | An unmatched event next to a matched one with the same title receives its domain. Different title, an event in between, a larger gap, conflicting neighbours, a chain and an ambiguous event give none. |
| R23 | A `test_unmatched_duration` | Equals the summed durations of browser events without a domain, including with no web events. |
| R24 | A `test_attribution_is_independent_of_input_order` | All permutations give equal results in the stated order. |
| R25 | S `test_sessions_are_per_page_by_default`, `test_grouped_sites`, `test_most_specific_group_wins` | By default each domain and title is separate. A listed site joins its pages and subdomains, ignoring case, but not a look-alike such as `notexample.com` for `example.com`. Other sites and apps stay unchanged. |
| R26 | S `test_result_is_independent_of_input_order`, `test_overlaps_are_trimmed` | All permutations, including equal timestamps, give equal results; overlapping and contained events do not count time twice. |
| R27 | S `test_fragmented_activity_survives`, `test_noise_threshold_boundary`, `test_segment_gap_boundary` | Many adjacent identical events of 1 s form one kept visit. With `min_visit` zero, 5 s is kept and less is removed. A gap of 5 s merges, a longer one does not. |
| R28 | S `test_short_interruption_does_not_split_visit`, `test_longer_interruption_splits_visit`, `test_min_visit_boundary`, `test_grouping_applies_before_thresholds` | A 15 s, B 2 s, A 15 s gives one A visit with 30 s active over 32 s. With B 10 s nothing is kept. 20 s is kept and less is removed. Ten pages of 3 s on a grouped site give one visit of 30 s; ungrouped, none. |
| R29 | S `test_alternating_activities_give_overlapping_sessions`, `test_short_visit_does_not_restart_interval`, `test_max_gap_boundary` | A 5 min, B 8 min, A 2 min gives A with 7 min active and B with 8 min. With only an 8 s return to A inside a 13 min absence, A gives two sessions and B one. 600 s joins, more splits. |
| R30 | S `test_session_ends_at_last_kept_visit` | A 5 min followed by B 25 min gives an A session ending after 5 min. `start`, `end`, `visits`, `active_duration` and session order match. |
| R31 | S `test_page_times` | A grouped session lists each title once, in order of first appearance, with correct totals; a per-page session has one page. |
| R32 | S `test_discarded_totals_balance`, `test_rapid_alternation_is_reported_as_discarded` | The equality holds with overlaps and zero durations. Alternation of 15 s stays gives no session, with the full time and the number of stays as discarded. |
| R33 | C `test_rejects_negative_margin`, A `test_rejects_negative_tolerance`, S `test_rejects_negative_thresholds` | `ValueError` for each parameter. |
| R34 | `.venv/Scripts/pytest -x -q` with ActivityWatch closed, plus an autouse fixture in C that fails on socket connection | All tests pass. |

## Local check

After implementation, step 5 of `plan.md` is run on the author's machine. The PR states only
whether it passed.

## Gate

All pass:

```
.venv/Scripts/ruff check .
.venv/Scripts/ruff format --check .
.venv/Scripts/mypy
.venv/Scripts/pytest -x -q
```
