"""End-to-end tests with the stand-in AIs. Run:  python -m pytest -q tests"""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture()
def env(monkeypatch):
    tmp = tempfile.mkdtemp(prefix="aiw-test-")
    monkeypatch.setenv("AIW_DATA_DIR", str(Path(tmp) / "data"))
    monkeypatch.setenv("AIW_MOCK_DELAY", "0")
    import importlib
    import aiw.engine as E
    import aiw.settings as S
    importlib.reload(E)
    S.update({"practice_mode": True, "projects_dir": str(Path(tmp) / "projects")})
    E.HUB = None
    return {"tmp": Path(tmp), "E": E, "S": S}


def wait_run(ps, statuses=("done", "stopped", "failed"), timeout=60, answer=None):
    end = time.time() + timeout
    while time.time() < end:
        if ps.run and ps.run.status in statuses:
            return ps.run
        if answer:
            for item in ps.pending_list():
                val = answer(item)
                if val is not None:
                    ps.answer(item["id"], val)
        time.sleep(0.1)
    raise AssertionError(f"run did not finish: {ps.run.status if ps.run else None}")


def make(env, template, **kw):
    from aiw import projects as P
    return P.create(kw.pop("name", template), template, **kw)


def test_relay_with_send_back(env):
    p = make(env, "course_materials")
    h = env["E"].hub()
    h.start_run(p["id"], "Make a lesson [sendback-once]", [])
    ps = h.state(p["id"])
    run = wait_run(ps)
    roles = [(x["agent"], x["role"]) for x in run.history]
    assert roles == [("codex", "research"), ("claude", "build"), ("antigravity", "check"),
                     ("claude", "build"), ("antigravity", "check")], roles
    assert run.history[2]["verdict"] == "send_back"
    assert run.history[4]["verdict"] == "approve"
    assert run.status == "done"
    assert run.verdict == "verified", run.checks
    root = Path(p["root"])
    assert (root / "lesson.html").exists() and (root / "lesson.docx").exists()
    assert (root / "research-notes.md").exists()
    from aiw import projects as P
    assert len(P.list_undo(p["id"])) == 5


def test_choice_card_and_handoff(env):
    p = make(env, "course_materials")
    h = env["E"].hub()
    h.start_run(p["id"], "Lesson [choice-test] [limit-codex]", [])
    ps = h.state(p["id"])
    seen = []

    def answer(item):
        seen.append(item["kind"])
        return item["options"][0] if item["kind"] == "choice" else None

    run = wait_run(ps, answer=answer)
    assert "choice" in seen
    assert run.handoffs.get("codex") == "claude"
    assert run.history[0]["agent"] == "claude" and run.history[0]["role"] == "research"
    assert any(h_["agent"] == "you" for h_ in run.history)
    assert run.status == "done"


def test_tries_used_up_needs_you(env):
    p = make(env, "research")
    h = env["E"].hub()
    from aiw import projects as P
    flow = dict(p["flow"], max_tries=1)
    P.save(dict(p, flow=flow))
    h.state(p["id"]).reload()
    h.start_run(p["id"], "Research [sendback-once]", [])
    ps = h.state(p["id"])
    run = wait_run(ps, answer=lambda item: "Accept the work as it is" if item["kind"] == "needs" else None)
    assert run.status == "done"
    assert any(x.get("verdict") == "send_back" for x in run.history)
    assert (Path(p["root"]) / "report.md").exists()


def test_discussion_and_draft_merge(env):
    p = make(env, "blank", name="disc")
    from aiw import projects as P
    P.save(dict(p, flow=dict(p["flow"], mode="discussion", rounds=1)))
    h = env["E"].hub()
    h.state(p["id"]).reload()
    h.start_run(p["id"], "Talk it over", [])
    run = wait_run(h.state(p["id"]))
    assert [x["role"] for x in run.history] == ["discuss", "discuss", "discuss", "build", "check"]

    q = make(env, "blank", name="merge")
    P.save(dict(q, flow=dict(q["flow"], mode="draft_merge")))
    h.state(q["id"]).reload()
    h.start_run(q["id"], "Draft it", [])
    run = wait_run(h.state(q["id"]))
    roles = sorted(x["role"] for x in run.history)
    assert roles.count("draft") == 3 and roles.count("merge") == 1 and roles.count("sign_off") == 2
    assert (Path(q["root"]) / "final.md").exists()


