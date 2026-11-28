from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import NamedTuple

from cognitive_agent.ingestion.models import (
    AggregationResult,
    PageTime,
    Visit,
    WindowEvent,
    WorkSession,
    chronological,
    require_non_negative,
)


class SessionKey(NamedTuple):
    app: str
    domain: str | None
    title: str | None


@dataclass
class Block:
    key: SessionKey
    start: datetime
    end: datetime
    active: timedelta
    pages: dict[str, timedelta]


def aggregate_sessions(
    events: Iterable[WindowEvent],
    *,
    grouped_sites: frozenset[str] = frozenset(),
    noise_threshold: timedelta = timedelta(seconds=5),
    min_visit: timedelta = timedelta(seconds=20),
    max_gap: timedelta = timedelta(seconds=600),
) -> AggregationResult:
    require_non_negative(noise_threshold=noise_threshold, min_visit=min_visit, max_gap=max_gap)
    groups = {site.lower() for site in grouped_sites}
    pieces = [_as_block(event, groups) for event in _trim_overlaps(chronological(events))]

    segments = _merge_neighbours(pieces, noise_threshold)
    kept_segments = [segment for segment in segments if segment.active >= noise_threshold]
    visits = _merge_neighbours(kept_segments, noise_threshold)
    kept_visits = [visit for visit in visits if visit.active >= min_visit]

    removed = [segment for segment in segments if segment.active < noise_threshold]
    removed += [visit for visit in visits if visit.active < min_visit]
    return AggregationResult(
        sessions=_build_sessions(kept_visits, max_gap),
        discarded_duration=sum((block.active for block in removed), timedelta(0)),
        discarded_count=len(removed),
    )


def _trim_overlaps(events: list[WindowEvent]) -> list[WindowEvent]:
    trimmed = [
        event.model_copy(update={"duration": following.timestamp - event.timestamp})
        if following.timestamp < event.end
        else event
        for event, following in zip(events, events[1:], strict=False)
    ]
    return trimmed + events[-1:]


def _session_key(event: WindowEvent, groups: set[str]) -> SessionKey:
    if event.domain is not None:
        domain = event.domain.lower()
        matches = [site for site in groups if domain == site or domain.endswith(f".{site}")]
        if matches:
            return SessionKey(event.app, max(matches, key=len), None)
    return SessionKey(event.app, event.domain, event.title)


def _as_block(event: WindowEvent, groups: set[str]) -> Block:
    return Block(
        key=_session_key(event, groups),
        start=event.timestamp,
        end=event.end,
        active=event.duration,
        pages={event.title: event.duration},
    )


def _merge_neighbours(blocks: list[Block], max_distance: timedelta) -> list[Block]:
    runs: list[list[Block]] = []
    for block in blocks:
        previous = runs[-1][-1] if runs else None
        if (
            previous is not None
            and previous.key == block.key
            and block.start - previous.end <= max_distance
        ):
            runs[-1].append(block)
        else:
            runs.append([block])
    return [_combine(run) for run in runs]


def _combine(run: list[Block]) -> Block:
    return Block(
        key=run[0].key,
        start=run[0].start,
        end=run[-1].end,
        active=sum((block.active for block in run), timedelta(0)),
        pages=_add_pages(run),
    )


def _add_pages(blocks: list[Block]) -> dict[str, timedelta]:
    pages: dict[str, timedelta] = {}
    for block in blocks:
        for title, active in block.pages.items():
            pages[title] = pages.get(title, timedelta(0)) + active
    return pages


def _build_sessions(visits: list[Block], max_gap: timedelta) -> tuple[WorkSession, ...]:
    runs: list[list[Block]] = []
    latest_run: dict[SessionKey, list[Block]] = {}
    for visit in visits:
        run = latest_run.get(visit.key)
        if run is not None and visit.start - run[-1].end <= max_gap:
            run.append(visit)
        else:
            latest_run[visit.key] = [visit]
            runs.append(latest_run[visit.key])
    return tuple(_to_session(run) for run in runs)


def _to_session(run: list[Block]) -> WorkSession:
    key = run[0].key
    return WorkSession(
        app=key.app,
        domain=key.domain,
        title=key.title,
        start=run[0].start,
        end=run[-1].end,
        active_duration=sum((visit.active for visit in run), timedelta(0)),
        visits=tuple(
            Visit(start=visit.start, end=visit.end, active_duration=visit.active) for visit in run
        ),
        pages=tuple(
            PageTime(title=title, active_duration=active)
            for title, active in _add_pages(run).items()
        ),
    )
