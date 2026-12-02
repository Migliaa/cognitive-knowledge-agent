import json
import logging
import os
import traceback
from collections.abc import Callable
from pathlib import Path

import pytest

from cognitive_agent.processing.models import InboxResult, InboxText
from cognitive_agent.processing.record import (
    DuplicateMarkError,
    InboxRecord,
    RecordError,
    UnknownTextError,
)
from cognitive_agent.processing.texts import prepare_inbox
from notes_support import MODIFIED, write_note

pytestmark = pytest.mark.usefixtures("refuse_network")

MARKER = "-".join(["zz", "private", "content"])
UNKNOWN = "0" * 64
FIRST_ID = "a" * 64
SECOND_ID = "b" * 64
PROCESSED = "processed.json"
DUPLICATES = "duplicates.json"


@pytest.fixture
def inbox_root(tmp_path: Path) -> Path:
    root = tmp_path / "inbox"
    write_note(root, "a.md", "Alpha text.")
    write_note(root, "b.md", "Beta text.")
    write_note(root, "c.md", "Gamma text.")
    return root


@pytest.fixture
def inbox(inbox_root: Path) -> InboxResult:
    return prepare_inbox(inbox_root)


@pytest.fixture
def directory(tmp_path: Path) -> Path:
    return tmp_path / "local" / "record"


@pytest.fixture
def record(directory: Path) -> InboxRecord:
    return InboxRecord(directory)


def id_of(inbox: InboxResult, name: str) -> str:
    return next(text.id for text in inbox.texts if name in text.files)


def names(texts: tuple[InboxText, ...]) -> list[str]:
    return [text.files[0] for text in texts]


def snapshot(root: Path) -> dict[str, tuple[bytes, int]]:
    return {
        path.relative_to(root).as_posix(): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in root.rglob("*")
        if path.is_file()
    }


def aged_snapshot(root: Path) -> dict[str, tuple[bytes, int]]:
    """Move every file into the past first, so that any later write shows."""
    for path in root.rglob("*"):
        os.utime(path, (MODIFIED.timestamp(), MODIFIED.timestamp()))
    return snapshot(root)


def test_everything_is_pending_without_a_record(
    tmp_path: Path, inbox: InboxResult, record: InboxRecord
) -> None:
    assert record.pending(inbox) == inbox.texts
    assert record.processed() == frozenset()
    assert record.duplicates() == {}
    assert [path.name for path in tmp_path.iterdir()] == ["inbox"]


def test_processed_text_is_not_pending(
    inbox: InboxResult, record: InboxRecord, directory: Path
) -> None:
    record.mark_processed(inbox, id_of(inbox, "a.md"))
    assert names(record.pending(inbox)) == ["b.md", "c.md"]
    assert names(InboxRecord(directory).pending(inbox)) == ["b.md", "c.md"]

    before = aged_snapshot(directory)
    record.mark_processed(inbox, id_of(inbox, "a.md"))
    assert snapshot(directory) == before


def test_unknown_text_cannot_be_marked_processed(
    inbox: InboxResult, record: InboxRecord, directory: Path
) -> None:
    with pytest.raises(UnknownTextError):
        record.mark_processed(inbox, UNKNOWN)
    assert not directory.exists()


def test_marks_follow_content(inbox_root: Path, inbox: InboxResult, record: InboxRecord) -> None:
    record.mark_processed(inbox, id_of(inbox, "a.md"))

    write_note(inbox_root, "a.md", "Alpha text, edited.")
    assert "a.md" in names(record.pending(prepare_inbox(inbox_root)))
    write_note(inbox_root, "a.md", "Alpha text.")
    assert "a.md" not in names(record.pending(prepare_inbox(inbox_root)))
    write_note(inbox_root, "a.md", "---\ntitle: Renamed\n---\nAlpha text.")
    assert "a.md" not in names(record.pending(prepare_inbox(inbox_root)))


def test_duplicate_is_hidden_while_original_is_present(
    inbox: InboxResult, record: InboxRecord
) -> None:
    record.mark_duplicate(inbox, id_of(inbox, "b.md"), id_of(inbox, "a.md"))
    assert names(record.pending(inbox)) == ["a.md", "c.md"]
    record.mark_processed(inbox, id_of(inbox, "a.md"))
    assert names(record.pending(inbox)) == ["c.md"]


@pytest.mark.parametrize("replacement", ["Alpha text, edited.", None])
def test_duplicate_returns_when_original_is_gone(
    inbox_root: Path, inbox: InboxResult, record: InboxRecord, replacement: str | None
) -> None:
    original, duplicate = id_of(inbox, "a.md"), id_of(inbox, "b.md")
    record.mark_duplicate(inbox, duplicate, original)

    if replacement is None:
        (inbox_root / "a.md").unlink()
    else:
        write_note(inbox_root, "a.md", replacement)
    changed = prepare_inbox(inbox_root)
    assert "b.md" in names(record.pending(changed))
    assert record.duplicates() == {duplicate: original}

    write_note(inbox_root, "a.md", "Alpha text.")
    assert "b.md" not in names(record.pending(prepare_inbox(inbox_root)))

    record.mark_processed(inbox, duplicate)
    assert "b.md" not in names(record.pending(changed))


