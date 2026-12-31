"""Cross-platform release packager for WatchRoomy (Windows, macOS, Linux)."""

from __future__ import annotations

import argparse
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.tunnel_tools import cloudflared_executable_name, download_cloudflared_binary

DIST_DIR = PROJECT_ROOT / "dist"
RELEASE_DIR = DIST_DIR / "release"
BUNDLED_BIN_DIR = PROJECT_ROOT / "build" / "bundled_bin"
SPEC_FILE = PROJECT_ROOT / "packaging" / "watchroomy.spec"
ISS_FILE = PROJECT_ROOT / "packaging" / "windows" / "watchroomy.iss"


def _normalize_arch() -> str:
    machine = platform.machine().lower()
    if machine in {"x86_64", "amd64"}:
        return "x64" if sys.platform == "win32" else "x86_64"
    if machine in {"arm64", "aarch64"}:
        return "arm64"
    return machine


def _read_default_version() -> str:
    runtime_py = PROJECT_ROOT / "app" / "runtime.py"
    match = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', runtime_py.read_text(encoding="utf-8"), re.M)
    return match.group(1) if match else "1.0.0"


def _prepare_bundled_cloudflared() -> Path:
    exe_name = cloudflared_executable_name()
    BUNDLED_BIN_DIR.mkdir(parents=True, exist_ok=True)
    for item in BUNDLED_BIN_DIR.iterdir():
        if item.name != exe_name:
            if item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
            else:
                item.unlink(missing_ok=True)
    target = BUNDLED_BIN_DIR / exe_name
    print(f"[build] Downloading and verifying pinned {exe_name} for bundling...", flush=True)
    download_cloudflared_binary(BUNDLED_BIN_DIR)
    if sys.platform != "win32":
        target.chmod(0o755)
    print(f"[build] Bundling {exe_name} from {target}", flush=True)
    return target


def _verify_bundled_cloudflared_in_dist() -> None:
    exe_name = cloudflared_executable_name()
    search_root = (DIST_DIR / "WatchRoomy.app") if sys.platform == "darwin" else (DIST_DIR / "WatchRoomy")
    matches = [p for p in search_root.rglob(exe_name) if p.is_file()]
    if not matches:
        raise RuntimeError(f"Expected bundled '{exe_name}' inside {search_root}, but none was found.")
    if sys.platform != "win32":
        for match in matches:
            match.chmod(0o755)
    print(f"[build] Verified bundled {exe_name} at {matches[0]}", flush=True)


