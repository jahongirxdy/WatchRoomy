# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for WatchRoomy (Windows, macOS, Linux)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

PROJECT_ROOT = Path(SPECPATH).resolve().parent
APP_VERSION = os.environ.get("WATCHROOMY_VERSION", "1.0.0").lstrip("v")

hiddenimports = [
    *collect_submodules("uvicorn"),
    *collect_submodules("websockets"),
    *collect_submodules("anyio"),
    "python_multipart",
    "multipart",
    "app",
    "app.console",
    "app.main",
    "app.media",
    "app.room",
    "app.runtime",
    "app.shortcuts",
    "app.subtitles",
    "app.tunnel_tools",
    "app.updater",
    "app.youtube",
]

try:
    import tkinter  # noqa: F401

    hiddenimports.extend(["tkinter", "tkinter.filedialog"])
except ImportError:
    pass

datas = [
    (str(PROJECT_ROOT / "static"), "static"),
    (str(PROJECT_ROOT / "assets"), "assets"),
    (str(PROJECT_ROOT / "LICENSE"), "licenses/WatchRoomy"),
    (str(PROJECT_ROOT / "packaging" / "licenses"), "licenses"),
]

binaries: list[tuple[str, str]] = []
bundled_bin_dir = PROJECT_ROOT / "build" / "bundled_bin"
for bin_name in ("cloudflared", "cloudflared.exe"):
    candidate = bundled_bin_dir / bin_name
    if os.environ.get("WATCHROOMY_BUNDLE_TUNNEL") != "0" and candidate.is_file():
        binaries.append((str(candidate), "bin"))

media_dir = PROJECT_ROOT / "build" / "ffmpeg"
for tool in ("ffmpeg", "ffprobe"):
    name = tool + (".exe" if sys.platform == "win32" else "")
    binaries.append((str(media_dir / "bin" / name), "bin"))
datas.extend([
    (str(media_dir / "ffmpeg-8.1.4.tar.xz"), "licenses/ffmpeg"),
    (str(media_dir / "ffmpeg-8.1.4" / "COPYING.LGPLv2.1"), "licenses/ffmpeg"),
    (str(PROJECT_ROOT / "packaging" / "build-ffmpeg.sh"), "licenses/ffmpeg"),
])

icon_path: str | None = None
if sys.platform == "win32":
    icon_path = str(PROJECT_ROOT / "assets" / "watchroomy.ico")
elif sys.platform == "darwin":
    icon_path = str(PROJECT_ROOT / "assets" / "watchroomy.icns")

a = Analysis(
    [str(PROJECT_ROOT / "launch.py")],
    pathex=[str(PROJECT_ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="WatchRoomy",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=(sys.platform != "win32"),
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon_path,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="WatchRoomy",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="WatchRoomy.app",
        icon=icon_path,
        bundle_identifier="io.github.watchroomy.app",
        info_plist={
            "CFBundleName": "WatchRoomy",
            "CFBundleDisplayName": "WatchRoomy",
            "CFBundleShortVersionString": APP_VERSION,
            "CFBundleVersion": APP_VERSION,
            "LSMinimumSystemVersion": "11.0",
            "LSUIElement": False,
            "NSHighResolutionCapable": True,
        },
    )
