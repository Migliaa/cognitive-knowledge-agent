# M2e requirements: local MCP server (issue #21)

- **R1** Any MCP client can search the curated notes, read a card with the cards it links and show
  the images in `notes/figures/`, without changing a note or the index and without reaching
  anything else on disk.
- **R2** A client can save a text into `inbox/` as one new file that the inbox reader accepts; an
  invalid request writes nothing and no existing file is overwritten.
- **R3** The server speaks only the protocol on standard output, and a failure gives a readable
  message while no log or error message carries note text, queries, saved text, images or keys.

The behaviour each one covers in detail is in `validation.md`.

## Out of scope

- Remote server, network transport and authentication.
- `sync` or `rebuild` as tools, and any update of the index by a search: the author runs `sync`.
- Writing, editing or deleting anything in `notes/`.
- Automatic capture, and saving images through the server.
