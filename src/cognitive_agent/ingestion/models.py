from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Annotated

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field


def _to_utc(value: datetime) -> datetime:
    try:
        return value.astimezone(UTC)
    except OverflowError:
        raise ValueError("timestamp cannot be represented in UTC") from None


UtcDatetime = Annotated[AwareDatetime, AfterValidator(_to_utc)]


class FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True)


class Bucket(FrozenModel):
    id: str = Field(repr=False)
    created: UtcDatetime
    last_updated: UtcDatetime | None = None


class TimedEvent(FrozenModel):
    timestamp: UtcDatetime
    duration: timedelta

    @property
    def end(self) -> datetime:
        return self.timestamp + self.duration


class WindowEvent(TimedEvent):
    app: str = Field(repr=False)
    title: str = Field(repr=False)
    domain: str | None = Field(default=None, repr=False)


class WebEvent(TimedEvent):
    title: str = Field(repr=False)
    domain: str | None = Field(repr=False)
    incognito: bool


class FetchResult(FrozenModel):
    events: tuple[WindowEvent, ...]
    invalid_events: int


class WebFetchResult(FrozenModel):
    events: tuple[WebEvent, ...]
    invalid_events: int
    bucket_count: int


class AttributionResult(FrozenModel):
    events: tuple[WindowEvent, ...]
    unmatched_duration: timedelta


class PageTime(FrozenModel):
    title: str = Field(repr=False)
    active_duration: timedelta


class Visit(FrozenModel):
    start: UtcDatetime
    end: UtcDatetime
    active_duration: timedelta


class WorkSession(FrozenModel):
    app: str = Field(repr=False)
    domain: str | None = Field(repr=False)
    title: str | None = Field(repr=False)
    start: UtcDatetime
    end: UtcDatetime
    active_duration: timedelta
    visits: tuple[Visit, ...]
    pages: tuple[PageTime, ...]


class AggregationResult(FrozenModel):
    sessions: tuple[WorkSession, ...]
    discarded_duration: timedelta
    discarded_count: int


def chronological(events: Iterable[WindowEvent]) -> list[WindowEvent]:
    return sorted(
        events,
        key=lambda event: (
            event.timestamp,
            event.duration,
            event.app,
            event.title,
            event.domain is not None,
            event.domain or "",
        ),
    )


def require_non_negative(**durations: timedelta) -> None:
    for name, duration in durations.items():
        if duration < timedelta(0):
            raise ValueError(f"{name} must not be negative")
