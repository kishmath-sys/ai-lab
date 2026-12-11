"""Projects, templates, undo points and the files list.

A project is a normal folder of your work. AI Workspace keeps its own records (settings for the project,
undo points, run history, proof from checks) in your user data folder, outside the project folder,
so an AI can't change or delete them.
"""
import shutil
import threading
import time
import uuid
from pathlib import Path

from . import settings as S
from .util import (MAX_UNDO_FILE, MAX_UNDO_TOTAL, data_dir, inside, iter_project_files, now_iso, read_json,
                   safe_id, slugify, write_json)

_LOCK = threading.RLock()

CHECK_ROLES = {"check", "review", "test", "sign_off", "verdict"}

ROLE_LABELS = {
    "research": "Research", "plan": "Plan", "build": "Build", "write": "Write", "fix": "Fix", "check": "Check",
    "test": "Run and test", "review": "Review", "draft": "Draft", "merge": "Merge", "discuss": "Discuss",
    "sign_off": "Sign off", "team_plan": "Lead and split", "team_task": "Team task", "team_combine": "Combine",
    "verdict": "Verdict",
}

ADDONS = {
    "accessibility": "Accessibility scan",
    "word_copy": "Simple Word copy",
    "privacy": "Privacy check",
    "undo": "Undo points",
    "lighter_drafts": "Lighter model drafts",
    "recap": "Project recap",
}


def _addons(**on):
    base = {"accessibility": False, "word_copy": False, "privacy": True, "undo": True, "recap": True,
            "lighter_drafts": False}
    base.update(on)
    return base


def _flow(mode="relay", steps=(), **extra):
    flow = {"mode": mode, "steps": [{"agent": a, "role": r, "lighter": False} for a, r in steps],
            "max_tries": 3, "rounds": 3, "builder": "claude", "merger": "claude"}
    flow.update(extra)
    return flow


TEMPLATES = {
    "course_materials": {
        "label": "Course materials", "desc": "Research, build, check. Word copy and interactive HTML.",
        "flow": _flow("relay", [("codex", "research"), ("claude", "build"), ("antigravity", "check")]),
        "addons": _addons(accessibility=True, word_copy=True),
        "checks": ["files_changed", "html_scan"],
        "hint": "Make one complete, self-contained, accessible interactive HTML page (WCAG 2.1 AA: real headings, "
                "labels, alt text, keyboard access, good contrast) plus anything else the request asks for.",
    },
    "research": {
        "label": "Research", "desc": "One AI researches, another checks the sources and claims, then a report.",
        "flow": _flow("relay", [("codex", "research"), ("antigravity", "check"), ("claude", "write")]),
        "addons": _addons(word_copy=True),
        "checks": ["files_changed"],
        "hint": "Write the final answer as a clear report in report.md with a source list. Mark anything uncertain.",
    },
    "vibe_coding": {
        "label": "Vibe coding", "desc": "AIs work in a code folder, run the code and check each other.",
        "flow": _flow("relay", [("claude", "build"), ("codex", "test"), ("antigravity", "review")]),
        "addons": _addons(privacy=True),
        "checks": ["files_changed", "tests_auto", "tamper"],
        "hint": "Write working code in the project folder. Add simple tests where they make sense, and run the "
                "code to be sure it works before you finish.",
    },
    "team": {
        "label": "Team project", "desc": "A leader AI splits a big job, the others build the parts at the same time, "
                                         "then the leader combines them.",
        "flow": _flow("team", [], leader="claude"),
        "addons": _addons(),
        "checks": ["files_changed"],
        "hint": "Make complete, working files. Keep each part consistent with the others.",
    },
    "open_chat": {
        "label": "Open chat", "desc": "Ask two or more AIs the same thing and compare, or let them discuss.",
        "flow": _flow("chat", []),
        "addons": _addons(undo=True),
        "checks": [],
        "hint": "Answer the person directly.",
    },
    "email_drafting": {
        "label": "Email drafting", "desc": "Draft, tone check, then a draft for your approval. Never sends.",
        "flow": _flow("relay", [("claude", "write"), ("codex", "check")]),
        "addons": _addons(),
        "checks": ["files_changed"],
        "hint": "Save each email as drafts/email-<short-name>.md. The first line is 'Subject: ...', then a blank "
                "line, then the body. Direct, professional and respectful. Do not send anything.",
    },
    "d2l_content": {
        "label": "Course site content", "desc": "Pages, quizzes and announcements for D2L Brightspace, Canvas, Moodle or Blackboard.",
        "flow": _flow("relay", [("codex", "research"), ("claude", "build"), ("antigravity", "check")]),
        "addons": _addons(accessibility=True),
        "checks": ["files_changed", "html_scan"],
        "hint": "Make self-contained HTML pages for a learning management system (no outside scripts, inline CSS "
                "only) that meet WCAG 2.1 AA. Put quiz questions in a plain list the instructor can paste in.",
    },
    "blank": {
        "label": "Blank", "desc": "Pick the AIs and draw the flow yourself.",
        "flow": _flow("relay", [("claude", "build")]),
        "addons": _addons(),
        "checks": ["files_changed"],
        "hint": "",
    },
}


