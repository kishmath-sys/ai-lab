"""Settings live in your user data folder (not in the program folder), so the code can be shared safely."""
import copy
import threading

from .util import data_dir, default_projects_dir, read_json, write_json

_LOCK = threading.RLock()

ALL_AGENTS = ["codex", "claude", "antigravity", "copilot"]


def agent_order(cfg=None):
    """The AIs that are turned on, in display order. Copilot is off until you turn it on in Settings."""
    cfg = cfg or load()
    return [a for a in ALL_AGENTS if cfg["agents"].get(a, {}).get("enabled", True)]

DEFAULTS = {
    "practice_mode": False,
    "projects_dir": "",
    "agents": {
        "claude": {
            "label": "Claude Code", "kind": "claude", "command": "claude",
            # Tried in order: the first your plan allows is used. "Best available" means the top of this list.
            "best_models": ["opus", "sonnet"],
            "lighter_model": "sonnet",
            "effort_flag_ok": None,
            "color": "#C2410C",
        },
        "codex": {
            "label": "Codex", "kind": "acp", "command": "codex-acp", "args": [],
            "login_hint": "open PowerShell and type  codex login",
            "color": "#334155",
        },
        "antigravity": {
            "label": "Antigravity", "kind": "acp", "command": "agy", "args": ["acp"],
            "login_hint": "open PowerShell and type  agy  then sign in, or type  agy acp --login",
            "color": "#6D28D9",
        },
        "copilot": {
            "label": "Copilot", "kind": "acp", "command": "copilot", "args": ["--acp", "--stdio"],
            "login_hint": "press Sign in to Copilot in Settings, or type  copilot login  in a command window",
            "color": "#0E7490", "enabled": False,
        },
    },
    "thinking": "medium",
    "backups": {"claude": "codex", "codex": "claude", "antigravity": "codex", "copilot": "codex"},
    "warn_below": 20,
    "auto_handoff": True,
    "lighter_before_handoff": False,
    "usage": {"anchors": {}, "rates": {}},
    "notifications": {"finished": True, "needs_you": True},
    "presets": {},
    "turn_timeout_minutes": 45,
    "window_browser": "auto",
    "recap_writer": "claude",
}


def _path():
    return data_dir() / "settings.json"


def _merge(base, extra):
    out = copy.deepcopy(base)
    for key, value in (extra or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def load():
    with _LOCK:
        stored = read_json(_path(), {}) or {}
        if "gmail" in stored:  # the Gmail notice was removed in 1.3: delete its saved app password from disk
            stored.pop("gmail")
            write_json(_path(), stored)
        data = _merge(DEFAULTS, stored)
        if not data.get("projects_dir"):
            data["projects_dir"] = str(default_projects_dir())
        return data


def save(data):
    with _LOCK:
        write_json(_path(), data)


def update(changes):
    with _LOCK:
        data = _merge(load(), changes)
        save(data)
        return data


def public(data=None):
    """Settings to show in the window. Nothing secret is stored in settings."""
    return copy.deepcopy(data or load())