def test_invalid_duplicate_marks_are_refused(
    inbox_root: Path, inbox: InboxResult, record: InboxRecord, directory: Path
) -> None:
    a, b, c = (id_of(inbox, name) for name in ("a.md", "b.md", "c.md"))
    record.mark_duplicate(inbox, b, a)
    record.mark_duplicate(inbox, c, b)
    (inbox_root / "b.md").unlink()
    without_b = prepare_inbox(inbox_root)
    before = aged_snapshot(directory)

    refused: list[tuple[InboxResult, str, str, type[Exception]]] = [
        (inbox, UNKNOWN, a, UnknownTextError),
        (inbox, a, UNKNOWN, UnknownTextError),
        (inbox, a, a, DuplicateMarkError),
        (inbox, a, b, DuplicateMarkError),
        (without_b, a, c, DuplicateMarkError),
        (inbox, c, a, DuplicateMarkError),
    ]
    for seen, duplicate, original, error in refused:
        with pytest.raises(error):
            record.mark_duplicate(seen, duplicate, original)
        assert snapshot(directory) == before

    record.mark_duplicate(inbox, b, a)
    assert snapshot(directory) == before


def test_duplicate_chains_are_accepted(inbox: InboxResult, record: InboxRecord) -> None:
    record.mark_duplicate(inbox, id_of(inbox, "c.md"), id_of(inbox, "b.md"))
    record.mark_duplicate(inbox, id_of(inbox, "b.md"), id_of(inbox, "a.md"))
    assert names(record.pending(inbox)) == ["a.md"]


def test_marks_can_be_listed_and_removed(
    inbox_root: Path, inbox: InboxResult, record: InboxRecord, directory: Path
) -> None:
    a, b, c = (id_of(inbox, name) for name in ("a.md", "b.md", "c.md"))
    record.unmark_processed(a)
    record.unmark_duplicate(c)
    assert not directory.exists()

    record.mark_processed(inbox, a)
    record.mark_duplicate(inbox, c, b)
    assert record.processed() == {a}
    assert record.duplicates() == {c: b}

    (inbox_root / "a.md").unlink()
    (inbox_root / "c.md").unlink()
    record.unmark_processed(a)
    record.unmark_duplicate(c)
    assert record.processed() == frozenset()
    assert record.duplicates() == {}
    assert record.pending(inbox) == inbox.texts

    before = aged_snapshot(directory)
    record.unmark_processed(a)
    record.unmark_duplicate(c)
    assert snapshot(directory) == before


def test_resets_are_independent(inbox: InboxResult, record: InboxRecord, directory: Path) -> None:
    a, b, c = (id_of(inbox, name) for name in ("a.md", "b.md", "c.md"))
    record.mark_processed(inbox, a)
    record.mark_duplicate(inbox, c, b)

    before = aged_snapshot(directory)
    record.reset_processed()
    assert record.processed() == frozenset()
    assert snapshot(directory) == {DUPLICATES: before[DUPLICATES]}

    record.mark_processed(inbox, a)
    before = aged_snapshot(directory)
    record.reset_duplicates()
    assert record.duplicates() == {}
    assert snapshot(directory) == {PROCESSED: before[PROCESSED]}


@pytest.mark.parametrize(
    ("damaged", "intact", "reset"),
    [
        (PROCESSED, DUPLICATES, InboxRecord.reset_processed),
        (DUPLICATES, PROCESSED, InboxRecord.reset_duplicates),
    ],
)
def test_reset_recovers_a_damaged_file(
    inbox: InboxResult,
    record: InboxRecord,
    directory: Path,
    damaged: str,
    intact: str,
    reset: Callable[[InboxRecord], None],
) -> None:
    record.mark_processed(inbox, id_of(inbox, "a.md"))
    record.mark_duplicate(inbox, id_of(inbox, "c.md"), id_of(inbox, "b.md"))
    (directory / damaged).write_bytes(b"\xff{")
    before = aged_snapshot(directory)

    reset(record)

    assert snapshot(directory) == {intact: before[intact]}
    assert len(record.pending(inbox)) == 2


def test_reset_removes_a_directory_only_when_empty(record: InboxRecord, directory: Path) -> None:
    path = directory / PROCESSED
    path.mkdir(parents=True)
    record.reset_processed()
    assert not path.exists()

    kept = write_note(path, "kept.md")
    with pytest.raises(RecordError, match=PROCESSED):
        record.reset_processed()
    assert kept.exists()


