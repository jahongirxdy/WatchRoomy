"""Automated end-to-end verification for packaged WatchRoomy builds (Windows, macOS, Linux)."""

from __future__ import annotations

import asyncio
import ctypes
import json
import os
import plistlib
import re
import secrets
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

import websockets

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DIST_DIR = PROJECT_ROOT / "dist"
TEST_PORT = 18769


def _frozen_cache_dir() -> Path:
    if sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA", "").strip()
        base = Path(local_app) if local_app else (Path.home() / "AppData" / "Local")
        return base / "WatchRoomy" / "cache"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "WatchRoomy"
    xdg_cache = os.environ.get("XDG_CACHE_HOME", "").strip()
    base = Path(xdg_cache).expanduser() if xdg_cache else (Path.home() / ".cache")
    return base / "watchroomy"


def _packaged_binary() -> Path:
    if sys.platform == "win32":
        return DIST_DIR / "WatchRoomy" / "WatchRoomy.exe"
    if sys.platform == "darwin":
        return DIST_DIR / "WatchRoomy.app" / "Contents" / "MacOS" / "WatchRoomy"
    return DIST_DIR / "WatchRoomy" / "WatchRoomy"


def _expected_version() -> str:
    env_ver = os.environ.get("WATCHROOMY_VERSION", "").lstrip("v").strip()
    if env_ver:
        return env_ver
    runtime_py = PROJECT_ROOT / "app" / "runtime.py"
    match = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', runtime_py.read_text(encoding="utf-8"), re.M)
    return match.group(1) if match else ""


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        kernel32.OpenProcess.restype = ctypes.c_void_p
        kernel32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        kernel32.GetExitCodeProcess.restype = ctypes.c_int
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.restype = ctypes.c_int

        handle = kernel32.OpenProcess(0x1000, 0, pid)
        if not handle:
            return False
        try:
            exit_code = ctypes.c_uint32()
            if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return exit_code.value == 259
            return False
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _verify_media_tools(binary: Path, tmp: Path) -> None:
    search_root = binary.parent if sys.platform != "darwin" else DIST_DIR / "WatchRoomy.app"
    suffix = ".exe" if sys.platform == "win32" else ""
    tools = [next(search_root.rglob("bin/" + tool + suffix)) for tool in ("ffmpeg", "ffprobe")]
    raw = tmp / "sample.pcm"
    raw.write_bytes(bytes(44100 * 2))
    sample = tmp / "sample.m4a"
    subprocess.run([tools[0], "-v", "error", "-f", "s16le", "-ar", "44100", "-ac", "1",
                    "-i", raw, "-c:a", "aac", sample], check=True, timeout=30)
    result = subprocess.check_output([tools[1], "-v", "error", "-show_streams", "-of", "json", sample])
    assert json.loads(result)["streams"][0]["codec_name"] == "aac"


def _verify_macos_bundle() -> None:
    app_bundle = DIST_DIR / "WatchRoomy.app"
    plist_path = app_bundle / "Contents" / "Info.plist"
    assert plist_path.is_file(), f"Missing Info.plist at {plist_path}"
    with plist_path.open("rb") as fh:
        info = plistlib.load(fh)
    assert info.get("LSUIElement") is False, f"Expected LSUIElement=False in Info.plist, got {info.get('LSUIElement')!r}"
    subprocess.run(["plutil", "-lint", str(plist_path)], check=True)
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app_bundle)], check=True)
    print("[verify] macOS Info.plist (LSUIElement=False) and codesign OK")


def _verify_linux_shortcut(binary: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="watchroomy-shortcut-test-") as tmp:
        tmp_path = Path(tmp)
        fake_home = tmp_path / "home"
        (fake_home / "Desktop").mkdir(parents=True)
        env = os.environ.copy()
        env["HOME"] = str(fake_home)
        env["XDG_DATA_HOME"] = str(fake_home / ".local" / "share")
        subprocess.run(
            [str(binary), "--install-shortcut-only"],
            cwd=str(binary.parent),
            env=env,
            check=True,
            timeout=10,
        )
        desktop_file = fake_home / ".local" / "share" / "applications" / "watchroomy.desktop"
        assert desktop_file.is_file(), "watchroomy.desktop not created"
        text = desktop_file.read_text(encoding="utf-8")
        assert "Terminal=false" in text, f"Expected Terminal=false in:\n{text}"
    print("[verify] Linux --install-shortcut-only (Terminal=false) OK")


async def _verify_ws_and_shutdown(port: int, room_token: str, host_token: str) -> None:
    ws_url = f"ws://127.0.0.1:{port}/ws?token={room_token}&host={host_token}"
    async with websockets.connect(ws_url) as ws:
        await ws.send(json.dumps({"type": "hello", "name": "CIHost"}))
        welcome = json.loads(await ws.recv())
        assert welcome.get("type") == "welcome" and welcome.get("is_host") is True, welcome

        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/host/shutdown?token={room_token}&host={host_token}",
            method="POST",
            data=b"",
        )
        with urllib.request.urlopen(req, timeout=3) as resp:
            assert resp.status == 200

        got_shutdown = False
        for _ in range(10):
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=3)
            except websockets.ConnectionClosed:
                break
            if json.loads(raw).get("type") == "server_shutdown":
                got_shutdown = True
                break
        assert got_shutdown, "Did not receive server_shutdown WebSocket message"


