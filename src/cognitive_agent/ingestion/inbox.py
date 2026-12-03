import os
import re
from collections.abc import Iterator
from datetime import UTC, date, datetime, time
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import NamedTuple

from pydantic import Field

from cognitive_agent.ingestion.images import SIGNATURE_LENGTH, image_suffix
from cognitive_agent.ingestion.markdown import normalize_line_endings
from cognitive_agent.ingestion.models import FrozenModel, UtcDatetime

FIGURES_DIRECTORY = "figures"
TYPE_HINT = re.compile(r"[a-z]+(?:-[a-z]+)*")
_SUPPORTED_SUFFIXES = frozenset({".md", ".txt"})
_HEADER_FENCE = "---"
_HEADER_KEYS = frozenset({"source", "date", "title"})
FIELD_KEYS = ("category", "type", "takeaway", "valid_for")
_KEY_LINE = re.compile(r"(?P<key>[\w-]+):(?:\s(?P<value>.*))?")
_DATE_ONLY = re.compile(r"\d{4}-\d{2}-\d{2}")


class SkipReason(StrEnum):
    UNSUPPORTED = "unsupported"
    HIDDEN = "hidden"
    LINK = "link"
    NOT_UTF8 = "not_utf8"
    UNREADABLE = "unreadable"
    MALFORMED_HEADER = "malformed_header"
    EMPTY = "empty"
    INVALID_TEMPLATE = "invalid_template"


class SkippedFile(FrozenModel):
    path: str
    reason: SkipReason


class HeaderField(FrozenModel):
    """One occurrence of a card field: what follows its key and any lines continuing it."""

    key: str
    lines: tuple[str, ...] = Field(repr=False)


class SourceFile(FrozenModel):
    path: str
    source: str = Field(repr=False)
    date: UtcDatetime
    title: str | None = Field(repr=False)
    body: str = Field(repr=False)
    type_hint: str | None = Field(default=None, repr=False)
    images: tuple[str, ...] = Field(default=(), repr=False)
    fields: tuple[HeaderField, ...] = Field(default=(), repr=False)


class _Header(NamedTuple):
    values: dict[str, str]
    type_hint: str | None
    images: tuple[str, ...]
    fields: tuple[HeaderField, ...]


class InboxScan(FrozenModel):
    files: tuple[SourceFile, ...]
    skipped: tuple[SkippedFile, ...]


class InboxNotFoundError(Exception):
    pass


class _MalformedHeaderError(Exception):
    pass


def read_inbox(root: Path) -> InboxScan:
    if not root.is_dir():
        raise InboxNotFoundError(f"inbox directory not found: {root}")
    files: list[SourceFile] = []
    skipped: list[SkippedFile] = []
    for path, reason in _walk(root):
        relative = path.relative_to(root).as_posix()
        outcome = reason or _read_file(root, path, relative)
        if isinstance(outcome, SkipReason):
            skipped.append(SkippedFile(path=relative, reason=outcome))
        else:
            files.append(outcome)
    return InboxScan(
        files=tuple(sorted(files, key=lambda file: file.path)),
        skipped=tuple(sorted(skipped, key=lambda file: file.path)),
    )


def _walk(root: Path) -> Iterator[tuple[Path, SkipReason | None]]:
    """Yield every file to read, with no reason, and every entry to skip, with one."""
    pending = [root]
    while pending:
        directory = pending.pop()
        try:
            with os.scandir(directory) as listing:
                entries = list(listing)
        except OSError:
            if directory == root:
                raise
            yield directory, SkipReason.UNREADABLE
            continue
        for entry in entries:
            path = directory / entry.name
            try:
                is_folder, reason = _classify(entry)
            except OSError:
                is_folder, reason = False, SkipReason.UNREADABLE
            if is_folder:
                pending.append(path)
            else:
                yield path, reason


def _classify(entry: "os.DirEntry[str]") -> tuple[bool, SkipReason | None]:
    """Tell whether to enter the entry and, if not, why to skip it; no reason means read it."""
    if entry.name.startswith("."):
        return False, SkipReason.HIDDEN
    if entry.is_symlink() or entry.is_junction():
        return False, SkipReason.LINK
    if entry.is_dir(follow_symlinks=False):
        return True, None
    if Path(entry.name).suffix.lower() in _SUPPORTED_SUFFIXES and entry.is_file():
        return False, None
    return False, SkipReason.UNSUPPORTED


def _read_file(root: Path, path: Path, relative: str) -> SourceFile | SkipReason:
    try:
        data = path.read_bytes()
        modified = datetime.fromtimestamp(path.stat().st_mtime, UTC)
    except (OSError, OverflowError, ValueError):
        return SkipReason.UNREADABLE
    try:
        content = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return SkipReason.NOT_UTF8
    return parse_file(root, relative, content, modified)


