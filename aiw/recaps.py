"""Project recaps: a short, compacted summary of each project, kept in one Recaps folder.

After a run, a batch or an open chat discussion, one AI (Claude Code by default, on its lighter model) merges
what just happened into the project's recap. You can bring other projects' recaps into a project, and every AI
then gets them at the start of each run, the way it gets Project notes. Recaps live next to your projects in
<projects folder>/Recaps, as plain Markdown you can read or edit.
"""
import re
from pathlib import Path

from . import privacy
from . import settings as S
from .util import now_iso, short

MAX_RECAP = 6000  # characters kept from each recap that is brought into a project


def folder():
    d = Path(S.load()["projects_dir"]) / "Recaps"
    d.mkdir(parents=True, exist_ok=True)
    return d


def file_name(project):
    """The recap's file name: the project's name, made safe for Windows, plus a short id if needed."""
    if project.get("recap_file"):
        return project["recap_file"]
    base = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", project.get("name") or "Project").strip(" .") or "Project"
    name = f"{base[:80]}.md"
    if (folder() / name).exists():
        name = f"{base[:80]} ({project['id'][:6]}).md"
    return name


def read(name):
    p = folder() / Path(name).name
    try:
        return p.read_text(encoding="utf-8")
    except OSError:
        return ""


def list_all(exclude=None):
    out = []
    for p in sorted(folder().glob("*.md"), key=lambda x: x.stat().st_mtime, reverse=True):
        if exclude and p.name == exclude:
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        found = privacy.scan_text(text)
        out.append({"file": p.name, "name": p.stem, "size": p.stat().st_size,
                    "updated": p.stat().st_mtime, "private": sorted({f["label"].lower() for f in found}),
                    "preview": short(re.sub(r"\s+", " ", text), 220)})
    return out


def writer(project):
    """Who writes recaps: the setting if that AI is in the project, else Claude Code, else the first AI."""
    want = S.load().get("recap_writer") or "claude"
    agents = project.get("agents") or []
    if want in agents:
        return want
    return "claude" if "claude" in agents else (agents[0] if agents else None)


def prompt(project, current, happened):
    return ("You keep a short recap of this project for the person, so later projects can build on it. "
            "This is a side task: don't make or change any files.\n\n"
            f"Project: {project.get('name')}\n\nThe current recap (empty if this is the first one):\n"
            f"{short(current, 8000) or '(none yet)'}\n\nWhat just happened:\n{short(happened, 12000)}\n\n"
            "Write the updated recap in Markdown, under 400 words, with these headings: Goal, What was made "
            "(file paths inside the project folder), Decisions, Open items. Merge the new information in and drop "
            "details that no longer matter. Reply with only the recap.")


def save(project, text):
    name = file_name(project)
    body = text.strip()
    if not body.startswith("#"):
        body = f"# {project.get('name')}\n\n{body}"
    (folder() / name).write_text(body + f"\n\n_Updated {now_iso()[:16].replace('T', ' ')} UTC by AI Workspace._\n",
                                 encoding="utf-8")
    return name


def context(project):
    """The recaps this project brings in, for the AIs, with private details replaced when the privacy check is on."""
    parts = []
    for name in project.get("past") or []:
        text = read(name).strip()
        if not text:
            continue
        if project.get("addons", {}).get("privacy", True):
            text = privacy.apply(text, privacy.scan_text(text), {}, True)
        parts.append(f"### {Path(name).stem}\n{short(text, MAX_RECAP)}")
    if not parts:
        return None
    return ("Recaps of earlier projects the person chose to bring in. Use them as background; this project's "
            "request comes first:\n\n" + "\n\n".join(parts))
