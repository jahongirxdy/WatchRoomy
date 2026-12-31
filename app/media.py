"""Media inspection via ffprobe, optional stream-copy remux, subtitle extraction, and Range streaming."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import sys
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import AsyncIterator, Callable

from fastapi import Request, Response
from fastapi.responses import StreamingResponse

from app.runtime import hidden_subprocess_kwargs
from app.subtitles import SubtitleError, SubtitleManager

logger = logging.getLogger("watchroomy.media")

CHUNK_SIZE = 512 * 1024  # 512 KiB

TEXT_SUB_CODECS = {"subrip", "srt", "ass", "ssa", "webvtt", "mov_text", "text"}
BITMAP_SUB_CODECS = {
    "hdmv_pgs_subtitle",
    "pgssub",
    "dvd_subtitle",
    "vobsub",
    "dvb_subtitle",
    "xsub",
}
WARN_VIDEO_CODECS = {"hevc", "h265", "av1"}

_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")


class MediaError(RuntimeError):
    """Raised when media tools are missing or the input media is unreadable/corrupted."""


@dataclass
class AudioStream:
    audio_index: int
    stream_index: int
    codec_name: str
    channels: int
    channel_layout: str
    sample_rate: int
    language: str
    title: str

    def to_dict(self) -> dict[str, object]:
        return {
            "audio_index": self.audio_index,
            "stream_index": self.stream_index,
            "codec_name": self.codec_name,
            "channels": self.channels,
            "channel_layout": self.channel_layout,
            "sample_rate": self.sample_rate,
            "language": self.language,
            "title": self.title,
        }


@dataclass
class EmbeddedSubStream:
    stream_index: int
    codec_name: str
    language: str
    title: str
    is_text: bool
    is_bitmap: bool

    def to_dict(self) -> dict[str, object]:
        return {
            "stream_index": self.stream_index,
            "codec_name": self.codec_name,
            "language": self.language,
            "title": self.title,
            "is_text": self.is_text,
            "is_bitmap": self.is_bitmap,
        }


@dataclass
class MediaInfo:
    path: Path
    filename: str
    file_size: int
    container: str
    mime_type: str
    duration: float
    total_bitrate_mbps: float
    video_codec: str
    width: int
    height: int
    resolution: str
    fps: float
    audio_codec: str
    audio_channels: int
    audio_channel_layout: str
    audio_sample_rate: int
    audio_streams: list[AudioStream] = field(default_factory=list)
    selected_audio_index: int = 0
    embedded_subtitles: list[EmbeddedSubStream] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    is_remuxed: bool = False
    stream_id: str = field(default_factory=lambda: secrets.token_hex(12))

    @property
    def source_type(self) -> str:
        return "local"

    @property
    def is_compatible(self) -> bool:
        return len(self.warnings) == 0

    @property
    def needs_remux(self) -> bool:
        ext = self.path.suffix.lower()
        non_mp4_container = ext != ".mp4"
        bad_audio = bool(self.audio_codec) and (self.audio_codec != "aac" or self.audio_channels > 2)
        return non_mp4_container or bad_audio

    def to_public_dict(self) -> dict[str, object]:
        return {
            "source_type": "local",
            "stream_id": self.stream_id,
            "filename": self.filename,
            "file_size": self.file_size,
            "container": self.container,
            "mime_type": self.mime_type,
            "duration": round(self.duration, 3),
            "total_bitrate_mbps": round(self.total_bitrate_mbps, 2),
            "video_codec": self.video_codec,
            "width": self.width,
            "height": self.height,
            "resolution": self.resolution,
            "fps": round(self.fps, 3),
            "audio_codec": self.audio_codec,
            "audio_channels": self.audio_channels,
            "audio_channel_layout": self.audio_channel_layout,
            "audio_sample_rate": self.audio_sample_rate,
            "audio_streams": [a.to_dict() for a in self.audio_streams],
            "selected_audio_index": self.selected_audio_index,
            "embedded_subtitles": [s.to_dict() for s in self.embedded_subtitles],
            "warnings": list(self.warnings),
            "is_compatible": self.is_compatible,
            "needs_remux": self.needs_remux,
            "is_remuxed": self.is_remuxed,
        }


def verify_media_tools() -> tuple[str, str]:
    """Ensure ffmpeg and ffprobe are installed and available in PATH."""
    ffmpeg_bin = shutil.which("ffmpeg")
    ffprobe_bin = shutil.which("ffprobe")
    missing = []
    if not ffmpeg_bin:
        missing.append("ffmpeg")
    if not ffprobe_bin:
        missing.append("ffprobe")
    if missing:
        raise MediaError(
            f"Missing required system media tool(s): {', '.join(missing)}. "
            "Install FFmpeg: Windows 'winget install Gyan.FFmpeg', macOS 'brew install ffmpeg', Arch 'sudo pacman -S ffmpeg'."
        )
    return ffmpeg_bin, ffprobe_bin


def _parse_fps(rate_str: str | None) -> float:
    if not rate_str or rate_str == "0/0":
        return 0.0
    if "/" in rate_str:
        num_s, den_s = rate_str.split("/", 1)
        try:
            num = float(num_s)
            den = float(den_s)
            return (num / den) if den > 0 else 0.0
        except ValueError:
            return 0.0
    try:
        return float(rate_str)
    except ValueError:
        return 0.0


def _detect_container_and_mime(path: Path, format_name: str) -> tuple[str, str, bool]:
    ext = path.suffix.lower()
    fmt_tokens = {tok.strip().lower() for tok in format_name.split(",") if tok.strip()}

    if ext == ".webm":
        return "WebM", "video/webm", True
    if ext in {".mp4", ".m4v"} or (ext != ".mkv" and "mp4" in fmt_tokens and "matroska" not in fmt_tokens):
        return "MP4", "video/mp4", True
    if ext == ".mov" or "mov" in fmt_tokens:
        return "MOV", "video/mp4", False
    if ext == ".mkv" or "matroska" in fmt_tokens:
        return "MKV (Matroska)", "video/x-matroska", False
    return (format_name or ext.lstrip(".").upper() or "Unknown"), "application/octet-stream", False


def inspect_media(movie_path: Path, *, is_remuxed: bool = False, audio_index: int = 0) -> MediaInfo:
    """Run ffprobe on movie_path and collect stream metadata + compatibility warnings."""
    if not movie_path.is_file():
        raise MediaError(f"Movie file does not exist: {movie_path}")

    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(movie_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, **hidden_subprocess_kwargs())
    if proc.returncode != 0:
        err_detail = (proc.stderr or "").strip()
        if "moov atom not found" in err_detail.lower():
            raise MediaError(
                f"MP4 moov atom is missing or the file is incomplete/corrupted ({movie_path.name}). "
                "Re-muxing with faststart or re-exporting is required."
            )
        raise MediaError(f"ffprobe failed for '{movie_path.name}': {err_detail or 'corrupted or unsupported media'}")

    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise MediaError(f"Failed to parse ffprobe output for '{movie_path.name}': {exc}") from exc

    fmt = data.get("format") or {}
    streams = data.get("streams") or []
    if not streams:
        raise MediaError(f"No media streams found in '{movie_path.name}'. File may be corrupted.")

    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video_stream is None:
        raise MediaError(f"No video stream found in '{movie_path.name}'.")

    raw_audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
    audio_streams: list[AudioStream] = []
    for a_idx, s in enumerate(raw_audio_streams):
        tags = s.get("tags") or {}
        sr_raw = s.get("sample_rate") or 0
        try:
            sr_val = int(sr_raw)
        except (TypeError, ValueError):
            sr_val = 0
        audio_streams.append(
            AudioStream(
                audio_index=a_idx,
                stream_index=int(s.get("index", 0)),
                codec_name=str(s.get("codec_name") or "unknown").lower(),
                channels=int(s.get("channels") or 0),
                channel_layout=str(s.get("channel_layout") or ""),
                sample_rate=sr_val,
                language=str(tags.get("language") or "und"),
                title=str(tags.get("title") or tags.get("handler_name") or ""),
            )
        )

    if audio_streams and (audio_index < 0 or audio_index >= len(audio_streams)):
        raise MediaError(
            f"Requested --audio-track {audio_index} is out of range (file has {len(audio_streams)} audio track(s): 0..{len(audio_streams) - 1})."
        )
    selected_audio = audio_streams[audio_index] if audio_streams else None
    audio_stream = raw_audio_streams[audio_index] if raw_audio_streams else None

    file_size = movie_path.stat().st_size
    try:
        duration = float(fmt.get("duration") or video_stream.get("duration") or 0.0)
    except (TypeError, ValueError):
        duration = 0.0

    if duration <= 0.0:
        raise MediaError(f"Media duration is 0s or unreadable in '{movie_path.name}'; file may be corrupted or missing moov atom.")

    bit_rate_raw = fmt.get("bit_rate")
    try:
        bit_rate_bps = float(bit_rate_raw) if bit_rate_raw else (file_size * 8.0 / duration)
    except (TypeError, ValueError):
        bit_rate_bps = file_size * 8.0 / duration
    total_bitrate_mbps = bit_rate_bps / 1_000_000.0

    format_name = str(fmt.get("format_name") or "")
    container, mime_type, is_browser_container = _detect_container_and_mime(movie_path, format_name)

    video_codec = str(video_stream.get("codec_name") or "unknown").lower()
    width = int(video_stream.get("width") or 0)
    height = int(video_stream.get("height") or 0)
    resolution = f"{width}x{height}" if width and height else "unknown"
    fps = _parse_fps(video_stream.get("avg_frame_rate")) or _parse_fps(video_stream.get("r_frame_rate"))

    audio_codec = selected_audio.codec_name if selected_audio else ""
    audio_channels = selected_audio.channels if selected_audio else 0
    audio_layout = selected_audio.channel_layout if selected_audio else ""
    audio_sample_rate = selected_audio.sample_rate if selected_audio else 0

    embedded_subs: list[EmbeddedSubStream] = []
    for s in streams:
        if s.get("codec_type") != "subtitle":
            continue
        codec = str(s.get("codec_name") or "unknown").lower()
        tags = s.get("tags") or {}
        lang = str(tags.get("language") or "und")
        title = str(tags.get("title") or tags.get("handler_name") or "")
        is_text = codec in TEXT_SUB_CODECS
        is_bitmap = codec in BITMAP_SUB_CODECS
        embedded_subs.append(
            EmbeddedSubStream(
                stream_index=int(s.get("index", 0)),
                codec_name=codec,
                language=lang,
                title=title,
                is_text=is_text,
                is_bitmap=is_bitmap,
            )
        )

    warnings: list[str] = []
    if not is_browser_container:
        warnings.append(
            f"Container '{container}' is not MP4/WebM; many browsers cannot play or seek it reliably without --remux."
        )
    if video_codec in WARN_VIDEO_CODECS:
        warnings.append(
            f"Video codec '{video_codec.upper()}' has inconsistent browser/OS hardware decode support (H.264 is most universal)."
        )
    if audio_stream:
        if container == "WebM":
            if audio_codec not in {"opus", "vorbis"}:
                warnings.append(
                    f"Audio codec '{audio_codec.upper()}' in WebM may not play in browsers (expected Opus/Vorbis or MP4+AAC)."
                )
        elif audio_codec != "aac":
            warnings.append(
                f"Audio codec '{audio_codec.upper()}' is not AAC; browsers may play silence or fail to decode without --remux."
            )
        if audio_channels > 2:
            warnings.append(
                f"Audio has {audio_channels} channels ({audio_layout or 'surround'}); stereo downmix in browsers can cause silent or quiet dialogue."
            )

    return MediaInfo(
        path=movie_path,
        filename=movie_path.name,
        file_size=file_size,
        container=container,
        mime_type=mime_type,
        duration=duration,
        total_bitrate_mbps=total_bitrate_mbps,
        video_codec=video_codec,
        width=width,
        height=height,
        resolution=resolution,
        fps=fps,
        audio_codec=audio_codec,
        audio_channels=audio_channels,
        audio_channel_layout=audio_layout,
        audio_sample_rate=audio_sample_rate,
        audio_streams=audio_streams,
        selected_audio_index=audio_index if audio_streams else 0,
        embedded_subtitles=embedded_subs,
        warnings=warnings,
        is_remuxed=is_remuxed,
    )


def compute_movie_cache_hash(movie_path: Path, audio_index: int = 0) -> str:
    st = movie_path.stat()
    payload = f"{movie_path.resolve()}::{st.st_size}::{st.st_mtime_ns}::a={audio_index}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


def extract_embedded_subtitles(
    movie_path: Path,
    media_info: MediaInfo,
    cache_dir: Path,
    subtitle_manager: SubtitleManager,
) -> list[str]:
    """Extract embedded text subtitle streams into .vtt cache tracks; warn and skip bitmap subs."""
    extracted_labels: list[str] = []
    if not media_info.embedded_subtitles:
        return extracted_labels

    tmp_dir = cache_dir / "tmp_subs"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    for idx, sub in enumerate(media_info.embedded_subtitles, start=1):
        if sub.is_bitmap or not sub.is_text:
            logger.warning(
                "Skipping embedded subtitle stream #%d (%s, lang=%s): bitmap/unsupported subtitles cannot be extracted without burning into frames.",
                sub.stream_index,
                sub.codec_name,
                sub.language,
            )
            continue

        tmp_vtt = tmp_dir / f"stream_{sub.stream_index}.vtt"
        cmd = [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(movie_path),
            "-map",
            f"0:{sub.stream_index}",
            "-c:s",
            "webvtt",
            str(tmp_vtt),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, **hidden_subprocess_kwargs())
        if proc.returncode != 0 or not tmp_vtt.is_file():
            logger.warning(
                "Failed to extract subtitle stream #%d (%s): %s",
                sub.stream_index,
                sub.codec_name,
                (proc.stderr or "").strip(),
            )
            continue

        label_parts = []
        if sub.title:
            label_parts.append(sub.title)
        elif sub.language and sub.language != "und":
            label_parts.append(sub.language.upper())
        else:
            label_parts.append(f"Embedded Track {idx}")
        if sub.title and sub.language and sub.language != "und" and sub.language.lower() not in sub.title.lower():
            label_parts.append(f"({sub.language.upper()})")
        label = " ".join(label_parts)

        try:
            raw = tmp_vtt.read_bytes()
            track, _ = subtitle_manager.add_from_bytes(
                raw,
                f"embedded_{sub.stream_index}.vtt",
                label=label,
                lang=sub.language,
                source="embedded",
            )
            extracted_labels.append(track.label)
        except SubtitleError as exc:
            logger.warning("Skipping extracted subtitle stream #%d: %s", sub.stream_index, exc)
        finally:
            tmp_vtt.unlink(missing_ok=True)

    return extracted_labels


def pick_movie_native_dialog(initial_dir: Path) -> Path | None:
    """Open the host OS native file picker dialog and return the chosen video Path, or None if cancelled."""
    start_dir = initial_dir.expanduser().resolve()
    if not start_dir.is_dir():
        start_dir = Path.home().resolve()
    start_arg = str(start_dir) + os.sep

    if sys.platform == "darwin" and shutil.which("osascript"):
        escaped_dir = str(start_dir).replace('"', '\\"')
        script = (
            f'POSIX path of (choose file with prompt "Select Movie for WatchRoomy" '
            f'default location (POSIX file "{escaped_dir}"))'
        )
        proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
        if proc.returncode == 0 and proc.stdout.strip():
            return Path(proc.stdout.strip()).expanduser().resolve()
        if "User canceled" in (proc.stderr or "") or proc.returncode == 1:
            return None

    if shutil.which("zenity"):
        cmd = [
            "zenity",
            "--file-selection",
            "--title=Select Movie for WatchRoomy",
            f"--filename={start_arg}",
            "--file-filter=Video files (*.mp4 *.mkv *.webm *.mov *.m4v *.avi) | *.mp4 *.mkv *.webm *.mov *.m4v *.avi *.MP4 *.MKV *.WEBM *.MOV *.M4V *.AVI",
            "--file-filter=All files | *",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, **hidden_subprocess_kwargs())
        if proc.returncode == 0 and proc.stdout.strip():
            return Path(proc.stdout.strip()).expanduser().resolve()
        if proc.returncode == 1:
            return None

    if shutil.which("yad"):
        cmd = [
            "yad",
            "--file",
            "--title=Select Movie for WatchRoomy",
            f"--filename={start_arg}",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, **hidden_subprocess_kwargs())
        if proc.returncode == 0 and proc.stdout.strip():
            return Path(proc.stdout.strip()).expanduser().resolve()
        if proc.returncode == 1:
            return None

    # Fallback to Python tkinter file dialog
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        selected = filedialog.askopenfilename(
            initialdir=str(start_dir),
            title="Select Movie for WatchRoomy",
            filetypes=[
                ("Video files", "*.mp4 *.mkv *.webm *.mov *.m4v *.avi"),
                ("All files", "*.*"),
            ],
        )
        root.destroy()
        return Path(selected).expanduser().resolve() if selected else None
    except Exception as exc:
        raise MediaError(f"Could not open native file picker: {exc}") from exc


def remux_to_mp4(
    movie_path: Path,
    media_info: MediaInfo,
    cache_dir: Path,
    *,
    audio_index: int = 0,
    on_progress: Callable[[int], None] | None = None,
) -> MediaInfo:
    """Stream-copy video (and copy AAC <=2ch or transcode audio to stereo AAC) into .watchroomy_cache/<hash>.mp4."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    if media_info.audio_streams and (audio_index < 0 or audio_index >= len(media_info.audio_streams)):
        raise MediaError(
            f"Requested audio track {audio_index} is out of range (0..{len(media_info.audio_streams) - 1})."
        )

    cache_hash = compute_movie_cache_hash(movie_path, audio_index=audio_index)
    out_path = cache_dir / f"{cache_hash}.mp4"
    tmp_path = cache_dir / f"{cache_hash}.{secrets.token_hex(8)}.tmp.mp4"

    if out_path.is_file() and out_path.stat().st_size > 0:
        try:
            cached_info = inspect_media(out_path, is_remuxed=True)
            cached_info.selected_audio_index = audio_index
            if on_progress:
                on_progress(100)
            print(f"[remux] Reusing cached stream-copy MP4: {out_path}")
            return cached_info
        except MediaError:
            out_path.unlink(missing_ok=True)

    target_audio = media_info.audio_streams[audio_index] if media_info.audio_streams else None
    target_audio_codec = target_audio.codec_name if target_audio else media_info.audio_codec
    target_audio_channels = target_audio.channels if target_audio else media_info.audio_channels
    audio_is_browser_aac = target_audio_codec == "aac" and 0 < target_audio_channels <= 2
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-i",
        str(movie_path),
        "-map",
        "0:v:0",
        "-map",
        f"0:a:{audio_index}?",
        "-sn",
        "-c:v",
        "copy",
    ]
    if target_audio_codec:
        if audio_is_browser_aac:
            cmd.extend(["-c:a", "copy"])
        else:
            cmd.extend(["-c:a", "aac", "-ac", "2", "-b:a", "192k"])
    else:
        cmd.append("-an")

    cmd.extend(["-movflags", "+faststart", "-progress", "pipe:1", "-nostats", str(tmp_path)])

    duration_us = max(media_info.duration * 1_000_000.0, 1.0)
    print(f"[remux] Starting stream-copy remux -> {out_path.name} (original file untouched)")

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        bufsize=1,
        **hidden_subprocess_kwargs(),
    )
    recent_output: deque[str] = deque(maxlen=32)
    last_printed_pct = -1
    try:
        if proc.stdout:
            for line in proc.stdout:
                line = line.strip()
                recent_output.append(line)
                if line.startswith("out_time_us="):
                    val = line.split("=", 1)[1]
                    if val.isdigit():
                        pct = min(99, int((int(val) / duration_us) * 100))
                        if pct >= last_printed_pct + 2 or pct == 99:
                            last_printed_pct = pct
                            if on_progress:
                                on_progress(pct)
                            sys.stdout.write(f"\r[remux] Progress: {pct:3d}%")
                            sys.stdout.flush()
                elif line == "progress=end":
                    if on_progress:
                        on_progress(100)
                    sys.stdout.write("\r[remux] Progress: 100%\n")
                    sys.stdout.flush()
        ret = proc.wait()
        if ret != 0:
            tmp_path.unlink(missing_ok=True)
            detail = "\n".join(recent_output)
            raise MediaError(f"ffmpeg remux failed (exit {ret}): {detail}")
    except Exception:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)
        tmp_path.unlink(missing_ok=True)
        raise

    os.replace(tmp_path, out_path)
    remuxed_info = inspect_media(out_path, is_remuxed=True)
    remuxed_info.selected_audio_index = audio_index
    return remuxed_info


