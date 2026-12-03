import hashlib
import json
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from itertools import batched
from pathlib import Path
from typing import NamedTuple

from pydantic import Field
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Condition,
    Distance,
    FieldCondition,
    Filter,
    FilterSelector,
    MatchValue,
    PointIdsList,
    PointStruct,
    ScoredPoint,
    VectorParams,
)

from cognitive_agent.ingestion.inbox import SkippedFile
from cognitive_agent.ingestion.models import FrozenModel, UtcDatetime
from cognitive_agent.processing.embedding import MAX_BATCH, Embedder
from cognitive_agent.processing.models import Category, Section
from cognitive_agent.processing.notes import Note, NotesResult, read_notes

COLLECTION = "notes"
_SCROLL_PAGE = 1000
_HEADING_SEPARATOR = " > "
_MISMATCH = "the index holds vectors of another size; run rebuild"
_OTHER_MODEL = "the index holds sections embedded by another model; run sync"


class SearchHit(FrozenModel):
    path: str
    title: str = Field(repr=False)
    source: str = Field(repr=False)
    date: UtcDatetime
    section_index: int
    heading_path: tuple[str, ...] = Field(repr=False)
    text: str = Field(repr=False)
    score: float
    category: Category = Category.REFERENCE
    type: str | None = Field(default=None, repr=False)
    takeaway: str | None = Field(default=None, repr=False)
    valid_for: str | None = Field(default=None, repr=False)
    links: tuple[str, ...] = Field(default=(), repr=False)


class SyncReport(FrozenModel):
    added: int
    removed: int
    unchanged: int
    skipped: tuple[SkippedFile, ...]


class IndexMismatchError(Exception):
    pass


class IndexOpenError(Exception):
    pass


class _Entry(NamedTuple):
    note: Note
    section: Section
    text: str


def point_id(model: str, path: str, text: str) -> str:
    digest = hashlib.sha256(json.dumps([model, path, text]).encode()).digest()
    return str(uuid.UUID(bytes=digest[:16], version=5))


def embedded_text(note: Note, section: Section) -> str:
    heading = _HEADING_SEPARATOR.join(section.heading_path)
    head = "\n".join(part for part in (note.title, heading, note.takeaway) if part)
    return f"{head}\n\n{section.text}"


