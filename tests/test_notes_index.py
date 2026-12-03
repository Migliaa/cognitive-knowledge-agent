import logging
import traceback
from collections.abc import Sequence
from pathlib import Path

import pytest
from qdrant_client import QdrantClient
from qdrant_client.models import Record

from cognitive_agent.processing.embedding import AzureEmbedder, EmbeddingUnavailableError
from cognitive_agent.processing.index import (
    COLLECTION,
    IndexMismatchError,
    NotesIndex,
    point_id,
)
from cognitive_agent.processing.notes import read_notes
from notes_support import FakeEmbedder, write_note

pytestmark = pytest.mark.usefixtures("refuse_network")

MARKER = "-".join(["zz", "private", "content"])


@pytest.fixture
def notes(tmp_path: Path) -> Path:
    root = tmp_path / "notes"
    root.mkdir()
    return root


@pytest.fixture
def directory(tmp_path: Path) -> Path:
    return tmp_path / "qdrant_data"


def stored(directory: Path) -> list[Record]:
    client = QdrantClient(path=str(directory))
    try:
        records, _ = client.scroll(COLLECTION, limit=10_000, with_payload=True, with_vectors=True)
    finally:
        client.close()
    return records


def stored_ids(directory: Path) -> set[str]:
    return {str(record.id) for record in stored(directory)}


def section_count(notes: Path) -> int:
    return sum(len(note.sections) for note in read_notes(notes).notes)


def long_note(parts: tuple[str, ...]) -> str:
    return "# Big\n\n" + "".join(f"## {part}\n\n{part} text. {'x' * 3000}\n\n" for part in parts)


def test_point_ids_depend_on_model_path_and_text() -> None:
    base = point_id("model", "a.md", "text")

    assert point_id("model", "a.md", "text") == base
    assert len({base, point_id("other", "a.md", "text"), point_id("model", "b.md", "text")}) == 3
    assert point_id("model", "a.md", "text.") != base
    assert point_id("model", "a.mdt", "ext") != base


def test_ids_are_stable_across_runs() -> None:
    assert point_id("text-embedding-3-small", "topics/a.md", "Title\n\nBody.") == (
        "e8e0afea-c783-5aff-a84f-ef844bbc3425"
    )


def test_point_payload(notes: Path, directory: Path) -> None:
    header = "---\ntitle: Given title\nsource: a book\ndate: 2026-01-05\n---\n"
    write_note(notes, "topics/a.md", header + "# Chapter\n\nBody of the note.")
    embedder = FakeEmbedder(model="payload-model")

    NotesIndex(directory, embedder).sync(notes)

    (record,) = stored(directory)
    assert record.payload == {
        "path": "topics/a.md",
        "title": "Given title",
        "source": "a book",
        "date": "2026-01-05T00:00:00+00:00",
        "section_index": 0,
        "heading_path": ["Chapter"],
        "text": "# Chapter\n\nBody of the note.",
        "model": "payload-model",
        "category": "reference",
        "type": None,
        "takeaway": None,
        "valid_for": None,
        "links": [],
    }
    assert embedder.embedded_texts == ["Given title\nChapter\n\n# Chapter\n\nBody of the note."]
    assert record.id == point_id("payload-model", "topics/a.md", embedder.embedded_texts[0])


def test_sync_embeds_only_new_sections(notes: Path, directory: Path) -> None:
    write_note(notes, "big.md", long_note(("One", "Two", "Three")))
    write_note(notes, "small.md", "Small note.")
    embedder = FakeEmbedder()
    index = NotesIndex(directory, embedder)
    total = section_count(notes)
    assert total > 3

    first = index.sync(notes)

    assert (first.added, first.removed, first.unchanged) == (total, 0, 0)
    assert len(embedder.embedded_texts) == total

    write_note(notes, "big.md", long_note(("One", "Changed", "Three")))
    embedder.batches.clear()

    second = index.sync(notes)

    assert (second.added, second.removed, second.unchanged) == (1, 1, total - 1)
    assert len(embedder.embedded_texts) == 1
    assert "Changed" in embedder.embedded_texts[0]
    assert len(stored_ids(directory)) == total


