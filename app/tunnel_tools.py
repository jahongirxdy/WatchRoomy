"""Cross-platform cloudflared discovery and official binary auto-installer (stdlib only)."""

from __future__ import annotations

import hashlib
import os
import platform
import shutil
import sys
import tarfile
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

from app.runtime import APP_VERSION, bundle_root, default_cache_dir, exec_root

CLOUDFLARED_BASE_URL = "https://github.com/cloudflare/cloudflared/releases/download/2026.12.2"
CLOUDFLARED_SHA256 = {
    "cloudflared-darwin-amd64.tgz": "f64432dc7b116f78f70853900cc2bb2fd8bc2d9b38acd704b23dcdce2cacfa97",
    "cloudflared-darwin-arm64.tgz": "9a01239dc2fbdb1af4b7ea7230db612069ae2e6a2ca4466ee70e18b04b7156e3",
    "cloudflared-linux-386": "ebd67ce26bd6853563b4c1d54ab08f9a48dae125a5de07fd3274c9e1dccc85a2",
    "cloudflared-linux-amd64": "758796d8fdea3c095a6899865e50a7a80b99d12d63a6e0e881ac14dcb1da51c2",
    "cloudflared-linux-arm": "e175a36a85d351d0eb2078bd1f7b7b1ce65330644ab85ce30849244f4eb60010",
    "cloudflared-linux-arm64": "4dcab96c353485a9b7f3919c2762f2875560553469460c821a696b6f16e2d947",
    "cloudflared-linux-armhf": "b27d4805874a1731e11ef0830a586e3bc522fd17530c3feecc897897fcb6d7ab",
    "cloudflared-windows-386.exe": "017709a6d7e6bebb1e6691a0e856002a78ba1431531a31495ce85a04c69305b1",
    "cloudflared-windows-amd64.exe": "6957105acaf646bd45a85f651057bde93738a7124dc41d6324f8abfe530a7264",
}
_DOWNLOAD_LOCK = threading.Lock()


def cloudflared_executable_name(system_platform: str | None = None) -> str:
    """Return the platform-specific cloudflared executable filename."""
    plat = system_platform or sys.platform
    return "cloudflared.exe" if plat == "win32" else "cloudflared"


def managed_cloudflared_bin_dir(source_root: Path | None = None) -> Path:
    """Return WatchRoomy's writable per-user bin directory for downloaded tools."""
    return default_cache_dir(source_root) / "bin"


def augment_tunnel_tool_paths(source_root: Path | None = None) -> None:
    """Ensure bundled, managed, and package-manager cloudflared paths are on PATH."""
    extra_dirs: list[Path] = [
        exec_root(),
        bundle_root(),
        bundle_root() / "bin",
        managed_cloudflared_bin_dir(source_root),
    ]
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

    current_parts = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    additions: list[str] = []
    for d in extra_dirs:
        s = str(d)
        if d.is_dir() and s not in current_parts and s not in additions:
            additions.append(s)
    if additions:
        os.environ["PATH"] = os.pathsep.join(additions + current_parts)


def find_cloudflared(source_root: Path | None = None) -> str | None:
    """Locate a runnable cloudflared binary across bundled, managed, and system paths."""
    augment_tunnel_tool_paths(source_root)
    return shutil.which("cloudflared")


def cloudflared_download_asset(
    system_platform: str | None = None,
    machine: str | None = None,
) -> tuple[str, bool] | None:
    """Return (asset_filename, is_tar_gz) for the official cloudflared GitHub release."""
    plat = (system_platform or sys.platform).lower()
    arch = (machine or platform.machine()).lower()

    if plat == "win32":
        if arch in {"amd64", "x86_64", "x64"}:
            return ("cloudflared-windows-amd64.exe", False)
        if arch in {"x86", "i386", "i686"}:
            return ("cloudflared-windows-386.exe", False)
        return None

    if plat == "darwin":
        if arch in {"arm64", "aarch64"}:
            return ("cloudflared-darwin-arm64.tgz", True)
        if arch in {"x86_64", "amd64"}:
            return ("cloudflared-darwin-amd64.tgz", True)
        return None

    if plat.startswith("linux"):
        if arch in {"x86_64", "amd64"}:
            return ("cloudflared-linux-amd64", False)
        if arch in {"arm64", "aarch64"}:
            return ("cloudflared-linux-arm64", False)
        if arch in {"armv7l", "armhf"}:
            return ("cloudflared-linux-armhf", False)
        if arch == "arm":
            return ("cloudflared-linux-arm", False)
        if arch in {"i386", "i686", "x86"}:
            return ("cloudflared-linux-386", False)
        return None

    return None


