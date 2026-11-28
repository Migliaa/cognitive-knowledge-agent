from datetime import UTC, datetime, timedelta, timezone

from pydantic import BaseModel

from cognitive_agent.ingestion.models import (
    AggregationResult,
    AttributionResult,
    Bucket,
    FetchResult,
    PageTime,
    Visit,
    WebEvent,
    WebFetchResult,
    WindowEvent,
    WorkSession,
)

LOCAL = datetime(2026, 3, 2, 11, 0, tzinfo=timezone(timedelta(hours=2)))
SECOND = timedelta(seconds=1)
MARKERS = ("MARKER-BUCKET", "MARKER-APP", "MARKER-TITLE", "marker-domain.test")


def build_models() -> list[BaseModel]:
    bucket_id, app, title, domain = MARKERS
    bucket = Bucket(id=bucket_id, created=LOCAL, last_updated=LOCAL)
    window = WindowEvent(timestamp=LOCAL, duration=SECOND, app=app, title=title, domain=domain)
    web = WebEvent(timestamp=LOCAL, duration=SECOND, title=title, domain=domain, incognito=False)
    page = PageTime(title=title, active_duration=SECOND)
    visit = Visit(start=LOCAL, end=LOCAL + SECOND, active_duration=SECOND)
    session = WorkSession(
        app=app,
        domain=domain,
        title=title,
        start=LOCAL,
        end=LOCAL + SECOND,
        active_duration=SECOND,
        visits=(visit,),
        pages=(page,),
    )
    return [
        bucket,
        window,
        web,
        FetchResult(events=(window,), invalid_events=0),
        WebFetchResult(events=(web,), invalid_events=0, bucket_count=1),
        AttributionResult(events=(window,), unmatched_duration=SECOND),
        page,
        visit,
        session,
        AggregationResult(sessions=(session,), discarded_duration=SECOND, discarded_count=1),
    ]


def test_models_normalise_to_utc() -> None:
    expected = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)
    checked = 0
    for model in build_models():
        for name in ("created", "last_updated", "timestamp", "start", "end"):
            value = getattr(model, name, None)
            if value is not None:
                assert value == (expected + SECOND if name == "end" else expected)
                assert value.utcoffset() == timedelta(0)
                checked += 1
    assert checked == 10


def test_model_repr_hides_recorded_values() -> None:
    for model in build_models():
        for text in (repr(model), str(model)):
            assert not [marker for marker in MARKERS if marker in text]