def test_second_sync_makes_no_calls(notes: Path, directory: Path) -> None:
    write_note(notes, "a.md", "First.")
    write_note(notes, "b.md", "Second.")
    embedder = FakeEmbedder()
    index = NotesIndex(directory, embedder)
    index.sync(notes)
    calls = embedder.calls

    report = index.sync(notes)

    assert embedder.calls == calls
    assert (report.added, report.removed, report.unchanged) == (0, 0, 2)


def test_removed_sections_are_deleted(notes: Path, directory: Path) -> None:
    write_note(notes, "keep.md", "Kept.")
    write_note(notes, "drop.md", "Dropped.")
    index = NotesIndex(directory, FakeEmbedder())
    index.sync(notes)
    (notes / "drop.md").unlink()

    report = index.sync(notes)

    assert (report.added, report.removed, report.unchanged) == (0, 1, 1)
    assert [record.payload["path"] for record in stored(directory) if record.payload] == ["keep.md"]


def test_sync_reports_skipped_files(notes: Path, directory: Path) -> None:
    write_note(notes, "good.md", "Good.")
    write_note(notes, "bad.md", "---\nunclosed")

    report = NotesIndex(directory, FakeEmbedder()).sync(notes)

    assert [(skipped.path, skipped.reason.value) for skipped in report.skipped] == [
        ("bad.md", "malformed_header")
    ]


def test_interrupted_sync_resumes(notes: Path, directory: Path) -> None:
    for number in range(70):
        write_note(notes, f"note-{number:02}.md", f"Text of note {number}.")
    failing = FakeEmbedder(fail_on_call=2)

    with pytest.raises(EmbeddingUnavailableError):
        NotesIndex(directory, failing).sync(notes)

    assert len(stored_ids(directory)) == 64
    resuming = FakeEmbedder()

    report = NotesIndex(directory, resuming).sync(notes)

    assert len(resuming.embedded_texts) == 6
    assert (report.added, report.removed, report.unchanged) == (6, 0, 64)
    assert len(stored_ids(directory)) == 70


def test_model_change_replaces_points(notes: Path, directory: Path) -> None:
    write_note(notes, "a.md", "First.")
    write_note(notes, "b.md", "Second.")
    NotesIndex(directory, FakeEmbedder(model="first-model")).sync(notes)
    before = stored_ids(directory)

    report = NotesIndex(directory, FakeEmbedder(model="second-model")).sync(notes)

    assert (report.added, report.removed, report.unchanged) == (2, 2, 0)
    after = stored(directory)
    assert {str(record.id) for record in after}.isdisjoint(before)
    assert {record.payload["model"] for record in after if record.payload} == {"second-model"}


def test_size_mismatch_stops_sync(notes: Path, directory: Path) -> None:
    write_note(notes, "a.md", "First.")
    write_note(notes, "b.md", "Second.")
    NotesIndex(directory, FakeEmbedder(model="first-model", size=4)).sync(notes)
    before = stored(directory)

    with pytest.raises(IndexMismatchError, match="rebuild"):
        NotesIndex(directory, FakeEmbedder(model="second-model", size=6)).sync(notes)

    assert stored(directory) == before


class ResizingEmbedder(FakeEmbedder):
    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors = super().embed(texts)
        self.size = 6
        return vectors


def test_size_change_between_batches_keeps_finished_batches(notes: Path, directory: Path) -> None:
    for number in range(70):
        write_note(notes, f"note-{number:02}.md", f"Text of note {number}.")

    with pytest.raises(IndexMismatchError, match="rebuild"):
        NotesIndex(directory, ResizingEmbedder(size=4)).sync(notes)

    assert len(stored_ids(directory)) == 64
    report = NotesIndex(directory, FakeEmbedder(size=4)).sync(notes)

    assert (report.added, report.unchanged) == (6, 64)


