========================================================================
WatchRoomy — Simple User Guide (Windows, macOS & Linux)
========================================================================

WatchRoomy lets you watch a movie stored on your computer together with a
friend in their web browser, in real time.

- Only the HOST (the person who has the movie file) runs WatchRoomy.
- Your FRIENDS (guests) do NOT install anything—they just click your
  invite link in their browser!
- You do NOT upload your movie to any website.


------------------------------------------------------------------------
1. HOW TO START WATCHROOMY (FIRST TIME & EVERY TIME)
------------------------------------------------------------------------

If you installed a packaged release from GitHub Releases:
  * Windows Installer: Open "WatchRoomy" from the Start Menu or Desktop.
  * Windows Portable:  Extract the zip and double-click WatchRoomy.exe.
  * macOS (.dmg):      Drag WatchRoomy.app to Applications and open it.
  * Linux (.tar.gz):   Extract, run ./install.sh (or run ./WatchRoomy).

If you downloaded or cloned the source folder instead, open it and start
the launcher for your computer:

  * Windows:  Double-click  start.bat
  * macOS:    Double-click  start.command
              (If macOS says it's from an unidentified developer,
               right-click start.command -> Open -> Open.)
  * Linux:    Run  bash start.sh  in the folder (first time)

What happens automatically on your first run:
  - Packaged builds bundle Python, all Python libraries, FFmpeg, FFprobe, and cloudflared
    (for instant remote sharing); source runs create a local .venv and
    download cloudflared automatically if needed.
  - When running from source, WatchRoomy checks for FFmpeg and attempts to install it if missing
    (using winget on Windows, Homebrew on macOS, or your package manager
    on Linux).
  - Source runs ask (Y/N) if you want a WatchRoomy shortcut with its icon
    on your Desktop and App Menu / Start Menu / Applications.
  - Click Start watch room in the desktop window to open your browser.
    Open room returns to the browser. Stop room ends the session.


------------------------------------------------------------------------
2. SHARING WITH A FRIEND
------------------------------------------------------------------------

Step 1 — Pick your name:
  - Type your display name in the browser tab and click "Enter Room".

Step 2 — Choose your movie or YouTube video:
  - Local file (Host): Click "Add Movie" in the middle of the screen and
    pick a video file from your computer (or click "Browse Folder").
    If the movie is an .mkv or uses surround sound, WatchRoomy quickly
    prepares a browser-friendly copy automatically without changing video
    quality.
  - YouTube (Host or Friend): Click "YouTube" at the top (or
    "YouTube / Search" on the start screen) to paste a YouTube link or
    search videos, play immediately, or add to the shared Up Next queue.
    Each person can adjust YouTube Quality (gear icon) and Captions (CC)
    for themselves without changing it for others.

Step 3 — Invite your friend:
  - Over the Internet (any Wi-Fi, mobile data, phone or laptop):
      Just click "Invite" at the top of the page! WatchRoomy starts a
      Cloudflare Quick Tunnel automatically and copies your public
      https://...trycloudflare.com link.
      (You can also manage it in "Console", or pass --no-tunnel.)
      Keep the host room tab open for direct WebRTC movie sharing. On
      the guest screen, Status shows the active transport. If the peer
      connection fails, the player uses the existing HTTP stream.
  - Same Wi-Fi only (direct LAN, no tunnel):
      Start with --host 0.0.0.0 --no-tunnel:
        * Windows: start.bat --host 0.0.0.0 --no-tunnel
        * macOS/Linux: ./start.sh --host 0.0.0.0 --no-tunnel
      Then copy the "Same Wi-Fi (LAN) Guest URL" from Console or terminal.

Step 4 — Add subtitles for local movies (optional):
  - External subtitle files in your folder are NOT added automatically.
  - To load subtitles (.srt or .vtt) on a local movie, either:
      * Drag and drop the subtitle file directly onto the video, OR
      * Click "CC" at the bottom-right of the video -> "Upload .srt / .vtt".
  - If subtitles are early or late, use -0.5s / +0.5s inside the CC menu.
  - For YouTube videos, use YouTube's built-in CC button inside the player.


------------------------------------------------------------------------
3. USEFUL BUTTONS & SHORTCUTS
------------------------------------------------------------------------

  Space       Play / Pause
  Left/Right  Jump back or forward 5 seconds
  M           Mute / Unmute
  F           Fullscreen (chat and subtitles still work in fullscreen!)
  C           Show / Hide Chat

  Resync      If you ever feel slightly out of sync, click "Resync".
  Lock        As the host, click "Lock Controls" so only you can pause.
  Status      Shows connection health and quick troubleshooting tips.


------------------------------------------------------------------------
4. SIMPLE TROUBLESHOOTING
------------------------------------------------------------------------

* "Video plays, but there is no sound (or voices are missing)"
  -> Click the movie name at the top left -> "Stream-Copy Remux to MP4".
  -> If the movie has multiple audio languages, pick the right track from
     the "Audio Track for Remux" dropdown and click Remux again.

* "The video won't start / says codec unsupported"
  -> Some movies use H.265/HEVC, which Firefox on Linux may not play.
     Try opening the link in Chrome, Edge, Safari, or Chromium.

* "My friend sees 'Playback ready' or stays paused when joining"
  -> Browsers block automatic sound until you click the page. Click the
     "Start Synced Playback" button on screen (or click "Resync").

* "The movie keeps buffering for my friend"
  -> Pause for 10-20 seconds so their video buffer catches up.
  -> Make sure your internet upload speed is faster than the movie bitrate
     (shown next to the movie name at the top).
  -> If --tunnel feels slow, Tailscale (or same Wi-Fi) is much faster.

* To stop WatchRoomy when you're done:
  -> Close the launcher window or press Ctrl + C.
========================================================================
