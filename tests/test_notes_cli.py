from pathlib import Path

import pytest
from qdrant_client import QdrantClient

from cognitive_agent.processing.__main__ import main
from cognitive_agent.processing.embedding import Embedder, EmbeddingConfigError
from notes_support import FakeEmbedder, write_note

pytestmark = pytest.mark.usefixtures("refuse_network")


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


def run(argv: list[str], embedder: Embedder | None = None) -> int:
    chosen = embedder or FakeEmbedder()
    return main(argv, lambda: chosen)


def test_sync_rebuild_search_output(workspace: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_note(workspace / "notes", "alpha.md", "# Alpha heading\n\nAlpha topic text.")
    write_note(workspace / "notes", "beta.md", "Beta topic text.")
    write_note(workspace / "notes", "bad.md", "---\nunclosed")
    embedder = FakeEmbedder(
        size=3, vectors={"alpha": [1.0, 0.0, 0.0], "beta": [0.0, 1.0, 0.0], "ask": [0.9, 0.1, 0.0]}
    )

    assert run(["sync"], embedder) == 0
    first = capsys.readouterr()
    assert "added 2, removed 0, unchanged 0, skipped 1" in first.out
    assert "bad.md" in first.out and first.err == ""

    assert run(["sync"], embedder) == 0
    assert "added 0, removed 0, unchanged 2, skipped 1" in capsys.readouterr().out

    assert run(["search", "ask something", "--limit", "1"], embedder) == 0
    found = capsys.readouterr().out
    assert "alpha.md" in found and "Alpha topic text." in found and "beta.md" not in found

    assert run(["search", "ask something"], embedder) == 0
    both = capsys.readouterr().out
    assert both.index("alpha.md") < both.index("beta.md")

    assert run(["rebuild"], embedder) == 0
    assert "added 2, removed 0, unchanged 0, skipped 1" in capsys.readouterr().out


def test_search_without_matches_says_so(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(["search", "question"]) == 0

    assert "no matches" in capsys.readouterr().out


def test_failures_exit_one_without_traceback(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(["sync"]) == 1
    missing = capsys.readouterr()
    assert missing.out == ""
    assert missing.err.startswith("error: ") and len(missing.err.splitlines()) == 1

    write_note(workspace / "notes", "a.md", "Text.")
    assert run(["sync"], FakeEmbedder(fail_on_call=1)) == 1
    failed = capsys.readouterr()
    assert failed.err.startswith("error: ") and len(failed.err.splitlines()) == 1
    assert "Traceback" not in failed.err

    def unconfigured() -> Embedder:
        raise EmbeddingConfigError("AZURE_OPENAI_API_KEY is not set")

    assert main(["search", "question"], unconfigured) == 1
    assert "AZURE_OPENAI_API_KEY" in capsys.readouterr().err

    assert run(["search", "question", "--limit", "0"]) == 1
    assert capsys.readouterr().err.startswith("error: ")


def test_unusable_index_folder_exits_one_without_traceback(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_note(workspace / "notes", "a.md", "Text.")
    (workspace / "qdrant_data").write_text("a file, not a folder", encoding="utf-8")

    assert run(["sync"]) == 1
    blocked = capsys.readouterr()
    assert blocked.err.startswith("error: ") and len(blocked.err.splitlines()) == 1

    (workspace / "qdrant_data").unlink()
    holder = QdrantClient(path=str(workspace / "qdrant_data"))
    try:
        assert run(["sync"]) == 1
    finally:
        holder.close()
    locked = capsys.readouterr()
    assert locked.err.startswith("error: ") and len(locked.err.splitlines()) == 1
    assert "Traceback" not in locked.err


def test_usage_errors_exit_two(workspace: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for argv in ([], ["search"], ["unknown"], ["search", "question", "--limit", "many"]):
        assert run(argv) == 2
        assert "usage" in capsys.readouterr().err


def test_search_command_filters_and_shows_fields(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    header = "---\ncategory: study\ntype: concept\ntakeaway: Kept idea\nvalid_for: v1\n---\n"
    write_note(workspace / "notes", "card.md", header + "Card body, see [[one]] and [[two]].")
    write_note(workspace / "notes", "plain.md", "Plain body.")
    assert run(["sync"]) == 0
    capsys.readouterr()

    assert run(["search", "ask", "--category", "study", "--type", "concept"]) == 0
    card = capsys.readouterr().out
    assert "card.md" in card and "plain.md" not in card
    for shown in ("category: study", "type: concept", "takeaway: Kept idea", "valid_for: v1"):
        assert shown in card
    assert "links: one, two" in card

    assert run(["search", "ask", "--category", "reference"]) == 0
    plain = capsys.readouterr().out
    assert "plain.md" in plain and "category: reference" in plain
    assert not any(label in plain for label in ("type:", "takeaway:", "valid_for:", "links:"))

    assert run(["search", "ask", "--type", "recipe"]) == 0
    assert "no matches" in capsys.readouterr().out

    assert run(["search", "ask", "--category", "unknown"]) == 2
    assert "usage" in capsys.readouterr().err