def test_rebuild_matches_notes(notes: Path, directory: Path) -> None:
    write_note(notes, "a.md", "First.")
    write_note(notes, "b.md", "Second.")
    write_note(notes, "c.md", "Third.")
    NotesIndex(directory, FakeEmbedder(model="first-model", size=4)).sync(notes)
    (notes / "c.md").unlink()
    write_note(notes, "d.md", "Fourth.")
    embedder = FakeEmbedder(model="second-model", size=6)

    report = NotesIndex(directory, embedder).rebuild(notes)

    assert (report.added, report.removed, report.unchanged) == (3, 0, 0)
    records = stored(directory)
    assert sorted(record.payload["path"] for record in records if record.payload) == [
        "a.md",
        "b.md",
        "d.md",
    ]
    assert {len(record.vector) for record in records if isinstance(record.vector, list)} == {6}


def test_rebuild_without_index_directory(notes: Path, directory: Path) -> None:
    write_note(notes, "a.md", "First.")
    assert not directory.exists()

    report = NotesIndex(directory, FakeEmbedder()).rebuild(notes)

    assert report.added == 1
    assert len(stored_ids(directory)) == 1


def test_search_orders_by_similarity(notes: Path, directory: Path) -> None:
    write_note(notes, "alpha.md", "Alpha topic.")
    write_note(notes, "beta.md", "Beta topic.")
    write_note(notes, "gamma.md", "Gamma topic.")
    embedder = FakeEmbedder(
        size=3,
        vectors={
            "gamma": [0.0, 0.0, 1.0],
            "beta": [0.6, 0.8, 0.0],
            "alpha": [1.0, 0.0, 0.0],
            "question": [1.0, 0.1, 0.0],
        },
    )
    index = NotesIndex(directory, embedder)
    index.sync(notes)

    hits = index.search("question about something")

    assert [hit.path for hit in hits] == ["alpha.md", "beta.md", "gamma.md"]
    scores = [hit.score for hit in hits]
    assert scores == sorted(scores, reverse=True)
    assert scores[0] > 0.99 and scores[2] < 0.2


def test_search_limit_and_fields(notes: Path, directory: Path) -> None:
    header = "---\ntitle: Alpha title\nsource: a book\ndate: 2026-01-05\n---\n"
    write_note(notes, "alpha.md", header + "# Part\n\nAlpha topic.")
    write_note(notes, "beta.md", "Beta topic.")
    write_note(notes, "gamma.md", "Gamma topic.")
    index = NotesIndex(directory, FakeEmbedder())
    index.sync(notes)

    assert len(index.search("any question", limit=2)) == 2
    hits = index.search("any question", limit=10)

    assert len(hits) == 3
    hit = next(hit for hit in hits if hit.path == "alpha.md")
    assert (hit.title, hit.source, hit.section_index) == ("Alpha title", "a book", 0)
    assert hit.date.isoformat() == "2026-01-05T00:00:00+00:00"
    assert hit.heading_path == ("Part",)
    assert hit.text == "# Part\n\nAlpha topic."
    assert isinstance(hit.score, float)


def test_search_rejects_bad_arguments(notes: Path, directory: Path) -> None:
    write_note(notes, "a.md", "Text.")
    embedder = FakeEmbedder()
    index = NotesIndex(directory, embedder)
    index.sync(notes)
    calls = embedder.calls

    for query, limit in [("", 5), ("  \n", 5), ("question", 0), ("question", -1)]:
        with pytest.raises(ValueError):
            index.search(query, limit=limit)

    assert embedder.calls == calls


def test_search_with_another_vector_size_asks_for_rebuild(notes: Path, directory: Path) -> None:
    write_note(notes, "a.md", "Text.")
    NotesIndex(directory, FakeEmbedder(size=4)).sync(notes)

    with pytest.raises(IndexMismatchError, match="rebuild"):
        NotesIndex(directory, FakeEmbedder(size=6)).search("question")


def test_identical_sections_in_a_note_are_one_point(notes: Path, directory: Path) -> None:
    repeated = "## Same" + chr(10) * 2 + "x" * 3000 + chr(10) * 2
    write_note(notes, "a.md", "# Big" + chr(10) * 2 + repeated * 2 + "## Other" + chr(10) * 2 + "y")
    assert len(read_notes(notes).notes[0].sections) == 4

    index = NotesIndex(directory, FakeEmbedder())
    first = index.sync(notes)
    second = index.sync(notes)

    assert (first.added, first.unchanged) == (3, 0)
    assert (second.added, second.removed, second.unchanged) == (0, 0, 3)
    indexes = [record.payload["section_index"] for record in stored(directory) if record.payload]
    assert sorted(indexes) == [0, 1, 3]


