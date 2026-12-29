"""Server-authoritative WebSocket room state, user management, and chat manager."""

from __future__ import annotations

import asyncio
import secrets
import time
import unicodedata
from collections import deque
from dataclasses import dataclass
from typing import Any

from fastapi import WebSocket

from app.media import MediaInfo
from app.subtitles import SubtitleManager

MAX_CHAT_HISTORY = 200
MAX_NAME_LEN = 24
MAX_CHAT_LEN = 500
SYNC_PULSE_INTERVAL_SEC = 3.0
KEEPALIVE_INTERVAL_SEC = 20.0


def now_ms() -> int:
    return int(time.time() * 1000)


def format_timecode(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def strip_control_chars(value: str) -> str:
    return "".join(
        ch for ch in value if ord(ch) >= 32 and ord(ch) != 127 and unicodedata.category(ch) != "Cc"
    )


def validate_display_name(raw_name: Any) -> str | None:
    """Trim whitespace, strip control chars, and require 1..24 chars."""
    if not isinstance(raw_name, str):
        return None
    cleaned = strip_control_chars(raw_name).strip()
    if not cleaned or len(cleaned) > MAX_NAME_LEN:
        return None
    return cleaned


def validate_chat_text(raw_text: Any) -> str | None:
    if not isinstance(raw_text, str):
        return None
    cleaned = strip_control_chars(raw_text).strip()
    if not cleaned:
        return None
    return cleaned[:MAX_CHAT_LEN]


@dataclass
class ConnectedClient:
    client_id: str
    websocket: WebSocket
    is_host: bool
    name: str | None = None
    is_buffering: bool = False
    joined: bool = False

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "client_id": self.client_id,
            "name": self.name or "",
            "is_host": self.is_host,
            "is_buffering": self.is_buffering,
        }


