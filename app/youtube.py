"""YouTube URL parsing, oEmbed metadata lookup, and keyless HTML search."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

YOUTUBE_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_INITIAL_DATA_RE = re.compile(r"var ytInitialData\s*=\s*(\{.*?\});\s*</script>", re.DOTALL)
_TIMESTAMP_HMS_RE = re.compile(r"^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$", re.IGNORECASE)

_REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


class YouTubeError(RuntimeError):
    """Raised when a YouTube URL, embed check, or search fails."""

    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass
class YouTubeMediaInfo:
    """Room media descriptor for an embedded YouTube video."""

    video_id: str
    title: str
    channel: str = ""
    thumbnail: str = ""
    duration: float = 0.0
    duration_text: str = ""
    source_url: str = ""
    added_by: str = ""

    @property
    def source_type(self) -> str:
        return "youtube"

    @property
    def filename(self) -> str:
        return self.title or f"YouTube ({self.video_id})"

    def to_public_dict(self) -> dict[str, object]:
        return {
            "source_type": "youtube",
            "video_id": self.video_id,
            "title": self.title,
            "channel": self.channel,
            "thumbnail": self.thumbnail or f"https://i.ytimg.com/vi/{self.video_id}/hqdefault.jpg",
            "duration_text": self.duration_text,
            "source_url": self.source_url or f"https://www.youtube.com/watch?v={self.video_id}",
            "added_by": self.added_by,
            "filename": self.filename,
            "file_size": 0,
            "container": "YouTube",
            "mime_type": "video/youtube",
            "duration": round(float(self.duration or 0.0), 3),
            "total_bitrate_mbps": 0.0,
            "video_codec": "youtube",
            "width": 0,
            "height": 0,
            "resolution": "Adaptive",
            "fps": 0.0,
            "audio_codec": "aac/opus",
            "audio_channels": 2,
            "audio_channel_layout": "stereo",
            "audio_sample_rate": 48000,
            "audio_streams": [],
            "selected_audio_index": 0,
            "embedded_subtitles": [],
            "warnings": [],
            "is_compatible": True,
            "needs_remux": False,
            "is_remuxed": False,
        }


def _parse_start_time(raw_t: str | None) -> float:
    if not raw_t:
        return 0.0
    cleaned = raw_t.strip()
    if cleaned.isdigit():
        return float(max(0, int(cleaned)))
    match = _TIMESTAMP_HMS_RE.match(cleaned)
    if not match or not any(match.groups()):
        return 0.0
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2) or 0)
    seconds = int(match.group(3) or 0)
    return float(max(0, hours * 3600 + minutes * 60 + seconds))


def parse_youtube_url(raw: str) -> tuple[str, float] | None:
    """Extract (video_id, start_sec) from a YouTube URL or bare 11-char ID."""
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None

    if YOUTUBE_VIDEO_ID_RE.match(text):
        return text, 0.0

    candidate = text
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", candidate):
        if candidate.startswith(("www.", "youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be")):
            candidate = f"https://{candidate}"
        else:
            return None

    try:
        parsed = urllib.parse.urlparse(candidate)
    except ValueError:
        return None

    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]

    video_id: str | None = None
    qs = urllib.parse.parse_qs(parsed.query)
    path_parts = [p for p in parsed.path.split("/") if p]

    if host == "youtu.be":
        if path_parts:
            video_id = path_parts[0]
    elif host in {"youtube.com", "m.youtube.com", "music.youtube.com", "youtube-nocookie.com"}:
        if parsed.path == "/watch":
            video_id = (qs.get("v") or [None])[0]
        elif len(path_parts) >= 2 and path_parts[0] in {"shorts", "live", "embed", "v"}:
            video_id = path_parts[1]
    else:
        return None

    if not video_id or not YOUTUBE_VIDEO_ID_RE.match(video_id):
        return None

    raw_start = (qs.get("t") or qs.get("start") or [None])[0]
    if not raw_start and parsed.fragment:
        frag_qs = urllib.parse.parse_qs(parsed.fragment)
        raw_start = (frag_qs.get("t") or [None])[0]
    return video_id, _parse_start_time(raw_start)


def parse_duration_text(text: str | None) -> float:
    """Convert '7:45' or '1:02:15' to seconds; returns 0.0 if unparseable."""
    if not text or not isinstance(text, str):
        return 0.0
    parts = [p.strip() for p in text.strip().split(":")]
    if not parts or any(not p.isdigit() for p in parts):
        return 0.0
    total = 0
    for part in parts:
        total = total * 60 + int(part)
    return float(max(0, total))


def fetch_youtube_metadata(video_id: str) -> dict[str, Any]:
    """Fetch basic title/author/thumbnail via YouTube's public oEmbed endpoint."""
    if not YOUTUBE_VIDEO_ID_RE.match(video_id):
        raise YouTubeError("Invalid YouTube video ID.", status_code=400)

    watch_url = f"https://www.youtube.com/watch?v={video_id}"
    oembed_url = (
        "https://www.youtube.com/oembed?"
        + urllib.parse.urlencode({"url": watch_url, "format": "json"})
    )
    req = urllib.request.Request(oembed_url, headers=_REQUEST_HEADERS)

    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            payload = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        if exc.code in {401, 403}:
            raise YouTubeError(
                "This YouTube video has embedding disabled by the uploader.",
                status_code=422,
            ) from exc
        if exc.code == 404:
            raise YouTubeError("YouTube video not found or unavailable.", status_code=404) from exc
        raise YouTubeError(f"YouTube metadata lookup failed (HTTP {exc.code}).", status_code=502) from exc
    except Exception as exc:
        raise YouTubeError(f"Could not reach YouTube: {exc}", status_code=502) from exc

    title = str(payload.get("title") or f"YouTube ({video_id})").strip()
    channel = str(payload.get("author_name") or "").strip()
    thumbnail = str(
        payload.get("thumbnail_url") or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
    ).strip()
    return {
        "video_id": video_id,
        "title": title,
        "channel": channel,
        "thumbnail": thumbnail,
        "source_url": watch_url,
    }


