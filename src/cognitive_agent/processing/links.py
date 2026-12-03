import re
from collections.abc import Iterator

from cognitive_agent.ingestion.markdown import FenceTracker, parse_heading

_LINK = re.compile(r"\[\[([^\[\]|#\n]+)\]\]")
_INLINE_CODE = re.compile(r"(?<![`\\])(`+)(?!`).+?(?<!`)\1(?!`)", re.DOTALL)
_CODE_PLACEHOLDER = "\n"


def note_links(body: str) -> tuple[str, ...]:
    """Give the names written as [[name]] outside code, in order and without repeats."""
    names = (
        match[1].strip()
        for block in _prose_blocks(body)
        for match in _LINK.finditer(_INLINE_CODE.sub(_CODE_PLACEHOLDER, block))
    )
    return tuple(dict.fromkeys(name for name in names if name))


def _prose_blocks(body: str) -> Iterator[str]:
    """Yield the runs of text that inline code cannot cross: paragraphs and headings."""
    fences = FenceTracker()
    block: list[str] = []
    for line in body.split("\n"):
        was_inside = fences.inside_block
        is_code = fences.is_code(line)
        is_fence = fences.inside_block != was_inside
        is_heading = not is_code and parse_heading(line) is not None
        if is_code or is_fence or is_heading or not line.strip():
            yield "\n".join(block)
            block = []
            if is_heading:
                yield line
        else:
            block.append(line)
    yield "\n".join(block)
