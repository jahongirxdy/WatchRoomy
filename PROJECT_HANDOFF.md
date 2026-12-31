# WatchRoomy — Project Overview, Architecture & Current Struggles (Handoff Document)

> **Purpose of this file:** Complete technical & product summary of **WatchRoomy** (`https://github.com/jahongirxdy/WatchRoomy`) for handing off to another AI/engineer, including what the project does, how every part is built, and the exact blocking problems encountered with remote sharing over the internet.

---

## 1. What the Project Is

**WatchRoomy** is a cross-platform (Windows, macOS, Linux) desktop/browser watch-party application for watching **local movie files** and **YouTube videos** together in real time.

- **Core Goal / Intent:** One host runs WatchRoomy on their computer (with a local movie file or YouTube queue). Friends **far away from each other (on different Wi-Fi networks / mobile data)** open an invite link in any web browser—with **zero software installation** on the guest side and **without uploading the movie file to any third-party cloud server**.
- **Current Version:** `v1.0.0` (GitHub repo `jahongirxdy/WatchRoomy`, single tag/release `v1.0.0` at commit `cb94d2a`).

---

## 2. Tech Stack & Repository Structure

- **Backend:** Python 3.12+ (packaged with Python 3.14 locally / 3.12 in CI), FastAPI (`>=0.115.0`), Uvicorn (`>=0.30.0`), `python-multipart`, `websockets` (`requirements.txt`), plus `ffmpeg` / `ffprobe` and `cloudflared`.
- **Frontend:** Vanilla HTML/CSS/ES Modules (`static/index.html`, `static/app.js`, `static/subs.js`, `static/icons.js`, `static/styles.css`) — zero Node build step.
- **Packaging & CI:** PyInstaller (`packaging/watchroomy.spec`), Inno Setup on Windows (`packaging/windows/watchroomy.iss`), `.dmg` on macOS, `.tar.gz` + `install.sh` on Linux, automated in `.github/workflows/release.yml` via `packaging/build.py` and verified by `packaging/verify_release.py`.

### Module Map
| Path | Responsibility |
| --- | --- |
| `launch.py` | Cross-platform entrypoint (both source & frozen builds): creates `.venv` in source mode, installs `ffmpeg` (via `winget`/`brew`/`pacman`/`apt`/`dnf`/`zypper`), ensures `cloudflared`, manages single-instance JSON lockfiles, launches `app.main`, and opens the host browser URL. |
| `app/main.py` | FastAPI server: cookie/query token auth (`room_token` & `host_token`), HTTP `Range` streaming (`/api/video`), YouTube endpoints, host file browser/native picker, stream-copy remux endpoint, console logs, tunnel start/stop APIs, GitHub update check, idle auto-shutdown, and WebSocket `/ws` endpoint. |
| `app/room.py` | Server-authoritative room state (`RoomManager`): playback state, 3-second sync pulse (`SYNC_PULSE_INTERVAL_SEC`), 20-second keepalive, client RTT/drift calibration, shared Up Next queue (max 50), chat history (max 200), host control lock (`host_locked`), and buffering indicators. |
| `app/media.py` | `ffprobe` inspection, lossless video stream-copy remux to MP4 (`-c:v copy` + stereo AAC + `-movflags +faststart`), embedded subtitle extraction, and async HTTP `Range` (`206 Partial Content`, `512 KiB` chunks) streaming without altering source files. |
| `app/subtitles.py` | `.srt` / `.vtt` parsing, encoding auto-detection (`utf-8-sig`, `utf-8`, `cp1251`, `cp1252`, `latin-1`), ASS override stripping, HTML tag sanitization, and WebVTT serving (`/api/subtitles/{id}.vtt`, max 5 MB). |
| `app/youtube.py` | Keyless YouTube URL/ID parsing, oEmbed metadata lookup, and HTML search (`ytInitialData` scraping) with rate limiting in `app/main.py`. |
| `app/console.py` | `ConsoleBuffer` (`stdout`/`stderr` ring buffer for in-app Host Console) and `TunnelManager` (spawns/monitors/stops `cloudflared tunnel --url http://127.0.0.1:<port>`). |
| `app/tunnel_tools.py` | Cross-platform `cloudflared` discovery + official GitHub Release binary downloader (`cloudflare/cloudflared/releases/latest/download/...`) for Windows, macOS, and Linux (stdlib-only). |
| `app/runtime.py` | `APP_VERSION` (`"1.0.0"`), frozen bundle path helpers (`bundle_root()`, `exec_root()`), per-OS cache dir (`default_cache_dir()`), and Windows `CREATE_NO_WINDOW` / `NUL` TTY checks. |
| `app/shortcuts.py` | Creates Desktop & Start Menu / `.app` / `.desktop` shortcuts on source launches or Linux `install.sh`. |
| `app/updater.py` | Non-blocking GitHub Releases latest-version check (`https://api.github.com/repos/jahongirxdy/WatchRoomy/releases/latest`). |
| `static/*` | Single-page watch-room UI: join gate, HTML5 `<video>` + YouTube IFrame player, custom controls, client-side WebVTT overlay with `±0.5s` offset, Up Next queue, chat sidebar, Host Console & Sharing modal, and **Invite** button. |

