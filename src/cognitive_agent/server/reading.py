import re
from collections.abc import Callable
from pathlib import Path, PurePath, PurePosixPath

from pydantic import Field

from cognitive_agent.ingestion.images import image_suffix
from cognitive_agent.ingestion.inbox import FIGURES_DIRECTORY
from cognitive_agent.ingestion.models import FrozenModel, UtcDatetime
from cognitive_agent.processing.cards import MAX_IMAGE_BYTES, NOTE_SUFFIXES
from cognitive_agent.processing.embedding import Embedder
from cognitive_agent.processing.index import NotesIndex, SearchHit
from cognitive_agent.processing.models import Category
from cognitive_agent.processing.notes import Note, NotesNotFoundError, NotesResult, read_notes
from cognitive_agent.processing.templates import TYPES_DIRECTORY

_NOTES_DIRECTORY = "notes"
_INDEX_DIRECTORY = "qdrant_data"
_UNRESOLVED = "no single readable card has this name"
_BODY_IMAGE = re.compile(
    rf"(?<![\w.:/-])(?:\.{{1,2}}/)*{FIGURES_DIRECTORY}/"
    r"(?P<name>[\w-][\w.-]*\.(?:png|jpe?g))(?![\w/-]|\.\w)",
    re.IGNORECASE,
)


class ReadError(Exception):
    pass


class LinkedCard(FrozenModel):
    name: str = Field(repr=False)
    path: str | None = None
    title: str | None = Field(default=None, repr=False)
    type: str | None = Field(default=None, repr=False)
    takeaway: str | None = Field(default=None, repr=False)
    problem: str | None = None


class ReadCard(FrozenModel):
    path: str
    title: str = Field(repr=False)
    source: str = Field(repr=False)
    date: UtcDatetime
    category: Category
    type: str | None = Field(repr=False)
    takeaway: str | None = Field(repr=False)
    valid_for: str | None = Field(repr=False)
    body: str = Field(repr=False)
    links: tuple[LinkedCard, ...] = Field(repr=False)
    images: tuple[str, ...] = Field(repr=False)


def search(
    home: Path,
    make_embedder: Callable[[], Embedder],
    query: str,
    limit: int,
    category: Category | None,
    type: str | None,
) -> list[SearchHit]:
    if not query.strip():
        raise ReadError("the question must not be blank")
    index = NotesIndex(home / _INDEX_DIRECTORY, make_embedder())
    return index.search(query, limit, category=category, type=type)


def read_card(home: Path, name: str) -> ReadCard:
    cards = _cards_by_name(read_notes(home / _NOTES_DIRECTORY))
    found = cards.get(name, [])
    if not found:
        raise ReadError("no card has this name")
    if len(found) > 1:
        raise ReadError("more than one file has this name")
    (note,) = found
    if note is None:
        raise ReadError("the card with this name cannot be read")
    return ReadCard(
        path=note.path,
        title=note.title,
        source=note.source,
        date=note.date,
        category=note.category,
        type=note.type,
        takeaway=note.takeaway,
        valid_for=note.valid_for,
        body=note.body,
        links=tuple(_linked_card(link, cards.get(link, [])) for link in note.links),
        images=_image_names(note),
    )


def read_image(home: Path, name: str) -> tuple[bytes, str]:
    """Give the bytes and the suffix of an image that sits directly in the figures folder."""
    if PurePath(name).name != name or name.startswith(".") or set("/\\:") & set(name):
        raise ReadError("give the file name of an image in notes/figures/, not a path")
    notes = home / _NOTES_DIRECTORY
    if not notes.is_dir():
        raise NotesNotFoundError("notes directory not found")
    figures = notes / FIGURES_DIRECTORY
    path = figures / name
    try:
        if any(entry.is_symlink() or entry.is_junction() for entry in (figures, path)):
            raise ReadError("the image or the figures folder is a link")
        if not path.is_file():
            raise ReadError("no image has this name")
        with path.open("rb") as stream:
            data = stream.read(MAX_IMAGE_BYTES + 1)
    except (OSError, ValueError):
        raise ReadError("the image cannot be read") from None
    if len(data) > MAX_IMAGE_BYTES:
        raise ReadError("the image is larger than 10 MB")
    suffix = image_suffix(data)
    if suffix is None:
        raise ReadError("the file is not a PNG or JPEG image")
    return data, suffix


def _cards_by_name(result: NotesResult) -> dict[str, list[Note | None]]:
    """Group the files that hold a note by name; one that cannot be read counts as None."""
    held: list[tuple[str, Note | None]] = [(note.path, note) for note in result.notes]
    held.extend((skip.path, None) for skip in result.skipped)
    cards: dict[str, list[Note | None]] = {}
    for path, note in held:
        file = PurePosixPath(path)
        if file.suffix.lower() in NOTE_SUFFIXES and file.parts[0] != TYPES_DIRECTORY:
            cards.setdefault(file.stem, []).append(note)
    return cards


def _linked_card(name: str, found: list[Note | None]) -> LinkedCard:
    note = found[0] if len(found) == 1 else None
    if note is None:
        return LinkedCard(name=name, problem=_UNRESOLVED)
    return LinkedCard(
        name=name, path=note.path, title=note.title, type=note.type, takeaway=note.takeaway
    )


def _image_names(note: Note) -> tuple[str, ...]:
    listed = (PurePosixPath(entry) for entry in note.images)
    from_header = [entry.name for entry in listed if entry.parent.as_posix() == FIGURES_DIRECTORY]
    from_body = [match["name"] for match in _BODY_IMAGE.finditer(note.body)]
    return tuple(dict.fromkeys(from_header + from_body))