class RoomManager:
    """Coordinates room playback state, users, subtitles, and chat."""

    def __init__(
        self,
        *,
        room_token: str,
        media_info: MediaInfo | None,
        subtitle_manager: SubtitleManager,
        host_locked: bool = False,
    ) -> None:
        self.room_token = room_token
        self.media_info = media_info
        self.subtitle_manager = subtitle_manager

        self.state: dict[str, Any] = {
            "playing": False,
            "position": 0.0,
            "updated_at_ms": now_ms(),
            "playback_rate": 1.0,
            "seq": 0,
            "host_locked": bool(host_locked),
        }

        default_sub_id = None
        tracks = self.subtitle_manager.list_tracks()
        if tracks:
            default_sub_id = tracks[0]["id"]

        self.sub_state: dict[str, Any] = {
            "active_id": default_sub_id,
            "offset_sec": 0.0,
        }

        self.clients: dict[str, ConnectedClient] = {}
        self.chat_history: deque[dict[str, Any]] = deque(maxlen=MAX_CHAT_HISTORY)
        self._lock = asyncio.Lock()

    def compute_position(self, at_ms: int | None = None) -> float:
        current_ms = at_ms if at_ms is not None else now_ms()
        pos = float(self.state["position"])
        if self.state["playing"]:
            elapsed = max(0.0, (current_ms - int(self.state["updated_at_ms"])) / 1000.0)
            pos += elapsed * float(self.state["playback_rate"])
        duration = float(self.media_info.duration or 0.0) if self.media_info else 0.0
        if duration > 0:
            pos = min(pos, duration)
        return max(0.0, pos)

    def snapshot_state(self, *, sync: bool = False) -> dict[str, Any]:
        snap = dict(self.state)
        if sync:
            snap["sync"] = True
        return snap

    def _active_users(self) -> list[dict[str, Any]]:
        return [c.to_public_dict() for c in self.clients.values() if c.joined]

    def _deduplicate_name(self, base_name: str, *, exclude_client_id: str) -> str:
        taken = {
            (c.name or "").lower()
            for cid, c in self.clients.items()
            if cid != exclude_client_id and c.joined and c.name
        }
        if base_name.lower() not in taken:
            return base_name

        idx = 2
        while True:
            suffix = f" ({idx})"
            max_base = MAX_NAME_LEN - len(suffix)
            trimmed_base = base_name[:max_base].rstrip() or base_name[:max_base]
            candidate = f"{trimmed_base}{suffix}"
            if candidate.lower() not in taken:
                return candidate
            idx += 1

    def _make_chat_entry(
        self,
        *,
        msg_type: str,
        text: str,
        client: ConnectedClient | None = None,
    ) -> dict[str, Any]:
        entry = {
            "id": secrets.token_hex(6),
            "type": msg_type,
            "client_id": client.client_id if client else None,
            "name": client.name if client else "System",
            "is_host": client.is_host if client else False,
            "text": text,
            "ts_ms": now_ms(),
        }
        self.chat_history.append(entry)
        return entry

    async def _send_safe(self, client: ConnectedClient, payload: dict[str, Any]) -> bool:
        try:
            await client.websocket.send_json(payload)
            return True
        except Exception:
            return False

    async def broadcast(self, payload: dict[str, Any], *, only_joined: bool = True) -> None:
        targets = [
            c for c in list(self.clients.values()) if (not only_joined or c.joined)
        ]
        if not targets:
            return
        await asyncio.gather(*(self._send_safe(c, payload) for c in targets), return_exceptions=True)

    async def send_error(self, client: ConnectedClient, code: str, message: str) -> None:
        await self._send_safe(client, {"type": "error", "code": code, "message": message})

    def create_client(self, websocket: WebSocket, *, is_host: bool) -> ConnectedClient:
        client_id = secrets.token_hex(6)
        client = ConnectedClient(client_id=client_id, websocket=websocket, is_host=is_host)
        self.clients[client_id] = client
        return client

    async def disconnect_client(self, client_id: str) -> None:
        leave_msg: dict[str, Any] | None = None
        users_snapshot: list[dict[str, Any]] | None = None
        was_buffering = False

        async with self._lock:
            client = self.clients.pop(client_id, None)
            if client and client.joined and client.name:
                was_buffering = client.is_buffering
                leave_msg = self._make_chat_entry(
                    msg_type="system",
                    text=f"{client.name} left the room",
                )
                users_snapshot = self._active_users()

        if users_snapshot is not None:
            await self.broadcast({"type": "users", "users": users_snapshot})
        if was_buffering and users_snapshot is not None:
            await self.broadcast(
                {
                    "type": "buffering",
                    "client_id": client_id,
                    "name": client.name if client else "",
                    "is_buffering": False,
                    "users": users_snapshot,
                }
            )
        if leave_msg is not None:
            await self.broadcast({"type": "chat", "message": leave_msg})

    async def handle_message(self, client: ConnectedClient, data: dict[str, Any]) -> None:
        msg_type = data.get("type")

        if msg_type == "ping":
            await self._send_safe(
                client,
                {
                    "type": "pong",
                    "t0": data.get("t0"),
                    "server_ms": now_ms(),
                },
            )
            return

        if msg_type == "hello":
            await self._handle_hello(client, data)
            return

        if not client.joined:
            await self.send_error(client, "not_joined", "Send 'hello' with a valid display name first.")
            return

        if msg_type == "rename":
            await self._handle_rename(client, data)
        elif msg_type == "control":
            await self._handle_control(client, data)
        elif msg_type == "buffering":
            await self._handle_buffering(client, data)
        elif msg_type == "chat":
            await self._handle_chat(client, data)
        elif msg_type == "host_lock":
            await self._handle_host_lock(client, data)
        elif msg_type == "sub_select":
            await self._handle_sub_select(client, data)
        else:
            await self.send_error(client, "unknown_type", f"Unsupported message type: {msg_type}")

    async def _handle_hello(self, client: ConnectedClient, data: dict[str, Any]) -> None:
        validated = validate_display_name(data.get("name"))
        if not validated:
            await self.send_error(
                client,
                "invalid_name",
                "Display name must be 1–24 characters after trimming whitespace and control characters.",
            )
            return

        async with self._lock:
            final_name = self._deduplicate_name(validated, exclude_client_id=client.client_id)
            already_joined = client.joined
            client.name = final_name
            client.joined = True

            welcome_payload = {
                "type": "welcome",
                "client_id": client.client_id,
                "name": final_name,
                "is_host": client.is_host,
                "state": self.snapshot_state(),
                "users": self._active_users(),
                "chat_history": list(self.chat_history),
                "subtitles": self.subtitle_manager.list_tracks(),
                "sub_state": dict(self.sub_state),
                "media_info": self.media_info.to_public_dict() if self.media_info else None,
                "invite_token": self.room_token,
            }
            join_msg = (
                self._make_chat_entry(msg_type="system", text=f"{final_name} joined the room")
                if not already_joined
                else None
            )
            users_snapshot = self._active_users()

        await self._send_safe(client, welcome_payload)
        await self.broadcast({"type": "users", "users": users_snapshot})
        if join_msg is not None:
            await self.broadcast({"type": "chat", "message": join_msg})

    async def _handle_rename(self, client: ConnectedClient, data: dict[str, Any]) -> None:
        validated = validate_display_name(data.get("name"))
        if not validated:
            await self.send_error(
                client,
                "invalid_name",
                "Display name must be 1–24 characters after trimming whitespace and control characters.",
            )
            return

        async with self._lock:
            old_name = client.name or ""
            final_name = self._deduplicate_name(validated, exclude_client_id=client.client_id)
            if final_name == old_name:
                await self._send_safe(
                    client,
                    {"type": "users", "users": self._active_users()},
                )
                return
            client.name = final_name
            rename_msg = self._make_chat_entry(
                msg_type="system",
                text=f"{old_name} is now {final_name}",
            )
            users_snapshot = self._active_users()

        await self.broadcast({"type": "users", "users": users_snapshot})
        await self.broadcast({"type": "chat", "message": rename_msg})

    async def _handle_control(self, client: ConnectedClient, data: dict[str, Any]) -> None:
        action = data.get("action")
        if action not in {"play", "pause", "seek"}:
            await self.send_error(client, "invalid_action", "Control action must be play, pause, or seek.")
            return

        async with self._lock:
            if self.media_info is None:
                await self.send_error(client, "no_movie", "No movie loaded yet. Wait for the host to add a movie.")
                return
            if self.state["host_locked"] and not client.is_host:
                await self.send_error(client, "host_locked", "Playback controls are currently locked to the host.")
                return

            ts_ms = now_ms()
            raw_pos = data.get("position")
            if raw_pos is not None:
                try:
                    pos = float(raw_pos)
                except (TypeError, ValueError):
                    await self.send_error(client, "invalid_position", "Invalid numeric position.")
                    return
            else:
                pos = self.compute_position(ts_ms)

            duration = float(self.media_info.duration or 0.0) if self.media_info else 0.0
            pos = max(0.0, min(pos, duration) if duration > 0 else pos)

            if action == "play":
                self.state["playing"] = True
                self.state["position"] = pos
                sys_text = f"{client.name} played at {format_timecode(pos)}"
            elif action == "pause":
                self.state["playing"] = False
                self.state["position"] = pos
                sys_text = f"{client.name} paused at {format_timecode(pos)}"
            else:
                self.state["position"] = pos
                sys_text = f"{client.name} seeked to {format_timecode(pos)}"

            self.state["updated_at_ms"] = ts_ms
            self.state["seq"] = int(self.state["seq"]) + 1

            state_snap = self.snapshot_state()
            sys_msg = self._make_chat_entry(msg_type="system", text=sys_text)

        await self.broadcast({"type": "state", **state_snap})
        await self.broadcast({"type": "chat", "message": sys_msg})

    async def _handle_buffering(self, client: ConnectedClient, data: dict[str, Any]) -> None:
        is_buffering = bool(data.get("is_buffering"))
        async with self._lock:
            if client.is_buffering == is_buffering:
                return
            client.is_buffering = is_buffering
            users_snapshot = self._active_users()

        await self.broadcast(
            {
                "type": "buffering",
                "client_id": client.client_id,
                "name": client.name,
                "is_buffering": is_buffering,
                "users": users_snapshot,
            }
        )
        await self.broadcast({"type": "users", "users": users_snapshot})

    async def _handle_chat(self, client: ConnectedClient, data: dict[str, Any]) -> None:
        text = validate_chat_text(data.get("text"))
        if not text:
            return
        async with self._lock:
            entry = self._make_chat_entry(msg_type="chat", text=text, client=client)
        await self.broadcast({"type": "chat", "message": entry})

    async def _handle_host_lock(self, client: ConnectedClient, data: dict[str, Any]) -> None:
        if not client.is_host:
            await self.send_error(client, "forbidden", "Only the host can change control lock.")
            return

        locked = bool(data.get("locked"))
        async with self._lock:
            if self.state["host_locked"] == locked:
                return
            ts_ms = now_ms()
            self.state["position"] = self.compute_position(ts_ms)
            self.state["updated_at_ms"] = ts_ms
            self.state["host_locked"] = locked
            self.state["seq"] = int(self.state["seq"]) + 1
            state_snap = self.snapshot_state()
            sys_text = (
                f"{client.name} locked playback controls to host"
                if locked
                else f"{client.name} unlocked playback controls"
            )
            sys_msg = self._make_chat_entry(msg_type="system", text=sys_text)

        await self.broadcast({"type": "state", **state_snap})
        await self.broadcast({"type": "chat", "message": sys_msg})

    async def _handle_sub_select(self, client: ConnectedClient, data: dict[str, Any]) -> None:
        sub_id = data.get("id")
        if sub_id is not None:
            if not isinstance(sub_id, str) or self.subtitle_manager.get_track(sub_id) is None:
                await self.send_error(client, "invalid_subtitle", "Requested subtitle track does not exist.")
                return

        raw_offset = data.get("offset_sec", self.sub_state["offset_sec"])
        try:
            offset_sec = round(max(-120.0, min(120.0, float(raw_offset))), 2)
        except (TypeError, ValueError):
            offset_sec = float(self.sub_state["offset_sec"])

        async with self._lock:
            prev_id = self.sub_state["active_id"]
            self.sub_state["active_id"] = sub_id
            self.sub_state["offset_sec"] = offset_sec

            sys_msg = None
            if sub_id != prev_id:
                if sub_id is None:
                    sys_msg = self._make_chat_entry(
                        msg_type="system", text=f"{client.name} turned subtitles off"
                    )
                else:
                    track = self.subtitle_manager.get_track(sub_id)
                    label = track.label if track else sub_id
                    sys_msg = self._make_chat_entry(
                        msg_type="system",
                        text=f"{client.name} selected subtitles: {label}",
                    )

            payload = {
                "type": "subtitles_updated",
                "subtitles": self.subtitle_manager.list_tracks(),
                "sub_state": dict(self.sub_state),
            }

        await self.broadcast(payload)
        if sys_msg is not None:
            await self.broadcast({"type": "chat", "message": sys_msg})

    async def notify_subtitle_added(self, label: str, *, auto_select_id: str | None = None) -> None:
        async with self._lock:
            if auto_select_id and self.subtitle_manager.get_track(auto_select_id):
                self.sub_state["active_id"] = auto_select_id
            sys_msg = self._make_chat_entry(
                msg_type="system", text=f"Subtitle added: {label}"
            )
            payload = {
                "type": "subtitles_updated",
                "subtitles": self.subtitle_manager.list_tracks(),
                "sub_state": dict(self.sub_state),
            }
        await self.broadcast(payload)
        await self.broadcast({"type": "chat", "message": sys_msg})

    async def update_media_info(self, new_info: MediaInfo) -> None:
        async with self._lock:
            ts_ms = now_ms()
            self.state["position"] = self.compute_position(ts_ms)
            self.state["updated_at_ms"] = ts_ms
            self.media_info = new_info
            sys_msg = self._make_chat_entry(
                msg_type="system",
                text="Stream-copy MP4 remux complete; reloading media stream.",
            )
        await self.broadcast({"type": "remux_progress", "active": False, "pct": 100})
        await self.broadcast({"type": "media_updated", "media_info": new_info.to_public_dict()})
        await self.broadcast({"type": "chat", "message": sys_msg})

    async def set_movie(self, new_info: MediaInfo) -> None:
        async with self._lock:
            ts_ms = now_ms()
            self.media_info = new_info
            self.state["playing"] = False
            self.state["position"] = 0.0
            self.state["updated_at_ms"] = ts_ms
            self.state["seq"] = int(self.state["seq"]) + 1
            tracks = self.subtitle_manager.list_tracks()
            self.sub_state = {
                "active_id": tracks[0]["id"] if tracks else None,
                "offset_sec": 0.0,
            }
            for c in self.clients.values():
                c.is_buffering = False
            state_snap = self.snapshot_state()
            subs_payload = {
                "type": "subtitles_updated",
                "subtitles": tracks,
                "sub_state": dict(self.sub_state),
            }
            sys_msg = self._make_chat_entry(
                msg_type="system",
                text=f"Loaded movie: {new_info.filename}",
            )
            users_snapshot = self._active_users()

        await self.broadcast({"type": "remux_progress", "active": False, "pct": 100})
        await self.broadcast(subs_payload)
        await self.broadcast({"type": "media_updated", "media_info": new_info.to_public_dict()})
        await self.broadcast({"type": "state", **state_snap})
        await self.broadcast({"type": "users", "users": users_snapshot})
        await self.broadcast({"type": "chat", "message": sys_msg})

    async def broadcast_remux_progress(self, *, active: bool, pct: int = 0, filename: str = "") -> None:
        await self.broadcast(
            {"type": "remux_progress", "active": active, "pct": pct, "filename": filename}
        )

    async def sync_pulse_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(SYNC_PULSE_INTERVAL_SEC)
                async with self._lock:
                    should_pulse = bool(self.state["playing"]) and any(
                        c.joined for c in self.clients.values()
                    )
                    snap = self.snapshot_state(sync=True) if should_pulse else None
                if snap is not None:
                    await self.broadcast({"type": "state", **snap})
        except asyncio.CancelledError:
            return

    async def keepalive_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(KEEPALIVE_INTERVAL_SEC)
                if self.clients:
                    await self.broadcast(
                        {"type": "keepalive", "server_ms": now_ms()},
                        only_joined=False,
                    )
        except asyncio.CancelledError:
            return
