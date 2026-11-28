from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from types import TracebackType
from typing import Annotated, Self
from urllib.parse import quote, urlsplit

import httpx
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError, model_validator

from cognitive_agent.ingestion.errors import (
    ActivityWatchError,
    ActivityWatchResponseError,
    ActivityWatchTimeoutError,
    ActivityWatchUnavailableError,
    WindowBucketNotFoundError,
)
from cognitive_agent.ingestion.models import (
    Bucket,
    FetchResult,
    TimedEvent,
    UtcDatetime,
    WebEvent,
    WebFetchResult,
    WindowEvent,
    chronological,
    require_non_negative,
)

LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
WINDOW_BUCKET_PREFIX = "aw-watcher-window_"
WEB_BUCKET_PREFIX = "aw-watcher-web-"


def _parse_iso_timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("timestamp must be an ISO 8601 string")
    return datetime.fromisoformat(value)


class _EventRecord(BaseModel):
    timestamp: Annotated[UtcDatetime, BeforeValidator(_parse_iso_timestamp)]
    duration: float = Field(strict=True, ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def _end_is_representable(self) -> Self:
        try:
            self.timestamp + timedelta(seconds=self.duration)
        except OverflowError:
            raise ValueError("event end cannot be represented") from None
        return self


class _WindowData(BaseModel):
    model_config = ConfigDict(strict=True)

    app: str
    title: str


class _WindowRecord(_EventRecord):
    data: _WindowData


class _WebData(BaseModel):
    model_config = ConfigDict(strict=True)

    url: str
    title: str
    incognito: bool


class _WebRecord(_EventRecord):
    data: _WebData


def _parse_window_event(item: object) -> WindowEvent:
    record = _WindowRecord.model_validate(item)
    return WindowEvent(
        timestamp=record.timestamp,
        duration=timedelta(seconds=record.duration),
        app=record.data.app,
        title=record.data.title,
    )


def _parse_web_event(item: object) -> WebEvent:
    record = _WebRecord.model_validate(item)
    return WebEvent(
        timestamp=record.timestamp,
        duration=timedelta(seconds=record.duration),
        title=record.data.title,
        domain=_host_name(record.data.url),
        incognito=record.data.incognito,
    )


def _host_name(url: str) -> str | None:
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    return parts.hostname.lower()


def _parse_events[EventT: TimedEvent](
    payload: object, parse: Callable[[object], EventT]
) -> tuple[list[EventT], int]:
    if not isinstance(payload, list):
        raise ActivityWatchResponseError("ActivityWatch events response is not a list")
    events: list[EventT] = []
    invalid = 0
    for item in payload:
        try:
            events.append(parse(item))
        except ValueError:
            invalid += 1
    if payload and not events:
        raise ActivityWatchResponseError("ActivityWatch returned no valid event")
    return events, invalid


def _clip(event: WindowEvent, start: datetime, end: datetime) -> WindowEvent | None:
    if not event.duration:
        return event if start <= event.timestamp < end else None
    clipped_start = max(event.timestamp, start)
    duration = min(event.end, end) - clipped_start
    if duration <= timedelta(0):
        return None
    return event.model_copy(update={"timestamp": clipped_start, "duration": duration})


def _require_range(start: datetime, end: datetime) -> None:
    if start.utcoffset() is None or end.utcoffset() is None:
        raise ValueError("start and end must be timezone-aware")
    if start.astimezone(UTC) >= end.astimezone(UTC):
        raise ValueError("start must be before end")


def _loopback_url(base_url: str) -> httpx.URL:
    try:
        url = httpx.URL(base_url)
    except httpx.InvalidURL:
        url = httpx.URL()
    if url.scheme != "http" or url.host not in LOOPBACK_HOSTS or url.userinfo:
        raise ValueError("base_url must be an http URL of this machine without user info")
    return url


def _window_candidates(buckets: Mapping[str, object]) -> list[Bucket]:
    records = {key: value for key, value in buckets.items() if key.startswith(WINDOW_BUCKET_PREFIX)}
    try:
        candidates = {key: Bucket.model_validate(value) for key, value in records.items()}
    except ValidationError:
        pass
    else:
        if all(key == bucket.id for key, bucket in candidates.items()):
            return list(candidates.values())
    raise ActivityWatchResponseError("ActivityWatch returned an invalid window bucket")


def _recency(bucket: Bucket) -> tuple[bool, datetime, str]:
    return (bucket.last_updated is not None, bucket.last_updated or bucket.created, bucket.id)


class ActivityWatchClient:
    def __init__(
        self,
        base_url: str = "http://localhost:5600/api/0/",
        timeout_seconds: float = 5.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._http = httpx.Client(
            base_url=_loopback_url(base_url),
            timeout=timeout_seconds,
            transport=transport,
            trust_env=False,
            follow_redirects=False,
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self._http.close()

    def find_window_bucket(self, bucket_id: str | None = None) -> Bucket:
        candidates = _window_candidates(self._list_buckets())
        if bucket_id is not None:
            candidates = [bucket for bucket in candidates if bucket.id == bucket_id]
        if not candidates:
            raise WindowBucketNotFoundError("no matching ActivityWatch window bucket")
        return max(candidates, key=_recency)

    def fetch_events(
        self, start: datetime, end: datetime, bucket_id: str | None = None
    ) -> FetchResult:
        _require_range(start, end)
        start, end = start.astimezone(UTC), end.astimezone(UTC)
        bucket = self.find_window_bucket(bucket_id)
        payload = self._get_events(bucket.id, start, end)
        events, invalid = _parse_events(payload, _parse_window_event)
        clipped = (_clip(event, start, end) for event in events)
        return FetchResult(
            events=tuple(chronological(event for event in clipped if event is not None)),
            invalid_events=invalid,
        )

    def fetch_web_events(
        self,
        start: datetime,
        end: datetime,
        browser: str = "chrome",
        margin: timedelta = timedelta(seconds=5),
    ) -> WebFetchResult:
        _require_range(start, end)
        require_non_negative(margin=margin)
        widened_start = start.astimezone(UTC) - margin
        widened_end = end.astimezone(UTC) + margin
        name = f"{WEB_BUCKET_PREFIX}{browser}"
        bucket_ids = sorted(
            key for key in self._list_buckets() if key == name or key.startswith(f"{name}_")
        )
        events: list[WebEvent] = []
        invalid = 0
        for bucket_id in bucket_ids:
            payload = self._get_events(bucket_id, widened_start, widened_end)
            bucket_events, bucket_invalid = _parse_events(payload, _parse_web_event)
            events += bucket_events
            invalid += bucket_invalid
        return WebFetchResult(
            events=tuple(events), invalid_events=invalid, bucket_count=len(bucket_ids)
        )

    def _list_buckets(self) -> Mapping[str, object]:
        payload = self._get_json("buckets/")
        if not isinstance(payload, dict):
            raise ActivityWatchResponseError("ActivityWatch bucket response is not an object")
        return payload

    def _get_events(self, bucket_id: str, start: datetime, end: datetime) -> object:
        segment = quote(bucket_id, safe="", errors="replace")
        params = {"start": start.isoformat(), "end": end.isoformat(), "limit": "-1"}
        return self._get_json(f"buckets/{segment}/events", params)

    def _get_json(self, path: str, params: Mapping[str, str] | None = None) -> object:
        # Raising after the handlers keeps the underlying exception, which can quote recorded
        # values, out of __context__.
        failure: ActivityWatchError
        try:
            response = self._http.get(path, params=params)
            if response.is_success:
                payload: object = response.json()
                return payload
            failure = ActivityWatchResponseError(
                f"ActivityWatch returned HTTP {response.status_code}"
            )
        except httpx.TimeoutException:
            failure = ActivityWatchTimeoutError("ActivityWatch did not answer in time")
        except httpx.RequestError:
            failure = ActivityWatchUnavailableError("ActivityWatch is not reachable")
        except (ValueError, RecursionError):
            failure = ActivityWatchResponseError("ActivityWatch returned invalid JSON")
        except httpx.InvalidURL:
            failure = ActivityWatchResponseError("ActivityWatch returned an unusable bucket id")
        raise failure
