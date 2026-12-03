import re
from collections.abc import Iterator

from cognitive_agent.ingestion.markdown import FenceTracker, parse_heading

_LINK = re.compile(r"\[\[([^\[\]|#\n]+)\]\]")
_INLINE_CODE = re.compile(
    r"(?<![`\\])(?P<escaped>(?:\\\\)*)(?P<marks>`+)(?!`).+?(?<!`)(?P=marks)(?!`)", re.DOTALL
)
_CODE_PLACEHOLDER = r"\g<escaped>\n"
_LIST_ITEM = re.compile(r"\s*(?:[-*+]|\d{1,9}[.)])(?:\s|$)")
_CODE_INDENT = 4


def note_links(body: str) -> tuple[str, ...]:
    """Give the names written as [[name]] outside code, in order and without repeats."""
    names = (
        match[1].strip()
        for block in _prose_blocks(body)
        for match in _LINK.finditer(_INLINE_CODE.sub(_CODE_PLACEHOLDER, block))
    )
    return tuple(dict.fromkeys(name for name in names if name))


def _is_indented(line: str) -> bool:
    expanded = line.expandtabs(_CODE_INDENT)
    return len(expanded) - len(expanded.lstrip()) >= _CODE_INDENT


def _prose_blocks(body: str) -> Iterator[str]:
    """Yield the prose runs that inline code cannot cross: paragraphs and headings."""
    fences = FenceTracker()
    block: list[str] = []
    in_list = False
    for line in body.split("\n"):
        if not fences.inside_block and not block and not in_list and _is_indented(line):
            continue
        was_inside = fences.inside_block
        is_code = fences.is_code(line)
        is_fence = fences.inside_block != was_inside
        is_heading = not is_code and parse_heading(line) is not None
        if not is_code and line.strip():
            starts_item = _LIST_ITEM.match(line) is not None
            in_list = starts_item or (in_list and (bool(block) or line[0].isspace()))
        if is_code or is_fence or is_heading or not line.strip():
            yield "\n".join(block)
            block = []
            if is_heading:
                yield line
        else:
            block.append(line)
    yield "\n".join(block)
