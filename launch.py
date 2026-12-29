"""Cross-platform WatchRoomy launcher: auto-setup (.venv, deps, ffmpeg) + browser launch + tunnel."""

from __future__ import annotations

import multiprocessing
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from pathlib import Path

from app.runtime import bundle_root, exec_root, is_frozen
from app.shortcuts import maybe_setup_shortcuts

ROOT_DIR = exec_root()
VENV_DIR = ROOT_DIR / ".venv"
REQUIREMENTS_FILE = ROOT_DIR / "requirements.txt"

TUNNEL_URL_RE = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")


def venv_python_path() -> Path:
    if sys.platform == "win32":
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def _augment_tool_paths() -> None:
    """Ensure common package-manager binary locations are in PATH (Finder/WinGet/Homebrew)."""
    extra_dirs: list[Path] = [exec_root(), bundle_root(), bundle_root() / "bin"]
    if sys.platform == "darwin":
        extra_dirs.extend([Path("/opt/homebrew/bin"), Path("/usr/local/bin")])
    elif sys.platform == "win32":
        local_app = Path(os.environ.get("LOCALAPPDATA", ""))
        prog_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        prog_x86 = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
        extra_dirs.extend(
            [
                local_app / "Microsoft" / "WinGet" / "Links",
                prog_files / "ffmpeg" / "bin",
                Path(r"C:\ffmpeg\bin"),
                prog_files / "cloudflared",
                prog_x86 / "cloudflared",
            ]
        )
        winget_pkgs = local_app / "Microsoft" / "WinGet" / "Packages"
        if winget_pkgs.is_dir():
            for match in winget_pkgs.glob("Gyan.FFmpeg*"):
                for bin_dir in match.rglob("bin"):
                    if (bin_dir / "ffmpeg.exe").is_file():
                        extra_dirs.append(bin_dir)
            for match in winget_pkgs.glob("Cloudflare.cloudflared*"):
                for exe in match.rglob("cloudflared.exe"):
                    extra_dirs.append(exe.parent)

    current_parts = os.environ.get("PATH", "").split(os.pathsep)
    additions = [str(d) for d in extra_dirs if d.is_dir() and str(d) not in current_parts]
    if additions:
        os.environ["PATH"] = os.pathsep.join(additions + current_parts)


def _run_install_cmd(cmd: list[str], label: str) -> bool:
    print(f"[setup] Installing {label} via: {' '.join(cmd)}")
    try:
        res = subprocess.run(cmd)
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
    sudo_prefix = ["sudo"] if os.geteuid() != 0 and shutil.which("sudo") else []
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


def ensure_media_tools(*, need_tunnel: bool) -> bool:
    _augment_tool_paths()
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        print("[setup] FFmpeg/FFprobe not found. Attempting automatic install...")
        _install_system_package("ffmpeg")
        _augment_tool_paths()

    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        print("\nERROR: FFmpeg (ffmpeg + ffprobe) is required and could not be installed automatically.")
        if sys.platform == "win32":
            print("Install via winget:  winget install Gyan.FFmpeg")
            print("Or download from:    https://www.gyan.dev/ffmpeg/builds/")
        elif sys.platform == "darwin":
            print("Install Homebrew (https://brew.sh) then run:  brew install ffmpeg")
        else:
            print("Install via your package manager (e.g., sudo pacman -S ffmpeg  OR  sudo apt install ffmpeg)")
        return False

    if need_tunnel and not shutil.which("cloudflared"):
        print("[setup] cloudflared not found. Attempting automatic install...")
        _install_system_package("cloudflared")
        _augment_tool_paths()

    if need_tunnel and not shutil.which("cloudflared"):
        print("\nERROR: --tunnel requires 'cloudflared'.")
        if sys.platform == "win32":
            print("Install via winget:  winget install Cloudflare.cloudflared")
        elif sys.platform == "darwin":
            print("Install via Homebrew:  brew install cloudflared")
        else:
            print("Download from: https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/")
        return False

    return True


