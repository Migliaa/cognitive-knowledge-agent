import json
import logging
import os
import traceback
from datetime import UTC, datetime
from pathlib import Path

import pytest

from cognitive_agent.processing.cards import (
    AddImage,
    Card,
    CreateCard,
    CreateTemplate,
    InvalidChangeError,
    Operation,
    UpdateCard,
)
from cognitive_agent.processing.changes import (
    ChangeError,
    NoteStore,
    UndoRefusedError,
    UnknownChangeError,
)
from cognitive_agent.processing.notes import read_notes
from cognitive_agent.processing.templates import CardType
from notes_support import make_directory_link, snapshot, write_note

pytestmark = pytest.mark.usefixtures("refuse_network")

PNG = b"\x89PNG\r\n\x1a\n rest of the picture"
MARKER = "-".join(["zz", "private", "content"])
ORIGINAL = "﻿---\r\ntitle: Old\r\n---\r\nOld body.\r\n".encode()
TALK = CardType(name="talk", description="A talk", sections=("Claim",))
OTHER_ID = "20260101T000000000000-00000000"


@pytest.fixture
def notes(tmp_path: Path) -> Path:
    root = tmp_path / "notes"
    root.mkdir()
    return root


@pytest.fixture
def history(tmp_path: Path) -> Path:
    return tmp_path / "local" / "changes"


@pytest.fixture
def store(notes: Path, history: Path) -> NoteStore:
    return NoteStore(notes, history)


def card(name: str, body: str = "Some text.", card_type: str = "note") -> Card:
    return Card(
        name=name,
        title="Title",
        source="a book",
        date=datetime(2026, 12, 2, tzinfo=UTC),
        type=card_type,
        body=body,
    )


