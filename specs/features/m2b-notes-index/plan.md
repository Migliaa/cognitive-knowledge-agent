# Plan: notes index (M2b)

## Goal

Make the curated notes in `notes/` searchable by meaning: read them, compute embeddings on Azure,
keep them in a local Qdrant index, and answer a question with the closest note sections. The index
is derived from the notes only, can be brought up to date by embedding just what changed, and can
be rebuilt from scratch. The curator of M3 and a later reading channel call the same functions;
a small command-line tool lets the author try the search on hand-written notes before M3 exists.

## Approach

Three parts behind plain functions, none of which knows the others' internals:

1. **Read notes** (`processing/notes.py`): the reading, header and cleaning rules of M2a, applied
   to `notes/`. A note is a file, identified by its path; two notes with the same body stay two
   notes, unlike inbox texts. Each note is split into sections with `split_sections`, at most
   4000 characters by default (shorter than the inbox default, which leaves margin under the
   8192-token limit of the model and gives sharper matches).
2. **Embed** (`processing/embedding.py`): an `Embedder` interface that tests replace, and the
   Azure implementation that posts to the Foundry endpoint with `httpx`.
3. **Index** (`processing/index.py`): Qdrant in local on-disk mode in `qdrant_data/`, one
   collection, cosine distance.

### What is embedded

For each section: the note title, the heading path when present, a blank line, then the section
text. The `context` that M2a adds after a forced cut is not embedded; it is for a reader of the
text, not for matching. The header is read only for `title`, `source` and `date`, as in M2a;
other keys are ignored, so the note format of issue #13 can grow later without a change here.

### Point identity and sync

A point's id is a UUID derived from the SHA-256 of the embedding model name, the note path and the
embedded text. A section that has not changed keeps its id even when sections before it appear or
disappear, and the index itself is the record of what was already embedded, with no second file.
`sync` reads the notes, lists the ids the index should hold, lists those it holds, embeds the
missing ones in batches of at most 64 texts, writes each batch as soon as it returns, and deletes
the ids no longer wanted. An interrupted run leaves the finished batches in place, and the next
`sync` continues from the rest. Changing the model name changes every id, so the next `sync`
replaces the whole index by itself; if the new model returns vectors of another size than the
collection holds, `sync` stops and asks for `rebuild`, which deletes the collection and syncs.

A point's payload: note path, title, source, date, section index, heading path, section text and
model name. Search returns these fields plus the similarity score. The id does not carry source,
date or section number, so `sync` also rewrites the payload of a held point whose fields differ
from the notes, without embedding.

### Azure access

The endpoint, key and deployment name come from `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`
and `AZURE_OPENAI_EMBEDDING_DEPLOYMENT`. The request is `POST <endpoint>/openai/v1/embeddings` with
the `api-key` header and the deployment name as `model`. Only `https` endpoints are accepted, no
redirect is followed and environment proxies are ignored, so the key goes only where the endpoint
variable points. The model is configuration: the author uses `text-embedding-3-small` for tests,
and a switch to `text-embedding-3-large` is a variable change followed by `sync`.

Failures: a timeout, a connection error, HTTP 429 or a 5xx reply is tried up to three times in
all, waiting 1 s and then 2 s; the wait is a function the tests replace. Any other error, a reply
that is not the expected shape, or a different number of vectors than texts is raised at once.
Error messages carry the HTTP status and a fixed description, never note text, the key or the
response body.

### Command line

