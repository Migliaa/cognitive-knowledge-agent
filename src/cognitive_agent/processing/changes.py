import os
import re
import secrets
import shutil
import tempfile
from collections.abc import Sequence
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Annotated, Literal, NamedTuple

from pydantic import AfterValidator, ConfigDict, Field, field_validator

from cognitive_agent.ingestion.inbox import (
    FIGURES_DIRECTORY,
    InboxNotFoundError,
    SkipReason,
    field_value,
    parse_file,
    read_inbox,
)
from cognitive_agent.ingestion.models import FrozenModel, UtcDatetime
from cognitive_agent.processing.cards import (
    NOTE_SUFFIXES,
    Operation,
    PlannedWrite,
    passes_through_link,
    plan_writes,
    read_current,
)
from cognitive_agent.processing.templates import (
    TEMPLATE_SUFFIX,
    TYPES_DIRECTORY,
    read_card_types,
)

_MANIFEST = "manifest.json"
_BEFORE = "before"
_AFTER = "after"
_CHANGE_ID = re.compile(r"\d{8}T\d{12}-[0-9a-f]{8}")
_STAGING_PREFIX = "."
_WRITTEN_SUFFIXES = NOTE_SUFFIXES | {".png", ".jpg"}


class UnknownChangeError(Exception):
    pass


class UndoRefusedError(Exception):
    pass


class ChangeError(Exception):
    pass


class FileAction(StrEnum):
    CREATED = "created"
    UPDATED = "updated"


def _inside_notes(path: str) -> str:
    parts = path.split("/")
    if (
        "\\" in path
        or ":" in path
        or any(part in ("", ".", "..") for part in parts)
        or PurePosixPath(path).suffix.lower() not in _WRITTEN_SUFFIXES
    ):
        raise ValueError("not a path inside the notes folder")
    return path


