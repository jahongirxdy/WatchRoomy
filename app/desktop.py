"""Native desktop entry point for starting and managing a local room."""
from __future__ import annotations

import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import urllib.parse
import urllib.request
from tkinter import ttk

from app.runtime import bundle_root, hidden_subprocess_kwargs, is_frozen


def show_launcher(instance_file, probe, open_browser, *, verify=False) -> int:
    window = tk.Tk()
    window.title("WatchRoomy")
    window.resizable(False, False)
    frame = ttk.Frame(window, padding=28)
    frame.grid(sticky="nsew")
    icon = tk.PhotoImage(file=str(bundle_root() / "assets" / "watchroomy.png"))
    window.iconphoto(True, icon)
    heading = ttk.Frame(frame)
    heading.grid(sticky="w")
    mark = icon.subsample(max(1, icon.width() // 44))
    ttk.Label(heading, image=mark).grid(row=0, column=0, padx=(0, 10))
    ttk.Label(heading, text="WatchRoomy", font=("TkDefaultFont", 23, "bold")).grid(row=0, column=1)
    status = tk.StringVar(value="Start a room to watch together.")
    ttk.Label(frame, textvariable=status, wraplength=360).grid(sticky="w", pady=(8, 20))
    buttons = ttk.Frame(frame)
    buttons.grid(sticky="w")
    results = queue.Queue()
    session = None
    busy = False
    verified = False

    def start_room():
        existing = probe(instance_file)
        if existing:
            return existing
        cmd = [sys.executable]
        if not is_frozen():
            cmd.append(str(bundle_root() / "launch.py"))
        child = subprocess.Popen(
            [*cmd, "--no-open"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, **hidden_subprocess_kwargs(),
        )
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            existing = probe(instance_file)
            if existing:
                return existing
            if child.poll() is not None and child.returncode != 0:
                break
            time.sleep(.25)
        raise RuntimeError("Room startup failed. See watchroomy.log in " + str(instance_file.parent))

    def stop_room():
        current = probe(instance_file)
        if current and session and current["host_token"] == session["host_token"]:
            query = urllib.parse.urlparse(current["host_url"]).query
            url = f"http://{current['host']}:{current['port']}/api/host/shutdown?{query}"
            with urllib.request.urlopen(urllib.request.Request(url, method="POST", data=b""), timeout=5):
                pass
            deadline = time.monotonic() + 12
            while instance_file.exists() and time.monotonic() < deadline:
                time.sleep(.15)
            if instance_file.exists():
                raise RuntimeError("Room is still stopping. Try again shortly.")

    def run(action):
        nonlocal busy
        if busy:
            return
        busy = True
        primary.state(["disabled"])
        stop.state(["disabled"])
        status.set("Opening your room…" if action == "open" else "Stopping your room…")

        def work():
            try:
                value = start_room() if action == "open" else stop_room()
                if action == "open":
                    if verify:
                        with urllib.request.urlopen(value["host_url"], timeout=5) as response:
                            if response.status != 200:
                                raise RuntimeError("Host page unavailable")
                    else:
                        open_browser(value["host_url"])
                results.put((action, value, None))
            except Exception as exc:
                results.put((action, None, str(exc)))
        threading.Thread(target=work, daemon=True).start()

    primary = ttk.Button(buttons, text="Start watch room", command=lambda: run("open"))
    primary.grid(row=0, column=0, sticky="w")
    stop = ttk.Button(buttons, text="Stop room", command=lambda: run("stop"))

    def refresh():
        nonlocal session, busy, verified
        try:
            action, value, error = results.get_nowait()
        except queue.Empty:
            if session and not busy and not instance_file.exists():
                session = None
                status.set("Your room has closed.")
        else:
            busy = False
            primary.state(["!disabled"])
            stop.state(["!disabled"])
            if error:
                status.set(error)
                if verify:
                    print(error, file=sys.stderr)
                    window.destroy()
                    return
            else:
                session = value
                status.set("Your room is running." if session else "Your room has closed.")
                if verify:
                    if action == "open":
                        window.after(100, stop.invoke)
                    else:
                        verified = True
                        window.destroy()
                        return
        if session:
            primary.configure(text="Open room")
            stop.grid(row=0, column=1, padx=(8, 0))
        else:
            primary.configure(text="Start watch room")
            stop.grid_remove()
        window.after(150, refresh)

    window.after(0, refresh)
    if verify:
        window.after(300, primary.invoke)
    window.mainloop()
    return int(verify and not verified)
