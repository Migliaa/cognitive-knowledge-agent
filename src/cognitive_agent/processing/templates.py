from collections.abc import Iterator
from pathlib import Path

from pydantic import ConfigDict, Field

from cognitive_agent.ingestion.inbox import (
    TYPE_HINT,
    SkippedFile,
    SkipReason,
    field_value,
    header_line,
    split_header_lines,
)
from cognitive_agent.ingestion.markdown import parse_heading
from cognitive_agent.ingestion.models import FrozenModel
from cognitive_agent.processing.cleaning import clean_text

TYPES_DIRECTORY = ".types"
TEMPLATE_SUFFIX = ".md"
_BUILTIN_DIRECTORY = Path(__file__).parent / "builtin_types"
_DESCRIPTION_KEY = "description:"
_SECTION_LEVEL = 2


class CardType(FrozenModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    name: str
    description: str = Field(repr=False)
    sections: tuple[str, ...] = Field(repr=False)


class TypesResult(FrozenModel):
    types: tuple[CardType, ...]
    skipped: tuple[SkippedFile, ...]


def read_card_types(notes_root: Path = Path("notes")) -> TypesResult:
    types = list(builtin_card_types())
    builtin_names = {card_type.name for card_type in types}
    skipped: list[SkippedFile] = []
    for path, reason in _local_templates(notes_root / TYPES_DIRECTORY):
        relative = path.relative_to(notes_root).as_posix()
        outcome = reason or _read_template(path, builtin_names)
        if isinstance(outcome, SkipReason):
            skipped.append(SkippedFile(path=relative, reason=outcome))
        else:
            types.append(outcome)
    return TypesResult(types=tuple(types), skipped=tuple(skipped))


def builtin_card_types() -> tuple[CardType, ...]:
    paths = sorted(_BUILTIN_DIRECTORY.glob(f"*{TEMPLATE_SUFFIX}"))
    parsed = (parse_template(path.stem, path.read_text(encoding="utf-8")) for path in paths)
    types = tuple(card_type for card_type in parsed if card_type is not None)
    if len(types) != len(paths) or not types:
        raise RuntimeError(f"invalid built-in card types in {_BUILTIN_DIRECTORY}")
    return types


def parse_template(name: str, content: str) -> CardType | None:
    """Read a template: a description header followed only by distinct level-2 headings."""
    if not TYPE_HINT.fullmatch(name):
        return None
    parts = split_header_lines(clean_text(content))
    if parts is None:
        return None
    header, body = parts
    lines = [line for line in header if line.strip()]
    if len(lines) != 1 or not lines[0].startswith(_DESCRIPTION_KEY):
        return None
    description = field_value((lines[0].removeprefix(_DESCRIPTION_KEY).strip(),))
    sections: list[str] = []
    for line in body.split("\n"):
        if not line.strip():
            continue
        heading = parse_heading(line)
        if heading is None or heading.level != _SECTION_LEVEL or heading.title in ("", *sections):
            return None
        sections.append(heading.title)
    if description is None:
        return None
    return CardType(name=name, description=description, sections=tuple(sections))


def render_template(card_type: CardType) -> str:
    header = f"---\n{header_line('description', card_type.description)}\n---\n"
    return header + "".join(f"\n## {section}\n" for section in card_type.sections)


def _local_templates(directory: Path) -> Iterator[tuple[Path, SkipReason | None]]:
    try:
        if directory.is_symlink() or directory.is_junction():
            yield directory, SkipReason.LINK
            return
        if not directory.is_dir():
            return
        paths = sorted(directory.iterdir())
    except OSError:
        yield directory, SkipReason.UNREADABLE
        return
    for path in paths:
        if path.suffix.lower() != TEMPLATE_SUFFIX:
            continue
        linked = path.is_symlink() or path.is_junction()
        yield path, SkipReason.LINK if linked else None


def _read_template(path: Path, builtin_names: set[str]) -> CardType | SkipReason:
    try:
        content = path.read_bytes().decode("utf-8-sig")
    except OSError:
        return SkipReason.UNREADABLE
    except UnicodeDecodeError:
        return SkipReason.INVALID_TEMPLATE
    card_type = None if path.stem in builtin_names else parse_template(path.stem, content)
    return card_type or SkipReason.INVALID_TEMPLATE