class ChangedFile(FrozenModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    path: Annotated[str, AfterValidator(_inside_notes)]
    action: FileAction
    needs_type: str | None = Field(default=None, repr=False)


class Change(FrozenModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    id: str
    time: UtcDatetime
    undone: bool
    files: tuple[ChangedFile, ...]

    @field_validator("files")
    @classmethod
    def _name_each_file_once(cls, files: tuple[ChangedFile, ...]) -> tuple[ChangedFile, ...]:
        if len({file.path.casefold() for file in files}) != len(files):
            raise ValueError("a file is recorded twice")
        return files


class _Stored(NamedTuple):
    path: str
    before: bytes | None
    after: bytes


class NoteStore:
    def __init__(
        self, notes_root: Path = Path("notes"), directory: Path = Path("local/changes")
    ) -> None:
        self._notes_root = notes_root
        self._directory = directory

    def apply(self, operations: Sequence[Operation]) -> Change:
        self._refuse_linked_history()
        try:
            writes = plan_writes(self._notes_root, operations)
            change = _new_change(self._notes_root, writes)
        except OSError:
            raise ChangeError(f"cannot read the notes: {self._notes_root}") from None
        self._record(change, writes)
        self._write(change, writes)
        return change

    def changes(self) -> tuple[Change, ...]:
        self._refuse_linked_history()
        try:
            if not self._directory.exists():
                return ()
            names = [
                path.name
                for path in self._directory.iterdir()
                if not path.name.startswith(_STAGING_PREFIX)
            ]
        except OSError:
            raise ChangeError(f"cannot read the history: {self._directory}") from None
        loaded = (self._load(name)[0] for name in names)
        return tuple(sorted(loaded, key=lambda change: (change.time, change.id)))

    def undo(self, change_id: str) -> None:
        self._refuse_linked_history()
        if not _CHANGE_ID.fullmatch(change_id) or not os.path.lexists(self._directory / change_id):
            raise UnknownChangeError("the history holds no change with the given id")
        change, stored = self._load(change_id)
        if change.undone:
            return
        try:
            pending = self._files_to_restore(stored)
            self._refuse_removing_what_is_used(stored, pending)
            self._refuse_restoring_without_template(change, pending)
        except OSError:
            raise ChangeError(f"cannot read the notes: {self._notes_root}") from None
        try:
            self._remove_leftovers(change, stored)
            for file in reversed(pending):
                self._restore(change, stored.index(file), file)
            self._save_manifest(
                self._directory / change_id, change.model_copy(update={"undone": True})
            )
        except OSError:
            raise ChangeError(f"cannot undo the change: {change_id}") from None

    def _refuse_linked_history(self) -> None:
        if passes_through_link(self._directory, ""):
            raise ChangeError(f"the history folder is a link: {self._directory}")

    def _record(self, change: Change, writes: Sequence[PlannedWrite]) -> None:
        """Store the entry whole before any note is touched, so a killed run can be undone."""
        try:
            self._directory.mkdir(parents=True, exist_ok=True)
            staging = Path(tempfile.mkdtemp(prefix=_STAGING_PREFIX, dir=self._directory))
            try:
                for number, write in enumerate(writes):
                    if write.previous is not None:
                        _write_synced(staging / f"{number}.{_BEFORE}", write.previous)
                    _write_synced(staging / f"{number}.{_AFTER}", write.content)
                self._save_manifest(staging, change)
                os.rename(staging, self._directory / change.id)
            finally:
                shutil.rmtree(staging, ignore_errors=True)
        except OSError:
            raise ChangeError(f"cannot write the history: {self._directory}") from None

    def _write(self, change: Change, writes: Sequence[PlannedWrite]) -> None:
        made: list[Path] = []
        written: list[_Stored] = []
        try:
            for number, write in enumerate(writes):
                target = self._notes_root / write.path
                made.extend(_make_folders(target.parent))
                _replace(target, write.content, _staged(target, change.id, number))
                written.append(_Stored(write.path, write.previous, write.content))
        except OSError:
            self._take_back(change, written, made)
            raise ChangeError(f"cannot write the notes: {self._notes_root}") from None

    def _take_back(self, change: Change, written: Sequence[_Stored], made: Sequence[Path]) -> None:
        try:
            for number, file in reversed(list(enumerate(written))):
                self._restore(change, number, file)
            for folder in reversed(made):
                folder.rmdir()
            shutil.rmtree(self._directory / change.id)
        except OSError:
            raise ChangeError(
                f"cannot write the notes, undo the change to restore them: {change.id}"
            ) from None

    def _restore(self, change: Change, number: int, file: _Stored) -> None:
        target = self._notes_root / file.path
        if file.before is None:
            target.unlink(missing_ok=True)
        elif read_current(self._notes_root, file.path) != file.before:
            _replace(target, file.before, _staged(target, change.id, number))

    def _remove_leftovers(self, change: Change, stored: Sequence[_Stored]) -> None:
        """Drop what a run killed between staging a file and putting it in place left behind."""
        for number, file in enumerate(stored):
            if not passes_through_link(self._notes_root, file.path):
                _staged(self._notes_root / file.path, change.id, number).unlink(missing_ok=True)

    def _files_to_restore(self, stored: Sequence[_Stored]) -> list[_Stored]:
        pending: list[_Stored] = []
        for file in stored:
            if passes_through_link(self._notes_root, file.path):
                raise UndoRefusedError("a file of the change is now reached through a link")
            current = read_current(self._notes_root, file.path)
            if current == file.before:
                continue
            if current != file.after:
                raise UndoRefusedError(f"a file was edited after the change: {file.path}")
            pending.append(file)
        return pending

    def _refuse_removing_what_is_used(
        self, stored: Sequence[_Stored], pending: Sequence[_Stored]
    ) -> None:
        removed = [PurePosixPath(file.path) for file in pending if file.before is None]
        templates = {
            path.stem
            for path in removed
            if path.parts[0] == TYPES_DIRECTORY and path.suffix == TEMPLATE_SUFFIX
        }
        images = [path.name.encode() for path in removed if path.parts[0] == FIGURES_DIRECTORY]
        if not templates and not images:
            return
        for path, data in self._remaining_notes(stored).items():
            if any(name in data for name in images) or _type_of(self._notes_root, path, data) in (
                templates
            ):
                raise UndoRefusedError(f"a note uses a file the undo would remove: {path}")

    def _refuse_restoring_without_template(
        self, change: Change, pending: Sequence[_Stored]
    ) -> None:
        removed = {file.path for file in pending if file.before is None}
        restored = {file.path for file in pending}
        available = _type_names(self._notes_root)
        for file in change.files:
            needed = file.needs_type
            if needed is None or file.path not in restored:
                continue
            if needed not in available or f"{TYPES_DIRECTORY}/{needed}{TEMPLATE_SUFFIX}" in removed:
                raise UndoRefusedError(f"the template of a card to restore is gone: {file.path}")

    def _remaining_notes(self, stored: Sequence[_Stored]) -> dict[str, bytes]:
        """Give the bytes every note would have once the change is undone."""
        try:
            scan = read_inbox(self._notes_root)
        except InboxNotFoundError:
            return {}
        paths = [file.path for file in scan.files] + [skip.path for skip in scan.skipped]
        notes = {
            path: (self._notes_root / path).read_bytes()
            for path in paths
            if PurePosixPath(path).suffix.lower() in NOTE_SUFFIXES
            and (self._notes_root / path).is_file()
            and not passes_through_link(self._notes_root, path)
        }
        for file in stored:
            if file.before is None:
                notes.pop(file.path, None)
            elif file.path in notes:
                notes[file.path] = file.before
        return notes

    def _load(self, change_id: str) -> tuple[Change, list[_Stored]]:
        folder = self._directory / change_id
        damaged = f"damaged history entry: {folder}"
        try:
            if passes_through_link(self._directory, change_id):
                raise ChangeError(damaged)
            change = Change.model_validate_json(_read_entry(folder / _MANIFEST))
            if change.id != change_id or not _CHANGE_ID.fullmatch(change_id):
                raise ChangeError(damaged)
            stored = [
                _Stored(
                    file.path,
                    _read_entry(folder / f"{number}.{_BEFORE}")
                    if file.action is FileAction.UPDATED
                    else None,
                    _read_entry(folder / f"{number}.{_AFTER}"),
                )
                for number, file in enumerate(change.files)
            ]
        except (OSError, ValueError):
            raise ChangeError(damaged) from None
        return change, stored

    def _save_manifest(self, folder: Path, change: Change) -> None:
        manifest = folder / _MANIFEST
        content = change.model_dump_json(indent=2).encode()
        _replace(manifest, content, _staged(manifest, change.id, 0))


def _new_change(notes_root: Path, writes: Sequence[PlannedWrite]) -> Change:
    now = datetime.now(UTC)
    available = _type_names(notes_root)
    files = tuple(_changed_file(notes_root, write, available) for write in writes)
    identifier = f"{now:%Y%m%dT%H%M%S%f}-{secrets.token_hex(4)}"
    return Change(id=identifier, time=now, undone=False, files=files)


def _changed_file(notes_root: Path, write: PlannedWrite, available: set[str]) -> ChangedFile:
    if write.previous is None:
        return ChangedFile(path=write.path, action=FileAction.CREATED)
    previous_type = _type_of(notes_root, write.path, write.previous)
    return ChangedFile(
        path=write.path,
        action=FileAction.UPDATED,
        needs_type=previous_type if previous_type in available else None,
    )


def _type_names(notes_root: Path) -> set[str]:
    return {card_type.name for card_type in read_card_types(notes_root).types}


def _type_of(notes_root: Path, path: str, data: bytes) -> str | None:
    try:
        parsed = parse_file(notes_root, path, data.decode("utf-8-sig"), datetime.now(UTC))
    except UnicodeDecodeError:
        return None
    if isinstance(parsed, SkipReason):
        return None
    return next(
        (field_value(field.lines) for field in parsed.fields if field.key == "type"),
        None,
    )


def _read_entry(path: Path) -> bytes:
    if path.is_symlink() or path.is_junction() or not path.is_file():
        raise OSError("a history file is not a regular file")
    return path.read_bytes()


def _make_folders(folder: Path) -> list[Path]:
    missing = [path for path in (folder, *folder.parents) if not path.exists()]
    folder.mkdir(parents=True, exist_ok=True)
    return missing[::-1]


def _staged(target: Path, change_id: str, number: int) -> Path:
    """Name the staging file after the change, so that its undo can find it."""
    return target.with_name(f"{_STAGING_PREFIX}{change_id}.{number}.staged")


def _replace(target: Path, content: bytes, staged: Path) -> None:
    """Put the content in place in one step, so the file is never left half written."""
    staged.unlink(missing_ok=True)
    try:
        _write_synced(staged, content, "xb")
        os.replace(staged, target)
    finally:
        staged.unlink(missing_ok=True)


def _write_synced(path: Path, content: bytes, mode: Literal["wb", "xb"] = "wb") -> None:
    with path.open(mode) as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())
