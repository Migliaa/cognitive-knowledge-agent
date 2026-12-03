# Mission

## Problem

Studying and working across different tools leaves scattered notes, and loses track of both where
attention went and what was learned.

## Product

A Personal Knowledge Curator (automated personal RAG) that:

1. tracks and aggregates real work and study sessions from ActivityWatch, locally;
2. compares each new note or raw text with the knowledge already stored, then creates a note,
   updates an existing one, or discards the input as noise;
3. settles doubts on its own by comparing other sources, discards inputs of little value, and asks
   the author only as a last resort, without interrupting;
4. gives the stored knowledge to design advisors, through a local MCP server, so that they can
   propose a new design from the author's sources and decisions.

## Users

- The author, in daily use.
- Reviewers of this public repository, as a portfolio for AI Engineering internships (AI
  Solutions, AI Operations, AI Automation, AI Transformation).

## Principles

- **Privacy first.** The boundaries below are requirements.
- **Deterministic and AI layers are separate.** Collection, cleaning, deduplication and storage are
  plain Python that runs and is tested without a language model. Model-driven decisions live in
  `agent/`. Embedding calls sit behind an interface that tests can replace.
- **Measured behavior.** Deterministic code has automated tests; curator decisions have evaluations
  with recorded results, including failed cases.
- **Quiet autonomy.** Agents settle doubts themselves and write little. The author is asked only
  when a doubt touches the author's own decisions or mastered knowledge and no source settles it;
  every change stays reversible (`docs/adr/0004-quiet-agents.md`).

## Data boundaries

| Data | Leaves the machine | Committed to Git |
|---|---|---|
| ActivityWatch events and anything derived from them | Never | Never |
| Text of inbox files and curated notes | To Azure AI Foundry, for embeddings and curation | Never |
| Files to convert, such as PDFs (Phase 2) | To Azure AI Document Intelligence, for conversion | Never |
| Search questions | To Azure AI Foundry, to be embedded; in Claude Code sessions, also to Anthropic | Never |
| Embeddings and the Qdrant index | Embeddings are computed on Azure; the index stays local | Never |
| Evaluation cases | To Azure AI Foundry Evaluations | Yes, synthetic only |
| Credentials | Only to the service that issued them | Never |

Note content is therefore private from the repository but not local-only: all text that is curated
or indexed is sent to Azure. Content that must not reach a cloud service must not enter `inbox/`.
Note text that Claude Code shows, such as the search hits it runs, also reaches Anthropic. This
holds for Claude Code sessions only; any other reading channel needs its own decision.
ActivityWatch data never leaves the machine, whoever reads it.
Logs, test fixtures and published evaluation reports contain no personal data.

## Source of truth

Curated notes are local Markdown files in `notes/`, ignored by Git. The Qdrant index is derived
only from them and can be rebuilt at any time. `inbox/` is the only entry point for new content:
whatever produces a text, by hand or automatically, writes it there.