def test_vibe_coding_tests_and_tamper(env):
    p = make(env, "vibe_coding")
    h = env["E"].hub()
    h.start_run(p["id"], "Write working code for add()", [])
    run = wait_run(h.state(p["id"]))
    names = [r["check"] for r in run.checks["results"]]
    assert any(n.startswith("Tests") for n in names), run.checks
    # the stand-in writes its own tests during the run, so nothing existed to tamper with
    assert run.verdict in ("verified", "refuted")


def test_stop_and_resume(env):
    os.environ["AIW_MOCK_DELAY"] = "0.6"
    try:
        p = make(env, "course_materials")
        h = env["E"].hub()
        h.start_run(p["id"], "Lesson", [])
        ps = h.state(p["id"])
        time.sleep(0.3)
        ps.run.stop()
        run = wait_run(ps, statuses=("stopped",))
        rid = run.id
        os.environ["AIW_MOCK_DELAY"] = "0"
        h.resume_run(p["id"], rid)
        run = wait_run(ps)
        assert run.status == "done"
    finally:
        os.environ["AIW_MOCK_DELAY"] = "0"


def test_rollback(env):
    from aiw import projects as P
    p = make(env, "blank")
    root = Path(p["root"])
    (root / "a.txt").write_text("one")
    uid = P.snapshot(p, "before")
    (root / "a.txt").write_text("two")
    (root / "b.txt").write_text("new")
    P.rollback(p, uid)
    assert (root / "a.txt").read_text() == "one"
    assert not (root / "b.txt").exists()


def test_permission_card_ask_mode(env):
    p = make(env, "blank")
    from aiw import projects as P
    P.save(dict(p, permission="ask", flow=dict(p["flow"], steps=[{"agent": "codex", "role": "build"}])))
    h = env["E"].hub()
    h.state(p["id"]).reload()
    h.start_run(p["id"], "Build [perm-test]", [])
    kinds = []

    def answer(item):
        kinds.append(item["kind"])
        return item["options"][0]

    run = wait_run(h.state(p["id"]), answer=answer)
    assert "permission" in kinds
    assert run.status == "done"


def test_claude_ask_mode_plan_approval(env):
    p = make(env, "blank")
    from aiw import projects as P
    P.save(dict(p, permission="ask"))
    h = env["E"].hub()
    h.state(p["id"]).reload()
    h.start_run(p["id"], "Build it", [])
    kinds = []

    def answer(item):
        kinds.append(item["kind"])
        return item["options"][0]

    run = wait_run(h.state(p["id"]), answer=answer)
    assert "plan" in kinds
    assert (Path(p["root"]) / "lesson.html").exists()


def test_open_chat_messages(env):
    p = make(env, "open_chat")
    h = env["E"].hub()
    ps = h.state(p["id"])
    for a in p["agents"]:
        assert ps.message(a, "Hello there") == "sent"
    end = time.time() + 20
    while time.time() < end and (ps.chat_busy or any(not ps.transcripts.get(a) or
                                                     ps.transcripts[a][-1].get("open") for a in p["agents"])):
        time.sleep(0.1)
    for a in p["agents"]:
        assert any(m["role"] == "agent" for m in ps.transcripts[a]), ps.transcripts[a]


def test_model_choice():
    from aiw.agents import _choose_model, _choose_mode
    vals = [("big/low", "Big (low)"), ("big/medium", "Big (medium)"), ("big/high", "Big (high)"),
            ("big-mini/medium", "Big mini (medium)")]
    assert _choose_model(vals, "big/high", False, "medium") == "big/medium"
    assert _choose_model(vals, "big/high", True, "medium") == "big-mini/medium"
    modes = [("read-only", "Read Only"), ("auto", "Auto"), ("full-access", "Full Access")]
    assert _choose_mode(modes, "auto") == "auto"
    assert _choose_mode(modes, "plan") == "read-only"


