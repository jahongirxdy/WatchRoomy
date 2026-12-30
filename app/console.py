"""In-app console log capture and Cloudflare Quick Tunnel manager for WatchRoomy."""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import sys
import threading
from collections import deque
from pathlib import Path
from typing import TextIO

from app.runtime import bundle_root, exec_root, hidden_subprocess_kwargs

TUNNEL_URL_RE = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")


def augment_tunnel_tool_paths() -> None:
    """Ensure common package-manager and user bin paths containing cloudflared are on PATH."""
    extra_dirs: list[Path] = [exec_root(), bundle_root(), bundle_root() / "bin"]
    if sys.platform == "darwin":
        extra_dirs.extend([Path("/opt/homebrew/bin"), Path("/usr/local/bin"), Path.home() / ".local" / "bin"])
    elif sys.platform == "win32":
        local_app = Path(os.environ.get("LOCALAPPDATA", ""))
        prog_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        prog_x86 = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
        extra_dirs.extend(
            [
                local_app / "Microsoft" / "WinGet" / "Links",
                prog_files / "cloudflared",
                prog_x86 / "cloudflared",
            ]
        )
        winget_pkgs = local_app / "Microsoft" / "WinGet" / "Packages"
        if winget_pkgs.is_dir():
            for match in winget_pkgs.glob("Cloudflare.cloudflared*"):
                for exe in match.rglob("cloudflared.exe"):
                    extra_dirs.append(exe.parent)
    else:
        extra_dirs.extend([Path.home() / ".local" / "bin", Path("/usr/local/bin"), Path("/snap/bin")])

    current_parts = os.environ.get("PATH", "").split(os.pathsep)
    additions = [str(d) for d in extra_dirs if d.is_dir() and str(d) not in current_parts]
    if additions:
        os.environ["PATH"] = os.pathsep.join(additions + current_parts)


class _TeeStream:
    """Mirror writes to the original stream (when present) and a ConsoleBuffer."""

    def __init__(self, orig: TextIO | None, buffer: ConsoleBuffer, *, is_stderr: bool = False) -> None:
        self._orig = orig
        self._buffer = buffer
        self._is_stderr = is_stderr
        self.encoding = getattr(orig, "encoding", "utf-8") or "utf-8"

    def write(self, data: str) -> int:
        if not data:
            return 0
        self._buffer.append_chunk(data)
        if self._orig is not None:
            try:
                self._orig.write(data)
            except OSError:
                pass
        return len(data)

    def flush(self) -> None:
        if self._orig is not None:
            try:
                self._orig.flush()
            except OSError:
                pass

    def isatty(self) -> bool:
        if self._orig is not None and hasattr(self._orig, "isatty"):
            try:
                return bool(self._orig.isatty())
            except OSError:
                return False
        return False

    def fileno(self) -> int:
        if self._orig is not None and hasattr(self._orig, "fileno"):
            return self._orig.fileno()
        raise OSError("Stream has no file descriptor")

    def __getattr__(self, name: str):
        if self._orig is not None:
            return getattr(self._orig, name)
        raise AttributeError(name)


class ConsoleBuffer:
    """Thread-safe ring buffer of terminal/server output for the Host UI."""

    def __init__(self, maxlen: int = 500) -> None:
        self._lines: deque[str] = deque(maxlen=maxlen)
        self._partial = ""
        self._lock = threading.Lock()
        self._installed = False

    def seed_from_launcher_log(self, log_path: Path) -> None:
        """Load the latest launcher section from watchroomy.log if available."""
        if not log_path.is_file():
            return
        try:
            text = log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return
        marker = "=== WatchRoomy launch ("
        idx = text.rfind(marker)
        snippet = text[idx:] if idx != -1 else text[-16384:]
        lines = [line.rstrip() for line in snippet.splitlines() if line.strip()]
        if not lines:
            return
        with self._lock:
            for line in lines[-80:]:
                if line not in self._lines:
                    self._lines.append(line)

    def append_chunk(self, chunk: str) -> None:
        if not chunk:
            return
        with self._lock:
            text = self._partial + chunk
            parts = text.split("\n")
            self._partial = parts.pop()
            for raw_line in parts:
                self._append_line_locked(raw_line)

    def _append_line_locked(self, raw_line: str) -> None:
        if "\r" in raw_line:
            segments = [seg for seg in raw_line.split("\r") if seg]
            if not segments:
                return
            line = segments[-1].rstrip()
            if (
                line.startswith("[remux] Progress:")
                and self._lines
                and self._lines[-1].startswith("[remux] Progress:")
            ):
                self._lines[-1] = line
                return
        else:
            line = raw_line.rstrip()

        if line:
            self._lines.append(line)

    def clear(self) -> None:
        with self._lock:
            self._lines.clear()
            self._partial = ""

    def get_lines(self) -> list[str]:
        with self._lock:
            out = list(self._lines)
            if self._partial.strip():
                out.append(self._partial.strip())
            return out

    def install_capture(self) -> None:
        """Tee sys.stdout/sys.stderr and root logging handlers into this buffer."""
        if self._installed:
            return
        self._installed = True
        orig_stdout = sys.stdout
        orig_stderr = sys.stderr
        teed_stdout = _TeeStream(orig_stdout, self, is_stderr=False)
        teed_stderr = _TeeStream(orig_stderr, self, is_stderr=True)
        sys.stdout = teed_stdout  # type: ignore[assignment]
        sys.stderr = teed_stderr  # type: ignore[assignment]

        root_logger = logging.getLogger()
        for handler in root_logger.handlers:
            if isinstance(handler, logging.StreamHandler):
                if handler.stream in (orig_stderr, orig_stdout, None):
                    handler.setStream(teed_stderr)


