import hashlib
import os
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

from cognitive_agent.processing.embedding import EmbeddingUnavailableError

MODIFIED = datetime(2026, 3, 2, 9, 30, tzinfo=UTC)


def write_note(root: Path, name: str, content: str | bytes = "Some text.") -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode() if isinstance(content, str) else content)
    os.utime(path, (MODIFIED.timestamp(), MODIFIED.timestamp()))
    return path


def make_directory_link(link: Path, target: Path) -> None:
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


class FakeEmbedder:
    """Turns text into a fixed vector, remembers every batch, and can fail on one call."""

    def __init__(
        self,
        model: str = "fake-model",
        size: int = 4,
        vectors: Mapping[str, list[float]] | None = None,
        fail_on_call: int | None = None,
    ) -> None:
        self.model = model
        self.size = size
        self.vectors = dict(vectors or {})
        self.fail_on_call = fail_on_call
        self.batches: list[list[str]] = []

    @property
    def calls(self) -> int:
        return len(self.batches)

    @property
    def embedded_texts(self) -> list[str]:
        return [text for batch in self.batches for text in batch]

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.batches.append(list(texts))
        if self.fail_on_call == len(self.batches):
            raise EmbeddingUnavailableError("fake embedding failure")
        return [self._vector(text) for text in texts]

    def _vector(self, text: str) -> list[float]:
        for keyword, vector in self.vectors.items():
            if keyword in text:
                return vector
        digest = hashlib.sha256(text.encode()).digest()
        return [digest[position] / 255 + 0.01 for position in range(self.size)]