@pytest.mark.parametrize(
    ("name", "content"),
    [
        (PROCESSED, None),
        (DUPLICATES, None),
        (PROCESSED, "["),
        (DUPLICATES, "{"),
        (PROCESSED, "{}"),
        (DUPLICATES, "[]"),
        (PROCESSED, json.dumps(["abc"])),
        (DUPLICATES, json.dumps({FIRST_ID: "abc"})),
        (DUPLICATES, json.dumps({FIRST_ID: SECOND_ID, SECOND_ID: FIRST_ID})),
    ],
)
def test_damaged_record_is_reported(
    inbox: InboxResult, record: InboxRecord, directory: Path, name: str, content: str | None
) -> None:
    path = directory / name
    directory.mkdir(parents=True)
    if content is None:
        path.mkdir()
    else:
        path.write_text(content, encoding="utf-8", newline="")
    before = aged_snapshot(directory)

    with pytest.raises(RecordError, match=name):
        record.pending(inbox)
    with pytest.raises(RecordError, match=name):
        if name == PROCESSED:
            record.mark_processed(inbox, id_of(inbox, "a.md"))
        else:
            record.mark_duplicate(inbox, id_of(inbox, "b.md"), id_of(inbox, "a.md"))

    assert snapshot(directory) == before
    assert path.exists()


def test_failed_write_keeps_previous_content(
    inbox: InboxResult, record: InboxRecord, directory: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a = id_of(inbox, "a.md")
    record.mark_processed(inbox, a)
    before = aged_snapshot(directory)

    def fail(*arguments: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(RecordError, match=PROCESSED):
        record.mark_processed(inbox, id_of(inbox, "b.md"))

    assert snapshot(directory) == before
    assert record.processed() == {a}


def test_only_the_record_directory_changes(
    tmp_path: Path, inbox: InboxResult, record: InboxRecord, directory: Path
) -> None:
    write_note(tmp_path / "notes", "card.md", "A note.")
    a, b, c = (id_of(inbox, name) for name in ("a.md", "b.md", "c.md"))
    before = aged_snapshot(tmp_path)

    record.mark_processed(inbox, a)
    record.mark_duplicate(inbox, c, b)
    record.unmark_processed(a)
    record.unmark_duplicate(c)
    record.mark_processed(inbox, a)
    record.mark_duplicate(inbox, c, b)
    record.reset_processed()
    record.reset_duplicates()
    record.mark_processed(inbox, a)

    after = snapshot(tmp_path)
    record_file = (directory / PROCESSED).relative_to(tmp_path).as_posix()
    assert after.pop(record_file)
    assert after == before


def test_write_does_not_reuse_an_existing_file(
    tmp_path: Path, inbox: InboxResult, record: InboxRecord, directory: Path
) -> None:
    note = write_note(tmp_path / "notes", "card.md", "A note.")
    directory.mkdir(parents=True)
    os.link(note, directory / f"{PROCESSED}.new")

    record.mark_processed(inbox, id_of(inbox, "a.md"))

    assert note.read_text(encoding="utf-8") == "A note."
    assert record.processed() == {id_of(inbox, "a.md")}


def test_record_holds_only_ids(inbox: InboxResult, record: InboxRecord, directory: Path) -> None:
    a, b, c = (id_of(inbox, name) for name in ("a.md", "b.md", "c.md"))
    record.mark_processed(inbox, a)
    record.mark_duplicate(inbox, c, b)

    assert sorted(path.name for path in directory.iterdir()) == [DUPLICATES, PROCESSED]
    assert json.loads((directory / PROCESSED).read_bytes()) == [a]
    assert json.loads((directory / DUPLICATES).read_bytes()) == {c: b}


def test_default_record_directory(
    tmp_path: Path, inbox: InboxResult, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    InboxRecord().mark_processed(inbox, id_of(inbox, "a.md"))
    assert (tmp_path / "local" / "record" / PROCESSED).is_file()


def test_record_errors_do_not_quote_content(
    inbox: InboxResult, record: InboxRecord, directory: Path
) -> None:
    a = id_of(inbox, "a.md")
    errors: list[Exception] = []

    def collect(action: Callable[[], object]) -> None:
        with pytest.raises((RecordError, UnknownTextError, DuplicateMarkError)) as caught:
            action()
        errors.append(caught.value)

    collect(lambda: record.mark_processed(inbox, MARKER))
    collect(lambda: record.mark_duplicate(inbox, a, MARKER))
    collect(lambda: record.mark_duplicate(inbox, a, a))
    directory.mkdir(parents=True)
    for content in (MARKER, json.dumps([MARKER]), json.dumps({MARKER: MARKER})):
        (directory / PROCESSED).write_text(content, encoding="utf-8")
        collect(record.processed)

    for error in errors:
        shown = str(error) + repr(error) + "".join(traceback.format_exception(error))
        assert MARKER not in shown
        assert a not in shown


def test_record_writes_no_logs(
    inbox: InboxResult, record: InboxRecord, directory: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    a, b = id_of(inbox, "a.md"), id_of(inbox, "b.md")
    record.mark_processed(inbox, a)
    record.mark_duplicate(inbox, b, a)
    record.pending(inbox)
    record.unmark_processed(a)
    record.unmark_duplicate(b)
    record.reset_processed()
    record.reset_duplicates()
    directory.mkdir(parents=True, exist_ok=True)
    (directory / PROCESSED).write_text("[", encoding="utf-8")
    with pytest.raises(RecordError):
        record.pending(inbox)
    assert caplog.records == []
