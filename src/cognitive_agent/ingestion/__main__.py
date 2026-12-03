import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from cognitive_agent.ingestion.capture import (
    CaptureError,
    CaptureResult,
    TranscriptSource,
    YouTubeTranscripts,
    capture,
)

_INBOX_DIRECTORY = Path("inbox")
_USAGE_ERROR = 2


def main(
    argv: Sequence[str] | None = None,
    make_source: Callable[[], TranscriptSource] = YouTubeTranscripts,
) -> int:
    try:
        arguments = _parser().parse_args(argv)
    except SystemExit as stop:
        return stop.code if isinstance(stop.code, int) else _USAGE_ERROR
    try:
        result = capture(
            arguments.link,
            inbox=_INBOX_DIRECTORY,
            source=make_source(),
            images=arguments.image,
            note=arguments.note,
            title=arguments.title,
            at=arguments.at,
            type_hint=arguments.type,
        )
    except (CaptureError, OSError) as error:
        print(f"error: {' '.join(str(error).splitlines())}", file=sys.stderr)
        return 1
    print(_format_result(result))
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m cognitive_agent.ingestion")
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("capture", help="save a moment of a YouTube video into the inbox")
    command.add_argument("link")
    command.add_argument("--at", help="minute as mm:ss or h:mm:ss, instead of the one in the link")
    command.add_argument("--image", type=Path, action="append", default=[])
    command.add_argument("--note")
    command.add_argument("--title")
    command.add_argument("--type", help="hint for the card type")
    return parser


def _format_result(result: CaptureResult) -> str:
    outcome = (
        f"no transcript: {result.missing_reason}"
        if result.missing_reason
        else f"{result.transcript_lines} transcript lines"
    )
    return f"saved {result.path.name}: {outcome}"


if __name__ == "__main__":
    raise SystemExit(main())
