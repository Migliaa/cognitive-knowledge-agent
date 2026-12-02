# 0002: Capture from sessions the author allows

- Status: accepted as direction; not in force until the PR that implements it
- Date: 2026-12-02

## Context

The author wants an agent, local or on Azure, to capture useful content on its own while working,
triggered by ActivityWatch, and also on request from a browser button. `mission.md` forbids
ActivityWatch events and anything derived from them to leave the machine, which rules out any
cloud model for content picked that way.

## Decision

- Everything stays blocked unless the author allows it, in a list of sites or parts of sites. An
  empty list sends nothing.
- A local filter without a model decides before any agent sees anything.
- From an allowed session only the page text, its address and its title may leave. ActivityWatch
  events, durations and timeline never do.
- Private browsing windows are never captured.
- A local register records everything sent.
- Captured text is written to `inbox/`; cards are made by the curator.

`mission.md` keeps its current ban until the PR that adds the filter changes it, together with
tests that show nothing outside the list leaves.

## Consequences

- An allowed site can still show sensitive data, so entries should be as narrow as the use needs.
- M1 gives sessions, site identification and removal of short visits. The list, the blocking
  filter and an interface to edit the list do not exist.
- ActivityWatch records no page text. A browser extension is the candidate to read it, and the
  choice is still open.
