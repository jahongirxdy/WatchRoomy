"""Non-blocking GitHub Releases update checker (stdlib only)."""

from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from app.runtime import APP_VERSION, get_github_repo

_CACHE_TTL_SEC = 900.0  # 15 minutes
_VERSION_RE = re.compile(r"^v?(\d+(?:\.\d+)*)(?:[+-].*)?$", re.IGNORECASE)
_PRE_OR_BUILD_RE = re.compile(r"^v?\d+(?:\.\d+)*-[0-9A-Za-z.-]+")

_lock = threading.Lock()
_cached_status: UpdateStatus | None = None
_cached_at: float = 0.0


@dataclass(frozen=True)
class UpdateStatus:
    checked: bool
    current_version: str
    latest_version: str | None
    update_available: bool
    release_url: str
    error: str | None = None

    def to_public_dict(self) -> dict[str, object]:
        return {
            "checked": self.checked,
            "current_version": self.current_version,
            "latest_version": self.latest_version,
            "update_available": self.update_available,
            "release_url": self.release_url,
            "error": self.error,
        }


def parse_version_tuple(raw: str) -> tuple[int, ...] | None:
    """Parse a release tag like 'v1.2.3' into an integer tuple (1, 2, 3)."""
    text = raw.strip()
    match = _VERSION_RE.match(text)
    if not match:
        return None
    parts = [int(p) for p in match.group(1).split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def is_newer_version(latest: str, current: str) -> bool:
    """Return True if `latest` represents a strictly higher stable version than `current`."""
    if _PRE_OR_BUILD_RE.match(latest.strip()):
        return False
    latest_tuple = parse_version_tuple(latest)
    current_tuple = parse_version_tuple(current)
    if latest_tuple is None or current_tuple is None:
        return False
    return latest_tuple > current_tuple


def _normalize_release_url(candidate: object, fallback_url: str) -> str:
    if isinstance(candidate, str) and candidate.startswith("https://github.com/"):
        return candidate
    return fallback_url


def check_for_update(*, timeout_sec: float = 4.0) -> UpdateStatus:
    """Query GitHub's latest release API and compare against APP_VERSION."""
    repo = get_github_repo()
    fallback_url = f"https://github.com/{repo}/releases/latest"

    if os.environ.get("WATCHROOMY_DISABLE_UPDATE_CHECK", "").strip().lower() in {"1", "true", "yes"}:
        return UpdateStatus(
            checked=False,
            current_version=APP_VERSION,
            latest_version=None,
            update_available=False,
            release_url=fallback_url,
            error="Update check disabled",
        )

    api_url = f"https://api.github.com/repos/{repo}/releases/latest"
    req = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"WatchRoomy/{APP_VERSION}",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err = "No published releases found yet" if exc.code == 404 else f"GitHub API HTTP {exc.code}"
        return UpdateStatus(
            checked=False,
            current_version=APP_VERSION,
            latest_version=None,
            update_available=False,
            release_url=fallback_url,
            error=err,
        )
    except (OSError, ValueError, urllib.error.URLError) as exc:
        return UpdateStatus(
            checked=False,
            current_version=APP_VERSION,
            latest_version=None,
            update_available=False,
            release_url=fallback_url,
            error=str(exc),
        )

    if not isinstance(payload, dict) or payload.get("draft") or payload.get("prerelease"):
        return UpdateStatus(
            checked=True,
            current_version=APP_VERSION,
            latest_version=None,
            update_available=False,
            release_url=fallback_url,
        )

    tag = str(payload.get("tag_name") or "").strip()
    latest_ver = tag.lstrip("v") if tag else None
    release_url = _normalize_release_url(payload.get("html_url"), fallback_url)
    available = bool(latest_ver and is_newer_version(tag, APP_VERSION))

    return UpdateStatus(
        checked=True,
        current_version=APP_VERSION,
        latest_version=latest_ver,
        update_available=available,
        release_url=release_url,
    )


def get_cached_update_status(*, force_refresh: bool = False, timeout_sec: float = 4.0) -> UpdateStatus:
    """Return cached UpdateStatus or fetch a fresh one if expired or forced."""
    global _cached_status, _cached_at
    now = time.monotonic()
    with _lock:
        if not force_refresh and _cached_status is not None and (now - _cached_at) < _CACHE_TTL_SEC:
            return _cached_status

    status = check_for_update(timeout_sec=timeout_sec)
    with _lock:
        _cached_status = status
        _cached_at = time.monotonic()
    return status
