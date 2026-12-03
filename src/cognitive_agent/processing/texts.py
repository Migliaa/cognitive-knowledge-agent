import hashlib
from pathlib import Path, PurePosixPath

from cognitive_agent.ingestion.inbox import SkippedFile, SkipReason, SourceFile, read_inbox
from cognitive_agent.ingestion.markdown import first_heading_title
from cognitive_agent.processing.cleaning import clean_text
from cognitive_agent.processing.models import InboxResult, InboxText
from cognitive_agent.processing.sections import split_sections

_DEFAULT_MAX_SECTION_CHARS = 8000
_SMALLEST_MAX_SECTION_CHARS = 1000


def prepare_inbox(
    root: Path = Path("inbox"), max_section_chars: int = _DEFAULT_MAX_SECTION_CHARS
) -> InboxResult:
    if max_section_chars < _SMALLEST_MAX_SECTION_CHARS:
        raise ValueError(f"max_section_chars must be at least {_SMALLEST_MAX_SECTION_CHARS}")
    scan = read_inbox(root)
    skipped = list(scan.skipped)
    files_by_body: dict[str, list[SourceFile]] = {}
    for file in scan.files:
        body = clean_text(file.body)
        if body:
            files_by_body.setdefault(body, []).append(file)
        else:
            skipped.append(SkippedFile(path=file.path, reason=SkipReason.EMPTY))
    texts = tuple(
        _build_text(body, files, max_section_chars) for body, files in files_by_body.items()
    )
    return InboxResult(
        texts=texts,
        skipped=tuple(sorted(skipped, key=lambda file: file.path)),
        duplicates=sum(len(text.files) - 1 for text in texts),
    )


def _build_text(body: str, files: list[SourceFile], max_section_chars: int) -> InboxText:
    first = files[0]
    return InboxText(
        id=hashlib.sha256(body.encode()).hexdigest(),
        source=first.source,
        date=first.date,
        title=first.title or first_heading_title(body) or PurePosixPath(first.path).stem,
        files=tuple(file.path for file in files),
        body=body,
        sections=split_sections(body, max_section_chars),
        type_hint=next((file.type_hint for file in files if file.type_hint), None),
        images=tuple(dict.fromkeys(image for file in files for image in file.images)),
    )
