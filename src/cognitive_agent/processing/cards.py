import hashlib
import re
from collections.abc import Sequence
from datetime import UTC, datetime, time
from pathlib import Path, PurePosixPath
from typing import NamedTuple

from pydantic import ConfigDict, Field

from cognitive_agent.ingestion.images import image_suffix
from cognitive_agent.ingestion.inbox import (
    FIELD_KEYS,
    FIGURES_DIRECTORY,
    InboxNotFoundError,
    InboxScan,
    SkipReason,
    header_line,
    header_lines_without,
    is_one_line,
    parse_file,
    read_inbox,
    split_header_lines,
)
from cognitive_agent.ingestion.markdown import normalize_line_endings, scan_lines
from cognitive_agent.ingestion.models import FrozenModel, UtcDatetime
from cognitive_agent.processing.cleaning import clean_text
from cognitive_agent.processing.models import Category
from cognitive_agent.processing.notes import build_note
from cognitive_agent.processing.templates import (
    TEMPLATE_SUFFIX,
    TYPES_DIRECTORY,
    CardType,
    parse_template,
    read_card_types,
    render_template,
)

NOTE_SUFFIXES = frozenset({".md", ".txt"})
MAX_IMAGE_BYTES = 10 * 1024 * 1024
_CARD_SUFFIX = ".md"
_CARD_KEYS = frozenset({"title", "source", "date", *FIELD_KEYS})
_SECTION_LEVEL = 2
_FORBIDDEN_IN_NAMES = re.compile(r'[\x00-\x1f<>:"/\\|?*\[\]#]')
_RESERVED_NAME = re.compile(r"(?:con|prn|aux|nul|com\d|lpt\d)(?:\..*)?", re.IGNORECASE)


class InvalidChangeError(Exception):
    pass


class _Operation(FrozenModel):
    model_config = ConfigDict(hide_input_in_errors=True)


class Card(_Operation):
    name: str
    title: str = Field(repr=False)
    source: str = Field(repr=False)
    date: UtcDatetime
    type: str = Field(repr=False)
    body: str = Field(repr=False)
    category: str | None = Field(default=None, repr=False)
    takeaway: str | None = Field(default=None, repr=False)
    valid_for: str | None = Field(default=None, repr=False)


class CreateCard(_Operation):
    card: Card


class UpdateCard(_Operation):
    card: Card


class CreateTemplate(_Operation):
    card_type: CardType


class AddImage(_Operation):
    data: bytes = Field(repr=False)

    @property
    def name(self) -> str:
        suffix = image_suffix(self.data)
        if suffix is None:
            raise InvalidChangeError("an image must be a PNG or JPEG file")
        return f"{hashlib.sha256(self.data).hexdigest()}{suffix}"


Operation = CreateCard | UpdateCard | CreateTemplate | AddImage


class PlannedWrite(NamedTuple):
    path: str
    content: bytes
    previous: bytes | None


def plan_writes(notes_root: Path, operations: Sequence[Operation]) -> list[PlannedWrite]:
    """Check every operation against the notes as they would be afterwards and give the writes."""
    scan = _scan(notes_root)
    templates = [item for item in operations if isinstance(item, CreateTemplate)]
    card_types = {card_type.name: card_type for card_type in read_card_types(notes_root).types}
    planned: list[PlannedWrite | None] = [None] * len(operations)
    for number, operation in enumerate(operations):
        if isinstance(operation, CreateTemplate):
            planned[number] = _plan_template(notes_root, operation.card_type, card_types)
    for template in templates:
        card_types[template.card_type.name] = _parsed(template.card_type)
    for number, operation in enumerate(operations):
        if isinstance(operation, AddImage):
            planned[number] = _plan_image(notes_root, operation)
        elif isinstance(operation, CreateCard):
            planned[number] = _plan_new_card(notes_root, scan, operation.card, card_types)
        elif isinstance(operation, UpdateCard):
            planned[number] = _plan_update(notes_root, scan, operation.card, card_types)
    writes = [write for write in planned if write is not None]
    _refuse_double_writes(writes)
    return [write for write in writes if write.content != write.previous or not _is_image(write)]


