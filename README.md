<div align="center">

<img src="assets/watchroomy.png" alt="WatchRoomy icon" width="112" height="112" />

# WatchRoomy

**Watch local movies and YouTube videos together in your browser—with synchronized playback, shared Up Next queue, client-side WebVTT subtitles, and room chat, without re-encoding video pixels.**

[![GitHub Release](https://img.shields.io/github/v/release/jahongirxdy/WatchRoomy?style=flat-square&color=10b981)](https://github.com/jahongirxdy/WatchRoomy/releases/latest)
[![Build & Release](https://img.shields.io/github/actions/workflow/status/jahongirxdy/WatchRoomy/release.yml?style=flat-square&label=build)](https://github.com/jahongirxdy/WatchRoomy/actions/workflows/release.yml)
[![Platforms](https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux-52525b?style=flat-square)](#download--install)
[![License: MIT](https://img.shields.io/badge/license-MIT-3b82f6?style=flat-square)](LICENSE)

[Download Latest Release](https://github.com/jahongirxdy/WatchRoomy/releases/latest) · [Features](#features) · [Quick Start](#quick-start) · [Remote Sharing](#remote-sharing) · [Keyboard Shortcuts](#keyboard-shortcuts) · [Simple Guide (README.txt)](README.txt)

</div>

---

Only the host runs **WatchRoomy**—guests join directly in their browser using your invite link with zero installs required.

## Features

| Capability | How It Works |
| --- | --- |
| **Zero Video Re-encoding** | Streams the selected file over WebRTC or serves it via async HTTP `Range` requests (`206 Partial Content`), or performs an optional lossless video stream-copy remux (`-c:v copy`, stereo AAC audio fallback, `-movflags +faststart`) without altering your source file. |
| **YouTube & Shared Queue** | Paste any YouTube link or search YouTube directly in-app (no API key required) from either the host or guest browser. Includes a shared **Up Next** queue with auto-advance, per-viewer YouTube Quality & CC controls, and `Lock Controls` support (guests can still add to queue while locked). |
| **Client-Side Subtitles** | For local movies, loads `.srt` and `.vtt` via `--sub`, `--extract-subs` (extracts text tracks from MKV/MP4), or drag-and-drop upload (up to 5 MB). Auto-detects UTF-8, CP1251, Windows-1252, and Latin-1, sanitizes cue styling, and supports live `±0.5s` timing offsets. |
| **Authoritative Sync** | 3-ping RTT clock calibration, smooth playback-rate drift nudging (`0.96x` / `1.04x`), automatic hard seeks when drift exceeds 2s, buffering indicators, host control lock, and reconnect recovery. |
| **Token-Gated Security** | Separate `room_token` (`?token=` or `HttpOnly` `SameSite=Lax` cookie across HTTP and WebSocket routes) and `host_token` (kept out of guest invite links). |
| **In-App Update Alerts** | Host-only startup & manual update check against GitHub Releases—notifies you in the top bar when a new version is available with a direct link to download. |

---

## Download & Install

### Option A: Packaged Releases (Recommended)

Grab the latest build from **[GitHub Releases](https://github.com/jahongirxdy/WatchRoomy/releases/latest)**—Python, the application libraries, and cloudflared are bundled. The launcher checks for FFmpeg separately.

| OS | Package | Notes |
| --- | --- | --- |
| **Windows (x64)** | `WatchRoomy-<version>-windows-x64-setup.exe` | Standard installer with Start Menu & Desktop shortcuts + uninstaller *(or use `*-portable.zip` for no-install)*. |
| **macOS (Apple Silicon)** | `WatchRoomy-<version>-macos-arm64.dmg` | Open the `.dmg` and drag `WatchRoomy.app` into **Applications**. |
| **Linux (x86_64)** | `WatchRoomy-<version>-linux-x86_64.tar.gz` | Extract and run `./install.sh` (installs to `~/.local/share/WatchRoomy` + app menu entry + `~/.local/bin/watchroomy`), or run `./WatchRoomy` directly. |

> **Note:** Packaged releases bundle `cloudflared` automatically on Windows, macOS, and Linux for instant remote sharing. On first run, WatchRoomy also checks for `ffmpeg` (and downloads `cloudflared` automatically when running from source if missing).

<details>
<summary><strong>Option B: Run from Source (Windows, macOS, Linux)</strong></summary>

WatchRoomy includes self-bootstrapping launchers (`start.bat`, `start.command`, `start.sh`) powered by `launch.py`. On first run, the launcher creates `.venv`, installs `requirements.txt`, and checks for `ffmpeg`.

- **Windows:** Double-click `start.bat` (or run `start.bat` in Command Prompt / PowerShell)
- **macOS:** Double-click `start.command` (or run `./start.sh` in Terminal)
- **Linux:** Run `bash start.sh` (or `chmod +x start.sh && ./start.sh`)

On first interactive launch from source, WatchRoomy offers (`Y/N`) to create a Desktop & App/Start Menu shortcut with the WatchRoomy icon (`--install-shortcut` / `--no-shortcut-prompt`).

**Manual package prerequisites (if auto-install is unavailable):**
- **Windows (WinGet):** `winget install Python.Python.3.12 Gyan.FFmpeg Cloudflare.cloudflared`
- **macOS (Homebrew):** `brew install python ffmpeg cloudflared`
- **Arch / EndeavourOS:** `sudo pacman -S --needed python ffmpeg cloudflared`
- **Ubuntu / Debian:** `sudo apt install -y python3 python3-venv python3-tk ffmpeg`

</details>

---

## Quick Start

1. Launch **WatchRoomy** (from your Start Menu / Applications / desktop shortcut, or `./start.sh`).
2. WatchRoomy starts the local server and opens your **Host URL** in your default browser.
3. Click **Add Movie** (opens your OS native file picker, or **Browse Folder** to pick in-browser) and select a local video file.
   - If the container or audio needs browser compatibility (e.g., MKV or AC-3/DTS 5.1 audio), WatchRoomy extracts embedded text subtitles and runs a lossless video stream-copy remux automatically.
4. Click **Invite**. Once WatchRoomy can reach the room through its public address, share the copied guest link with your friends. Keep the host running while they watch.

### CLI Examples

*(Use `WatchRoomy` for packaged installs, or `./start.sh` / `start.bat` from source.)*

```bash
# Pre-load a movie without auto-opening a browser tab
./start.sh --movie ~/Videos/movie.mp4 --no-open

# Attach external subtitles (.srt / .vtt, repeatable; never auto-loaded from disk)
./start.sh --movie ~/Videos/movie.mp4 --sub ~/Videos/movie.en.srt --sub ~/Videos/movie.es.srt

# MKV with lossless stream-copy remux, specific audio track (0-based), and embedded text subtitles
./start.sh --movie ~/Videos/movie.mkv --remux --audio-track 1 --extract-subs

# Start with playback controls locked to the host
./start.sh --movie ~/Videos/movie.mp4 --host-locked
```

---

## Remote Sharing

### Direct movie sharing

Keep the host room tab open while guests watch. On HTTPS invitation links and localhost, each guest first tries a WebRTC data channel to the host browser. The player requests byte ranges as it plays or seeks. The host reads those ranges from the selected local stream, preserving its video quality. Each guest uses a separate connection and consumes host upload bandwidth.

The tunnel still carries invitations, signaling, chat, subtitles and playback controls. WebRTC uses Google’s public STUN service for connection discovery. If the host tab is unavailable, the browser lacks support, or the network blocks the direct connection, playback uses the existing HTTP stream over the invitation link. Open **Status** to see the active transport. To test on one computer, open the guest link in a private window so the guest has separate room cookies.

### Option 1: Cloudflare Quick Tunnel (Auto-Enabled by Default)

WatchRoomy automatically bundles (in packaged builds) or downloads (when running from source) `cloudflared` and starts a Cloudflare Quick Tunnel on launch on Windows, macOS, and Linux (use `--no-tunnel` to disable it):

```bash
./start.sh --movie ~/Videos/movie.mp4 --tunnel
```

Launches `cloudflared tunnel --url http://127.0.0.1:8000`, prints a shareable `https://*.trycloudflare.com/?token=...` **Guest URL**, and stops both processes cleanly on `Ctrl+C`.

For fast direct **same-Wi-Fi (LAN)** streaming without a tunnel, pass `--host 0.0.0.0 --no-tunnel` and copy the **Same Wi-Fi (LAN) Guest URL** from **Console** (or terminal).

### Option 2: Tailscale Funnel

Keep WatchRoomy bound locally and expose it over HTTPS via Tailscale:

```bash
./start.sh --movie ~/Videos/movie.mp4 --port 8000
# In another terminal:
tailscale funnel 8000
```

Append `/?token=<room_token>` (or `&host=<host_token>` for yourself) to your `https://<machine>.<tailnet>.ts.net` URL.

---

## In-App Diagnostics & Updates

- **Status Check:** Click **Status** in the top bar (or open the media pill) to view live WebSocket RTT, buffer ahead, stream bitrate, browser codec decode support (`canPlayType`), and one-click **Reload Video Stream** / **Stream-Copy Remux to MP4**.
- **Autoplay Prompt:** If a browser blocks unmuted autoplay on join, an inline prompt offers one-click **Start Synced Playback** or **Start Muted**.
- **Update Alerts:** WatchRoomy checks [GitHub Releases](https://github.com/jahongirxdy/WatchRoomy/releases/latest) in the background for the host and displays an **Update** badge in the top bar (plus a **Check for Updates** button in **Status**) when a newer version is published.

---

## Keyboard Shortcuts

| Key | Action |
| --- | --- |
| `Space` | Play / Pause |
| `←` / `→` | Seek `-5s` / `+5s` |
| `M` | Mute / Unmute |
| `F` | Toggle Fullscreen *(keeps subtitles and chat sidebar accessible)* |
| `C` | Toggle Chat Sidebar |

---

## Honest Limitations

- **HEVC / H.265 / AV1 Decode Support:** Because WatchRoomy never re-encodes video frames, HEVC/AV1 playback depends on each viewer's browser and OS hardware decode support (H.264 in MP4 with stereo AAC remains the most universally compatible format).
- **Home Upload Bandwidth:** Your upload speed must exceed the movie's bitrate per remote viewer (high-bitrate files and remuxes require faster sustained upload speed).
- **Cloudflare Quick Tunnels:** `trycloudflare.com` tunnels are meant for quick sharing/testing and may throttle or reset during sustained high-bitrate streaming—prefer LAN, WireGuard/Tailscale, or a dedicated reverse proxy for large high-bitrate files.
- **Bitmap Subtitles (PGS / VobSub):** Image-based Blu-ray/DVD subtitle tracks cannot be converted to WebVTT without OCR or burning frames, so `--extract-subs` skips them with a warning; load an external `.srt` or `.vtt` file instead.

---

## Building & Publishing Releases

Build a release package locally for your current OS:

```bash
python -m pip install -r packaging/requirements-build.txt
python packaging/build.py --version 1.1.0
```

Use **Actions → Build and Release WatchRoomy → Run workflow** to test all three platforms before tagging. Download each job’s artifacts and try installation, playback, and shutdown on a clean machine. Tagged releases also include a SHA-256 checksum file.

Artifacts are written to `dist/release/`. Pushing a `v*` tag triggers [the GitHub Actions release workflow](.github/workflows/release.yml) to build Windows, macOS, and Linux packages and publish them to **GitHub Releases**:

```bash
git tag v1.1.0
git push origin v1.1.0
```

<div align="center">
  <sub>Licensed under the <a href="LICENSE">MIT License</a>.</sub>
</div>
