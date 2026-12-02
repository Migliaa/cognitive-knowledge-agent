from datetime import UTC, datetime
from pathlib import Path

import pytest

from cognitive_agent.ingestion.inbox import SkipReason
from cognitive_agent.processing.notes import NotesNotFoundError, read_notes
from cognitive_agent.processing.texts import prepare_inbox
from notes_support import write_note
from test_inbox_reading import make_directory_link

pytestmark = pytest.mark.usefixtures("refuse_network")


@pytest.fixture
def notes(tmp_path: Path) -> Path:
    root = tmp_path / "notes"
    root.mkdir()
    return root


def test_notes_follow_inbox_reading_rules(notes: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    write_note(outside, "secret.md", "Not to be read.")
    write_note(notes, "plain.md", "# Plain heading\n\nBody one.")
    header = "---\ntitle: Given\nsource: book\ndate: 2026-01-05\n---\n"
    write_note(notes, "headed.md", header + "Body two.")
    write_note(notes, "nested/deeper/c.TXT", "Body three.")
    write_note(notes, "paper.pdf", "Unsupported.")
    write_note(notes, ".hidden.md", "Hidden.")
    write_note(notes, "latin.md", "caf\xe9".encode("latin-1"))
    write_note(notes, "broken.md", "---\ntitle: Open header\nBody.")
    write_note(notes, "empty.md", "​ \n")
    make_directory_link(notes / "folder-link", outside)

    result = read_notes(notes)
    inbox = prepare_inbox(notes)

    assert [note.path for note in result.notes] == sorted(
        name for text in inbox.texts for name in text.files
    )
    assert result.skipped == inbox.skipped
    assert {SkipReason.LINK, SkipReason.HIDDEN, SkipReason.NOT_UTF8} <= {
        skipped.reason for skipped in result.skipped
    }
    by_path = {text.files[0]: text for text in inbox.texts}
    for note in result.notes:
        text = by_path[note.path]
        assert (note.title, note.source, note.date) == (text.title, text.source, text.date)
    headed = next(note for note in result.notes if note.path == "headed.md")
    assert (headed.title, headed.source) == ("Given", "book")
    assert headed.date == datetime(2026, 1, 5, tzinfo=UTC)
    plain = next(note for note in result.notes if note.path == "plain.md")
    assert plain.title == "Plain heading"
    assert plain.source == "plain.md"


def test_missing_notes_root_raises(tmp_path: Path) -> None:
    with pytest.raises(NotesNotFoundError):
        read_notes(tmp_path / "absent")

    (tmp_path / "file").write_text("not a folder", encoding="utf-8")
    with pytest.raises(NotesNotFoundError):
        read_notes(tmp_path / "file")


def test_identical_bodies_stay_two_notes(notes: Path) -> None:
    write_note(notes, "one.md", "Same body.")
    write_note(notes, "two/other.md", "Same body.")

    result = read_notes(notes)

    assert [note.path for note in result.notes] == ["one.md", "two/other.md"]
    assert all(note.sections[0].text == "Same body." for note in result.notes)


def test_notes_are_split_into_sections(notes: Path) -> None:
    paragraph = " ".join(["A sentence of the note."] * 40)
    body = (
        "# Big note\n\n## One\n\n"
        + (paragraph + "\n\n") * 4
        + "## Two\n\n"
        + " ".join([paragraph] * 3)
    )
    write_note(notes, "big.md", body)
    write_note(notes, "exact.md", "x" * 4000)
    write_note(notes, "over.md", "y" * 4001)

    result = {note.path: note for note in read_notes(notes).notes}

    big = result["big.md"].sections
    assert len(body) > 4000 and len(big) > 1
    assert all(len(section.text) <= 4000 for section in big)
    assert "".join(section.text for section in big) == body
    assert big[-1].heading_path == ("Big note", "Two")
    assert len(result["exact.md"].sections) == 1
    assert len(result["over.md"].sections) == 2
    assert result["over.md"].sections[1].context is not None


def test_notes_reject_small_limit(notes: Path) -> None:
    write_note(notes, "a.md", "Text.")

    with pytest.raises(ValueError, match="1000"):
        read_notes(notes, max_section_chars=999)
    assert read_notes(notes, max_section_chars=1000).notes


def test_notes_are_unchanged(notes: Path) -> None:
    write_note(notes, "a.md", "# A\n\nText.")
    write_note(notes, "sub/b.txt", "Other text.")
    write_note(notes, "bad.md", "---\nunclosed")
    before = snapshot(notes)

    read_notes(notes)

    assert snapshot(notes) == before


def snapshot(root: Path) -> dict[str, tuple[bytes, int]]:
    return {
        path.relative_to(root).as_posix(): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }
