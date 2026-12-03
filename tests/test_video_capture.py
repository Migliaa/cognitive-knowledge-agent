import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import NamedTuple

import pytest
from requests import ConnectionError as RequestsConnectionError
from youtube_transcript_api import (
    IpBlocked,
    NoTranscriptFound,
    TranscriptsDisabled,
    VideoUnavailable,
    YouTubeRequestFailed,
)

from cognitive_agent.ingestion.__main__ import main
from cognitive_agent.ingestion.capture import (
    CaptureError,
    NoTranscript,
    Transcript,
    TranscriptLine,
    YouTubeTranscripts,
    capture,
    parse_link,
)
from cognitive_agent.processing.models import InboxText
from cognitive_agent.processing.texts import prepare_inbox

pytestmark = pytest.mark.usefixtures("refuse_network")

VIDEO = "abcDEF12-_x"
LINK = f"https://www.youtube.com/watch?v={VIDEO}"
PNG = b"\x89PNG\r\n\x1a\n" + b"first"
JPEG = b"\xff\xd8\xff" + b"second"
SPOKEN = Transcript(
    language="en",
    generated=True,
    lines=(
        TranscriptLine(start=0.0, text="hello\nthere"),
        TranscriptLine(start=2458.2, text="before"),
        TranscriptLine(start=2462.0, text="after"),
        TranscriptLine(start=3700.5, text="late"),
    ),
)


@dataclass
class FakeSource:
    outcome: Transcript | NoTranscript = SPOKEN

    def fetch(self, video_id: str) -> Transcript | NoTranscript:
        return self.outcome


class Line(NamedTuple):
    text: str
    start: float


@dataclass
class Track:
    language_code: str
    is_generated: bool

    def fetch(self) -> list[Line]:
        return [Line(f"{self.language_code} {self.is_generated}", 1.0)]


@dataclass
class Lister:
    outcome: Sequence[Track] | Exception

    def list(self, video_id: str) -> Sequence[Track]:
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


@pytest.fixture
def inbox(tmp_path: Path) -> Path:
    return tmp_path / "inbox"


def image(folder: Path, name: str, data: bytes) -> Path:
    path = folder / name
    path.write_bytes(data)
    return path


def stored(data: bytes, suffix: str) -> str:
    return f"figures/{hashlib.sha256(data).hexdigest()}{suffix}"


def files_in(inbox: Path) -> list[str]:
    return sorted(path.relative_to(inbox).as_posix() for path in inbox.rglob("*"))


def only_text(inbox: Path) -> InboxText:
    texts = prepare_inbox(inbox).texts
    assert len(texts) == 1
    return texts[0]


def write(inbox: Path, name: str, header: str, body: str = "Same text.") -> None:
    inbox.mkdir(exist_ok=True)
    (inbox / name).write_bytes(f"---\n{header}\n---\n{body}\n".encode())


@pytest.mark.parametrize(
    ("link", "at", "second"),
    [
        (LINK, None, None),
        (f"https://youtube.com/watch?list=x&v={VIDEO}&t=2459", None, 2459),
        (f"https://m.youtube.com/watch?v={VIDEO}&t=2459s", None, 2459),
        (f"https://youtu.be/{VIDEO}?si=abc&t=40m59s", None, 2459),
        (f"https://www.youtu.be/{VIDEO}?t=1h2m3s", None, 3723),
        (f"{LINK}&t=10", "40:59", 2459),
        (LINK, "1:02:03", 3723),
    ],
)
def test_link_forms_and_minutes(link: str, at: str | None, second: int | None) -> None:
    assert parse_link(link, at) == (VIDEO, second)


@pytest.mark.parametrize(
    ("link", "at"),
    [
        (f"https://example.com/watch?v={VIDEO}", None),
        (f"https://youtube.com.example.com/watch?v={VIDEO}", None),
        (f"http://www.youtube.com/watch?v={VIDEO}", None),
        (f"https://www.youtube.com/playlist?v={VIDEO}", None),
        ("https://www.youtube.com/watch", None),
        ("https://youtu.be/", None),
        ("https://[broken", None),
        (f"{LINK}&t=soon", None),
        (f"{LINK}&t=", None),
        (LINK, "40:75"),
        (LINK, "2459"),
        (LINK, "1:75:00"),
    ],
)
def test_bad_link_or_minute_is_refused(inbox: Path, link: str, at: str | None) -> None:
    with pytest.raises(CaptureError):
        capture(link, inbox=inbox, source=FakeSource(), at=at)

    assert not inbox.exists()


def test_bad_image_is_refused(tmp_path: Path, inbox: Path) -> None:
    good = image(tmp_path, "good.png", PNG)
    bad = [
        tmp_path / "missing.png",
        image(tmp_path, "words.png", b"just words"),
        image(tmp_path, "huge.png", PNG + bytes(10 * 1024 * 1024)),
    ]

    for path in bad:
        with pytest.raises(CaptureError, match=path.name):
            capture(LINK, inbox=inbox, source=FakeSource(), images=[good, path])

    assert not inbox.exists()