def test_batch_list_and_folder(env):
    from aiw import projects as P
    p = make(env, "course_materials")
    h = env["E"].hub()
    h.start_batch(p["id"], "Make a lesson for {item}", {"kind": "list", "items": ["Section 2.1", "Section 2.2"]})
    ps = h.state(p["id"])
    end = time.time() + 60
    while time.time() < end and not (ps.batch and ps.batch.status in ("done", "stopped", "failed")):
        time.sleep(0.1)
    assert ps.batch.status == "done", ps.batch.public()
    root = Path(p["root"])
    for name in ("Section 2.1", "Section 2.2"):
        assert (root / "batch-output" / name / "lesson.html").exists(), list(root.rglob("*"))
    assert all(i["usage"] for i in ps.batch.items)
    # a linked folder of notes, one item per file, with a private detail in one file
    notes = env["tmp"] / "lecture-notes"
    notes.mkdir()
    (notes / "2.3 Notes.txt").write_text("Histograms")
    (notes / "2.4 Notes.txt").write_text("Jordan Ellis scored 54 on Test 1, email jellis@example.edu")
    (notes / "skip.png").write_bytes(b"x")
    p = P.save(dict(P.load(p["id"]), linked=[{"path": str(notes), "name": "lecture-notes"}]))
    ps.reload()
    h.start_batch(p["id"], "Build the co-req module", {"kind": "folder", "folder": str(notes), "pattern": "*.txt"})
    end = time.time() + 60
    while time.time() < end and ps.batch.status == "running":
        time.sleep(0.1)
    assert ps.batch.status == "done"
    assert [i["name"] for i in ps.batch.items] == ["2.3 Notes", "2.4 Notes"]
    replaced = root / "inputs" / "batch" / "2.4 Notes (private details replaced).txt"
    assert replaced.exists() and "Jordan" not in replaced.read_text()
    # the item with private details ran with the linked folder out of reach; the other item didn't
    assert [i.get("private", False) for i in ps.batch.items] == [False, True]
    assert all(ps.agent(a).block_linked for a in ps.project["agents"])


def test_notes_linked_and_usage(env):
    from aiw import projects as P
    linked = env["tmp"] / "notes-folder"
    linked.mkdir()
    (linked / "a.txt").write_text("hello")
    p = make(env, "blank")
    p = P.save(dict(p, notes="Students use Desmos.", linked=[{"path": str(linked), "name": "notes-folder"}],
                    flow=dict(p["flow"], steps=[{"agent": "codex", "role": "build"}])))
    h = env["E"].hub()
    ps = h.state(p["id"])
    ps.reload()
    h.start_run(p["id"], "Build it", [])
    run = wait_run(ps)
    prompt = run._prompt("codex", "build", 0, None, None, "")
    assert "Students use Desmos." in prompt or run.seen  # first prompt carried the notes
    ag = ps.agent("codex")
    assert ag._linked(str(linked / "a.txt"))
    res = ag._on_request("fs/read_text_file", {"path": str(linked / "a.txt")})
    assert res["content"] == "hello"
    import pytest as _pt
    from aiw.acp import ACPError
    with _pt.raises(ACPError):
        ag._on_request("fs/write_text_file", {"path": str(linked / "b.txt"), "content": "no"})
    assert run.usage_report and "codex" in run.usage_report


def test_context_parts():
    from aiw.engine import context_parts
    parts = context_parts({"notes": "Use Desmos", "linked": [{"path": "C:/notes"}]})
    assert "Use Desmos" in parts[0] and "C:/notes" in parts[1]


def test_updater(env, monkeypatch):
    import zipfile
    from aiw import updater
    dl = env["tmp"] / "Downloads"
    dl.mkdir()
    monkeypatch.setenv("AIW_DOWNLOADS", str(dl))
    z = dl / "AI-Workspace-9.9.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("ai-workspace/AI Workspace.pyw", "print('hi')")
        zf.writestr("ai-workspace/aiw/version.py", 'VERSION = "9.9"\n')
        zf.writestr("ai-workspace/aiw/new_module.py", "X = 1\n")
    found = updater.find_update()
    assert found and found["version"] == "9.9"
    target = env["tmp"] / "install"
    target.mkdir()
    res = updater.apply(found["path"], target)
    assert res["version"] == "9.9" and (target / "aiw" / "new_module.py").exists()


def test_pick_browser():
    from aiw.app import pick_browser
    both = lambda k: f"C:/{k}.exe"
    edge_only = lambda k: "C:/edge.exe" if k == "edge" else None
    none = lambda k: None
    assert pick_browser("auto", both) == ("chrome", "C:/chrome.exe")
    assert pick_browser("auto", edge_only) == ("edge", "C:/edge.exe")
    assert pick_browser("chrome", edge_only) == (None, None)  # never swaps a named browser for Edge
    assert pick_browser("edge", both) == ("edge", "C:/edge.exe")
    assert pick_browser("default", both) == (None, None)
    assert pick_browser("auto", none) == (None, None)


