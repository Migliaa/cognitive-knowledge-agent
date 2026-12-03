from pathlib import Path

import pytest

from cognitive_agent.ingestion.inbox import SkipReason
from cognitive_agent.processing.notes import Note, read_notes
from cognitive_agent.processing.templates import read_card_types
from notes_support import write_note

pytestmark = pytest.mark.usefixtures("refuse_network")

BUILTIN_SECTIONS = {
    "concept": ("What it is", "How it works", "When it matters", "Limits"),
    "pattern": ("Problem", "Solution", "When to use it", "When not", "Cost"),
    "tool": ("What it solves", "Alternatives and when to choose it", "Limits", "Price"),
    "architecture": (
        "Problem and constraints",
        "Components and roles",
        "Links",
        "Choices and tradeoffs",
        "What breaks without each part",
    ),
    "decision": ("Context", "Options", "Choice", "Reason", "Consequences"),
    "solved-error": ("Exact message", "Cause", "Fix", "Version"),
    "recipe": ("Goal", "Prerequisites", "Steps", "How to check"),
    "observation": ("What", "Conditions", "Result", "Date and version"),
    "note": (),
}
TEMPLATE = "---\ndescription: A talk worth keeping\n---\n\n## Claim\n\n## Evidence\n"


@pytest.fixture
def notes(tmp_path: Path) -> Path:
    root = tmp_path / "notes"
    root.mkdir()
    return root


def with_header(*lines: str) -> str:
    return "\n".join(["---", *lines, "---", "Body."])


def only_note(root: Path) -> Note:
    result = read_notes(root)
    assert result.skipped == ()
    (note,) = result.notes
    return note


def test_note_fields_are_read(notes: Path) -> None:
    header = with_header(
        "category: study",
        'type: "pattern"',
        "takeaway:  Reject excess requests early ",
        "valid_for: 'model: small'",
    )
    write_note(notes, "a.md", header)

    note = only_note(notes)

    assert (note.category, note.type) == ("study", "pattern")
    assert (note.takeaway, note.valid_for) == ("Reject excess requests early", "model: small")


def test_absent_note_fields_have_defaults(notes: Path) -> None:
    write_note(notes, "a.md", "Body.")

    note = only_note(notes)

    assert (note.category, note.type, note.takeaway, note.valid_for) == (
        "reference",
        None,
        None,
        None,
    )


@pytest.mark.parametrize(
    "header",
    [
        ("category: unknown",),
        ("category: Study",),
        ("type: unknown",),
        ("category:",),
        ("type:",),
        ("takeaway:",),
        ('valid_for: " "',),
        ("takeaway:", "- first"),
        ("takeaway: first", "  second"),
        ("takeaway: first second",),
        ("category: study", "category: study"),
        ("type: note", "type: note"),
        ("takeaway: a", "takeaway: b"),
        ("valid_for: a", "valid_for: b"),
    ],
)
def test_invalid_note_fields_skip_the_note(notes: Path, header: tuple[str, ...]) -> None:
    write_note(notes, "bad.md", with_header(*header))
    write_note(notes, "good.md", with_header("tags: a", "tags: b"))

    result = read_notes(notes)

    assert [note.path for note in result.notes] == ["good.md"]
    assert [(skip.path, skip.reason) for skip in result.skipped] == [
        ("bad.md", SkipReason.MALFORMED_HEADER)
    ]


def test_builtin_types_have_their_sections(notes: Path) -> None:
    result = read_card_types(notes)

    assert result.skipped == ()
    assert {card_type.name: card_type.sections for card_type in result.types} == BUILTIN_SECTIONS
    assert all(card_type.description.strip() for card_type in result.types)