def test_capture_is_read_back(inbox: Path) -> None:
    first = capture(
        LINK,
        inbox=inbox,
        source=FakeSource(),
        at="40:59",
        title='"Quoted\n title"',
        type_hint="system-design",
    ).path
    text = only_text(inbox)
    assert text.source == f"{LINK}&t=2459s"
    assert text.title == '"Quoted title"'
    assert text.date == datetime.combine(date.today(), datetime.min.time(), UTC)
    assert text.type_hint == "system-design"
    written = first.read_bytes()

    capture(LINK, inbox=inbox, source=FakeSource(), at="40:59", type_hint="system-design")
    assert len(only_text(inbox).files) == 2 and first.read_bytes() == written

    plain = inbox.parent / "plain"
    capture(LINK, inbox=plain, source=FakeSource())
    bare = only_text(plain)
    assert (bare.source, bare.title, bare.type_hint) == (LINK, f"YouTube video {VIDEO}", None)

    for refused in ("Two words", "UPPER", "-", ""):
        with pytest.raises(CaptureError):
            capture(LINK, inbox=inbox.parent / "none", source=FakeSource(), type_hint=refused)
    assert not (inbox.parent / "none").exists()

    mixed = inbox.parent / "mixed"
    write(mixed, "a.md", "type: Not Valid")
    write(mixed, "b.md", "type:\n- listed")
    write(mixed, "c.md", "type: architecture")
    write(mixed, "d.md", "type: other")
    assert only_text(mixed).type_hint == "architecture"


def test_body_layout(inbox: Path) -> None:
    result = capture(LINK, inbox=inbox, source=FakeSource(), note="Why\r\nit matters", at="40:59")
    assert only_text(inbox).body == (
        "## Note\nWhy\nit matters\n\n## Transcript (en, generated)\n[00:00] hello there\n"
        "[40:58] before\n**Captured minute: 40:59**\n[41:02] after\n[1:01:40] late"
    )
    assert result.transcript_lines == 4

    late = inbox.parent / "late"
    capture(LINK, inbox=late, source=FakeSource(), note="  \n", at="2:00:00")
    assert only_text(late).body.startswith("## Transcript (en, generated)\n")
    assert only_text(late).body.endswith("late\n**Captured minute: 2:00:00**")

    unmarked = inbox.parent / "unmarked"
    capture(LINK, inbox=unmarked, source=FakeSource())
    assert "Captured" not in only_text(unmarked).body


def test_images_are_stored_by_content(tmp_path: Path, inbox: Path) -> None:
    sources = [
        image(tmp_path, "one.jpeg", PNG),
        image(tmp_path, "two.png", JPEG),
        image(tmp_path, "copy.png", PNG),
    ]

    path = capture(LINK, inbox=inbox, source=FakeSource(), images=sources).path

    expected = (stored(PNG, ".png"), stored(JPEG, ".jpg"))
    assert only_text(inbox).images == expected
    assert files_in(inbox) == sorted(["figures", path.name, *expected])
    assert (inbox / expected[1]).read_bytes() == JPEG