def test_search_before_sync_after_a_model_change_asks_for_sync(
    notes: Path, directory: Path
) -> None:
    write_note(notes, "a.md", "Text.")
    NotesIndex(directory, FakeEmbedder(model="first-model")).sync(notes)
    other = FakeEmbedder(model="second-model")

    with pytest.raises(IndexMismatchError, match="sync"):
        NotesIndex(directory, other).search("question")
    assert other.calls == 0

    NotesIndex(directory, other).sync(notes)

    assert [hit.path for hit in NotesIndex(directory, other).search("question")] == ["a.md"]


def test_changed_metadata_is_refreshed_without_embedding(notes: Path, directory: Path) -> None:
    header = "---\nsource: book-a\ndate: 2026-01-05\n---\n"
    write_note(notes, "a.md", header + "Text.")
    embedder = FakeEmbedder()
    index = NotesIndex(directory, embedder)
    index.sync(notes)
    calls = embedder.calls
    write_note(
        notes, "a.md", header.replace("book-a", "book-b").replace("01-05", "02-01") + "Text."
    )

    report = index.sync(notes)

    assert (report.added, report.removed) == (0, 0)
    assert embedder.calls == calls
    (hit,) = [hit for hit in index.search("question", limit=50) if hit.path == "a.md"]
    assert (hit.source, hit.date.isoformat()) == ("book-b", "2026-02-01T00:00:00+00:00")


def test_section_numbers_follow_inserted_sections(notes: Path, directory: Path) -> None:
    write_note(notes, "big.md", long_note(("One", "Two", "Three")))
    embedder = FakeEmbedder()
    index = NotesIndex(directory, embedder)
    index.sync(notes)
    write_note(notes, "big.md", long_note(("Zero", "One", "Two", "Three")))
    embedder.batches.clear()

    report = index.sync(notes)

    assert (report.added, report.removed) == (1, 0)
    assert len(embedder.embedded_texts) == 1
    numbers = {
        record.payload["text"].split("\n")[0]: record.payload["section_index"]
        for record in stored(directory)
        if record.payload
    }
    assert numbers["## Zero"] == 1 and numbers["## Two"] == 3


def test_search_empty_index(notes: Path, directory: Path) -> None:
    embedder = FakeEmbedder()
    index = NotesIndex(directory, embedder)

    assert index.search("question") == []
    assert not directory.exists()
    assert embedder.calls == 0

    write_note(notes, "a.md", "Text.")
    index.sync(notes)
    (notes / "a.md").unlink()
    index.sync(notes)
    calls = embedder.calls

    assert index.search("question") == []
    assert embedder.calls == calls


def test_errors_and_reprs_hide_content(notes: Path, directory: Path) -> None:
    write_note(notes, "a.md", f"---\ntitle: {MARKER}\n---\n# {MARKER}\n\n{MARKER} body.")
    index = NotesIndex(directory, FakeEmbedder(model="first-model", size=4))
    report = index.sync(notes)
    hits = index.search(MARKER)
    key = "key-" + MARKER
    embedder = AzureEmbedder("https://example.openai.azure.com", key, "deployment")
    shown = [repr(report), repr(hits), repr(index), repr(embedder), repr(read_notes(notes))]

    with pytest.raises(ValueError) as bad_limit:
        index.search(MARKER, limit=0)
    with pytest.raises(IndexMismatchError) as mismatch:
        NotesIndex(directory, FakeEmbedder(model="second-model", size=6)).sync(notes)
    for error in (bad_limit.value, mismatch.value):
        shown.append(str(error) + repr(error) + "".join(traceback.format_exception(error)))

    assert hits and all(MARKER not in text for text in shown)


def test_index_writes_no_logs(
    notes: Path, directory: Path, caplog: pytest.LogCaptureFixture
) -> None:
    write_note(notes, "a.md", "Text.")
    index = NotesIndex(directory, FakeEmbedder())

    with caplog.at_level(logging.NOTSET):
        index.sync(notes)
        index.search("question")
        index.rebuild(notes)

    assert caplog.records == []