`python -m cognitive_agent.processing` with `sync`, `rebuild` and `search "<question>" [--limit N]`
(default 5). It prints counts for `sync` and `rebuild` and one block per hit for `search`. The
author does not run it by hand; Claude Code does, and then the printed note text reaches
Anthropic. The author accepts this for Claude Code sessions, and the PR records it in
`mission.md`. Any other reading channel (issue #13) still needs its own decision.

### Data boundaries

Search questions are sent to Azure to be embedded, like note text. `mission.md` lists inbox files
and curated notes but not queries, and says nothing of Claude Code, so the PR adds a row for the
queries and a statement that note text shown to Claude Code, such as search hits it runs, reaches
Anthropic. ActivityWatch data stays excluded. `tech-stack.md` gets `qdrant-client`, and a line
that Azure is called with `httpx`.

## Modules

```python
# processing/notes.py
Note(path: str, title: str, source: str, date: UtcDatetime, sections: tuple[Section, ...])
NotesResult(notes: tuple[Note, ...], skipped: tuple[SkippedFile, ...])
class NotesNotFoundError(Exception)
def read_notes(root: Path = Path("notes"), max_section_chars: int = 4000) -> NotesResult

# processing/embedding.py
class Embedder(Protocol):
    model: str
    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...
class AzureEmbedder:  # from_environment(), wait: Callable[[float], None]
class EmbeddingError(Exception); EmbeddingConfigError; EmbeddingUnavailableError

# processing/index.py
SearchHit(path, title, source, date, section_index, heading_path, text, score)
SyncReport(added: int, removed: int, unchanged: int, skipped: tuple[SkippedFile, ...])
class IndexMismatchError(Exception)
class NotesIndex:  # NotesIndex(directory: Path, embedder: Embedder)
    def sync(self, notes_root: Path = Path("notes")) -> SyncReport
    def rebuild(self, notes_root: Path = Path("notes")) -> SyncReport
    def search(self, query: str, limit: int = 5) -> list[SearchHit]
```

## Rejected alternatives

| Alternative | Reason |
|---|---|
| Rebuild only | Cost and time grow with the number of notes even when one changes, and M3 will change notes after every approval. |
| Fix the note format now (type, read or not, valid for) | The curator that writes the notes does not exist yet; a format chosen first is likely to be redone. Issue #13 settles it before the M3 spec. |
| Ids from path and section number | Inserting a section shifts every later id and forces needless embeddings. |
| A separate file of fingerprints | A second state that can drift from the index; the ids already carry the fingerprint. |
| One vector per note | Long notes lose detail and a hit cannot point to the passage. |
| `openai` package with Entra ID sign-in | Two new dependencies and a role assignment; the author already holds a key and only `httpx` is needed for one endpoint. |
| Reuse of `prepare_inbox` | It merges identical bodies, which would drop a note from the index. |

## Steps

1. Document change: `mission.md` row, `tech-stack.md` lines, and the failing-first TESTS.md
   properties proposed to the author.
2. `read_notes`, reusing the M2a reader and cleaner.
3. `Embedder` and `AzureEmbedder` against a mocked transport: batching, retries, errors, config.
4. `NotesIndex`: point ids, `sync`, `rebuild`, `search`, with a fake embedder and a temporary
   directory.
5. Command line.
6. Local check on the author's machine with three invented notes in `notes/` and the real
   deployment: `sync` twice, then `search`. The PR states only whether the second `sync` made no
   embedding call and whether the expected note ranked first.

`TESTS.md` gets the properties of this feature, proposed to the author, before the first test.

## Risks

- Qdrant local mode locks the directory: the command line and a running M3 cannot hold the index
  at once. To be solved in M3 if it matters.
- The wait between attempts is a real `time.sleep()` inside one function of `embedding.py`, behind
  the replaceable `wait` argument that tests inject. `AGENTS.md` and the edit hook allow `sleep()`
  there and nowhere else, and the hook also reports `Event().wait()`, so the pause cannot be
  disguised. A test lists every `sleep()` in `src/` and `tests/`.
- A section of 4000 characters of code or numbers can exceed the token limit of an input; the
  request then fails with a clear error and the section length can be lowered.
- Quality of matches on the author's real notes is not measured here; M4 measures the curator,
  not the search.

## Open questions

- Which reading channel calls `search` (issue #13). The functions do not depend on the answer.
- Whether the index should offer filters on note type or age once the note format exists.