def test_team_mode(env):
    E = env["E"]
    p = make(env, "team")
    assert p["flow"]["mode"] == "team" and p["flow"]["leader"] == "claude"
    h = E.hub()
    h.start_run(p["id"], "Make a short lesson on fractions [redo-once]", [])
    ps = h.state(p["id"])
    run = wait_run(ps)
    assert run.status == "done", (run.status, run.error, run.notes)
    roles = [(x["agent"], x["role"]) for x in run.history]
    assert roles[0] == ("claude", "team_plan")
    assert len(run.team) == 3 and all(t["status"] == "done" for t in run.team), run.team
    assert {t["agent"] for t in run.team} == {"codex", "claude", "antigravity"}
    root = Path(p["root"])
    for t in run.team:
        assert (root / t["folder"] / "part.md").exists(), t
    # task 1 was sent back once and redone, then the leader combined
    assert sum(1 for a, r in roles if r == "team_task") == 4, roles
    assert sum(1 for a, r in roles if r == "team_combine") == 2, roles
    assert (root / "lesson.html").exists()
    assert run.team[0]["notes"] == "Add a third main point"


def test_parse_tasks_and_redo():
    import aiw.engine as E
    labels = {"codex": "Codex", "claude": "Claude Code", "antigravity": "Antigravity"}
    t = E.parse_tasks("Plan:\nTASK: Outline || Codex || outline.md\n**TASK: Page || claude || build page.html**\n"
                      "TASK: Quiz || Somebody || questions\nTASK: bad line", labels)
    assert [(x["title"], x["agent"]) for x in t] == [("Outline", "codex"), ("Page", "claude"), ("Quiz", None)]
    assert E.parse_redo("REDO: 2 || fix the colors\nREDO: task 3 || more examples") == {2: "fix the colors", 3: "more examples"}


def _set(p, **changes):
    from aiw import projects as P
    return P.save(dict(P.load(p["id"]), **changes)) or P.load(p["id"])


def test_file_blocks_follow_permission(env):
    h = env["E"].hub()
    for perm, answer, saved in (("plan", None, False), ("ask", "Don't save", False), ("ask", "Save them", True),
                                ("auto", None, True)):
        p = make(env, "blank", name=f"Blocks {perm} {answer}")
        _set(p, permission=perm, agents=["codex"],
             flow=dict(p["flow"], steps=[{"agent": "codex", "role": "build", "lighter": False}]))
        ps = h.state(p["id"])
        ps.reload()
        h.start_run(p["id"], "Make a page [file-block]", [])
        seen = []

        def ans(item):
            if item["kind"] == "permission" and "save files" in item["title"]:
                seen.append(item["title"])
                return answer
            if item["kind"] == "plan":  # Claude's plan card in Ask me first
                return item["options"][0]
            return None

        run = wait_run(ps, answer=ans)
        assert (Path(p["root"]) / "pasted.html").exists() == saved, (perm, answer, run.status)
        if perm == "ask":
            assert seen, "Ask me first should ask before saving pasted files"
        import tempfile as _t
        for f in Path(_t.gettempdir()).glob("aiw-mock-*"):
            f.unlink()


def test_missing_verdict_is_asked_again(env):
    p = make(env, "course_materials")
    h = env["E"].hub()
    h.start_run(p["id"], "Make a lesson [no-verdict]", [])
    ps = h.state(p["id"])
    run = wait_run(ps)
    roles = [x["role"] for x in run.history]
    assert roles == ["research", "build", "check", "verdict"], roles
    assert run.history[-1]["verdict"] == "approve"
    assert any("asked once more" in n["text"] for n in run.notes)


def test_no_verdict_at_all_asks_you(env):
    p = make(env, "course_materials")
    h = env["E"].hub()
    h.start_run(p["id"], "Make a lesson [no-verdict-twice]", [])
    ps = h.state(p["id"])
    asked = []

    def ans(item):
        if item["kind"] == "needs":
            asked.append(item["detail"])
            return "Treat it as sent back" if len(asked) == 1 else "Treat it as approved"
        return None

    run = wait_run(ps, answer=ans)
    assert run.status == "done"
    assert len(asked) == 2 and "didn't say whether it approves" in asked[0]
    assert [x["role"] for x in run.history].count("build") == 2  # sent back once, as chosen


def test_failed_reviewer_is_not_approval(env):
    from aiw import projects as P
    p = make(env, "blank", name="Merge test")
    p = P.save(dict(P.load(p["id"]), flow=dict(p["flow"], mode="draft_merge", merger="claude"),
                    agents=["codex", "claude", "antigravity"])) or P.load(p["id"])
    h = env["E"].hub()
    ps = h.state(p["id"])
    ps.reload()
    h.start_run(p["id"], "Write a welcome note [fail-review]", [])
    asked = []

    def ans(item):
        if item["kind"] == "needs":
            asked.append(item["detail"])
            if "couldn't finish" in item["detail"]:
                return "Skip this step"
            if "couldn't review the merged result" in item["detail"]:
                return "Go on without its sign-off"
        return None

    run = wait_run(ps, answer=ans)
    assert run.status == "done", (run.status, run.error)
    assert any("couldn't review the merged result" in a for a in asked), asked
    texts = [n["text"] for n in run.notes]
    assert not any("Every AI signed off" in t for t in texts), texts
    assert any("Not reviewed: Antigravity" in t for t in texts), texts


