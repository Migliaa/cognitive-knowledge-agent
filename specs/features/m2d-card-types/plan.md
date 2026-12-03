# Plan: card types, card writing with undo and index filters (M2d, issue #20)

## Goal

Give notes and inbox texts the fields and card types of ADR 0001 and ADR 0003, and the operations
that write cards, templates and images so that every change can be undone. Deterministic, no model,
no new dependency.

## Approach

### Reading

The M2a header parser stays in `ingestion/inbox.py` and also hands over the raw lines of
`category`, `type`, `takeaway` and `valid_for`. `processing/notes.py` validates them strictly,
`processing/texts.py` reads `category` leniently.

A template is a Markdown file whose name is the type and whose level-2 headings are the sections,
with a `description` header saying what the type is for. The nine built-in ones are in
`processing/builtin_types/`, local ones in `notes/.types/`, both read by one parser.

| Type | Sections |
|---|---|
| `concept` | What it is, How it works, When it matters, Limits |
| `pattern` | Problem, Solution, When to use it, When not, Cost |
| `tool` | What it solves, Alternatives and when to choose it, Limits, Price |
| `architecture` | Problem and constraints, Components and roles, Links, Choices and tradeoffs, What breaks without each part |
| `decision` | Context, Options, Choice, Reason, Consequences |
| `solved-error` | Exact message, Cause, Fix, Version |
| `recipe` | Goal, Prerequisites, Steps, How to check |
| `observation` | What, Conditions, Result, Date and version |
| `note` | none |

### Writing

A change is one call that takes a list of operations (new card, updated card, new template, new
image). All are validated against the notes as they would be afterwards, then written together, and
undone together.

Each change has a folder in `local/changes/` with a JSON manifest and the bytes of every touched
file before and after. It is written before the notes are touched, so a run killed halfway can
still be undone: undo accepts each file in either of its two states. History is never pruned.

## Modules

```python
# processing/templates.py
class CardType(FrozenModel)       # name, description, sections
def read_card_types(notes_root) -> TypesResult        # types, skipped

# processing/links.py
def note_links(body) -> tuple[str, ...]

# processing/cards.py
class Card(FrozenModel)           # name, title, source, date, type, body, category, takeaway, valid_for
class CreateCard, UpdateCard, CreateTemplate, AddImage
class InvalidChangeError(Exception)

# processing/changes.py
class UnknownChangeError, UndoRefusedError, ChangeError

class NoteStore:
    def __init__(self, notes_root=Path("notes"), directory=Path("local/changes")) -> None
    def apply(self, operations: Sequence[Operation]) -> Change
    def changes(self) -> tuple[Change, ...]
    def undo(self, change_id: str) -> None
```

## Rejected alternatives

| Alternative | Reason |
|---|---|
| Undo of one file at a time | Cards of one group would keep links and images that are gone; the author chose whole changes. |
| All template sections required | The curator would fill sections the source says nothing about; the author chose a subset. |
| No section check | Cards of one type would drift apart. |
| `notes/` under a Git repository of its own | Needs Git calls and conflict handling for what two copies per file solve. |
| Reverse patches instead of full copies | Cards are at most a few thousand characters. |
| Built-in templates as Python constants | Local templates are files; one format and one parser serve both. |
| Checking that links resolve | A card may name one that is written later. |
| Command line for `changes` and `undo` | Nothing writes before M3b, which lists changes to the author. |
| Splitting reading and writing into two issues | The author asked for fewer, cohesive pull requests, and the writer validates with the reader. |

## Steps

1. Propose the properties for `TESTS.md` to the user.
2. Header fields in notes and `category` in inbox texts.
3. Built-in and local templates.
4. Links, embedded text, payload, filters and command line.
5. Card validation and the four operations.
6. Change history and undo.
7. Update the storage section of `tech-stack.md`; add `INVALID_TEMPLATE` to the skip reasons.

## Risks

- A note with `category`, `type`, `takeaway` or `valid_for` already used with another meaning is
  skipped and leaves the index at the next `sync`, which reports it.
- Adding or editing a `takeaway` embeds the sections of that note again.
- A broken local template makes the notes of its type skipped until it is fixed.
- History grows with every change and holds note text; it stays in `local/`.
- One process writes at a time; a file edited between validation and writing is overwritten, with
  the version read at validation as the only copy.

## Open questions

None.
