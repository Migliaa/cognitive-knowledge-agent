import unicodedata

from cognitive_agent.ingestion.markdown import FenceTracker, normalize_line_endings

_REMOVE_INVISIBLE = str.maketrans("", "", "\u200b\u200c\u200d\u2060\ufeff")


def clean_text(text: str) -> str:
    fences = FenceTracker()
    kept: list[str] = []
    after_blank = False
    for line in normalize_line_endings(text).split("\n"):
        normalized = unicodedata.normalize("NFC", line.translate(_REMOVE_INVISIBLE))
        # NFC can turn other characters into backticks, so fences are read after it.
        with_invisibles = unicodedata.normalize("NFC", line)
        if fences.is_code(with_invisibles if fences.inside_block else normalized):
            kept.append(line)
            after_blank = False
            continue
        stripped = normalized.rstrip()
        if not stripped:
            after_blank = bool(kept)
            continue
        if after_blank:
            kept.append("")
            after_blank = False
        kept.append(stripped)
    return "\n".join(kept)
