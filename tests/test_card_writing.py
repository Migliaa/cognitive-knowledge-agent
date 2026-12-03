import hashlib
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import pytest

from cognitive_agent.processing.cards import (
    AddImage,
    Card,
    CreateCard,
    CreateTemplate,
    InvalidChangeError,
    Operation,
    UpdateCard,
)
from cognitive_agent.processing.changes import NoteStore
from cognitive_agent.processing.notes import Note, read_notes
from cognitive_agent.processing.templates import CardType, read_card_types
from notes_support import snapshot, write_note

pytestmark = pytest.mark.usefixtures("refuse_network")

PNG = b"\x89PNG\r\n\x1a\n rest of the picture"
JPEG = b"\xff\xd8\xff rest of the photo"
WHEN = datetime(2026, 12, 2, 8, 15, 30, tzinfo=UTC)
LIMIT = 10 * 1024 * 1024


@pytest.fixture
def notes(tmp_path: Path) -> Path:
    root = tmp_path / "notes"
    root.mkdir()
    return root


@pytest.fixture
def store(notes: Path, tmp_path: Path) -> NoteStore:
    return NoteStore(notes, tmp_path / "local" / "changes")


def card(name: str = "rate-limit", **values: object) -> Card:
    given = {
        "name": name,
        "title": "Rate limiting",
        "source": "https://example.com/watch?v=abc&t=2459s",
        "date": WHEN,
        "type": "note",
        "body": "Some text.",
    }
    return Card.model_validate(given | values)


def refused(store: NoteStore, notes: Path, operations: Sequence[Operation]) -> None:
    before = snapshot(notes)
    with pytest.raises(InvalidChangeError):
        store.apply(operations)
    assert snapshot(notes) == before
    assert store.changes() == ()


def note_at(notes: Path, path: str) -> Note:
    return next(note for note in read_notes(notes).notes if note.path == path)


def text_of(note: Note) -> str:
    return "".join(section.text for section in note.sections)


@pytest.mark.parametrize(
    "values",
    [
        {},
        {"category": "study", "takeaway": "Reject early", "valid_for": "small model"},
        {"title": '"Quoted title"', "source": "'quoted'", "takeaway": '""twice""'},
        {"title": "  Spaced  ", "takeaway": " also spaced ", "body": "\n\nSome text.\n\n\n"},
        {"title": "A: colon --- [x]", "body": "---\nnot a header"},
        {"date": datetime(2026, 12, 2, tzinfo=UTC), "body": "One\r\nTwo [[other]]"},
    ],
)
def test_written_card_is_read_back(
    notes: Path, store: NoteStore, values: dict[str, object]
) -> None:
    written = Card.model_validate(card().model_dump() | values)

    store.apply([CreateCard(card=written)])

    note = note_at(notes, "rate-limit.md")
    assert (note.title, note.source, note.date) == (
        written.title.strip(),
        written.source.strip(),
        written.date,
    )
    assert (note.category, note.type) == (written.category or "reference", "note")
    assert note.takeaway == (written.takeaway.strip() if written.takeaway else None)
    assert note.valid_for == written.valid_for
    assert text_of(note) == written.body.replace("\r\n", "\n").strip()


def test_update_keeps_other_header_keys(notes: Path, store: NoteStore) -> None:
    old = (
        "---\ntitle: Old\ntags:\n- one\n- two\ncategory: known\ntakeaway: Old idea\n"
        "author: someone\n  and more\n---\nOld body.\n"
    )
    write_note(notes, "deep/down/rate-limit.md", old)

    store.apply([UpdateCard(card=card(body="New body."))])

    assert not (notes / "rate-limit.md").exists()
    written = (notes / "deep/down/rate-limit.md").read_text(encoding="utf-8")
    assert "tags:\n- one\n- two\n" in written and "author: someone\n  and more\n" in written
    note = note_at(notes, "deep/down/rate-limit.md")
    assert (note.title, note.category, note.takeaway) == ("Rate limiting", "reference", None)
    assert text_of(note) == "New body."


@pytest.mark.parametrize(
    "values",
    [
        {"name": ""},
        {"name": ".hidden"},
        {"name": "a/b"},
        {"name": "a\\b"},
        {"name": ".."},
        {"name": "C:x"},
        {"name": "what?"},
        {"name": "dot."},
        {"name": "con"},
        {"name": "a[b"},
        {"name": "a]b"},
        {"name": "a|b"},
        {"name": "a#b"},
        {"name": "line\nbreak"},
        {"title": " "},
        {"title": "two\nlines"},
        {"source": ""},
        {"source": "two\rlines"},
        {"category": "unknown"},
        {"category": ""},
        {"type": "unknown"},
        {"takeaway": " "},
        {"takeaway": "two lines"},
        {"valid_for": ""},
        {"body": " \n\t\n"},
        {"body": "​"},
        {"title": "broken \ud800"},
    ],
)
def test_invalid_cards_are_refused(
    notes: Path, store: NoteStore, values: dict[str, object]
) -> None:
    refused(store, notes, [CreateCard(card=card().model_copy(update=values))])