def test_checks_say_when_tests_were_skipped(env):
    p = make(env, "blank", name="Needs tests")
    _set(p, checks=["files_changed", "tests_auto"])
    h = env["E"].hub()
    h.state(p["id"]).reload()
    h.start_run(p["id"], "Make a lesson page", [])  # the stand-ins make HTML, no code or tests
    run = wait_run(h.state(p["id"]))
    assert run.status == "done"
    assert run.checks["verdict"] == "unverified", run.checks
    assert "Tests" in run.checks["reason"]


def test_remove_project_and_clear(env):
    from aiw import projects as P
    from aiw.util import data_dir
    p = make(env, "course_materials", name="Old project")
    h = env["E"].hub()
    h.start_run(p["id"], "Make a lesson", [])
    ps = h.state(p["id"])
    wait_run(ps)
    ag = ps.agent("claude")
    end = time.time() + 30
    while time.time() < end and (ag.busy or ps.chat_busy or not P.load(p["id"]).get("recap_file")):
        time.sleep(0.1)  # let the project recap finish first
    # Clear outside a run starts the AI fresh
    ag.session_id = "some-session"
    assert ps.clear_transcript("claude") is True and ag.session_id is None
    records = data_dir() / "projects" / p["id"]
    assert records.exists() and (records / "undo").exists()
    msg = P.remove_project(p["id"], recycle=False)
    assert p["id"] not in [x["id"] for x in P.list_projects()]
    assert not records.exists() and Path(p["root"]).exists()
    assert "kept" in msg
    # a risky folder is never sent to the Recycle Bin
    q = make(env, "blank", name="Risky", folder=str(env["tmp"]))
    assert "kept" in P.remove_project(q["id"], recycle=True)
    assert env["tmp"].exists()


def test_open_chat_discussion_with_summary(env):
    p = make(env, "open_chat", name="Chat talk")
    h = env["E"].hub()
    ps = h.state(p["id"])
    ps.reload()
    with pytest.raises(RuntimeError):
        ps.start_discussion("", 2, "claude")  # nothing to discuss yet
    ps.start_discussion("What is the best way to introduce fractions?", 2, "claude")
    end = time.time() + 60
    while time.time() < end and ps.discussion["status"] == "running":
        time.sleep(0.1)
    d = ps.discussion
    assert d["status"] == "done", d
    assert d["file"] and d["file"].startswith("discussion-summary-")
    text = (Path(p["root"]) / d["file"]).read_text()
    assert "Written by Claude Code after 2 rounds" in text
    labels = [m.get("text") for a in ps.project["agents"] for m in ps.transcripts.get(a, []) if m.get("role") == "turn"]
    assert sum(1 for x in labels if x == "Discussion round 2 of 2") == len(ps.project["agents"]), labels
    assert "Summary" in labels


def test_project_recaps(env):
    from aiw import projects as P, recaps
    p = make(env, "course_materials", name="Fractions unit")
    h = env["E"].hub()
    h.start_run(p["id"], "Make a lesson on fractions", [])
    ps = h.state(p["id"])
    wait_run(ps)
    end = time.time() + 30
    while time.time() < end and not P.load(p["id"]).get("recap_file"):
        time.sleep(0.1)
    name = P.load(p["id"])["recap_file"]
    assert name == "Fractions unit.md"
    text = recaps.read(name)
    assert "## Goal" in text and "Updated" in text
    assert not (Path(p["root"]) / "lesson.html").read_text().count("recap")  # the recap turn made no files
    listed = recaps.list_all()
    assert [r["file"] for r in listed] == ["Fractions unit.md"]
    # a new project brings it in; the AIs get it, with names replaced
    (recaps.folder() / name).write_text(text + "\nAsked by Jordan Ellis (jellis@example.edu).\n")
    q = make(env, "course_materials", name="Decimals unit")
    q = P.save(dict(P.load(q["id"]), past=[name])) or P.load(q["id"])
    ctx = "\n".join(env["E"].context_parts(P.load(q["id"])))
    assert "Fractions unit" in ctx and "## Goal" in ctx
    assert "jellis@example.edu" not in ctx