---

## 3. Security & URL Model

- Two separate secrets generated per session in `launch.py`:
  - `room_token` (`?token=...` or `HttpOnly; SameSite=Lax` cookie `watchroomy_token`): required for all HTTP & WebSocket requests.
  - `host_token` (`?host=...` or `HttpOnly` cookie `watchroomy_host`): grants host privileges (movie picking, remuxing, lock controls, server console/tunnel control, shutdown).
- `static/app.js` strips `&host=` from `window.location` immediately on load via `window.history.replaceState` so the host doesn't accidentally leak host privileges if they look at or copy the address bar.
- By default, the server binds to `127.0.0.1:8000` (localhost only), and exposes itself externally via a tunnel (currently Cloudflare Quick Tunnel).

---

## 4. What We Fixed So Far (Up to `v1.0.0`)

1. **Initially on Windows (`v1.1.2`):**
   - `cloudflared` was not bundled in releases and not auto-installed unless `--tunnel` was manually passed on CLI.
   - Because `launch.py` bound to `127.0.0.1:8000` and `cloudflared` was missing, users either copied `http://127.0.0.1:8000/?token=...` from the browser address bar or failed to start a public tunnel.
2. **Fixes implemented in `v1.0.0`:**
   - Created `app/tunnel_tools.py` to auto-download official `cloudflared` binaries across Windows (`amd64`/`386`), macOS (`arm64`/`amd64`), and Linux (`amd64`/`arm64`/`armhf`/`arm`/`386`).
   - Updated `packaging/build.py`, `packaging/watchroomy.spec`, and `.github/workflows/release.yml` to **bundle `cloudflared` directly inside all 4 release artifacts**:
     - `WatchRoomy-1.0.0-windows-x64-setup.exe`
     - `WatchRoomy-1.0.0-windows-x64-portable.zip`
     - `WatchRoomy-1.0.0-macos-arm64.dmg`
     - `WatchRoomy-1.0.0-linux-x86_64.tar.gz`
   - Enabled auto-tunnel by default (`auto_tunnel = not args.no_tunnel`), updated `TunnelManager` to auto-download `cloudflared` in the background if missing, and ensured `Invite` never copies `127.0.0.1`.
   - Reset GitHub releases and tags so only `v1.0.0` exists.

---

## 5. What We Are Struggling With Right Now (The Core Blocker)

After testing the Windows `v1.0.0` build, the **Invite** button now successfully copies a public Cloudflare Quick Tunnel URL like:
`https://example-room.trycloudflare.com/?token=<room-token>`

**HOWEVER, when opening that URL, the browser fails with "address not found" (`NXDOMAIN`) — AND the URL itself looks suspicious/ugly to normal users.**

### Verified Root Causes Observed Live

