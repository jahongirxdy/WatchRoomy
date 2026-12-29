# WatchRoomy

A self-hosted, single-room movie watch-together web application for **Windows, macOS, and Linux**. Watch local 1080p and 4K files in a browser with synchronized playback, client-side WebVTT subtitles, and room chat—**without re-encoding video pixels or burning subtitles into frames**. Only the host runs WatchRoomy; guests join straight from their browser.

> Looking for a simple, non-technical step-by-step guide? See [README.txt](README.txt).

## Features

- **Zero video re-encoding:** Serves your local file directly via async HTTP `Range` requests (`206 Partial Content`), or performs an optional lossless video stream-copy remux (`-c:v copy`, audio copy or stereo AAC fallback, `-movflags +faststart`) into `.watchroomy_cache/` without touching the original file.
- **Client-side subtitles:** Loads `.srt` and `.vtt` files via `--sub`, `--extract-subs` (extracts text tracks from MKV/MP4 while skipping bitmap PGS/VobSub), or drag-and-drop upload (up to 5 MB). Auto-detects UTF-8, CP1251, Windows-1252, and Latin-1, sanitizes cue styling, and supports live +/-0.5s timing offsets.
- **Authoritative WebSocket sync:** Clock offset calibration via 3-ping RTT sampling, soft playback-rate drift nudging (`0.96x` / `1.04x`), hard seeks when drift exceeds 2s, buffering indicators, host control lock, and reconnect recovery.
- **Token-gated security:** Separate `room_token` (required via `?token=` or `HttpOnly` `SameSite=Lax` cookie across all HTTP and WebSocket routes) and `host_token` (printed only in the host terminal URL; stripped from invite links).

---

## Installation & Auto-Setup (Windows, macOS, Linux)

### Option A: Packaged Releases (Recommended for End Users)

Download the latest release from **GitHub Releases**:
- **Windows:** Run `WatchRoomy-<version>-windows-x64-setup.exe` (installs to your Programs folder with Start Menu & Desktop shortcuts + uninstaller), or extract `WatchRoomy-<version>-windows-x64-portable.zip`.
- **macOS:** Open `WatchRoomy-<version>-macos-arm64.dmg` and drag `WatchRoomy.app` into **Applications**.
- **Linux:** Extract `WatchRoomy-<version>-linux-x86_64.tar.gz` and run `./install.sh` (installs to `~/.local/share/WatchRoomy` with an app menu shortcut and `~/.local/bin/watchroomy`), or run `./WatchRoomy` directly.

> Note: Packaged builds bundle Python and all Python dependencies, and automatically attempt to install `ffmpeg` (via `winget`, `brew`, `pacman`, `apt`, `dnf`, or `zypper`) on first run if needed.

### Option B: Run from Source

WatchRoomy includes self-bootstrapping launchers for every platform (`start.bat`, `start.command`, `start.sh`) powered by `launch.py`. On first run, the launcher automatically sets up `.venv`, installs Python dependencies from `requirements.txt`, and attempts to install `ffmpeg` (and `cloudflared` when `--tunnel` is used) via your OS package manager (`winget`, `brew`, `pacman`, `apt`, `dnf`, or `zypper`).

- **Windows:** Double-click `start.bat` (or run `start.bat` in Command Prompt / PowerShell)
- **macOS:** Double-click `start.command` (or run `./start.sh` in Terminal)
- **Linux:** Run `bash start.sh` (or `chmod +x start.sh && ./start.sh`)

On your first interactive launch, WatchRoomy asks (`Y/N`) whether to create a **Desktop & App Menu / Start Menu shortcut** with the WatchRoomy icon so you can launch it from your desktop or search for **WatchRoomy** anytime afterward. You can also run with `--install-shortcut` later (or `--no-shortcut-prompt` to skip the prompt).

Manual package install (if auto-install is unavailable on your system):
- **Arch / EndeavourOS:** `sudo pacman -S --needed python ffmpeg cloudflared`
- **Ubuntu / Debian:** `sudo apt install -y python3 python3-venv python3-tk ffmpeg`
- **macOS (Homebrew):** `brew install python ffmpeg cloudflared`
- **Windows (WinGet):** `winget install Python.Python.3.12 Gyan.FFmpeg Cloudflare.cloudflared`

---

## Usage & Launch Commands

### Quick Start (Recommended)

- **Windows:** double-click `start.bat`
- **macOS:** double-click `start.command`
- **Linux:** `./start.sh`

The launcher boots the server immediately and automatically opens a new tab in your **default web browser** (`xdg-open` / `open` / `webbrowser`) to your **Host URL**. Click **Add Movie** in the browser (opens your native file picker, or click **Browse Folder** to pick in-browser) and select any local movie file. WatchRoomy inspects the file, extracts embedded text subtitles, and automatically runs a lossless video stream-copy remux if the container or audio needs browser compatibility. External `.srt`/`.vtt` files are never auto-loaded from disk—add them manually via `--sub`, the **CC** menu, or drag-and-drop.

