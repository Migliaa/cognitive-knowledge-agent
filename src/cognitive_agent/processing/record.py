import json
import os
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Annotated

from pydantic import StringConstraints, TypeAdapter

from cognitive_agent.processing.models import InboxResult, InboxText

_PROCESSED = "processed.json"
_DUPLICATES = "duplicates.json"

_TextId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
_PROCESSED_SHAPE = TypeAdapter(list[_TextId])
_DUPLICATES_SHAPE = TypeAdapter(dict[_TextId, _TextId])


class RecordError(Exception):
    pass


class UnknownTextError(Exception):
    pass


class DuplicateMarkError(Exception):
    pass


class InboxRecord:
    def __init__(self, directory: Path = Path("local/record")) -> None:
        self._directory = directory

    def pending(self, inbox: InboxResult) -> tuple[InboxText, ...]:
        processed = self.processed()
        duplicates = self.duplicates()
        present = _text_ids(inbox)
        return tuple(
            text
            for text in inbox.texts
            if text.id not in processed and duplicates.get(text.id) not in present
        )

    def processed(self) -> frozenset[str]:
        marks = self._read(_PROCESSED, _PROCESSED_SHAPE, [])
        return frozenset(marks)

    def duplicates(self) -> dict[str, str]:
        marks = self._read(_DUPLICATES, _DUPLICATES_SHAPE, {})
        if any(_leads_to(marks, original, duplicate) for duplicate, original in marks.items()):
            raise RecordError(f"duplicate marks form a loop: {self._directory / _DUPLICATES}")
        return marks

    def mark_processed(self, inbox: InboxResult, text_id: str) -> None:
        _require_in_inbox(inbox, text_id)
        processed = self.processed()
        if text_id not in processed:
            self._write(_PROCESSED, sorted(processed | {text_id}))

    def mark_duplicate(self, inbox: InboxResult, duplicate_id: str, original_id: str) -> None:
        _require_in_inbox(inbox, duplicate_id, original_id)
        marks = self.duplicates()
        marked_original = marks.get(duplicate_id)
        if marked_original == original_id:
            return
        if marked_original is not None:
            raise DuplicateMarkError("the text is already marked with another original")
        if _leads_to(marks, original_id, duplicate_id):
            raise DuplicateMarkError("the mark would make a text a duplicate of itself")
        self._write(_DUPLICATES, marks | {duplicate_id: original_id})

    def unmark_processed(self, text_id: str) -> None:
        processed = self.processed()
        if text_id in processed:
            self._write(_PROCESSED, sorted(processed - {text_id}))

    def unmark_duplicate(self, duplicate_id: str) -> None:
        marks = self.duplicates()
        if marks.pop(duplicate_id, None) is not None:
            self._write(_DUPLICATES, marks)

    def reset_processed(self) -> None:
        self._remove(_PROCESSED)

    def reset_duplicates(self) -> None:
        self._remove(_DUPLICATES)

    def _read[Marks](self, name: str, shape: TypeAdapter[Marks], missing: Marks) -> Marks:
        path = self._directory / name
        try:
            return shape.validate_json(path.read_bytes())
        except FileNotFoundError:
            return missing
        except (OSError, ValueError):
            raise RecordError(f"cannot read the record file: {path}") from None

    def _write(self, name: str, marks: list[str] | dict[str, str]) -> None:
        path = self._directory / name
        try:
            self._directory.mkdir(parents=True, exist_ok=True)
            descriptor, staged = tempfile.mkstemp(prefix=f"{name}.", dir=self._directory)
            try:
                with open(descriptor, "w", encoding="utf-8") as file:
                    file.write(json.dumps(marks, indent=2, sort_keys=True))
                os.replace(staged, path)
            finally:
                Path(staged).unlink(missing_ok=True)
        except OSError:
            raise RecordError(f"cannot write the record file: {path}") from None

    def _remove(self, name: str) -> None:
        path = self._directory / name
        try:
            if path.is_dir() and not path.is_symlink():
                path.rmdir()
            else:
                path.unlink(missing_ok=True)
        except OSError:
            raise RecordError(f"cannot reset the record file: {path}") from None


def _text_ids(inbox: InboxResult) -> frozenset[str]:
    return frozenset(text.id for text in inbox.texts)


def _require_in_inbox(inbox: InboxResult, *text_ids: str) -> None:
    if not _text_ids(inbox).issuperset(text_ids):
        raise UnknownTextError("the inbox holds no text with the given id")


def _leads_to(marks: Mapping[str, str], start: str, target: str) -> bool:
    seen: set[str] = set()
    current: str | None = start
    while current is not None and current not in seen:
        if current == target:
            return True
        seen.add(current)
        current = marks.get(current)
    return False