def parse_file(
    root: Path, relative: str, content: str, modified: datetime
) -> SourceFile | SkipReason:
    try:
        header, body = _split_header(content)
        date_value = header.values.get("date")
        written_date = None if date_value is None else _parse_date(date_value)
    except _MalformedHeaderError:
        return SkipReason.MALFORMED_HEADER
    return SourceFile(
        path=relative,
        source=header.values.get("source", relative),
        date=written_date or modified,
        title=header.values.get("title"),
        body=body,
        type_hint=header.type_hint,
        images=tuple(entry for entry in header.images if _is_stored_image(root, entry)),
        fields=header.fields,
    )


def _is_stored_image(root: Path, entry: str) -> bool:
    if "\\" in entry or ":" in entry:
        return False
    parts = PurePosixPath(entry).parts
    if len(parts) < 2 or parts[0] != FIGURES_DIRECTORY or ".." in parts:
        return False
    try:
        path = root
        for part in parts:
            path /= part
            if path.is_symlink() or path.is_junction():
                return False
        inside = path.resolve().is_relative_to((root / FIGURES_DIRECTORY).resolve())
        if not inside or not path.is_file():
            return False
        with path.open("rb") as stream:
            return image_suffix(stream.read(SIGNATURE_LENGTH)) is not None
    except (OSError, ValueError):
        return False


def split_header_lines(content: str) -> tuple[list[str], str] | None:
    """Give the header lines and the body, or None when an opened header is never closed."""
    lines = normalize_line_endings(content).split("\n")
    if lines[0] != _HEADER_FENCE:
        return [], content
    for number, line in enumerate(lines[1:], start=1):
        if line == _HEADER_FENCE:
            return lines[1:number], "\n".join(lines[number + 1 :])
    return None


def header_lines_without(lines: list[str], keys: frozenset[str]) -> list[str]:
    """Drop the given keys, with their continuation lines, from the lines of a valid header."""
    kept: list[str] = []
    dropping = False
    for line in lines:
        match = _KEY_LINE.fullmatch(line)
        if match is not None:
            dropping = match["key"] in keys
        if not dropping:
            kept.append(line)
    return kept


def header_line(key: str, value: str) -> str:
    written = value if _unquote(value) == value else f'"{value}"'
    return f"{key}: {written}"


def field_value(lines: tuple[str, ...]) -> str | None:
    """Give the value of a field written on one line, or None when blank or spread over more."""
    if len(lines) != 1:
        return None
    value = _unquote(lines[0]).strip()
    return value if is_one_line(value) else None


def is_one_line(value: str) -> bool:
    return bool(value.strip()) and len(value.splitlines()) == 1


def _split_header(content: str) -> tuple[_Header, str]:
    parts = split_header_lines(content)
    if parts is None:
        raise _MalformedHeaderError
    lines, body = parts
    return _parse_header(lines), body


def _parse_header(lines: list[str]) -> _Header:
    values: dict[str, str] = {}
    type_hint: str | None = None
    images: list[str] = []
    fields: list[tuple[str, list[str]]] = []
    field_lines: list[str] | None = None
    ignoring = listing_images = False
    for line in lines:
        if not line.strip() or (ignoring and _continues_value(line)):
            if listing_images and (item := _list_item(line)):
                images.append(item)
            if field_lines is not None and line.strip():
                field_lines.append(line)
            continue
        match = _KEY_LINE.fullmatch(line)
        if match is None:
            raise _MalformedHeaderError
        key = match["key"]
        raw = (match["value"] or "").strip()
        value = _unquote(raw).strip()
        ignoring = key not in _HEADER_KEYS
        listing_images = key == "images" and not raw
        field_lines = [raw] if key in FIELD_KEYS else None
        if field_lines is not None:
            fields.append((key, field_lines))
        if key == "type" and type_hint is None and TYPE_HINT.fullmatch(value):
            type_hint = value
        if ignoring:
            continue
        if key in values or not value:
            raise _MalformedHeaderError
        values[key] = value
    found = tuple(HeaderField(key=key, lines=tuple(held)) for key, held in fields)
    return _Header(values, type_hint, tuple(images), found)


def _list_item(line: str) -> str | None:
    marker, _, item = line.strip().partition(" ")
    return _unquote(item.strip()) if marker == "-" else None


def _continues_value(line: str) -> bool:
    return line.startswith((" ", "\t", "- ")) or line == "-"


def _unquote(value: str) -> str:
    quoted = len(value) > 1 and value[0] == value[-1] and value[0] in "\"'"
    return value[1:-1] if quoted else value


def _parse_date(value: str) -> datetime:
    try:
        if _DATE_ONLY.fullmatch(value):
            return datetime.combine(date.fromisoformat(value), time(), UTC)
        parsed = datetime.fromisoformat(value)
        if "T" not in value or parsed.utcoffset() is None:
            raise _MalformedHeaderError
        return parsed.astimezone(UTC)
    except (ValueError, OverflowError):
        raise _MalformedHeaderError from None
