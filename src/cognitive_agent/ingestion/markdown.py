import re
from collections.abc import Iterator
from typing import NamedTuple

_FENCE = re.compile(r"(?P<indent>[ \t]*)(?P<marks>`{3,}|~{3,})(?P<rest>.*)")
_HEADING = re.compile(r" {0,3}(?P<marks>#{1,6})(?:[ \t](?P<title>.*))?")
_MAX_CLOSING_EXTRA_INDENT = 3


class Heading(NamedTuple):
    level: int
    title: str


class Line(NamedTuple):
    start: int
    text: str
    is_code: bool
    heading: Heading | None


class FenceTracker:
    def __init__(self) -> None:
        self._open: tuple[str, int] | None = None

    @property
    def inside_block(self) -> bool:
        return self._open is not None

    def is_code(self, line: str) -> bool:
        """Consume a line and tell whether it is inside a block; the fences themselves are not."""
        fence = _FENCE.fullmatch(line)
        if self._open is None:
            if fence and not (fence["marks"][0] == "`" and "`" in fence["rest"]):
                self._open = (fence["marks"], len(fence["indent"]))
            return False
        marks, indent = self._open
        if (
            fence
            and fence["marks"].startswith(marks)
            and not fence["rest"].strip()
            and len(fence["indent"]) <= indent + _MAX_CLOSING_EXTRA_INDENT
        ):
            self._open = None
            return False
        return True


def parse_heading(line: str) -> Heading | None:
    match = _HEADING.fullmatch(line)
    if match is None:
        return None
    title = (match["title"] or "").strip()
    unclosed = title.rstrip("#")
    if not unclosed or unclosed[-1] in " \t":
        title = unclosed.rstrip()
    return Heading(len(match["marks"]), title)


def scan_lines(text: str) -> Iterator[Line]:
    fences = FenceTracker()
    start = 0
    for line in text.split("\n"):
        is_code = fences.is_code(line)
        yield Line(start, line, is_code, None if is_code else parse_heading(line))
        start += len(line) + 1


def first_heading_title(text: str) -> str | None:
    headings = (line.heading for line in scan_lines(text) if line.heading)
    return next((heading.title for heading in headings if heading.title), None)


def normalize_line_endings(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")
