import hashlib
import re
from collections.abc import Iterable, Iterator, Sequence
from datetime import datetime
from itertools import count
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import parse_qs, urlsplit
from xml.etree.ElementTree import ParseError

from pydantic import Field
from requests import PreparedRequest, RequestException, Response, Session
from requests.adapters import HTTPAdapter
from youtube_transcript_api import (
    CouldNotRetrieveTranscript,
    InvalidVideoId,
    NoTranscriptFound,
    RequestBlocked,
    TranscriptsDisabled,
    VideoUnavailable,
    YouTubeTranscriptApi,
)

from cognitive_agent.ingestion.images import image_suffix
from cognitive_agent.ingestion.inbox import FIGURES_DIRECTORY, TYPE_HINT
from cognitive_agent.ingestion.markdown import normalize_line_endings
from cognitive_agent.ingestion.models import FrozenModel

_MAX_IMAGE_BYTES = 10 * 1024 * 1024
_REQUEST_TIMEOUT_SECONDS = 30.0
_WATCH_HOSTS = frozenset({"youtube.com", "www.youtube.com", "m.youtube.com"})
_SHORT_HOSTS = frozenset({"youtu.be", "www.youtu.be", "m.youtu.be"})
_VIDEO_ID = re.compile(r"[\w-]{11}", re.ASCII)
_LINK_SECONDS = re.compile(r"(?P<seconds>\d{1,6})s?", re.ASCII)
_LINK_UNITS = re.compile(
    r"(?=\d)(?:(?P<hours>\d{1,3})h)?(?:(?P<minutes>\d{1,4})m)?(?:(?P<seconds>\d{1,6})s)?",
    re.ASCII,
)
_AT = re.compile(
    r"(?:(?P<hours>\d{1,3}):(?=[0-5]\d:))?(?P<minutes>\d{1,3}):(?P<seconds>[0-5]\d)", re.ASCII
)


class CaptureError(Exception):
    pass


class TranscriptLine(FrozenModel):
    start: float
    text: str = Field(repr=False)


class Transcript(FrozenModel):
    language: str
    generated: bool
    lines: tuple[TranscriptLine, ...]


class NoTranscript(FrozenModel):
    reason: str


class TranscriptSource(Protocol):
    def fetch(self, video_id: str) -> Transcript | NoTranscript: ...


class CaptureResult(FrozenModel):
    path: Path
    transcript_lines: int
    missing_reason: str | None


class _Line(Protocol):
    text: str
    start: float


class _Subtitles(Protocol):
    language_code: str
    is_generated: bool

    def fetch(self) -> Iterable[_Line]: ...


class SubtitleLister(Protocol):
    def list(self, video_id: str) -> Iterable[_Subtitles]: ...


class _TimeoutAdapter(HTTPAdapter):
    def send(self, request: PreparedRequest, *args: Any, **kwargs: Any) -> Response:
        kwargs["timeout"] = kwargs.get("timeout") or _REQUEST_TIMEOUT_SECONDS
        return super().send(request, *args, **kwargs)


class YouTubeTranscripts:
    def __init__(self, lister: SubtitleLister | None = None) -> None:
        self._lister = lister or _library_client()

    def fetch(self, video_id: str) -> Transcript | NoTranscript:
        try:
            chosen = _choose(tuple(self._lister.list(video_id)))
            if chosen is None:
                return _no_subtitles(video_id)
            lines = tuple(
                TranscriptLine(start=line.start, text=line.text) for line in chosen.fetch()
            )
        except (VideoUnavailable, InvalidVideoId):
            raise CaptureError(f"video {video_id} does not exist") from None
        except (TranscriptsDisabled, NoTranscriptFound):
            return _no_subtitles(video_id)
        except RequestBlocked as error:
            return _failed(video_id, "YouTube refused the request", error)
        except (CouldNotRetrieveTranscript, RequestException, ParseError) as error:
            return _failed(video_id, "the request to YouTube failed", error)
        return Transcript(language=chosen.language_code, generated=chosen.is_generated, lines=lines)