def download_cloudflared_binary(
    dest_dir: Path,
    *,
    system_platform: str | None = None,
    machine: str | None = None,
    timeout_sec: float = 90.0,
) -> Path:
    """Download the official cloudflared binary for this OS/arch into dest_dir."""
    plat = system_platform or sys.platform
    asset_info = cloudflared_download_asset(plat, machine)
    if asset_info is None:
        raise RuntimeError(
            f"Unsupported platform/architecture for automatic cloudflared download: {plat}/{machine or platform.machine()}"
        )

    asset_name, is_tgz = asset_info
    url = f"{CLOUDFLARED_BASE_URL}/{asset_name}"
    dest_dir.mkdir(parents=True, exist_ok=True)
    exe_name = cloudflared_executable_name(plat)
    dest_path = dest_dir / exe_name

    req = urllib.request.Request(
        url,
        headers={"User-Agent": f"WatchRoomy/{APP_VERSION}"},
    )

    with tempfile.TemporaryDirectory(prefix="watchroomy-cfd-", dir=str(dest_dir)) as tmp_dir:
        tmp_root = Path(tmp_dir)
        download_path = tmp_root / asset_name
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp, download_path.open("wb") as out_fh:
            digest = hashlib.sha256()
            while chunk := resp.read(256 * 1024):
                digest.update(chunk)
                out_fh.write(chunk)
        if digest.hexdigest() != CLOUDFLARED_SHA256[asset_name]:
            raise RuntimeError(f"Checksum mismatch for {asset_name}")

        staged_bin = tmp_root / exe_name
        if is_tgz:
            extracted = False
            with tarfile.open(download_path, "r:gz") as tf:
                for member in tf.getmembers():
                    if member.isfile() and Path(member.name).name == exe_name:
                        src_fh = tf.extractfile(member)
                        if src_fh is None:
                            continue
                        with src_fh, staged_bin.open("wb") as out_fh:
                            shutil.copyfileobj(src_fh, out_fh, length=256 * 1024)
                        extracted = True
                        break
            if not extracted:
                raise RuntimeError(f"Archive {asset_name} did not contain '{exe_name}'.")
        else:
            os.replace(download_path, staged_bin)

        if not staged_bin.is_file() or staged_bin.stat().st_size == 0:
            raise RuntimeError(f"Downloaded {asset_name} was empty.")

        if plat != "win32":
            staged_bin.chmod(0o755)

        os.replace(staged_bin, dest_path)

    if plat != "win32":
        dest_path.chmod(0o755)
    return dest_path


def ensure_cloudflared(
    source_root: Path | None = None,
    *,
    allow_download: bool = True,
) -> str | None:
    """Return path to cloudflared, downloading the official binary if missing."""
    existing = find_cloudflared(source_root)
    if existing:
        return existing
    if not allow_download:
        return None

    with _DOWNLOAD_LOCK:
        existing = find_cloudflared(source_root)
        if existing:
            return existing

        dest_dir = managed_cloudflared_bin_dir(source_root)
        print("[tunnel] cloudflared not found; downloading official Cloudflare tunnel binary...", flush=True)
        try:
            downloaded = download_cloudflared_binary(dest_dir)
            print(f"[tunnel] Installed cloudflared -> {downloaded}", flush=True)
        except (OSError, RuntimeError, urllib.error.URLError, tarfile.TarError) as exc:
            print(f"[tunnel] Automatic cloudflared download failed: {exc}", file=sys.stderr, flush=True)
            return None

        return find_cloudflared(source_root)
