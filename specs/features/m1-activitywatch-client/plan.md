# Plan: ActivityWatch client (M1, issue #1)

## Goal

Fetch window and browser events for a UTC-aware time range from the local ActivityWatch API and
aggregate them into work sessions. Fully local and deterministic.

## Approach

Three separate steps: `client.py` reads and validates events, `sites.py` assigns a site to browser
window events, `sessions.py` builds sessions. The last two are pure functions.

### Sites

Window events alone say **when** something was used. Web events only say **which site** a window
event belongs to, so a tab that is active while the browser has no focus adds no time. A web event
is a candidate when its title matches the window title and its time is within 5 s. Candidates that
name different sites leave the window event without a site.

### Session keys

| Window event | Key | Session |
|---|---|---|
| Site listed in `grouped_sites` | `(app, listed site)` | One per site, with the time of each page |
| Any other event | `(app, domain or none, title)` | One per page, or per window title outside the browser |

`grouped_sites` is empty by default and no site is named in the code. It is the starting point for
more flexible grouping rules later.

### Aggregation

1. **Segment:** events with the same key that follow each other. Segments below the noise threshold
   (5 s) are removed.
2. **Visit:** the remaining segments with the same key that are still next to each other. Visits
   below the minimum (20 s) are removed.
3. **Session:** visits at most `max_gap` (600 s) apart, whatever was used in between. Sessions can
   therefore overlap, for example video and notes.

Keys are assigned before the thresholds. A session ends where its last kept visit ends. `max_gap`
only decides whether two visits are joined, so nothing is subtracted afterwards.

## Modules (`src/cognitive_agent/ingestion/`)

All models are frozen Pydantic v2 models.

```python
# models.py
Bucket(id: str, created: AwareDatetime, last_updated: AwareDatetime | None)
WindowEvent(timestamp: AwareDatetime, duration: timedelta, app: str, title: str,
            domain: str | None = None)
WebEvent(timestamp: AwareDatetime, duration: timedelta, title: str, domain: str | None,
         incognito: bool)
FetchResult(events: tuple[WindowEvent, ...], invalid_events: int)
WebFetchResult(events: tuple[WebEvent, ...], invalid_events: int, bucket_count: int)
AttributionResult(events: tuple[WindowEvent, ...], unmatched_duration: timedelta)
PageTime(title: str, active_duration: timedelta)
Visit(start: datetime, end: datetime, active_duration: timedelta)
WorkSession(app: str, domain: str | None, title: str | None, start: datetime, end: datetime,
            active_duration: timedelta, visits: tuple[Visit, ...], pages: tuple[PageTime, ...])
AggregationResult(sessions: tuple[WorkSession, ...], discarded_duration: timedelta,
                  discarded_count: int)

# client.py
ActivityWatchClient(base_url: str = "http://localhost:5600/api/0/",
                    timeout_seconds: float = 5.0,
                    transport: httpx.BaseTransport | None = None)  # context manager
    find_window_bucket(bucket_id: str | None = None) -> Bucket
    fetch_events(start: datetime, end: datetime, bucket_id: str | None = None) -> FetchResult
    fetch_web_events(start: datetime, end: datetime, browser: str = "chrome",
                     margin: timedelta = timedelta(seconds=5)) -> WebFetchResult

# sites.py
attribute_sites(events: Iterable[WindowEvent], web_events: Iterable[WebEvent],
                *, browser_app: str = "chrome.exe",
                tolerance: timedelta = timedelta(seconds=5)) -> AttributionResult

# sessions.py
aggregate_sessions(events: Iterable[WindowEvent],
                   *, grouped_sites: frozenset[str] = frozenset(),
                   noise_threshold: timedelta = timedelta(seconds=5),
                   min_visit: timedelta = timedelta(seconds=20),
                   max_gap: timedelta = timedelta(seconds=600)) -> AggregationResult

# errors.py
ActivityWatchError
    ActivityWatchUnavailableError
    ActivityWatchTimeoutError
    ActivityWatchResponseError
    WindowBucketNotFoundError
```

Only Chrome is supported by default, the one browser checked locally. For another browser the
caller passes its bucket name and window app name, one browser per call.

## API shape

Field names and types observed on a local server:

- `GET buckets/` returns an object keyed by bucket id. Each value has `id`, `created`,
  `last_updated`, `type`, `client`, `hostname`, `name`, `data`.
- `GET buckets/{id}/events?start=&end=&limit=-1` returns objects with `id`, `timestamp`,
  `duration` (float seconds) and `data`, newest first.
- Window `data`: `app`, `title`. An event that begins before `start` is returned without being
  clipped. Zero durations occur.