def _library_client() -> YouTubeTranscriptApi:
    session = Session()
    session.mount("https://", _TimeoutAdapter())
    return YouTubeTranscriptApi(http_client=session)


def _choose(available: Sequence[_Subtitles]) -> _Subtitles | None:
    if not available:
        return None
    reference = next((track for track in available if track.is_generated), available[0])
    language = _primary_language(reference)
    written = (
        track
        for track in available
        if not track.is_generated and _primary_language(track) == language
    )
    return next(written, reference)


def _primary_language(track: _Subtitles) -> str:
    return track.language_code.split("-")[0].lower()


def _no_subtitles(video_id: str) -> NoTranscript:
    return NoTranscript(reason=f"video {video_id} has no subtitles")


def _failed(video_id: str, what: str, error: Exception) -> NoTranscript:
    return NoTranscript(reason=f"{what} for video {video_id} ({type(error).__name__})")


def capture(
    link: str,
    *,
    inbox: Path,
    source: TranscriptSource,
    images: Sequence[Path] = (),
    note: str | None = None,
    title: str | None = None,
    at: str | None = None,
    type_hint: str | None = None,
) -> CaptureResult:
    video_id, minute = parse_link(link, at)
    if type_hint is not None and not TYPE_HINT.fullmatch(type_hint):
        raise CaptureError(f"--type must be one word of lowercase letters and hyphens: {type_hint}")
    figures = dict(_read_image(path) for path in images)
    transcript = source.fetch(video_id)
    if isinstance(transcript, Transcript) and not transcript.lines:
        transcript = _no_subtitles(video_id)
    moment = datetime.now()
    url = f"https://www.youtube.com/watch?v={video_id}"
    shown_title = " ".join((title or "").split()) or f"YouTube video {video_id}"
    header = [
        f"title: {_header_value(shown_title)}",
        f"source: {url}" if minute is None else f"source: {url}&t={minute}s",
        f"date: {moment.date().isoformat()}",
    ]
    if type_hint is not None:
        header.append(f"type: {type_hint}")
    if figures:
        header.append("images:")
        header.extend(f"- {FIGURES_DIRECTORY}/{name}" for name in figures)
    content = "\n".join(["---", *header, "---", _body(note, transcript, minute), ""])
    try:
        encoded = content.encode()
    except UnicodeEncodeError:
        raise CaptureError("the title, note or transcript is not valid text") from None
    path = _write(inbox, f"youtube-{video_id}-{moment:%Y%m%d-%H%M%S}", encoded, figures)
    if isinstance(transcript, NoTranscript):
        return CaptureResult(path=path, transcript_lines=0, missing_reason=transcript.reason)
    return CaptureResult(path=path, transcript_lines=len(transcript.lines), missing_reason=None)


def parse_link(link: str, at: str | None = None) -> tuple[str, int | None]:
    """Give the video id and the captured second, which `at` takes over from the link."""
    refused = CaptureError(f"not a YouTube video link: {link}")
    try:
        parts = urlsplit(link)
    except ValueError:
        raise refused from None
    query = parse_qs(parts.query, keep_blank_values=True)
    host = parts.netloc.lower()
    if parts.scheme == "https" and host in _WATCH_HOSTS and parts.path == "/watch":
        video_id = query.get("v", [""])[0]
    elif parts.scheme == "https" and host in _SHORT_HOSTS:
        video_id = parts.path.removeprefix("/")
    else:
        raise refused
    if not _VIDEO_ID.fullmatch(video_id):
        raise refused
    minute = None
    if "t" in query:
        value = query["t"][0]
        minute = _seconds(_LINK_SECONDS.fullmatch(value) or _LINK_UNITS.fullmatch(value), value)
    if at is not None:
        minute = _seconds(_AT.fullmatch(at), at)
    return video_id, minute


