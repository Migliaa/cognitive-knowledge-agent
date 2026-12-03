import contextlib
import hashlib
import logging
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

from cognitive_agent.ingestion.inbox import InboxNotFoundError, SkipReason
from cognitive_agent.processing.models import InboxResult, InboxText
from cognitive_agent.processing.texts import prepare_inbox
from notes_support import make_directory_link

pytestmark = pytest.mark.usefixtures("refuse_network")

MARKER = "-".join(["zz", "private", "content"])
MODIFIED = datetime(2026, 3, 2, 9, 30, tzinfo=UTC)


@pytest.fixture
def inbox(tmp_path: Path) -> Path:
    root = tmp_path / "inbox"
    root.mkdir()
    return root


def write(root: Path, name: str, content: str | bytes = "Some text.") -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode() if isinstance(content, str) else content)
    os.utime(path, (MODIFIED.timestamp(), MODIFIED.timestamp()))
    return path


def reasons(result: InboxResult) -> dict[str, SkipReason]:
    return {skipped.path: skipped.reason for skipped in result.skipped}


def read_files(result: InboxResult) -> list[str]:
    return [name for text in result.texts for name in text.files]


def only_text(result: InboxResult) -> InboxText:
    assert len(result.texts) == 1, reasons(result)
    return result.texts[0]


def test_selects_supported_files(inbox: Path) -> None:
    write(inbox, "a.md", "First.")
    write(inbox, "B.TXT", "Second.")
    write(inbox, "nested/deeper/c.Md", "Third.")
    write(inbox, "paper.pdf", "Fourth.")
    write(inbox, "no-extension", "Fifth.")

    result = prepare_inbox(inbox)

    assert read_files(result) == ["B.TXT", "a.md", "nested/deeper/c.Md"]
    assert reasons(result) == {
        "no-extension": SkipReason.UNSUPPORTED,
        "paper.pdf": SkipReason.UNSUPPORTED,
    }


def test_skips_hidden_entries(inbox: Path) -> None:
    write(inbox, "visible.md")
    write(inbox, ".draft.md", "Hidden file.")
    write(inbox, ".private/note.md", "Inside a hidden folder.")
    write(inbox, "nested/.cache/note.md", "Inside a nested hidden folder.")

    result = prepare_inbox(inbox)

    assert read_files(result) == ["visible.md"]
    assert reasons(result) == {
        ".draft.md": SkipReason.HIDDEN,
        ".private": SkipReason.HIDDEN,
        "nested/.cache": SkipReason.HIDDEN,
    }


def test_skips_links(inbox: Path, tmp_path: Path) -> None:
    outside = write(tmp_path, "outside/secret.md", MARKER).parent
    write(inbox, "kept.md")
    (inbox / "file-link.md").symlink_to(outside / "secret.md")
    make_directory_link(inbox / "folder-link", outside)

    result = prepare_inbox(inbox)

    assert read_files(result) == ["kept.md"]
    assert reasons(result) == {"file-link.md": SkipReason.LINK, "folder-link": SkipReason.LINK}
    assert all(MARKER not in text.body for text in result.texts)


@pytest.mark.parametrize("kind", ["absent", "file"])
def test_missing_root_raises(tmp_path: Path, kind: str) -> None:
    root = tmp_path / "inbox"
    if kind == "file":
        root.write_text("not a folder", encoding="utf-8")

    with pytest.raises(InboxNotFoundError):
        prepare_inbox(root)


@pytest.fixture
def unopenable(monkeypatch: pytest.MonkeyPatch) -> str:
    name = "locked.md"
    original = Path.read_bytes

    def read_bytes(path: Path) -> bytes:
        if path.name == name:
            raise PermissionError("denied")
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    return name


def test_decoding_failures_are_skipped(inbox: Path, unopenable: str) -> None:
    write(inbox, "a.md", "\ufeffWith a byte order mark.")
    write(inbox, "b.md", "perch\u00e9".encode("latin-1"))
    write(inbox, unopenable, "Cannot be opened.")
    write(inbox, "z.md", "After the failures.")

    result = prepare_inbox(inbox)

    assert [text.body for text in result.texts] == [
        "With a byte order mark.",
        "After the failures.",
    ]
    assert reasons(result) == {"b.md": SkipReason.NOT_UTF8, unopenable: SkipReason.UNREADABLE}


