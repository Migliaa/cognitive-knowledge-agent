# M2e plan: local MCP server

## Approach

A local stdio server on the official `mcp` SDK (2.3.0: `MCPServer`, in-process `Client`), the
same for every client. It is a thin adapter: tool logic is plain functions over `ingestion/` and
`processing/`, so another transport would be a second entry point.

| Decision | Choice | Rejected, and why |
|---|---|---|
| Index freshness | A search uses the index as it is; the author runs `sync`. | Syncing before a search: a client's question could send changed notes to Azure, and a read would write the index. |
| Transport | stdio | Network transport: needs authentication and has no planned use (ADR 0001). |
| Where files are | One required `COGNITIVE_AGENT_HOME` | The working folder: each client starts the server from its own. |
| Reading cards | From the Markdown files at each call | From the index: it holds sections, may be stale and has no images. |

## Key choice for the PR description

Requested by the author: list it among the architecture choices of the pull request. The MCP
server exposes no function that modifies or deletes anything, so that an external agent's mistake
cannot damage the stored knowledge; its only write adds a new file to `inbox/`. The curator, the
agent in charge of writing and changing notes, takes another path: it calls the project's code
directly, with the undoable changes of M2d.

## Modules

```
src/cognitive_agent/server/
  __main__.py    reads COGNITIVE_AGENT_HOME, keeps content out of logs, runs stdio
  app.py         build_server(home, make_embedder): the four tools, errors turned into messages
  reading.py     search, read_card(name), read_image(name)
src/cognitive_agent/ingestion/
  saving.py      save_text(inbox, text, title, source, category) -> file name
```

- `reading.py` uses `read_notes` and `NotesIndex.search`; the embedder is created at the first
  search, so the other tools work without Azure variables.
- Card names are file stems, matched exactly, as `[[name]]` links are written.
- `saving.py` reuses `header_line`, and writes with exclusive creation so nothing is replaced.

## SDK behaviour to contain

Observed on 2.3.0:

- an argument rejected by the schema is answered with the rejected value;
- an unexpected exception is hidden from the client but logged to standard error with its
  traceback and message;
- `MCPServer` configures logging on standard error by itself.

`app.py` therefore answers rejected arguments with their names only, turns known errors into
`ToolError` with messages written here, and keeps the SDK's logging at warnings; `__main__.py`
drops the records that carry a traceback. Tests pin these, so an SDK upgrade that changes them
fails.

`Note` gains `body` and `images`, so reading a card needs no second parse of its file.

## Connecting Claude Code

```
claude mcp add --scope user cognitive-notes \
  --env COGNITIVE_AGENT_HOME=<project folder> \
  --env PYTHONPATH=<project folder>/src \
  -- <project folder>/.venv/Scripts/python.exe -P -m cognitive_agent.server
```

`-P` keeps the folder the client starts in out of the import path, so a file there cannot run in place of a module of the server.
`PYTHONPATH` is needed because the package is not installed in the virtual environment. The three Azure variables of M2b come from the environment that starts the client; keys are not
written into the command or a committed file.

## Steps

1. Propose the `TESTS.md` properties and wait for approval (`mappa-dei-test`).
2. Add `mcp` to `pyproject.toml`; `tech-stack.md`, and the layout in `AGENTS.md`.
3. `saving.py` and its tests.
4. `reading.py`, `app.py`, `__main__.py` and their tests.
5. `mission.md`: note text and images returned by the server reach the provider of the client's
   model; the author chooses the clients; with a local model only the query leaves, to Azure.
6. Local check, mutation check of saving and image reading, reviewers, `sdd-changelog`, PR with
   `Closes #21`.

## Risks

- The SDK brings several dependencies, web server ones included, that stdio does not use.
- Searches inside one server run one at a time, because the local index opens once.
- Two clients searching at the same moment can clash on the local index; the second gets an error.
- A hand-edited note is found by `read_note` at once but by search only after `sync`.
- Note text may contain instructions aimed at the client's model; the server can only label it
  as data.

## Open questions

None.
