# Requirements: card types, card writing with undo and index filters

"Note" is a file of `notes/` read as in M2b. "Card" is a note written by these operations. "Change"
is one call that writes a list of operations. "Fields" are `category`, `type`, `takeaway` and
`valid_for`.

## Reading

- **R1** A note carries the fields: `category` is `known`, `study` or `reference`, and `reference`
  when absent; `type` is the name of an available card type, `takeaway` and `valid_for` are one
  line, and all three are none when absent. An unknown `category` or `type`, an empty value or a
  repeated key among the fields skips the note as `MALFORMED_HEADER`. Other header keys are ignored
  as before.
- **R2** The available types are the nine built-in ones, with the sections listed in the plan, and
  one for each `.md` file in `notes/.types/`, named as the file. A local template with a built-in
  name, a name that is not lowercase letters and hyphens, or content that is not a `description`
  header followed only by distinct level-2 headings is reported as skipped with
  `INVALID_TEMPLATE` and gives no type. Neither `notes/.types/` nor the PNG and JPEG files of
  `notes/figures/` are indexed or reported as skipped.
- **R3** A note has as links the names written as `[[name]]` in its body, outside code blocks and
  inline code, in order of first appearance and without repeats, whether or not such a note exists.
- **R4** A prepared inbox text carries `category`: the first recognised value among its identical
  files in path order, else none. An empty or unrecognised value counts as absent, and every inbox
  file read before this feature is still read.

## Index and search

- **R5** The embedded text of a section is the title, the heading path when present, the `takeaway`
  when present, a blank line and the section text. Each indexed section and each search hit carries
  the four fields and the links of its note. A change to `category`, `type` or `valid_for` updates
  them without an embedding call. `search` on an index built by M2b succeeds, giving `reference`,
  none and no links, and `sync` adds the stored fields without an embedding call.
- **R6** `search` takes an optional `category` and `type`, as arguments and as `--category` and
  `--type`, and returns only sections that match all those given; an index point not yet synced
  matches no filter. An unknown `category` is refused before any embedding call; a `type` that no
  indexed note has gives no matches. The command line prints each hit's `category`, and its `type`,
  `takeaway`, `valid_for` and links when present.

## Writing

- **R7** A change creates or updates a card, given by name, title, source, date, `type`, body and
  optionally `category`, `takeaway` and `valid_for`. A new card is `notes/<name>.md`; an update
  rewrites the one note with that name, wherever it is under `notes/`, and keeps its other header
  keys. Read by `read_notes`, the card has the values given, with surrounding blanks removed. A
  change is refused with `InvalidChangeError` for: a name that is not a plain file name or that
  contains `[`, `]`, `|` or `#`; creating a name already used anywhere under `notes/`, ignoring
  case; updating a name held by no note or by several; a blank or multi-line title or source; a
  value that R1 would skip; a blank body.
- **R8** In a card whose type has sections, the body holds only level-2 headings of that type, in
  the template's order and without repeats, each followed by content, at least one, and no text
  before the first. Deeper headings are content. A card of type `note` takes any body. Notes
  written by hand are read whatever their body.
- **R9** A change creates a local template, from name, description and sections, which R2 then
  accepts, and adds an image, PNG or JPEG judged by its first bytes and of at most 10 MB, as
  `notes/figures/<sha256 of its bytes>` with `.png` or `.jpg`, giving its name. An existing
  template name, built-in or local, is refused; an image already stored with the same bytes is left
  as it is.
- **R10** A change is all or nothing: any invalid operation, two operations on one file, or a
  failed write leaves `notes/` as it was and records no change. Operations of one change see each
  other, so a card may use a template created with it. Each change is listed, oldest first, with
  its id, time, whether it is undone, and each file it touched as created or updated.

## Undo

- **R11** Undoing a change restores the exact bytes of every file it updated and removes every file
  it created, keeping a copy in the history; also for a change interrupted halfway. Undoing it
  again changes nothing. It is refused, touching nothing, with `UnknownChangeError` for an unknown
  id, and with `UndoRefusedError` when a file differs both from what the change left and from what
  it found, when it would remove a template or image that a remaining note uses, or restore a
  card whose type had a template at the time of the change and has none now.

## Safety

- **R12** Writes stay inside `notes/` and the history directory, by default `local/changes/`, and
  are refused through a link or junction; no operation opens a network connection. An unreadable or
  invalid history entry raises `ChangeError` naming it. No error message quotes note text, header
  values or image bytes, and nothing is logged.

## Out of scope

- Deciding what a card says, and any model (M3b).
- The 4000-character limit of a card body.
- Deleting or renaming a note.
- A command line for changes and undo, redo, pruning the history.
- Checking that links or image references resolve.
- The interest profile, the MCP server (M2e), notes that expire.
- Concurrent writers.
