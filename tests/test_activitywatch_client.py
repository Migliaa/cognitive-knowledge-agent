import json
import socket
import traceback
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone, tzinfo
from typing import NoReturn
from urllib.parse import unquote

import httpx
import pytest

from cognitive_agent.ingestion.client import ActivityWatchClient
from cognitive_agent.ingestion.errors import (
    ActivityWatchError,
    ActivityWatchResponseError,
    ActivityWatchTimeoutError,
    ActivityWatchUnavailableError,
    WindowBucketNotFoundError,
)
from cognitive_agent.ingestion.models import FetchResult, WebFetchResult

START = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)
END = START + timedelta(hours=1)
WINDOW_BUCKET = "aw-watcher-window_testhost"
WEB_BUCKET = "aw-watcher-web-chrome"
MARKER = "-".join(["zz", "recorded", "value"])

Handler = Callable[[httpx.Request], httpx.Response]
Call = Callable[[ActivityWatchClient], FetchResult | WebFetchResult]


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*arguments: object, **options: object) -> NoReturn:
        raise AssertionError("tests must not open network connections")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


def bucket(
    bucket_id: str,
    created: str = "2026-01-01T00:00:00+00:00",
    last_updated: str | None = "2026-03-02T00:00:00+00:00",
) -> dict[str, object]:
    record: dict[str, object] = {"id": bucket_id, "created": created, "hostname": "testhost"}
    if last_updated is not None:
        record["last_updated"] = last_updated
    return record


def listing(*records: dict[str, object]) -> dict[str, object]:
    return {str(record["id"]): record for record in records}


def stamp(offset: float) -> str:
    return (START + timedelta(seconds=offset)).isoformat()


def window_record(
    offset: float = 0, duration: float = 10, title: str = "Title"
) -> dict[str, object]:
    return {
        "id": 1,
        "timestamp": stamp(offset),
        "duration": duration,
        "data": {"app": "editor.exe", "title": title},
    }


def web_record(
    offset: float = 0, url: str = "https://example.com/page", title: str = "Title"
) -> dict[str, object]:
    return {
        "id": 1,
        "timestamp": stamp(offset),
        "duration": 10,
        "data": {"url": url, "title": title, "incognito": False},
    }


def reply(payload: object, status: int = 200) -> httpx.Response:
    return httpx.Response(status, content=json.dumps(payload))


class Server:
    def __init__(
        self,
        buckets: object = None,
        events: dict[str, object] | None = None,
    ) -> None:
        self.buckets = listing(bucket(WINDOW_BUCKET)) if buckets is None else buckets
        self.events = events or {}
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.raw_path.decode().split("?")[0]
        if path == "/api/0/buckets/":
            return reply(self.buckets)
        return reply(self.events.get(unquote(path.split("/")[4]), []))


def connect(handler: Handler) -> ActivityWatchClient:
    return ActivityWatchClient(transport=httpx.MockTransport(handler))


def fetch_window(client: ActivityWatchClient) -> FetchResult:
    return client.fetch_events(START, END)


def fetch_web(client: ActivityWatchClient) -> WebFetchResult:
    return client.fetch_web_events(START, END)


FETCHERS = [(fetch_window, WINDOW_BUCKET), (fetch_web, WEB_BUCKET)]


@pytest.mark.parametrize(
    "base_url",
    [
        "http://localhost:5600/api/0/",
        "http://127.0.0.1:5600/api/0/",
        "http://[::1]:5600/api/0/",
        "http://localhost:5600/api/0",
    ],
)
def test_accepts_loopback_urls(base_url: str) -> None:
    server = Server()
    with ActivityWatchClient(base_url, transport=httpx.MockTransport(server)) as client:
        client.find_window_bucket()
    assert server.requests[0].url.path == "/api/0/buckets/"