def passes_through_link(root: Path, relative: str) -> bool:
    """Look for a link in the path; above an absolute root the folders are not examined."""
    chain = [root] if root.is_absolute() else [*reversed(root.parents), root]
    path = root
    for part in PurePosixPath(relative).parts:
        path /= part
        chain.append(path)
    return any(folder.is_symlink() or folder.is_junction() for folder in chain)


def read_current(notes_root: Path, relative: str) -> bytes | None:
    try:
        return (notes_root / relative).read_bytes()
    except FileNotFoundError:
        return None


def _scan(notes_root: Path) -> InboxScan:
    try:
        return read_inbox(notes_root)
    except InboxNotFoundError:
        if notes_root.exists():
            raise InvalidChangeError("the notes folder is not a folder") from None
        return InboxScan(files=(), skipped=())


def _is_image(write: PlannedWrite) -> bool:
    return PurePosixPath(write.path).parts[0] == FIGURES_DIRECTORY


def _refuse_double_writes(writes: Sequence[PlannedWrite]) -> None:
    if len({write.path.casefold() for write in writes}) != len(writes):
        raise InvalidChangeError("two operations of the change write the same file")


def _existing(notes_root: Path, relative: str) -> bytes | None:
    if passes_through_link(notes_root, relative):
        raise InvalidChangeError("a write would pass through a link in the notes folder")
    try:
        return read_current(notes_root, relative)
    except OSError:
        raise InvalidChangeError("a file to be written cannot be read") from None


def _plan_template(
    notes_root: Path, card_type: CardType, known: dict[str, CardType]
) -> PlannedWrite:
    _parsed(card_type)
    relative = f"{TYPES_DIRECTORY}/{card_type.name}{TEMPLATE_SUFFIX}"
    if card_type.name in known or _existing(notes_root, relative) is not None:
        raise InvalidChangeError("a template with this name already exists")
    return PlannedWrite(relative, _encode(render_template(card_type)), None)


def _parsed(card_type: CardType) -> CardType:
    """Give the template as it will be read, refusing one that would not be read as written."""
    given = (card_type.description, *card_type.sections)
    if not all(is_one_line(value) for value in given):
        raise InvalidChangeError("a template needs one-line, non-blank description and sections")
    read = parse_template(card_type.name, render_template(_stripped(card_type)))
    if read != _stripped(card_type):
        raise InvalidChangeError("the template name, description or sections are not valid")
    return read


def _stripped(card_type: CardType) -> CardType:
    return CardType(
        name=card_type.name,
        description=card_type.description.strip(),
        sections=tuple(section.strip() for section in card_type.sections),
    )


def _plan_image(notes_root: Path, image: AddImage) -> PlannedWrite:
    relative = f"{FIGURES_DIRECTORY}/{image.name}"
    if len(image.data) > MAX_IMAGE_BYTES:
        raise InvalidChangeError("an image must not be larger than 10 MB")
    previous = _existing(notes_root, relative)
    if previous is not None and previous != image.data:
        raise InvalidChangeError("another file already has the name of the image")
    return PlannedWrite(relative, image.data, previous)


def _plan_new_card(
    notes_root: Path, scan: InboxScan, card: Card, card_types: dict[str, CardType]
) -> PlannedWrite:
    name = _checked_name(card.name)
    if any(held.casefold() == name.casefold() for held, _ in _note_paths(scan)):
        raise InvalidChangeError("a note with this name already exists")
    relative = f"{name}{_CARD_SUFFIX}"
    if _existing(notes_root, relative) is not None:
        raise InvalidChangeError("a file with this name already exists")
    content = _render_card(notes_root, relative, card, card_types, [])
    return PlannedWrite(relative, content, None)