def test_unlistable_folder_is_skipped(inbox: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write(inbox, "closed/note.md", "Behind a closed folder.")
    write(inbox, "z.md", "After the folder.")
    original = os.scandir

    def scandir(path: Path) -> object:
        if Path(path).name == "closed":
            raise PermissionError("denied")
        return original(path)

    monkeypatch.setattr(os, "scandir", scandir)

    result = prepare_inbox(inbox)

    assert read_files(result) == ["z.md"]
    assert reasons(result) == {"closed": SkipReason.UNREADABLE}


class UnclassifiableEntry:
    def __init__(self, entry: "os.DirEntry[str]", failing_method: str) -> None:
        self.name = entry.name
        self._entry = entry
        self._failing_method = failing_method

    def __getattr__(self, method: str) -> object:
        if method != self._failing_method:
            return getattr(self._entry, method)

        def refuse(**options: object) -> bool:
            raise PermissionError("denied")

        return refuse


@pytest.mark.parametrize("failing_method", ["is_symlink", "is_junction", "is_dir", "is_file"])
def test_unclassifiable_entry_is_skipped(
    inbox: Path, monkeypatch: pytest.MonkeyPatch, failing_method: str
) -> None:
    write(inbox, "a.md", "Before the failure.")
    write(inbox, "locked.md", "Cannot be examined.")
    write(inbox, "z.md", "After the failure.")
    original = os.scandir

    def scandir(path: Path) -> object:
        with original(path) as listing:
            entries = sorted(listing, key=lambda entry: entry.name)
        return contextlib.nullcontext(
            [
                UnclassifiableEntry(entry, failing_method) if entry.name == "locked.md" else entry
                for entry in entries
            ]
        )

    monkeypatch.setattr(os, "scandir", scandir)

    result = prepare_inbox(inbox)

    assert read_files(result) == ["a.md", "z.md"]
    assert reasons(result) == {"locked.md": SkipReason.UNREADABLE}


def test_every_file_is_listed_exactly_once(inbox: Path) -> None:
    contents: dict[str, str | bytes] = {
        "a.md": "Same.",
        "b.md": "Same.",
        "c.txt": "Other.",
        "d.pdf": "Format.",
        "e.md": "   \n",
        "f.md": "---\ntitle: Never closed",
        "g.md": b"\xff\xfe",
        ".h.md": "Hidden.",
    }
    for name, content in contents.items():
        write(inbox, name, content)

    result = prepare_inbox(inbox)

    assert sorted(read_files(result) + list(reasons(result))) == sorted(contents)
    assert len(read_files(result)) + len(result.skipped) == len(contents)


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("2026-11-30", datetime(2026, 11, 30, tzinfo=UTC)),
        ("2026-11-30T10:15:00+02:00", datetime(2026, 11, 30, 8, 15, tzinfo=UTC)),
        ("2026-11-30T10:15:00Z", datetime(2026, 11, 30, 10, 15, tzinfo=UTC)),
    ],
)
@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_header_is_parsed(inbox: Path, written: str, expected: datetime, newline: str) -> None:
    lines = [
        "---",
        "source: https://example.com/a: b",
        "",
        f"date: {written}",
        "title: Gradient descent",
        "---",
        "# Heading",
        "Body.",
    ]
    write(inbox, "note.txt", "\ufeff" + newline.join(lines))

    text = only_text(prepare_inbox(inbox))

    assert text.source == "https://example.com/a: b"
    assert text.date == expected
    assert text.date.utcoffset() == expected.utcoffset()
    assert text.title == "Gradient descent"
    assert text.body == "# Heading\nBody."


