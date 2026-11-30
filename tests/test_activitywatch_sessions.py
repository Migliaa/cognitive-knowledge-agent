from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from itertools import permutations

import pytest

from cognitive_agent.ingestion.models import AggregationResult, PageTime, Visit, WindowEvent
from cognitive_agent.ingestion.sessions import aggregate_sessions

BASE = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)
ZERO = timedelta(0)


def seconds(value: float) -> timedelta:
    return timedelta(seconds=value)


def at(value: float) -> datetime:
    return BASE + seconds(value)


def event(
    start: float,
    duration: float,
    title: str = "A",
    app: str = "editor.exe",
    domain: str | None = None,
) -> WindowEvent:
    return WindowEvent(
        timestamp=at(start), duration=seconds(duration), app=app, title=title, domain=domain
    )


def site(start: float, duration: float, title: str, domain: str) -> WindowEvent:
    return event(start, duration, title, app="chrome.exe", domain=domain)


def sequence(*stays: tuple[str, float]) -> list[WindowEvent]:
    events: list[WindowEvent] = []
    start = 0.0
    for title, duration in stays:
        events.append(event(start, duration, title))
        start += duration
    return events


def titles(result: AggregationResult) -> list[str | None]:
    return [session.title for session in result.sessions]


def actives(result: AggregationResult) -> list[float]:
    return [session.active_duration.total_seconds() for session in result.sessions]


def test_sessions_are_per_page_by_default() -> None:
    events = [
        site(0, 30, "One", "example.com"),
        site(30, 30, "Two", "example.com"),
        site(60, 30, "One", "other.test"),
        site(90, 30, "one", "example.com"),
        event(120, 30, "One", app="chrome.exe"),
        event(150, 30, "One", app="Chrome.exe"),
    ]
    result = aggregate_sessions(events)
    assert [(s.app, s.domain, s.title) for s in result.sessions] == [
        (e.app, e.domain, e.title) for e in events
    ]


def test_grouped_sites() -> None:
    events = [
        site(0, 30, "One", "example.com"),
        site(30, 30, "Two", "Docs.Example.COM"),
        site(60, 30, "Look alike", "notexample.com"),
        site(90, 30, "Elsewhere", "other.test"),
        event(120, 30, "Notes"),
        event(150, 30, "One", app="other.exe", domain="example.com"),
    ]
    result = aggregate_sessions(events, grouped_sites=frozenset({"Example.com"}))
    assert [(s.app, s.domain, s.title) for s in result.sessions] == [
        ("chrome.exe", "example.com", None),
        ("chrome.exe", "notexample.com", "Look alike"),
        ("chrome.exe", "other.test", "Elsewhere"),
        ("editor.exe", None, "Notes"),
        ("other.exe", "example.com", None),
    ]
    assert result.sessions[0].active_duration == seconds(60)


def test_most_specific_group_wins() -> None:
    events = [
        site(0, 30, "One", "a.docs.example.com"),
        site(30, 30, "Two", "www.example.com"),
    ]
    result = aggregate_sessions(
        events, grouped_sites=frozenset({"example.com", "docs.example.com"})
    )
    assert [s.domain for s in result.sessions] == ["docs.example.com", "example.com"]


def test_result_is_independent_of_input_order() -> None:
    events = [
        event(0, 30, "A"),
        event(30, 0, "B"),
        event(30, 25, "B"),
        event(30, 25, "C"),
        site(30, 25, "C", "example.com"),
        event(30, 25, "C", app="a.exe"),
    ]
    expected = aggregate_sessions(events, noise_threshold=ZERO, min_visit=ZERO)
    for shuffled in permutations(events):
        assert aggregate_sessions(shuffled, noise_threshold=ZERO, min_visit=ZERO) == expected


def test_overlaps_are_trimmed() -> None:
    result = aggregate_sessions([event(0, 100, "A"), event(30, 30, "B"), event(50, 30, "C")])
    assert titles(result) == ["A", "B", "C"]
    assert actives(result) == [30, 20, 30]
    assert result.discarded_duration == ZERO


def test_fragmented_activity_survives() -> None:
    result = aggregate_sessions([event(second, 1) for second in range(60)])
    assert [session.visits for session in result.sessions] == [
        (Visit(start=at(0), end=at(60), active_duration=seconds(60)),)
    ]


@pytest.mark.parametrize(("duration", "kept"), [(5, 1), (4.999, 0)])
def test_noise_threshold_boundary(duration: float, kept: int) -> None:
    result = aggregate_sessions([event(0, duration)], min_visit=ZERO)
    assert len(result.sessions) == kept
    assert result.discarded_count == 1 - kept


@pytest.mark.parametrize(("gap", "kept"), [(5, 1), (5.001, 0)])
def test_segment_gap_boundary(gap: float, kept: int) -> None:
    result = aggregate_sessions([event(0, 15), event(15 + gap, 15)])
    assert len(result.sessions) == kept