# ---------------------------------------------------------------------- storage
def _registry_path():
    return data_dir() / "projects.json"


def project_data_dir(pid):
    d = data_dir() / "projects" / pid
    d.mkdir(parents=True, exist_ok=True)
    return d


def _config_path(pid):
    return project_data_dir(pid) / "project.json"


def list_projects():
    with _LOCK:
        ids = read_json(_registry_path(), []) or []
        out = []
        for pid in ids:
            p = load(pid)
            if p:
                out.append(p)
        out.sort(key=lambda p: p.get("updated", ""), reverse=True)
        return out


def load(pid):
    p = read_json(_config_path(pid))
    if not p:
        return None
    tmpl = TEMPLATES.get(p.get("template"), TEMPLATES["blank"])
    p.setdefault("addons", dict(tmpl["addons"]))
    p.setdefault("checks", list(tmpl["checks"]))
    p.setdefault("panels", {})
    p.setdefault("permission", "auto")
    p.setdefault("hint", tmpl.get("hint", ""))
    p.setdefault("commands", [])
    p.setdefault("agents", S.agent_order())
    p["exists"] = Path(p["root"]).exists()
    return p


def save(p):
    with _LOCK:
        p = dict(p)
        p.pop("exists", None)
        p["updated"] = now_iso()
        write_json(_config_path(p["id"]), p)
        return load(p["id"])


def create(name, template="blank", folder=None, addons=None, permission="auto", agents=None, flow=None):
    tmpl = TEMPLATES.get(template, TEMPLATES["blank"])
    cfg = S.load()
    pid = f"{safe_id(name)}-{uuid.uuid4().hex[:6]}"
    root = Path(folder) if folder else Path(cfg["projects_dir"]) / slugify(name)
    if not folder and root.exists() and any(root.iterdir()):
        root = root.with_name(f"{root.name} {time.strftime('%Y-%m-%d %H%M')}")
    root.mkdir(parents=True, exist_ok=True)
    p = {
        "id": pid, "name": name, "template": template, "root": str(root), "created": now_iso(),
        "flow": flow or dict(tmpl["flow"]), "addons": dict(tmpl["addons"], **(addons or {})),
        "permission": permission, "agents": agents or S.agent_order(), "checks": list(tmpl["checks"]),
        "hint": tmpl.get("hint", ""), "panels": {}, "commands": [],
    }
    with _LOCK:
        ids = read_json(_registry_path(), []) or []
        ids.append(pid)
        write_json(_registry_path(), ids)
    return save(p)


def remove_from_list(pid):
    with _LOCK:
        ids = [i for i in (read_json(_registry_path(), []) or []) if i != pid]
        write_json(_registry_path(), ids)


