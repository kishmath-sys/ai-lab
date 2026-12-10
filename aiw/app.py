"""Starts AI Workspace: the local server plus its own app window (Chrome or Edge in app mode)."""
import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from . import server
from . import settings as S
from .engine import hub
from .util import NO_WINDOW, data_dir

LOCK = "running.json"


def _free_port(start=8765):
    for port in range(start, start + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("No free port found for AI Workspace.")


def _already_running():
    info_path = data_dir() / LOCK
    try:
        info = json.loads(info_path.read_text(encoding="utf-8"))
        url = f"http://127.0.0.1:{info['port']}/api/usage"
        req = urllib.request.Request(url, headers={"X-Token": info["token"]})
        with urllib.request.urlopen(req, timeout=2) as r:
            if r.status == 200:
                return info
    except (OSError, ValueError, KeyError):
        pass
    return None


BROWSERS = {
    "chrome": ("Google", "Chrome", "Application", "chrome.exe"),
    "edge": ("Microsoft", "Edge", "Application", "msedge.exe"),
}
# Each browser gets its own private profile folder for the app window. It is never signed in to any account.
PROFILES = {"chrome": "chrome-window-profile", "edge": "window-profile"}


def find_browser(kind):
    if os.name != "nt":
        return None
    for base in (os.environ.get("LOCALAPPDATA"), os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if base:
            p = Path(base).joinpath(*BROWSERS[kind])
            if p.exists():
                return str(p)
    return None


def pick_browser(choice, find=find_browser):
    """Which browser opens the window. 'auto' tries Chrome, then Edge. A browser you chose by name is never
    swapped for a different one: if it is missing, the window opens as a tab in your default browser."""
    order = {"chrome": ["chrome"], "edge": ["edge"], "default": []}.get(choice, ["chrome", "edge"])
    for kind in order:
        exe = find(kind)
        if exe:
            return kind, exe
    return None, None


def open_window(url):
    """Open the app in its own window. Returns the window's process when it can be watched."""
    kind, exe = pick_browser(S.load().get("window_browser", "auto"))
    if exe:
        profile = data_dir() / PROFILES[kind]
        return subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={profile}", "--window-size=1600,1000",
                                 "--no-first-run", "--no-default-browser-check", "--disable-sync",
                                 "--disable-features=Translate"], creationflags=NO_WINDOW)
    webbrowser.open(url)
    return None


def main():
    if "--after-update" in sys.argv:
        end = time.time() + 40  # wait for the old version to close
        while time.time() < end and _already_running():
            time.sleep(1)
    info = _already_running()
    if info:
        open_window(f"http://127.0.0.1:{info['port']}/?token={info['token']}")
        return
    port = _free_port()
    token = secrets.token_urlsafe(18)
    srv = server.make_server(port, token)
    (data_dir() / LOCK).write_text(json.dumps({"port": port, "token": token, "pid": os.getpid()}), encoding="utf-8")
    hub()  # marks any run that was cut off as interrupted, so you can resume it
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/?token={token}"
    if "--no-window" in sys.argv:
        window = None
        print(url, flush=True)
    else:
        window = open_window(url)
    started = time.time()
    try:
        while not server.STATE["quit"]:
            time.sleep(2)
            if hub().any_active() or server.BUS.count() > 0:
                continue  # a run is going, or the window is open
            quiet = time.time() - server.STATE["last_client"]
            if window is not None and window.poll() is not None and quiet > 20 and time.time() - started > 60:
                break  # the window was closed
            if quiet > 300 and time.time() - started > 300:
                break  # nothing connected for five minutes
    finally:
        try:
            (data_dir() / LOCK).unlink()
        except OSError:
            pass
        srv.shutdown()


if __name__ == "__main__":
    main()
