from pathlib import Path, PurePosixPath

from pydantic import Field

from cognitive_agent.ingestion.inbox import (
    InboxNotFoundError,
    SkippedFile,
    SkipReason,
    read_inbox,
)
from cognitive_agent.ingestion.markdown import first_heading_title
from cognitive_agent.ingestion.models import FrozenModel, UtcDatetime
from cognitive_agent.processing.cleaning import clean_text
from cognitive_agent.processing.models import Section
from cognitive_agent.processing.sections import split_sections

_DEFAULT_MAX_SECTION_CHARS = 4000
_SMALLEST_MAX_SECTION_CHARS = 1000


class Note(FrozenModel):
    path: str
    title: str = Field(repr=False)
    source: str = Field(repr=False)
    date: UtcDatetime
    sections: tuple[Section, ...]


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
    skipped = list(scan.skipped)
    notes: list[Note] = []
    for file in scan.files:
        body = clean_text(file.body)
        if not body:
            skipped.append(SkippedFile(path=file.path, reason=SkipReason.EMPTY))
            continue
        notes.append(
            Note(
                path=file.path,
                title=file.title or first_heading_title(body) or PurePosixPath(file.path).stem,
                source=file.source,
                date=file.date,
                sections=split_sections(body, max_section_chars),
            )
        )
    return NotesResult(
        notes=tuple(notes), skipped=tuple(sorted(skipped, key=lambda file: file.path))
    )