1. **Cloudflare Quick Tunnel (`trycloudflare.com`) DNS Propagation Outage / Delay (`NXDOMAIN`):**
   - We reproduced this live on the local machine while running `cloudflared`:
     - `cloudflared` connected to Cloudflare's edge and logged `INF Registered tunnel connection` at `+6.5s`, and `TunnelManager` immediately marked the tunnel `"Live"`.
     - Querying Cloudflare's own authoritative nameserver (`dig @kevin.ns.cloudflare.com <subdomain>.trycloudflare.com`) and `https://cloudflare-dns.com/dns-query` returned **Status 3 (`NXDOMAIN`)** even **31–40+ seconds** after `cloudflared` registered!
   - This matches an open upstream Cloudflare bug: **`cloudflare/cloudflared#1835`** (*"Quick Tunnel registers successfully, but authoritative DNS returns NXDOMAIN for the assigned hostname"*). Cloudflare acknowledged in that issue that `trycloudflare.com` quick tunnels are experiencing severe DNS provisioning delays (ranging from ~25 seconds to 2–14+ minutes during peak load) as well as occasional HTTP `429` limits, and stated: *"If you have your own domain, please use a named tunnel instead."*
   - **Negative DNS Caching Effect:** Because `TunnelManager` marks the URL as `"Live"` immediately upon `Registered tunnel connection` (or after a 3-second timer in `app/console.py`), the host copies and opens the link *before* DNS is published. Their browser/OS/ISP resolver then caches the `NXDOMAIN` response (SOA negative TTL = 60s), making the link appear completely broken even after DNS eventually catches up.

2. **Random 4-Word Subdomains (`example-room.trycloudflare.com`):**
   - `trycloudflare.com` generates random 4-word English subdomains on every launch, which confuses non-technical users and looks untrustworthy when shared with friends.

3. **Fundamental Peer-Hosted Streaming Constraints (For Local Movies):**
   - Even when the tunnel DNS works, streaming a local movie file from a home PC over the internet faces:
     - **Home upload bandwidth limit:** Upload speed must exceed `movie_bitrate_mbps * remote_viewers`.
     - **Cloudflare Quick Tunnel throttling/resets:** Unauthenticated `trycloudflare.com` tunnels are intended for dev/demo previews and can throttle or drop sustained multi-GB video `Range` streams.
     - **Browser codec limits:** WatchRoomy deliberately never re-encodes video frames (`-c:v copy` only), so `HEVC`/`AV1` files depend on each guest's browser/hardware support (`H.264` + `AAC` MP4 is safest).
   - *(Note: YouTube watch-together does NOT suffer from upload bandwidth or video tunnel throttling because YouTube serves the video directly to each browser.)*

---

## 6. Key Questions / Next Decisions for the Next AI

The core goal is: **Two or more friends far away (different networks/countries) should be able to launch WatchRoomy on Windows/macOS/Linux, click Invite, and get a working HTTPS link immediately without technical setup.**

Possible architectural paths to evaluate and implement:

1. **Replace or Supplement `trycloudflare.com` as the Default Internet Transport:**
   - **Option A — Own lightweight relay / reverse-tunnel server (e.g., `frp`, `rathole`, `bore` + Caddy/Nginx TLS on a small VPS with a wildcard domain like `*.watchroomy.<domain>`):** Gives instant (`<1s`) clean URLs with zero DNS propagation lag and full control over `Range` streaming, at the cost of hosting a \$4–\$5/month relay server (or letting users self-host/configure one).
   - **Option B — Alternative free zero-account HTTPS tunnel providers** (need to check reliability, HTTPS without interstitial warning pages, WebSocket support, bandwidth limits, and video `Range` streaming support—e.g. `pinggy`, `serveo`, `localhost.run`, `ngrok` [requires token + interstitial], `localtunnel` [requires IP password interstitial]).
   - **Option C — Peer-to-peer / Tailscale Funnel integration:** Very fast & reliable for video, but requires the host to install & log into Tailscale once (guests still need zero installs).
   - **Option D — Hardening `trycloudflare.com` if kept as fallback:** Before `TunnelManager` marks `active = True` / shows `"Live"`, poll `dns.google` / `1.1.1.1` DoH (and/or perform an HTTP health check to the tunnel's own `/api/room/info` or lightweight ping route) so the user is **never** given an unresolvable `NXDOMAIN` URL—while honestly showing `"Waiting for Cloudflare DNS propagation..."` in the UI (still suffers from 30s–several-minute Cloudflare delays).

2. **Target Scope Clarification Needed From User:**
   - Is WatchRoomy meant as a **public zero-setup consumer product** (meaning a dedicated \$5/mo wildcard tunnel relay or reliable hosted signaling/relay is justified), or a **personal tool for the author + close friends** (where Tailscale Funnel or a personal VPS/named Cloudflare Tunnel solves everything permanently in 10 minutes)?