def _seconds(match: re.Match[str] | None, value: str) -> int:
    if match is None:
        raise CaptureError(f"not a minute of a video: {value}")
    units = match.groupdict(default="0")
    return (
        int(units.get("hours", "0")) * 3600
        + int(units.get("minutes", "0")) * 60
        + int(units["seconds"])
    )


def _read_image(path: Path) -> tuple[str, bytes]:
    try:
        with path.open("rb") as stream:
            data = stream.read(_MAX_IMAGE_BYTES + 1)
    except (OSError, ValueError):
        raise CaptureError(f"cannot read the image: {path}") from None
    if len(data) > _MAX_IMAGE_BYTES:
        raise CaptureError(f"image over 10 MB: {path}")
    suffix = image_suffix(data)
    if suffix is None:
        raise CaptureError(f"image is not PNG or JPEG: {path}")
    return hashlib.sha256(data).hexdigest() + suffix, data


def _header_value(value: str) -> str:
    quoted = len(value) > 1 and value[0] == value[-1] and value[0] in "\"'"
    return f'"{value}"' if quoted else value


def _body(note: str | None, transcript: Transcript | NoTranscript, minute: int | None) -> str:
    sections = []
    text = normalize_line_endings(note or "").strip("\n")
    if text.strip():
        sections.append(f"## Note\n{text}")
    if isinstance(transcript, NoTranscript):
        lines = ["## Transcript", f"No transcript: {transcript.reason}."]
        if minute is not None:
            lines.append(_minute_marker(minute))
        sections.append("\n".join(lines))
    else:
        kind = "generated" if transcript.generated else "hand-written"
        heading = f"## Transcript ({transcript.language}, {kind})"
        sections.append("\n".join([heading, *_timed_lines(transcript, minute)]))
    return "\n\n".join(sections)


def _timed_lines(transcript: Transcript, minute: int | None) -> Iterator[str]:
    pending = minute
    for line in transcript.lines:
        if pending is not None and line.start > pending:
            yield _minute_marker(pending)
            pending = None
        yield f"[{_clock(int(line.start))}] {' '.join(line.text.split())}"
    if pending is not None:
        yield _minute_marker(pending)


def _minute_marker(second: int) -> str:
    return f"**Captured minute: {_clock(second)}**"


def _clock(seconds: int) -> str:
    minutes, second = divmod(seconds, 60)
    hours, minute = divmod(minutes, 60)
    return f"{hours}:{minute:02}:{second:02}" if hours else f"{minute:02}:{second:02}"


def _write(inbox: Path, stem: str, content: bytes, figures: dict[str, bytes]) -> Path:
    created: list[Path] = []
    complete = False
    try:
        if figures:
            folder = inbox / FIGURES_DIRECTORY
            if folder.is_symlink() or folder.is_junction():
                raise OSError(f"the images folder is a link: {folder}")
            folder.mkdir(parents=True, exist_ok=True)
            for name, data in figures.items():
                _store_image(folder / name, data, created)
        inbox.mkdir(parents=True, exist_ok=True)
        for number in count(1):
            path = inbox / (f"{stem}.md" if number == 1 else f"{stem}-{number}.md")
            if _create(path, content, created):
                break
        complete = True
        return path
    finally:
        if not complete:
            for leftover in created:
                leftover.unlink(missing_ok=True)


def _store_image(path: Path, data: bytes, created: list[Path]) -> None:
    if _create(path, data, created):
        return
    if path.is_symlink() or path.is_junction():
        raise OSError(f"an image file is a link: {path}")
    if path.read_bytes() != data:
        raise OSError(f"an image file does not match its name: {path}")


def _create(path: Path, data: bytes, created: list[Path]) -> bool:
    """Write a new file and record it, or tell that the name is taken."""
    try:
        stream = path.open("xb")
    except FileExistsError:
        return False
    created.append(path)
    with stream:
        stream.write(data)
    return True
