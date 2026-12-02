# Requirements: ActivityWatch client

"Recorded values" are bucket ids, hostnames, app names, titles, URLs, domains and raw response
content.

## Connection and privacy

- **R1** The client accepts only `http` base URLs whose host is `localhost`, `127.0.0.1` or `::1`,
  without user info. Any other URL raises `ValueError` before any request.
- **R2** Proxy settings from the environment have no effect, and redirects are not followed.
- **R3** From a URL only the host name is retained, in lower case. URLs that are not `http` or
  `https`, or have no host, give no domain. No returned object holds any other part of a URL.

## Window bucket discovery

- **R4** Only buckets whose id starts with `aw-watcher-window_` are candidates. The one with the
  latest `last_updated` is selected. Buckets without it rank below those with it and are ordered by
  latest `created`; remaining ties go to the greatest id. The order of the response has no effect.
- **R5** A given `bucket_id` selects that candidate regardless of dates.
- **R6** No candidate, or a `bucket_id` that matches none, raises `WindowBucketNotFoundError`.

## Event retrieval

- **R7** `start` and `end` must be timezone-aware with `start < end`; otherwise `ValueError` is
  raised before any request.
- **R8** Window events come from one events request to the selected bucket, with no result limit,
  sending `start` and `end` in UTC. A bucket id cannot change the path structure of a request.
- **R9** All returned timestamps are in UTC, whatever offset the input uses.
- **R10** Window events are clipped to `[start, end]` and returned oldest first. An event with
  positive duration is kept only if its clipped duration is positive; a zero-duration event is kept
  only if `start <= timestamp < end`. An empty response gives no events.
- **R11** Web events come from every bucket whose id is `aw-watcher-web-<browser>`, alone or
  followed by `_` and any suffix, with one unlimited request each over the range widened by
  `margin` (default 5 s) on both sides. They are not clipped. `bucket_count` is the number of
  matching buckets; with none, the result is empty and no error is raised.
- **R12** An invalid event is skipped and counted in `invalid_events`, which covers the whole
  response. An event is invalid if it is not an object, its timestamp is missing, unparsable or
  naive, or its duration is missing, negative or non-finite, or its UTC timestamp or its end
  cannot be represented; a window event also if `app` or `title` is missing or not a string; a web
  event also if `url` or `title` is missing or not a string, or `incognito` is missing or not a
  boolean. Unknown extra fields are ignored. A non-empty response with no valid event raises
  `ActivityWatchResponseError`.

## Failures

- **R13** A timeout while connecting or exchanging data raises `ActivityWatchTimeoutError`. The
  timeout defaults to 5 s and is configurable.
- **R14** A refused connection or any other transport failure raises
  `ActivityWatchUnavailableError`.
- **R15** A non-2xx status, invalid JSON, a bucket response that is not an object, an invalid
  window candidate bucket or an events response that is not a list raises
  `ActivityWatchResponseError`. This also applies to web requests.
- **R16** A failed request is not retried.
- **R17** All errors of R6 and R12 to R15 derive from `ActivityWatchError`. No recorded value
  appears in their `str`, `repr`, attributes or formatted traceback, and neither `__cause__` nor
  `__context__` holds an underlying exception.
- **R18** The `repr` and `str` of all models, including nested ones, show no bucket id, app name,
  title or domain.

## Site attribution

- **R19** Only window events whose app equals `browser_app` can receive a domain. All others are
  returned unchanged. No event's time or duration changes and no event is added or removed.
- **R20** A web event is a candidate for a window event if it is not incognito, has a domain and a
  non-empty title, the window title equals that title or starts with it followed by ` - `, and the
  two closed intervals are at most `tolerance` (default 5 s) apart.
- **R21** Among candidates, only those with the longest title count. If they name one domain, the
  window event receives it. If they name several, it is returned without a domain, even if the
  input event already had one.
- **R22** A browser event with no candidate receives the domain of a directly adjacent browser
  event with the identical title that got one through R21, if the gap between them is at most
  `tolerance`. If the neighbours on both sides give different domains, it receives none. A domain
  received this way is not passed on, and an ambiguous event receives none.
- **R23** `unmatched_duration` is the total duration of browser events left without a domain.
- **R24** The result does not depend on the order of either input and is returned in the order of
  R26.

## Aggregation

- **R25** The key of an event whose domain equals, or is a subdomain of, an entry in
  `grouped_sites` is `(app, entry)`; the longest matching entry wins and comparison ignores case.
  Every other key is `(app, domain, title)`, with app and title compared exactly. `grouped_sites`
  is empty by default.
- **R26** The result does not depend on input order. Events are processed by timestamp, then
  duration, app, title and domain. Where an event overlaps the next one, it is cut at the next
  one's start.
- **R27** Segments: neighbouring events with the same key are merged if the gap from the previous
  end to the next start is at most `noise_threshold` (default 5 s). Segments with an active
  duration strictly below `noise_threshold` are removed.
- **R28** Visits: segments with the same key that are neighbours after that removal are merged
  under the same gap rule. Visits with an active duration strictly below `min_visit` (default 20 s)
  are removed.
- **R29** Sessions: kept visits with the same key form one session while the gap from the end of one
  to the start of the next is at most `max_gap` (default 600 s), whatever lies between. Removed
  segments and visits neither extend a session nor restart this interval.
- **R30** A session lists its kept visits oldest first. `start` is the start of the first, `end` the
  end of the last. The `active_duration` of a visit or session is the sum of its event durations,
  so gaps do not count. Sessions are returned by `start` and may overlap each other.
- **R31** `pages` gives the active time of each title within the kept visits, in order of first
  appearance, and adds up to the session's `active_duration`. A grouped session has the matched
  entry in lower case as `domain` and no `title`. Any other session has the domain and title of
  its key and exactly one page.
- **R32** `discarded_duration` is the active time removed by R27 and R28, and `discarded_count` the
  number of segments and visits removed. The sum of the sessions' `active_duration` plus
  `discarded_duration` equals the total event duration after the trimming of R26.
- **R33** A negative `margin`, `tolerance`, `noise_threshold`, `min_visit` or `max_gap` raises
  `ValueError`.

## Tests

- **R34** The test suite makes no network connection and passes with ActivityWatch closed.

## Out of scope

- LLM classification or summarisation.
- Reading page or window content.
- Idle detection through `aw-watcher-afk`.
- Title normalisation.
- Chrome tab groups, label rules and grouping by URL path.
- A configuration file or interface for `grouped_sites`.
- Several browsers in one call, and verified support for browsers other than Chrome.
- Merging events from several window buckets.
- Persisting events or sessions, CLI, reports, logging configuration.
- Retries and polling.
- A common interface across sources.
- Changes to ActivityWatch or its watchers.
