from enum import StrEnum

from pydantic import Field

from cognitive_agent.ingestion.inbox import SkippedFile
from cognitive_agent.ingestion.models import FrozenModel, UtcDatetime


class Category(StrEnum):
    KNOWN = "known"
    STUDY = "study"
    REFERENCE = "reference"


class Section(FrozenModel):
    index: int
    heading_path: tuple[str, ...] = Field(repr=False)
    text: str = Field(repr=False)
    context: str | None = Field(repr=False)


class InboxText(FrozenModel):
    id: str
    source: str = Field(repr=False)
    date: UtcDatetime
    title: str = Field(repr=False)
    files: tuple[str, ...]
    body: str = Field(repr=False)
    sections: tuple[Section, ...]
    type_hint: str | None = Field(default=None, repr=False)
    images: tuple[str, ...] = Field(default=(), repr=False)
    category: Category | None = None


class InboxResult(FrozenModel):
    texts: tuple[InboxText, ...]
    skipped: tuple[SkippedFile, ...]
    duplicates: int
