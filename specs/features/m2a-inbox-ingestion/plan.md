# Plan: inbox ingestion (M2a, issue #7)

## Goal

Read the `.md` and `.txt` files in `inbox/` and return clean, unique texts with their source,
date and title, split into sections when long, for the curator of M3. Fully local and
deterministic, standard library only.

## Approach

One public function, `prepare_inbox`, runs four steps on every call and keeps no state between
calls:

1. **Read** (`ingestion/inbox.py`): walk `inbox/`, select files, decode them, parse the header.
2. **Clean** (`processing/cleaning.py`): conservative normalisation of the body.
3. **Deduplicate**: the id of a text is the SHA-256 of its cleaned body; identical bodies become
   one text.
4. **Split** (`processing/sections.py`): texts over the limit are cut into sections.

Any text can be processed again by calling the function again. Remembering what was already
curated belongs to M3, in its own record that can be reset.

### Header

Optional, at the very top of the file, in both formats:

```text
---
source: https://example.com/article
date: 2026-11-30
title: Gradient descent
---
```

Only these three keys are used, each at most once, as `key: value`, with or without quotes around
the value. The date is `YYYY-MM-DD` (midnight UTC) or an ISO 8601 date and time with an offset.
Web exports often carry further keys, such as `description` or `tags` with a list below, so other
keys are ignored with their values. A misspelled key is therefore ignored too, and its fallback
applies. Read by a small parser in the module, not a YAML library: three keys do not justify a
dependency or a format that large.

Fallbacks when the header or a key is missing: source is the file path relative to `inbox/`, date
is the file's modification time in UTC, title is the first Markdown heading outside code blocks,
then the file name without extension.

### Splitting

A text whose cleaned body is at most `max_section_chars` (default 8000) is one section. A longer
one is cut at the first rule in this order that brings every piece under the limit, applied again
to pieces that are still too long:

1. before `#` headings, then `##`, down to `######`;
2. between paragraphs, packing consecutive paragraphs while they fit;
3. after sentence ends (`.`, `!`, `?`, `…` followed by whitespace), packed the same way;
4. at line breaks, then exactly at the limit.

A cut that does not fall before a heading is a **forced cut**. The section after a forced cut gets
a separate `context`: the last two sentences of the previous section, shortened from the start to
at most 300 characters. The context is not part of the section text, so the section texts joined
in order equal the cleaned body.

## Modules

All models are frozen Pydantic v2 models.

```python
# ingestion/inbox.py
class SkipReason(StrEnum): UNSUPPORTED, HIDDEN, LINK, NOT_UTF8, UNREADABLE, MALFORMED_HEADER, EMPTY
SkippedFile(path: str, reason: SkipReason)            # path relative to inbox/, POSIX form
class InboxNotFoundError(Exception)

# processing/models.py
Section(index: int, heading_path: tuple[str, ...], text: str, context: str | None)
InboxText(id: str, source: str, date: AwareDatetime, title: str, files: tuple[str, ...],
          body: str, sections: tuple[Section, ...])
InboxResult(texts: tuple[InboxText, ...], skipped: tuple[SkippedFile, ...], duplicates: int)

# processing/texts.py
def prepare_inbox(root: Path = Path("inbox"), max_section_chars: int = 8000) -> InboxResult
```

## Rejected alternatives

| Alternative | Reason |
|---|---|
| Record of seen texts in M2a | Ties ingestion to one consumer; a new curator or a rebuild could not process texts again. |
| Mandatory header | Hand-written notes would need one. |
| YAML library for the header | A new dependency and a much larger format than three keys need. |
| Overlap inside section text, or at every cut | Duplicated text the curator could write twice, and the sections no longer rebuild the body. |
| Splitting at every heading regardless of length | Tiny sections from short texts, long ones from texts without headings. |
| Length in tokens | Needs a library tied to a model. |
| Removing boilerplate, links or formatting | Can delete real content; web boilerplate is the job of whoever converts or captures pages. |
| Command-line interface | One more requirement; M3 calls the function, and the local check uses a one-line command. |

## Steps

1. Models and file selection, with skip reasons.
2. Header parser and fallbacks.
3. Cleaning.
4. Deduplication and `prepare_inbox`.
5. Splitting and context.
6. Local check on the author's machine, with `PYTHONPATH=src` because the package is not installed:
   `.venv/Scripts/python -c "from cognitive_agent.processing.texts import prepare_inbox; r = prepare_inbox(); print(len(r.texts), r.duplicates, [(s.path, s.reason) for s in r.skipped])"`.
   The PR states only whether the counts matched the files in `inbox/`.

`TESTS.md` gets the properties of this feature, proposed to the user, before the first test.

## Risks

- Sentence detection by punctuation cuts after abbreviations such as "e.g. ". Only cut points and
  contexts move; no text is lost.
- File links and directory junctions are tested on Windows, where both can be created without
  administrator rights on the author's machine.

## Open questions

- Whether M3 needs a text's original header values when a duplicate came from two sources; for now
  the first file in path order wins and `files` lists them all.