class TunnelManager:
    """Manages an optional cloudflared quick tunnel for the WatchRoomy server."""

    def __init__(self, *, port: int, room_token: str, host: str = "127.0.0.1") -> None:
        self.port = port
        self.room_token = room_token
        self.host = host
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._reader_thread: threading.Thread | None = None
        self._active = False
        self._starting = False
        self._public_url: str | None = None
        self._error: str | None = None
        self._stop_requested = False

    def _cloudflared_bin(self) -> str | None:
        augment_tunnel_tool_paths()
        return shutil.which("cloudflared")

    def status_dict(self) -> dict[str, object]:
        with self._lock:
            guest_url = f"{self._public_url}/?token={self.room_token}" if self._public_url else None
            return {
                "active": self._active,
                "starting": self._starting,
                "url": self._public_url,
                "guest_url": guest_url,
                "error": self._error,
                "cloudflared_available": bool(self._cloudflared_bin()),
            }

    def start(self) -> dict[str, object]:
        with self._lock:
            if self._active or self._starting:
                return self.status_dict_unlocked()

            binary = self._cloudflared_bin()
            if not binary:
                if sys.platform == "win32":
                    hint = "Install via winget: winget install Cloudflare.cloudflared"
                elif sys.platform == "darwin":
                    hint = "Install via Homebrew: brew install cloudflared"
                else:
                    hint = "Install cloudflared or download from developers.cloudflare.com"
                self._error = f"cloudflared not found. {hint}"
                print(f"[tunnel] ERROR: {self._error}", file=sys.stderr, flush=True)
                return self.status_dict_unlocked()

            self._stop_requested = False
            self._error = None
            self._public_url = None
            self._active = False
            self._starting = True

            print(f"[tunnel] Starting cloudflared quick tunnel -> http://{self.host}:{self.port} ...", flush=True)
            try:
                proc = subprocess.Popen(
                    [binary, "tunnel", "--url", f"http://{self.host}:{self.port}"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                    **hidden_subprocess_kwargs(),
                )
            except OSError as exc:
                self._starting = False
                self._error = f"Could not start cloudflared: {exc}"
                print(f"[tunnel] ERROR: {self._error}", file=sys.stderr, flush=True)
                return self.status_dict_unlocked()

            self._proc = proc
            self._reader_thread = threading.Thread(
                target=self._watch_proc,
                args=(proc,),
                daemon=True,
            )
            self._reader_thread.start()
            return self.status_dict_unlocked()

    def status_dict_unlocked(self) -> dict[str, object]:
        guest_url = f"{self._public_url}/?token={self.room_token}" if self._public_url else None
        return {
            "active": self._active,
            "starting": self._starting,
            "url": self._public_url,
            "guest_url": guest_url,
            "error": self._error,
            "cloudflared_available": bool(self._cloudflared_bin()),
        }

    def _activate_public_url(self, proc: subprocess.Popen[str], found_url: str) -> None:
        with self._lock:
            if self._proc is not proc or self._stop_requested or self._active:
                return
            self._public_url = found_url
            self._starting = False
            self._active = True
            self._error = None
        guest_url = f"{found_url}/?token={self.room_token}"
        print(
            "\n=== WatchRoomy Cloudflare Tunnel ===\n"
            f"  Guest URL: {guest_url}\n"
            "===================================\n",
            flush=True,
        )

    def _watch_proc(self, proc: subprocess.Popen[str]) -> None:
        last_line = ""
        pending_url: str | None = None
        fallback_timer: threading.Timer | None = None
        try:
            if proc.stdout is not None:
                for raw in proc.stdout:
                    line = raw.rstrip()
                    if not line:
                        continue
                    last_line = line
                    print(f"[cloudflared] {line}", flush=True)
                    match = TUNNEL_URL_RE.search(line)
                    if match:
                        pending_url = match.group(0)
                        if fallback_timer is not None:
                            fallback_timer.cancel()
                        fallback_timer = threading.Timer(
                            3.0, self._activate_public_url, args=(proc, pending_url)
                        )
                        fallback_timer.daemon = True
                        fallback_timer.start()
                    elif pending_url and "Registered tunnel connection" in line:
                        if fallback_timer is not None:
                            fallback_timer.cancel()
                            fallback_timer = None
                        self._activate_public_url(proc, pending_url)
            rc = proc.wait()
        except Exception as exc:
            rc = -1
            last_line = str(exc)
        finally:
            if fallback_timer is not None:
                fallback_timer.cancel()

        with self._lock:
            if self._proc is not proc:
                return
            was_stopped = self._stop_requested
            had_url = bool(self._public_url)
            self._proc = None
            self._starting = False
            self._active = False
            self._public_url = None
            if not was_stopped:
                if not had_url:
                    self._error = last_line or f"cloudflared exited with code {rc}."
                else:
                    self._error = f"Tunnel disconnected (exit code {rc})."
                print(f"[tunnel] {self._error}", file=sys.stderr, flush=True)

    def stop(self) -> dict[str, object]:
        with self._lock:
            self._stop_requested = True
            proc = self._proc
            self._proc = None
            self._starting = False
            self._active = False
            self._public_url = None
            self._error = None

        if proc is not None:
            if proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                except OSError:
                    pass
            print("[tunnel] Cloudflare tunnel stopped.", flush=True)

        return self.status_dict()
