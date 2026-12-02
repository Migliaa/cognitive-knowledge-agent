# Requirements: notes index

"Embedded text" of a section is the note title, the heading path when present, a blank line and
the section text. Paths are relative to `notes/`, in POSIX form.

## Reading

- **R1** `read_notes` reads the notes under `notes/` with the file selection, skip reasons, header
  and fallback rules of M2a (R1 to R4 and R6 of `m2a-inbox-ingestion`). Cleaning is that of M2a
  R5. A missing root raises `NotesNotFoundError`. Each file is one note identified by its path:
  two files with the same body are two notes.
- **R2** Each note is split into sections as in M2a R8 to R10, with a default limit of 4000
  characters and the same minimum of 1000 below which `ValueError` is raised.

## Embedding

- **R3** `AzureEmbedder` is built from the variables `AZURE_OPENAI_ENDPOINT`,
  `AZURE_OPENAI_API_KEY` and `AZURE_OPENAI_EMBEDDING_DEPLOYMENT`. A missing or empty variable, or
  an endpoint that is not `https`, raises `EmbeddingConfigError` that names the variable and never
  its value. It posts to `<endpoint>/openai/v1/embeddings` with the key in the `api-key` header,
  the deployment name as `model`, at most 64 texts per request, ignores proxy variables and
  follows no redirect. It returns one vector per text, in order.
- **R4** A timeout, a connection error (the connection could not be made or was dropped), HTTP 429 or a 5xx reply is tried up to three times in all,
  with a wait of 1 s before the second and 2 s before the third, then raises
  `EmbeddingUnavailableError`. Any other HTTP status, any other failure of the exchange (a broken
  protocol, an undecodable reply), a reply that is not the expected shape, or a count of vectors
  different from the count of texts raises `EmbeddingError` at once, without retries.

## Index

- **R5** A point's id is a UUID derived from the SHA-256 of the model name, the note path and the
  embedded text; the same input gives the same id on every run and any change to one of the three
  gives another. The point stores note path, title, source, date, section index, heading path,
  section text and model name, in a local on-disk Qdrant collection with cosine distance whose
  vector size is that of the first vector written.
- **R6** `sync` embeds only the sections whose id is not yet in the index, writes each batch as
  soon as it returns, deletes the points whose id no note section produces any more, and returns
  counts of added, removed and unchanged sections with the skipped files. A second `sync` on
  unchanged notes makes no embedding call. After a failure midway the finished batches stay and
  the next `sync` embeds only the rest. A change of model name replaces every point. If the new
  vectors have a size different from the collection's, `sync` raises `IndexMismatchError` and
  changes nothing. The size is compared with the collection, which the first batch of an empty
  index defines; a later batch of another size in the same run is an embedding failure, so the
  finished batches stay and the next `sync` stops at the same check. A note section whose id is held but whose source, date or section
  number changed gets its stored fields rewritten, with no embedding call.
- **R7** `rebuild` deletes the collection and runs `sync`, so that the index holds exactly the
  sections of the current notes. It works when `qdrant_data/` does not exist yet.
- **R8** `search(query, limit=5)` embeds the query and returns up to `limit` hits ordered from the
  most to the least similar, each with note path, title, source, date, section index, heading
  path, section text and score. A blank query or a limit below 1 raises `ValueError`. An index that
  does not exist or is empty gives an empty list without embedding the query. An index holding
  sections of another model than the embedder's raises `IndexMismatchError` that asks for `sync`,
  and so does a query vector of another size, which asks for `rebuild`.

## Command line

- **R9** `python -m cognitive_agent.processing` offers `sync`, `rebuild` and `search "<question>"
  [--limit N]`. Each prints its result to standard output and exits 0; a failure, including an index folder that cannot be opened, exits 1 with the
  error message on standard error and no traceback; an unknown command or missing argument exits
  2.

## Safety

- **R10** Reading notes and the index operations change no file in `notes/`, its contents or
  modification times. No error message, repr or output other than `search` hits quotes note text,
  a query or the key, and the package writes no logs. Tests make no network connection.
- **R11** `specs/mission.md` lists search questions among the data sent to Azure and states that
  note text shown to Claude Code reaches Anthropic, with ActivityWatch data still never leaving
  the machine; `specs/tech-stack.md` lists `qdrant-client` and the use of `httpx` for Azure calls.

## Out of scope

- Fields of the note format beyond `title`, `source` and `date`, filters on them, and any note
  format validation (M3, issue #13).
- Creating, updating or deleting notes (M3).
- The reading channel that an assistant uses, and any model call other than embeddings.
- Embedding the `context` of a section.
- Qdrant Cloud, Docker, or a second process using the index at the same time.
- Sign-in through Microsoft Entra ID.
- Reading `inbox/`; raw texts are not indexed.
- Measuring the quality of matches on real notes.
