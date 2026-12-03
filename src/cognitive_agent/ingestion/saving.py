from datetime import UTC, datetime
from itertools import count
from pathlib import Path

from cognitive_agent.ingestion.inbox import header_line, is_one_line
from cognitive_agent.ingestion.markdown import normalize_line_endings
from cognitive_agent.processing.cleaning import clean_text
from cognitive_agent.processing.models import Category

MAX_TEXT_CHARS = 200_000


class SaveError(Exception):
    pass


def save_text(inbox: Path, text: str, title: str, source: str, category: str) -> str:
    """Write the text as one new file of the inbox and give its name."""
    moment = datetime.now(UTC)
    content = _file_content(text, title.strip(), source.strip(), category, moment)
    try:
        if inbox.is_symlink() or inbox.is_junction():
            raise SaveError("inbox/ is a link, so nothing is written into it")
        if not inbox.is_dir():
            raise SaveError("the inbox/ folder is missing in COGNITIVE_AGENT_HOME")
        return _write_new(inbox, f"saved-{moment:%Y%m%d-%H%M%S}", content)
    except OSError:
        raise SaveError("the text could not be written to inbox/") from None


def _file_content(text: str, title: str, source: str, category: str, moment: datetime) -> bytes:
    for name, value in (("title", title), ("source", source)):
        if not is_one_line(value):
            raise SaveError(f"the {name} must be one non-blank line")
    if category not in Category:
        raise SaveError(f"the category must be one of: {', '.join(Category)}")
    if len(text) > MAX_TEXT_CHARS:
        raise SaveError(f"the text must not be longer than {MAX_TEXT_CHARS} characters")
    if not clean_text(text):
        raise SaveError("the text must not be blank")
    header = [
        header_line("title", title),
        header_line("source", source),
        header_line("date", moment.isoformat(timespec="seconds")),
        header_line("category", category),
    ]
    content = "\n".join(["---", *header, "---", normalize_line_endings(text)])
    try:
        return content.encode()
    except UnicodeEncodeError:
        raise SaveError("the title, source or text is not valid text") from None


def _write_new(folder: Path, stem: str, content: bytes) -> str:
    for number in count(1):
        path = folder / (f"{stem}.md" if number == 1 else f"{stem}-{number}.md")
        try:
            stream = path.open("xb")
        except FileExistsError:
            continue
        complete = False
        try:
            with stream:
                stream.write(content)
            complete = True
        finally:
            if not complete:
                path.unlink(missing_ok=True)
        break
    return path.name