- Web `data`: `url`, `title`, `audible`, `incognito`, `tabCount`.
- Web bucket ids are `aw-watcher-web-<browser>` with an optional `_<hostname>`. More than one can
  exist for one browser.

The scripts that observed events passed `start` and `limit=-1`, not `end`. Clipping on the client
makes the result independent of how the server treats `end`. Time alignment and title matching
between window and Chrome events were checked locally before this approach was adopted.

## Rejected alternatives

| Alternative | Reason |
|---|---|
| Take time from web events | A tab can be active while the browser has no focus. |
| Assign a site by time only | A neighbouring tab would be assigned too easily. |
| Pick one of several candidate sites | A missing site is better than a wrong one. |
| Correct a clock offset in code | None is needed. An offset would be investigated first. |
| One session per site by default | Chosen: one per page. Grouping is opt-in through `grouped_sites`. |
| Rules or code for a particular site | Grouping must work the same way for every site. |
| Chrome tab groups, label rules | Added only if grouping by site proves insufficient. |
| Group by app name | Would merge all sites in a browser. |
| Sessions made only of consecutive events | Switching between video and notes would split both. |
| A single threshold | A 2 s interruption between two 15 s stays would discard all 30 s. |
| Drop short events before merging | Loses a long activity that arrives split into many short events. |
| Assign short fragments to a neighbouring session | Keeps the time but attributes part of it arbitrarily. Reporting the discarded total makes the loss measurable. |
| Normalise titles before comparing | Page identity stays exact. |
| Intersect with `aw-watcher-afk` | Separate concern, and it marks reading or watching without input as idle. |
| Merge events from all window buckets | Concurrent buckets would count the same time twice. Web buckets add no time, so all are read. |
| Fail the whole call on one invalid event | One bad record would block the whole range. |
| Retry failed requests | A stored invalid event is expected to come back unchanged. After a transport failure the caller runs the call again. A delay would also need `sleep()`, which `AGENTS.md` and the edit hook restrict. |
| Common source interface now | Designed in M2, when a second source can validate it. |
| Third-party HTTP mocking library | `httpx.MockTransport` is enough. |

## Implementation steps

1. Add `pydantic>=2` to `[project].dependencies` in `pyproject.toml` and install it.
2. `errors.py`, then `models.py`, with tests.
3. `sites.py`, then `sessions.py`, with tests.
4. `client.py`, with tests on `httpx.MockTransport`.
5. On local data, check how much browser time stays unmatched with the implemented title rule, and
   compare `min_visit` of 10, 20 and 30 s. The results stay on the machine: not in Git, the PR or a
   cloud conversation. Only a pass or fail and a chosen new default are reported.

Test data is invented. No recorded ActivityWatch data enters fixtures, specs or the PR.

## Known limitations

- Only the focused window is recorded: a video on a second screen does not count while another
  window has focus.
- Idle time is not detected: durations can include time away from the computer.
- Alternation between windows in stays shorter than `min_visit` is discarded entirely, however long
  it lasts. This includes quick navigation between pages of a site that is not grouped.
- Stays on both sides of an interruption longer than `noise_threshold` must each reach `min_visit`.
- Titles that change continuously (spinners, counters) split an activity into pieces that may be
  discarded.
- A grouped site does not separate subjects within it. Pages with the same title are one page.
- Browser events without a site (no web data, no match, ambiguous, incognito) are keyed by window
  title, so two different pages with the same title can merge, and a grouped site loses that time.
- A site can be wrong when the web extension attributes a title or time to the wrong tab. The
  local check showed that titles and times meet, not that every assigned site is right.
- The title rule assumes the browser appends ` - <suffix>` to the tab title. It is stricter than
  the rule used in the local check.
- Incognito web events are ignored, but the window watcher can still record the title.
- Overlapping sessions: their spans must not be added up. The sum of `active_duration` is correct.
- The most recent event can still grow, so results for a range that reaches the present can differ
  between calls.
- With several window buckets, the most recently updated one can be wrong for a past range; pass
  `bucket_id`.

## Risks

- Selection among several window buckets is tested only with invented data: one real window bucket
  was observed.
- The default thresholds, tolerance and timeout are chosen by judgement, not derived from
  measurements.
- The web extension stores full URLs in the local ActivityWatch database. This client reads them
  and keeps only the host name.
- `timeout_seconds` applies to each network operation, not to the whole call.

## Decision for later changes

`httpx` logs each request URL at `INFO`, and the events URL contains the bucket id, which can embed
the hostname. M1 configures no logging. Whichever change first configures logging keeps the `httpx`
and `httpcore` loggers at `WARNING` or above.

## Open questions

None.
