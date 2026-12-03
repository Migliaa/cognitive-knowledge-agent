# Tech Stack

A dependency not listed here needs an update to this file in the PR that adds it.

## Core

- Python 3.12+
- `httpx` for HTTP, `pydantic` v2 for data models and validation
- `pytest`, `ruff`, `mypy` (strict), with `types-requests` for its types

## Sources

- ActivityWatch local REST API, `http://localhost:5600/api/0/`
- Local files in `inbox/` at the repository root, ignored by Git
- YouTube subtitles through `youtube-transcript-api`, only for the `capture` command, with
  `requests`, which the library uses, to set a timeout and recognise connection errors

New producers of content, such as a capture agent, write files to `inbox/` instead of adding a
source, so processing and the agent do not change.

## Storage

- Curated notes: local Markdown files in `notes/` (source of truth)
- Vector database: Qdrant in local on-disk mode through `qdrant-client`, stored in `qdrant_data/`,
  with a later path to Docker or Qdrant Cloud. Moving to Qdrant Cloud would change the data boundaries in `mission.md`.
- Card types: built-in templates in `processing/builtin_types/`, local ones in `notes/.types/`;
  images in `notes/figures/`
- Record of processed texts and duplicate marks: two JSON files of text ids in `local/record/`
- History of note changes: one folder per change in `local/changes/`, with a JSON manifest and the
  bytes of each file before and after, never pruned
- `inbox/`, `notes/`, `qdrant_data/` and `local/` sit at the repository root and are ignored by Git;
  `tests/test_private_data_ignored.py` enforces it.

## Reading channel

- MCP server over stdio on the official `mcp` SDK, in `server/`; it needs `COGNITIVE_AGENT_HOME`,
  the folder holding `notes/`, `inbox/` and `qdrant_data/`

## AI

- Curator agent: Azure AI Foundry SDK, with tool calling over the RAG
- Embeddings: a model hosted on Azure AI Foundry, called with `httpx` (no Azure SDK)
- PDF conversion (Phase 2): Azure AI Document Intelligence, which returns Markdown with formulas
- Evaluations: Azure AI Foundry Evaluations

Exact packages and models are chosen in the feature spec that first needs them.

## Human in the loop

Interactive approval in the CLI. Telegram is a Phase 2 candidate.

## Excluded from the MVP

| Technology | Reason |
|---|---|
| Redis | No measured bottleneck. Semantic caching is reconsidered in Phase 2 if one appears. |
| Docker | Local Qdrant and a virtual environment are enough to run the MVP. Packaging is Phase 2. |
| Kubernetes | A single-user local application has nothing to orchestrate. |
| Databricks | The data volume of one person's notes does not need a data platform. |
| n8n | Approval happens in the CLI, so no external workflow engine is needed. |
