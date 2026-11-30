import os
import re
from collections.abc import Iterator
from datetime import UTC, date, datetime, time
from enum import StrEnum
from pathlib import Path

from pydantic import Field

from cognitive_agent.ingestion.markdown import normalize_line_endings
from cognitive_agent.ingestion.models import FrozenModel, UtcDatetime

_SUPPORTED_SUFFIXES = frozenset({".md", ".txt"})
_HEADER_FENCE = "---"
_HEADER_KEYS = frozenset({"source", "date", "title"})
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


class SkippedFile(FrozenModel):
    path: str
    reason: SkipReason


class SourceFile(FrozenModel):
    path: str
    source: str = Field(repr=False)
    date: UtcDatetime
    title: str | None = Field(repr=False)
    body: str = Field(repr=False)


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
        outcome = reason or _read_file(path, relative)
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


def _read_file(path: Path, relative: str) -> SourceFile | SkipReason:
    try:
        data = path.read_bytes()
        modified = datetime.fromtimestamp(path.stat().st_mtime, UTC)
    except (OSError, OverflowError, ValueError):
        return SkipReason.UNREADABLE
    try:
        content = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return SkipReason.NOT_UTF8
    try:
        header, body = _split_header(content)
        written_date = _parse_date(header["date"]) if "date" in header else None
    except _MalformedHeaderError:
        return SkipReason.MALFORMED_HEADER
    return SourceFile(
        path=relative,
        source=header.get("source", relative),
        date=written_date or modified,
        title=header.get("title"),
        body=body,
    )


def _split_header(content: str) -> tuple[dict[str, str], str]:
    lines = normalize_line_endings(content).split("\n")
    if lines[0] != _HEADER_FENCE:
        return {}, content
    for number, line in enumerate(lines[1:], start=1):
        if line == _HEADER_FENCE:
            return _parse_header(lines[1:number]), "\n".join(lines[number + 1 :])
    raise _MalformedHeaderError


def _parse_header(lines: list[str]) -> dict[str, str]:
    header: dict[str, str] = {}
    ignoring = False
    for line in lines:
        if not line.strip() or (ignoring and _continues_value(line)):
            continue
        match = _KEY_LINE.fullmatch(line)
        if match is None:
            raise _MalformedHeaderError
        key = match["key"]
        ignoring = key not in _HEADER_KEYS
        if ignoring:
            continue
        value = _unquote((match["value"] or "").strip()).strip()
        if key in header or not value:
            raise _MalformedHeaderError
        header[key] = value
    return header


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
