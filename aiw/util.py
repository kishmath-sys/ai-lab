"""Small shared helpers: paths, JSON files, environment, process handling."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

APP_NAME = "AI Workspace"
APP_DIR = Path(__file__).resolve().parent.parent
NO_WINDOW = 0x08000000 if os.name == "nt" else 0

# Removed from the environment so each tool uses your plan sign-in, never pay-per-use API billing.
SCRUB_ENV = [
    "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY", "CODEX_API_KEY",
    "GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_APPLICATION_CREDENTIALS",
    "XAI_API_KEY",
]

LIMIT_RE = re.compile(r"usage limit|rate.?limit|quota|limit reached|too many requests|try again (in|at|after)|"
                      r"exceeded|out of (credits|usage)", re.I)
AUTH_RE = re.compile(r"not logged in|please (run|log ?in|sign ?in)|login required|unauthori[sz]ed|"
                     r"authentication (required|failed)|auth required|\b401\b|invalid api key|not signed in", re.I)
BAD_FLAG_RE = re.compile(r"unexpected argument|unrecognized|unknown (option|flag|argument)|invalid value|"
                         r"no such option", re.I)
MODEL_RE = re.compile(r"(model|opus|sonnet|haiku).{0,60}(not (available|supported|found)|invalid|unavailable|"
                      r"not able to use|isn't available)", re.I)

# Folders never copied into undo points or listed as project files.
IGNORE_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".idea", ".vscode", ".pytest_cache",
               ".next", "dist-cache"}
MAX_UNDO_FILE = 20 * 1024 * 1024
MAX_UNDO_TOTAL = 300 * 1024 * 1024


def data_dir():
    """Where AI Workspace keeps its own data: settings, usage, undo points, run records. Never inside a project."""
    override = os.environ.get("AIW_DATA_DIR")
    if override:
        base = Path(override)
    elif os.name == "nt" and os.environ.get("APPDATA"):
        base = Path(os.environ["APPDATA"]) / APP_NAME
    else:
        base = Path.home() / ".ai-workspace"
    base.mkdir(parents=True, exist_ok=True)
    return base


def default_projects_dir():
    docs = Path.home() / "Documents"
    return (docs if docs.exists() else Path.home()) / "AI Workspace Projects"


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


def write_json(path, data):
    """Write JSON safely: to a temp file first, then swap it in, so a crash never leaves half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def clean_env(extra=None):
    env = {k: v for k, v in os.environ.items() if k not in SCRUB_ENV}
    env["PYTHONIOENCODING"] = "utf-8"
    env["NO_COLOR"] = "1"
    env["FORCE_COLOR"] = "0"
    if extra:
        env.update(extra)
    return env


def slugify(text, fallback="project"):
    text = re.sub(r"[^\w\s-]", "", str(text)).strip()
    text = re.sub(r"[\s_]+", " ", text)
    text = text[:60].strip(" .-")
    return text or fallback


def safe_id(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")[:40] or "x"


def find_tool(command):
    """Find a command on PATH, including npm's .cmd shims on Windows."""
    if not command:
        return None
    if os.path.isabs(command) and os.path.exists(command):
        return command
    found = shutil.which(command)
    if found:
        return found
    if os.name == "nt":
        for extra in (Path(os.environ.get("APPDATA", "")) / "npm",
                      Path(os.environ.get("LOCALAPPDATA", "")) / "Antigravity",
                      Path.home() / ".local" / "bin"):
            for ext in (".cmd", ".exe", ""):
                candidate = extra / (command + ext)
                if candidate.exists():
                    return str(candidate)
    return None


def kill_tree(proc):
    """Stop a process and everything it started (npm shims start child processes on Windows)."""
    if proc is None or proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True,
                           creationflags=NO_WINDOW, timeout=15)
        else:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
    except (OSError, subprocess.SubprocessError):
        try:
            proc.kill()
        except OSError:
            pass


def file_hash(path):
    h = hashlib.sha1()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 16), b""):
                h.update(chunk)
    except OSError:
        return None
    return h.hexdigest()


def iter_project_files(root):
    """Relative paths of the project's own files (skips tool folders like .git and node_modules)."""
    root = Path(root)
    if not root.exists():
        return
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORE_DIRS]
        for name in filenames:
            full = Path(dirpath) / name
            yield full.relative_to(root).as_posix()


def fingerprint(root):
    """Map of relative path -> (size, mtime) for spotting what a turn changed."""
    out = {}
    root = Path(root)
    for rel in iter_project_files(root):
        try:
            st = (root / rel).stat()
        except OSError:
            continue
        out[rel] = (st.st_size, int(st.st_mtime * 1000))
    return out


def diff_fingerprints(before, after):
    changed = []
    for rel, sig in after.items():
        if before.get(rel) != sig:
            changed.append(rel)
    removed = [rel for rel in before if rel not in after]
    return sorted(changed), sorted(removed)


def inside(root, path):
    """True when path is inside root (after resolving .. and links)."""
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
        return True
    except (ValueError, OSError):
        return False


def recycle(path):
    """Move a folder to the Windows Recycle Bin, so it can be restored. Returns True when it worked."""
    if os.name != "nt":
        return False
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]

    FO_DELETE, FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI = 3, 0x4, 0x10, 0x40, 0x400
    op = SHFILEOPSTRUCTW(None, FO_DELETE, str(Path(path).resolve()) + "\0", None,
                         FOF_SILENT | FOF_NOCONFIRMATION | FOF_ALLOWUNDO | FOF_NOERRORUI, False, None, None)
    return ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) == 0 and not op.fAnyOperationsAborted


def short(text, limit):
    text = str(text or "")
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n[... {len(text) - limit:,} more characters cut ...]"


class Throttle:
    def __init__(self, seconds):
        self.seconds = seconds
        self.last = 0.0

    def ready(self):
        now = time.monotonic()
        if now - self.last >= self.seconds:
            self.last = now
            return True
        return False