def ensure_virtualenv() -> Path:
    vpy = venv_python_path()
    if not vpy.is_file():
        print("[setup] Creating Python virtual environment (.venv)...")
        subprocess.run([sys.executable, "-m", "venv", str(VENV_DIR)], check=True)

    check = subprocess.run(
        [str(vpy), "-c", "import fastapi, uvicorn, multipart, websockets"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if check.returncode != 0:
        print("[setup] Installing WatchRoomy Python dependencies (first run only)...")
        subprocess.run([str(vpy), "-m", "pip", "install", "--upgrade", "pip"], check=False)
        subprocess.run([str(vpy), "-m", "pip", "install", "-r", str(REQUIREMENTS_FILE)], check=True)

    return vpy


def parse_launcher_args(argv: list[str]) -> tuple[dict[str, object], list[str]]:
    opts: dict[str, object] = {
        "show_help": False,
        "show_version": False,
        "use_tunnel": False,
        "no_open": False,
        "install_shortcut": False,
        "no_shortcut_prompt": False,
        "bind_host": "127.0.0.1",
        "port": 8000,
        "room_token": "",
        "host_token": "",
    }
    passthrough: list[str] = []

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
            i += 1
        elif arg == "--no-open":
            opts["no_open"] = True
            i += 1
        elif arg == "--install-shortcut":
            opts["install_shortcut"] = True
            i += 1
        elif arg == "--no-shortcut-prompt":
            opts["no_shortcut_prompt"] = True
            i += 1
        elif arg == "--host" and i + 1 < len(argv):
            opts["bind_host"] = argv[i + 1]
            passthrough.extend([arg, argv[i + 1]])
            i += 2
        elif arg.startswith("--host="):
            opts["bind_host"] = arg.split("=", 1)[1]
            passthrough.append(arg)
            i += 1
        elif arg == "--port" and i + 1 < len(argv):
            opts["port"] = int(argv[i + 1])
            passthrough.extend([arg, argv[i + 1]])
            i += 2
        elif arg.startswith("--port="):
            opts["port"] = int(arg.split("=", 1)[1])
            passthrough.append(arg)
            i += 1
        elif arg == "--token" and i + 1 < len(argv):
            opts["room_token"] = argv[i + 1]
            passthrough.extend([arg, argv[i + 1]])
            i += 2
        elif arg.startswith("--token="):
            opts["room_token"] = arg.split("=", 1)[1]
            passthrough.append(arg)
            i += 1
        elif arg == "--host-token" and i + 1 < len(argv):
            opts["host_token"] = argv[i + 1]
            passthrough.extend([arg, argv[i + 1]])
            i += 2
        elif arg.startswith("--host-token="):
            opts["host_token"] = arg.split("=", 1)[1]
            passthrough.append(arg)
            i += 1
        else:
            passthrough.append(arg)
            i += 1

    return opts, passthrough


def port_is_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.25):
            return True
    except OSError:
        return False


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

    if frozen:
        server_cmd_prefix = [str(Path(sys.executable).resolve()), "--server"]
        server_cwd = str(Path.cwd())
    else:
        try:
            vpy = ensure_virtualenv()
        except subprocess.CalledProcessError as exc:
            print(f"ERROR setting up Python environment: {exc}", file=sys.stderr)
            return 1
        server_cmd_prefix = [str(vpy), "-m", "app.main"]
        server_cwd = str(ROOT_DIR)

    if opts["show_help"] or opts["show_version"]:
        return subprocess.run([*server_cmd_prefix, *passthrough], cwd=server_cwd).returncode

    use_tunnel = bool(opts["use_tunnel"])
    if not ensure_media_tools(need_tunnel=use_tunnel):
        return 1

    maybe_setup_shortcuts(
        ROOT_DIR,
        force_install=bool(opts["install_shortcut"]),
        skip_prompt=bool(opts["no_shortcut_prompt"]) or frozen,
    )

    room_token = str(opts["room_token"] or "")
    if not room_token:
        room_token = secrets.token_urlsafe(16)
        passthrough.extend(["--token", room_token])

    host_token = str(opts["host_token"] or "")
    if not host_token:
        host_token = secrets.token_urlsafe(16)
        passthrough.extend(["--host-token", host_token])

    bind_host = str(opts["bind_host"])
    display_host = "127.0.0.1" if bind_host in {"0.0.0.0", "::"} else bind_host
    port = int(opts["port"])
    host_url = f"http://{display_host}:{port}/?token={room_token}&host={host_token}"

    server_proc = subprocess.Popen(
        [*server_cmd_prefix, *passthrough],
        cwd=server_cwd,
    )

    tunnel_proc: subprocess.Popen[str] | None = None
    tunnel_log_path: Path | None = None
    stop_event = threading.Event()

    def terminate_children() -> None:
        stop_event.set()
        for proc in (tunnel_proc, server_proc):
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                except OSError:
                    pass
        for proc in (tunnel_proc, server_proc):
            if proc is not None:
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        if tunnel_log_path is not None:
            tunnel_log_path.unlink(missing_ok=True)

    def handle_signal(_signum, _frame) -> None:
        raise SystemExit(0)

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, handle_signal)
        except (ValueError, OSError):
            pass

    def startup_watcher() -> None:
        nonlocal tunnel_proc, tunnel_log_path
        while not stop_event.is_set():
            if server_proc.poll() is not None:
                return
            if port_is_open(display_host, port):
                break
            time.sleep(0.25)

        if stop_event.is_set() or server_proc.poll() is not None:
            return

        if not opts["no_open"]:
            open_default_browser(host_url)

        if use_tunnel:
            fd, tmp_name = tempfile.mkstemp(prefix="watchroomy-cloudflared-", suffix=".log")
            os.close(fd)
            tunnel_log_path = Path(tmp_name)
            print(f"[tunnel] Starting cloudflared quick tunnel -> http://127.0.0.1:{port} ...")
            log_fh = open(tunnel_log_path, "w+", encoding="utf-8", errors="replace")
            tunnel_proc = subprocess.Popen(
                ["cloudflared", "tunnel", "--url", f"http://127.0.0.1:{port}"],
                stdout=log_fh,
                stderr=subprocess.STDOUT,
                text=True,
            )
            found_url = None
            for _ in range(80):
                if stop_event.is_set() or tunnel_proc.poll() is not None:
                    break
                content = tunnel_log_path.read_text(encoding="utf-8", errors="replace")
                match = TUNNEL_URL_RE.search(content)
                if match:
                    found_url = match.group(0)
                    break
                time.sleep(0.25)

            if found_url:
                print(
                    "\n=== WatchRoomy Cloudflare Tunnel ===\n"
                    f"  Guest URL: {found_url}/?token={room_token}\n"
                    "===================================\n",
                    flush=True,
                )
            elif not stop_event.is_set():
                print("[tunnel] WARNING: Could not find trycloudflare.com URL in cloudflared output.", file=sys.stderr)

    watcher = threading.Thread(target=startup_watcher, daemon=True)
    watcher.start()

    try:
        return server_proc.wait()
    except KeyboardInterrupt:
        return 0
    finally:
        terminate_children()


def main(argv: list[str] | None = None) -> int:
    multiprocessing.freeze_support()
    args_list = list(sys.argv[1:] if argv is None else argv)

    if args_list and args_list[0] == "--server":
        from app.main import main as server_main

        return server_main(args_list[1:])

    exit_code = _run_launcher(args_list)
    if (
        exit_code != 0
        and is_frozen()
        and sys.platform == "win32"
        and not args_list
        and sys.stdin
        and sys.stdin.isatty()
    ):
        try:
            input("\nPress Enter to exit...")
        except (EOFError, KeyboardInterrupt):
            pass
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
