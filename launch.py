"""Cross-platform WatchRoomy launcher: auto-setup (.venv, deps, ffmpeg) + browser launch + tunnel."""

from __future__ import annotations

import ctypes
import json
import multiprocessing
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import TextIO

from app.runtime import (
    bundle_root,
    default_cache_dir,
    exec_root,
    hidden_subprocess_kwargs,
    is_frozen,
    stream_is_interactive_tty,
)
from app.shortcuts import maybe_setup_shortcuts
from app.tunnel_tools import augment_tunnel_tool_paths, ensure_cloudflared, find_cloudflared

ROOT_DIR = exec_root()
VENV_DIR = ROOT_DIR / ".venv"
REQUIREMENTS_FILE = ROOT_DIR / "requirements.txt"

MAX_LOG_BYTES = 2 * 1024 * 1024
BACKGROUND_IDLE_SHUTDOWN_SEC = 120


def _is_interactive_session() -> bool:
    """Return True when stdin or stdout is attached to an interactive terminal."""
    return stream_is_interactive_tty(sys.stdin) or stream_is_interactive_tty(sys.stdout)


def _launcher_cache_dir() -> Path:
    cache_dir = default_cache_dir(ROOT_DIR)
    cache_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    return cache_dir


def _setup_background_logging() -> tuple[Path | None, TextIO | None]:
    """Redirect stdout/stderr to a persistent log file when launched without a terminal."""
    try:
        log_path = _launcher_cache_dir() / "watchroomy.log"
        if log_path.is_file() and os.name == "posix":
            log_path.chmod(0o600)
        if log_path.is_file() and log_path.stat().st_size > MAX_LOG_BYTES:
            try:
                tail = log_path.read_text(encoding="utf-8", errors="replace")[-65536:]
                log_path.write_text(tail, encoding="utf-8")
            except OSError:
                log_path.unlink(missing_ok=True)

        log_fh = open(log_path, "a", encoding="utf-8", errors="replace", buffering=1,
                      opener=lambda path, flags: os.open(path, flags, 0o600))
        log_fh.write(f"\n=== WatchRoomy launch ({time.strftime('%Y-%m-%d %H:%M:%S')}) ===\n")
        log_fh.flush()
        try:
            os.dup2(log_fh.fileno(), 1)
            os.dup2(log_fh.fileno(), 2)
        except OSError:
            pass
        sys.stdout = log_fh
        sys.stderr = log_fh
        return log_path, log_fh
    except OSError:
        return None, None