def _find_iscc() -> str | None:
    on_path = shutil.which("iscc") or shutil.which("ISCC")
    if on_path:
        return on_path
    candidates = [
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Inno Setup 6" / "ISCC.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Inno Setup 6" / "ISCC.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def _run(cmd: list[str], *, env: dict[str, str] | None = None) -> None:
    print(f"[build] Running: {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, cwd=str(PROJECT_ROOT), env=env, check=True)


def _smoke_test_binary(exe_path: Path, expected_version: str) -> None:
    print(f"[verify] Smoke-testing {exe_path} ...", flush=True)
    ver = subprocess.run([str(exe_path), "--version"], capture_output=True, text=True, check=True)
    output = (ver.stdout + ver.stderr).strip()
    print(f"[verify] --version -> {output or '<windowed-exe>'}")
    if sys.platform != "win32" or output:
        if expected_version not in output:
            raise RuntimeError(f"Expected version '{expected_version}' in --version output, got: {output!r}")

    help_res = subprocess.run([str(exe_path), "--help"], capture_output=True, text=True, check=True)
    if sys.platform != "win32" or help_res.stdout.strip():
        if "--movie" not in help_res.stdout:
            raise RuntimeError("Unexpected --help output from packaged binary.")
    print("[verify] --help OK")


def _package_windows(version: str, arch: str, skip_installer: bool) -> list[Path]:
    app_dir = DIST_DIR / "WatchRoomy"
    exe_path = app_dir / "WatchRoomy.exe"
    _smoke_test_binary(exe_path, version)

    artifacts: list[Path] = []
    portable_zip = RELEASE_DIR / f"WatchRoomy-{version}-windows-{arch}-portable.zip"
    print(f"[pack] Creating {portable_zip} ...")
    with zipfile.ZipFile(portable_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file_path in sorted(app_dir.rglob("*")):
            if file_path.is_file():
                zf.write(file_path, arcname=Path("WatchRoomy") / file_path.relative_to(app_dir))
        for extra in ("README.txt", "LICENSE"):
            extra_path = PROJECT_ROOT / extra
            if extra_path.is_file():
                zf.write(extra_path, arcname=Path("WatchRoomy") / extra)
    artifacts.append(portable_zip)

    if not skip_installer:
        iscc = _find_iscc()
        if not iscc:
            raise RuntimeError("Inno Setup (ISCC.exe) not found. Install Inno Setup 6 or pass --skip-installer.")
        _run([iscc, f"/DAppVersion={version}", str(ISS_FILE)])
        setup_exe = RELEASE_DIR / f"WatchRoomy-{version}-windows-x64-setup.exe"
        if not setup_exe.is_file():
            raise RuntimeError(f"Expected installer not found at {setup_exe}")
        artifacts.append(setup_exe)

    return artifacts


def _package_macos(version: str, arch: str) -> list[Path]:
    app_bundle = DIST_DIR / "WatchRoomy.app"
    if not app_bundle.is_dir():
        raise RuntimeError(f"Expected macOS bundle at {app_bundle}")

    main_exec = app_bundle / "Contents" / "MacOS" / "WatchRoomy"
    if not main_exec.is_file():
        raise RuntimeError(f"Expected macOS executable at {main_exec}")
    main_exec.chmod(0o755)
    _smoke_test_binary(main_exec, version)

    _run(["codesign", "--force", "--deep", "--sign", "-", str(app_bundle)])

    dmg_path = RELEASE_DIR / f"WatchRoomy-{version}-macos-{arch}.dmg"
    with tempfile.TemporaryDirectory(prefix="watchroomy-dmg-") as tmp_dir:
        staging = Path(tmp_dir) / "staging"
        staging.mkdir(parents=True, exist_ok=True)
        shutil.copytree(app_bundle, staging / "WatchRoomy.app", symlinks=True)
        (staging / "Applications").symlink_to("/Applications")
        for extra in ("README.txt", "LICENSE"):
            src = PROJECT_ROOT / extra
            if src.is_file():
                shutil.copy2(src, staging / extra)

        if dmg_path.exists():
            dmg_path.unlink()
        _run(
            [
                "hdiutil",
                "create",
                "-volname",
                "WatchRoomy",
                "-srcfolder",
                str(staging),
                "-ov",
                "-format",
                "UDZO",
                str(dmg_path),
            ]
        )

    return [dmg_path]


def _package_linux(version: str, arch: str) -> list[Path]:
    app_dir = DIST_DIR / "WatchRoomy"
    exe_path = app_dir / "WatchRoomy"
    _smoke_test_binary(exe_path, version)

    linux_pkg_dir = PROJECT_ROOT / "packaging" / "linux"
    tar_path = RELEASE_DIR / f"WatchRoomy-{version}-linux-{arch}.tar.gz"
    print(f"[pack] Creating {tar_path} ...")
    with tempfile.TemporaryDirectory(prefix="watchroomy-linux-") as tmp_dir:
        staging = Path(tmp_dir) / f"WatchRoomy-{version}-linux-{arch}"
        shutil.copytree(app_dir, staging, symlinks=True)
        for script_name in ("install.sh", "uninstall.sh"):
            src = linux_pkg_dir / script_name
            dst = staging / script_name
            shutil.copy2(src, dst)
            dst.chmod(0o755)
        for extra in ("README.txt", "LICENSE"):
            src = PROJECT_ROOT / extra
            if src.is_file():
                shutil.copy2(src, staging / extra)

        with tarfile.open(tar_path, "w:gz") as tf:
            tf.add(staging, arcname=staging.name)

    return [tar_path]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build and package WatchRoomy release artifacts.")
    parser.add_argument(
        "--version",
        type=str,
        default=os.environ.get("WATCHROOMY_VERSION", "") or _read_default_version(),
        help="Release version (e.g. 1.1.0 or v1.1.0)",
    )
    parser.add_argument("--skip-installer", action="store_true", help="Skip Inno Setup installer on Windows")
    parser.add_argument(
        "--skip-cloudflared-bundle",
        action="store_true",
        help="Do not download/bundle cloudflared into the packaged build",
    )
    args = parser.parse_args(argv)

    version = args.version.strip().removeprefix("v")
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        parser.error("Expected a release version such as 1.1.0")
    arch = _normalize_arch()

    runtime_py = PROJECT_ROOT / "app" / "runtime.py"
    original_runtime = runtime_py.read_text(encoding="utf-8")
    updated_runtime = re.sub(
        r'^(APP_VERSION\s*=\s*)"[^"]+"',
        rf'\1"{version}"',
        original_runtime,
        flags=re.M,
    )
    ci_repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if ci_repo and "/" in ci_repo:
        updated_runtime = re.sub(
            r'^(GITHUB_REPO\s*=\s*)"[^"]+"',
            rf'\1"{ci_repo}"',
            updated_runtime,
            flags=re.M,
        )

    RELEASE_DIR.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["WATCHROOMY_VERSION"] = version
    env["WATCHROOMY_BUNDLE_TUNNEL"] = "0" if args.skip_cloudflared_bundle else "1"

    try:
        if updated_runtime != original_runtime:
            runtime_py.write_text(updated_runtime, encoding="utf-8")

        bash = shutil.which("bash")
        if sys.platform == "win32":
            bash = str(Path(os.environ.get("MSYS2_ROOT", r"C:\msys64")) / "usr/bin/bash.exe")
            env["MSYSTEM"] = "UCRT64"
            env["CHERE_INVOKING"] = "1"
        if not bash:
            raise RuntimeError("Building bundled FFmpeg requires Bash, make and a C compiler.")
        _run([bash, "-l", "packaging/build-ffmpeg.sh"], env=env)

        if not args.skip_cloudflared_bundle:
            _prepare_bundled_cloudflared()

        _run(
            [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", str(SPEC_FILE)],
            env=env,
        )

        if not args.skip_cloudflared_bundle:
            _verify_bundled_cloudflared_in_dist()

        if sys.platform == "win32":
            artifacts = _package_windows(version, arch, skip_installer=args.skip_installer)
        elif sys.platform == "darwin":
            artifacts = _package_macos(version, arch)
        else:
            artifacts = _package_linux(version, arch)
    finally:
        if runtime_py.read_text(encoding="utf-8") != original_runtime:
            runtime_py.write_text(original_runtime, encoding="utf-8")

    print("\n[build] Built release artifact(s):")
    for artifact in artifacts:
        size_mb = artifact.stat().st_size / (1024 * 1024)
        print(f"  - {artifact} ({size_mb:.1f} MiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