@pytest.mark.parametrize(
    "base_url",
    [
        "http://example.com:5600/api/0/",
        "http://192.168.1.10:5600/api/0/",
        "https://localhost:5600/api/0/",
        "http://user@localhost:5600/api/0/",
        "http://user:password@127.0.0.1:5600/api/0/",
        "http://localhost.example.com:5600/api/0/",
        "http://localhost@example.com/api/0/",
        "localhost:5600/api/0/",
        "http://[broken/api/0/",
        "",
    ],
)
def test_rejects_non_loopback_urls(base_url: str) -> None:
    server = Server()
    with pytest.raises(ValueError, match="base_url"):
        ActivityWatchClient(base_url, transport=httpx.MockTransport(server))
    assert server.requests == []


def test_ignores_environment_proxies(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://proxy.invalid:8080")
    with ActivityWatchClient() as client:
        assert client._http.trust_env is False


def test_does_not_follow_redirects() -> None:
    requests: list[httpx.Request] = []

    def redirect(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(302, headers={"Location": "http://example.com/"})

    with connect(redirect) as client, pytest.raises(ActivityWatchResponseError):
        client.find_window_bucket()
    assert len(requests) == 1


def test_only_host_name_is_retained() -> None:
    full = "https://name:secretpw@Sub.Example.COM:8443/private-path?token=abc123#anchor"
    without_domain = [
        "chrome://newtab/",
        "file:///C:/private-path/file.txt",
        "ftp://example.com/",
        "http://[private-path",
        "https://",
        "private-path",
    ]
    records = [web_record(url=url) for url in [full, *without_domain]]
    server = Server(listing(bucket(WEB_BUCKET)), {WEB_BUCKET: records})
    with connect(server) as client:
        result = client.fetch_web_events(START, END)
    assert [event.domain for event in result.events] == ["sub.example.com"] + [None] * 6
    assert result.invalid_events == 0
    dumped = str(result.model_dump())
    for part in ("name", "secretpw", "8443", "private-path", "token", "abc123", "anchor", "https"):
        assert part not in dumped


@pytest.mark.parametrize(
    ("records", "expected"),
    [
        pytest.param(
            [
                bucket("aw-watcher-window_a", last_updated="2026-03-01T00:00:00+00:00"),
                bucket("aw-watcher-window_b", last_updated="2026-03-02T00:00:00+00:00"),
                bucket("aw-watcher-afk_c", last_updated="2026-03-03T00:00:00+00:00"),
                bucket("other-aw-watcher-window_d", last_updated="2026-03-03T00:00:00+00:00"),
            ],
            "aw-watcher-window_b",
            id="latest-update",
        ),
        pytest.param(
            [
                bucket("aw-watcher-window_a", "2026-02-01T00:00:00+00:00", None),
                bucket(
                    "aw-watcher-window_b",
                    "2025-01-01T00:00:00+00:00",
                    "2025-01-02T00:00:00+00:00",
                ),
            ],
            "aw-watcher-window_b",
            id="missing-update-ranks-below",
        ),
        pytest.param(
            [
                bucket("aw-watcher-window_a", "2026-02-01T00:00:00+00:00", None),
                bucket("aw-watcher-window_b", "2026-01-01T00:00:00+00:00", None),
            ],
            "aw-watcher-window_a",
            id="latest-creation",
        ),
        pytest.param(
            [
                bucket("aw-watcher-window_b", "2026-01-01T00:00:00+00:00"),
                bucket("aw-watcher-window_a", "2026-02-01T00:00:00+00:00"),
            ],
            "aw-watcher-window_b",
            id="update-tie",
        ),
        pytest.param(
            [
                bucket("aw-watcher-window_a", last_updated=None),
                bucket("aw-watcher-window_b", last_updated=None),
            ],
            "aw-watcher-window_b",
            id="creation-tie",
        ),
    ],
)
def test_selects_most_recent_window_bucket(records: list[dict[str, object]], expected: str) -> None:
    for ordered in (records, records[::-1]):
        with connect(Server(listing(*ordered))) as client:
            assert client.find_window_bucket().id == expected


def test_bucket_id_override_wins() -> None:
    older = bucket("aw-watcher-window_old", last_updated="2025-01-01T00:00:00+00:00")
    server = Server(
        listing(older, bucket(WINDOW_BUCKET)), {"aw-watcher-window_old": [window_record()]}
    )
    with connect(server) as client:
        assert client.find_window_bucket("aw-watcher-window_old").id == "aw-watcher-window_old"
        assert len(client.fetch_events(START, END, "aw-watcher-window_old").events) == 1


@pytest.mark.parametrize(
    ("buckets", "bucket_id"),
    [
        (listing(bucket("aw-watcher-afk_a")), None),
        ({}, None),
        (listing(bucket(WINDOW_BUCKET)), "aw-watcher-window_unknown"),
        (listing(bucket(WINDOW_BUCKET), bucket("aw-watcher-afk_a")), "aw-watcher-afk_a"),
    ],
)
def test_missing_window_bucket_raises(buckets: object, bucket_id: str | None) -> None:
    with connect(Server(buckets)) as client, pytest.raises(WindowBucketNotFoundError):
        client.find_window_bucket(bucket_id)


@pytest.mark.parametrize("method", ["fetch_events", "fetch_web_events"])
@pytest.mark.parametrize(
    ("start", "end"),
    [
        (START.replace(tzinfo=None), END),
        (START, END.replace(tzinfo=None)),
        (START, START),
        (END, START),
        (START, START.astimezone(timezone(timedelta(hours=2)))),
    ],
)
def test_rejects_invalid_range(method: str, start: datetime, end: datetime) -> None:
    server = Server()
    with connect(server) as client, pytest.raises(ValueError, match="start"):
        getattr(client, method)(start, end)
    assert server.requests == []


class RepeatedHour(tzinfo):
    def utcoffset(self, value: datetime | None) -> timedelta:
        return timedelta(hours=1 if value is not None and value.fold else 2)

    def dst(self, value: datetime | None) -> timedelta:
        return self.utcoffset(value) - timedelta(hours=1)

    def tzname(self, value: datetime | None) -> str:
        return "repeated"


REPEATED = datetime(2026, 3, 2, 2, 0, tzinfo=RepeatedHour())


@pytest.mark.parametrize("method", ["fetch_events", "fetch_web_events"])
def test_accepts_range_across_repeated_hour(method: str) -> None:
    server = Server()
    with connect(server) as client:
        getattr(client, method)(REPEATED, REPEATED.replace(fold=1))
    assert server.requests


@pytest.mark.parametrize("method", ["fetch_events", "fetch_web_events"])
def test_rejects_range_reversed_by_repeated_hour(method: str) -> None:
    server = Server()
    start, end = REPEATED.replace(minute=10, fold=1), REPEATED.replace(minute=50)
    with connect(server) as client, pytest.raises(ValueError, match="start"):
        getattr(client, method)(start, end)
    assert server.requests == []


def test_events_request_shape() -> None:
    bucket_id = "aw-watcher-window_a/b?c#d"
    server = Server(listing(bucket(bucket_id)))
    local = timezone(timedelta(hours=2))
    with connect(server) as client:
        client.fetch_events(START.astimezone(local), END.astimezone(local))
    _, events_request = server.requests
    assert events_request.url.raw_path.startswith(
        b"/api/0/buckets/aw-watcher-window_a%2Fb%3Fc%23d/events?"
    )
    assert dict(events_request.url.params) == {
        "start": "2026-03-02T09:00:00+00:00",
        "end": "2026-03-02T10:00:00+00:00",
        "limit": "-1",
    }


def test_unencodable_bucket_id_stays_one_request() -> None:
    bucket_id = "aw-watcher-window_\ud800"
    server = Server(listing(bucket(bucket_id)))
    with connect(server) as client:
        assert client.fetch_events(START, END).events == ()
    assert len(server.requests) == 2


def test_oversized_bucket_id_raises_domain_error() -> None:
    bucket_id = f"aw-watcher-window_{MARKER}{'x' * 100_000}"
    with (
        connect(Server(listing(bucket(bucket_id)))) as client,
        pytest.raises(ActivityWatchResponseError) as caught,
    ):
        client.fetch_events(START, END)
    assert MARKER not in "".join(traceback.format_exception(caught.value))
    assert caught.value.__context__ is None


def test_timestamps_are_normalised_to_utc() -> None:
    record = window_record() | {"timestamp": "2026-03-02T11:05:00+02:00"}
    buckets = listing(
        bucket(WINDOW_BUCKET, "2026-01-01T02:00:00+02:00", "2026-03-02T02:00:00+02:00")
    )
    server = Server(buckets, {WINDOW_BUCKET: [record]})
    local = timezone(timedelta(hours=2))
    with connect(server) as client:
        found = client.find_window_bucket()
        event = client.fetch_events(START.astimezone(local), END.astimezone(local)).events[0]
        clipped = client.fetch_events(
            (START + timedelta(minutes=5, seconds=1)).astimezone(local), END
        ).events[0]
    assert event.timestamp == START + timedelta(minutes=5)
    assert found.last_updated is not None
    for value in (event.timestamp, clipped.timestamp, found.created, found.last_updated):
        assert value.utcoffset() == timedelta(0)


def test_clips_and_sorts_events() -> None:
    newest_first = [
        window_record(3601, 0, "zero after end"),
        window_record(3600, 10, "starts at end"),
        window_record(3600, 0, "zero at end"),
        window_record(3590, 20, "crosses end"),
        window_record(100, 0, "zero inside"),
        window_record(0, 0, "zero at start"),
        window_record(-1, 0, "zero before start"),
        window_record(-10, 20, "crosses start"),
        window_record(-10, 10, "ends at start"),
        window_record(-100, 10, "before"),
    ]
    with connect(Server(events={WINDOW_BUCKET: newest_first})) as client:
        events = client.fetch_events(START, END).events
    assert [(e.title, e.timestamp, e.duration.total_seconds()) for e in events] == [
        ("zero at start", START, 0),
        ("crosses start", START, 10),
        ("zero inside", START + timedelta(seconds=100), 0),
        ("crosses end", START + timedelta(seconds=3590), 10),
    ]


def test_empty_response() -> None:
    with connect(Server()) as client:
        result = client.fetch_events(START, END)
    assert (result.events, result.invalid_events) == ((), 0)


def test_reads_all_web_buckets_of_browser() -> None:
    suffixed = "aw-watcher-web-chrome_testhost"
    ids = [
        suffixed,
        WEB_BUCKET,
        "aw-watcher-web-firefox",
        "aw-watcher-web-chromecanary",
        WINDOW_BUCKET,
    ]
    server = Server(
        listing(*[bucket(bucket_id) for bucket_id in ids]),
        {
            WEB_BUCKET: [web_record(-100, title="far before"), "invalid"],
            suffixed: [web_record(3590, title="crosses end"), None],
        },
    )
    with connect(server) as client:
        result = client.fetch_web_events(START, END)
    requested = [request.url.path.split("/")[4] for request in server.requests[1:]]
    assert sorted(requested) == [WEB_BUCKET, suffixed]
    for request in server.requests[1:]:
        assert dict(request.url.params) == {
            "start": stamp(-5),
            "end": stamp(3605),
            "limit": "-1",
        }
    assert (result.bucket_count, result.invalid_events) == (2, 2)
    assert {(e.title, e.timestamp, e.duration.total_seconds()) for e in result.events} == {
        ("far before", START - timedelta(seconds=100), 10),
        ("crosses end", START + timedelta(seconds=3590), 10),
    }


def test_custom_browser_and_margin() -> None:
    server = Server(listing(bucket("aw-watcher-web-firefox"), bucket(WEB_BUCKET)))
    with connect(server) as client:
        result = client.fetch_web_events(START, END, "firefox", timedelta(seconds=60))
    assert result.bucket_count == 1
    assert server.requests[1].url.path.split("/")[4] == "aw-watcher-web-firefox"
    assert server.requests[1].url.params["start"] == stamp(-60)


def test_no_web_bucket() -> None:
    server = Server()
    with connect(server) as client:
        result = client.fetch_web_events(START, END)
    assert (result.events, result.invalid_events, result.bucket_count) == ((), 0, 0)
    assert len(server.requests) == 1


def changed(record: dict[str, object], key: str, value: object) -> dict[str, object]:
    return record | {key: value}


def changed_data(record: dict[str, object], key: str, value: object) -> dict[str, object]:
    data = record["data"]
    assert isinstance(data, dict)
    return record | {"data": data | {key: value}}


def without(record: dict[str, object], key: str) -> dict[str, object]:
    return {name: value for name, value in record.items() if name != key}


def without_data(record: dict[str, object], key: str) -> dict[str, object]:
    data = record["data"]
    assert isinstance(data, dict)
    return record | {"data": without(data, key)}


def invalid_in_any_event(record: dict[str, object]) -> list[object]:
    return [
        "not an object",
        None,
        [],
        without(record, "timestamp"),
        changed(record, "timestamp", "yesterday"),
        changed(record, "timestamp", "2026-03-02T09:00:00"),
        changed(record, "timestamp", "2026-03-02"),
        changed(record, "timestamp", 1772442000),
        changed(record, "timestamp", "0001-01-01T00:00:00+05:00"),
        changed(record, "timestamp", "9999-12-31T23:59:59+00:00"),
        without(record, "duration"),
        changed(record, "duration", -1),
        changed(record, "duration", float("nan")),
        changed(record, "duration", float("inf")),
        changed(record, "duration", "10"),
        changed(record, "duration", True),
        changed(record, "duration", 1e300),
        without(record, "data"),
        changed(record, "data", "text"),
        without_data(record, "title"),
        changed_data(record, "title", 5),
    ]


INVALID_WINDOW_EVENTS = invalid_in_any_event(window_record()) + [
    without_data(window_record(), "app"),
    changed_data(window_record(), "app", None),
]
INVALID_WEB_EVENTS = invalid_in_any_event(web_record()) + [
    without_data(web_record(), "url"),
    changed_data(web_record(), "url", 5),
    without_data(web_record(), "incognito"),
    changed_data(web_record(), "incognito", "false"),
    changed_data(web_record(), "incognito", 0),
]
INVALID_CASES = [(fetch_window, WINDOW_BUCKET, record) for record in INVALID_WINDOW_EVENTS] + [
    (fetch_web, WEB_BUCKET, record) for record in INVALID_WEB_EVENTS
]


def server_with_events(bucket_id: str, records: object) -> Server:
    return Server(listing(bucket(bucket_id)), {bucket_id: records})


@pytest.mark.parametrize(("call", "bucket_id", "invalid"), INVALID_CASES)
def test_invalid_events_are_skipped_and_counted(
    call: Call, bucket_id: str, invalid: object
) -> None:
    valid = window_record() if bucket_id == WINDOW_BUCKET else web_record()
    with connect(server_with_events(bucket_id, [valid, invalid, valid])) as client:
        result = call(client)
    assert (len(result.events), result.invalid_events) == (2, 1)


def test_invalid_events_outside_the_range_are_counted() -> None:
    records = [window_record(-100), changed(window_record(-100), "duration", -1)]
    with connect(server_with_events(WINDOW_BUCKET, records)) as client:
        result = client.fetch_events(START, END)
    assert (result.events, result.invalid_events) == ((), 1)


@pytest.mark.parametrize(("call", "bucket_id"), FETCHERS)
def test_only_invalid_events_raises(call: Call, bucket_id: str) -> None:
    with (
        connect(server_with_events(bucket_id, ["invalid", {}])) as client,
        pytest.raises(ActivityWatchResponseError),
    ):
        call(client)


def test_extra_fields_are_ignored() -> None:
    window = changed_data(window_record(), "extra", {"nested": 1}) | {"unknown": True}
    web = changed_data(web_record(), "tabCount", 3) | {"unknown": True}
    server = Server(
        listing(bucket(WINDOW_BUCKET) | {"unknown": 1}, bucket(WEB_BUCKET)),
        {WINDOW_BUCKET: [window], WEB_BUCKET: [web]},
    )
    with connect(server) as client:
        assert client.fetch_events(START, END).invalid_events == 0
        assert client.fetch_web_events(START, END).invalid_events == 0


class Failing:
    def __init__(self, error: type[httpx.RequestError]) -> None:
        self.error = error
        self.attempts = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.attempts += 1
        raise self.error(MARKER, request=request)


@pytest.mark.parametrize(
    "error", [httpx.ConnectTimeout, httpx.ReadTimeout, httpx.WriteTimeout, httpx.PoolTimeout]
)
def test_timeouts_raise_domain_error(error: type[httpx.RequestError]) -> None:
    with connect(Failing(error)) as client, pytest.raises(ActivityWatchTimeoutError):
        client.find_window_bucket()


@pytest.mark.parametrize(("configured", "expected"), [(None, 5.0), (1.5, 1.5)])
def test_timeout_is_applied(configured: float | None, expected: float) -> None:
    server = Server()
    transport = httpx.MockTransport(server)
    client = (
        ActivityWatchClient(transport=transport)
        if configured is None
        else ActivityWatchClient(timeout_seconds=configured, transport=transport)
    )
    with client:
        client.fetch_events(START, END)
    for request in server.requests:
        assert request.extensions["timeout"] == dict.fromkeys(
            ["connect", "read", "write", "pool"], expected
        )


@pytest.mark.parametrize(
    "error",
    [httpx.ConnectError, httpx.ReadError, httpx.RemoteProtocolError, httpx.DecodingError],
)
def test_transport_failures_raise_unavailable(error: type[httpx.RequestError]) -> None:
    with connect(Failing(error)) as client, pytest.raises(ActivityWatchUnavailableError):
        client.find_window_bucket()


BROKEN_REPLIES = [
    pytest.param(lambda: reply({}, 404), id="not-found"),
    pytest.param(lambda: reply({}, 500), id="server-error"),
    pytest.param(lambda: reply({}, 302), id="redirect"),
    pytest.param(lambda: httpx.Response(200, content=b"{broken"), id="invalid-json"),
    pytest.param(lambda: httpx.Response(200, content=b"\xff\xfe\xfa"), id="invalid-encoding"),
    pytest.param(lambda: httpx.Response(200, content=b"[" * 100_000), id="deep-nesting"),
]


def failing_at(
    stage: str, broken: Callable[[], httpx.Response], bucket_id: str
) -> tuple[Handler, list[str]]:
    attempts: list[str] = []
    server = Server(listing(bucket(bucket_id)))

    def handle(request: httpx.Request) -> httpx.Response:
        current = "events" if request.url.path.endswith("/events") else "buckets"
        if current != stage:
            return server(request)
        attempts.append(current)
        return broken()

    return handle, attempts


@pytest.mark.parametrize(("call", "bucket_id"), FETCHERS)
@pytest.mark.parametrize("stage", ["buckets", "events"])
@pytest.mark.parametrize("broken", BROKEN_REPLIES)
def test_invalid_responses_raise(
    call: Call, bucket_id: str, stage: str, broken: Callable[[], httpx.Response]
) -> None:
    handler, _ = failing_at(stage, broken, bucket_id)
    with connect(handler) as client, pytest.raises(ActivityWatchResponseError):
        call(client)


@pytest.mark.parametrize(("call", "bucket_id"), FETCHERS)
@pytest.mark.parametrize(
    ("stage", "payload"),
    [("buckets", []), ("buckets", "text"), ("buckets", None), ("events", {}), ("events", None)],
)
def test_unexpected_response_shapes_raise(
    call: Call, bucket_id: str, stage: str, payload: object
) -> None:
    handler, _ = failing_at(stage, lambda: reply(payload), bucket_id)
    with connect(handler) as client, pytest.raises(ActivityWatchResponseError):
        call(client)


@pytest.mark.parametrize(
    "invalid",
    [
        "text",
        without(bucket(WINDOW_BUCKET), "id"),
        without(bucket(WINDOW_BUCKET), "created"),
        changed(bucket(WINDOW_BUCKET), "created", "2026-01-01T00:00:00"),
        changed(bucket(WINDOW_BUCKET), "created", "0001-01-01T00:00:00+05:00"),
        changed(bucket(WINDOW_BUCKET), "last_updated", "yesterday"),
        changed(bucket(WINDOW_BUCKET), "id", ".."),
    ],
)
def test_invalid_window_bucket_raises(invalid: object) -> None:
    buckets = {WINDOW_BUCKET: invalid, "aw-watcher-window_ok": bucket("aw-watcher-window_ok")}
    with connect(Server(buckets)) as client, pytest.raises(ActivityWatchResponseError):
        client.find_window_bucket()


@pytest.mark.parametrize("stage", ["buckets", "events"])
@pytest.mark.parametrize("failure", ["timeout", "connection", "status"])
def test_failed_requests_are_not_retried(stage: str, failure: str) -> None:
    def broken() -> httpx.Response:
        if failure == "timeout":
            raise httpx.ReadTimeout("timed out")
        if failure == "connection":
            raise httpx.ConnectError("refused")
        return reply({}, 500)

    handler, attempts = failing_at(stage, broken, WINDOW_BUCKET)
    with connect(handler) as client, pytest.raises(ActivityWatchError):
        client.fetch_events(START, END)
    assert attempts == [stage]


MARKED_BUCKET = f"aw-watcher-window_{MARKER}"


def marked_server(records: object) -> Server:
    return Server(listing(bucket(MARKED_BUCKET) | {"hostname": MARKER}), {MARKED_BUCKET: records})


def marked_failure(stage: str, broken: Callable[[], httpx.Response]) -> Handler:
    return failing_at(stage, broken, MARKED_BUCKET)[0]


def raise_marked(error: type[httpx.RequestError]) -> NoReturn:
    raise error(MARKER)


MARKED_INVALID_EVENT = {
    "timestamp": MARKER,
    "duration": MARKER,
    "data": {"app": MARKER, "title": MARKER, "url": f"https://{MARKER}/{MARKER}"},
}


@pytest.mark.parametrize(
    ("handler", "bucket_id"),
    [
        pytest.param(marked_server([]), f"aw-watcher-window_x{MARKER}", id="no-bucket"),
        pytest.param(marked_server([MARKED_INVALID_EVENT]), None, id="only-invalid-events"),
        pytest.param(marked_server({MARKER: MARKER}), None, id="events-not-a-list"),
        pytest.param(
            Server({MARKED_BUCKET: {"id": MARKED_BUCKET, "created": MARKER}}),
            None,
            id="invalid-bucket",
        ),
        pytest.param(Server([MARKER]), None, id="buckets-not-an-object"),
        pytest.param(
            marked_failure("events", lambda: raise_marked(httpx.ReadTimeout)), None, id="timeout"
        ),
        pytest.param(
            marked_failure("events", lambda: raise_marked(httpx.ConnectError)), None, id="transport"
        ),
        pytest.param(
            marked_failure("events", lambda: httpx.Response(500, text=MARKER)), None, id="status"
        ),
        pytest.param(
            marked_failure("events", lambda: httpx.Response(200, text=MARKER)), None, id="json"
        ),
    ],
)
def test_errors_do_not_expose_recorded_values(handler: Handler, bucket_id: str | None) -> None:
    with connect(handler) as client, pytest.raises(ActivityWatchError) as caught:
        client.fetch_events(START, END, bucket_id)
    error = caught.value
    exposed = [str(error), repr(error), repr(vars(error)), repr(error.args)]
    exposed.append("".join(traceback.format_exception(error)))
    assert not [text for text in exposed if MARKER in text]
    assert error.__cause__ is None
    assert error.__context__ is None


def test_rejects_negative_margin() -> None:
    server = Server()
    with connect(server) as client, pytest.raises(ValueError, match="margin"):
        client.fetch_web_events(START, END, margin=timedelta(microseconds=-1))
    assert server.requests == []