class NotesIndex:
    def __init__(self, directory: Path, embedder: Embedder) -> None:
        self._directory = directory
        self._embedder = embedder

    def sync(self, notes_root: Path = Path("notes")) -> SyncReport:
        return self._sync(read_notes(notes_root))

    def rebuild(self, notes_root: Path = Path("notes")) -> SyncReport:
        result = read_notes(notes_root)
        with self._open() as client:
            if client.collection_exists(COLLECTION):
                # Local mode may keep the storage file; old points would break a new vector size.
                client.delete(COLLECTION, points_selector=FilterSelector(filter=Filter()))
                client.delete_collection(COLLECTION)
        return self._sync(result)

    def search(
        self,
        query: str,
        limit: int = 5,
        category: str | None = None,
        type: str | None = None,
    ) -> list[SearchHit]:
        if category is not None and category not in Category:
            raise ValueError(f"category must be one of: {', '.join(Category)}")
        if not query.strip():
            raise ValueError("the question must not be blank")
        if limit < 1:
            raise ValueError("limit must be at least 1")
        if not self._directory.exists():
            return []
        with self._open() as client:
            if not client.collection_exists(COLLECTION) or client.count(COLLECTION).count == 0:
                return []
            if client.count(COLLECTION, count_filter=self._other_models()).count:
                raise IndexMismatchError(_OTHER_MODEL)
            (vector,) = self._embedder.embed([query])
            if len(vector) != _collection_size(client):
                raise IndexMismatchError(_MISMATCH)
            found = client.query_points(
                COLLECTION,
                query=vector,
                query_filter=_matching(category=category, type=type),
                limit=limit,
                with_payload=True,
            )
        return [_hit(point) for point in found.points]

    def _sync(self, result: NotesResult) -> SyncReport:
        wanted = self._wanted(result)
        with self._open() as client:
            held = _held_payloads(client)
            missing = [identifier for identifier in wanted if identifier not in held]
            for batch in batched(missing, MAX_BATCH):
                entries = [wanted[identifier] for identifier in batch]
                vectors = self._embedder.embed([entry.text for entry in entries])
                self._write(client, batch, entries, vectors)
            stale = sorted(held - wanted.keys())
            if stale:
                client.delete(COLLECTION, points_selector=PointIdsList(points=list(stale)))
            for identifier, entry in wanted.items():
                payload = _payload(entry, self._embedder.model)
                if identifier in held and held[identifier] != payload:
                    client.overwrite_payload(COLLECTION, payload=payload, points=[identifier])
        return SyncReport(
            added=len(missing),
            removed=len(stale),
            unchanged=len(wanted) - len(missing),
            skipped=result.skipped,
        )

    def _other_models(self) -> Filter:
        current = FieldCondition(key="model", match=MatchValue(value=self._embedder.model))
        return Filter(must_not=[current])

    def _wanted(self, result: NotesResult) -> dict[str, _Entry]:
        wanted: dict[str, _Entry] = {}
        for note in result.notes:
            for section in note.sections:
                text = embedded_text(note, section)
                identifier = point_id(self._embedder.model, note.path, text)
                wanted.setdefault(identifier, _Entry(note, section, text))
        return wanted

    def _write(
        self,
        client: QdrantClient,
        identifiers: Sequence[str],
        entries: Sequence[_Entry],
        vectors: Sequence[Sequence[float]],
    ) -> None:
        size = len(vectors[0])
        if any(len(vector) != size for vector in vectors):
            raise IndexMismatchError(_MISMATCH)
        if client.collection_exists(COLLECTION):
            if _collection_size(client) != size:
                raise IndexMismatchError(_MISMATCH)
        else:
            client.create_collection(
                COLLECTION, vectors_config=VectorParams(size=size, distance=Distance.COSINE)
            )
        points = [
            PointStruct(
                id=identifier,
                vector=list(vector),
                payload=_payload(entry, self._embedder.model),
            )
            for identifier, entry, vector in zip(identifiers, entries, vectors, strict=True)
        ]
        client.upsert(COLLECTION, points=points)

    @contextmanager
    def _open(self) -> Iterator[QdrantClient]:
        try:
            client = QdrantClient(path=str(self._directory))
        except RuntimeError:
            raise IndexOpenError("the index folder is in use by another process") from None
        try:
            yield client
        finally:
            client.close()


def _payload(entry: _Entry, model: str) -> dict[str, object]:
    return {
        "path": entry.note.path,
        "title": entry.note.title,
        "source": entry.note.source,
        "date": entry.note.date.isoformat(),
        "section_index": entry.section.index,
        "heading_path": list(entry.section.heading_path),
        "text": entry.section.text,
        "model": model,
        "category": entry.note.category.value,
        "type": entry.note.type,
        "takeaway": entry.note.takeaway,
        "valid_for": entry.note.valid_for,
        "links": list(entry.note.links),
    }


def _matching(**wanted: str | None) -> Filter | None:
    conditions: list[Condition] = [
        FieldCondition(key=key, match=MatchValue(value=value))
        for key, value in wanted.items()
        if value is not None
    ]
    return Filter(must=conditions) if conditions else None


def _hit(point: ScoredPoint) -> SearchHit:
    return SearchHit.model_validate({**(point.payload or {}), "score": point.score})


def _held_payloads(client: QdrantClient) -> dict[str, dict[str, object]]:
    held: dict[str, dict[str, object]] = {}
    if not client.collection_exists(COLLECTION):
        return held
    offset = None
    while True:
        records, offset = client.scroll(
            COLLECTION,
            limit=_SCROLL_PAGE,
            offset=offset,
            with_payload=True,
            with_vectors=False,
        )
        held.update({str(record.id): dict(record.payload or {}) for record in records})
        if offset is None:
            return held


def _collection_size(client: QdrantClient) -> int:
    vectors = client.get_collection(COLLECTION).config.params.vectors
    if not isinstance(vectors, VectorParams):
        raise IndexMismatchError(_MISMATCH)
    return vectors.size
