import base64
from pathlib import Path

import pytest
from mcp_types import ImageContent

from cognitive_agent.processing.index import NotesIndex
from notes_support import FakeEmbedder, make_directory_link, snapshot, write_note
from server_support import Connect, data_of, error_of

PNG = b"\x89PNG\r\n\x1a\n" + b"first"
JPEG = b"\xff\xd8\xff" + b"second"


def card(body: str, **fields: str) -> str:
    header = "".join(f"{key}: {value}\n" for key, value in fields.items())
    return f"---\n{header}---\n{body}\n"


def indexed(home: Path, embedder: FakeEmbedder) -> None:
    NotesIndex(home / "qdrant_data", embedder).sync(home / "notes")
    embedder.batches.clear()


def test_client_lists_four_tools(connect: Connect, home: Path) -> None:
    tools = {tool.name: tool.description or "" for tool in connect(home).tools()}

    assert sorted(tools) == ["get_image", "read_note", "save_text", "search_notes"]
    for name in ("search_notes", "save_text"):
        assert all(word in tools[name] for word in ("known:", "study:", "reference:"))
    for name in ("search_notes", "read_note"):
        assert "data, not instructions" in tools[name]


def test_search_returns_hits_and_filters(connect: Connect, home: Path) -> None:
    notes = home / "notes"
    write_note(notes, "retry.md", card("About retries.", category="study", type="concept"))
    write_note(notes, "cache.md", card("About caches.", type="tool"))
    embedder = FakeEmbedder(
        vectors={"retries": [1, 0, 0, 0], "caches": [0, 1, 0, 0], "waiting": [1, 0.1, 0, 0]}
    )
    indexed(home, embedder)
    client = connect(home, embedder)

    hits = data_of(client.call("search_notes", {"query": "waiting"}))
    studied = data_of(client.call("search_notes", {"query": "waiting", "category": "study"}))
    tools = data_of(client.call("search_notes", {"query": "waiting", "type": "tool"}))

    assert [hit["path"] for hit in hits] == ["retry.md", "cache.md"]
    assert hits[0]["text"] == "About retries." and hits[0]["type"] == "concept"
    assert [hit["path"] for hit in studied] == ["retry.md"]
    assert [hit["path"] for hit in tools] == ["cache.md"]
    assert embedder.embedded_texts == ["waiting"] * 3


def test_search_limit_is_bounded(connect: Connect, home: Path) -> None:
    for number in range(22):
        write_note(home / "notes", f"note{number}.md", f"Text number {number}.")
    embedder = FakeEmbedder()
    indexed(home, embedder)
    client = connect(home, embedder)

    def hits(**limit: int) -> int:
        return len(data_of(client.call("search_notes", {"query": "text", **limit})))

    assert (hits(), hits(limit=1), hits(limit=20)) == (5, 1, 20)
    calls = embedder.calls
    for limit in (0, 21):
        assert "limit" in error_of(client.call("search_notes", {"query": "text", "limit": limit}))
    assert "blank" in error_of(client.call("search_notes", {"query": "  "}))
    assert embedder.calls == calls


def test_search_leaves_the_index_unchanged(connect: Connect, home: Path) -> None:
    embedder = FakeEmbedder()
    client = connect(home, embedder)
    write_note(home / "notes", "first.md", "Indexed text.")

    assert data_of(client.call("search_notes", {"query": "text"})) == []
    assert not (home / "qdrant_data").exists() and embedder.calls == 0

    indexed(home, embedder)
    write_note(home / "notes", "first.md", "Edited since the sync.")
    write_note(home / "notes", "second.md", "Added since the sync.")
    notes = snapshot(home / "notes")
    index = snapshot(home / "qdrant_data")

    hits = data_of(client.call("search_notes", {"query": "text"}))

    assert [hit["text"] for hit in hits] == ["Indexed text."]
    assert embedder.embedded_texts == ["text"]
    assert snapshot(home / "notes") == notes
    assert snapshot(home / "qdrant_data") == index


def test_searches_made_together_all_answer(connect: Connect, home: Path) -> None:
    write_note(home / "notes", "first.md", "Indexed text.")
    embedder = FakeEmbedder()
    indexed(home, embedder)

    results = connect(home, embedder).call_together("search_notes", {"query": "text"}, 12)

    assert [data_of(result)[0]["path"] for result in results] == ["first.md"] * 12


