"""WatchRoomy FastAPI application, CLI entrypoint, token auth, and lifecycle management."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import secrets
import shutil
import socket
import sys
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import uvicorn
from fastapi import FastAPI, File, Request, Response, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from app.console import ConsoleBuffer, TunnelManager, augment_tunnel_tool_paths
from app.media import (
    MediaError,
    MediaInfo,
    extract_embedded_subtitles,
    inspect_media,
    pick_movie_native_dialog,
    remux_to_mp4,
    stream_video_response,
    verify_media_tools,
)
from app.room import RoomManager
from app.runtime import APP_VERSION, bundle_root, default_cache_dir, stream_is_interactive_tty
from app.subtitles import MAX_SUBTITLE_BYTES, SubtitleError, SubtitleManager
from app.updater import get_cached_update_status
from app.youtube import (
    YouTubeError,
    fetch_youtube_metadata,
    parse_youtube_url,
    search_youtube,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("watchroomy")
PROJECT_ROOT = bundle_root()
STATIC_DIR = PROJECT_ROOT / "static"
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".mov", ".m4v", ".avi"}

ROOM_COOKIE = "watchroomy_token"
HOST_COOKIE = "watchroomy_host"


@dataclass
class AppConfig:
    movie_path: Path | None
    original_media_info: MediaInfo | None
    cache_dir: Path
    room_token: str
    host_token: str
    browse_root: Path
    default_dir: Path
    host: str = "127.0.0.1"
    port: int = 8000
    host_locked: bool = False
    idle_shutdown_sec: int = 0
    auto_tunnel: bool = False


def _const_eq(a: str | None, b: str) -> bool:
    if not a:
        return False
    return secrets.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def _extract_room_token(request_or_ws: Request | WebSocket) -> str | None:
    return request_or_ws.query_params.get("token") or request_or_ws.cookies.get(ROOM_COOKIE)


def _is_host_request(request_or_ws: Request | WebSocket, host_token: str) -> bool:
    candidate = (
        request_or_ws.query_params.get("host")
        or request_or_ws.headers.get("x-host-token")
        or request_or_ws.cookies.get(HOST_COOKIE)
    )
    return _const_eq(candidate, host_token)


def _detect_lan_ip() -> str | None:
    """Return this machine's outbound LAN IPv4 address without sending network traffic."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("1.1.1.1", 80))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith("127.") and ip != "0.0.0.0":
            return ip
    except OSError:
        pass
    finally:
        sock.close()
    return None


def _build_share_urls(host: str, port: int, room_token: str, host_token: str) -> dict[str, object]:
    """Build honest host, LAN, and loopback URLs from the bound host/port."""
    is_wildcard = host in {"0.0.0.0", "::"}
    is_loopback = host in {"127.0.0.1", "::1", "localhost"}
    display_host = "127.0.0.1" if is_wildcard else host
    local_host_url = f"http://{display_host}:{port}/?token={room_token}&host={host_token}"

    lan_host: str | None = None
    if is_wildcard:
        lan_host = _detect_lan_ip()
    elif not is_loopback:
        lan_host = host

    lan_guest_url = f"http://{lan_host}:{port}/?token={room_token}" if lan_host else None
    return {
        "bound_lan": not is_loopback,
        "lan_guest_url": lan_guest_url,
        "local_guest_url": lan_guest_url or "",
        "local_host_url": local_host_url,
    }


