# 0003: Card types, diagram capture and design advice

- Status: accepted
- Date: 2026-12-02
- Extends: 0001 (note cards and reading channel)
- Amended by: 0004, for uncertain diagram links
- Issues: #31 (M2c), #20 (M2d), #21 (M2e), #22 (M3b), #32 (M5)

## Context

The author wants to keep the system design diagrams met while studying, mostly in videos, and to
ask an assistant for advice when designing something new: the assistant should combine the
author's sources and decisions into a new design, and draw it. ADR 0001 fixed one card format for
every note, and the roadmap planned converters for PDFs and saved web pages, which do not reach
diagrams shown in a video.

## Decision

**Knowledge is text; images are evidence.** A model reasons on components, their roles, their
links and the reasons behind them, which an image alone does not give and an embedding model does
not read. A diagram becomes a card whose links are written in Mermaid (a syntax that describes a
diagram as text); the image stays next to the card, is not indexed, and serves to check or redo the
extraction and to show the author the original when an explanation is not enough.

**The reason comes from what the speaker says.** For a video, the capture keeps the full
transcript from its public subtitles, the minute given in the link and the author's screenshot.
The curator reads all of it and centres the card on that minute. Without subtitles, the author's
note is the only reason.

**Card types.** Each `type` has a template: the sections its body fills.

| Type | Content | Sections |
|---|---|---|
| `concept` | an idea explained | what it is, how it works, when it matters, limits |
| `pattern` | a reusable solution | problem, solution, when to use it, when not, cost |
| `tool` | a product, library or service | what it solves, alternatives and when to choose it, limits, price |
| `architecture` | a whole system | problem and constraints, components and roles, links (Mermaid), choices and tradeoffs, what breaks without each part |
| `decision` | a choice in one of the author's projects | context, options, choice, reason, consequences |
| `solved-error` | an error already fixed | exact message, cause, fix, version |
| `recipe` | commands or configuration already worked out | goal, prerequisites, steps, how to check |
| `observation` | a verified fact that expires with a version: model behaviour, a measurement | what, conditions, result, date and version |
| `note` | content that fits no other type | free |

`observation` replaces `model-behaviour` and `measurement` of 0001, which share one structure.
Built-in templates live in the repository. The curator may create a new type when none fits: it
writes the template in a local folder, and the creation is listed and reversible like any other
change it applies.

**Links between cards.** A card names another card in its body, so an `architecture` card points
to its `pattern` and `tool` cards. An assistant follows these links to connect sources, without a
graph database.

**Two roles around the notes.** The curator (M3b) decides what the cards say. Design advisors only read, through
the local MCP server: Claude Code, an agent of the author's on Azure, or any other client. The
server stays deterministic and the same for all of them.

## Consequences

- M2c captures a video moment instead of converting PDFs and web pages, which move to Phase 2.
- M2d reads the allowed types from the templates instead of a fixed list.
- M2d also writes cards, templates and images, with undo, since it owns the format; the former
  M3b and M3c become M2d and M3b.
- M2e adds reading a card with the cards it links, and returning its images so that an advisor
  can show them to the author.
- M3b needs a model that reads images; an uncertain link in a diagram, such as the direction of an
  arrow, is an ambiguous case and asks the author.
- New data flows, each written into `mission.md` by the PR that starts it: YouTube sees which
  videos are captured (M2c); images reach Azure with curation (M3b); images returned by M2e reach
  the provider of the connected client, Anthropic in Claude Code sessions (M2e); the M5 agent is a
  new reading channel that keeps note text and images within Azure (M5).
- The library that reads subtitles is not an official API and may stop working.
- Free creation of types can produce near-duplicate types; the list of changes is where the author
  sees them. M4 measures how often the curator picks the right type.
- Whether a vision model on Azure transcribes the author's diagrams faithfully, and whether cards
  are enough for useful design advice, is not measured yet.

## Rejected alternatives

| Alternative | Reason |
|---|---|
| Images as the stored knowledge, with a description | Not searchable and not combinable; the reason behind the design is lost. |
| Mermaid without the image | A wrong arrow could not be checked or extracted again. |
| PDF and web page converters first | The author's diagrams come from videos. |
| Downloading the video to extract frames | Heavier, and not needed while the author takes the screenshot. |
| One fixed type list | The author wants the curator to recognise new kinds of content. |
| Only `architecture` and a free card | Recognising the type is the costly part and is needed anyway. |
| A dedicated design agent before the curator | It would find few cards to work with. |
