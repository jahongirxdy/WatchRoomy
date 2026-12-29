"""Cross-platform desktop & app-launcher shortcut installer for WatchRoomy (stdlib only)."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable

from app.runtime import (
    APP_NAME,
    APP_VERSION,
    bundle_root,
    default_cache_dir,
    hidden_subprocess_kwargs,
    is_frozen,
    stream_is_interactive_tty,
)

APP_COMMENT = "Watch local movies together in your browser"
BUNDLE_ID = "io.github.watchroomy.app"


def _xdg_data_home() -> Path:
    raw = os.environ.get("XDG_DATA_HOME", "").strip()
    if raw:
        return Path(raw).expanduser()
    return Path.home() / ".local" / "share"


def _linux_desktop_dir() -> Path | None:
    if shutil.which("xdg-user-dir"):
        try:
            res = subprocess.run(
                ["xdg-user-dir", "DESKTOP"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            if res.returncode == 0:
                candidate = Path(res.stdout.strip()).expanduser()
                if candidate.is_dir():
                    return candidate
        except (OSError, subprocess.SubprocessError):
            pass

    fallback = Path.home() / "Desktop"
    return fallback if fallback.is_dir() else None


def _desktop_exec_escape(path: Path) -> str:
    raw = str(path)
    escaped = (
        raw.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("$", "\\$")
        .replace("`", "\\`")
    )
    return f'"{escaped}"'


def _xml_escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _state_file(root_dir: Path) -> Path:
    if is_frozen():
        return default_cache_dir() / "shortcut_state.json"
    return root_dir / ".watchroomy_cache" / "shortcut_state.json"


def load_shortcut_state(root_dir: Path) -> dict[str, str]:
    path = _state_file(root_dir)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items()}
    except (OSError, ValueError):
        pass
    return {}


def save_shortcut_state(root_dir: Path, status: str) -> None:
    path = _state_file(root_dir)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "status": status,
            "root": str(root_dir.resolve()),
            "platform": sys.platform,
        }
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    except OSError:
        pass


def _expected_linux_shortcuts() -> list[Path]:
    return [_xdg_data_home() / "applications" / "watchroomy.desktop"]


def _expected_macos_shortcuts() -> list[Path]:
    return [Path.home() / "Applications" / f"{APP_NAME}.app"]


def _shortcuts_present(root_dir: Path) -> bool:
    if sys.platform.startswith("linux"):
        return any(p.is_file() for p in _expected_linux_shortcuts())
    if sys.platform == "darwin":
        return any(p.exists() for p in _expected_macos_shortcuts())
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA", "")
        if appdata:
            start_menu = (
                Path(appdata)
                / "Microsoft"
                / "Windows"
                / "Start Menu"
                / "Programs"
                / f"{APP_NAME}.lnk"
            )
            if start_menu.is_file():
                return True
        desktop = Path.home() / "Desktop" / f"{APP_NAME}.lnk"
        return desktop.is_file()
    return False


def _install_linux_shortcuts(root_dir: Path) -> list[Path]:
    root = root_dir.resolve()
    assets_root = bundle_root()
    if is_frozen():
        exec_target = Path(sys.executable).resolve()
    else:
        exec_target = root / "start.sh"
        if exec_target.is_file():
            try:
                exec_target.chmod(exec_target.stat().st_mode | 0o111)
            except OSError:
                pass

    data_home = _xdg_data_home()
    png_src = assets_root / "assets" / "watchroomy.png"
    svg_src = assets_root / "static" / "icon.svg"

    icon_value = ""
    if png_src.is_file():
        png_dst = data_home / "icons" / "hicolor" / "512x512" / "apps" / "watchroomy.png"
        png_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(png_src, png_dst)
        icon_value = str(png_dst)

    if svg_src.is_file():
        svg_dst = data_home / "icons" / "hicolor" / "scalable" / "apps" / "watchroomy.svg"
        svg_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(svg_src, svg_dst)
        if not icon_value:
            icon_value = str(svg_dst)

    desktop_entry = "\n".join(
        [
            "[Desktop Entry]",
            "Version=1.0",
            "Type=Application",
            f"Name={APP_NAME}",
            f"Comment={APP_COMMENT}",
            f"Exec={_desktop_exec_escape(exec_target)}",
            f"Path={root}",
            f"Icon={icon_value}",
            "Terminal=false",
            "Categories=AudioVideo;Video;Player;Network;",
            "StartupNotify=false",
            "",
        ]
    )

    created: list[Path] = []
    apps_dir = data_home / "applications"
    apps_dir.mkdir(parents=True, exist_ok=True)
    app_desktop = apps_dir / "watchroomy.desktop"
    app_desktop.write_text(desktop_entry, encoding="utf-8")
    app_desktop.chmod(0o755)
    created.append(app_desktop)

    desktop_dir = _linux_desktop_dir()
    if desktop_dir is not None:
        desktop_file = desktop_dir / f"{APP_NAME}.desktop"
        desktop_file.write_text(desktop_entry, encoding="utf-8")
        desktop_file.chmod(0o755)
        if shutil.which("gio"):
            subprocess.run(
                ["gio", "set", str(desktop_file), "metadata::trusted", "true"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        created.append(desktop_file)

    if shutil.which("update-desktop-database"):
        subprocess.run(
            ["update-desktop-database", str(apps_dir)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    if shutil.which("gtk-update-icon-cache"):
        subprocess.run(
            ["gtk-update-icon-cache", "-f", "-t", str(data_home / "icons" / "hicolor")],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )

    return created


def _install_macos_shortcuts(root_dir: Path) -> list[Path]:
    if is_frozen():
        exe_path = Path(sys.executable).resolve()
        enclosing_app = next((p for p in exe_path.parents if p.suffix == ".app"), None)
        if enclosing_app is not None:
            apps_dir = Path.home() / "Applications"
            apps_dir.mkdir(parents=True, exist_ok=True)
            target_app = apps_dir / f"{APP_NAME}.app"
            created: list[Path] = []
            if enclosing_app != target_app and not target_app.exists():
                target_app.symlink_to(enclosing_app)
                created.append(target_app)
            else:
                created.append(enclosing_app)
            desktop_dir = Path.home() / "Desktop"
            if desktop_dir.is_dir():
                desktop_link = desktop_dir / f"{APP_NAME}.app"
                if not desktop_link.exists():
                    try:
                        desktop_link.symlink_to(target_app if target_app.exists() else enclosing_app)
                        created.append(desktop_link)
                    except OSError:
                        pass
            return created

    root = root_dir.resolve()
    for script_name in ("start.command", "start.sh"):
        script = root / script_name
        if script.is_file():
            try:
                script.chmod(script.stat().st_mode | 0o111)
            except OSError:
                pass

    apps_dir = Path.home() / "Applications"
    apps_dir.mkdir(parents=True, exist_ok=True)
    app_bundle = apps_dir / f"{APP_NAME}.app"
    contents = app_bundle / "Contents"
    macos_dir = contents / "MacOS"
    resources_dir = contents / "Resources"
    macos_dir.mkdir(parents=True, exist_ok=True)
    resources_dir.mkdir(parents=True, exist_ok=True)

    icns_src = bundle_root() / "assets" / "watchroomy.icns"
    if icns_src.is_file():
        shutil.copy2(icns_src, resources_dir / "watchroomy.icns")

    info_plist = "\n".join(
        [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
            '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">',
            '<plist version="1.0">',
            "<dict>",
            "  <key>CFBundleDevelopmentRegion</key><string>en</string>",
            f"  <key>CFBundleDisplayName</key><string>{_xml_escape(APP_NAME)}</string>",
            f"  <key>CFBundleExecutable</key><string>{_xml_escape(APP_NAME)}</string>",
            "  <key>CFBundleIconFile</key><string>watchroomy.icns</string>",
            f"  <key>CFBundleIdentifier</key><string>{BUNDLE_ID}</string>",
            "  <key>CFBundleInfoDictionaryVersion</key><string>6.0</string>",
            f"  <key>CFBundleName</key><string>{_xml_escape(APP_NAME)}</string>",
            "  <key>CFBundlePackageType</key><string>APPL</string>",
            f"  <key>CFBundleShortVersionString</key><string>{APP_VERSION}</string>",
            "  <key>CFBundleVersion</key><string>1</string>",
            "  <key>LSMinimumSystemVersion</key><string>11.0</string>",
            "  <key>LSUIElement</key><true/>",
            "</dict>",
            "</plist>",
            "",
        ]
    )
    (contents / "Info.plist").write_text(info_plist, encoding="utf-8")

    launcher_script = "\n".join(
        [
            "#!/usr/bin/env bash",
            "set -euo pipefail",
            f"ROOT_DIR={shlex.quote(str(root))}",
            'export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"',
            'cd "$ROOT_DIR"',
            "",
            'PY=""',
            'if [[ -x "$ROOT_DIR/.venv/bin/python" ]]; then',
            '  PY="$ROOT_DIR/.venv/bin/python"',
            "else",
            "  for candidate in python3 /opt/homebrew/bin/python3 /usr/local/bin/python3; do",
            '    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c "import sys, venv" >/dev/null 2>&1; then',
            '      PY="$(command -v "$candidate")"',
            "      break",
            "    fi",
            "  done",
            "fi",
            "",
            'if [[ -n "$PY" ]]; then',
            '  exec "$PY" "$ROOT_DIR/launch.py" "$@"',
            "fi",
            "",
            "osascript -e 'display alert \"WatchRoomy — Python 3 Required\" message \"Python 3 was not found. Install Python 3 (e.g. via python.org or brew install python) and try again.\" as critical' >/dev/null 2>&1 || true",
            "exit 1",
            "",
        ]
    )
    exec_path = macos_dir / APP_NAME
    exec_path.write_text(launcher_script, encoding="utf-8")
    exec_path.chmod(0o755)
    app_bundle.touch()

    created = [app_bundle]
    desktop_dir = Path.home() / "Desktop"
    if desktop_dir.is_dir():
        desktop_link = desktop_dir / f"{APP_NAME}.app"
        try:
            if desktop_link.is_symlink() or desktop_link.is_file():
                desktop_link.unlink()
            if not desktop_link.exists():
                desktop_link.symlink_to(app_bundle)
                created.append(desktop_link)
        except OSError:
            pass

    return created


def _install_windows_shortcuts(root_dir: Path) -> list[Path]:
    root = root_dir.resolve()
    arguments = ""
    if is_frozen():
        target = Path(sys.executable).resolve()
    else:
        venv_pythonw = root / ".venv" / "Scripts" / "pythonw.exe"
        if venv_pythonw.is_file():
            target = venv_pythonw
            arguments = "launch.py"
        else:
            target = root / "start.bat"
    icon_path = bundle_root() / "assets" / "watchroomy.ico"

    ps_script = "\n".join(
        [
            "$ErrorActionPreference = 'Stop'",
            "$ws = New-Object -ComObject WScript.Shell",
            "$desktopDir = [Environment]::GetFolderPath('Desktop')",
            "$programsDir = [Environment]::GetFolderPath('Programs')",
            "$targets = @(",
            "  (Join-Path $desktopDir ($env:WATCHROOMY_NAME + '.lnk')),",
            "  (Join-Path $programsDir ($env:WATCHROOMY_NAME + '.lnk'))",
            ")",
            "foreach ($lnkPath in $targets) {",
            "  $parent = Split-Path -Parent $lnkPath",
            "  if (-not (Test-Path $parent)) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }",
            "  $sc = $ws.CreateShortcut($lnkPath)",
            "  $sc.TargetPath = $env:WATCHROOMY_TARGET",
            "  if ($env:WATCHROOMY_ARGS) { $sc.Arguments = $env:WATCHROOMY_ARGS }",
            "  $sc.WorkingDirectory = $env:WATCHROOMY_WORKDIR",
            "  if (Test-Path $env:WATCHROOMY_ICON) { $sc.IconLocation = ($env:WATCHROOMY_ICON + ',0') }",
            "  $sc.Description = $env:WATCHROOMY_DESC",
            "  $sc.Save()",
            "  Write-Output $lnkPath",
            "}",
        ]
    )

    env = os.environ.copy()
    env["WATCHROOMY_NAME"] = APP_NAME
    env["WATCHROOMY_TARGET"] = str(target)
    env["WATCHROOMY_ARGS"] = arguments
    env["WATCHROOMY_WORKDIR"] = str(root)
    env["WATCHROOMY_ICON"] = str(icon_path)
    env["WATCHROOMY_DESC"] = APP_COMMENT

    res = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", "-"],
        input=ps_script,
        capture_output=True,
        text=True,
        env=env,
        check=True,
        **hidden_subprocess_kwargs(),
    )
    return [Path(line.strip()) for line in res.stdout.splitlines() if line.strip()]


def install_shortcuts(root_dir: Path) -> list[Path]:
    """Install OS-native desktop & app-launcher shortcuts with WatchRoomy's icon."""
    if sys.platform.startswith("linux"):
        return _install_linux_shortcuts(root_dir)
    if sys.platform == "darwin":
        return _install_macos_shortcuts(root_dir)
    if sys.platform == "win32":
        return _install_windows_shortcuts(root_dir)
    raise RuntimeError(f"Unsupported platform for desktop shortcuts: {sys.platform}")