def test_short_interruption_does_not_split_visit() -> None:
    result = aggregate_sessions(sequence(("A", 15), ("B", 2), ("A", 15)))
    assert titles(result) == ["A"]
    assert result.sessions[0].visits == (
        Visit(start=at(0), end=at(32), active_duration=seconds(30)),
    )


def test_longer_interruption_splits_visit() -> None:
    result = aggregate_sessions(sequence(("A", 15), ("B", 10), ("A", 15)))
    assert result.sessions == ()


@pytest.mark.parametrize(("duration", "kept"), [(20, 1), (19.999, 0)])
def test_min_visit_boundary(duration: float, kept: int) -> None:
    assert len(aggregate_sessions([event(0, duration)]).sessions) == kept


def test_grouping_applies_before_thresholds() -> None:
    events = [site(index * 3, 3, f"Page {index}", "example.com") for index in range(10)]
    grouped = aggregate_sessions(events, grouped_sites=frozenset({"example.com"}))
    assert actives(grouped) == [30]
    assert len(grouped.sessions[0].visits) == 1
    assert aggregate_sessions(events).sessions == ()


def test_alternating_activities_give_overlapping_sessions() -> None:
    result = aggregate_sessions(sequence(("A", 300), ("B", 480), ("A", 120)))
    assert titles(result) == ["A", "B"]
    assert actives(result) == [420, 480]
    assert result.sessions[0].end > result.sessions[1].start


def test_short_visit_does_not_restart_interval() -> None:
    result = aggregate_sessions(sequence(("A", 60), ("B", 340), ("A", 8), ("B", 432), ("A", 60)))
    assert titles(result) == ["A", "B", "A"]
    assert actives(result) == [60, 772, 60]


@pytest.mark.parametrize(("gap", "count"), [(600, 1), (600.001, 2)])
def test_max_gap_boundary(gap: float, count: int) -> None:
    result = aggregate_sessions([event(0, 60), event(60 + gap, 60)])
    assert len(result.sessions) == count


def test_session_ends_at_last_kept_visit() -> None:
    result = aggregate_sessions(sequence(("A", 300), ("B", 1500), ("A", 8)))
    first, second = result.sessions
    assert (first.title, first.start, first.end) == ("A", at(0), at(300))
    assert first.visits == (Visit(start=at(0), end=at(300), active_duration=seconds(300)),)
    assert first.active_duration == seconds(300)
    assert (second.title, second.start, second.end) == ("B", at(300), at(1800))


def test_page_times() -> None:
    events = [
        site(0, 30, "Two", "example.com"),
        site(30, 30, "One", "example.com"),
        site(60, 30, "Two", "example.com"),
        site(90, 8, "Dropped", "other.test"),
        event(98, 30, "Notes"),
    ]
    grouped, notes = aggregate_sessions(events, grouped_sites=frozenset({"EXAMPLE.com"})).sessions
    assert (grouped.domain, grouped.title) == ("example.com", None)
    assert grouped.pages == (
        PageTime(title="Two", active_duration=seconds(60)),
        PageTime(title="One", active_duration=seconds(30)),
    )
    assert grouped.active_duration == seconds(90)
    assert notes.pages == (PageTime(title="Notes", active_duration=seconds(30)),)


def test_pages_cover_every_kept_visit() -> None:
    events = [
        site(0, 30, "One", "example.com"),
        event(30, 60, "Notes"),
        site(90, 30, "Two", "example.com"),
    ]
    result = aggregate_sessions(events, grouped_sites=frozenset({"example.com"}))
    assert [page.title for page in result.sessions[0].pages] == ["One", "Two"]
    assert len(result.sessions[0].visits) == 2


def test_discarded_totals_balance() -> None:
    events = [
        event(0, 100, "A"),
        event(40, 0, "B"),
        event(40, 3, "C"),
        event(43, 12, "D"),
        event(50, 200, "A"),
        event(260, 0, "E"),
    ]
    result = aggregate_sessions(events)
    kept = sum((s.active_duration for s in result.sessions), ZERO)
    assert kept + result.discarded_duration == seconds(40 + 3 + 7 + 200)
    assert result.discarded_duration == seconds(10)
    assert result.discarded_count == 4


def test_rapid_alternation_is_reported_as_discarded() -> None:
    result = aggregate_sessions(sequence(*[("A", 15), ("B", 15)] * 5))
    assert result.sessions == ()
    assert result.discarded_duration == seconds(150)
    assert result.discarded_count == 10


def test_empty_input() -> None:
    assert aggregate_sessions([]) == AggregationResult(
        sessions=(), discarded_duration=ZERO, discarded_count=0
    )


@pytest.mark.parametrize(
    ("name", "call"),
    [
        ("noise_threshold", lambda value: aggregate_sessions([], noise_threshold=value)),
        ("min_visit", lambda value: aggregate_sessions([], min_visit=value)),
        ("max_gap", lambda value: aggregate_sessions([], max_gap=value)),
    ],
)
def test_rejects_negative_thresholds(
    name: str, call: Callable[[timedelta], AggregationResult]
) -> None:
    with pytest.raises(ValueError, match=name):
        call(timedelta(microseconds=-1))