def _parse_range_header(range_header: str, file_size: int) -> tuple[int, int] | None:
    """Parse HTTP Range header; return (start, end) inclusive or None if unsatisfiable/invalid."""
    match = _RANGE_RE.match(range_header.strip())
    if not match or file_size <= 0:
        return None
    start_s, end_s = match.group(1), match.group(2)
    if start_s == "" and end_s == "":
        return None

    if start_s == "":
        # Suffix range: bytes=-suffix
        suffix = int(end_s)
        if suffix <= 0:
            return None
        start = max(0, file_size - suffix)
        end = file_size - 1
        return start, end

    start = int(start_s)
    if start >= file_size:
        return None

    if end_s == "":
        end = file_size - 1
    else:
        end = min(int(end_s), file_size - 1)
        if end < start:
            return None

    return start, end


def _read_chunk(fh, remaining: int) -> bytes:
    return fh.read(min(CHUNK_SIZE, remaining))


async def stream_video_response(request: Request, video_path: Path, mime_type: str) -> Response:
    """Serve HEAD and GET /api/video with safe async HTTP Range streaming."""
    if not video_path.is_file():
        return Response(status_code=404, content="Video file not found")

    file_size = video_path.stat().st_size
    range_header = request.headers.get("range")

    if range_header:
        parsed = _parse_range_header(range_header, file_size)
        if parsed is None:
            return Response(
                status_code=416,
                headers={
                    "Accept-Ranges": "bytes",
                    "Content-Range": f"bytes */{file_size}",
                },
            )
        start, end = parsed
        status_code = 206
    else:
        start = 0
        end = max(0, file_size - 1)
        status_code = 200

    content_length = (end - start + 1) if file_size > 0 else 0
    headers = {
        "Accept-Ranges": "bytes",
        "Content-Length": str(content_length),
        "Content-Type": mime_type,
        "Cache-Control": "no-store",
    }
    if status_code == 206:
        headers["Content-Range"] = f"bytes {start}-{end}/{file_size}"

    if request.method == "HEAD":
        return Response(status_code=status_code, headers=headers)

    async def file_iterator() -> AsyncIterator[bytes]:
        fh = None
        try:
            fh = await asyncio.to_thread(open, video_path, "rb")
            await asyncio.to_thread(fh.seek, start)
            remaining = content_length
            while remaining > 0:
                if await request.is_disconnected():
                    break
                chunk = await asyncio.to_thread(_read_chunk, fh, remaining)
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, asyncio.CancelledError):
            return
        finally:
            if fh is not None:
                try:
                    await asyncio.to_thread(fh.close)
                except Exception:
                    pass

    return StreamingResponse(
        file_iterator(),
        status_code=status_code,
        headers=headers,
        media_type=mime_type,
    )