def create_app(
    config: AppConfig,
    subtitle_manager: SubtitleManager,
    room_manager: RoomManager,
    request_shutdown: Callable[[], None] | None = None,
    console_buffer: ConsoleBuffer | None = None,
    tunnel_manager: TunnelManager | None = None,
) -> FastAPI:
    active_console = console_buffer or ConsoleBuffer()
    tunnel_target_host = "127.0.0.1" if config.host in {"127.0.0.1", "0.0.0.0", "::", "localhost"} else config.host
    active_tunnel = tunnel_manager or TunnelManager(
        port=config.port,
        room_token=config.room_token,
        host=tunnel_target_host,
    )
    remux_lock = asyncio.Lock()
    shutdown_started = False
    yt_rate_hits: dict[str, deque[float]] = defaultdict(deque)
    YT_RATE_WINDOW_SEC = 30.0
    YT_RATE_MAX_HITS = 15

    def _check_yt_rate_limit(request: Request, bucket: str) -> JSONResponse | None:
        fwd = request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        client_ip = fwd or (request.client.host if request.client else "unknown")
        key = f"{bucket}:{client_ip}"
        now = time.monotonic()
        hits = yt_rate_hits[key]
        while hits and (now - hits[0]) > YT_RATE_WINDOW_SEC:
            hits.popleft()
        if len(hits) >= YT_RATE_MAX_HITS:
            return JSONResponse(
                status_code=429,
                content={"error": "Too many YouTube requests. Please wait a few seconds and try again."},
            )
        hits.append(now)
        return None

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        sync_task = asyncio.create_task(room_manager.sync_pulse_loop())
        keepalive_task = asyncio.create_task(room_manager.keepalive_loop())

        async def _check_updates_on_boot() -> None:
            status = await asyncio.to_thread(get_cached_update_status)
            if status.update_available and status.latest_version:
                print(
                    f"[update] WatchRoomy v{status.latest_version} is available "
                    f"(current: v{status.current_version}) -> {status.release_url}",
                    flush=True,
                )

        async def _trigger_graceful_shutdown(message: str) -> None:
            nonlocal shutdown_started
            if shutdown_started:
                return
            shutdown_started = True
            await room_manager.notify_shutdown_and_close(message)
            if request_shutdown is not None:
                request_shutdown()

        async def _idle_shutdown_loop() -> None:
            if config.idle_shutdown_sec <= 0:
                return
            poll_interval = min(5.0, max(0.5, config.idle_shutdown_sec / 2.0))
            try:
                while not shutdown_started:
                    await asyncio.sleep(poll_interval)
                    if room_manager.clients or not room_manager.had_any_client or remux_lock.locked():
                        continue
                    empty_since = room_manager.last_client_empty_at
                    if empty_since is None:
                        continue
                    if (time.monotonic() - empty_since) >= config.idle_shutdown_sec:
                        logger.info(
                            "No active viewers for %ds; shutting down background server.",
                            config.idle_shutdown_sec,
                        )
                        await _trigger_graceful_shutdown("WatchRoomy stopped after inactivity.")
                        return
            except asyncio.CancelledError:
                return

        update_task = asyncio.create_task(_check_updates_on_boot())
        idle_task = asyncio.create_task(_idle_shutdown_loop())
        if config.auto_tunnel:
            await asyncio.to_thread(active_tunnel.start)
        try:
            yield
        finally:
            sync_task.cancel()
            keepalive_task.cancel()
            update_task.cancel()
            idle_task.cancel()
            await asyncio.gather(
                sync_task,
                keepalive_task,
                update_task,
                idle_task,
                return_exceptions=True,
            )
            await asyncio.to_thread(active_tunnel.stop)

    app = FastAPI(title="WatchRoomy", docs_url=None, redoc_url=None, lifespan=lifespan)

    @app.middleware("http")
    async def room_token_auth_middleware(request: Request, call_next):
        provided_token = _extract_room_token(request)
        if not _const_eq(provided_token, config.room_token):
            return PlainTextResponse(
                "401 Unauthorized: Valid room token required (?token=...).",
                headers={"X-WatchRoomy": "room"},
                status_code=401,
            )
        return await call_next(request)

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/")
    async def index(request: Request) -> Response:
        index_path = STATIC_DIR / "index.html"
        resp = FileResponse(
            index_path,
            media_type="text/html; charset=utf-8",
            headers={"Cache-Control": "no-store"},
        )
        resp.set_cookie(
            key=ROOM_COOKIE,
            value=config.room_token,
            httponly=True,
            samesite="lax",
            path="/",
        )
        host_param = request.query_params.get("host")
        if host_param is not None:
            if _const_eq(host_param, config.host_token):
                resp.set_cookie(
                    key=HOST_COOKIE,
                    value=config.host_token,
                    httponly=True,
                    samesite="lax",
                    path="/",
                )
            else:
                resp.delete_cookie(key=HOST_COOKIE, path="/")
        return resp

    @app.get("/movie-worker.js")
    async def movie_worker() -> Response:
        return FileResponse(STATIC_DIR / "movie-worker.js", media_type="text/javascript",
                            headers={"Cache-Control": "no-cache"})

    @app.api_route("/api/video", methods=["GET", "HEAD"])
    async def video_stream(request: Request) -> Response:
        active_info = room_manager.media_info
        if active_info is None or getattr(active_info, "source_type", "local") != "local":
            return Response(status_code=404, content="No local movie selected.")
        stream_id = request.query_params.get("stream")
        if stream_id and stream_id != active_info.stream_id:
            return Response(status_code=409)
        return await stream_video_response(request, active_info.path, active_info.mime_type)

    @app.get("/api/youtube/search")
    async def youtube_search_endpoint(request: Request, q: str = "") -> JSONResponse:
        limited = _check_yt_rate_limit(request, "search")
        if limited is not None:
            return limited
        query = q.strip()
        if not query:
            return JSONResponse(status_code=400, content={"error": "Enter a search query."})
        try:
            results = await asyncio.to_thread(search_youtube, query, limit=12)
        except YouTubeError as exc:
            return JSONResponse(status_code=exc.status_code, content={"error": str(exc)})
        return JSONResponse(status_code=200, content={"results": results})

    @app.post("/api/youtube/resolve")
    async def youtube_resolve_endpoint(request: Request) -> JSONResponse:
        limited = _check_yt_rate_limit(request, "resolve")
        if limited is not None:
            return limited
        try:
            body = await request.json()
            raw_url = body.get("url") if isinstance(body, dict) else None
        except Exception:
            raw_url = None
        if not isinstance(raw_url, str) or not raw_url.strip():
            return JSONResponse(status_code=400, content={"error": "Paste a YouTube link or video ID."})

        parsed = parse_youtube_url(raw_url)
        if not parsed:
            return JSONResponse(status_code=400, content={"error": "Not a recognized YouTube URL or video ID."})
        video_id, start_sec = parsed
        try:
            meta = await asyncio.to_thread(fetch_youtube_metadata, video_id)
        except YouTubeError as exc:
            return JSONResponse(status_code=exc.status_code, content={"error": str(exc)})
        meta["start_sec"] = start_sec
        return JSONResponse(status_code=200, content=meta)

    @app.get("/api/subtitles/{sub_id}.vtt")
    async def get_subtitle_vtt(sub_id: str) -> Response:
        track = subtitle_manager.get_track(sub_id)
        if track is None or not track.vtt_path.is_file():
            return PlainTextResponse("Subtitle track not found.", status_code=404)
        content = track.vtt_path.read_text(encoding="utf-8")
        return Response(
            content=content,
            media_type="text/vtt; charset=utf-8",
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/subtitles")
    async def upload_subtitle(file: UploadFile = File(...)) -> JSONResponse:
        filename = file.filename or "uploaded.srt"
        chunks: list[bytes] = []
        total_bytes = 0
        try:
            while True:
                chunk = await file.read(64 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > MAX_SUBTITLE_BYTES:
                    return JSONResponse(
                        status_code=413,
                        content={"error": "Subtitle file exceeds the 5 MB limit."},
                    )
                chunks.append(chunk)
        finally:
            await file.close()

        raw = b"".join(chunks)
        try:
            track, encoding = subtitle_manager.add_from_bytes(
                raw,
                filename,
                source="upload",
            )
        except SubtitleError as exc:
            return JSONResponse(status_code=400, content={"error": str(exc)})

        logger.info("Uploaded subtitle '%s' (%s) -> %s", track.label, encoding, track.id)
        await room_manager.notify_subtitle_added(track.label, auto_select_id=track.id)
        return JSONResponse(status_code=201, content=track.to_public_dict())

    async def _load_movie_into_room(chosen_path: Path, *, auto_remux: bool = True) -> MediaInfo:
        original_info = await asyncio.to_thread(inspect_media, chosen_path, audio_index=0)
        _print_media_summary(original_info)

        subtitle_manager.clear_tracks()
        extracted = await asyncio.to_thread(
            extract_embedded_subtitles,
            chosen_path,
            original_info,
            config.cache_dir,
            subtitle_manager,
        )
        if extracted:
            logger.info("Extracted embedded subtitles: %s", ", ".join(extracted))

        active_info = original_info
        if auto_remux and original_info.needs_remux:
            loop = asyncio.get_running_loop()
            await room_manager.broadcast_remux_progress(
                active=True, pct=0, filename=chosen_path.name
            )

            def on_progress(pct: int) -> None:
                asyncio.run_coroutine_threadsafe(
                    room_manager.broadcast_remux_progress(
                        active=True, pct=pct, filename=chosen_path.name
                    ),
                    loop,
                )

            try:
                active_info = await asyncio.to_thread(
                    remux_to_mp4,
                    chosen_path,
                    original_info,
                    config.cache_dir,
                    audio_index=0,
                    on_progress=on_progress,
                )
                active_info.audio_streams = list(original_info.audio_streams)
            finally:
                await room_manager.broadcast_remux_progress(active=False, pct=100, filename=chosen_path.name)

        config.movie_path = chosen_path
        config.original_media_info = original_info
        await room_manager.set_movie(active_info)
        return active_info

    @app.get("/api/host/status")
    async def host_status(request: Request) -> JSONResponse:
        if not _is_host_request(request, config.host_token):
            return JSONResponse(status_code=403, content={"error": "Host authentication required."})
        return JSONResponse(
            status_code=200,
            content={
                "ok": True,
                "app": "WatchRoomy",
                "version": APP_VERSION,
                "port": config.port,
                "clients": len(room_manager.clients),
                "urls": _build_share_urls(config.host, config.port, config.room_token, config.host_token),
                "tunnel": active_tunnel.status_dict(),
            },
        )

    @app.get("/api/host/logs")
    async def host_logs(request: Request) -> JSONResponse:
        if not _is_host_request(request, config.host_token):
            return JSONResponse(status_code=403, content={"error": "Host authentication required."})
        return JSONResponse(
            status_code=200,
            content={
                "ok": True,
                "lines": active_console.get_lines(),
                "urls": _build_share_urls(config.host, config.port, config.room_token, config.host_token),
                "tunnel": active_tunnel.status_dict(),
            },
        )

    @app.post("/api/host/logs/clear")
    async def host_logs_clear(request: Request) -> JSONResponse:
        if not _is_host_request(request, config.host_token):
            return JSONResponse(status_code=403, content={"error": "Host authentication required."})
        active_console.clear()
        return JSONResponse(status_code=200, content={"ok": True})

    @app.post("/api/host/tunnel/start")
    async def host_tunnel_start(request: Request) -> JSONResponse:
        if not _is_host_request(request, config.host_token):
            return JSONResponse(status_code=403, content={"error": "Host authentication required."})
        status = await asyncio.to_thread(active_tunnel.start)
        return JSONResponse(status_code=200, content={"ok": True, "tunnel": status})

    @app.post("/api/host/tunnel/stop")
    async def host_tunnel_stop(request: Request) -> JSONResponse:
        if not _is_host_request(request, config.host_token):
            return JSONResponse(status_code=403, content={"error": "Host authentication required."})
        status = await asyncio.to_thread(active_tunnel.stop)
        return JSONResponse(status_code=200, content={"ok": True, "tunnel": status})

    @app.post("/api/host/shutdown")
    async def host_shutdown(request: Request) -> JSONResponse:
        if not _is_host_request(request, config.host_token):
            return JSONResponse(status_code=403, content={"error": "Host authentication required."})

        async def _delayed_shutdown() -> None:
            nonlocal shutdown_started
            if shutdown_started:
                return
            shutdown_started = True
            await asyncio.sleep(0.05)
            await room_manager.notify_shutdown_and_close("Host stopped the WatchRoomy server.")
            if request_shutdown is not None:
                request_shutdown()

        asyncio.create_task(_delayed_shutdown())
        return JSONResponse(status_code=200, content={"ok": True})

    @app.get("/api/host/update-check")
    async def host_update_check(request: Request, refresh: bool = False) -> JSONResponse:
        if not _is_host_request(request, config.host_token):
            return JSONResponse(status_code=403, content={"error": "Host authentication required."})
        status = await asyncio.to_thread(get_cached_update_status, force_refresh=refresh)
        return JSONResponse(status_code=200, content=status.to_public_dict())

    @app.get("/api/host/browse")
    async def host_browse(request: Request, path: str | None = None) -> JSONResponse:
        if not _is_host_request(request, config.host_token):
            return JSONResponse(status_code=403, content={"error": "Host authentication required."})

        if path:
            target = Path(path).expanduser().resolve()
        else:
            target = config.default_dir if config.default_dir.is_dir() else config.browse_root

        if not target.is_relative_to(config.browse_root):
            return JSONResponse(status_code=403, content={"error": "Access outside home directory is not allowed."})
        if not target.is_dir():
            return JSONResponse(status_code=404, content={"error": "Directory not found."})

        entries: list[dict[str, object]] = []
        try:
            children = list(target.iterdir())
        except PermissionError:
            return JSONResponse(status_code=403, content={"error": "Permission denied reading directory."})

        dirs = sorted(
            (p for p in children if p.is_dir() and not p.name.startswith(".")),
            key=lambda p: p.name.lower(),
        )
        files = sorted(
            (p for p in children if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in VIDEO_EXTENSIONS),
            key=lambda p: p.name.lower(),
        )

        for d in dirs:
            entries.append({"name": d.name, "kind": "dir", "path": str(d)})
        for f in files:
            try:
                size_bytes = f.stat().st_size
            except OSError:
                size_bytes = 0
            entries.append({"name": f.name, "kind": "file", "path": str(f), "size_bytes": size_bytes})

        parent_dir = str(target.parent) if target != config.browse_root and target.parent.is_relative_to(config.browse_root) else None
        return JSONResponse(
            status_code=200,
            content={
                "current_dir": str(target),
                "parent_dir": parent_dir,
                "home_dir": str(config.browse_root),
                "videos_dir": str(config.default_dir),
                "entries": entries,
            },
        )

    @app.post("/api/host/pick-movie")
    async def host_pick_movie(request: Request) -> JSONResponse:
        if not _is_host_request(request, config.host_token):
            return JSONResponse(status_code=403, content={"error": "Host authentication required."})

        if remux_lock.locked():
            return JSONResponse(status_code=409, content={"error": "A movie operation is already in progress."})

        async with remux_lock:
            try:
                chosen = await asyncio.to_thread(pick_movie_native_dialog, config.default_dir)
            except MediaError as exc:
                return JSONResponse(status_code=500, content={"error": str(exc)})

            if chosen is None:
                return JSONResponse(status_code=200, content={"ok": False, "cancelled": True})

            try:
                active_info = await _load_movie_into_room(chosen, auto_remux=True)
            except MediaError as exc:
                return JSONResponse(status_code=400, content={"error": str(exc)})

            return JSONResponse(status_code=200, content={"ok": True, "media_info": active_info.to_public_dict()})

    @app.post("/api/host/select-movie")
    async def host_select_movie(request: Request) -> JSONResponse:
        if not _is_host_request(request, config.host_token):
            return JSONResponse(status_code=403, content={"error": "Host authentication required."})

        if remux_lock.locked():
            return JSONResponse(status_code=409, content={"error": "A movie operation is already in progress."})

        try:
            body = await request.json()
            raw_path = body.get("path") if isinstance(body, dict) else None
        except Exception:
            raw_path = None

        if not isinstance(raw_path, str) or not raw_path.strip():
            return JSONResponse(status_code=400, content={"error": "Missing movie path."})

        chosen = Path(raw_path).expanduser().resolve()
        if not chosen.is_relative_to(config.browse_root):
            return JSONResponse(status_code=403, content={"error": "Selected path must be inside your home directory."})
        if not chosen.is_file() or chosen.suffix.lower() not in VIDEO_EXTENSIONS:
            return JSONResponse(status_code=400, content={"error": "Selected path is not a supported video file."})

        async with remux_lock:
            try:
                active_info = await _load_movie_into_room(chosen, auto_remux=True)
            except MediaError as exc:
                return JSONResponse(status_code=400, content={"error": str(exc)})

            return JSONResponse(status_code=200, content={"ok": True, "media_info": active_info.to_public_dict()})

    @app.post("/api/remux")
    async def trigger_remux(request: Request) -> JSONResponse:
        if not _is_host_request(request, config.host_token):
            return JSONResponse(status_code=403, content={"error": "Host authentication required."})

        if (
            config.movie_path is None
            or config.original_media_info is None
            or room_manager.media_info is None
            or getattr(room_manager.media_info, "source_type", "local") != "local"
        ):
            return JSONResponse(status_code=400, content={"error": "Remux is only available for local video files."})

        if remux_lock.locked():
            return JSONResponse(status_code=409, content={"error": "Remux is already in progress."})

        requested_audio_index = config.original_media_info.selected_audio_index
        try:
            raw_body = await request.body()
            if raw_body:
                parsed = await request.json()
                if isinstance(parsed, dict) and "audio_index" in parsed:
                    requested_audio_index = int(parsed["audio_index"])
        except Exception:
            return JSONResponse(status_code=400, content={"error": "Invalid JSON body for remux options."})

        async with remux_lock:
            switching_audio = (
                len(config.original_media_info.audio_streams) > 1
                and requested_audio_index != room_manager.media_info.selected_audio_index
            )
            if (
                room_manager.media_info.is_remuxed
                and not switching_audio
            ) or (
                not room_manager.media_info.needs_remux
                and not switching_audio
            ):
                return JSONResponse(
                    status_code=200,
                    content={
                        "ok": True,
                        "already_compatible": True,
                        "media_info": room_manager.media_info.to_public_dict(),
                    },
                )

            loop = asyncio.get_running_loop()
            await room_manager.broadcast_remux_progress(
                active=True, pct=0, filename=config.movie_path.name
            )

            def on_progress(pct: int) -> None:
                asyncio.run_coroutine_threadsafe(
                    room_manager.broadcast_remux_progress(
                        active=True, pct=pct, filename=config.movie_path.name
                    ),
                    loop,
                )

            try:
                remuxed_info = await asyncio.to_thread(
                    remux_to_mp4,
                    config.movie_path,
                    config.original_media_info,
                    config.cache_dir,
                    audio_index=requested_audio_index,
                    on_progress=on_progress,
                )
            except MediaError as exc:
                await room_manager.broadcast_remux_progress(active=False, pct=0)
                return JSONResponse(status_code=500, content={"error": str(exc)})

            # Preserve original multi-audio track list so host can still switch tracks from UI if needed
            remuxed_info.audio_streams = list(config.original_media_info.audio_streams)
            await room_manager.update_media_info(remuxed_info)
            return JSONResponse(
                status_code=200,
                content={"ok": True, "media_info": remuxed_info.to_public_dict()},
            )

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket) -> None:
        provided_token = _extract_room_token(websocket)
        if not _const_eq(provided_token, config.room_token):
            await websocket.close(code=1008, reason="Unauthorized")
            return

        is_host = _is_host_request(websocket, config.host_token)
        await websocket.accept()
        client = room_manager.create_client(websocket, is_host=is_host)

        try:
            while True:
                data = await websocket.receive_json()
                if not isinstance(data, dict):
                    await room_manager.send_error(client, "invalid_payload", "Expected JSON object.")
                    continue
                await room_manager.handle_message(client, data)
        except WebSocketDisconnect:
            pass
        except Exception as exc:
            logger.debug("WebSocket closed for client %s: %s", client.client_id, exc)
        finally:
            await room_manager.disconnect_client(client.client_id)

    return app


def pick_movie_interactively(search_dir: Path) -> Path:
    resolved_dir = search_dir.expanduser().resolve()
    if not resolved_dir.is_dir():
        raise MediaError(f"Directory does not exist for interactive selection: {resolved_dir}")

    candidates = sorted(
        p for p in resolved_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS
    )
    if not candidates:
        raise MediaError(f"No video files found in {resolved_dir}. Pass --movie /path/to/file explicitly.")

    print(f"\nAvailable videos in {resolved_dir}:")
    for idx, path in enumerate(candidates, start=1):
        size_gb = path.stat().st_size / (1024 ** 3)
        rel = path.relative_to(resolved_dir)
        print(f"  [{idx}] {rel} ({size_gb:.2f} GiB)")

    while True:
        try:
            choice = input(f"\nSelect movie [1-{len(candidates)}]: ").strip()
        except (EOFError, KeyboardInterrupt):
            raise SystemExit(1)
        if choice.isdigit():
            num = int(choice)
            if 1 <= num <= len(candidates):
                return candidates[num - 1]
        print("Invalid selection. Enter a number from the list.")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="WatchRoomy — self-hosted movie watch-together server")
    parser.add_argument("--movie", type=str, default=None, help="Path to movie file (interactive picker if omitted)")
    parser.add_argument("--dir", type=str, default="~/Videos", help="Directory for interactive movie picker (default: ~/Videos)")
    parser.add_argument("--sub", action="append", default=[], help="Path to .srt or .vtt subtitle file (repeatable)")
    parser.add_argument("--port", type=int, default=8000, help="HTTP bind port (default: 8000)")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="HTTP bind host (default: 127.0.0.1)")
    parser.add_argument("--token", type=str, default=None, help="Custom room token (default: random token)")
    parser.add_argument("--host-token", type=str, default=None, help="Custom host token (default: random token)")
    parser.add_argument("--remux", action="store_true", help="Auto stream-copy remux to cache MP4 if container/audio needs it")
    parser.add_argument("--audio-track", type=int, default=0, help="0-based audio stream index to inspect/remux (default: 0)")
    parser.add_argument("--extract-subs", action="store_true", help="Extract embedded text subtitles to cache as .vtt")
    parser.add_argument("--host-locked", action="store_true", help="Start with playback controls locked to host")
    parser.add_argument("--tunnel", action="store_true", help="Require/start a Cloudflare quick tunnel for remote sharing")
    parser.add_argument("--no-tunnel", action="store_true", help="Do not auto-start the Cloudflare quick tunnel on launch")
    parser.add_argument(
        "--cache-dir",
        type=str,
        default=None,
        help="Cache directory for remuxed MP4 and VTT tracks (default: .watchroomy_cache or OS user cache when packaged)",
    )
    parser.add_argument(
        "--idle-shutdown-sec",
        type=int,
        default=0,
        help=argparse.SUPPRESS,
    )
    parser.add_argument("--version", action="version", version=f"WatchRoomy {APP_VERSION}")
    return parser.parse_args(argv)