def remove_project(pid, recycle=False):
    """Take a project off the list and delete the app's records for it (undo points, runs, proof).
    With recycle, its folder goes to the Recycle Bin. Returns a short message about the folder."""
    p = load(pid)
    remove_from_list(pid)
    if pid and "/" not in pid and "\\" not in pid and pid not in (".", ".."):  # only this project's own records
        shutil.rmtree(data_dir() / "projects" / pid, ignore_errors=True)
    if not p or not recycle:
        return "Its folder was kept." if p else ""
    root = Path(p["root"])
    risky = (not root.is_dir() or root == Path.home() or root.parent == root or len(root.resolve().parts) < 3
             or inside(root, data_dir()) or root.resolve() == Path(S.load()["projects_dir"]).resolve())
    if risky:
        return "Its folder was kept, because it isn't a normal project folder."
    from .util import recycle as _recycle
    return "Its folder is in the Recycle Bin." if _recycle(root) else \
        "Its folder was kept (moving it to the Recycle Bin works on Windows only, or Windows refused)."


# ---------------------------------------------------------------------- undo points
def _undo_dir(pid):
    d = project_data_dir(pid) / "undo"
    d.mkdir(parents=True, exist_ok=True)
    return d


_SNAP_LOCK = threading.Lock()


def snapshot(p, label, agent=""):
    """Copy the project's files before an AI turn. Returns the undo point id."""
    with _SNAP_LOCK:  # AIs working at the same time take turns making undo copies
        return _snapshot(p, label, agent)


def _snapshot(p, label, agent=""):
    root = Path(p["root"])
    uid = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
    dest = _undo_dir(p["id"]) / uid
    files_dir = dest / "files"
    files_dir.mkdir(parents=True, exist_ok=True)
    total, skipped = 0, []
    for rel in iter_project_files(root):
        src = root / rel
        try:
            size = src.stat().st_size
        except OSError:
            continue
        if size > MAX_UNDO_FILE or total + size > MAX_UNDO_TOTAL:
            skipped.append(rel)
            continue
        target = files_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copy2(src, target)
            total += size
        except OSError:
            skipped.append(rel)
    write_json(dest / "meta.json", {"id": uid, "label": label, "agent": agent, "at": now_iso(), "skipped": skipped})
    _prune(p["id"])
    return uid


def _prune(pid, keep=60):
    points = sorted(d for d in _undo_dir(pid).iterdir() if d.is_dir())
    for old in points[:-keep]:
        shutil.rmtree(old, ignore_errors=True)


def list_undo(pid):
    out = []
    for d in sorted(_undo_dir(pid).iterdir(), reverse=True):
        meta = read_json(d / "meta.json")
        if meta:
            out.append(meta)
    return out


def rollback(p, uid):
    """Put the project folder back the way it was at an undo point. Makes an undo point first."""
    src = _undo_dir(p["id"]) / uid / "files"
    meta = read_json(_undo_dir(p["id"]) / uid / "meta.json") or {}
    if not src.exists():
        raise FileNotFoundError("That undo point is gone.")
    safety = snapshot(p, f"Before rolling back to {meta.get('label', uid)}", "you")
    root = Path(p["root"])
    keep = set(meta.get("skipped") or [])
    wanted = set(iter_project_files(src))
    for rel in list(iter_project_files(root)):
        if rel not in wanted and rel not in keep:
            try:
                (root / rel).unlink()
            except OSError:
                pass
    for rel in wanted:
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / rel, target)
    return safety


# ---------------------------------------------------------------------- files
def files_meta_path(pid):
    return project_data_dir(pid) / "files-meta.json"


def note_changes(pid, changed, agent, label):
    meta = read_json(files_meta_path(pid), {}) or {}
    for rel in changed:
        meta[rel] = {"agent": agent, "label": label, "at": now_iso()}
    write_json(files_meta_path(pid), meta)


def list_files(p):
    root = Path(p["root"])
    meta = read_json(files_meta_path(p["id"]), {}) or {}
    out = []
    for rel in iter_project_files(root):
        try:
            st = (root / rel).stat()
        except OSError:
            continue
        info = meta.get(rel, {})
        is_draft = rel.replace("\\", "/").startswith("drafts/email") and rel.endswith(".md")
        out.append({"path": rel, "size": st.st_size, "mtime": st.st_mtime, "agent": info.get("agent", ""),
                    "label": info.get("label", ""), "email_draft": is_draft})
    out.sort(key=lambda f: f["mtime"], reverse=True)
    return out[:500]
