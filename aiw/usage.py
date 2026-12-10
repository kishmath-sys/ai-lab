"""Usage left for each AI.

Codex: read live from the numbers the Codex tool itself saves on your computer, when they are there.
Claude and Antigravity: those companies don't let outside apps read usage, so these are estimates.
An estimate counts what was sent to each AI and what came back. You can set it from the official page
(Usage screen, "Set from official page"), and it learns how fast each AI uses up your plan from that.
"""
import json
import os
import threading
import time
from pathlib import Path

from . import settings as S
from .util import data_dir

_LOCK = threading.Lock()
FIVE_H = 5 * 3600
WEEK = 7 * 24 * 3600

# Characters per 1% of a 5-hour window, before the program has learned your real rate. Rough guesses.
DEFAULT_RATE = {"claude": 25000, "codex": 25000, "antigravity": 15000, "copilot": 15000}
WEEK_FACTOR = 8.0  # a week holds roughly this many 5-hour windows of use


def _log_path():
    return data_dir() / "usage-log.jsonl"


def record(agent, chars, practice=False):
    if practice or chars <= 0:
        return
    with _LOCK:
        with open(_log_path(), "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": time.time(), "agent": agent, "chars": int(chars)}) + "\n")


def _entries(since):
    out = []
    try:
        with open(_log_path(), encoding="utf-8") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("t", 0) >= since:
                    out.append(e)
    except OSError:
        pass
    return out


def _chars(agent, since):
    return sum(e["chars"] for e in _entries(since) if e.get("agent") == agent)


def codex_live():
    """Newest rate-limit numbers Codex saved in its own session files, if any."""
    home = Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex"))
    sessions = home / "sessions"
    if not sessions.exists():
        return None
    files = []
    for dirpath, _dirs, names in os.walk(sessions):
        for n in names:
            if n.endswith(".jsonl"):
                p = Path(dirpath) / n
                try:
                    files.append((p.stat().st_mtime, p))
                except OSError:
                    pass
    files.sort(reverse=True)
    for mtime, path in files[:6]:
        try:
            with open(path, "rb") as f:
                f.seek(0, 2)
                size = f.tell()
                f.seek(max(0, size - 400_000))
                tail = f.read().decode("utf-8", "replace").splitlines()
        except OSError:
            continue
        for line in reversed(tail):
            if "rate_limits" not in line:
                continue
            try:
                found = _find_key(json.loads(line), "rate_limits")
            except ValueError:
                continue
            parsed = _parse_codex_limits(found, mtime)
            if parsed:
                return parsed
    return None


def _find_key(obj, key):
    if isinstance(obj, dict):
        if key in obj and obj[key]:
            return obj[key]
        for v in obj.values():
            r = _find_key(v, key)
            if r:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = _find_key(v, key)
            if r:
                return r
    return None


def _parse_codex_limits(rl, mtime):
    if not isinstance(rl, dict):
        return None
    out = {"at": mtime}
    for slot, name in (("primary", "five_h"), ("secondary", "week")):
        part = rl.get(slot) or {}
        used = part.get("used_percent")
        if used is None:
            continue
        reset = None
        if part.get("resets_at"):
            reset = float(part["resets_at"])
        elif part.get("resets_in_seconds") is not None:
            reset = mtime + float(part["resets_in_seconds"])
        if reset and reset < time.time():
            used = 0.0  # that window has already reset
        out[name] = {"left": max(0.0, round(100.0 - float(used), 1)), "resets_at": reset}
    return out if ("five_h" in out or "week" in out) else None


def rate(agent, cfg=None):
    """Characters per 1% of the 5-hour window (learned from the official page when you set it)."""
    cfg = cfg or S.load()
    return float(cfg.get("usage", {}).get("rates", {}).get(agent) or DEFAULT_RATE.get(agent, 25000))


_rate = rate


def estimate(agent, cfg=None):
    cfg = cfg or S.load()
    now = time.time()
    rate = _rate(agent, cfg)
    anchor = cfg.get("usage", {}).get("anchors", {}).get(agent)
    if anchor and now - anchor.get("at", 0) < FIVE_H:
        used_since = _chars(agent, anchor["at"])
        five = anchor["left"] - used_since / rate
        source = "set from official page, then estimated"
    else:
        five = 100.0 - _chars(agent, now - FIVE_H) / rate
        source = "estimate"
    week = 100.0 - _chars(agent, now - WEEK) / (rate * WEEK_FACTOR)
    if anchor and anchor.get("week_left") is not None and now - anchor.get("at", 0) < WEEK:
        week = anchor["week_left"] - _chars(agent, anchor["at"]) / (rate * WEEK_FACTOR)
    return {"five_h": {"left": round(max(0.0, min(100.0, five)), 0)},
            "week": {"left": round(max(0.0, min(100.0, week)), 0)},
            "live": False, "source": source}


def snapshot(cfg=None):
    cfg = cfg or S.load()
    out = {}
    for agent in S.agent_order(cfg):
        if agent == "codex":
            live = codex_live()
            if live:
                est = {"five_h": live.get("five_h") or {"left": None}, "week": live.get("week") or {"left": None},
                       "live": True, "source": "live from Codex"}
                out[agent] = est
                continue
        out[agent] = estimate(agent, cfg)
    warn = float(cfg.get("warn_below", 20))
    for agent, est in out.items():
        left = est["five_h"].get("left")
        est["low"] = left is not None and left < warn
    return out


def calibrate(agent, five_left, week_left=None):
    """You read the real number off the official page and typed it in. Learn the rate from it."""
    cfg = S.load()
    now = time.time()
    usage = cfg.setdefault("usage", {"anchors": {}, "rates": {}})
    old = usage.get("anchors", {}).get(agent)
    if old and now - old.get("at", 0) < FIVE_H:
        drop = float(old["left"]) - float(five_left)
        used = _chars(agent, old["at"])
        if drop >= 3 and used > 0:
            usage.setdefault("rates", {})[agent] = round(used / drop)
    usage.setdefault("anchors", {})[agent] = {"left": float(five_left), "at": now,
                                              "week_left": None if week_left in (None, "") else float(week_left)}
    S.save(cfg)
    return snapshot(cfg)
