"""One-click updates: finds a newer AI Workspace zip in your Downloads folder and installs it.

No .exe and no PowerShell script, so Smart App Control doesn't block it: Python itself is signed.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from .util import APP_DIR, NO_WINDOW
from .version import VERSION

NAME_RE = re.compile(r"ai[-_ ]?workspace.*\.zip$", re.I)
SKIP = {"__pycache__", ".pytest_cache", ".git"}


def parse(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:4]) or (0,)


def downloads_dir():
    if os.environ.get("AIW_DOWNLOADS"):  # set by tests, or to watch a different folder
        return Path(os.environ["AIW_DOWNLOADS"])
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            import uuid as _uuid

            class GUID(ctypes.Structure):
                _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD),
                            ("d4", ctypes.c_ubyte * 8)]

            u = _uuid.UUID("{374DE290-123F-4565-9164-39C4925E467B}")  # the Downloads folder
            g = GUID(u.fields[0], u.fields[1], u.fields[2], (ctypes.c_ubyte * 8)(*u.bytes[8:]))
            p = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p)) == 0:
                path = Path(p.value)
                ctypes.windll.ole32.CoTaskMemFree(p)
                return path
        except (AttributeError, OSError, ValueError):
            pass
    return Path.home() / "Downloads"


def zip_version(path):
    try:
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                if name.replace("\\", "/").endswith("aiw/version.py"):
                    m = re.search(r"VERSION\s*=\s*['\"]([^'\"]+)", z.read(name).decode("utf-8", "replace"))
                    if m:
                        return m.group(1)
    except (OSError, zipfile.BadZipFile):
        pass
    return None


def find_update():
    folder = downloads_dir()
    if not folder.exists():
        return None
    best = None
    for p in folder.iterdir():
        if not (p.is_file() and NAME_RE.search(p.name)):
            continue
        v = zip_version(p)
        if v and parse(v) > parse(VERSION) and (best is None or parse(v) > parse(best["version"])):
            best = {"path": str(p), "name": p.name, "version": v}
    return best


def _root_in(extracted):
    for dirpath, dirnames, filenames in os.walk(extracted):
        if "AI Workspace.pyw" in filenames and "aiw" in dirnames:
            return Path(dirpath)
    return None


def apply(zip_path, target=None):
    """Copy the new version's files over this one. Your settings and projects live elsewhere and are kept."""
    target = Path(target or APP_DIR)
    version = zip_version(zip_path)
    if not version:
        raise ValueError("That zip doesn't look like an AI Workspace update.")
    with tempfile.TemporaryDirectory(prefix="aiw-update-") as tmp:
        with zipfile.ZipFile(zip_path) as z:
            for member in z.infolist():
                dest = (Path(tmp) / member.filename).resolve()
                if not str(dest).startswith(str(Path(tmp).resolve())):
                    raise ValueError("The update zip has an unsafe file path.")
            z.extractall(tmp)
        root = _root_in(tmp)
        if not root:
            raise ValueError("That zip doesn't look like an AI Workspace update.")
        count = 0
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP]
            for name in filenames:
                src = Path(dirpath) / name
                dest = target / src.relative_to(root)
                dest.parent.mkdir(parents=True, exist_ok=True)
                data = src.read_bytes()
                if dest.exists():
                    dest.unlink()
                dest.write_bytes(data)  # a fresh local copy of each file
                count += 1
    post = target / "post_update.py"
    if post.exists():
        subprocess.run([sys.executable, str(post)], cwd=str(target), timeout=900, creationflags=NO_WINDOW)
    return {"version": version, "files": count}


def restart_later():
    """Start the updated app; it waits for this one to close first."""
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe") if exe.with_name("pythonw.exe").exists() else exe
    flags = 0x00000008 | 0x00000200 if os.name == "nt" else 0  # detached, new process group
    subprocess.Popen([str(pyw), str(APP_DIR / "AI Workspace.pyw"), "--after-update"], cwd=str(APP_DIR),
                     creationflags=flags, close_fds=True)
