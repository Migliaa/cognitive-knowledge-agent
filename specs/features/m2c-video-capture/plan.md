# Plan: capture of a video moment (M2c, issue #31)

## Goal

Save into `inbox/` what the curator needs to turn a moment of a YouTube video into a card: the
link with its minute, the full transcript from public subtitles, the author's screenshots and
note. Deterministic, no model. Decisions: `docs/adr/0003-card-types-and-design-advice.md`.

## Approach

One command, run by the author:

```
python -m cognitive_agent.ingestion capture <link> [--at mm:ss] [--image FILE]... [--note TEXT] [--title TEXT] [--type TYPE]
```

1. Read the video id and the minute from the link; `--at` overrides the minute. The minute and the
   images are optional, so the same command saves a video without diagrams.
2. Check the images: PNG or JPEG by their first bytes, at most 10 MB each.
3. Ask YouTube for the subtitles: hand-written ones in the video's language, else the generated
   ones. The video's language is the language of its generated subtitles.
4. Write the images to `inbox/figures/<sha256>.<ext>`, then one new `.md` file, created only if
   its name is free. If the text cannot be written, the images written by this capture are removed.
5. Print one line.

The capture never loses what the author gave. When there are no subtitles or YouTube cannot be
reached or refuses the request, the file is written without the transcript and its body says why.
Only an error of the author's input (a bad link, a missing or wrong image, a video that does not
exist) stops the capture, and then nothing is written.

### Written file

```
---
title: <--title, else "YouTube video <id>">
source: https://www.youtube.com/watch?v=<id>&t=<seconds>s
date: <capture day>
type: <--type, when given>
images:
- figures/<sha256>.png
---
## Note
<note>

## Transcript (en, generated)
[00:00] ...
[40:57] ...
**Captured minute: 40:59**
[41:02] ...
```

Sections without content are left out. Without a transcript, the last section is
`## Transcript` followed by one line with the reason. The name is
`youtube-<id>-<capture date and time>.md`; if taken, a counter is added.

Images are listed in the header, not in the body, so they do not change the text id: the same
text captured twice with different screenshots is one text in M2a, whose image list joins the
lists of its files in path order without repeats. This is the pointer from a text to its images;
the curator receives one text with all of them. Image names come from their bytes, so the same
image saved twice is stored once.

`--type` is a hint for the curator, which decides the card type anyway; it is one word of lowercase
letters and hyphens, not checked against the types, which M2d defines and the curator may extend.
Why the moment was captured and why it matters is written by the curator in M3b, from the
transcript, the images and the author's interests; the capture carries only the author's optional
note.

M2a learns the `type` and `images` keys for this. `type` is taken from the first identical file in
path order that sets it, and an invalid value counts as absent.
For `images`, each entry is a path under `figures/` of an existing PNG or
JPEG file in the inbox; other entries are ignored, as files from other tools may use the key.

## Modules

```python
# ingestion/capture.py
class CaptureError(Exception)                  # bad link, image or video; nothing written

class TranscriptLine(FrozenModel): start: float; text: str
class Transcript(FrozenModel): language: str; generated: bool; lines: tuple[TranscriptLine, ...]

class NoTranscript(FrozenModel): reason: str   # no subtitles, refused, unreachable

class TranscriptSource(Protocol):
    def fetch(self, video_id: str) -> Transcript | NoTranscript   # raises CaptureError if the video does not exist

class YouTubeTranscripts:                      # the adapter over youtube-transcript-api

def capture(link: str, *, inbox: Path, source: TranscriptSource, images: Sequence[Path] = (),
            note: str | None = None, title: str | None = None, at: str | None = None) -> CaptureResult

# ingestion/inbox.py: SourceFile.type_hint, .images; processing/texts.py: InboxText.type_hint, .images
# ingestion/__main__.py: the `capture` command, built like processing/__main__.py
```

Tests use a fake `TranscriptSource`; the adapter is checked once by the author on a real video.

## Library

`youtube-transcript-api` 1.2.5, MIT, typed (`py.typed`): `YouTubeTranscriptApi().list(video_id)`
returns the available subtitles, each with `language_code`, `is_generated` and `fetch()`, which
returns lines with `text`, `start` and `duration`. Its errors derive from
`CouldNotRetrieveTranscript`: `VideoUnavailable` and `InvalidVideoId` mean a bad video;
`TranscriptsDisabled` and `NoTranscriptFound` mean no subtitles; `RequestBlocked`, `IpBlocked`,
`YouTubeRequestFailed` and the others mean YouTube refused or failed. It reads YouTube's internal
pages, not an official API, so it may break; it depends on `requests`.

## Rejected alternatives

| Alternative | Reason |
|---|---|
| Stop when the transcript is missing | The author would have to capture again; the curator can still work from images and note. |
| Only the transcript around the minute | What the speaker says before the diagram often explains it; a long transcript costs little. |
| Fetching subtitles with `httpx` ourselves | It would mean following YouTube's internal pages by hand. |
| Title from YouTube's oEmbed endpoint | A second request to YouTube; the curator writes the card title. |
| Retrying a failed request | The file is saved anyway; a retry adds waits for little gain. |
| Images referred to from the body | Different screenshots would make the same text two texts. |
| Images in the text as base64 | Heavy to read, and the same problem of ids. |

## Steps

1. Link and minute parsing.
1. The `type` and `images` keys in M2a and its join across identical files.
2. Image checks and the text layout.
3. Writing with no overwrite and cleanup on failure.
4. The adapter and the command.
5. `specs/mission.md` (video ids reach YouTube), `specs/tech-stack.md` (the library),
   `TESTS.md`.

## Proposed `TESTS.md` properties

- A capture is read back from the inbox with its link, minute, title and type hint.
- A capture without a transcript is still saved and says why.
- The same text captured with different images is one text holding all of them.

## Risks

- YouTube may block requests from the author's address; captures then hold no transcript.
- Generated subtitles have no punctuation and may mistake technical terms.
- The library may stop working after a change at YouTube; the fix is an update of the library.