def _print_media_summary(info: MediaInfo) -> None:
    print("\n=== WatchRoomy Media Inspection ===")
    print(f"  File:       {info.filename}")
    print(f"  Container:  {info.container} ({info.mime_type})")
    print(f"  Duration:   {info.duration:.1f}s | Bitrate: {info.total_bitrate_mbps:.2f} Mbps")
    print(f"  Video:      {info.video_codec} | {info.resolution} @ {info.fps:.3f} fps")
    if info.audio_codec:
        print(f"  Audio:      {info.audio_codec} | {info.audio_channels} ch ({info.audio_channel_layout or 'unknown'}) @ {info.audio_sample_rate} Hz")
    else:
        print("  Audio:      none")
    if len(info.audio_streams) > 1:
        print(f"  Audio Tracks ({len(info.audio_streams)}):")
        for a in info.audio_streams:
            marker = "*" if a.audio_index == info.selected_audio_index else " "
            print(f"   {marker}[{a.audio_index}] stream #{a.stream_index}: {a.codec_name} {a.channels}ch [{a.language}] {a.title}")
    if info.embedded_subtitles:
        print(f"  Embedded Subs ({len(info.embedded_subtitles)}):")
        for sub in info.embedded_subtitles:
            kind = "text" if sub.is_text else ("bitmap" if sub.is_bitmap else "other")
            print(f"    - stream #{sub.stream_index}: {sub.codec_name} [{sub.language}] ({kind}) {sub.title}")
    if info.warnings:
        print("  Compatibility Warnings:")
        for w in info.warnings:
            print(f"    ! {w}")
    else:
        print("  Compatibility: Browser-ready")


