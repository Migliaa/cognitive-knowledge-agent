# Requirements: inbox ingestion

"Content" is the text of a file in `inbox/`, header included. Paths are relative to the inbox
root, in POSIX form.

## Reading

- **R1** Files with extension `.md` or `.txt`, in any letter case, are read from the root and all
  its subdirectories. Other files are skipped as `UNSUPPORTED`. Files and directories whose name
  starts with `.` are skipped as `HIDDEN`, and nothing inside a hidden directory is read. Symbolic
  links and directory junctions are skipped as `LINK` and not followed. A missing root raises
  `InboxNotFoundError`.
- **R2** Files are decoded as UTF-8, with or without a byte order mark. A file that is not valid
  UTF-8 is skipped as `NOT_UTF8`, and one that cannot be read as `UNREADABLE`. A skipped file never
  stops the others.
- **R3** A header is present when the first line is `---`. It ends at the next `---` line. A key
  line is `key:` at the start of the line, followed by nothing or by whitespace and a value, where
  the key is made of letters, digits, `_` and `-`. The keys `source`, `date` and `title` are each
  allowed at most once, with a non-empty value, from which one pair of surrounding quotes is
  removed. `date` is `YYYY-MM-DD`, read as midnight UTC, or an ISO 8601 date and time with an
  offset. Other keys are ignored, together with the indented lines and the `- ` list lines that
  follow them. Empty lines are ignored. A header without its closing line, with any other line, or
  with a repeated key, empty value or invalid date among the three, makes the file skipped as
  `MALFORMED_HEADER`. The header is not part of the body.
- **R4** A missing key falls back to: `source`, the file path; `date`, the file's modification time;
  `title`, the first Markdown heading outside fenced code blocks, then the file name without
  extension. All dates are returned in UTC.

## Cleaning and duplicates

- **R5** Cleaning removes the byte order mark, applies Unicode NFC, turns every line ending into
  `\n`, removes the characters U+200B, U+200C, U+200D, U+2060 and U+FEFF, removes whitespace at the
  end of lines, reduces runs of blank lines to one, and removes blank lines at the start and end.
  Inside fenced code blocks only line endings change. Cleaning twice gives the same result, and
  the text without whitespace is the same before and after, apart from the removed characters and
  NFC.
- **R6** A file whose body is empty after cleaning is skipped as `EMPTY`.
- **R7** A text's `id` is the hexadecimal SHA-256 of its cleaned body. Files with the same cleaned
  body give one text, whose header values come from the first file in path order and whose `files`
  lists all of them in that order; `duplicates` counts the files merged into another. Texts are
  returned in the order of their first file. Two calls on the same unchanged inbox return equal
  results.

## Sections

- **R8** A body of at most `max_section_chars` characters is one section. A longer body is split
  in the order of the plan's splitting rules, and every section is at most `max_section_chars`
  long. The section texts joined in order equal the cleaned body. `max_section_chars` below 1000
  raises `ValueError`.
- **R9** Sections are numbered from 0. Each has as `heading_path` the titles of the headings that
  enclose its start, outermost first, without `#` marks; a section before any heading has an empty
  path.
- **R10** A section that starts at a forced cut, one not placed before a heading, has as `context`
  the last two sentences of the previous section, shortened from the start to at most 300
  characters. Every other section has no context.

## Safety

- **R11** Ingestion writes nothing, changes no file in the inbox, its contents or modification
  times, and makes no network connection.
- **R12** No error message, including `InboxNotFoundError` and `ValueError`, quotes content, and the
  package writes no logs.

## Out of scope

- Formats other than `.md` and `.txt`, and conversion of any kind (Phase 2; M2c captures video moments).
- Embeddings, the Qdrant index and search (M2b).
- Summarising, merging or classifying texts with a model (M3).
- A record of processed texts, and anything that remembers past runs (M3).
- Near-duplicate detection.
- Removing boilerplate, links or formatting.
- Encodings other than UTF-8.
- A command-line interface, configuration files, reports on disk.
- Watching `inbox/` for changes.