def fail_replacing(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    replace = os.replace

    def failing(source: str | Path, target: str | Path) -> None:
        if Path(target).name == name:
            raise OSError(f"cannot replace {MARKER}")
        replace(source, target)

    monkeypatch.setattr(os, "replace", failing)


@pytest.mark.parametrize("last", ["invalid", "double", "unwritable"])
def test_change_is_all_or_nothing(
    notes: Path, store: NoteStore, monkeypatch: pytest.MonkeyPatch, last: str
) -> None:
    write_note(notes, "old.md", ORIGINAL)
    before = snapshot(notes)
    final = card("NEW" if last == "double" else "last", " " if last == "invalid" else "Text.")
    operations: list[Operation] = [
        CreateCard(card=card("new")),
        UpdateCard(card=card("old")),
        AddImage(data=PNG),
        CreateCard(card=final),
    ]
    expected: type[Exception] = InvalidChangeError
    if last == "unwritable":
        fail_replacing(monkeypatch, "last.md")
        expected = ChangeError

    with pytest.raises(expected):
        store.apply(operations)

    assert snapshot(notes) == before
    assert not (notes / "figures").exists()
    assert store.changes() == ()


def test_operations_of_a_change_see_each_other(notes: Path, store: NoteStore) -> None:
    store.apply(
        [
            CreateCard(card=card("a", "## Claim\nx", "talk")),
            CreateTemplate(card_type=TALK),
        ]
    )

    result = read_notes(notes)
    assert result.skipped == () and [note.type for note in result.notes] == ["talk"]


def test_changes_are_listed(notes: Path, store: NoteStore, history: Path) -> None:
    write_note(notes, "sub/old.md", ORIGINAL)
    assert store.changes() == ()
    started = datetime.now(UTC)

    first = store.apply([CreateCard(card=card("a"))])
    second = store.apply([UpdateCard(card=card("old")), CreateTemplate(card_type=TALK)])
    store.undo(first.id)

    listed = NoteStore(notes, history).changes()
    assert [change.id for change in listed] == [first.id, second.id]
    assert [change.undone for change in listed] == [True, False]
    assert started <= listed[0].time <= listed[1].time <= datetime.now(UTC)
    assert [[(file.path, file.action) for file in change.files] for change in listed] == [
        [("a.md", "created")],
        [("sub/old.md", "updated"), (".types/talk.md", "created")],
    ]


def test_undo_restores_previous_files(notes: Path, store: NoteStore, history: Path) -> None:
    write_note(notes, "old.md", ORIGINAL)
    before = snapshot(notes)
    change = store.apply(
        [UpdateCard(card=card("old")), CreateCard(card=card("new")), AddImage(data=PNG)]
    )
    created = (notes / "new.md").read_bytes()

    store.undo(change.id)

    assert snapshot(notes) == before
    kept = list(snapshot(history).values())
    assert created in kept and PNG in kept

    write_note(notes, "old.md", "Edited after the undo.")
    store.undo(change.id)

    assert (notes / "old.md").read_text(encoding="utf-8") == "Edited after the undo."


@pytest.mark.parametrize("written", [0, 1, 2])
def test_undo_of_interrupted_change(
    notes: Path, store: NoteStore, monkeypatch: pytest.MonkeyPatch, written: int
) -> None:
    write_note(notes, "old.md", ORIGINAL)
    before = snapshot(notes)
    replace = os.replace
    done: list[Path] = []

    def killed(source: str | Path, target: str | Path) -> None:
        if Path(target).suffix == ".md":
            if len(done) == written:
                raise KeyboardInterrupt
            done.append(Path(target))
        replace(source, target)

    monkeypatch.setattr(os, "replace", killed)
    with pytest.raises(KeyboardInterrupt):
        store.apply(
            [
                UpdateCard(card=card("old")),
                CreateCard(card=card("new")),
                CreateCard(card=card("other")),
            ]
        )
    monkeypatch.setattr(os, "replace", replace)

    (change,) = store.changes()
    store.undo(change.id)

    assert snapshot(notes) == before
    assert store.changes()[0].undone


@pytest.mark.parametrize("stopped_during", ["apply", "undo"])
def test_undo_removes_staging_files_left_by_a_killed_run(
    notes: Path, store: NoteStore, monkeypatch: pytest.MonkeyPatch, stopped_during: str
) -> None:
    write_note(notes, "old.md", ORIGINAL)
    before = snapshot(notes)
    operations: list[Operation] = [UpdateCard(card=card("old"))]
    change = store.apply(operations) if stopped_during == "undo" else None
    replace = os.replace

    def killed(source: str | Path, target: str | Path) -> None:
        if Path(target).name == "old.md":
            raise KeyboardInterrupt
        replace(source, target)

    with monkeypatch.context() as dead:
        dead.setattr(os, "replace", killed)
        dead.setattr(Path, "unlink", lambda *arguments, **options: None)
        with pytest.raises(KeyboardInterrupt):
            if change is None:
                store.apply(operations)
            else:
                store.undo(change.id)
    assert len(snapshot(notes)) == 2

    (listed,) = store.changes()
    store.undo(listed.id)

    assert snapshot(notes) == before


def test_undo_ignores_a_file_it_would_not_remove(notes: Path, store: NoteStore) -> None:
    image = AddImage(data=PNG)
    change = store.apply([image])
    (notes / "figures" / image.name).unlink()
    write_note(notes, "user.md", f"![diagram](figures/{image.name})")

    store.undo(change.id)

    assert store.changes()[0].undone


@pytest.mark.parametrize(
    "reason",
    [
        "unknown",
        "malformed",
        "hand_edit",
        "hand_removal",
        "later_change",
        "template",
        "image",
        "image_alone",
    ],
)
def test_refused_undo_touches_nothing(notes: Path, store: NoteStore, reason: str) -> None:
    write_note(notes, "old.md", ORIGINAL)
    image = AddImage(data=PNG)
    change = store.apply([UpdateCard(card=card("old")), CreateTemplate(card_type=TALK), image])
    identifier = change.id
    expected: type[Exception] = UndoRefusedError
    if reason == "unknown":
        identifier, expected = OTHER_ID, UnknownChangeError
    elif reason == "malformed":
        identifier, expected = "../..", UnknownChangeError
    elif reason == "hand_edit":
        write_note(notes, "old.md", "Edited by hand.")
    elif reason == "hand_removal":
        (notes / "old.md").unlink()
    elif reason == "later_change":
        store.apply([UpdateCard(card=card("old", "Later."))])
    elif reason == "template":
        store.apply([CreateCard(card=card("user", "## Claim\nx", "talk"))])
    elif reason == "image":
        write_note(notes, "user.md", f"![diagram](figures/{image.name})")
    else:
        other = AddImage(data=PNG + b"2")
        identifier = store.apply([other]).id
        write_note(notes, "user.md", f"![diagram](figures/{other.name})")
    before = snapshot(notes)
    listed = store.changes()

    with pytest.raises(expected):
        store.undo(identifier)

    assert snapshot(notes) == before
    assert store.changes() == listed


def test_undo_removes_what_only_its_own_files_use(notes: Path, store: NoteStore) -> None:
    image = AddImage(data=PNG)
    write_note(notes, "old.md", ORIGINAL)
    before = snapshot(notes)
    change = store.apply(
        [
            CreateTemplate(card_type=TALK),
            image,
            UpdateCard(card=card("old", f"## Claim\n![d](figures/{image.name})", "talk")),
        ]
    )

    store.undo(change.id)

    assert snapshot(notes) == before


def test_undo_does_not_restore_a_card_without_its_template(notes: Path, store: NoteStore) -> None:
    template = store.apply([CreateTemplate(card_type=TALK)])
    store.apply([CreateCard(card=card("a", "## Claim\nx", "talk"))])
    retyped = store.apply([UpdateCard(card=card("a"))])
    store.undo(template.id)
    before = snapshot(notes)

    with pytest.raises(UndoRefusedError):
        store.undo(retyped.id)

    assert snapshot(notes) == before


def test_undo_restores_a_type_that_never_had_a_template(notes: Path, store: NoteStore) -> None:
    write_note(notes, "a.md", "---\ntype: unheard-of\n---\nBody.")
    before = snapshot(notes)
    change = store.apply([UpdateCard(card=card("a"))])

    store.undo(change.id)

    assert snapshot(notes) == before


def test_writes_stay_inside_their_directories(
    notes: Path, store: NoteStore, history: Path, tmp_path: Path
) -> None:
    victim = write_note(tmp_path, "victim.md", "Untouched.")
    change = store.apply([CreateCard(card=card("a"))])
    assert {path.relative_to(tmp_path).parts[0] for path in tmp_path.rglob("*")} == {
        "local",
        "notes",
        "victim.md",
    }
    manifest = history / change.id / "manifest.json"
    original = manifest.read_text(encoding="utf-8")
    for path in ["../victim.md", victim.as_posix(), "a/../../victim.md", "..\\victim.md"]:
        entry = json.loads(original)
        entry["files"][0]["path"] = path
        manifest.write_text(json.dumps(entry), encoding="utf-8")

        with pytest.raises(ChangeError, match=change.id):
            store.undo(change.id)

    assert victim.read_text(encoding="utf-8") == "Untouched."


@pytest.mark.parametrize("linked", ["types", "figures", "subfolder", "history", "notes_root"])
def test_links_are_not_written_through(
    notes: Path, history: Path, tmp_path: Path, linked: str
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    root = notes
    operation: Operation = CreateCard(card=card("a"))
    if linked == "types":
        make_directory_link(notes / ".types", outside)
        operation = CreateTemplate(card_type=TALK)
    elif linked == "figures":
        make_directory_link(notes / "figures", outside)
        operation = AddImage(data=PNG)
    elif linked == "subfolder":
        write_note(outside, "a.md", "Outside.")
        make_directory_link(notes / "sub", outside)
        operation = UpdateCard(card=card("a"))
    elif linked == "history":
        history.parent.mkdir(parents=True)
        make_directory_link(history, outside)
    else:
        root = tmp_path / "linked-notes"
        make_directory_link(root, outside)
    before = snapshot(outside)

    with pytest.raises((ChangeError, InvalidChangeError)):
        NoteStore(root, history).apply([operation])

    assert snapshot(outside) == before
    assert sorted(path.name for path in outside.iterdir()) == sorted(before)


@pytest.mark.parametrize("linked", ["notes", "history"])
def test_folders_above_a_relative_root_are_not_links(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, linked: str
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    monkeypatch.chdir(tmp_path)
    make_directory_link(tmp_path / "linked", outside)
    notes_root = Path("linked/notes") if linked == "notes" else Path("notes")
    history = Path("linked/changes") if linked == "history" else Path("local/changes")

    with pytest.raises((ChangeError, InvalidChangeError)):
        NoteStore(notes_root, history).apply([CreateCard(card=card("a"))])

    assert list(outside.iterdir()) == []


@pytest.mark.parametrize("linked", ["entry", "target"])
def test_links_are_not_undone_through(
    notes: Path, store: NoteStore, history: Path, tmp_path: Path, linked: str
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    change = store.apply([AddImage(data=PNG)])
    if linked == "entry":
        (history / change.id).rename(outside / change.id)
        make_directory_link(history / change.id, outside / change.id)
        expected: type[Exception] = ChangeError
    else:
        (notes / "figures").rename(outside / "figures")
        make_directory_link(notes / "figures", outside / "figures")
        expected = UndoRefusedError
    before = snapshot(outside)

    with pytest.raises(expected):
        store.undo(change.id)

    assert snapshot(outside) == before
    assert (notes / "figures" / AddImage(data=PNG).name).exists()


@pytest.mark.parametrize(
    "damage",
    [
        "not_json",
        "wrong_shape",
        "other_id",
        "missing_manifest",
        "missing_bytes",
        "stray_file",
        "repeated_file",
        "not_regular",
    ],
)
def test_damaged_history_is_reported(
    notes: Path,
    store: NoteStore,
    history: Path,
    monkeypatch: pytest.MonkeyPatch,
    damage: str,
) -> None:
    write_note(notes, "old.md", ORIGINAL)
    change = store.apply([UpdateCard(card=card("old"))])
    folder = history / change.id
    manifest = folder / "manifest.json"
    name = change.id
    if damage == "not_json":
        manifest.write_text("{", encoding="utf-8")
    elif damage == "wrong_shape":
        manifest.write_text('{"id": 1}', encoding="utf-8")
    elif damage == "other_id":
        entry = json.loads(manifest.read_text(encoding="utf-8"))
        entry["id"] = OTHER_ID
        manifest.write_text(json.dumps(entry), encoding="utf-8")
    elif damage == "missing_manifest":
        manifest.unlink()
    elif damage == "missing_bytes":
        (folder / "0.before").unlink()
    elif damage == "repeated_file":
        entry = json.loads(manifest.read_text(encoding="utf-8"))
        entry["files"] *= 2
        manifest.write_text(json.dumps(entry), encoding="utf-8")
        for kind in ("before", "after"):
            (folder / f"1.{kind}").write_bytes((folder / f"0.{kind}").read_bytes())
    elif damage == "not_regular":
        is_file = Path.is_file
        monkeypatch.setattr(
            Path, "is_file", lambda path: path.name != manifest.name and is_file(path)
        )
    else:
        name = OTHER_ID
        (history / name).write_text("not a folder", encoding="utf-8")
    after = snapshot(notes)

    with pytest.raises(ChangeError, match=name):
        store.changes()
    if damage != "stray_file":
        with pytest.raises(ChangeError, match=name):
            store.undo(change.id)

    assert snapshot(notes) == after


def test_write_errors_do_not_quote_content(
    notes: Path,
    store: NoteStore,
    history: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    errors: list[BaseException] = []
    secret = card("old", f"## {MARKER}\n{MARKER}", "pattern")
    write_note(notes, "old.md", f"---\ntitle: {MARKER}\n---\n{MARKER}")
    bad_template = CardType(name="x", description=f"{MARKER}\n", sections=("",))
    refusals: list[Operation] = [
        CreateCard(card=secret),
        UpdateCard(card=secret),
        UpdateCard(card=card("old").model_copy(update={"category": MARKER})),
        CreateTemplate(card_type=bad_template),
        AddImage(data=MARKER.encode()),
    ]
    for operation in refusals:
        with pytest.raises(InvalidChangeError) as refusal:
            store.apply([operation])
        errors.append(refusal.value)
    change = store.apply([UpdateCard(card=card("old", MARKER))])
    write_note(notes, "old.md", f"{MARKER} edited")
    with pytest.raises(UndoRefusedError) as refused_undo:
        store.undo(change.id)
    fail_replacing(monkeypatch, "new.md")
    with pytest.raises(ChangeError) as failure:
        store.apply([CreateCard(card=card("new", MARKER))])
    (history / change.id / "manifest.json").write_text(MARKER, encoding="utf-8")
    with pytest.raises(ChangeError) as damaged:
        store.changes()
    errors += [refused_undo.value, failure.value, damaged.value]

    for error in errors:
        assert MARKER not in "".join(traceback.format_exception(error))
    assert MARKER not in repr((secret, UpdateCard(card=secret), bad_template, read_notes(notes)))
    assert caplog.records == []