def _plan_update(
    notes_root: Path, scan: InboxScan, card: Card, card_types: dict[str, CardType]
) -> PlannedWrite:
    name = _checked_name(card.name)
    paths = [path for held, path in _note_paths(scan) if held == name]
    if len(paths) != 1:
        raise InvalidChangeError("an update needs exactly one note with the name")
    (relative,) = paths
    previous = _existing(notes_root, relative)
    if previous is None or relative not in {file.path for file in scan.files}:
        raise InvalidChangeError("the note to update cannot be read")
    parts = split_header_lines(previous.decode("utf-8-sig"))
    kept = header_lines_without(parts[0], _CARD_KEYS) if parts else []
    content = _render_card(notes_root, relative, card, card_types, kept)
    return PlannedWrite(relative, content, previous)


def _note_paths(scan: InboxScan) -> list[tuple[str, str]]:
    """Give name and path of every file that holds a note, whether or not it can be read."""
    paths = [file.path for file in scan.files] + [skip.path for skip in scan.skipped]
    return [
        (PurePosixPath(path).stem, path)
        for path in paths
        if PurePosixPath(path).suffix.lower() in NOTE_SUFFIXES
    ]


def _checked_name(given: str) -> str:
    name = given.strip()
    if (
        not is_one_line(name)
        or name.startswith(".")
        or name.endswith(".")
        or _FORBIDDEN_IN_NAMES.search(name)
        or _RESERVED_NAME.fullmatch(name)
    ):
        raise InvalidChangeError("the card name must be a plain file name without [ ] | #")
    _encode(name)
    return name


def _render_card(
    notes_root: Path,
    relative: str,
    card: Card,
    card_types: dict[str, CardType],
    kept_lines: list[str],
) -> bytes:
    values = {
        "title": card.title,
        "source": card.source,
        "category": card.category,
        "type": card.type,
        "takeaway": card.takeaway,
        "valid_for": card.valid_for,
    }
    given = {key: value.strip() for key, value in values.items() if value is not None}
    for key, value in given.items():
        if not is_one_line(value):
            raise InvalidChangeError(f"the {key} of a card must be one non-blank line")
    if "category" in given and given["category"] not in Category:
        raise InvalidChangeError("the category of a card is unknown")
    card_type = card_types.get(given["type"])
    if card_type is None:
        raise InvalidChangeError("the type of a card has no template")
    body = normalize_line_endings(card.body).strip("\n")
    cleaned = clean_text(body)
    if not cleaned:
        raise InvalidChangeError("the body of a card must not be blank")
    if card_type.sections:
        _require_sections(cleaned, card_type.sections)
    lines = [header_line(key, value) for key, value in given.items()]
    lines.insert(2, header_line("date", _format_date(card.date)))
    content = "\n".join(["---", *lines, *kept_lines, "---", body, ""])
    encoded = _encode(content)
    read = parse_file(notes_root, relative, content, card.date)
    if isinstance(read, SkipReason) or isinstance(build_note(read, card_types), SkipReason):
        raise InvalidChangeError("the card would not be read back")
    return encoded


def _require_sections(body: str, sections: tuple[str, ...]) -> None:
    """Refuse a body that is not made of sections of the type, in order, each with content."""
    reached = -1
    has_content = True
    for line in scan_lines(body):
        heading = line.heading
        if heading is not None and heading.level <= _SECTION_LEVEL:
            allowed = sections[reached + 1 :]
            if heading.level < _SECTION_LEVEL or heading.title not in allowed or not has_content:
                raise InvalidChangeError("the headings of the body do not follow the template")
            reached = sections.index(heading.title, reached + 1)
            has_content = False
        elif line.text.strip():
            if reached < 0:
                raise InvalidChangeError("the body must start with a section of the template")
            has_content = True
    if reached < 0 or not has_content:
        raise InvalidChangeError("every section of a card needs content")


def _format_date(date: datetime) -> str:
    if date.astimezone(UTC).time() == time():
        return date.astimezone(UTC).date().isoformat()
    return date.isoformat()


def _encode(text: str) -> bytes:
    try:
        return text.encode()
    except UnicodeEncodeError:
        raise InvalidChangeError("a text cannot be written as UTF-8") from None