@pytest.mark.parametrize(
    "operation",
    [
        CreateCard(card=card("Taken")),
        CreateCard(card=card("broken")),
        CreateCard(card=card("plain")),
        UpdateCard(card=card("absent")),
        UpdateCard(card=card("twice")),
        UpdateCard(card=card("broken")),
        UpdateCard(card=card("TAKEN")),
    ],
)
def test_names_must_identify_one_note(notes: Path, store: NoteStore, operation: Operation) -> None:
    write_note(notes, "sub/taken.md")
    write_note(notes, "twice.md")
    write_note(notes, "sub/twice.txt")
    write_note(notes, "sub/broken.md", "---\nunclosed")
    write_note(notes, "plain.txt")

    refused(store, notes, [operation])


@pytest.mark.parametrize(
    "body",
    [
        "## Problem\nx",
        "## Solution\nx\n\n## Cost\n### Deeper\ny",
        "## Problem\n```\n# not a heading\n## Other\n```\n## Cost\nx",
        "\n\n## Problem\n### Only a deeper heading\n",
    ],
)
def test_card_sections_follow_the_template(notes: Path, store: NoteStore, body: str) -> None:
    store.apply([CreateCard(card=card(type="pattern", body=body))])

    assert note_at(notes, "rate-limit.md").type == "pattern"


@pytest.mark.parametrize(
    "body",
    [
        "## Unknown\nx",
        "## Cost\nx\n## Problem\ny",
        "## Problem\nx\n## Problem\ny",
        "## Problem\n\n## Cost\ny",
        "## Problem\nx\n## Cost",
        "Just text.",
        "# Problem\nx",
        "## Problem\nx\n# Title\ny",
        "Leading text.\n## Problem\nx",
        "### Deeper first\n## Problem\nx",
    ],
)
def test_card_sections_outside_the_template_are_refused(
    notes: Path, store: NoteStore, body: str
) -> None:
    refused(store, notes, [CreateCard(card=card(type="pattern", body=body))])

    write_note(notes, "by-hand.md", f"---\ntype: pattern\n---\n{body}")
    assert note_at(notes, "by-hand.md").type == "pattern"


def test_note_type_takes_any_body(notes: Path, store: NoteStore) -> None:
    store.apply([CreateCard(card=card(body="# Title\n\nText.\n## Anything"))])

    assert note_at(notes, "rate-limit.md").type == "note"


def test_written_template_gives_a_type(notes: Path, store: NoteStore) -> None:
    written = CardType(name="talk-claim", description=' "Quoted" talk ', sections=(" Claim ", "C#"))

    store.apply([CreateTemplate(card_type=written)])

    result = read_card_types(notes)
    assert result.skipped == ()
    read = next(card_type for card_type in result.types if card_type.name == "talk-claim")
    assert (read.description, read.sections) == ('"Quoted" talk', ("Claim", "C#"))


def test_image_is_stored_by_hash(notes: Path, store: NoteStore) -> None:
    png, jpeg = AddImage(data=PNG), AddImage(data=JPEG)
    assert png.name == f"{hashlib.sha256(PNG).hexdigest()}.png"
    assert jpeg.name == f"{hashlib.sha256(JPEG).hexdigest()}.jpg"

    change = store.apply([png, jpeg])

    assert (notes / "figures" / png.name).read_bytes() == PNG
    assert (notes / "figures" / jpeg.name).read_bytes() == JPEG
    assert [file.path for file in change.files] == [f"figures/{png.name}", f"figures/{jpeg.name}"]
    before = snapshot(notes)

    again = store.apply([png])

    assert again.files == () and snapshot(notes) == before
    store.apply([AddImage(data=PNG[:8].ljust(LIMIT, b"x"))])


def test_other_bytes_under_an_image_name_are_refused(notes: Path, store: NoteStore) -> None:
    image = AddImage(data=PNG)
    write_note(notes, f"figures/{image.name}", JPEG)

    refused(store, notes, [image])


@pytest.mark.parametrize(
    "operation",
    [
        CreateTemplate(card_type=CardType(name="concept", description="x", sections=("A",))),
        CreateTemplate(card_type=CardType(name="mine", description="x", sections=("A",))),
        CreateTemplate(card_type=CardType(name="Bad", description="x", sections=("A",))),
        CreateTemplate(card_type=CardType(name="../up", description="x", sections=("A",))),
        CreateTemplate(card_type=CardType(name="new", description=" ", sections=("A",))),
        CreateTemplate(card_type=CardType(name="new", description="a\nb", sections=("A",))),
        CreateTemplate(card_type=CardType(name="new", description="x", sections=("A", "A "))),
        CreateTemplate(card_type=CardType(name="new", description="x", sections=("",))),
        CreateTemplate(card_type=CardType(name="new", description="x", sections=("A\n## B",))),
        CreateTemplate(card_type=CardType(name="new", description="x", sections=("A ##",))),
        AddImage(data=b"GIF89a not accepted"),
        AddImage(data=b""),
        AddImage(data=PNG[:8].ljust(LIMIT + 1, b"x")),
    ],
    ids=lambda operation: type(operation).__name__,
)
def test_invalid_templates_and_images_are_refused(
    notes: Path, store: NoteStore, operation: Operation
) -> None:
    write_note(notes, ".types/mine.md", "broken template")

    refused(store, notes, [operation])
