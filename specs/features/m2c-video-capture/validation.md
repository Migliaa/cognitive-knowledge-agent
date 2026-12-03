# Validation: capture of a video moment

Test file: `tests/test_video_capture.py`, with a fake `TranscriptSource` and inboxes in
`tmp_path`. The adapter over the real library is checked by the author once.

| Req | Check | Expected result |
|---|---|---|
| R1 | `test_link_forms_and_minutes`, `test_bad_link_or_minute_is_refused` | Both link forms, `www.`/`m.`, extra parameters, `t=2459`, `t=2459s`, `t=40m59s` and `--at` overriding `t` give the same id and minute; a non-YouTube link, a missing id and a malformed minute raise `CaptureError` and the inbox stays empty. |
| R2 | `test_bad_image_is_refused` | A missing file, a text file named `.png` and a file over 10 MB each raise `CaptureError` naming it; nothing is written. |
| R3 | `test_capture_is_read_back` | `prepare_inbox` returns one text with the stated source, title, date and type hint, with and without minute, title and type; an invalid `--type` is refused; for identical files the first valid `type` wins and an invalid one counts as absent; a second identical capture adds a second file and leaves the first unchanged. |
| R4 | `test_body_layout` | Note and transcript appear in order with time marks; the minute line stands before the first later line; absent parts leave no heading. |
| R5 | `test_images_are_stored_by_content`, `test_same_text_joins_images`, `test_invalid_image_entries_are_ignored` | Files are named by SHA-256 with the right extension; a repeated image is written once; two captures differing only in images give one text whose `images` holds both lists in path order without repeats; an absolute path, `..`, a missing file and a non-image file are ignored. |
| R6 | `test_transcript_choice` | Hand-written in the video's language wins over generated; generated is used when no hand-written one matches; the heading shows language and kind. Checked on the adapter with a fake list of subtitles. |
| R7 | `test_missing_transcript_still_saves`, `test_minutes_without_transcript_stay_apart`, `test_missing_video_is_refused` | For no subtitles, a refused and a failed request, the file exists with note, images and the reason line; two minutes of a video give two texts; for a video that does not exist, `CaptureError` and an empty inbox. |
| R8 | `test_command_output_and_exit_codes` | Success prints one line and exits 0; `CaptureError` exits 1 with one line on standard error; a write made to fail exits 1 and leaves neither the text nor the new images; a missing argument exits 2. |
| R9 | Review of `specs/mission.md` and `specs/tech-stack.md`; manual check by the author | The data row and the library are listed; on a real video, a capture holds the transcript and the screenshot. |
