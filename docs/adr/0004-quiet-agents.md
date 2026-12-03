# 0004: Agents that resolve doubts on their own

- Status: accepted
- Date: 2026-12-03
- Amends: 0001 (approval) and 0003 (uncertain diagram links)
- Issues: #22 (M3b), #32 (M5)

## Context

ADR 0001 asks the author to approve ambiguous or contradictory cases, and ADR 0003 adds uncertain
links in a diagram. The author wants the curator and the design advisors to interrupt as little as
possible: they should settle doubts themselves, and drop a resource of little value rather than
ask about it.

## Decision

- **Settle, then drop, then ask.** An agent in doubt first compares other sources: the stored cards,
  the rest of the inbox text, the transcript. If the doubt remains and the resource is of little
  value, it discards it. It asks the author only when the doubt remains and touches the author's
  own knowledge: a `decision` card, or a card with `category: known`.
- **Uncertainty is written, not asked.** A diagram link that stays uncertain is drawn as uncertain
  in the card's Mermaid and named in the text.
- **No interruption during a run.** Questions are collected in one local list that the author reads
  when they choose; the text they concern waits there, and the run goes on. No prompts, pop-ups or
  notifications.
- **Little output.** A run prints one summary line. The full list of changes, each reversible, is
  kept in a local file.
- **Advisors** answer briefly, search further cards before asking, and ask only for a constraint of
  the problem that changes the design.

## Consequences

- The curator decides more on its own, so its errors weigh more: M4 measures wrong discards and
  wrong updates, and every change stays reversible.
- A discarded resource stays in `inbox/` and in the list of changes, so a wrong discard can be
  undone.
- Claude Code and other clients follow their own behaviour; the M2e tool descriptions ask them to
  follow these rules, without a guarantee.

## Rejected alternatives

| Alternative | Reason |
|---|---|
| Approval of ambiguous or contradictory cases (0001) | Too many interruptions for the author. |
| Interactive approval at the end of each run | It still interrupts; a list read at will does not. |
| Never asking | A contradiction of the author's own decisions must not be settled by a model alone. |
