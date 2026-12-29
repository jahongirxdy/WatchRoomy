"""Subtitle parsing, encoding detection, SRT->VTT conversion, and sanitization."""

from __future__ import annotations

import html
import re
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

MAX_SUBTITLE_BYTES = 5 * 1024 * 1024  # 5 MB

_TIMESTAMP_RE = re.compile(
    r"^\s*(?:(\d{1,2}):)?(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(?:(\d{1,2}):)?(\d{2}):(\d{2})[,.](\d{3})(.*)$"
)
_ASS_OVERRIDE_RE = re.compile(r"\{\\[^}]*\}")
_ALLOWED_TAG_RE = re.compile(r"<\s*(/?)\s*(i|b|u)\b[^>]*>", re.IGNORECASE)
_DROP_FONT_TAG_RE = re.compile(r"<\s*/?\s*(?:font|c(?:\.[^>\s]+)?|v(?:\s+[^>]*)?|lang(?:\s+[^>]*)?)\b[^>]*>", re.IGNORECASE)
_VTT_SETTING_RE = re.compile(r"^(?:vertical|line|position|size|align):[a-zA-Z0-9%.,+-]+$")

# Bytes invalid in cp1251 vs cp1252
_CP1251_INVALID = {0x98}
_CP1252_INVALID = {0x81, 0x8D, 0x8F, 0x90, 0x9D}


class SubtitleError(ValueError):
    """Raised when a subtitle file is invalid, unsupported, or too large."""


@dataclass(frozen=True)
class SubtitleTrack:
    """Metadata for a registered, sanitized WebVTT subtitle track."""

    id: str
    label: str
    lang: str
    source: Literal["cli", "embedded", "upload"]
    filename: str
    vtt_path: Path

    def to_public_dict(self) -> dict[str, str]:
        return {
            "id": self.id,
            "label": self.label,
            "lang": self.lang,
            "source": self.source,
            "filename": self.filename,
            "url": f"/api/subtitles/{self.id}.vtt",
        }


def _looks_like_cp1251(raw: bytes) -> bool:
    """Distinguish Cyrillic cp1251 from Western European cp1252 on 8-bit text."""
    cyrillic_bytes = 0
    ascii_alpha = 0
    consecutive_high_pairs = 0
    prev_high = False

    for b in raw:
        is_cyr_letter = (0xC0 <= b <= 0xFF) or b in (0xA8, 0xB8)
        if is_cyr_letter:
            cyrillic_bytes += 1
            if prev_high and (0xC0 <= b <= 0xFF):
                consecutive_high_pairs += 1
            prev_high = 0xC0 <= b <= 0xFF
        else:
            prev_high = False
            if (0x41 <= b <= 0x5A) or (0x61 <= b <= 0x7A):
                ascii_alpha += 1

    if consecutive_high_pairs >= 2:
        return True
    if cyrillic_bytes >= 2 and cyrillic_bytes > ascii_alpha:
        return True
    return False


def decode_subtitle_bytes(raw: bytes) -> tuple[str, str]:
    """Decode subtitle bytes via fallback chain: utf-8-sig, utf-8, cp1251, cp1252, latin-1."""
    if not raw:
        return "", "utf-8"

    if raw.startswith(b"\xef\xbb\xbf"):
        try:
            return raw.decode("utf-8-sig"), "utf-8-sig"
        except UnicodeDecodeError:
            pass

    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass

    byte_set = set(raw)
    can_cp1251 = not bool(byte_set & _CP1251_INVALID)
    can_cp1252 = not bool(byte_set & _CP1252_INVALID)

    if can_cp1251 and can_cp1252:
        if _looks_like_cp1251(raw):
            return raw.decode("cp1251"), "cp1251"
        return raw.decode("cp1252"), "cp1252"

    if can_cp1251:
        try:
            return raw.decode("cp1251"), "cp1251"
        except UnicodeDecodeError:
            pass

    if can_cp1252:
        try:
            return raw.decode("cp1252"), "cp1252"
        except UnicodeDecodeError:
            pass

    return raw.decode("latin-1"), "latin-1"


def sanitize_cue_text(text: str) -> str:
    """Preserve only stripped <i>, <b>, <u> styling tags; escape everything else."""
    # Remove ASS/SSA inline override blocks like {\an8}
    cleaned = _ASS_OVERRIDE_RE.sub("", text)
    # Remove benign subtitle formatting wrappers such as <font color="...">...</font>
    cleaned = _DROP_FONT_TAG_RE.sub("", cleaned)

    # Tokenize around allowed <i>, <b>, <u> tags so all other text is escaped safely
    parts: list[str] = []
    last_idx = 0
    for match in _ALLOWED_TAG_RE.finditer(cleaned):
        start, end = match.span()
        if start > last_idx:
            segment = cleaned[last_idx:start]
            parts.append(html.escape(html.unescape(segment), quote=False))
        slash = "/" if match.group(1) else ""
        tag = match.group(2).lower()
        parts.append(f"<{slash}{tag}>")
        last_idx = end

    if last_idx < len(cleaned):
        tail = cleaned[last_idx:]
        parts.append(html.escape(html.unescape(tail), quote=False))

    return "".join(parts).strip()


def _format_vtt_ts(hours: str | None, minutes: str, seconds: str, millis: str) -> str:
    h = int(hours) if hours is not None else 0
    return f"{h:02d}:{int(minutes):02d}:{int(seconds):02d}.{millis}"