Pass `--no-open` to skip opening a browser tab, or `--movie /path/to/file` to pre-load a file from the terminal:

```bash
./start.sh --movie ~/Videos/movie.mp4
```

Share the printed **Guest URL** or click **Invite** in the top bar.

### With External Subtitles (`.srt` / `.vtt`, repeatable)

```bash
./start.sh --movie ~/Videos/movie.mp4 --sub ~/Videos/movie.en.srt --sub ~/Videos/movie.es.srt
```

### MKV with Stream-Copy Remux, Multi-Audio Track Selection & Embedded Subtitles

If your file is an MKV or uses AC-3/DTS/5.1 audio, use `--remux` (copies video untouched, converts incompatible/surround audio to stereo AAC 192k, and writes `.watchroomy_cache/<hash>.mp4` with `+faststart`) and `--extract-subs`:

```bash
./start.sh --movie ~/Videos/movie.mkv --remux --extract-subs
```

For multi-audio files where track `0` is commentary or the wrong language, pass `--audio-track <index>` (0-based) or switch tracks from the Host's top-bar media popover:

```bash
./start.sh --movie ~/Videos/movie.mkv --remux --audio-track 1 --extract-subs
```

### In-App System Status Check & Recovery

Click **Status** in the top bar (or open the top-bar media pill) to inspect live WebSocket RTT, buffer ahead, movie bitrate, browser codec decode support (`canPlayType`), and one-click **Reload Video Stream** / **Stream-Copy Remux to MP4**. If a browser blocks unmuted autoplay on join, an inline prompt offers one-click **Start Synced Playback** or **Start Muted**.

### Host-Locked Controls on Startup

Prevent guests from pausing/seeking unless you unlock controls in the UI:

```bash
./start.sh --movie ~/Videos/movie.mp4 --host-locked
```

### Share Remotely via Cloudflare Quick Tunnel

```bash
./start.sh --movie ~/Videos/movie.mp4 --tunnel
```

`start.sh` launches `cloudflared tunnel --url http://127.0.0.1:8000`, prints the shareable `https://*.trycloudflare.com/?token=...` guest URL, and terminates both processes cleanly on `Ctrl+C`.

### Alternative: Tailscale Funnel

If you use Tailscale, you can keep WatchRoomy bound to `127.0.0.1:8000` and expose it over HTTPS with Tailscale Funnel:

```bash
./start.sh --movie ~/Videos/movie.mp4 --port 8000
# In another terminal:
tailscale funnel 8000
```

Append `/?token=<room_token>` (or `&host=<host_token>` for yourself) to your `https://<machine>.<tailnet>.ts.net` URL.

---

## Honest Limitations

- **4K HEVC / H.265 / AV1 decode support:** Because WatchRoomy never re-encodes video frames, playback of HEVC or AV1 depends entirely on your guest's browser and OS hardware/codec support (e.g., Chrome/Edge/Safari on modern GPUs vs. Firefox on Linux without HEVC support). H.264 in MP4 with stereo AAC remains the most universally compatible format.
- **Upload bandwidth:** Your home internet upload speed must exceed the movie's total bitrate (e.g., a 20 Mbps 1080p remux or 50+ Mbps 4K file requires faster sustained upload per remote viewer).
- **Cloudflare Quick Tunnels:** `trycloudflare.com` quick tunnels are intended for dev/testing and may throttle, reset, or time out during sustained high-bitrate bulk video streaming. For reliable remote viewing of high-bitrate files, prefer a direct LAN, WireGuard/Tailscale mesh, or a dedicated reverse proxy.
- **Bitmap subtitles (PGS / VobSub):** Embedded image-based Blu-ray/DVD subtitles cannot be rendered as client-side WebVTT without OCR or burning into video frames, so `--extract-subs` skips them with a warning. Load an external `.srt`/`.vtt` instead.

---

## Keyboard Shortcuts

- `Space` — Play / Pause
- `←` / `→` — Seek -5s / +5s
- `M` — Mute / Unmute
- `F` — Fullscreen (keeps subtitles and chat sidebar accessible)
- `C` — Toggle chat sidebar

---

## Building & Publishing Releases

To build a release package locally for your current OS:

```bash
pip install pyinstaller
python packaging/build.py --version 1.0.0
```

Outputs are written to `dist/release/`.

To publish cross-platform packages (Windows installer + portable zip, macOS `.dmg`, and Linux `.tar.gz`) automatically via GitHub Actions:

```bash
git tag v1.0.0
git push origin v1.0.0
```
