# Roadmap

Each MVP milestone is one pull request with its own feature spec in
`specs/features/<milestone>-<name>/`, such as `m2a-inbox-ingestion/`. Milestone names are
independent of GitHub issue and pull request numbers.

## MVP

| Milestone | Scope | Location |
|---|---|---|
| M1 | Deterministic client for the local ActivityWatch API, with session aggregation and identification of browser sites through `aw-watcher-web` (issue #1) | `src/cognitive_agent/ingestion/` |
| M2a | Ingestion of `.md` and `.txt` files from `inbox/` with a header for source, date and title; cleaning, hash deduplication and splitting of long texts into sections | `ingestion/`, `processing/` |
| M2b | Embeddings on Azure and Qdrant index of the curated Markdown notes, with search and index rebuild | `processing/` |
| M2c | Converters that turn other formats into Markdown in `inbox/`: saved web pages locally, PDFs through Azure AI Document Intelligence | `ingestion/` |
| M2d | Note card format: category, type, takeaway and validity in the header, kept and filtered by the index (issue #20) | `processing/`, `ingestion/` |
| M2e | Local MCP server for any MCP client, to search the notes and save a text into `inbox/` (issue #21) | `src/cognitive_agent/` |
| M3a | Record of processed inbox texts and marks for duplicate texts, both reversible and resettable, without a model (issues #22 and #11) | `processing/` |
| M3b | Writing of note cards, with changes that can be undone, without a model (issue #22) | `processing/` |
| M3c | Curator agent on Azure AI Foundry SDK with RAG tool calling (create, update, discard); interest profile built by interview; CLI approval for ambiguous or contradictory cases, other changes listed and reversible (issue #22) | `src/cognitive_agent/agent/` |
| M4 | Evaluation suite of 20 to 25 synthetic edge cases | `evals/` |

M1 is fully local and deterministic, and produces no report.

Only curated notes are indexed in Qdrant. Raw texts ingested in M2 are not indexed: they are
cleaned and deduplicated for the curator. Embeddings are computed on Azure behind an interface
that tests can replace. No milestone before M3 summarizes or merges texts with a model: that is
the curator's job.

M2a keeps no state between runs, so the record of processed texts belongs to M3a. A new curator or
a failed run can then process the same texts again by resetting that record, which keeps the
duplicate marks and leaves `inbox/` and `notes/` untouched. A change of embedding model needs no
reset, because the index is rebuilt from the notes. To be reconsidered if reading the whole inbox
on every run becomes too slow.

The note format and the reading channel are decided in
`docs/adr/0001-note-cards-and-reading-channel.md`.

M3 is split into M3a, M3b and M3c. M3a needs only M2a, M3b needs M2d, and M3c needs M2b, M2e,
M3a and M3b.

Pass thresholds for M4 are written in its spec before the first evaluation run.

## Phase 2 (out of MVP scope)

- Docker packaging
- Redis caching, only if a measured bottleneck justifies it
- Chrome extension for web highlights, with a button that captures the current page
- Remote MCP server, only if an agent outside the machine needs the notes
- YouTube transcripts
- Approval through Telegram
- Header completion: when an inbox text lacks source, date or title, the curator infers them and
  writes them in the note it creates; inbox files stay unchanged
- ActivityWatch as a passive context trigger: work in sessions the author allows through an
  interface activates a capture agent, local or on Azure, that extracts relevant information
  without manual highlighting, after a validity and correctness check, and writes it to `inbox/`.
  The privacy rule is in `docs/adr/0002-capture-from-allowed-sessions.md`.

### Open questions for Phase 2

- Content capture: ActivityWatch records activity such as apps, window titles and, with its browser
  extension, URLs, but not page text. Which component reads the content?
