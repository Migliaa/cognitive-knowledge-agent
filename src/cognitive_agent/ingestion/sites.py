from collections.abc import Iterable, Iterator
from datetime import timedelta

from cognitive_agent.ingestion.models import (
    AttributionResult,
    WebEvent,
    WindowEvent,
    chronological,
    require_non_negative,
)

TITLE_SEPARATOR = " - "

WebEventsByTitle = dict[str, list[WebEvent]]


def attribute_sites(
    events: Iterable[WindowEvent],
    web_events: Iterable[WebEvent],
    *,
    browser_app: str = "chrome.exe",
    tolerance: timedelta = timedelta(seconds=5),
) -> AttributionResult:
    require_non_negative(tolerance=tolerance)
    ordered = chronological(events)
    by_title = _index_by_title(web_events)
    candidates = [
        _candidate_domains(event, by_title, tolerance) if event.app == browser_app else None
        for event in ordered
    ]
    direct = [_single(domains) for domains in candidates]

    attributed: list[WindowEvent] = []
    unmatched = timedelta(0)
    for index, event in enumerate(ordered):
        if event.app != browser_app:
            attributed.append(event)
            continue
        matched = bool(candidates[index])
        domain = direct[index] if matched else _neighbour_domain(index, ordered, direct, tolerance)
        if matched or domain is not None:
            event = event.model_copy(update={"domain": domain})
        if event.domain is None:
            unmatched += event.duration
        attributed.append(event)

    return AttributionResult(events=tuple(chronological(attributed)), unmatched_duration=unmatched)


def _index_by_title(web_events: Iterable[WebEvent]) -> WebEventsByTitle:
    by_title: WebEventsByTitle = {}
    for web_event in web_events:
        if web_event.title and web_event.domain and not web_event.incognito:
            by_title.setdefault(web_event.title, []).append(web_event)
    return by_title


def _candidate_domains(
    event: WindowEvent, by_title: WebEventsByTitle, tolerance: timedelta
) -> set[str]:
    for title in _titles_longest_first(event.title):
        domains = {
            web_event.domain
            for web_event in by_title.get(title, [])
            if web_event.domain
            and web_event.timestamp - event.end <= tolerance
            and event.timestamp - web_event.end <= tolerance
        }
        if domains:
            return domains
    return set()


def _titles_longest_first(window_title: str) -> Iterator[str]:
    yield window_title
    end = window_title.rfind(TITLE_SEPARATOR)
    while end >= 0:
        yield window_title[:end]
        end = window_title.rfind(TITLE_SEPARATOR, 0, end + len(TITLE_SEPARATOR) - 1)


def _single(domains: set[str] | None) -> str | None:
    if domains is None or len(domains) != 1:
        return None
    return next(iter(domains))


def _neighbour_domain(
    index: int,
    events: list[WindowEvent],
    direct: list[str | None],
    tolerance: timedelta,
) -> str | None:
    event = events[index]
    found: set[str] = set()
    for neighbour in (index - 1, index + 1):
        if not 0 <= neighbour < len(events):
            continue
        domain = direct[neighbour]
        earlier, later = sorted((index, neighbour))
        if (
            domain is not None
            and events[neighbour].title == event.title
            and events[later].timestamp - events[earlier].end <= tolerance
        ):
            found.add(domain)
    return _single(found)