def test_local_template_adds_a_type(notes: Path) -> None:
    write_note(notes, ".types/talk-claim.md", "﻿" + TEMPLATE.replace("\n", "\r\n"))
    write_note(notes, "a.md", with_header("type: talk-claim"))

    assert only_note(notes).type == "talk-claim"
    local = {card_type.name: card_type for card_type in read_card_types(notes).types}
    assert local["talk-claim"].sections == ("Claim", "Evidence")
    assert local["talk-claim"].description == "A talk worth keeping"


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("concept", TEMPLATE),
        ("Talk", TEMPLATE),
        ("talk_claim", TEMPLATE),
        ("talk2", TEMPLATE),
        ("talk", "## Claim\n"),
        ("talk", "---\ntitle: x\n---\n## Claim\n"),
        ("talk", "---\ndescription:\n---\n## Claim\n"),
        ("talk", "---\ndescription: x\nother: y\n---\n## Claim\n"),
        ("talk", "---\ndescription: x\n## Claim\n"),
        ("talk", "---\ndescription: x\n---\nSome text\n## Claim\n"),
        ("talk", "---\ndescription: x\n---\n# Claim\n"),
        ("talk", "---\ndescription: x\n---\n### Claim\n"),
        ("talk", "---\ndescription: x\n---\n##\n"),
        ("talk", "---\ndescription: x\n---\n## Claim\n## Claim\n"),
        ("talk", b"---\ndescription: \xff\n---\n"),
    ],
)
def test_invalid_local_template_is_reported(notes: Path, name: str, content: str | bytes) -> None:
    write_note(notes, f".types/{name}.md", content)
    write_note(notes, "a.md", with_header("type: talk"))

    types = read_card_types(notes)
    result = read_notes(notes)

    expected = (f".types/{name}.md", SkipReason.INVALID_TEMPLATE)
    assert [(skip.path, skip.reason) for skip in types.skipped] == [expected]
    assert {card_type.name for card_type in types.types} == set(BUILTIN_SECTIONS)
    concept = next(card_type for card_type in types.types if card_type.name == "concept")
    assert concept.sections == BUILTIN_SECTIONS["concept"]
    assert [(skip.path, skip.reason) for skip in result.skipped] == [
        expected,
        ("a.md", SkipReason.MALFORMED_HEADER),
    ]


def test_templates_and_figures_are_not_notes(notes: Path) -> None:
    write_note(notes, ".types/talk.md", TEMPLATE)
    write_note(notes, "figures/one.png", b"\x89PNG\r\n\x1a\n")
    write_note(notes, "figures/deeper/two.JPG", b"\xff\xd8\xff")
    write_note(notes, "figures/paper.pdf", "x")
    write_note(notes, "elsewhere.png", b"\x89PNG\r\n\x1a\n")
    write_note(notes, ".hidden/x.md", "x")

    result = read_notes(notes)

    assert result.notes == ()
    assert [skip.path for skip in result.skipped] == [
        ".hidden",
        "elsewhere.png",
        "figures/paper.pdf",
    ]


def test_links_are_read_from_the_body(notes: Path) -> None:
    body = "\n".join(
        [
            "# About [[first]]",
            "See [[second]] and [[first]], also [[never-written]].",
            "Inline `[[inline]]` and ``a ` [[double]]`` and `spans",
            "[[two-lines]]` end.",
            "A lone ` backtick.",
            "",
            "Then [[after-blank]] with ` another.",
            "```",
            "[[fenced]]",
            "```",
            "~~~mermaid",
            "A[[subroutine]]",
            "~~~",
            "[[ spaced name ]] [[]] [[a|b]] [[a#b]] [single]",
            r"Two backslashes \\`[[after-two]]` and one \`[[after-one]]`.",
            "",
            "    [[indented]]",
            "",
            "\t[[tabbed]]",
            "Prose that goes on",
            "    [[continued]]",
            "",
            "- item",
            "",
            "    [[in-list]]",
            "",
            "After the list.",
            "",
            "    [[indented-again]]",
            "## Heading",
            "    [[under-heading]]",
        ]
    )
    write_note(notes, "a.md", body)

    assert only_note(notes).links == (
        "first",
        "second",
        "never-written",
        "after-blank",
        "spaced name",
        "after-one",
        "continued",
        "in-list",
    )