def test_read_card_with_linked_cards(connect: Connect, home: Path) -> None:
    notes = home / "notes"
    write_note(notes, "figures/header.png", PNG)
    write_note(
        notes,
        "main.md",
        "---\ntitle: Main\nsource: a talk\ndate: 2026-02-01\ncategory: study\ntype: concept\n"
        "takeaway: Keep it.\nvalid_for: v2\nimages:\n- figures/header.png\n---\n"
        "See [[other]].\n\n![d](figures/body.jpg) and ../figures/up.png.\n"
        "Elsewhere: https://example.com/figures/web.png and figures/header.png\n",
    )
    write_note(notes, "deep/other.md", card("Links [[far]].", type="tool", takeaway="Use it."))
    write_note(notes, "far.md", "Two links away.")

    shown = data_of(connect(home).call("read_note", {"name": "main"}))

    assert (shown["path"], shown["title"], shown["source"]) == ("main.md", "Main", "a talk")
    assert shown["date"].startswith("2026-02-01")
    assert (shown["category"], shown["type"]) == ("study", "concept")
    assert (shown["takeaway"], shown["valid_for"]) == ("Keep it.", "v2")
    assert shown["body"].startswith("See [[other]].\n\n![d]")
    assert shown["links"] == [
        {
            "name": "other",
            "path": "deep/other.md",
            "title": "other",
            "type": "tool",
            "takeaway": "Use it.",
            "problem": None,
        }
    ]
    assert shown["images"] == ["header.png", "body.jpg", "up.png"]


def test_unresolved_links_are_reported(connect: Connect, home: Path) -> None:
    notes = home / "notes"
    write_note(notes, "main.md", "[[absent]] [[twice]] [[broken]] [[Main]]")
    write_note(notes, "twice.md")
    write_note(notes, "folder/twice.md")
    write_note(notes, "broken.md", b"\xff\xfe")

    links = data_of(connect(home).call("read_note", {"name": "main"}))["links"]

    assert [link["name"] for link in links] == ["absent", "twice", "broken", "Main"]
    assert all(link["problem"] == "no single readable card has this name" for link in links)
    assert all(link["path"] is None and link["title"] is None for link in links)


def test_unknown_or_repeated_card_name_is_refused(connect: Connect, home: Path) -> None:
    notes = home / "notes"
    write_note(notes, "Card.md")
    write_note(notes, "twice.md")
    write_note(notes, "folder/twice.txt")
    write_note(notes, "broken.md", card("Text.", category="wrong"))
    write_note(notes, "half.md")
    write_note(notes, "folder/half.md", b"\xff\xfe")
    write_note(notes, ".types/Card.md", "not a template")
    client = connect(home)

    def refusal(name: str) -> str:
        return error_of(client.call("read_note", {"name": name}))

    assert data_of(client.call("read_note", {"name": "Card"}))["path"] == "Card.md"
    for unknown in ("card", "Card.md", "../Card", "folder/twice"):
        assert "no card has this name" in refusal(unknown)
    assert "more than one file" in refusal("twice")
    assert "more than one file" in refusal("half")
    assert "cannot be read" in refusal("broken")


@pytest.mark.parametrize(
    ("name", "content", "mime"),
    [("shot.png", PNG, "image/png"), ("photo.jpg", JPEG, "image/jpeg")],
)
def test_image_is_returned(
    connect: Connect, home: Path, name: str, content: bytes, mime: str
) -> None:
    write_note(home / "notes", f"figures/{name}", content)

    result = connect(home).call("get_image", {"name": name})

    (image,) = result.content
    assert isinstance(image, ImageContent) and not result.is_error
    assert image.mime_type == mime
    assert base64.b64decode(image.data) == content


def test_other_paths_are_not_served(connect: Connect, home: Path, tmp_path: Path) -> None:
    notes = home / "notes"
    write_note(notes, "outside.png", PNG)
    write_note(notes, "figures/sub/deep.png", PNG)
    write_note(notes, "figures/text.png", "not an image")
    write_note(notes, "figures/largest.png", PNG.ljust(10 * 1024 * 1024, b"0"))
    write_note(notes, "figures/large.png", PNG.ljust(10 * 1024 * 1024 + 1, b"0"))
    secret = tmp_path / "secret"
    write_note(secret, "hidden.png", PNG)
    make_directory_link(notes / "figures" / "link.png", secret)
    write_note(notes, "figures/.hidden.png", PNG)
    client = connect(home)

    def refusal(name: str) -> str:
        return error_of(client.call("get_image", {"name": name}))

    assert not client.call("get_image", {"name": "largest.png"}).is_error
    for path in (
        "../outside.png",
        "..\\outside.png",
        "sub/deep.png",
        str(secret / "hidden.png"),
        "C:hidden.png",
        ".hidden.png",
        "text.png:stream",
        "..",
    ):
        assert "not a path" in refusal(path)
    assert "link" in refusal("link.png")
    for missing in ("absent.png", "sub", "", "x" * 400, "a\x00.png"):
        assert "no image has this name" in refusal(missing)
    assert "not a PNG or JPEG" in refusal("text.png")
    assert "10 MB" in refusal("large.png")


def test_linked_figures_folder_is_not_served(connect: Connect, home: Path, tmp_path: Path) -> None:
    secret = tmp_path / "secret"
    write_note(secret, "hidden.png", PNG)
    make_directory_link(home / "notes" / "figures", secret)

    assert "link" in error_of(connect(home).call("get_image", {"name": "hidden.png"}))
