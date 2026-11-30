import re
from bisect import bisect_left, bisect_right
from collections.abc import Iterator, Sequence
from itertools import pairwise
from typing import NamedTuple

from cognitive_agent.ingestion.markdown import Heading, Line, scan_lines
from cognitive_agent.processing.models import Section

_SENTENCE_END = re.compile(r"[.!?\u2026]\s+")
_HEADING_LEVELS = range(1, 7)
_CONTEXT_SENTENCES = 2
_CONTEXT_MAX_CHARS = 300


class _Rule(NamedTuple):
    cuts: Sequence[int]
    packs_pieces: bool


def split_sections(body: str, max_chars: int) -> tuple[Section, ...]:
    lines = tuple(scan_lines(body))
    headings = [(line.start, line.heading) for line in lines if line.heading]
    heading_starts = {start for start, _ in headings}
    spans = list(_split(0, len(body), _rules(body, lines), max_chars))
    paths = _heading_paths([start for start, _ in spans], headings)
    sections: list[Section] = []
    for (start, end), path in zip(spans, paths, strict=True):
        forced = bool(sections) and start not in heading_starts
        sections.append(
            Section(
                index=len(sections),
                heading_path=path,
                text=body[start:end],
                context=_context(sections[-1].text) if forced else None,
            )
        )
    return tuple(sections)


def _rules(body: str, lines: Sequence[Line]) -> tuple[_Rule, ...]:
    """Cut positions, from the most to the least preferred."""
    before_headings = tuple(
        _Rule(
            [line.start for line in lines if line.heading and line.heading.level == level],
            packs_pieces=False,
        )
        for level in _HEADING_LEVELS
    )
    paragraphs = [
        line.start
        for previous, line in pairwise(lines)
        if line.text.strip() and not previous.text.strip() and not previous.is_code
    ]
    line_starts = [line.start for line in lines]
    sentences = [
        match.end()
        for match in _SENTENCE_END.finditer(body)
        if not lines[bisect_right(line_starts, match.start()) - 1].is_code
    ]
    return (
        *before_headings,
        _Rule(paragraphs, packs_pieces=True),
        _Rule(sentences, packs_pieces=True),
        _Rule(line_starts, packs_pieces=True),
    )


def _split(start: int, end: int, rules: Sequence[_Rule], limit: int) -> Iterator[tuple[int, int]]:
    if end - start <= limit:
        yield start, end
        return
    for number, rule in enumerate(rules):
        cuts = rule.cuts[bisect_right(rule.cuts, start) : bisect_left(rule.cuts, end)]
        if not cuts:
            continue
        boundaries = [start, *cuts, end]
        pieces = _pack(boundaries, limit) if rule.packs_pieces else pairwise(boundaries)
        for piece_start, piece_end in pieces:
            yield from _split(piece_start, piece_end, rules[number + 1 :], limit)
        return
    for piece_start in range(start, end, limit):
        yield piece_start, min(piece_start + limit, end)


def _pack(boundaries: Sequence[int], limit: int) -> Iterator[tuple[int, int]]:
    """Join consecutive pieces while they fit; one that is too long stays alone."""
    piece_start = boundaries[0]
    for previous, boundary in pairwise(boundaries):
        if boundary - piece_start > limit and previous > piece_start:
            yield piece_start, previous
            piece_start = previous
    yield piece_start, boundaries[-1]


def _heading_paths(
    starts: Sequence[int], headings: Sequence[tuple[int, Heading]]
) -> Iterator[tuple[str, ...]]:
    enclosing: list[Heading] = []
    reached = 0
    for start in starts:
        while reached < len(headings) and headings[reached][0] <= start:
            heading = headings[reached][1]
            while enclosing and enclosing[-1].level >= heading.level:
                enclosing.pop()
            enclosing.append(heading)
            reached += 1
        yield tuple(heading.title for heading in enclosing if heading.title)


def _context(previous: str) -> str | None:
    text = previous.rstrip()
    sentence_starts = [0, *(match.end() for match in _SENTENCE_END.finditer(text))]
    last_sentences = text[sentence_starts[-_CONTEXT_SENTENCES:][0] :]
    return last_sentences[-_CONTEXT_MAX_CHARS:].strip() or None
