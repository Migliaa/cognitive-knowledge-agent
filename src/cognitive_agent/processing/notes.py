from collections.abc import Collection
from pathlib import Path, PurePosixPath

from pydantic import Field

from cognitive_agent.ingestion.inbox import (
    FIGURES_DIRECTORY,
    InboxNotFoundError,
    SkippedFile,
    SkipReason,
    SourceFile,
    field_value,
    read_inbox,
)
from cognitive_agent.ingestion.markdown import first_heading_title
from cognitive_agent.ingestion.models import FrozenModel, UtcDatetime
from cognitive_agent.processing.cleaning import clean_text
from cognitive_agent.processing.links import note_links
from cognitive_agent.processing.models import Category, Section
from cognitive_agent.processing.sections import split_sections
from cognitive_agent.processing.templates import TYPES_DIRECTORY, read_card_types

_DEFAULT_MAX_SECTION_CHARS = 4000
_SMALLEST_MAX_SECTION_CHARS = 1000
_IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg"})


class Note(FrozenModel):
    path: str
    title: str = Field(repr=False)
    source: str = Field(repr=False)
    date: UtcDatetime
    sections: tuple[Section, ...]
    body: str = Field(repr=False)
    category: Category = Category.REFERENCE
    type: str | None = Field(default=None, repr=False)
    takeaway: str | None = Field(default=None, repr=False)
    valid_for: str | None = Field(default=None, repr=False)
    links: tuple[str, ...] = Field(default=(), repr=False)
    images: tuple[str, ...] = Field(default=(), repr=False)


class NotesResult(FrozenModel):
    notes: tuple[Note, ...]
    skipped: tuple[SkippedFile, ...]


class NotesNotFoundError(Exception):
    pass


def read_notes(
    root: Path = Path("notes"), max_section_chars: int = _DEFAULT_MAX_SECTION_CHARS
) -> NotesResult:
    if max_section_chars < _SMALLEST_MAX_SECTION_CHARS:
        raise ValueError(f"max_section_chars must be at least {_SMALLEST_MAX_SECTION_CHARS}")
    try:
        scan = read_inbox(root)
    except InboxNotFoundError:
        raise NotesNotFoundError(f"notes directory not found: {root}") from None
    card_types = read_card_types(root)
    type_names = frozenset(card_type.name for card_type in card_types.types)
    skipped = [skip for skip in scan.skipped if not _holds_no_note(skip)]
    skipped.extend(card_types.skipped)
    notes: list[Note] = []
    for file in scan.files:
        outcome = build_note(file, type_names, max_section_chars)
        if isinstance(outcome, SkipReason):
            skipped.append(SkippedFile(path=file.path, reason=outcome))
        else:
            notes.append(outcome)
    return NotesResult(
        notes=tuple(notes), skipped=tuple(sorted(skipped, key=lambda file: file.path))
    )


def build_note(
    file: SourceFile,
    type_names: Collection[str],
    max_section_chars: int = _DEFAULT_MAX_SECTION_CHARS,
) -> Note | SkipReason:
    fields = _read_fields(file, type_names)
    if fields is None:
        return SkipReason.MALFORMED_HEADER
    body = clean_text(file.body)
    if not body:
        return SkipReason.EMPTY
    return Note(
        path=file.path,
        title=file.title or first_heading_title(body) or PurePosixPath(file.path).stem,
        source=file.source,
        date=file.date,
        sections=split_sections(body, max_section_chars),
        body=body,
        category=Category(fields.get("category", Category.REFERENCE)),
        type=fields.get("type"),
        takeaway=fields.get("takeaway"),
        valid_for=fields.get("valid_for"),
        links=note_links(body),
        images=file.images,
    )


def _read_fields(file: SourceFile, type_names: Collection[str]) -> dict[str, str] | None:
    """Give the card fields of a note, or None when one is repeated or not valid."""
    fields: dict[str, str] = {}
    for field in file.fields:
        value = field_value(field.lines)
        if value is None or field.key in fields:
            return None
        fields[field.key] = value
    if "category" in fields and fields["category"] not in Category:
        return None
    if "type" in fields and fields["type"] not in type_names:
        return None
    return fields


def _holds_no_note(skip: SkippedFile) -> bool:
    if skip.path == TYPES_DIRECTORY:
        return skip.reason is SkipReason.HIDDEN
    path = PurePosixPath(skip.path)
    return (
        skip.reason is SkipReason.UNSUPPORTED
        and path.parts[0] == FIGURES_DIRECTORY
        and path.suffix.lower() in _IMAGE_SUFFIXES
    )