def _runs_text(obj: Any) -> str:
    if not isinstance(obj, dict):
        return ""
    if "simpleText" in obj and isinstance(obj["simpleText"], str):
        return obj["simpleText"].strip()
    runs = obj.get("runs")
    if isinstance(runs, list):
        return "".join(str(r.get("text", "")) for r in runs if isinstance(r, dict)).strip()
    return ""


def search_youtube(query: str, *, limit: int = 12) -> list[dict[str, Any]]:
    """Search YouTube without an API key by parsing ytInitialData from search results."""
    cleaned = " ".join((query or "").split())
    if not cleaned:
        raise YouTubeError("Enter a search query.", status_code=400)
    if len(cleaned) > 120:
        cleaned = cleaned[:120]

    url = "https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": cleaned})
    req = urllib.request.Request(url, headers=_REQUEST_HEADERS)

    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            html_body = resp.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as exc:
        raise YouTubeError(f"YouTube search failed (HTTP {exc.code}).", status_code=502) from exc
    except Exception as exc:
        raise YouTubeError(f"YouTube search request failed: {exc}", status_code=502) from exc

    match = _INITIAL_DATA_RE.search(html_body)
    if not match:
        raise YouTubeError("Could not parse YouTube search results.", status_code=502)

    try:
        data = json.loads(match.group(1))
    except json.JSONDecodeError as exc:
        raise YouTubeError("Invalid YouTube search response.", status_code=502) from exc

    try:
        sections = (
            data["contents"]["twoColumnSearchResultsRenderer"]["primaryContents"]
            ["sectionListRenderer"]["contents"]
        )
    except (KeyError, TypeError):
        return []

    results: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for section in sections:
        if not isinstance(section, dict):
            continue
        items = section.get("itemSectionRenderer", {}).get("contents", [])
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            vr = item.get("videoRenderer")
            if not isinstance(vr, dict):
                continue
            vid = vr.get("videoId")
            if not isinstance(vid, str) or not YOUTUBE_VIDEO_ID_RE.match(vid) or vid in seen_ids:
                continue

            title = _runs_text(vr.get("title"))
            if not title:
                continue

            channel = _runs_text(vr.get("ownerText")) or _runs_text(vr.get("longBylineText"))
            duration_text = _runs_text(vr.get("lengthText"))
            is_live = not duration_text
            duration_sec = parse_duration_text(duration_text)

            thumbs = vr.get("thumbnail", {}).get("thumbnails")
            thumbnail = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
            if isinstance(thumbs, list) and thumbs:
                last_thumb = thumbs[-1]
                if isinstance(last_thumb, dict) and isinstance(last_thumb.get("url"), str):
                    thumbnail = last_thumb["url"]

            seen_ids.add(vid)
            results.append(
                {
                    "video_id": vid,
                    "title": title,
                    "channel": channel,
                    "duration_text": "LIVE" if is_live else duration_text,
                    "duration": duration_sec,
                    "is_live": is_live,
                    "thumbnail": thumbnail,
                    "source_url": f"https://www.youtube.com/watch?v={vid}",
                }
            )
            if len(results) >= limit:
                return results

    return results
