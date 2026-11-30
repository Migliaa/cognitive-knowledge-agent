from datetime import UTC, datetime, timedelta
from itertools import permutations

import pytest

from cognitive_agent.ingestion.models import AttributionResult, WebEvent, WindowEvent
from cognitive_agent.ingestion.sites import attribute_sites

BASE = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)
BROWSER = "chrome.exe"


def window(start: float, duration: float, title: str, app: str = BROWSER) -> WindowEvent:
    return WindowEvent(
        timestamp=BASE + timedelta(seconds=start),
        duration=timedelta(seconds=duration),
        app=app,
        title=title,
    )


def web(
    start: float,
    duration: float,
    title: str,
    domain: str | None = "example.com",
    incognito: bool = False,
) -> WebEvent:
    return WebEvent(
        timestamp=BASE + timedelta(seconds=start),
        duration=timedelta(seconds=duration),
        title=title,
        domain=domain,
        incognito=incognito,
    )


def domains(result: AttributionResult) -> list[str | None]:
    return [event.domain for event in result.events]


def test_only_browser_events_receive_a_domain() -> None:
    events = [window(0, 10, "Docs", app="editor.exe"), window(10, 10, "Docs")]
    result = attribute_sites(events, [web(0, 20, "Docs")])
    assert result.events[0] == events[0]
    assert domains(result) == [None, "example.com"]
    assert [(e.timestamp, e.duration, e.app, e.title) for e in result.events] == [
        (e.timestamp, e.duration, e.app, e.title) for e in events
    ]


@pytest.mark.parametrize(
    ("window_title", "web_event", "expected"),
    [
        ("Docs", web(0, 10, "Docs"), "example.com"),
        ("Docs - Google Chrome", web(0, 10, "Docs"), "example.com"),
        ("Docs extra", web(0, 10, "Docs"), None),
        ("Docs-extra", web(0, 10, "Docs"), None),
        ("docs", web(0, 10, "Docs"), None),
        ("Docs", web(0, 10, "Docs", incognito=True), None),
        ("Docs", web(0, 10, "Docs", domain=None), None),
        ("Docs", web(0, 10, "Docs", domain=""), None),
        (" - Google Chrome", web(0, 10, ""), None),
        ("", web(0, 10, ""), None),
    ],
)
def test_candidate_rules(window_title: str, web_event: WebEvent, expected: str | None) -> None:
    result = attribute_sites([window(0, 10, window_title)], [web_event])
    assert domains(result) == [expected]


@pytest.mark.parametrize(
    ("web_start", "expected"),
    [(85, "example.com"), (84.999, None), (115, "example.com"), (115.001, None)],
)
def test_tolerance_boundary(web_start: float, expected: str | None) -> None:
    result = attribute_sites([window(100, 10, "Docs")], [web(web_start, 10, "Docs")])
    assert domains(result) == [expected]


def test_longest_title_wins() -> None:
    web_events = [
        web(0, 10, "Notes", domain="short.test"),
        web(0, 10, "Notes - Part 2", domain="long.test"),
    ]
    result = attribute_sites([window(0, 10, "Notes - Part 2 - Google Chrome")], web_events)
    assert domains(result) == ["long.test"]


@pytest.mark.parametrize(
    ("second_domain", "expected"), [("other.test", None), ("example.com", "example.com")]
)
def test_ambiguous_sites_give_no_domain(second_domain: str, expected: str | None) -> None:
    web_events = [web(0, 5, "Docs"), web(5, 5, "Docs", domain=second_domain)]
    result = attribute_sites([window(0, 10, "Docs")], web_events)
    assert domains(result) == [expected]


@pytest.mark.parametrize("matched_first", [True, False])
def test_domain_is_taken_from_identical_neighbour(matched_first: bool) -> None:
    events = [window(0, 100, "Docs"), window(105, 100, "Docs")]
    web_start = 0 if matched_first else 204
    result = attribute_sites(events, [web(web_start, 1, "Docs")])
    assert domains(result) == ["example.com", "example.com"]


