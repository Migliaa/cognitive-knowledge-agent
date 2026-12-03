from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from cognitive_agent.processing.models import Category
from cognitive_agent.processing.texts import prepare_inbox
from notes_support import make_directory_link, snapshot
from server_support import Connect, connect, error_of, home, text_of

__all__ = ["connect", "home"]

VALID: dict[str, Any] = {
    "text": "The retry doubles the wait.",
    "title": "Retries",
    "source": "a chat about retries",
}


def test_saved_text_is_read_back(connect: Connect, home: Path) -> None:
    client = connect(home)
    before = datetime.now(UTC) - timedelta(seconds=1)
    body = "---\ntitle: not a header\n---\nBody after look-alike lines."
    result = client.call(
        "save_text",
        {"text": body, "title": '"quoted"', "source": "  a talk  ", "category": "study"},
    )

    message = text_of(result)
    (saved,) = prepare_inbox(home / "inbox").texts
    (name,) = saved.files
    assert not result.is_error
    assert name.endswith(".md") and name in message
    assert "searchable only after the curator" in message
    assert (saved.title, saved.source, saved.category) == ('"quoted"', "a talk", Category.STUDY)
    assert before <= saved.date <= datetime.now(UTC)
    assert saved.body == body


def test_longest_text_is_saved(connect: Connect, home: Path) -> None:
    result = connect(home).call("save_text", VALID | {"text": "x" * 200_000})

    assert not result.is_error
    (saved,) = prepare_inbox(home / "inbox").texts
    assert len(saved.body) == 200_000


def test_saving_never_overwrites(connect: Connect, home: Path) -> None:
    client = connect(home)
    first = client.call("save_text", VALID)
    held = snapshot(home / "inbox")
    second = client.call("save_text", VALID)

    now = snapshot(home / "inbox")
    assert not first.is_error and not second.is_error
    assert len(now) == 2
    assert all(now[name] == content for name, content in held.items())
    (saved,) = prepare_inbox(home / "inbox").texts
    assert saved.category is Category.REFERENCE


@pytest.mark.parametrize(
    "change",
    [
        {"title": "   "},
        {"title": "two\nlines"},
        {"source": ""},
        {"source": "two lines"},
        {"category": "unknown"},
        {"text": " \n​\n"},
        {"text": "x" * 200_001},
        {"text": "broken \ud800"},
    ],
)
def test_invalid_save_writes_nothing(connect: Connect, home: Path, change: dict[str, str]) -> None:
    result = connect(home).call("save_text", VALID | change)

    assert result.is_error
    assert list((home / "inbox").iterdir()) == []


def test_save_refuses_links(connect: Connect, home: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (home / "inbox").rmdir()
    make_directory_link(home / "inbox", outside)

    message = error_of(connect(home).call("save_text", VALID))

    assert "inbox/ is a link" in message
    assert list(outside.iterdir()) == []


def test_interrupted_save_leaves_no_file(
    connect: Connect, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    open_file = Path.open

    class FullDisk:
        def __init__(self, path: Path) -> None:
            self._stream = open_file(path, "xb")

        def __enter__(self) -> "FullDisk":
            return self

        def __exit__(self, *details: object) -> None:
            self._stream.close()

        def write(self, data: bytes) -> None:
            self._stream.write(data[:5])
            raise OSError("disk full")

    def failing(path: Path, mode: str = "r", *arguments: Any, **options: Any) -> Any:
        if mode == "xb":
            return FullDisk(path)
        return open_file(path, mode, *arguments, **options)

    client = connect(home)
    monkeypatch.setattr(Path, "open", failing)

    message = error_of(client.call("save_text", VALID))

    assert "could not be written" in message
    assert list((home / "inbox").iterdir()) == []
