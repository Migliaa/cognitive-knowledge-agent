# Requirements: capture of a video moment

"Capture" is one run of the `capture` command. "Inbox" is `inbox/`, created if missing.

## Input

- **R1** The link is `https://www.youtube.com/watch?v=<id>` or `https://youtu.be/<id>`, with or
  without `www.`, `m.` and other parameters. The minute comes from the `t` parameter, in seconds
  (`2459` or `2459s`) or as `40m59s`, and `--at` (`mm:ss` or `h:mm:ss`) overrides it. The minute is
  optional. Any other link or minute raises `CaptureError` and writes nothing.
- **R2** Each `--image` must exist and be PNG or JPEG, judged by its first bytes, of at most
  10 MB; otherwise `CaptureError` names the file and nothing is written. Images are optional.

## Output

- **R3** A capture writes one new `.md` file in the inbox, never replacing an existing file. Read
  by `prepare_inbox`, it has as `source` the link `https://www.youtube.com/watch?v=<id>`, with
  `&t=<seconds>s` when a minute was given; as `title` the given title, else `YouTube video <id>`;
  as `date` the capture day; as `type_hint` the value of `--type`, one word of lowercase letters
  and hyphens, else none. An invalid `--type` raises `CaptureError` and writes nothing. In any
  inbox file an invalid `type` counts as absent, and identical files take it from the first in path
  order that sets it.
- **R4** The body holds, in order and only when present, the note and the transcript
  with each line prefixed by its start as `[mm:ss]` or `[h:mm:ss]`. When a minute was given, a line
  `**Captured minute: <minute>**` stands before the first line that starts after it, or after
  the reason line when there is no transcript.
- **R5** Each image is stored in `inbox/figures/` as `<sha256 of its bytes>.png` or `.jpg`, written
  once, and listed under the `images` header key. Images do not change the text id: texts read by
  `prepare_inbox` carry `images`, the entries of all their identical files in path order without
  repeats. Entries that are not an existing PNG or JPEG under `figures/` are ignored.

## Transcript

- **R6** The transcript is the hand-written one in the video's language when it exists, else the
  generated one. The video's language is that of the generated subtitles, else of the first listed.
  The section heading names the language and whether it is generated.
- **R7** When the video has no subtitles, or YouTube refuses or fails the request, the file is
  still written with the note and images, and the transcript section holds one line with the
  reason. A video that does not exist raises `CaptureError` and writes nothing.

## Command and data

- **R8** `python -m cognitive_agent.ingestion capture` prints one line with the file name and
  either the number of transcript lines or the reason it is missing, and exits 0. A `CaptureError`
  or a failed write exits 1 with one line on standard error, leaving no file of the capture behind.
  A usage error exits 2.
- **R9** Only the video id reaches YouTube. `specs/mission.md` lists it among the data that leaves
  the machine, and `specs/tech-stack.md` lists `youtube-transcript-api`.

## Out of scope

- Frames taken from the video, PDFs and web pages (Phase 2).
- Any model, and writing into `notes/`.
- Retrying a failed request.
- Other video sites, playlists, live streams.
- Fetching the title from YouTube.
- Explaining why the moment was captured (the curator, M3b).
