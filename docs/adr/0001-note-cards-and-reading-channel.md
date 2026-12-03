# 0001: Note cards and how they are read

- Status: accepted
- Date: 2026-12-02
- Issues: #13 (settled here), #20 (M2d), #21 (M2e), #22 (M3)
- Amended by: 0003, which replaces the list of types and adds templates, links and images; 0004,
  which replaces approval of ambiguous cases

## Context

The roadmap designed how knowledge is written but not who reads it, and the curator writes the
note format, so both had to be decided before M3.

## Decision

**Reading channel.** A local MCP server (MCP is the protocol that programs built around a model
use to call external tools), usable by any MCP client and model. Tool logic is independent of the
transport, so a remote server stays possible; it is not planned.

**Every note is a short card**, body at most 4000 characters, which is one section of the index.
A long source is not copied into `notes/`: the card keeps what is worth remembering and where it
came from. The limit reuses the M2b section length and has not been measured on real notes.

| Field | Written by | Values |
|---|---|---|
| `category` | the author, in a word when saving; `reference` if unsaid | `known`, `study`, `reference` |
| `type` | curator | `concept`, `solved-error`, `decision`, `pattern`, `tool`, `model-behaviour`, `measurement`, `recipe` |
| `takeaway` | curator, following the author's interests | the reusable idea, pattern or tool |
| `valid_for` | optional | model, SDK or service version |
| `title`, `source`, `date` | as in M2a | |

`category` is the author's relation to the content: mastered, to be learned, or material the
assistant may reason with without assuming the author knows it. It replaces the "read by the
author" flag and the learning status proposed in #13.

**Interest profile.** A local file ignored by Git, built by the curator from a short interview and
updated in conversation, and sent to Azure with curation.

**Approval** is asked only for ambiguous or contradictory cases. Other changes are applied, listed
and reversible.

**Originals** stay in `inbox/`, are never indexed and are marked processed in the curator's record.

**Saving.** The MCP server writes into `inbox/` on request. Autonomous capture is Phase 2 (ADR
0002).

## Consequences

- A detail that the card leaves out cannot be found by search; it needs the original in `inbox/`
  or the source.
- `inbox/` grows with originals; archiving is reconsidered if its size becomes a measured problem.
- Each provider of a model connected through MCP receives the note text it asks for. `mission.md`
  is updated by the M2e PR.
- Undoing a change needs its own design, since `notes/` is not under Git.
- The interest profile is personal data sent to Azure and never committed. The M3 PR that creates
  it adds it to the data boundaries in `mission.md` and covers its ignored path in
  `tests/test_private_data_ignored.py`.

## Rejected alternatives

| Alternative | Reason |
|---|---|
| Remote MCP server now | Needs notes in the cloud, authentication and hosting, with no planned use. |
| Full text of long documents in `notes/` | The store would fill with content of which one idea matters. |
| Separate "known" and "wants to learn" fields | Two choices at every save for little gain. |
| `type` left out until a filter needs it | The curator fills it at no cost to the author. |
| Approval of every change | Too much friction in daily use. |

## Deferred

M2d, M2e and M3 serve the uses of #13 that need semantic search over notes. The others are not
scheduled:

- use 8, interview answers generated from own projects and decisions;
- use 9, items being learned brought on purpose into unrelated answers, whose list would be the
  notes with `category: study`;
- use 10, the periodic review of time spent against what was learned, which stays local and without
  a cloud model.