def main(argv: list[str] | None = None) -> int:
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    args = parse_args(argv)

    cache_dir = (
        Path(args.cache_dir).expanduser().resolve()
        if args.cache_dir
        else default_cache_dir(PROJECT_ROOT)
    )
    cache_dir.mkdir(parents=True, exist_ok=True)

    console_buffer = ConsoleBuffer()
    if not stream_is_interactive_tty(sys.stdout):
        console_buffer.seed_from_launcher_log(cache_dir / "watchroomy.log")
    console_buffer.install_capture()

    try:
        verify_media_tools()
    except MediaError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    movie_path: Path | None = None
    original_info: MediaInfo | None = None
    active_info: MediaInfo | None = None

    subtitle_manager = SubtitleManager(cache_dir)

    if args.movie:
        try:
            movie_path = Path(args.movie).expanduser().resolve()
            original_info = inspect_media(movie_path, audio_index=args.audio_track)
        except MediaError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

        _print_media_summary(original_info)

        if args.extract_subs:
            extracted = extract_embedded_subtitles(movie_path, original_info, cache_dir, subtitle_manager)
            if extracted:
                print(f"  Extracted Subtitles: {', '.join(extracted)}")

        active_info = original_info
        if args.remux:
            if original_info.needs_remux or args.audio_track != 0:
                try:
                    active_info = remux_to_mp4(
                        movie_path,
                        original_info,
                        cache_dir,
                        audio_index=args.audio_track,
                    )
                    active_info.audio_streams = list(original_info.audio_streams)
                    _print_media_summary(active_info)
                except MediaError as exc:
                    print(f"ERROR during remux: {exc}", file=sys.stderr)
                    return 1
            else:
                print("[remux] Media is already MP4 with browser-safe audio; skipping remux.")

    for sub_arg in args.sub:
        sub_path = Path(sub_arg).expanduser().resolve()
        try:
            track, enc = subtitle_manager.add_from_file(sub_path, source="cli")
            print(f"  Loaded Subtitle: {track.label} (encoding={enc})")
        except SubtitleError as exc:
            print(f"ERROR loading subtitle '{sub_arg}': {exc}", file=sys.stderr)
            return 1

    room_token = args.token or secrets.token_urlsafe(16)
    host_token = args.host_token or secrets.token_urlsafe(16)
    browse_root = Path.home().resolve()
    default_dir = Path(args.dir).expanduser().resolve()
    if (not default_dir.is_dir() or not default_dir.is_relative_to(browse_root)) and sys.platform == "darwin":
        movies_dir = browse_root / "Movies"
        if movies_dir.is_dir():
            default_dir = movies_dir
    if not default_dir.is_dir() or not default_dir.is_relative_to(browse_root):
        default_dir = browse_root

    augment_tunnel_tool_paths()
    auto_tunnel = bool(args.tunnel) or not bool(args.no_tunnel)

    config = AppConfig(
        movie_path=movie_path,
        original_media_info=original_info,
        cache_dir=cache_dir,
        room_token=room_token,
        host_token=host_token,
        browse_root=browse_root,
        default_dir=default_dir,
        host=args.host,
        port=args.port,
        host_locked=args.host_locked,
        idle_shutdown_sec=max(0, int(args.idle_shutdown_sec)),
        auto_tunnel=auto_tunnel,
    )
    room_manager = RoomManager(
        room_token=room_token,
        media_info=active_info,
        subtitle_manager=subtitle_manager,
        host_locked=args.host_locked,
    )
    tunnel_target_host = "127.0.0.1" if args.host in {"127.0.0.1", "0.0.0.0", "::", "localhost"} else args.host
    tunnel_manager = TunnelManager(port=args.port, room_token=room_token, host=tunnel_target_host)
    server_holder: list[uvicorn.Server] = []

    def request_shutdown() -> None:
        if server_holder:
            server_holder[0].should_exit = True

    app = create_app(
        config,
        subtitle_manager,
        room_manager,
        request_shutdown=request_shutdown,
        console_buffer=console_buffer,
        tunnel_manager=tunnel_manager,
    )

    urls = _build_share_urls(args.host, args.port, room_token, host_token)
    host_url = str(urls["local_host_url"])
    lan_guest_url = urls["lan_guest_url"]

    print("\n=== WatchRoomy Ready ===")
    if movie_path is None:
        print("  Movie:         None selected yet — click 'Add Movie' in the browser UI")
    print(f"  Host URL:      {host_url}")
    if lan_guest_url:
        print(f"  LAN Guest URL: {lan_guest_url}")
    else:
        print("  LAN Access:    Localhost only (use --host 0.0.0.0 for direct same-Wi-Fi sharing)")
    if auto_tunnel:
        print("  Public Tunnel: Starting Cloudflare Quick Tunnel (copy link via Invite)...")
    elif args.no_tunnel:
        print("  Public Tunnel: Disabled (--no-tunnel)")
    else:
        print("  Public Tunnel: Off (install cloudflared or open Console -> Start Public Tunnel)")
    if args.host_locked:
        print("  Controls:  HOST-LOCKED (only Host URL can play/pause/seek)")
    else:
        print("  Controls:  SHARED (anyone can play/pause/seek; toggleable in UI)")
    print("=======================\n", flush=True)

    uv_config = uvicorn.Config(
        app,
        host=args.host,
        port=args.port,
        log_level="warning",
        ws_ping_interval=None,
    )
    server = uvicorn.Server(uv_config)
    server_holder.append(server)
    try:
        server.run()
    finally:
        for inst_name in (f"instance-{args.port}.json", "instance-default.json"):
            inst_path = cache_dir / inst_name
            try:
                if inst_path.is_file():
                    data = json.loads(inst_path.read_text(encoding="utf-8"))
                    if isinstance(data, dict) and int(data.get("pid") or 0) == os.getpid():
                        inst_path.unlink(missing_ok=True)
            except (OSError, ValueError, TypeError):
                pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
