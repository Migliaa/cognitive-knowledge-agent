# Changelog

All notable changes follow [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

### Added

- `capture` command that saves a moment of a YouTube video into `inbox/`: link with minute, transcript from public subtitles, screenshots and note; only the video id reaches YouTube. Inbox texts carry the optional `type` and `images` header keys.
- Client for the local ActivityWatch API that reads window and browser events for a time range, accepting only addresses of this machine and counting invalid events.
- Assignment of a site to browser window events from the web watcher's titles and times, leaving ambiguous events without one.
- Aggregation of events into work sessions with per-page times, optional grouping by site and a report of the discarded time.
- Test map in `TESTS.md`, checked by the test suite, linking each guaranteed property to its tests.
- Ingestion of the `.md` and `.txt` files in `inbox/` into texts with source, date and title, taken from an optional header, where other keys are ignored, or else from the file, without changing the files or using the network.
- Reason for every skipped file: unsupported format, hidden, link, not UTF-8, unreadable, malformed header or empty.
- Conservative cleaning that leaves code blocks untouched, and merging of files with the same cleaned text under one identifier that lists them all.
- Splitting of long texts into sections along headings, paragraphs and sentences, with the enclosing headings and, after a cut not placed before a heading, the previous sentences as separate context.

- Reading of the curated notes in `notes/` with the inbox rules, one note per file, split into sections of at most 4000 characters.
- Embeddings on Azure through `httpx` with batches of 64, three attempts with a wait on passing failures, and errors that never quote note text, a question or the key.
- Local Qdrant index of the note sections, whose `sync` embeds only new sections, resumes after an interruption and drops removed ones, with `rebuild` and a `search` that returns the closest sections.
- Search refuses an index built with another model and `sync` refreshes the source, date and section number of unchanged sections without embedding them.
- Command line `python -m cognitive_agent.processing` with `sync`, `rebuild` and `search`.
- Record in `local/record/` of the processed inbox texts and of the texts that repeat another, so that only the texts still to process are offered; a duplicate is offered again when its original leaves the inbox.
- Removal of single marks and separate resets for the two kinds, without changing `inbox/` or `notes/`; a damaged record file is reported and left as it is until its reset.
- Note header keys `category`, `type`, `takeaway` and `valid_for`, links written as `[[name]]`, and `category` read from inbox texts; a note with an unknown or empty value among them is skipped and leaves the index at the next `sync`.
- Nine built-in card types with section templates, and local templates in `notes/.types/`.
- Creation and update of cards, creation of templates and adding of images in `notes/figures/`, written all or nothing and undoable from a history kept in `local/changes/`.
- Search results with the card fields and links, and filters by category and type, also as `search --category` and `--type`; the `takeaway` is part of the embedded text.
- Local MCP server for any MCP client, with `search_notes`, `read_note` and `get_image`, which change neither the notes nor the index and serve nothing outside them.
- `save_text` tool that saves a text into `inbox/` as one new file, without overwriting anything.
- Server errors and logs show no note text, query, saved text, image or key, and a missing folder or setting is named.

### Changed

- Development workflow: a pull request aims for 1–3 properties and requirements that its author can defend, is not split without approval, and its description states decisions and their reasons for an engineering reviewer.
- Data boundaries: search questions go to Azure to be embedded, and note text shown to Claude Code reaches Anthropic.
- Development workflow: `sleep()` is allowed only in the pause between embedding attempts, and the edit hook now also reports `Event().wait()`, with a test that lists every use.
- Development workflow: feature specs aim for 5–12 requirements, the pull request template asks for a short description with collapsible evidence, and CodeRabbit reviews are less verbose.
- Development workflow: the pull request template opens with problem and solution, the local reviewers report only blocking, high and real medium findings, and the test map check rejects a test name defined twice.
- Scope: `inbox/` is the only source of new content and Notion is no longer one; M2 is split into inbox ingestion (M2a), the note index (M2b) and format converters (M2c).
- Scope: M3 is split into the processing record (M3a), the writing of note cards (M3b) and the curator agent (M3c).