def main() -> int:
    binary = _packaged_binary()
    if not binary.is_file():
        raise FileNotFoundError(f"Packaged binary not found: {binary}")

    if sys.platform == "darwin":
        _verify_macos_bundle()
    elif sys.platform.startswith("linux"):
        _verify_linux_shortcut(binary)

    cache_dir = _frozen_cache_dir()
    inst_file = cache_dir / f"instance-{TEST_PORT}.json"
    if inst_file.exists():
        raise RuntimeError(f"Test port already has an instance file: {inst_file}")

    server_pid = 0
    proc: subprocess.Popen[bytes] | None = None
    with tempfile.TemporaryDirectory(prefix="watchroomy-ci-tools-") as tmp_dir:
        env = os.environ.copy()
        env["WATCHROOMY_DISABLE_UPDATE_CHECK"] = "1"
        _verify_media_tools(binary, Path(tmp_dir))
        if (cache_dir / "instance-default.json").exists():
            raise RuntimeError("Close your default room before running desktop verification.")
        subprocess.run([str(binary), "--verify-desktop"], env=env, check=True, timeout=150)

        try:
            proc = subprocess.Popen(
                [str(binary), "--port", str(TEST_PORT), "--no-open",
                 "--token", "-" + secrets.token_urlsafe(16),
                 "--host-token", "-" + secrets.token_urlsafe(16)],
                cwd=str(binary.parent),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                **({"start_new_session": True} if sys.platform != "win32" else {}),
            )

            deadline = time.monotonic() + 20.0
            inst: dict[str, object] | None = None
            while time.monotonic() < deadline:
                if sys.platform != "darwin" and proc.poll() is not None:
                    raise RuntimeError(f"Packaged launcher exited early with code {proc.returncode}")
                if inst_file.is_file():
                    try:
                        data = json.loads(inst_file.read_text(encoding="utf-8"))
                        if isinstance(data, dict) and data.get("host_token"):
                            inst = data
                            break
                    except (OSError, ValueError):
                        pass
                time.sleep(0.2)

            assert inst is not None, f"Timed out waiting for {inst_file}"
            server_pid = int(inst["pid"])
            room_token = str(inst["room_token"])
            host_token = str(inst["host_token"])

            if sys.platform == "darwin":
                # macOS non-interactive launcher detaches the server and exits 0 cleanly
                assert proc.wait(timeout=10) == 0, "macOS detached launcher did not exit 0"

            assert (cache_dir / "watchroomy.log").is_file(), "watchroomy.log was not created"

            expected_ver = _expected_version()
            with urllib.request.urlopen(
                f"http://127.0.0.1:{TEST_PORT}/api/host/status?token={room_token}&host={host_token}",
                timeout=3,
            ) as resp:
                assert resp.status == 200
                status_payload = json.loads(resp.read().decode("utf-8"))
                assert status_payload.get("app") == "WatchRoomy"
                if expected_ver:
                    assert status_payload.get("version") == expected_ver, status_payload
                tunnel_info = status_payload.get("tunnel") or {}
                assert not tunnel_info["starting"] and not tunnel_info["active"] and not tunnel_info["url"]
                assert tunnel_info.get("cloudflared_available") is True, status_payload

            # Verify /api/host/logs and guest 403 isolation
            guest_req = urllib.request.Request(
                f"http://127.0.0.1:{TEST_PORT}/api/host/logs?token={room_token}",
            )
            try:
                urllib.request.urlopen(guest_req, timeout=3)
                raise AssertionError("Guest request to /api/host/logs should have returned 403")
            except urllib.error.HTTPError as exc:
                assert exc.code == 403, f"Expected 403, got {exc.code}"

            with urllib.request.urlopen(
                f"http://127.0.0.1:{TEST_PORT}/api/host/logs?token={room_token}&host={host_token}",
                timeout=3,
            ) as resp:
                assert resp.status == 200
                logs_payload = json.loads(resp.read().decode("utf-8"))
                assert "=== WatchRoomy Ready ===" in "\n".join(logs_payload["lines"])

            for asset in ("/static/app.js", "/static/movie-peer.js", "/movie-worker.js"):
                with urllib.request.urlopen(
                    f"http://127.0.0.1:{TEST_PORT}{asset}?token={room_token}", timeout=3
                ) as response:
                    assert response.status == 200 and response.read(1), asset

            # Verify single-instance reopen exits 0 immediately
            reopen_res = subprocess.run(
                [str(binary), "--port", str(TEST_PORT), "--no-open"],
                cwd=str(binary.parent),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
            )
            assert reopen_res.returncode == 0, f"Single-instance reopen failed: {reopen_res.returncode}"

            # Verify WebSocket + /api/host/shutdown + cleanup
            asyncio.run(_verify_ws_and_shutdown(TEST_PORT, room_token, host_token))

            if sys.platform != "darwin":
                assert proc.wait(timeout=10) == 0, "Launcher did not exit cleanly after shutdown"

            end_wait = time.monotonic() + 10.0
            while time.monotonic() < end_wait:
                if not _pid_alive(server_pid) and not inst_file.exists():
                    break
                time.sleep(0.15)
            assert not _pid_alive(server_pid), f"Server PID {server_pid} still alive after shutdown"
            assert not inst_file.exists(), f"Instance file {inst_file} was not cleaned up"

            print(f"[verify] Packaged binary lifecycle test PASSED ({sys.platform})")
            return 0
        finally:
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
            if server_pid > 0 and _pid_alive(server_pid):
                try:
                    os.kill(server_pid, signal.SIGTERM)
                except OSError:
                    pass
            inst_file.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
