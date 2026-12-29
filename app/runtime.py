"""Runtime path, version, and frozen-package helpers for WatchRoomy."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

APP_NAME = "WatchRoomy"
APP_VERSION = "1.1.1"
GITHUB_REPO = "jahongirxdy/WatchRoomy"


def get_github_repo() -> str:
    """Return the GitHub owner/repo slug used for release update checks."""
    override = os.environ.get("WATCHROOMY_GITHUB_REPO", "").strip()
    return override or GITHUB_REPO


def is_frozen() -> bool:
    """Return True when running from a PyInstaller-packaged executable."""
    return bool(getattr(sys, "frozen", False))


def bundle_root() -> Path:
    """Return the root directory containing bundled static/ and assets/ data."""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass).resolve()
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def exec_root() -> Path:
    """Return the directory containing the executable (or repo root in source mode)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def default_cache_dir(source_root: Path | None = None) -> Path:
    """Return a writable cache directory for remuxed media and extracted subtitles."""
    if not is_frozen():
        base = source_root.resolve() if source_root is not None else bundle_root()
        return base / ".watchroomy_cache"

    if sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA", "").strip()
        base = Path(local_app) if local_app else (Path.home() / "AppData" / "Local")
        return base / APP_NAME / "cache"

    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / APP_NAME

    xdg_cache = os.environ.get("XDG_CACHE_HOME", "").strip()
    base = Path(xdg_cache).expanduser() if xdg_cache else (Path.home() / ".cache")
    return base / "watchroomy"


def hidden_subprocess_kwargs() -> dict[str, object]:
    """Return platform-specific subprocess kwargs to prevent flashing console windows on Windows."""
    if sys.platform == "win32":
        flag = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        if flag:
            return {"creationflags": flag}
    return {}