def test_linked_image_is_not_reused(
    tmp_path: Path, inbox: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    png = image(tmp_path, "one.png", PNG)
    capture(LINK, inbox=inbox, source=FakeSource(), images=[png])
    before = files_in(inbox)
    monkeypatch.setattr(Path, "is_symlink", lambda path: path.suffix == ".png")

    with pytest.raises(OSError, match="is a link"):
        capture(LINK, inbox=inbox, source=FakeSource(), images=[png])

    assert files_in(inbox) == before


def test_same_text_joins_images(tmp_path: Path, inbox: Path) -> None:
    captured = tmp_path / "captured"
    for name, data in (("one.png", PNG), ("two.jpg", JPEG)):
        capture(LINK, inbox=captured, source=FakeSource(), images=[image(tmp_path, name, data)])
    assert sorted(only_text(captured).images) == sorted([stored(PNG, ".png"), stored(JPEG, ".jpg")])

    (inbox / "figures").mkdir(parents=True)
    for name in ("one.png", "two.png", "three.png"):
        (inbox / "figures" / name).write_bytes(PNG)
    write(inbox, "b.md", "images:\n- figures/three.png\n- figures/one.png")
    write(inbox, "a.md", "images:\n- figures/two.png\n- figures/one.png")

    text = only_text(inbox)

    assert text.images == ("figures/two.png", "figures/one.png", "figures/three.png")


def test_invalid_image_entries_are_ignored(
    tmp_path: Path, inbox: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (inbox / "figures").mkdir(parents=True)
    (inbox / "figures" / "good.png").write_bytes(PNG)
    (inbox / "figures" / "words.png").write_bytes(b"just words")
    (inbox / "outside.png").write_bytes(PNG)
    outside = image(tmp_path, "far.png", PNG)
    entries = [
        outside.as_posix(),
        "figures/../outside.png",
        "outside.png",
        "figures/missing.png",
        "figures/words.png",
        "figures",
        "figures/nul\0.png",
        r"figures/\\host.invalid\share\a.png",
        "figures/C:/a.png",
        '"figures/good.png"',
    ]
    write(inbox, "a.md", "images:\n" + "\n".join(f"  - {entry}" for entry in entries))
    write(inbox, "b.md", "images: figures/good.png", body="Other tool.")
    asked: list[str] = []
    is_symlink = Path.is_symlink

    def spy(path: Path) -> bool:
        asked.append(str(path))
        return is_symlink(path)

    monkeypatch.setattr(Path, "is_symlink", spy)

    texts = prepare_inbox(inbox).texts

    assert [text.images for text in texts] == [("figures/good.png",), ()]
    assert asked and not [path for path in asked if "host.invalid" in path or "C:/a" in path]


@pytest.mark.parametrize(
    ("tracks", "language", "generated"),
    [
        ([Track("de", False), Track("en", False), Track("en", True)], "en", False),
        ([Track("en-GB", False), Track("en", True)], "en-GB", False),
        ([Track("de", False), Track("it", True)], "it", True),
        ([Track("fr", False), Track("de", False)], "fr", False),
    ],
)
def test_transcript_choice(
    inbox: Path, tracks: list[Track], language: str, generated: bool
) -> None:
    capture(LINK, inbox=inbox, source=YouTubeTranscripts(Lister(tracks)))

    kind = "generated" if generated else "hand-written"
    assert only_text(inbox).body == (
        f"## Transcript ({language}, {kind})\n[00:01] {language} {generated}"
    )


@pytest.mark.parametrize(
    ("outcome", "reason"),
    [
        ([], "has no subtitles"),
        (TranscriptsDisabled(VIDEO), "has no subtitles"),
        (NoTranscriptFound(VIDEO, [], None), "has no subtitles"),
        (IpBlocked(VIDEO), "refused the request"),
        (YouTubeRequestFailed(VIDEO, OSError("x")), "request to YouTube failed"),
        (RequestsConnectionError("x"), "request to YouTube failed"),
    ],
)
def test_missing_transcript_still_saves(
    tmp_path: Path, inbox: Path, outcome: list[Track] | Exception, reason: str
) -> None:
    png = image(tmp_path, "one.png", PNG)

    result = capture(
        LINK, inbox=inbox, source=YouTubeTranscripts(Lister(outcome)), images=[png], note="Mine"
    )

    text = only_text(inbox)
    assert result.missing_reason is not None and reason in result.missing_reason
    assert VIDEO in result.missing_reason
    assert text.body == f"## Note\nMine\n\n## Transcript\nNo transcript: {result.missing_reason}."
    assert text.images == (stored(PNG, ".png"),)


def test_minutes_without_transcript_stay_apart(inbox: Path) -> None:
    source = FakeSource(NoTranscript(reason="none"))
    for minute in ("10:00", "20:00"):
        capture(LINK, inbox=inbox, source=source, at=minute)

    texts = prepare_inbox(inbox).texts

    assert sorted(text.source for text in texts) == [f"{LINK}&t=1200s", f"{LINK}&t=600s"]


def test_missing_video_is_refused(tmp_path: Path, inbox: Path) -> None:
    png = image(tmp_path, "one.png", PNG)
    source = YouTubeTranscripts(Lister(VideoUnavailable(VIDEO)))

    with pytest.raises(CaptureError, match=VIDEO):
        capture(LINK, inbox=inbox, source=source, images=[png])

    assert not inbox.exists()


def test_command_output_and_exit_codes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    inbox = tmp_path / "inbox"
    image(tmp_path, "one.png", PNG)
    image(tmp_path, "two.jpg", JPEG)

    assert main(["capture", LINK, "--image", "one.png"], FakeSource) == 0
    saved = capsys.readouterr()
    assert saved.out.endswith(".md: 4 transcript lines\n") and saved.err == ""

    missing = FakeSource(NoTranscript(reason="video has no subtitles"))
    assert main(["capture", LINK], lambda: missing) == 0
    assert capsys.readouterr().out.endswith("no transcript: video has no subtitles\n")
    before = files_in(inbox)

    assert main(["capture", "https://example.com"], FakeSource) == 1
    refused = capsys.readouterr()
    assert refused.out == "" and len(refused.err.splitlines()) == 1

    open_file = Path.open

    def full_disk(path: Path, mode: str = "r") -> object:
        if mode == "xb" and path.suffix == ".md":
            raise OSError("disk full")
        return open_file(path, mode)

    monkeypatch.setattr(Path, "open", full_disk)
    assert main(["capture", LINK, "--image", "two.jpg"], FakeSource) == 1
    assert capsys.readouterr().err == "error: disk full\n"
    monkeypatch.undo()
    assert files_in(inbox) == before

    assert main(["capture"], FakeSource) == 2