FIELDS = "---\ntitle: T\ncategory: study\ntype: concept\ntakeaway: Idea\nvalid_for: v1\n---\n"
FIELD_KEYS = ["category", "type", "takeaway", "valid_for", "links"]


@pytest.mark.parametrize(
    ("header", "body", "expected"),
    [
        ("takeaway: Idea\n", "Plain.", "T\nIdea\n\nPlain."),
        ("takeaway: Idea\n", "# H\n\nText.", "T\nH\nIdea\n\n# H\n\nText."),
        ("", "Plain.", "T\n\nPlain."),
    ],
)
def test_takeaway_is_embedded(
    notes: Path, directory: Path, header: str, body: str, expected: str
) -> None:
    write_note(notes, "a.md", f"---\ntitle: T\n{header}---\n{body}")
    embedder = FakeEmbedder()

    NotesIndex(directory, embedder).sync(notes)

    assert embedder.embedded_texts == [expected]


def test_hits_carry_card_fields(notes: Path, directory: Path) -> None:
    write_note(notes, "a.md", FIELDS + "See [[other]] and [[more]].")
    index = NotesIndex(directory, FakeEmbedder())
    index.sync(notes)

    (hit,) = index.search("question")

    assert (hit.category, hit.type, hit.takeaway) == ("study", "concept", "Idea")
    assert (hit.valid_for, hit.links) == ("v1", ("other", "more"))


def test_field_change_needs_no_embedding(notes: Path, directory: Path) -> None:
    write_note(notes, "a.md", FIELDS + "Body.")
    embedder = FakeEmbedder()
    index = NotesIndex(directory, embedder)
    index.sync(notes)
    changed = FIELDS.replace("study", "known").replace("concept", "tool").replace("v1", "v2")
    write_note(notes, "a.md", changed + "Body.")
    embedder.batches.clear()

    report = index.sync(notes)

    assert (report.added, report.unchanged, embedder.calls) == (0, 1, 0)
    (hit,) = index.search("question")
    assert (hit.category, hit.type, hit.valid_for) == ("known", "tool", "v2")


def test_m2b_index_is_brought_up_to_date(notes: Path, directory: Path) -> None:
    write_note(notes, "a.md", "---\ncategory: study\ntype: concept\n---\nSee [[other]].")
    embedder = FakeEmbedder()
    index = NotesIndex(directory, embedder)
    index.sync(notes)
    identifiers = list(stored_ids(directory))
    client = QdrantClient(path=str(directory))
    try:
        client.delete_payload(COLLECTION, keys=FIELD_KEYS, points=identifiers)
    finally:
        client.close()

    (old,) = index.search("question")

    assert (old.category, old.type, old.takeaway) == ("reference", None, None)
    assert (old.valid_for, old.links) == (None, ())
    assert index.search("question", category="reference") == []
    embedder.batches.clear()
    index.sync(notes)
    assert embedder.calls == 0
    (synced,) = index.search("question", category="study", type="concept")
    assert synced.links == ("other",)


def test_search_filters_by_category_and_type(notes: Path, directory: Path) -> None:
    for category in ("known", "study"):
        for card_type in ("concept", "tool"):
            header = f"---\ncategory: {category}\ntype: {card_type}\n---\n"
            write_note(notes, f"{category}-{card_type}.md", header + f"{category} {card_type}")
    index = NotesIndex(directory, FakeEmbedder())
    index.sync(notes)

    def found(category: str | None = None, card_type: str | None = None) -> set[str]:
        hits = index.search("question", 10, category=category, type=card_type)
        return {hit.path.removesuffix(".md") for hit in hits}

    assert found("study") == {"study-concept", "study-tool"}
    assert found(card_type="tool") == {"known-tool", "study-tool"}
    assert found("known", "concept") == {"known-concept"}
    assert found(card_type="unheard-of") == set()
    assert len(found()) == 4


def test_unknown_category_is_refused(notes: Path, directory: Path) -> None:
    write_note(notes, "a.md", "Body.")
    embedder = FakeEmbedder()
    index = NotesIndex(directory, embedder)
    index.sync(notes)
    embedder.batches.clear()

    with pytest.raises(ValueError, match="category"):
        index.search("question", category="unknown")

    assert embedder.calls == 0
