# Plan: record of processed texts and duplicate marks (M3a, issues #22 and #11)

## Goal

Remember which inbox texts the curator has already processed and which ones repeat another text in
different words, so that a run offers only what is left. Both memories can be undone and reset
without touching `inbox/` or `notes/`. Local, deterministic, no model.

## Approach

A new module, `processing/record.py`, keeps two independent files of text ids (the SHA-256 ids of
M2a) in `local/record/`, which Git already ignores:

- `processed.json`: a JSON array of ids;
- `duplicates.json`: a JSON object from duplicate id to original id.

Every call reads the files it needs, so nothing is cached and deleting a file by hand resets it. A
write goes to a temporary file in the same directory, which then replaces the old one, so an
interrupted write leaves the previous content.

### Pending texts

A text of the inbox is **hidden** when it has a duplicate mark and its original is in the inbox. It
is **pending** when it is neither processed nor hidden. Chains of marks are allowed and loops are
refused, so following the marks from a hidden text always ends at a text that is in the inbox and
not hidden.

When an original is edited or removed, its id disappears and its duplicates are offered again. The
marks stay and apply again if the same content returns.

### Reset

Resetting the processed marks, for a new curator or after a failed run, keeps the duplicate marks.
These have their own reset. A change of embedding model needs neither, because the index of M2b is
rebuilt from `notes/`.

## Modules

```python
# processing/record.py
class RecordError(Exception)          # a record file that cannot be read, understood or written
class UnknownTextError(Exception)     # a mark for an id that is not in the inbox
class DuplicateMarkError(Exception)   # a mark on itself, closing a loop, or replacing another

class InboxRecord:
    def __init__(self, directory: Path = Path("local/record")) -> None
    def pending(self, inbox: InboxResult) -> tuple[InboxText, ...]
    def processed(self) -> frozenset[str]
    def duplicates(self) -> dict[str, str]              # duplicate id -> original id
    def mark_processed(self, inbox: InboxResult, text_id: str) -> None
    def mark_duplicate(self, inbox: InboxResult, duplicate_id: str, original_id: str) -> None
    def unmark_processed(self, text_id: str) -> None
    def unmark_duplicate(self, duplicate_id: str) -> None
    def reset_processed(self) -> None
    def reset_duplicates(self) -> None
```

The tools of M3b bind the record and the inbox result of the run, so the model passes only ids.

## Rejected alternatives

| Alternative | Reason |
|---|---|
| One reset for both kinds of mark | Duplicate judgments would have to be paid for again; the author chose to keep them. |
| One file for both kinds | A reset would rewrite it, and a damaged file would lose both. |
| SQLite | Two small sets of ids read whole; JSON can be inspected and deleted by hand. |
| Marks in file headers, or moving duplicates to a folder | Inbox files stay unchanged. |
| Keeping a duplicate hidden when its original disappears | Content could stop reaching the curator without anyone knowing. |
| Moving a mark to the new id of an edited original | Ids come from content, and the new text may no longer cover the duplicate. |
| Module in `ingestion/`, as proposed in #11 | It needs the texts and ids of `processing/`, which already imports `ingestion/`. |
| Command-line interface | Nothing writes the record before M3b. |

## Steps

1. Errors, reading and validation of the two files, atomic write.
2. Processed marks and `pending`.
3. Duplicate marks, loop check and hidden texts.
4. Unmark and reset.
5. Add `local/record/` to the storage section of `tech-stack.md`.

`TESTS.md` gets the properties of this feature, proposed to the user, before the first test.

The pull request closes #11, because `archive` and `restore` stay deferred as recorded in ADR 0001,
and leaves #22 open for the curator (M3b); card writing moved to M2d.

## Risks

- A change to the cleaning rules of M2a changes ids: all texts become pending and old marks match
  nothing. No content is lost.
- The id covers the body only, so a change to the header alone does not offer a text again.
- A wrong duplicate mark survives `reset_processed`; it is removed by `unmark_duplicate` or
  `reset_duplicates`.
- One process writes the record at a time; two concurrent runs could lose a mark.

## Open questions

- Whether the record must also say what happened to each processed text (note created, updated or
  discarded). To settle in the M2d or M3b spec; nothing in M3a depends on it.