def _show_error_dialog(title: str, message: str) -> None:
    """Display a graphical error alert when running without a terminal."""
    if _is_interactive_session():
        return

    if sys.platform.startswith("linux"):
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            return
        if shutil.which("zenity"):
            try:
                subprocess.run(
                    ["zenity", "--error", f"--title={title}", f"--text={message}", "--no-markup"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
                return
            except OSError:
                pass
        if shutil.which("kdialog"):
            try:
                subprocess.run(
                    ["kdialog", "--error", message, "--title", title],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
                return
            except OSError:
                pass
    elif sys.platform == "darwin" and shutil.which("osascript"):
        try:
            esc_title = title.replace("\\", "\\\\").replace('"', '\\"')
            esc_msg = message.replace("\\", "\\\\").replace('"', '\\"')
            subprocess.run(
                [
                    "osascript",
                    "-e",
                    f'display alert "{esc_title}" message "{esc_msg}" as critical',
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            return
        except OSError:
            pass

    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(title, message, parent=root)
        root.destroy()
        return
    except Exception:
        pass

    if sys.platform.startswith("linux") and shutil.which("notify-send"):
        try:
            subprocess.run(
                ["notify-send", "-u", "critical", title, message],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        except OSError:
            pass


def venv_python_path() -> Path:
    if sys.platform == "win32":
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def _augment_tool_paths() -> None:
    """Ensure common package-manager binary locations are in PATH (Finder/WinGet/Homebrew)."""
    augment_tunnel_tool_paths(ROOT_DIR)
    extra_dirs: list[Path] = []
    if sys.platform == "win32":
        local_app = Path(os.environ.get("LOCALAPPDATA", ""))
        prog_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        extra_dirs.extend([prog_files / "ffmpeg" / "bin", Path(r"C:\ffmpeg\bin")])
        winget_pkgs = local_app / "Microsoft" / "WinGet" / "Packages"
        if winget_pkgs.is_dir():
            for match in winget_pkgs.glob("Gyan.FFmpeg*"):
                for bin_dir in match.rglob("bin"):
                    if (bin_dir / "ffmpeg.exe").is_file():
                        extra_dirs.append(bin_dir)

    current_parts = os.environ.get("PATH", "").split(os.pathsep)
    additions = [str(d) for d in extra_dirs if d.is_dir() and str(d) not in current_parts]
    if additions:
        os.environ["PATH"] = os.pathsep.join(additions + current_parts)

    if is_frozen():
        # Keep helper versions consistent even when another FFmpeg is installed.
        bundled = str(bundle_root() / "bin")
        parts = os.environ.get("PATH", "").split(os.pathsep)
        os.environ["PATH"] = os.pathsep.join([bundled, *(p for p in parts if p != bundled)])


def _run_install_cmd(cmd: list[str], label: str) -> bool:
    print(f"[setup] Installing {label} via: {' '.join(cmd)}")
    try:
        kwargs: dict[str, object] = {}
        if not _is_interactive_session():
            kwargs.update(hidden_subprocess_kwargs())
            if sys.stdout is not None:
                kwargs["stdout"] = sys.stdout
                kwargs["stderr"] = subprocess.STDOUT
        res = subprocess.run(cmd, **kwargs)
        return res.returncode == 0
    except OSError as exc:
        print(f"[setup] Could not run installer ({exc}).")
        return False


def _install_system_package(tool: str) -> bool:
    """Attempt automated installation of ffmpeg or cloudflared using the OS package manager."""
    if sys.platform == "win32":
        if shutil.which("winget"):
            pkg_id = "Gyan.FFmpeg" if tool == "ffmpeg" else "Cloudflare.cloudflared"
            return _run_install_cmd(
                [
                    "winget",
                    "install",
                    "-e",
                    "--id",
                    pkg_id,
                    "--accept-package-agreements",
                    "--accept-source-agreements",
                ],
                tool,
            )
        return False

    if sys.platform == "darwin":
        if shutil.which("brew"):
            return _run_install_cmd(["brew", "install", tool], tool)
        return False

    # Linux
    sudo_prefix: list[str] | None = None
    if os.geteuid() == 0:
        sudo_prefix = []
    elif _is_interactive_session() and shutil.which("sudo"):
        sudo_prefix = ["sudo"]
    elif shutil.which("pkexec"):
        sudo_prefix = ["pkexec"]
    elif shutil.which("sudo"):
        probe = subprocess.run(
            ["sudo", "-n", "true"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if probe.returncode == 0:
            sudo_prefix = ["sudo", "-n"]

    if sudo_prefix is None:
        return False

    if shutil.which("pacman"):
        return _run_install_cmd([*sudo_prefix, "pacman", "-S", "--needed", "--noconfirm", tool], tool)
    if shutil.which("apt-get"):
        if tool == "ffmpeg":
            _run_install_cmd([*sudo_prefix, "apt-get", "update"], "apt index")
            return _run_install_cmd([*sudo_prefix, "apt-get", "install", "-y", "ffmpeg"], tool)
        return False
    if shutil.which("dnf"):
        return _run_install_cmd([*sudo_prefix, "dnf", "install", "-y", tool], tool)
    if shutil.which("zypper"):
        return _run_install_cmd([*sudo_prefix, "zypper", "install", "-y", tool], tool)
    return False


def ensure_media_tools(*, need_tunnel: bool, require_tunnel: bool = False) -> bool:
    _augment_tool_paths()
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        print("[setup] FFmpeg/FFprobe not found. Attempting automatic install...")
        _install_system_package("ffmpeg")
        _augment_tool_paths()

    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        hint = (
            "Install via winget:  winget install Gyan.FFmpeg"
            if sys.platform == "win32"
            else (
                "Install Homebrew (https://brew.sh) then run:  brew install ffmpeg"
                if sys.platform == "darwin"
                else "Install via your package manager (e.g., sudo pacman -S ffmpeg  OR  sudo apt install ffmpeg)"
            )
        )
        msg = f"FFmpeg (ffmpeg + ffprobe) is required and could not be installed automatically.\n\n{hint}"
        print(f"\nERROR: {msg}")
        _show_error_dialog("WatchRoomy — FFmpeg Required", msg)
        return False

    if need_tunnel and not find_cloudflared(ROOT_DIR):
        if not ensure_cloudflared(ROOT_DIR, allow_download=True):
            _install_system_package("cloudflared")
        _augment_tool_paths()

    if require_tunnel and not find_cloudflared(ROOT_DIR):
        hint = (
            "Install via winget:  winget install Cloudflare.cloudflared"
            if sys.platform == "win32"
            else (
                "Install via Homebrew:  brew install cloudflared"
                if sys.platform == "darwin"
                else "Download from: https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/"
            )
        )
        msg = f"--tunnel requires 'cloudflared'.\n\n{hint}"
        print(f"\nERROR: {msg}")
        _show_error_dialog("WatchRoomy — cloudflared Required", msg)
        return False

    return True


def ensure_virtualenv() -> Path:
    vpy = venv_python_path()
    hidden = hidden_subprocess_kwargs() if not _is_interactive_session() else {}
    if not vpy.is_file():
        print("[setup] Creating Python virtual environment (.venv)...")
        subprocess.run([sys.executable, "-m", "venv", str(VENV_DIR)], check=True, **hidden)

    check = subprocess.run(
        [str(vpy), "-c", "import fastapi, uvicorn, multipart, websockets"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        **hidden,
    )
    installed_lock = VENV_DIR / "watchroomy-requirements.txt"
    requirements = REQUIREMENTS_FILE.read_bytes()
    if check.returncode != 0 or not installed_lock.exists() or installed_lock.read_bytes() != requirements:
        print("[setup] Installing pinned WatchRoomy dependencies...")
        subprocess.run([str(vpy), "-m", "pip", "install", "-r", str(REQUIREMENTS_FILE)], check=True, **hidden)
        installed_lock.write_bytes(requirements)

    return vpy


def parse_launcher_args(argv: list[str]) -> tuple[dict[str, object], list[str]]:
    opts: dict[str, object] = {
        "show_help": False,
        "show_version": False,
        "use_tunnel": False,
        "no_tunnel": False,
        "no_open": False,
        "install_shortcut": False,
        "install_shortcut_only": False,
        "no_shortcut_prompt": False,
        "bind_host": "127.0.0.1",
        "port": 8000,
        "port_explicit": False,
        "has_session_override": False,
        "room_token": "",
        "host_token": "",
    }
    passthrough: list[str] = []

    session_override_flags = {
        "--movie",
        "--sub",
        "--remux",
        "--audio-track",
        "--extract-subs",
        "--host-locked",
        "--host",
        "--cache-dir",
    }

    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("-h", "--help"):
            opts["show_help"] = True
            passthrough.append(arg)
            i += 1
        elif arg == "--version":
            opts["show_version"] = True
            passthrough.append(arg)
            i += 1
        elif arg == "--tunnel":
            opts["use_tunnel"] = True
            opts["no_tunnel"] = False
            opts["has_session_override"] = True
            i += 1
        elif arg == "--no-tunnel":
            opts["no_tunnel"] = True
            opts["use_tunnel"] = False
            opts["has_session_override"] = True
            passthrough.append(arg)
            i += 1
        elif arg == "--no-open":
            opts["no_open"] = True
            i += 1
        elif arg == "--install-shortcut":
            opts["install_shortcut"] = True
            i += 1
        elif arg == "--install-shortcut-only":
            opts["install_shortcut"] = True
            opts["install_shortcut_only"] = True
            i += 1
        elif arg == "--no-shortcut-prompt":
            opts["no_shortcut_prompt"] = True
            i += 1
        elif arg == "--host" and i + 1 < len(argv):
            opts["bind_host"] = argv[i + 1]
            opts["has_session_override"] = True
            passthrough.extend([arg, argv[i + 1]])
            i += 2
        elif arg.startswith("--host="):
            opts["bind_host"] = arg.split("=", 1)[1]
            opts["has_session_override"] = True
            passthrough.append(arg)
            i += 1
        elif arg == "--port" and i + 1 < len(argv):
            opts["port"] = int(argv[i + 1])
            opts["port_explicit"] = True
            passthrough.extend([arg, argv[i + 1]])
            i += 2
        elif arg.startswith("--port="):
            opts["port"] = int(arg.split("=", 1)[1])
            opts["port_explicit"] = True
            passthrough.append(arg)
            i += 1
        elif arg == "--token" and i + 1 < len(argv):
            opts["room_token"] = argv[i + 1]
            opts["has_session_override"] = True
            passthrough.append(f"{arg}={argv[i + 1]}")
            i += 2
        elif arg.startswith("--token="):
            opts["room_token"] = arg.split("=", 1)[1]
            opts["has_session_override"] = True
            passthrough.append(arg)
            i += 1
        elif arg == "--host-token" and i + 1 < len(argv):
            opts["host_token"] = argv[i + 1]
            opts["has_session_override"] = True
            passthrough.append(f"{arg}={argv[i + 1]}")
            i += 2
        elif arg.startswith("--host-token="):
            opts["host_token"] = arg.split("=", 1)[1]
            opts["has_session_override"] = True
            passthrough.append(arg)
            i += 1
        else:
            flag_name = arg.split("=", 1)[0]
            if flag_name in session_override_flags:
                opts["has_session_override"] = True
            passthrough.append(arg)
            i += 1

    return opts, passthrough


def port_is_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.25):
            return True
    except OSError:
        return False


def _pid_is_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        try:
            kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
            kernel32.OpenProcess.restype = ctypes.c_void_p
            kernel32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
            kernel32.GetExitCodeProcess.restype = ctypes.c_int
            kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
            kernel32.CloseHandle.restype = ctypes.c_int

            handle = kernel32.OpenProcess(0x1000, 0, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
            if not handle:
                return False
            try:
                exit_code = ctypes.c_uint32()
                if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                    return exit_code.value == 259  # STILL_ACTIVE
                return False
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return True
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _instance_file_for_port(port: int) -> Path:
    return _launcher_cache_dir() / f"instance-{port}.json"


def _default_instance_file() -> Path:
    return _launcher_cache_dir() / "instance-default.json"


def _probe_watchroomy_instance(instance_path: Path) -> dict[str, object] | None:
    if not instance_path.is_file():
        return None
    try:
        data = json.loads(instance_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None
        pid = int(data.get("pid") or 0)
        host = str(data.get("host") or "127.0.0.1")
        port = int(data.get("port") or 0)
        host_url = str(data.get("host_url") or "")
        room_token = str(data.get("room_token") or "")
        host_token = str(data.get("host_token") or "")
    except (OSError, ValueError, TypeError):
        return None

    if not _pid_is_alive(pid) or port <= 0 or not host_url or not room_token or not host_token:
        instance_path.unlink(missing_ok=True)
        return None

    status_url = f"http://{host}:{port}/api/host/status?token={room_token}&host={host_token}"
    try:
        with urllib.request.urlopen(status_url, timeout=0.6) as resp:
            if resp.status != 200:
                return None
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
            if isinstance(payload, dict) and payload.get("app") == "WatchRoomy":
                return data
    except (urllib.error.URLError, OSError, ValueError):
        pass

    instance_path.unlink(missing_ok=True)
    return None


def _write_instance_files(
    paths: list[Path],
    *,
    pid: int,
    host: str,
    port: int,
    host_url: str,
    room_token: str,
    host_token: str,
) -> None:
    payload = json.dumps(
        {
            "pid": pid,
            "host": host,
            "port": port,
            "host_url": host_url,
            "room_token": room_token,
            "host_token": host_token,
        },
        indent=2,
    ) + "\n"
    for path in paths:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(payload, encoding="utf-8")
            if sys.platform != "win32":
                os.chmod(path, 0o600)
        except OSError:
            pass


def _find_free_port(host: str, start_port: int, max_offset: int = 25) -> int | None:
    for candidate in range(start_port, start_port + max_offset + 1):
        if not port_is_open(host, candidate):
            return candidate
    return None


def open_default_browser(url: str) -> None:
    if sys.platform.startswith("linux"):
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            print("[browser] No graphical display detected; open Host URL manually.")
            return
        if shutil.which("xdg-open"):
            print("[browser] Opening Host URL in your default browser...")
            subprocess.Popen(
                ["xdg-open", url],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return
    elif sys.platform == "darwin":
        if shutil.which("open"):
            print("[browser] Opening Host URL in your default browser...")
            subprocess.Popen(["open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return

    print("[browser] Opening Host URL in your default browser...")
    webbrowser.open_new_tab(url)


def _run_launcher(args_list: list[str]) -> int:
    opts, passthrough = parse_launcher_args(args_list)
    frozen = is_frozen()
    interactive = _is_interactive_session()

    log_path: Path | None = None
    log_fh: TextIO | None = None
    if not interactive and not (opts["show_help"] or opts["show_version"]):
        log_path, log_fh = _setup_background_logging()

    try:
        if frozen:
            server_cmd_prefix = [str(Path(sys.executable).resolve()), "--server"]
            server_cwd = str(Path.cwd())
        else:
            try:
                vpy = ensure_virtualenv()
            except subprocess.CalledProcessError as exc:
                msg = f"Failed to set up Python environment for WatchRoomy:\n{exc}"
                print(f"ERROR setting up Python environment: {exc}", file=sys.stderr)
                _show_error_dialog("WatchRoomy — Setup Error", msg)
                return 1
            server_cmd_prefix = [str(vpy), "-m", "app.main"]
            server_cwd = str(ROOT_DIR)

        if opts["show_help"] or opts["show_version"]:
            if sys.stdout is None:
                sys.stdout = open(os.devnull, "w", encoding="utf-8")
            if sys.stderr is None:
                sys.stderr = open(os.devnull, "w", encoding="utf-8")
            return subprocess.run([*server_cmd_prefix, *passthrough], cwd=server_cwd).returncode

        if opts["install_shortcut_only"]:
            maybe_setup_shortcuts(ROOT_DIR, force_install=True, skip_prompt=True)
            return 0

        bind_host = str(opts["bind_host"])
        display_host = "127.0.0.1" if bind_host in {"0.0.0.0", "::"} else bind_host
        port = int(opts["port"])
        port_explicit = bool(opts["port_explicit"])
        has_session_override = bool(opts["has_session_override"])
        use_tunnel = bool(opts["use_tunnel"])

        # Reuse an already-running WatchRoomy session when launched normally (e.g. clicking desktop icon again).
        if not has_session_override:
            candidate_files = [_instance_file_for_port(port)]
            if not port_explicit:
                candidate_files.insert(0, _default_instance_file())
            for inst_path in candidate_files:
                existing = _probe_watchroomy_instance(inst_path)
                if existing is not None:
                    existing_url = str(existing["host_url"])
                    print(
                        f"[launcher] WatchRoomy is already running on port {existing['port']}; "
                        "reopening existing session.",
                        flush=True,
                    )
                    if not opts["no_open"]:
                        open_default_browser(existing_url)
                    return 0

        if port_is_open(display_host, port):
            if not port_explicit and not has_session_override:
                free_port = _find_free_port(display_host, port + 1)
                if free_port is None:
                    msg = f"Port {port} (and nearby ports) are already in use by another program."
                    print(f"ERROR: {msg}", file=sys.stderr)
                    _show_error_dialog("WatchRoomy — Port Busy", msg)
                    return 1
                port = free_port
                passthrough.extend(["--port", str(port)])
            else:
                msg = (
                    f"Port {port} is already in use.\n\n"
                    "If WatchRoomy is already running, stop it first or pass a different --port."
                )
                print(f"ERROR: {msg}", file=sys.stderr)
                _show_error_dialog("WatchRoomy — Port Busy", msg)
                return 1

        auto_tunnel = use_tunnel
        if not ensure_media_tools(need_tunnel=auto_tunnel, require_tunnel=use_tunnel):
            return 1

        maybe_setup_shortcuts(
            ROOT_DIR,
            force_install=bool(opts["install_shortcut"]),
            skip_prompt=bool(opts["no_shortcut_prompt"]) or frozen,
        )

        room_token = str(opts["room_token"] or "")
        if not room_token:
            room_token = secrets.token_urlsafe(16)
            passthrough.append(f"--token={room_token}")

        host_token = str(opts["host_token"] or "")
        if not host_token:
            host_token = secrets.token_urlsafe(16)
            passthrough.append(f"--host-token={host_token}")

        if use_tunnel:
            passthrough.append("--tunnel")
        if not interactive and not use_tunnel:
            passthrough.extend(["--idle-shutdown-sec", str(BACKGROUND_IDLE_SHUTDOWN_SEC)])

        host_url = f"http://{display_host}:{port}/?token={room_token}&host={host_token}"

        detach_on_macos = sys.platform == "darwin" and not interactive
        popen_kwargs: dict[str, object] = {"cwd": server_cwd}
        if log_fh is not None:
            popen_kwargs["stdout"] = log_fh
            popen_kwargs["stderr"] = subprocess.STDOUT
        if not interactive:
            popen_kwargs.update(hidden_subprocess_kwargs())
        if detach_on_macos:
            popen_kwargs["stdin"] = subprocess.DEVNULL
            popen_kwargs["start_new_session"] = True
            popen_kwargs["close_fds"] = True

        server_proc = subprocess.Popen(
            [*server_cmd_prefix, *passthrough],
            **popen_kwargs,
        )

        instance_files = [_instance_file_for_port(port)]
        if not port_explicit and not has_session_override:
            instance_files.append(_default_instance_file())

        stop_event = threading.Event()
        browser_opened_event = threading.Event()

        def cleanup_instance_files() -> None:
            for inst_path in instance_files:
                try:
                    if inst_path.is_file():
                        data = json.loads(inst_path.read_text(encoding="utf-8"))
                        if isinstance(data, dict) and int(data.get("pid") or 0) == server_proc.pid:
                            inst_path.unlink(missing_ok=True)
                except (OSError, ValueError, TypeError):
                    inst_path.unlink(missing_ok=True)

        def terminate_children() -> None:
            stop_event.set()
            if server_proc.poll() is None:
                try:
                    server_proc.terminate()
                except OSError:
                    pass
            try:
                server_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server_proc.kill()
                server_proc.wait()
            cleanup_instance_files()

        def handle_signal(_signum, _frame) -> None:
            raise SystemExit(0)

        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                signal.signal(sig, handle_signal)
            except (ValueError, OSError):
                pass

        def startup_watcher() -> None:
            while not stop_event.is_set():
                if server_proc.poll() is not None:
                    return
                if port_is_open(display_host, port):
                    break
                time.sleep(0.25)

            if stop_event.is_set() or server_proc.poll() is not None:
                return

            _write_instance_files(
                instance_files,
                pid=server_proc.pid,
                host=display_host,
                port=port,
                host_url=host_url,
                room_token=room_token,
                host_token=host_token,
            )

            if not opts["no_open"]:
                open_default_browser(host_url)
            browser_opened_event.set()

        watcher = threading.Thread(target=startup_watcher, daemon=True)
        watcher.start()

        try:
            if detach_on_macos:
                while server_proc.poll() is None and not browser_opened_event.is_set():
                    time.sleep(0.1)
                if browser_opened_event.is_set():
                    return 0
            exit_code = server_proc.wait()
            if exit_code != 0 and not browser_opened_event.is_set():
                tail = ""
                if log_path is not None and log_path.is_file():
                    try:
                        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
                        tail = "\n".join(lines[-12:])
                    except OSError:
                        pass
                err_msg = f"WatchRoomy server failed to start (exit code {exit_code})."
                if tail:
                    err_msg = f"{err_msg}\n\nRecent log:\n{tail}"
                _show_error_dialog("WatchRoomy — Startup Failed", err_msg)
            return exit_code
        except KeyboardInterrupt:
            return 0
        finally:
            if not (detach_on_macos and browser_opened_event.is_set()):
                terminate_children()
    finally:
        if log_fh is not None:
            try:
                log_fh.close()
            except OSError:
                pass


def main(argv: list[str] | None = None) -> int:
    multiprocessing.freeze_support()
    args_list = list(sys.argv[1:] if argv is None else argv)

    if args_list and args_list[0] == "--server":
        from app.main import main as server_main

        return server_main(args_list[1:])

    if not args_list or args_list == ["--verify-desktop"]:
        from app.desktop import show_launcher
        return show_launcher(
            _default_instance_file(), _probe_watchroomy_instance, open_default_browser,
            verify=bool(args_list),
        )

    exit_code = _run_launcher(args_list)
    if (
        exit_code != 0
        and is_frozen()
        and sys.platform == "win32"
        and not args_list
        and stream_is_interactive_tty(sys.stdin)
    ):
        try:
            input("\nPress Enter to exit...")
        except (EOFError, KeyboardInterrupt):
            pass
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