def _filter_vtt_settings(raw_settings: str) -> str:
    tokens = [tok for tok in raw_settings.strip().split() if _VTT_SETTING_RE.match(tok)]
    return (" " + " ".join(tokens)) if tokens else ""


def convert_to_vtt(text: str, ext: str) -> str:
    """Normalize line endings and convert .srt or .vtt text into sanitized WebVTT."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    ext_lower = ext.lower()

    if ext_lower not in {".srt", ".vtt"}:
        raise SubtitleError(f"Unsupported subtitle extension '{ext}'. Only .srt and .vtt are supported.")

    blocks = re.split(r"\n[ \t]*\n+", normalized.strip())
    vtt_cues: list[str] = []

    for idx, block in enumerate(blocks):
        lines = [line.rstrip() for line in block.split("\n") if line.strip() != ""]
        if not lines:
            continue

        # Skip WebVTT header and metadata blocks (STYLE/REGION/NOTE)
        first_upper = lines[0].strip().upper()
        if idx == 0 and first_upper.startswith("WEBVTT"):
            continue
        if first_upper.startswith("NOTE") or first_upper.startswith("STYLE") or first_upper.startswith("REGION"):
            continue

        ts_line_idx = 0
        if len(lines) >= 2 and not _TIMESTAMP_RE.match(lines[0]) and _TIMESTAMP_RE.match(lines[1]):
            # Optional numeric SRT cue ID or VTT cue identifier
            ts_line_idx = 1

        ts_match = _TIMESTAMP_RE.match(lines[ts_line_idx])
        if not ts_match:
            continue

        start_ts = _format_vtt_ts(ts_match.group(1), ts_match.group(2), ts_match.group(3), ts_match.group(4))
        end_ts = _format_vtt_ts(ts_match.group(5), ts_match.group(6), ts_match.group(7), ts_match.group(8))
        settings = _filter_vtt_settings(ts_match.group(9) or "")

        payload_lines = [sanitize_cue_text(line) for line in lines[ts_line_idx + 1 :]]
        payload_lines = [line for line in payload_lines if line != ""]
        if not payload_lines:
            continue

        vtt_cues.append(f"{start_ts} --> {end_ts}{settings}\n" + "\n".join(payload_lines))

    if not vtt_cues:
        return "WEBVTT\n\n"

    return "WEBVTT\n\n" + "\n\n".join(vtt_cues) + "\n"


def sanitize_label(label: str, fallback: str = "Subtitles") -> str:
    """Clean subtitle display label for safe UI rendering."""
    cleaned = "".join(ch for ch in label if ord(ch) >= 32 and ord(ch) != 127).strip()
    return (cleaned[:48] if cleaned else fallback)


class SubtitleManager:
    """Manages sanitized WebVTT tracks stored inside the WatchRoomy cache directory."""

    def __init__(self, cache_dir: Path) -> None:
        self.subs_dir = cache_dir / "subs"
        self.subs_dir.mkdir(parents=True, exist_ok=True)
        self._tracks: dict[str, SubtitleTrack] = {}

    def add_from_bytes(
        self,
        raw: bytes,
        original_filename: str,
        *,
        label: str | None = None,
        lang: str = "und",
        source: Literal["cli", "embedded", "upload"] = "upload",
    ) -> tuple[SubtitleTrack, str]:
        if len(raw) > MAX_SUBTITLE_BYTES:
            raise SubtitleError("Subtitle file exceeds the 5 MB upload limit.")

        safe_name = Path(original_filename).name
        ext = Path(safe_name).suffix.lower()
        if ext not in {".srt", ".vtt"}:
            raise SubtitleError("Only .srt and .vtt subtitle files are supported.")

        decoded_text, detected_encoding = decode_subtitle_bytes(raw)
        vtt_text = convert_to_vtt(decoded_text, ext)

        track_id = secrets.token_hex(8)
        vtt_path = self.subs_dir / f"{track_id}.vtt"
        vtt_path.write_text(vtt_text, encoding="utf-8")

        display_label = sanitize_label(label or Path(safe_name).stem, fallback=f"Track {len(self._tracks) + 1}")
        track = SubtitleTrack(
            id=track_id,
            label=display_label,
            lang=sanitize_label(lang, fallback="und")[:12],
            source=source,
            filename=f"{Path(safe_name).stem}.vtt",
            vtt_path=vtt_path,
        )
        self._tracks[track.id] = track
        return track, detected_encoding

    def add_from_file(
        self,
        file_path: Path,
        *,
        label: str | None = None,
        lang: str = "und",
        source: Literal["cli", "embedded", "upload"] = "cli",
    ) -> tuple[SubtitleTrack, str]:
        if not file_path.is_file():
            raise SubtitleError(f"Subtitle file not found: {file_path}")
        raw = file_path.read_bytes()
        return self.add_from_bytes(
            raw,
            file_path.name,
            label=label,
            lang=lang,
            source=source,
        )

    def get_track(self, sub_id: str) -> SubtitleTrack | None:
        if not re.fullmatch(r"[a-f0-9]{16}", sub_id):
            return None
        return self._tracks.get(sub_id)

    def list_tracks(self) -> list[dict[str, str]]:
        return [track.to_public_dict() for track in self._tracks.values()]

    def clear_tracks(self) -> None:
        self._tracks.clear()