def test_agreeing_neighbours_pass_their_domain() -> None:
    events = [window(0, 100, "Docs"), window(100, 100, "Docs"), window(200, 100, "Docs")]
    result = attribute_sites(events, [web(0, 1, "Docs"), web(299, 1, "Docs")])
    assert domains(result) == ["example.com"] * 3


@pytest.mark.parametrize(
    ("events", "web_events", "expected"),
    [
        pytest.param(
            [window(0, 100, "Docs"), window(100, 100, "Other")],
            [web(0, 1, "Docs")],
            ["example.com", None],
            id="different-title",
        ),
        pytest.param(
            [window(0, 100, "Docs"), window(100, 1, "x", app="a.exe"), window(101, 9, "Docs")],
            [web(0, 1, "Docs")],
            ["example.com", None, None],
            id="event-in-between",
        ),
        pytest.param(
            [window(0, 100, "Docs"), window(105.001, 100, "Docs")],
            [web(0, 1, "Docs")],
            ["example.com", None],
            id="larger-gap",
        ),
        pytest.param(
            [window(0, 100, "Docs", app="editor.exe"), window(100, 100, "Docs")],
            [web(0, 1, "Docs")],
            [None, None],
            id="neighbour-outside-browser",
        ),
        pytest.param(
            [window(0, 100, "Docs"), window(100, 10, "Docs"), window(110, 100, "Docs")],
            [web(0, 1, "Docs", domain="a.test"), web(209, 1, "Docs", domain="b.test")],
            ["a.test", None, "b.test"],
            id="conflicting-neighbours",
        ),
        pytest.param(
            [window(0, 100, "Docs"), window(100, 100, "Docs"), window(200, 100, "Docs")],
            [web(0, 1, "Docs")],
            ["example.com", "example.com", None],
            id="chain",
        ),
        pytest.param(
            [window(0, 100, "Docs"), window(100, 100, "Docs")],
            [web(0, 1, "Docs"), web(150, 1, "Docs"), web(150, 1, "Docs", domain="b.test")],
            ["example.com", None],
            id="ambiguous-event",
        ),
    ],
)
def test_domain_inheritance_limits(
    events: list[WindowEvent], web_events: list[WebEvent], expected: list[str | None]
) -> None:
    assert domains(attribute_sites(events, web_events)) == expected


def test_given_domain_is_not_passed_on() -> None:
    given = window(0, 100, "Docs").model_copy(update={"domain": "given.test"})
    result = attribute_sites([given, window(100, 100, "Docs")], [])
    assert domains(result) == ["given.test", None]


def test_ambiguous_match_drops_given_domain() -> None:
    given = window(0, 10, "Docs").model_copy(update={"domain": "a.test"})
    web_events = [web(0, 10, "Docs", domain="a.test"), web(0, 10, "Docs", domain="b.test")]
    result = attribute_sites([given], web_events)
    assert domains(result) == [None]
    assert result.unmatched_duration == timedelta(seconds=10)


def test_unmatched_duration() -> None:
    events = [window(0, 10, "Docs"), window(20, 7, "Unknown"), window(30, 50, "x", app="a.exe")]
    assert attribute_sites(events, [web(0, 10, "Docs")]).unmatched_duration == timedelta(seconds=7)
    assert attribute_sites(events, []).unmatched_duration == timedelta(seconds=17)


def test_custom_browser_app() -> None:
    result = attribute_sites(
        [window(0, 10, "Docs", app="other.exe")], [web(0, 10, "Docs")], browser_app="other.exe"
    )
    assert domains(result) == ["example.com"]


def test_attribution_is_independent_of_input_order() -> None:
    events = [window(0, 100, "Docs"), window(100, 10, "Docs"), window(100, 10, "Alpha")]
    web_events = [web(0, 1, "Docs"), web(108, 1, "Alpha", domain="b.test")]
    expected = attribute_sites(events, web_events)
    assert [event.title for event in expected.events] == ["Docs", "Alpha", "Docs"]
    for shuffled in permutations(events):
        for shuffled_web in permutations(web_events):
            assert attribute_sites(shuffled, shuffled_web) == expected


def test_rejects_negative_tolerance() -> None:
    with pytest.raises(ValueError, match="tolerance"):
        attribute_sites([], [], tolerance=timedelta(microseconds=-1))
