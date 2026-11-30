import random
from pathlib import Path

import pytest

from cognitive_agent.processing.models import Section
from cognitive_agent.processing.sections import split_sections
from cognitive_agent.processing.texts import prepare_inbox

pytestmark = pytest.mark.usefixtures("refuse_network")

FRAGMENTS = (
    "word",
    "a-much-longer-token-without-any-space",
    " ",
    ". ",
    "! ",
    "? ",
    "\u2026 ",
    "\n",
    "\n\n",
    "\n# ",
    "\n## ",
    "\n###### ",
    "\n```\n",
)


def texts(sections: tuple[Section, ...]) -> list[str]:
    return [section.text for section in sections]


def test_short_body_is_one_section(tmp_path: Path) -> None:
    body = "# Title\n\n" + "x" * 991
    (tmp_path / "note.md").write_text(body, encoding="utf-8")

    sections = prepare_inbox(tmp_path, max_section_chars=1000).texts[0].sections

    assert len(body) == 1000
    assert sections == (Section(index=0, heading_path=("Title",), text=body, context=None),)
    assert len(split_sections(body + "x", 1000)) > 1


def test_default_limit_is_8000(tmp_path: Path) -> None:
    (tmp_path / "fits.md").write_text("a" * 8000, encoding="utf-8")
    (tmp_path / "long.md").write_text("b" * 8001, encoding="utf-8")

    fits, long = prepare_inbox(tmp_path).texts

    assert [len(text) for text in texts(fits.sections)] == [8000]
    assert [len(text) for text in texts(long.sections)] == [8000, 1]


@pytest.mark.parametrize(
    ("body", "limit", "expected"),
    [
        pytest.param(
            "# A\naaaa\n## B\nbb\n# C\ncccc",
            20,
            ["# A\naaaa\n## B\nbb\n", "# C\ncccc"],
            id="top-headings-first",
        ),
        pytest.param(
            "# A\n## B\nbbbbbbbb\n## C\ncccccccc\n# D\nd",
            20,
            ["# A\n", "## B\nbbbbbbbb\n", "## C\ncccccccc\n", "# D\nd"],
            id="then-subheadings",
        ),
        pytest.param(
            "# A\n# B\n# C",
            8,
            ["# A\n", "# B\n", "# C"],
            id="headings-are-not-packed",
        ),
        pytest.param(
            "one one.\n\ntwo two.\n\nthree three three.",
            22,
            ["one one.\n\ntwo two.\n\n", "three three three."],
            id="paragraphs-packed",
        ),
        pytest.param(
            "one one.\n\ntwo two.\n\nthree three three.",
            20,
            ["one one.\n\ntwo two.\n\n", "three three three."],
            id="packed-up-to-the-limit",
        ),
        pytest.param("# A\n# B", 7, ["# A\n# B"], id="headings-at-the-limit-stay-together"),
        pytest.param(
            "Aaaa. Bbbb! Cccc? Dddd\u2026 Eeee.",
            13,
            ["Aaaa. Bbbb! ", "Cccc? Dddd\u2026 ", "Eeee."],
            id="sentences-packed",
        ),
        pytest.param(
            "aaaa\nbbbb\ncccc",
            11,
            ["aaaa\nbbbb\n", "cccc"],
            id="line-breaks",
        ),
        pytest.param("abcdefghij", 4, ["abcd", "efgh", "ij"], id="hard-cut"),
        pytest.param(
            "Short.\n\nLong one. Long two. Long three.\n\nEnd.",
            22,
            ["Short.\n\n", "Long one. Long two. ", "Long three.\n\n", "End."],
            id="only-the-long-piece-is-cut-again",
        ),
        pytest.param(
            "Intro.\n\n```\na = 1\n\nb = 2\n```\n\nEnd.",
            24,
            ["Intro.\n\n", "```\na = 1\n\nb = 2\n```\n\n", "End."],
            id="blank-line-in-code-is-no-paragraph-break",
        ),
        pytest.param(
            "```\nx. y\nz. w\n```",
            10,
            ["```\nx. y\n", "z. w\n```"],
            id="no-sentence-ends-in-code",
        ),
    ],
)
def test_split_priority(body: str, limit: int, expected: list[str]) -> None:
    assert texts(split_sections(body, limit)) == expected


def test_code_headings_do_not_cut() -> None:
    body = "# Real\n\n```\n# comment\n```\n\ntail tail tail"

    sections = split_sections(body, 28)

    assert texts(sections) == ["# Real\n\n```\n# comment\n```\n\n", "tail tail tail"]
    assert [section.heading_path for section in sections] == [("Real",), ("Real",)]


def test_sections_rebuild_body() -> None:
    generator = random.Random(11)
    for _ in range(2000):
        body = "".join(generator.choices(FRAGMENTS, k=generator.randint(1, 60)))
        limit = generator.randint(1, 80)

        sections = split_sections(body, limit)

        assert "".join(texts(sections)) == body, repr(body)
        assert all(0 < len(section.text) <= limit for section in sections), repr(body)
        assert [section.index for section in sections] == list(range(len(sections)))


@pytest.mark.parametrize("limit", [999, 0, -1])
def test_rejects_small_limit(tmp_path: Path, limit: int) -> None:
    with pytest.raises(ValueError, match="max_section_chars"):
        prepare_inbox(tmp_path, max_section_chars=limit)


def test_heading_paths() -> None:
    body = (
        "preamble text\n"
        "# One\nfirst body.\n"
        "## Two ##\nsecond body.\n"
        "### Three\nthird body.\n"
        "## Four\nfourth body.\n"
        "# Five\nfifth body."
    )

    sections = split_sections(body, 24)

    assert [(section.index, section.heading_path) for section in sections] == [
        (0, ()),
        (1, ("One",)),
        (2, ("One", "Two")),
        (3, ("One", "Two", "Three")),
        (4, ("One", "Four")),
        (5, ("Five",)),
    ]


def test_context_after_forced_cut() -> None:
    first = "Skipped sentence. Kept one. Kept two.\n\n"
    body = first + "z" * 990

    sections = split_sections(body, 1000)

    assert texts(sections) == [first, "z" * 990]
    assert sections[0].context is None
    assert sections[1].context == "Kept one. Kept two."


def test_long_context_is_shortened_from_the_start() -> None:
    first = "Early. " + "a" * 400 + ". Last.\n\n"
    body = first + "z" * 990

    context = split_sections(body, 1000)[1].context

    assert context == ("a" * 400 + ". Last.")[-300:]


def test_context_after_every_forced_cut() -> None:
    sections = split_sections("abcdefghij", 4)

    assert [section.context for section in sections] == [None, "abcd", "efgh"]


def test_no_context_at_headings() -> None:
    body = "Intro one. Intro two.\n# A\nSentence. Another.\n## B\nMore. Text."

    sections = split_sections(body, 24)

    assert len(sections) == 3
    assert [section.context for section in sections] == [None, None, None]
