# Requirements: card types, card writing with undo and index filters

"Note" is a file of `notes/` read as in M2b. "Card" is a note written by these operations. "Change"
is one call that writes a list of operations. "Fields" are `category`, `type`, `takeaway` and
`valid_for`.

- **R1** Notes and inbox texts carry the card fields, types and links, and search returns them
  and filters by category and type.
- **R2** Cards, templates and images can be written; a card follows the sections of its type, and
  writes stay inside the notes and the history.
- **R3** Writes are grouped into listed changes that are applied whole or not at all and can be
  undone safely.

The behaviour each one covers in detail is in `validation.md`.

## Out of scope

- Deciding what a card says, and any model (M3b).
- The 4000-character limit of a card body.
- Deleting or renaming a note.
- A command line for changes and undo, redo, pruning the history.
- Checking that links or image references resolve.
- The interest profile, the MCP server (M2e), notes that expire.
- Concurrent writers.