def prompt_yes_no(
    prompt: str = "Create a WatchRoomy shortcut on your Desktop & App Menu? (Y/N): ",
    *,
    input_fn: Callable[[str], str] = input,
) -> bool:
    """Ask the user strictly for Y or N until answered (or return False on EOF/Ctrl+C)."""
    while True:
        try:
            raw = input_fn(prompt)
        except (EOFError, KeyboardInterrupt):
            print()
            return False

        choice = raw.strip().lower()
        if choice in {"y", "yes"}:
            return True
        if choice in {"n", "no"}:
            return False
        print("Please type Y or N.")


def maybe_setup_shortcuts(
    root_dir: Path,
    *,
    force_install: bool = False,
    skip_prompt: bool = False,
    is_interactive: bool | None = None,
    input_fn: Callable[[str], str] = input,
) -> None:
    """Handle explicit --install-shortcut or first-run interactive Y/N shortcut prompt."""
    resolved_root = root_dir.resolve()

    if force_install:
        try:
            created = install_shortcuts(resolved_root)
            save_shortcut_state(resolved_root, "installed")
            print("[shortcut] Installed WatchRoomy shortcut(s):")
            for path in created:
                print(f"  - {path}")
        except Exception as exc:
            print(f"[shortcut] Could not install desktop shortcut: {exc}", file=sys.stderr)
        return

    if skip_prompt:
        return

    if is_interactive is None:
        is_interactive = stream_is_interactive_tty(sys.stdin)
    if not is_interactive:
        return

    state = load_shortcut_state(resolved_root)
    if state.get("root") == str(resolved_root):
        if state.get("status") == "declined":
            return
        if state.get("status") == "installed" and _shortcuts_present(resolved_root):
            return

    if prompt_yes_no(input_fn=input_fn):
        try:
            created = install_shortcuts(resolved_root)
            save_shortcut_state(resolved_root, "installed")
            print("[shortcut] Installed WatchRoomy shortcut(s):")
            for path in created:
                print(f"  - {path}")
        except Exception as exc:
            print(f"[shortcut] Could not install desktop shortcut: {exc}", file=sys.stderr)
    else:
        save_shortcut_state(resolved_root, "declined")
        print("[shortcut] Skipped. Run with --install-shortcut anytime to create it later.")