@pytest.mark.parametrize(
    "header",
    [
        "title: Never closed",
        "title: One\ntitle: Two\n---",
        "title: One\n  continued\n---",
        "tags: a\ntitle: One\n- item\n---",
        "  indented: first\n---",
        "- item first\n---",
        "tags: a\n-no space after the dash\n---",
        "tags: [a]\njust words\n---",
        "In short: a sentence\n---",
        'title: ""\n---',
        'source: "  "\n---',
        "title: \n---",
        "title:\n---",
        "title:Missing space\n---",
        "just words\n---",
        "date: 2026-13-01\n---",
        "date: yesterday\n---",
        "date: 2026-11-30T10:15:00\n---",
        "date: 2026-11-30x10:15:00+00:00\n---",
        "date: 0001-01-01T00:00:00+14:00\n---",
    ],
)
def test_malformed_headers_are_skipped(inbox: Path, header: str) -> None:
    write(inbox, "bad.md", f"---\n{header}\nBody.")
    write(inbox, "good.md", "Body of the good file.")

    result = prepare_inbox(inbox)

    assert read_files(result) == ["good.md"]
    assert reasons(result) == {"bad.md": SkipReason.MALFORMED_HEADER}


def test_other_header_keys_are_ignored(inbox: Path) -> None:
    lines = [
        "---",
        "title: Kept title",
        "description: A guide: with a colon",
        "tags: [context, advanced]",
        "tags: repeated",
        "author:",
        '- "[[Someone]]"',
        "  - nested",
        "",
        "-",
        "reading-time_2:\t5",
        "summary: |",
        "  title: not this one",
        "\tdate: not this one either",
        "source: https://example.com",
        "---",
        "Body.",
    ]
    write(inbox, "export.md", "\n".join(lines))

    text = only_text(prepare_inbox(inbox))

    assert (text.title, text.source, text.date) == ("Kept title", "https://example.com", MODIFIED)
    assert text.body == "Body."


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ('"Double"', "Double"),
        ("'Single'", "Single"),
        ('" spaced "', "spaced"),
        ('""Twice""', '"Twice"'),
        ('"Open only', '"Open only'),
        ("\"Mixed'", "\"Mixed'"),
        ('A "word" inside', 'A "word" inside'),
        ('"', '"'),
    ],
)
def test_quotes_around_header_values_are_removed(inbox: Path, written: str, expected: str) -> None:
    header = f"title: {written}\nsource: {written}\ndate: '2025-01-02'"
    write(inbox, "note.md", f"---\n{header}\n---\nBody.")

    text = only_text(prepare_inbox(inbox))

    assert (text.title, text.source) == (expected, expected)
    assert text.date == datetime(2025, 1, 2, tzinfo=UTC)


def test_header_fallbacks(inbox: Path) -> None:
    write(inbox, "a/plain.md", "```\n# not a title\n```\n\n## Real title ##\n\nBody.")
    write(inbox, "b/no heading.txt", "#hashtag, then text.")
    write(inbox, "c/partial.md", "---\nsource: a book\n---\n#\n\n# From the body")
    write(inbox, "d/titled.md", "---\ntitle: From the header\ndate: 2025-01-02\n---\nText.")

    plain, unheaded, partial, titled = prepare_inbox(inbox).texts

    assert (plain.source, plain.date, plain.title) == ("a/plain.md", MODIFIED, "Real title")
    assert (unheaded.source, unheaded.title) == ("b/no heading.txt", "no heading")
    assert (partial.source, partial.date, partial.title) == ("a book", MODIFIED, "From the body")
    assert (titled.source, titled.title) == ("d/titled.md", "From the header")
    assert titled.date == datetime(2025, 1, 2, tzinfo=UTC)


@pytest.mark.parametrize(
    "content",
    [
        "",
        "  \n\t\n\n",
        "\ufeff\u200b\u200c\u200d\u2060\ufeff",
        "---\ntitle: Only a header\n---\n\n",
    ],
)
def test_empty_after_cleaning_is_skipped(inbox: Path, content: str) -> None:
    write(inbox, "empty.md", content)

    result = prepare_inbox(inbox)

    assert result.texts == ()
    assert reasons(result) == {"empty.md": SkipReason.EMPTY}


