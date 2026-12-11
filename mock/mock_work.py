"""Shared behavior for the stand-in AIs used in practice mode and in tests. They never contact any service.

Special words you can put in a request to try things out:
  [sendback-once]  the first check sends the work back once
  [choice-test]    the first build step asks you a question with a choice card
  [limit-codex]    Codex acts as if it ran out of usage (also [limit-claude], [limit-antigravity])
  [perm-test]      the ACP stand-ins ask permission once
  [redo-once]      in team mode, the leader sends task 1 back once
  [no-verdict]     the first check gives no verdict (asked again, it answers)
  [no-verdict-twice]  every check gives no verdict, so the run asks you
  [fail-review]    in draft and merge, Antigravity's first sign-off fails
  [file-block]     builders paste files into their reply instead of saving them
"""
import hashlib
import os
import re
import tempfile
import time
from pathlib import Path


def marker(cwd, name):
    h = hashlib.sha1(str(Path(cwd).resolve()).encode()).hexdigest()[:10]
    return Path(tempfile.gettempdir()) / f"aiw-mock-{h}-{name}"


def once(cwd, name):
    m = marker(cwd, name)
    if m.exists():
        return False
    m.write_text("x")
    return True


def role_of(prompt):
    for words, role in (("You keep a short recap of this project", "recap"), ("Your step: you checked the work", "check"), ("Your step: lead the team", "team_plan"), ("Your step: do your team task", "team_task"),
                        ("Your step: combine.", "team_combine")):
        if words in prompt:
            return role
    m = re.search(r"Your step: (research|plan|build|write|fix|merge|draft)", prompt)
    if m:
        return m.group(1)
    if re.search(r"Your step: (check|review|run and test)|read the merged result", prompt):
        return "check"
    if "round" in prompt and "discussion" in prompt:
        return "discuss"
    if "open chat" in prompt:
        return "chat"
    return "build"


LESSON = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Practice lesson</title></head>
<body>
<main>
<h1>Practice lesson</h1>
<p>This page was made by a stand-in AI in practice mode.</p>
<h2>Try it</h2>
<label for="ans">Your answer</label>
<input id="ans" type="text">
<button type="button">Check answer</button>
</main>
</body>
</html>
"""


def do_work(name, prompt, cwd, write):
    """Returns (reply_text, error_kind_or_None). write(rel, text) saves a file."""
    cwd = Path(cwd)
    role = role_of(prompt)
    sub = re.search(r"Save everything for this (?:item|task) in the folder '([^']+)'", prompt)
    if sub:
        inner = write

        def write(rel, text):  # noqa: F811 - batch items go in their own folder
            inner(f"{sub.group(1)}/{rel}", text)
    low = prompt.lower()
    for word in ("no-verdict-twice", "no-verdict", "fail-review", "file-block"):
        if f"[{word}]" in low:  # remember test words for later turns, which don't repeat the request
            marker(cwd, "want-" + word).write_text("x")
    want = lambda word: marker(cwd, "want-" + word).exists()  # noqa: E731
    if f"[limit-{name}]" in low:
        return f"You've hit your usage limit for {name}. Try again at 5:00 PM.", "limit"
    time.sleep(float(os.environ.get("AIW_MOCK_DELAY", "0.05")))
    if role == "recap":
        return ("# Recap\n\n## Goal\nPractice work made with stand-in AIs.\n\n## What was made\n- lesson.html\n\n"
                "## Decisions\n- Keep it short.\n\n## Open items\n- None.\n"), None
    if role == "team_plan":
        team = re.search(r"The team is: ([^.]+)\.", prompt)
        names = [n.strip() for n in (team.group(1) if team else name).split(",")]
        jobs = [("Outline", "Write outline.md with the main points"), ("Main page", "Build part.html"),
                ("Practice questions", "Write questions.md with five questions and answers")]
        if "[redo-once]" in low:
            marker(cwd, "redo-wanted").write_text("x")
        lines = [f"TASK: {t} || {names[i % len(names)]} || {d}" for i, (t, d) in enumerate(jobs)]
        return "\n".join(lines) + "\nI'll combine the parts into lesson.html.", None
    if role == "team_task":
        write("part.md", f"# Part made by {name}\n\nDone for this task.\n")
        return "Saved part.md in my task folder.", None
    if role == "team_combine":
        if marker(cwd, "redo-wanted").exists() and once(cwd, "redo"):
            return "Task 1 is missing a point.\nREDO: 1 || Add a third main point", None
        write("lesson.html", LESSON)
        return "Combined every part into lesson.html.", None
    if role == "research":
        write("research-notes.md", f"# Research notes\n\nFound by {name} (stand-in).\n\n- Point one\n- Point two\n\n"
                                   "## Sources\n\n- Example source\n")
        return "Saved research-notes.md with two points and one source.", None
    if role == "plan":
        write("plan.md", "# Plan\n\n1. Build\n2. Check\n")
        return "Saved plan.md.", None
    if role in ("build", "write", "fix", "merge") and want("file-block"):
        return ("Here is the page.\n=== FILE: pasted.html ===\n<!doctype html><html lang=\"en\"><head><meta charset="
                "\"utf-8\"><title>Pasted</title></head><body><main><h1>Pasted</h1></main></body></html>\n"
                "=== END FILE ===\n"), None
    if role in ("build", "write", "fix", "merge"):
        if "[choice-test]" in low and role == "build" and once(cwd, "choice"):
            return "I can make this two ways.\nCHOICE: Which layout do you want? || One long page || Tabs", None
        if "drafts/email" in low:
            write("drafts/email-welcome.md", "Subject: Welcome to the course\n\nHello [Student],\n\nWelcome. "
                                             "Here is how to get started.\n")
            return "Saved drafts/email-welcome.md.", None
        if "working code" in low:
            write("app.py", "def add(a, b):\n    return a + b\n")
            write("tests/test_app.py", "from app import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n")
            return "Saved app.py and tests/test_app.py.", None
        if role == "merge":
            write("final.md", "# Final result\n\nMerged from every draft.\n")
            return "Merged the drafts into final.md.", None
        if role == "write" or "report.md" in low:
            write("report.md", "# Report\n\nWritten by a stand-in AI.\n\n## Sources\n\n- Example source\n")
            return "Saved report.md.", None
        write("lesson.html", LESSON + (f"<!-- updated by {name} at {time.time()} -->\n" if role == "fix" else ""))
        return f"Saved lesson.html ({'fixed' if role == 'fix' else 'new'}).", None
    if role == "draft":
        write(f"drafts/{name}-draft.md", f"# Draft by {name}\n\nMy version.\n")
        return f"Saved drafts/{name}-draft.md.", None
    if role == "check":
        if want("fail-review") and name == "antigravity" and "merged result" in low and once(cwd, "failreview"):
            return "Could not open drafts/final.md: the file is in use by another process.", "error"
        if want("no-verdict-twice") or (want("no-verdict") and once(cwd, "noverdict")):
            return "I looked at the files. They seem mostly fine.", None
        if "[sendback-once]" in low and once(cwd, "sendback"):
            return "The practice item has no feedback.\n- Add feedback after the answer.\nVERDICT: SEND BACK", None
        return "Checked the files. They match the request.\nVERDICT: APPROVE", None
    if role == "discuss":
        return f"{name}: I agree with the plan, and I'd add worked examples.", None
    return f"{name} (stand-in) here. You said: {prompt[-200:]}", None
