# Requirements: record of processed texts and duplicate marks

"Text" and "id" are those of M2a. "Inbox" is the result of one reading of `inbox/`. "The record"
is the two sets of marks, processed and duplicate, kept in one directory.

## Pending texts

- **R1** With no record, every text of the inbox is pending, in inbox order. Reading the record
  creates no file or directory.
- **R2** A text marked as processed is no longer pending, also for a new reader of the same record
  directory. Marking it again changes nothing. Marking an id that is not in the inbox raises
  `UnknownTextError` and changes nothing.
- **R3** Marks follow content: a text whose body changes has a new id and is pending, and the old
  mark applies again if the old body returns. A change to the header alone keeps the mark.

## Duplicates

- **R4** A text marked as duplicate of another is not pending while the original is in the inbox,
  whether or not the original is processed.
- **R5** When the original is not in the inbox, its duplicate is pending again unless processed.
  The mark is kept and applies again when the original returns.
- **R6** A duplicate mark is refused, leaving the record unchanged, when either id is not in the
  inbox (`UnknownTextError`), and when the two ids are equal, the mark would close a loop through
  any stored marks, or the duplicate is already marked with another original
  (`DuplicateMarkError`). Marking the same pair again changes nothing. Chains are accepted.

## Undo and reset

- **R7** The current marks of each kind can be listed. One processed mark or one duplicate mark can
  be removed, also for an id no longer in the inbox. Removing a missing mark changes nothing.
- **R8** Resetting the processed marks removes all of them and keeps the duplicate marks; resetting
  the duplicate marks does the opposite. Each reset succeeds also when the file it resets is
  damaged or replaced by an empty directory.

## Failures and safety

- **R9** A record file that cannot be read, is not valid JSON, has another shape, holds something
  that is not an id, or holds a loop of duplicate marks raises `RecordError` naming the file, and is
  left as it is. A write that fails raises `RecordError` and leaves the previous content.
- **R10** No operation changes anything outside the record directory, so `inbox/` and `notes/` stay
  as they are after every mark and reset, and none opens a network connection. The record holds
  only ids. Its default directory is inside `local/`, which Git ignores.
- **R11** No error message quotes file content or an id passed by the caller, and the module writes
  no logs.

## Out of scope

- Anything that uses a model, including finding duplicates and the tools that expose these
  operations (M3c).
- Writing note cards and undoing changes to notes (M3b).
- A record of what happened to each processed text.
- Moving, archiving or deleting inbox files (`archive` and `restore` are Phase 2).
- Removing marks that match no text.
- A command-line interface.
- Concurrent writers.