def test_identical_texts_are_merged(inbox: Path) -> None:
    write(inbox, "c.md", "A different text.")
    write(inbox, "b/copy.txt", "---\ntitle: Second\n---\nShared text.  \r\n\r\n\r\n")
    write(inbox, "a.md", "---\ntitle: First\nsource: origin\n---\n\nShared text.")
    write(inbox, "d.md", "Shared text.")

    result = prepare_inbox(inbox)

    shared, different = result.texts
    assert shared.id == hashlib.sha256(b"Shared text.").hexdigest()
    assert (shared.title, shared.source) == ("First", "origin")
    assert shared.files == ("a.md", "b/copy.txt", "d.md")
    assert different.files == ("c.md",)
    assert result.duplicates == 2


def test_result_is_repeatable(inbox: Path) -> None:
    write(inbox, "b.md", "# Two\n\nSecond.")
    write(inbox, "a.md", "First.")
    write(inbox, "skip.pdf")

    assert prepare_inbox(inbox) == prepare_inbox(inbox)


def snapshot(directory: Path) -> dict[str, tuple[int, bytes | None]]:
    return {
        path.relative_to(directory).as_posix(): (
            path.stat().st_mtime_ns,
            path.read_bytes() if path.is_file() else None,
        )
        for path in directory.rglob("*")
    }


def test_inbox_is_unchanged(inbox: Path, tmp_path: Path) -> None:
    write(inbox, "read.md", "Trailing spaces.   \r\n\r\n\r\n\u200b")
    write(inbox, "nested/long.md", "A sentence. " * 1000)
    write(inbox, "empty.md", "")
    write(inbox, "bad.md", "---\nnever closed")
    write(inbox, "binary.pdf", b"\x00\xff")
    before = snapshot(tmp_path)

    prepare_inbox(inbox, max_section_chars=1000)

    assert snapshot(tmp_path) == before


def test_errors_do_not_quote_content(inbox: Path, tmp_path: Path) -> None:
    write(inbox, "read.md", f"---\nsource: {MARKER}\n---\n# {MARKER}\n\n" + f"{MARKER}. " * 200)
    write(inbox, "bad.md", f"---\ndate: {MARKER}\n---\n{MARKER}")
    write(inbox, "latin.md", MARKER.encode() + b"\xff")
    write(inbox, "other.pdf", MARKER)

    result = prepare_inbox(inbox, max_section_chars=1000)

    text = result.texts[0]
    shown = [result, text, *text.sections, *result.skipped]
    assert all(MARKER not in repr(item) and MARKER not in str(item) for item in shown)
    assert MARKER in text.sections[1].text
    with pytest.raises(ValueError) as small:
        prepare_inbox(inbox, max_section_chars=999)
    with pytest.raises(InboxNotFoundError) as missing:
        prepare_inbox(tmp_path / "absent")
    assert MARKER not in str(small.value) + str(missing.value)


def test_no_logs_are_written(inbox: Path, caplog: pytest.LogCaptureFixture) -> None:
    write(inbox, "read.md", MARKER)
    write(inbox, "bad.md", f"---\n{MARKER}")
    write(inbox, "latin.md", b"\xff")
    caplog.set_level(logging.DEBUG)

    prepare_inbox(inbox)

    assert [record for record in caplog.records if record.name.startswith("cognitive_agent")] == []
    assert MARKER not in caplog.text


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("category: known", "known"),
        ("category: study", "study"),
        ('category: "reference"', "reference"),
        ("category:", None),
        ("category: unheard-of", None),
        ("category:\n- study", None),
        ("category: study\n  and more", None),
        ("category: other\ncategory: known\ncategory: study", "known"),
        ("tags: study", None),
    ],
)
def test_inbox_category_is_read_leniently(inbox: Path, written: str, expected: str | None) -> None:
    write(inbox, "a.md", f"---\n{written}\n---\nBody.")

    result = prepare_inbox(inbox)

    assert result.skipped == ()
    assert only_text(result).category == expected

    write(inbox, "0.md", "---\ncategory: nothing\n---\nShared.")
    write(inbox, "1.md", "---\ncategory: study\n---\nShared.")
    write(inbox, "2.md", "---\ncategory: known\n---\nShared.")
    shared = next(text for text in prepare_inbox(inbox).texts if text.body == "Shared.")
    assert shared.category == "study"
