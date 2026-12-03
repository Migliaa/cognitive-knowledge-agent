import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from cognitive_agent.processing.embedding import AzureEmbedder, Embedder, EmbeddingError
from cognitive_agent.processing.index import (
    IndexMismatchError,
    IndexOpenError,
    NotesIndex,
    SearchHit,
    SyncReport,
)
from cognitive_agent.processing.models import Category
from cognitive_agent.processing.notes import NotesNotFoundError

_INDEX_DIRECTORY = Path("qdrant_data")
_USAGE_ERROR = 2


def main(
    argv: Sequence[str] | None = None,
    make_embedder: Callable[[], Embedder] = AzureEmbedder.from_environment,
) -> int:
    try:
        arguments = _parser().parse_args(argv)
    except SystemExit as stop:
        return stop.code if isinstance(stop.code, int) else _USAGE_ERROR
    try:
        index = NotesIndex(_INDEX_DIRECTORY, make_embedder())
        if arguments.command == "search":
            hits = index.search(
                arguments.question,
                arguments.limit,
                category=arguments.category,
                type=arguments.type,
            )
            print(_format_hits(hits))
        elif arguments.command == "rebuild":
            print(_format_report(index.rebuild()))
        else:
            print(_format_report(index.sync()))
    except (
        EmbeddingError,
        IndexMismatchError,
        IndexOpenError,
        NotesNotFoundError,
        OSError,
        ValueError,
    ) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m cognitive_agent.processing")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("sync", help="embed new or changed notes and drop removed ones")
    commands.add_parser("rebuild", help="delete the index and build it again")
    search = commands.add_parser("search", help="find the note sections closest to a question")
    search.add_argument("question")
    search.add_argument("--limit", type=int, default=5)
    search.add_argument("--category", choices=[category.value for category in Category])
    search.add_argument("--type", help="only cards of this type")
    return parser


def _format_report(report: SyncReport) -> str:
    lines = [
        f"added {report.added}, removed {report.removed}, unchanged {report.unchanged}, "
        f"skipped {len(report.skipped)}"
    ]
    lines.extend(f"skipped {skipped.path}: {skipped.reason.value}" for skipped in report.skipped)
    return "\n".join(lines)


def _format_hits(hits: list[SearchHit]) -> str:
    if not hits:
        return "no matches"
    return "\n\n".join(_format_hit(rank, hit) for rank, hit in enumerate(hits, start=1))


def _format_hit(rank: int, hit: SearchHit) -> str:
    title = " > ".join((hit.title, *hit.heading_path))
    text = "\n".join(f"   {line}" for line in hit.text.splitlines())
    fields = "".join(f"\n   {line}" for line in _format_fields(hit))
    return f"{rank}. {hit.path}  score {hit.score:.3f}\n   {title}{fields}\n{text}"


def _format_fields(hit: SearchHit) -> list[str]:
    fields = {
        "category": hit.category.value,
        "type": hit.type,
        "takeaway": hit.takeaway,
        "valid_for": hit.valid_for,
        "links": ", ".join(hit.links),
    }
    return [f"{name}: {value}" for name, value in fields.items() if value]


if __name__ == "__main__":
    raise SystemExit(main())
