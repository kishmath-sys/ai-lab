"""The engine: runs a project's flow (relay, discussion, or draft and merge), with checkers that approve or
send work back, choice cards, permission cards, pausing and stopping, usage handoffs, undo points,
checkpoints you can resume from, add-ons, and the app's own checks."""
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

from . import checks as CK
from . import projects as P
from . import settings as S
from . import usage
from .agents import make_agent
from .bus import BUS
from .util import diff_fingerprints, slugify, fingerprint, inside, now_iso, read_json, short, write_json, Throttle

VERDICT_RE = re.compile(r"VERDICT\s*:\s*\**\s*(APPROVE|APPROVED|SEND\s*BACK)", re.I)
CHOICE_RE = re.compile(r"^\s*CHOICE\s*:\s*(.+)$", re.M)
TASK_RE = re.compile(r"^\s*\**\s*TASK\s*:\s*(.+)$", re.M | re.I)
REDO_RE = re.compile(r"^\s*\**\s*REDO\s*:\s*(.+)$", re.M | re.I)
MAX_TEAM_TASKS = 8
FILE_RE = re.compile(r"^=== FILE: (?P<name>[^\r\n]+?) ===[ \t]*\r?\n(?P<body>.*?)^=== END FILE ===[ \t]*$", re.M | re.S)
ACTIVE = {"running", "paused", "needs_you", "finishing"}
DRAFT_ROLES = {"research", "build", "write", "draft", "plan"}
MAX_CHOICES = 3

ROLE_TEXT = {
    "research": "Your step: research. Find the facts, sources and details the next AI needs. Check each source and "
                "drop weak ones. Save your findings with a source list to research-notes.md in the project folder.",
    "plan": "Your step: plan. Lay out the steps, files and decisions for this work in plan.md. Don't build yet.",
    "build": "Your step: build. Make the files the request asks for in the project folder. {hint}",
    "write": "Your step: write. Write what the request asks for and save it in the project folder. {hint}",
    "fix": "Your step: fix. Apply the notes below to the work, then say what you changed.",
    "check": "Your step: check the work of step {target}. Compare it with the request. Open the files and check "
             "them yourself: facts, completeness, and quality. For code, run it.",
    "review": "Your step: review the work of step {target} for quality and correctness. Open the files yourself. "
              "For code, read it and run it.",
    "test": "Your step: run and test the work of step {target}. Run the code and any tests. Try normal and edge "
            "cases. Don't rewrite the work yourself; report what fails.",
    "discuss": "This is round {round} of {rounds} of a discussion between the AIs. Read what the others said. "
               "Add your view: agree or disagree with reasons, and add what's missing. Keep it under 250 words. "
               "Don't build files in this round.",
    "draft": "Your step: write your own complete draft of the result on your own. Save it in the project folder "
             "under drafts/ with your name in the file name. {hint}",
    "merge": "Your step: merge. Read every draft below (the files are in the drafts/ folder). Make one final result "
             "that keeps the best parts of each, and save it in the project folder. {hint}",
    "sign_off": "Your step: read the merged result and the files. Approve it, or send it back with specific fixes.",
    "verdict": "Your step: you checked the work of step {target} but didn't end with a verdict. Give your main "
               "points again briefly, then the verdict.",
    "team_plan": "Your step: lead the team. Split the request into 2 to 8 tasks that different AIs can do at the "
                 "same time without touching each other's files. Give each task to the AI best suited to it. The "
                 "team is: {team}. You may give tasks to yourself too. Don't do the tasks yet. Put each task on its "
                 "own line, exactly like this:\nTASK: short title || AI name || what to do and which files to make\n"
                 "After the task lines, add one sentence on how you will combine the parts.",
    "team_task": "Your step: do your team task, described below. Other AIs are doing the other tasks at the same "
                 "time, so stay inside your task's folder. {hint}",
    "team_combine": "Your step: combine. Every team task is done, each in its own folder under team/. Open the files "
                    "and check them. Fix small problems yourself, then combine the parts into the finished result "
                    "the person asked for, saved in the project folder outside team/. {hint}\nIf a task needs its AI "
                    "to redo it, don't combine yet. Instead write one line per task, like REDO: task number || what "
                    "to fix, and stop there.",
}
CHECK_RULE = ("End your reply with exactly one line: VERDICT: APPROVE or VERDICT: SEND BACK. If you send it back, "
              "list the specific fixes above that line.")


def parse_verdict(text):
    found = VERDICT_RE.findall(text or "")
    if not found:
        return None
    return "send_back" if found[-1].upper().replace(" ", "").startswith("SEND") else "approve"


def parse_tasks(text, labels):
    """TASK: title || AI name || what to do. labels maps agent key to its name. Unknown names get None."""
    tasks = []
    for line in TASK_RE.findall(text or ""):
        parts = [x.strip(" *") for x in line.split("||")]
        if len(parts) < 3 or not parts[0]:
            continue
        who = parts[1].lower()
        key = next((k for k, lab in labels.items() if k in who or lab.lower() in who or (who and who in lab.lower())),
                   None)
        tasks.append({"title": parts[0][:120], "agent": key, "detail": " || ".join(parts[2:]).strip()})
    return tasks[:MAX_TEAM_TASKS]


def parse_redo(text):
    """REDO: task number || what to fix. Returns {number: notes}."""
    out = {}
    for line in REDO_RE.findall(text or ""):
        parts = [x.strip() for x in line.split("||", 1)]
        m = re.match(r"\D*(\d+)", parts[0])
        if m:
            out[int(m.group(1))] = parts[1] if len(parts) > 1 and parts[1] else "Redo this task."
    return out


def parse_choice(text):
    found = CHOICE_RE.findall(text or "")
    if not found:
        return None
    parts = [p.strip() for p in found[-1].split("||") if p.strip()]
    if len(parts) < 3:
        return None
    return {"question": parts[0], "options": parts[1:5]}


def list_file_blocks(text):
    """Names of the files an AI put in its reply as === FILE: name === blocks."""
    return [m.group("name").strip().strip("`\"'") for m in FILE_RE.finditer(text or "")]


def write_retry(target, body, tries=5):
    """Windows can briefly lock a file another program is reading (an undo copy, a virus scan). Try again."""
    for i in range(tries):
        try:
            target.write_text(body, encoding="utf-8")
            return
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(0.2 * (i + 1))


def apply_file_blocks(root, text):
    """Fallback for an AI that can't write files itself: === FILE: name === ... === END FILE ===."""
    written = []
    for m in FILE_RE.finditer(text or ""):
        name = m.group("name").strip().strip("`\"'")
        target = (Path(root) / name)
        if not inside(root, target) or name.startswith((".", "/")):
            continue
        body = m.group("body")
        if body.startswith("```"):
            body = body.split("\n", 1)[1] if "\n" in body else ""
            body = body.rsplit("```", 1)[0]
        target.parent.mkdir(parents=True, exist_ok=True)
        write_retry(target, body)
        written.append(name)
    return written


def context_parts(p, linked_ok=True):
    """Project notes and linked folders, given to every AI at the start of its conversation."""
    out = []
    if (p.get("notes") or "").strip():
        out.append("Standing notes from the person for this project (always follow them):\n" + p["notes"].strip())
    linked = [l["path"] for l in p.get("linked") or [] if l.get("path")] if linked_ok else []
    if linked:
        out.append("Linked folders you may read but must never change, move or delete:\n"
                   + "\n".join(f"- {x}" for x in linked))
    if p.get("past"):
        from . import recaps
        text = recaps.context(p)
        if text:
            out.append(text)
    return out


class Stop(Exception):
    pass


class Skip(Exception):
    pass


# ====================================================================== per-project live state
class ProjectState:
    def __init__(self, hub, pid):
        self.hub = hub
        self.pid = pid
        self.project = P.load(pid)
        self.agents = {}
        self.run = None
        self.batch = None
        self.pending = {}
        self.queued = {}
        self.chat_busy = set()
        self.discussion = None
        self.disc_stop = False
        self._lock = threading.RLock()
        self._save = Throttle(2.0)
        self.transcripts = read_json(P.project_data_dir(pid) / "panels.json", {}) or {}

    def reload(self):
        self.project = P.load(self.pid)
        for a in self.agents.values():
            a.refresh(self.project)
        return self.project

    def agent(self, key):
        with self._lock:
            if key not in self.agents:
                self.agents[key] = make_agent(key, self.hub, self.project)
            return self.agents[key]

    # ---------------------------------------------------------------- panel transcripts
    def add(self, agent, kind, data):
        with self._lock:
            msgs = self.transcripts.setdefault(agent, [])
            if kind == "chunk":
                if msgs and msgs[-1].get("role") == "agent" and msgs[-1].get("open"):
                    msgs[-1]["text"] += data.get("text", "")
                else:
                    msgs.append({"role": "agent", "text": data.get("text", ""), "open": True, "at": now_iso()})
            elif kind == "turn_start":
                msgs.append({"role": "turn", "text": data.get("label", ""), "at": now_iso()})
            elif kind == "turn_end":
                for m in reversed(msgs):
                    if m.get("open"):
                        m["open"] = False
                        break
            elif kind in ("tool", "system", "you", "plan", "error"):
                same = None
                if kind == "tool" and data.get("tool_id"):
                    same = next((m for m in reversed(msgs[-12:]) if m.get("role") == "tool"
                                 and m.get("tool_id") == data.get("tool_id")), None)
                if same is not None:
                    same.update({"status": data.get("status"), "text": data.get("title") or same["text"]})
                elif kind == "tool" and not (data.get("title") or "").strip():
                    pass
                else:
                    item = {"role": kind, "text": data.get("text") or data.get("title") or "", "at": now_iso()}
                    if kind == "tool":
                        item.update(status=data.get("status"), tool_id=data.get("tool_id"))
                    if kind == "plan":
                        item["entries"] = data.get("entries", [])
                    msgs.append(item)
            del msgs[:-400]
        if self._save.ready() or kind in ("turn_end", "you"):
            self.save_transcripts()

    def save_transcripts(self):
        with self._lock:
            write_json(P.project_data_dir(self.pid) / "panels.json", self.transcripts)

    def clear_transcript(self, agent):
        """Clear a panel. Outside a run, the AI also starts a fresh conversation."""
        with self._lock:
            self.transcripts[agent] = []
        self.save_transcripts()
        if self.run and self.run.status in ACTIVE:
            return False  # in a run, Clear only clears the panel
        ag = self.agents.get(agent)
        if not ag or not hasattr(ag, "new_context"):
            return True  # no conversation yet
        if ag.busy or agent in self.chat_busy:
            ag.reset_pending = True  # it's answering right now: start fresh as soon as it finishes
        else:
            ag.new_context()
        return True

    # ---------------------------------------------------------------- cards that wait for you
    def ask(self, agent, kind, title, detail, options):
        pid_ = uuid.uuid4().hex[:10]
        item = {"id": pid_, "agent": agent, "kind": kind, "title": title, "detail": detail, "options": options,
                "event": threading.Event(), "value": None}
        with self._lock:
            self.pending[pid_] = item
        BUS.publish("pending", pid=self.pid, item=self._public_pending(item))
        run = self.run
        while not item["event"].wait(0.5):
            if run and run.stop_flag:
                break
        with self._lock:
            self.pending.pop(pid_, None)
        BUS.publish("pending_done", pid=self.pid, id=pid_)
        return item["value"]

    def save_file_blocks(self, agent_key, text):
        """Files an AI pasted into its reply. Plan only never saves them, Ask me first asks you first."""
        names = list_file_blocks(text)
        if not names:
            return []
        perm = self.project.get("permission", "auto")
        label = S.load()["agents"].get(agent_key, {}).get("label", agent_key)
        shown = ", ".join(names[:8]) + (" and more" if len(names) > 8 else "")
        if perm == "plan":
            self.hub.emit(self.pid, agent_key, "system",
                          text=f"Plan only: the files in this reply were not saved ({shown}).")
            return []
        if perm == "ask":
            choice = self.ask(agent_key, "permission", f"{label} wants to save files",
                              "Files in its reply: " + shown, ["Save them", "Don't save"])
            if choice != "Save them":
                self.hub.emit(self.pid, agent_key, "system", text=f"Not saved: {shown}.")
                return []
        return apply_file_blocks(self.project["root"], text)

    def answer(self, pending_id, value):
        with self._lock:
            item = self.pending.get(pending_id)
        if not item:
            return False
        item["value"] = value
        item["event"].set()
        return True

    @staticmethod
    def _public_pending(item):
        return {k: item[k] for k in ("id", "agent", "kind", "title", "detail", "options")}

    def pending_list(self):
        with self._lock:
            return [self._public_pending(i) for i in self.pending.values()]

    # ---------------------------------------------------------------- your messages to an AI
    def message(self, agent_key, text):
        self.hub.emit(self.pid, agent_key, "you", text=text)
        run = self.run
        if run and run.status in ACTIVE:
            with self._lock:
                self.queued.setdefault(agent_key, []).append(text)
            self.hub.emit(self.pid, agent_key, "system", text="Saved for its next turn in this run.")
            return "queued"
        threading.Thread(target=self._chat_turn, args=(agent_key, text), daemon=True).start()
        return "sent"

    def take_messages(self, agent_key):
        with self._lock:
            return self.queued.pop(agent_key, [])

    def _chat_turn(self, agent_key, text):
        with self._lock:
            if agent_key in self.chat_busy:
                self.queued.setdefault(agent_key, []).append(text)
                return
            self.chat_busy.add(agent_key)
        try:
            self._chat_core(agent_key, f"The person says:\n{text}", "Chat")
        finally:
            with self._lock:
                self.chat_busy.discard(agent_key)
            BUS.publish("agent_state", pid=self.pid, agent=agent_key, state="idle")
            more = self.take_messages(agent_key)
            if more and not (self.run and self.run.status in ACTIVE):
                threading.Thread(target=self._chat_turn, args=(agent_key, "\n\n".join(more)), daemon=True).start()

    def _chat_core(self, agent_key, body, label, save_blocks=True):
        """One open chat turn for one AI. Returns its result."""
        p = self.project
        agent = self.agent(agent_key)
        others = [S.load()["agents"][a]["label"] for a in p["agents"] if a != agent_key]
        prompt = (f"You are {agent.label}, chatting with the person in AI Workspace's open chat. "
                  f"The project folder is {p['root']}; work only inside it. Other AIs that may answer the same "
                  f"question: {', '.join(others) or 'none'}. Answer directly and briefly unless asked for more.\n\n"
                  + "".join(c + "\n\n" for c in context_parts(p)) + body)
        panel = p.get("panels", {}).get(agent_key, {})
        before = fingerprint(p["root"])
        if p.get("addons", {}).get("undo"):
            P.snapshot(p, f"Before {label.lower()}: {agent.label}", agent_key)
        self.hub.emit(self.pid, agent_key, "turn_start", label=label)
        BUS.publish("agent_state", pid=self.pid, agent=agent_key, state="working")
        res = agent.run_turn(prompt, lighter=bool(panel.get("lighter")), thinking=panel.get("thinking") or
                             S.load().get("thinking", "medium"))
        written = self.save_file_blocks(agent_key, res.text) if (res.ok and save_blocks) else []
        changed, _ = diff_fingerprints(before, fingerprint(p["root"]))
        if changed or written:
            P.note_changes(self.pid, sorted(set(changed) | set(written)), agent_key, label)
            BUS.publish("files", pid=self.pid)
        self.hub.emit(self.pid, agent_key, "turn_end")
        if not res.ok:
            self.hub.emit(self.pid, agent_key, "error", text=res.error)
        if getattr(agent, "reset_pending", False):  # you pressed Clear while it was answering
            agent.reset_pending = False
            agent.new_context()
        BUS.publish("usage", usage=usage.snapshot())
        return res

    # ---------------------------------------------------------------- open chat discussion
    def start_discussion(self, topic, rounds, summarizer):
        """The AIs discuss for a number of rounds, then one of them writes a summary that's saved as a file."""
        agents = list(self.project["agents"])
        with self._lock:
            if self.discussion and self.discussion.get("status") == "running":
                raise RuntimeError("A discussion is already going.")
            if self.run and self.run.status in ACTIVE:
                raise RuntimeError("Wait for the run to finish first.")
            if len(agents) < 2:
                raise RuntimeError("A discussion needs at least two AIs in this project.")
            last = {}
            for a in agents:
                m = [x for x in self.transcripts.get(a) or [] if x.get("role") == "agent" and x.get("text")]
                if m:
                    last[a] = m[-1]["text"]
            if not topic and len(last) < 2:
                raise RuntimeError("Type a question first, or ask the AIs something so there are answers to discuss.")
            self.discussion = {"id": uuid.uuid4().hex[:8], "status": "running", "round": 0,
                               "rounds": max(1, min(5, int(rounds or 3))), "speaker": None,
                               "summarizer": summarizer if summarizer in agents else agents[0],
                               "topic": topic, "file": None, "started": now_iso(), "error": None}
            self.disc_stop = False
        threading.Thread(target=self._discuss_main, args=(last,), daemon=True).start()
        return self.discussion

    def _disc_publish(self):
        BUS.publish("discussion", pid=self.pid, discussion=dict(self.discussion))

    def _disc_turn(self, agent_key, body, label, save_blocks=False):
        while True:  # wait if the person is chatting with this AI right now
            if self.disc_stop:
                raise Stop()
            with self._lock:
                if agent_key not in self.chat_busy:
                    self.chat_busy.add(agent_key)
                    break
            time.sleep(0.2)
        try:
            return self._chat_core(agent_key, body, label, save_blocks=save_blocks)
        finally:
            with self._lock:
                self.chat_busy.discard(agent_key)
            BUS.publish("agent_state", pid=self.pid, agent=agent_key, state="idle")

    def _discuss_main(self, last):
        d = self.discussion
        cfg = S.load()
        agents = list(self.project["agents"])
        lab = lambda a: cfg["agents"].get(a, {}).get("label", a)  # noqa: E731
        n = d["rounds"]
        said = []
        try:
            for r in range(1, n + 1):
                for a in agents:
                    if self.disc_stop:
                        raise Stop()
                    d.update(round=r, speaker=a)
                    self._disc_publish()
                    if r == 1 and d["topic"]:
                        body = (f"This is round 1 of {n} of a discussion between the AIs here "
                                f"({', '.join(lab(b) for b in agents)}). The question:\n{d['topic']}\n\n"
                                "Give your answer. Keep it under 250 words, and don't make or change files.")
                    else:
                        others = "\n\n".join(f"{lab(b)} said:\n{short(last[b], 4000)}" for b in agents
                                              if b != a and b in last)
                        body = (f"This is round {r} of {n} of a discussion between the AIs here. Here is what the "
                                f"others said most recently:\n\n{others}\n\nWhere do you agree or disagree, and "
                                "what would you add? Keep it under 200 words, and don't make or change files.")
                    res = self._disc_turn(a, body, f"Discussion round {r} of {n}")
                    if res and res.ok and (res.text or "").strip():
                        last[a] = res.text
                        said.append((r, a, res.text))
            if self.disc_stop:
                raise Stop()
            s = d["summarizer"]
            d.update(round=n, speaker=s, phase="summary")
            self._disc_publish()
            talk = "\n\n".join(f"Round {r}, {lab(a)}:\n{t}" for r, a, t in said) or "(no answers)"
            body = ("The discussion is over, and you are writing its summary for the person. "
                    + (f"The question was:\n{d['topic']}\n\n" if d["topic"] else "")
                    + f"Here is the whole discussion:\n\n{short(talk, 30000)}\n\n"
                    "Write the summary: where the AIs agreed, where they disagreed and why, the recommendation, and "
                    "open questions. Keep it under 500 words. Reply with only the summary, in Markdown.")
            res = self._disc_turn(s, body, "Summary")
            if res and res.ok and (res.text or "").strip():
                fname = f"discussion-summary-{time.strftime('%Y-%m-%d-%H%M%S')}.md"
                title = f"# Discussion summary\n\nWritten by {lab(s)} after {n} round{'s' if n != 1 else ''}.\n\n"
                write_retry(Path(self.project["root"]) / fname, title + res.text.strip() + "\n")
                P.note_changes(self.pid, [fname], s, "Discussion summary")
                BUS.publish("files", pid=self.pid)
                d["file"] = fname
                d["summary"] = res.text.strip()
                self.queue_recap(f"An open chat discussion finished ({n} rounds). "
                                 + (f"Question: {d['topic']}\n" if d["topic"] else "")
                                 + f"Summary saved as {fname}:\n{short(res.text, 4000)}")
            else:
                d["error"] = f"{lab(s)} couldn't write the summary."
            d["status"] = "done"
        except Stop:
            d["status"] = "stopped"
        except Exception as exc:  # keep the window informed
            d["status"] = "failed"
            d["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            d["speaker"] = None
            d["finished"] = now_iso()
            self.save_transcripts()
            self._disc_publish()

    # ---------------------------------------------------------------- project recap
    def queue_recap(self, happened):
        """Update this project's recap in the background after a run, batch or discussion."""
        if not self.project.get("addons", {}).get("recap", True):
            return
        threading.Thread(target=self._recap_main, args=(happened,), daemon=True).start()

    def _recap_main(self, happened):
        from . import recaps
        p = self.project
        key = recaps.writer(p)
        if not key:
            return
        end = time.time() + 600
        while True:  # wait until that AI is free
            with self._lock:
                ag = self.agent(key)
                if key not in self.chat_busy and not ag.busy and not (self.run and self.run.status in ACTIVE):
                    self.chat_busy.add(key)
                    break
            if time.time() > end:
                return
            time.sleep(0.5)
        saved = (getattr(ag, "session_id", None), getattr(ag, "applied", None))
        try:
            current = recaps.read(p["recap_file"]) if p.get("recap_file") else ""
            ag.new_context()  # a side task in its own conversation
            ag.side_task = True
            self.hub.emit(self.pid, key, "turn_start", label="Project recap")
            BUS.publish("agent_state", pid=self.pid, agent=key, state="working")
            res = ag.run_turn(recaps.prompt(p, current, happened), lighter=True,
                              thinking=S.load().get("thinking", "medium"))
            self.hub.emit(self.pid, key, "turn_end")
            if res.ok and (res.text or "").strip() and P.load(self.pid):  # skip if the project was removed meanwhile
                name = recaps.save(p, res.text)
                if p.get("recap_file") != name:
                    P.save(dict(P.load(self.pid), recap_file=name))
                    self.reload()
                self.hub.emit(self.pid, key, "system", text=f"Updated the project recap: Recaps/{name}")
                BUS.publish("recaps", pid=self.pid)
            elif not res.ok:
                self.hub.emit(self.pid, key, "system", text=f"Couldn't update the project recap: {short(res.error, 300)}")
        except Exception as exc:  # a recap must never disturb the work
            self.hub.emit(self.pid, key, "system", text=f"Couldn't update the project recap: {exc}")
        finally:
            ag.side_task = False
            if getattr(ag, "reset_pending", False):  # you pressed Clear meanwhile: stay fresh
                ag.reset_pending = False
                ag.new_context()
            else:
                ag.session_id = saved[0]
                if hasattr(ag, "applied"):
                    ag.applied = saved[1]
            with self._lock:
                self.chat_busy.discard(key)
            BUS.publish("agent_state", pid=self.pid, agent=key, state="idle")
            self.save_transcripts()

    def stop_discussion(self):
        self.disc_stop = True
        d = self.discussion
        if d and d.get("status") == "running" and d.get("speaker"):
            self.stop_agent(d["speaker"])

    def stop_agent(self, agent_key):
        a = self.agents.get(agent_key)
        if a:
            a.cancel()

    def public(self):
        return {"project": self.project, "transcripts": self.transcripts, "pending": self.pending_list(),
                "run": self.run.public() if self.run else last_run_summary(self.pid),
                "batch": self.batch.public() if self.batch else last_batch(self.pid),
                "busy": [k for k, a in self.agents.items() if a.busy] + list(self.chat_busy),
                "queued": {k: len(v) for k, v in self.queued.items()},
                "discussion": dict(self.discussion) if self.discussion else None}


def runs_dir(pid):
    d = P.project_data_dir(pid) / "runs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def last_run_summary(pid):
    best = None
    for d in runs_dir(pid).iterdir():
        st = read_json(d / "state.json")
        if st and (best is None or st.get("started", "") > best.get("started", "")):
            best = st
    return best


# ====================================================================== a run
class Run:
    def __init__(self, ps, request, flow=None, state=None, attachments=None, item=None, batch_id=None):
        self.ps = ps
        self.pid = ps.pid
        st = state or {}
        self.id = st.get("id") or time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
        self.item = st.get("item") or item
        self.batch_id = st.get("batch_id") or batch_id
        self.usage = dict(st.get("usage_chars") or {})
        self.usage_report = st.get("usage")
        self.codex_before = st.get("codex_before")
        self.done_event = threading.Event()
        self.request = st.get("request", request)
        self.flow = st.get("flow") or flow or dict(ps.project["flow"])
        self.attachments = st.get("attachments", attachments or [])
        self.status = "running"
        self.phase = st.get("phase", "main")
        self.step_index = st.get("step_index", 0)
        self.tries = {int(k): v for k, v in (st.get("tries") or {}).items()}
        self.history = st.get("history", [])
        self.started = st.get("started", now_iso())
        self.finished = None
        self.verdict = None
        self.checks = None
        self.notes = st.get("notes", [])
        self.changed = set(st.get("changed", []))
        self.tests_before = st.get("tests_before")
        self.handoffs = st.get("handoffs", {})
        self.out_of_usage = set(st.get("out_of_usage", []))
        self.sendback = st.get("sendback", {})
        self.team = st.get("team") or []
        self.current = None
        self.paused = False
        self.agent_paused = set()
        self.stop_flag = False
        self.seen = {}
        self.error = None
        self.resumed = bool(state)

    # ---------------------------------------------------------------- record keeping
    def public(self):
        return {"id": self.id, "status": self.status, "phase": self.phase, "step_index": self.step_index,
                "tries": self.tries, "flow": self.flow, "request": self.request, "started": self.started,
                "finished": self.finished, "verdict": self.verdict, "checks": self.checks, "notes": self.notes,
                "current": self.current, "handoffs": self.handoffs, "paused": self.paused,
                "agent_paused": sorted(self.agent_paused), "error": self.error,
                "history": [{k: h.get(k) for k in ("n", "agent", "role", "label", "files", "verdict", "at", "kind",
                                                     "try", "lighter")} for h in self.history],
                "max_tries": self.flow.get("max_tries", 3), "item": self.item, "batch_id": self.batch_id,
                "usage": self.usage_report, "team": self.team}

    def save(self):
        data = self.public()
        data.update({"history": self.history, "changed": sorted(self.changed), "tests_before": self.tests_before,
                     "out_of_usage": sorted(self.out_of_usage), "sendback": self.sendback,
                     "attachments": self.attachments, "usage_chars": self.usage,
                     "codex_before": self.codex_before})
        write_json(runs_dir(self.pid) / self.id / "state.json", data)
        BUS.publish("run", pid=self.pid, run=self.public())

    def note(self, text, level="info"):
        self.notes.append({"text": text, "level": level, "at": now_iso()})
        BUS.publish("notice", pid=self.pid, text=text, level=level)

    # ---------------------------------------------------------------- control
    def start(self):
        threading.Thread(target=self._main, daemon=True).start()

    def stop(self):
        self.stop_flag = True
        for a in list(self.ps.agents.values()):
            if a.busy:
                a.cancel()

    def _check_stop(self):
        if self.stop_flag:
            raise Stop()

    def _wait_unpaused(self, agent_key=None):
        shown = False
        while self.paused or (agent_key and agent_key in self.agent_paused):
            self._check_stop()
            if not shown:
                self.status = "paused"
                self.save()
                shown = True
            time.sleep(0.4)
        if shown:
            self.status = "running"
            self.save()

    def needs_you(self, message, options, agent="run"):
        self.status = "needs_you"
        self.current = {"agent": agent, "label": message}
        self.save()
        choice = self.ps.ask(agent, "needs", "This run needs you", message, options)
        self._check_stop()
        if choice is None or choice.startswith("Stop"):
            self.stop_flag = True
            raise Stop()
        self.status = "running"
        self.save()
        return choice

    # ---------------------------------------------------------------- main
    def _main(self):
        p = self.ps.project
        try:
            for a in p["agents"]:  # a batch item with private details: the original stays out of reach
                self.ps.agent(a).block_linked = bool(self.item and self.item.get("private"))
            if not self.resumed:
                for a in p["agents"]:
                    ag = self.ps.agent(a)
                    if hasattr(ag, "new_context"):
                        ag.new_context()
                if "tamper" in (p.get("checks") or []):
                    self.tests_before = CK.hash_tests(p["root"])
                self.codex_before = usage.codex_live() if "codex" in p["agents"] else None
            else:
                self.note("Resumed from the last saved step.")
            self.save()
            mode = self.flow.get("mode", "relay")
            if mode == "discussion":
                self._discussion()
            elif mode == "draft_merge":
                self._draft_merge()
            elif mode == "team":
                self._team()
            else:
                self._relay()
            self._finish()
            if not self.batch_id:
                self.ps.queue_recap(self._recap_note())
        except Stop:
            self.status = "stopped"
            self.current = None
            self.note("Run stopped. You can resume it from the last finished step.")
            self.save()
        except Exception as exc:  # keep the window informed instead of failing silently
            self.status = "failed"
            self.error = f"{type(exc).__name__}: {exc}"
            self.note(f"Something went wrong: {self.error}", "error")
            self.save()
        finally:
            try:
                self.usage_report = self._usage_report()
                self.save()
            except Exception:
                pass
            self.ps.save_transcripts()
            BUS.publish("files", pid=self.pid)
            BUS.publish("usage", usage=usage.snapshot())
            self.done_event.set()

    def _recap_note(self):
        lines = [f"A run finished. Request: {short(self.request, 2000)}",
                 f"Flow: {self.flow.get('mode', 'relay')}. Result of the app's checks: {self.verdict or 'none'}.",
                 "Files made or changed: " + (", ".join(sorted(self.changed)[:40]) or "none")]
        for h in self.history[-4:]:
            if h.get("agent") != "you":
                lines.append(f"{h.get('label')}: {short(h.get('text') or '', 700)}")
        return "\n".join(lines)

    def _usage_report(self):
        """Roughly how much of each AI's 5-hour window this run used."""
        cfg = S.load()
        out = {}
        for agent, chars in self.usage.items():
            out[agent] = {"pct": round(chars / usage.rate(agent, cfg), 1), "live": False, "chars": chars}
        if "codex" in out and self.codex_before:
            after = usage.codex_live()
            b, a = (self.codex_before or {}).get("five_h") or {}, (after or {}).get("five_h") or {}
            if b.get("left") is not None and a.get("left") is not None and \
                    abs((a.get("resets_at") or 0) - (b.get("resets_at") or 0)) < 600:
                out["codex"].update(pct=round(max(0.0, b["left"] - a["left"]), 1), live=True)
        return out

    # ---------------------------------------------------------------- relay
    def _relay(self):
        steps = self.flow.get("steps") or []
        max_tries = int(self.flow.get("max_tries", 3))
        while self.step_index < len(steps):
            self._check_stop()
            i = self.step_index
            step = steps[i]
            role = step.get("role", "build")
            target = None
            if role in P.CHECK_ROLES:
                target = next((j for j in range(i - 1, -1, -1) if steps[j].get("role") not in P.CHECK_ROLES), None)
            try:
                res, agent_key = self._turn(step["agent"], role, i, target=target, lighter=step.get("lighter"))
            except Skip:
                self.note(f"Skipped step {i + 1}.")
                self.step_index += 1
                self.save()
                continue
            if role in P.CHECK_ROLES and target is not None:
                verdict, res = self._verdict(agent_key, res, i, target)
                self.history[-1]["verdict"] = verdict
                if verdict == "send_back":
                    self.tries[i] = self.tries.get(i, 0) + 1
                    if self.tries[i] >= max_tries:
                        choice = self.needs_you(
                            f"The checker sent the work back {self.tries[i]} times. What next?",
                            ["Accept the work as it is", "One more try", "Stop the run"])
                        if choice.startswith("Accept"):
                            self.step_index += 1
                            self.save()
                            continue
                        self.tries[i] -= 1
                    self.sendback[str(target)] = res.text
                    self.note(f"Sent back to step {target + 1}. Try {self.tries[i] + 1} of {max_tries}.")
                    self.step_index = target
                    self.save()
                    continue
                self.sendback.pop(str(target), None)
            self.step_index += 1
            self.save()

    # ---------------------------------------------------------------- discussion
    def _discussion(self):
        agents = list(self.ps.project["agents"])
        rounds = int(self.flow.get("rounds", 3))
        total = rounds * len(agents)
        while self.step_index < total:
            self._check_stop()
            r, j = divmod(self.step_index, len(agents))
            try:
                self._turn(agents[j], "discuss", self.step_index, round_=(r + 1, rounds))
            except Skip:
                pass
            self.step_index += 1
            self.save()
        builder = self.flow.get("builder") or agents[0]
        checker = next((a for a in agents if a != builder), None)
        self._build_and_check(builder, checker, total, "build")

    def _build_and_check(self, builder, checker, base_index, build_role):
        max_tries = int(self.flow.get("max_tries", 3))
        while True:
            self._check_stop()
            if self.phase in ("main", "build"):
                self.phase = "build"
                try:
                    self._turn(builder, build_role if not self.sendback.get("final") else "fix", base_index)
                except Skip:
                    pass
                self.phase = "check"
                self.save()
            if not checker:
                return
            res, used = self._turn(checker, "check", base_index + 1, target=base_index)
            verdict, res = self._verdict(used, res, base_index + 1, base_index)
            self.history[-1]["verdict"] = verdict
            if verdict != "send_back":
                return
            self.tries[base_index] = self.tries.get(base_index, 0) + 1
            if self.tries[base_index] >= max_tries:
                choice = self.needs_you(f"The checker sent the work back {self.tries[base_index]} times. What next?",
                                        ["Accept the work as it is", "One more try", "Stop the run"])
                if choice.startswith("Accept"):
                    return
                self.tries[base_index] -= 1
            self.sendback["final"] = res.text
            self.phase = "build"
            self.save()

    # ---------------------------------------------------------------- draft and merge
    def _draft_merge(self):
        agents = list(self.ps.project["agents"])
        merger = self.flow.get("merger") or agents[0]
        max_tries = int(self.flow.get("max_tries", 3))
        if self.phase in ("main", "drafts"):
            self.phase = "drafts"
            self.save()
            self._parallel([(a, "draft", 0) for a in agents])
            self.phase = "merge"
            self.save()
        while True:
            self._check_stop()
            if self.phase == "merge":
                role = "fix" if self.sendback.get("final") else "merge"
                self._turn(merger, role, 1)
                self.phase = "signoff"
                self.save()
            others = [a for a in agents if a != merger]
            results = self._parallel([(a, "sign_off", 2) for a in others], target=1)
            labels = S.load()["agents"]
            final, missing = [], []
            for a, r in results:
                while r is None:  # this reviewer failed or was skipped: never count that as approval
                    choice = self.needs_you(f"{labels[a]['label']} couldn't review the merged result.",
                                            ["Ask it again", "Go on without its sign-off", "Stop the run"], agent=a)
                    if choice.startswith("Go on"):
                        break
                    try:
                        r, _used = self._turn(a, "sign_off", 2, target=1)
                    except Skip:
                        r = None
                if r is None:
                    missing.append(a)
                    continue
                v, r = self._verdict(a, r, 2, 1)
                final.append((a, v, r))
            backs = [(a, r) for a, v, r in final if v == "send_back"]
            if not backs:
                if missing:
                    self.note("Signed off: " + (", ".join(labels[a]["label"] for a, _v, _r in final) or "nobody")
                              + ". Not reviewed: " + ", ".join(labels[a]["label"] for a in missing) + ".", "warn")
                else:
                    self.note("Every AI signed off on the merged result.")
                return
            self.tries[1] = self.tries.get(1, 0) + 1
            if self.tries[1] >= max_tries:
                choice = self.needs_you(f"The merged result was sent back {self.tries[1]} times. What next?",
                                        ["Accept the work as it is", "One more try", "Stop the run"])
                if choice.startswith("Accept"):
                    return
                self.tries[1] -= 1
            self.sendback["final"] = "\n\n".join(f"{S.load()['agents'][a]['label']} said:\n{r.text}" for a, r in backs)
            self.phase = "merge"
            self.save()

    # ---------------------------------------------------------------- team mode
    def _team(self):
        """A leader splits the job into tasks, the team works on them at the same time, the leader combines."""
        p = self.ps.project
        cfg = S.load()
        agents = list(p["agents"])
        leader = self.flow.get("leader") if self.flow.get("leader") in agents else agents[0]
        labels = {a: cfg["agents"][a]["label"] for a in agents}
        max_tries = int(self.flow.get("max_tries", 3))
        if self.phase in ("main", "plan"):
            self.phase = "plan"
            self.save()
            tasks, extra = [], ""
            for _attempt in range(2):
                res, _used = self._turn(leader, "team_plan", 0, extra=extra)
                tasks = parse_tasks(res.text, labels)
                if tasks:
                    break
                extra = "Your last reply had no TASK lines. Reply again with the TASK lines, one per task."
            if not tasks:
                choice = self.needs_you(f"{labels[leader]} didn't split the job into tasks. What next?",
                                        [f"Let {labels[leader]} do the whole job", "Stop the run"], agent=leader)
                if choice.startswith("Stop"):
                    raise Stop()
                tasks = [{"title": "The whole job", "agent": leader, "detail": "Do everything the request asks."}]
            members = [a for a in agents if a != leader] or [leader]
            for i, t in enumerate(tasks):
                t["agent"] = t["agent"] or members[i % len(members)]
                t.update(n=i + 1, status="waiting", notes="",
                         folder=f"team/{i + 1:02d}-{slugify(t['title'], 'task').replace(' ', '-').lower()}")
            self.team = tasks
            self.note(f"{labels[leader]} split the job into {len(tasks)} tasks.")
            self.phase = "work"
            self.save()
        for t in self.team:  # after a resume, unfinished tasks start over
            if t["status"] == "working":
                t["status"] = "waiting"
        while True:
            self._check_stop()
            if self.phase == "work":
                self._team_work()
                self.phase = "combine"
                self.save()
            res, _used = self._turn(leader, "team_combine", 1)
            redo = {n: why for n, why in parse_redo(res.text).items() if any(t["n"] == n for t in self.team)}
            if not redo:
                self.note(f"{labels[leader]} combined the team's work.")
                return
            self.tries[1] = self.tries.get(1, 0) + 1
            if self.tries[1] >= max_tries:
                choice = self.needs_you(f"Tasks were sent back {self.tries[1]} times. What next?",
                                        ["Accept the work as it is", "One more try", "Stop the run"], agent=leader)
                if choice.startswith("Accept"):
                    return
                if choice.startswith("Stop"):
                    raise Stop()
                self.tries[1] -= 1
            for t in self.team:
                if t["n"] in redo:
                    t.update(status="waiting", notes=redo[t["n"]])
            self.note(f"{labels[leader]} sent {len(redo)} task(s) back to be redone.")
            self.phase = "work"
            self.save()

    def _team_work(self):
        by_agent = {}
        for t in self.team:
            if t["status"] != "done":
                by_agent.setdefault(t["agent"], []).append(t)

        def work(agent_key, tasks):
            for t in tasks:
                if self.stop_flag:
                    return
                t["status"] = "working"
                self.save()
                try:
                    self._turn(agent_key, "team_task", 2, task=t)
                    t["status"] = "done"
                except Skip:
                    t["status"] = "skipped"
                except Stop:
                    t["status"] = "waiting"
                    return
                except Exception as exc:
                    t["status"] = "failed"
                    self.note(f"Task {t['n']} failed: {exc}", "error")
                self.save()

        threads = [threading.Thread(target=work, args=(a, ts), daemon=True) for a, ts in by_agent.items()]
        for th in threads:
            th.start()
        for th in threads:
            th.join()
        self._check_stop()

    def _verdict(self, checker, res, idx, target):
        """approve or send_back. No verdict gets one more ask; still none, and the person decides."""
        verdict = parse_verdict(res.text if res else "")
        if verdict:
            return verdict, res
        name = S.load()["agents"].get(checker, {}).get("label", checker)
        self.note(f"{name} gave no clear approve or send back, so it was asked once more.", "warn")
        try:
            res2, _used = self._turn(checker, "verdict", idx, target=target)
            verdict = parse_verdict(res2.text)
            if verdict:
                return verdict, res2
            res = res2
        except Skip:
            pass
        choice = self.needs_you(f"{name} still didn't say whether it approves the work. What should the run do?",
                                ["Treat it as approved", "Treat it as sent back", "Stop the run"], agent=checker)
        return ("approve" if choice.endswith("approved") else "send_back"), res

    def _parallel(self, jobs, target=None):
        results = {}

        def work(agent_key, role, idx):
            try:
                res, used = self._turn(agent_key, role, idx, target=target)
                results[agent_key] = res
            except (Skip, Stop):
                results[agent_key] = None
            except Exception as exc:
                self.note(f"{agent_key}: {exc}", "error")
                results[agent_key] = None

        threads = [threading.Thread(target=work, args=job, daemon=True) for job in jobs]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self._check_stop()
        return [(a, results.get(a)) for a, _r, _i in jobs]

    # ---------------------------------------------------------------- one AI turn
    def _turn(self, agent_key, role, idx, target=None, lighter=None, round_=None, task=None, extra=""):
        p = self.ps.project
        cfg = S.load()
        addons = p.get("addons", {})
        key = self.handoffs.get(agent_key, agent_key)
        if lighter is None:
            lighter = False
        if addons.get("lighter_drafts") and role in DRAFT_ROLES:
            lighter = True
        panel = p.get("panels", {}).get(key, {})
        if panel.get("lighter"):
            lighter = True
        choices = 0
        while True:
            self._check_stop()
            self._wait_unpaused(key)
            agent = self.ps.agent(key)
            label = f"Task {task['n']}: {task['title']}" if task else self._label(idx, role, key, round_)
            est = usage.snapshot(cfg).get(key, {})
            if est.get("low"):
                self.ps.hub.emit(self.pid, key, "system",
                                 text=f"{agent.label} is running low (about {est['five_h'].get('left')}% left).")
            prompt = self._prompt(key, role, idx, target, round_, extra, task)
            undo_id = P.snapshot(p, label, key) if addons.get("undo") else None
            before = fingerprint(p["root"])
            self.current = {"agent": key, "label": label, "role": role,
                            "try": self.tries.get(idx, 0) + 1 if target is None else None}
            self.status = "running"
            self.save()
            self.ps.hub.emit(self.pid, key, "turn_start", label=label)
            BUS.publish("agent_state", pid=self.pid, agent=key, state="working")
            res = agent.run_turn(prompt, lighter=lighter, thinking=panel.get("thinking") or cfg.get("thinking", "medium"))
            self.usage[key] = self.usage.get(key, 0) + len(prompt) + len(res.text or "")
            self.ps.hub.emit(self.pid, key, "turn_end")
            BUS.publish("agent_state", pid=self.pid, agent=key, state="idle")
            written = self.ps.save_file_blocks(key, res.text) if res.text else []
            changed, removed = diff_fingerprints(before, fingerprint(p["root"]))
            changed = sorted(set(changed) | set(written))
            if changed:
                P.note_changes(self.pid, changed, key, label)
                self.changed |= set(changed)
                BUS.publish("files", pid=self.pid)
            BUS.publish("usage", usage=usage.snapshot())
            if res.note:
                self.note(res.note, "warn")
            entry = {"n": len(self.history) + 1, "agent": key, "role": role, "label": label, "text": res.text,
                     "files": changed, "removed": removed, "at": now_iso(), "kind": res.kind, "undo": undo_id,
                     "lighter": bool(lighter), "step": idx}
            if res.ok:
                self.history.append(entry)
                self.save()
                choice = parse_choice(res.text)
                if choice and choices < MAX_CHOICES:
                    choices += 1
                    self.status = "needs_you"
                    self.save()
                    answer = self.ps.ask(key, "choice", choice["question"], "", choice["options"])
                    self._check_stop()
                    if answer is None:
                        raise Stop()
                    self.history.append({"n": len(self.history) + 1, "agent": "you", "role": "choice",
                                         "label": "Your choice", "text": f"{choice['question']} You chose: {answer}",
                                         "files": [], "at": now_iso(), "kind": "ok", "step": idx})
                    extra = f"The person answered your question. {choice['question']} Answer: {answer}. " \
                            f"Continue your step with that."
                    continue
                return res, key
            self.ps.hub.emit(self.pid, key, "error", text=res.error or res.kind)
            if res.kind == "stopped" and self.stop_flag:
                raise Stop()
            if res.kind == "limit":
                if cfg.get("lighter_before_handoff") and not lighter:
                    lighter = True
                    self.note(f"{agent.label} hit a usage limit. Trying its lighter model first.", "warn")
                    continue
                backup = cfg.get("backups", {}).get(key)
                if cfg.get("auto_handoff") and backup and backup != key and backup in p["agents"] and \
                        backup not in self.out_of_usage:
                    self.out_of_usage.add(key)
                    for k, v in list(self.handoffs.items()):
                        if v == key:
                            self.handoffs[k] = backup
                    self.handoffs[agent_key] = backup
                    blabel = cfg["agents"][backup]["label"]
                    self.note(f"{agent.label} ran out of usage. Its turn moved to {blabel}, and the run keeps going.",
                              "warn")
                    key = backup
                    panel = p.get("panels", {}).get(key, {})
                    continue
                msg = f"{agent.label} is out of usage and no backup is free. Wait for it to reset, then retry."
            elif res.kind == "stopped":
                msg = f"You stopped {agent.label}."
            else:
                msg = f"{agent.label} couldn't finish this step.\n{short(res.error, 900)}"
            choice = self.needs_you(msg, ["Retry this step", "Skip this step", "Stop the run"], agent=key)
            if choice.startswith("Skip"):
                raise Skip()

    def _label(self, idx, role, key, round_):
        name = S.load()["agents"][key]["label"]
        role_label = P.ROLE_LABELS.get(role, role.title())
        if round_:
            return f"Round {round_[0]} of {round_[1]}: {name}"
        again = self.sendback.get(str(idx)) or (role in ("fix", "merge") and self.sendback.get("final"))
        return f"Step {idx + 1} {role_label}" + (" (fixing what was sent back)" if again else "")

    # ---------------------------------------------------------------- the prompt
    def _prompt(self, key, role, idx, target, round_, extra, task=None):
        p = self.ps.project
        cfg = S.load()
        agent = self.ps.agent(key)
        label = cfg["agents"][key]["label"]
        others = [cfg["agents"][a]["label"] for a in p["agents"] if a != key]
        perm = {"auto": "You may create and change files and run commands inside the project folder without asking.",
                "ask": "You must get the person's approval before changing files or running commands.",
                "plan": "This project is plan only: read and research, but don't change files."}[p.get("permission", "auto")]
        token = getattr(agent, "session_id", None)
        last = self.seen.get(key)
        start = last[1] if last and token and last[0] == token else 0
        entries = [h for h in self.history[start:]]
        hist = []
        for h in entries:
            who = "The person" if h["agent"] == "you" else cfg["agents"].get(h["agent"], {}).get("label", h["agent"])
            files = f"\nFiles changed: {', '.join(h['files'][:20])}" if h.get("files") else ""
            hist.append(f"--- {h['label']}: {who} ---\n{short(h['text'], 7000)}{files}")
        self.seen[key] = (token, len(self.history))
        hint = p.get("hint", "")
        role_text = ROLE_TEXT.get(role, ROLE_TEXT["build"]).format(
            hint=hint, target=(target + 1) if target is not None else "", round=round_[0] if round_ else "",
            rounds=round_[1] if round_ else "", team=", ".join(cfg["agents"][a]["label"] for a in p["agents"]))
        parts = [
            f"You are {label}, one of several AIs taking turns on one project in AI Workspace. "
            f"Other AIs here: {', '.join(others) or 'none'}.",
            f"Project folder (your working folder): {p['root']}\nWork only inside this folder. {perm}",
        ]
        if start == 0:
            parts.extend(context_parts(p, linked_ok=not (self.item and self.item.get("private"))))
            parts.append(f"The request from the person:\n{self.request}")
            if self.item:
                it = self.item
                parts.append(f"This run is one item of a batch. Item: {it['name']}."
                             + (f" Its source file: {it['ref']}" if it.get("ref") else "")
                             + f"\nSave everything for this item in the folder '{it['outdir']}' inside the project "
                             f"folder, and nowhere else.")
            if self.attachments:
                parts.append("Files the person attached are in the project folder: "
                             + ", ".join(a["saved_as"] for a in self.attachments if a.get("saved_as")))
        if hist:
            parts.append(("Work so far:\n" if start == 0 else "New since your last turn:\n") + "\n\n".join(hist))
        notes = self.sendback.get(str(idx)) or (self.sendback.get("final") if role in ("fix", "build", "merge") else None)
        if notes:
            parts.append(f"The checker sent this back. Fix these points:\n{short(notes, 6000)}")
        msgs = self.ps.take_messages(key)
        if msgs:
            parts.append("Message from the person while you were working:\n" + "\n".join(msgs))
        if extra:
            parts.append(extra)
        if task:
            parts.append(f"Your task ({task['n']} of {len(self.team)}): {task['title']}\n{task['detail']}\n"
                         f"Save everything for this task in the folder '{task['folder']}' inside the project folder, "
                         f"and nowhere else.")
            if task.get("notes"):
                parts.append(f"The leader sent this task back. Fix these points:\n{short(task['notes'], 4000)}")
        if role == "team_combine" and self.team:
            parts.append("The tasks:\n" + "\n".join(
                f"{t['n']}. {t['title']} ({cfg['agents'][t['agent']]['label']}, {t['status']}): folder {t['folder']}"
                for t in self.team))
        parts.append(role_text)
        rules = ["Rules for your reply:",
                 "- Do the work with your own tools and save files directly in the project folder. If you can't "
                 "write files, put each whole file in a block that starts with a line '=== FILE: name ===' and ends "
                 "with a line '=== END FILE ==='.",
                 "- Keep your written reply short: what you did, what's left, and which files you changed.",
                 "- If you truly need the person to decide something before you can go on, end with one line like: "
                 "CHOICE: your question || first option || second option (two to four options), and stop there."]
        if role in P.CHECK_ROLES:
            rules.append("- " + CHECK_RULE)
        parts.append("\n".join(rules))
        return "\n\n".join(parts)

    # ---------------------------------------------------------------- finishing
    def _finish(self):
        p = self.ps.project
        self.status = "finishing"
        self.current = {"agent": "run", "label": "Running checks and add-ons"}
        self.save()
        if p.get("addons", {}).get("word_copy"):
            from .wordcopy import make_word_copy
            for rel in sorted(self.changed):
                low = rel.lower()
                if low.endswith((".html", ".htm", ".md")) and not low.startswith(("drafts/", "inputs/")) \
                        and "research-notes" not in low and not low.endswith("plan.md"):
                    try:
                        dest = make_word_copy(Path(p["root"]) / rel)
                        new_rel = Path(dest).relative_to(p["root"]).as_posix()
                        self.changed.add(new_rel)
                        P.note_changes(self.pid, [new_rel], "run", "Word copy add-on")
                        self.note(f"Word copy made: {Path(dest).name}")
                    except Exception as exc:
                        self.note(f"No Word copy for {rel}: {exc}", "warn")
        self.checks = CK.run_checks(p, self.id, sorted(self.changed), self.tests_before)
        self.verdict = self.checks["verdict"]
        self.status = "done"
        self.finished = now_iso()
        self.current = None
        self.save()
        BUS.publish("notice", pid=self.pid, text=f"Run finished: {self.verdict}", level="done")


# ====================================================================== batch runs
def batches_dir(pid):
    d = P.project_data_dir(pid) / "batches"
    d.mkdir(parents=True, exist_ok=True)
    return d


def batch_items(project, source):
    """The items a batch works through: each file in a linked folder, or each line of a list."""
    import fnmatch
    source = source or {}

    def slugify(name, fallback):
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", str(name)).strip(" .")
        return name[:60].strip(" .") or fallback
    names = []
    if source.get("kind") == "folder":
        folder = Path(source.get("folder", ""))
        linked = [Path(l["path"]).resolve() for l in project.get("linked") or []]
        if folder.resolve() not in linked:
            raise ValueError("Link that folder to the project first.")
        patterns = [x.strip() for x in (source.get("pattern") or "*").replace(";", ",").split(",") if x.strip()]
        for f in sorted(folder.iterdir(), key=lambda x: x.name.lower()):
            if f.is_file() and not f.name.startswith(("~$", ".")) and any(fnmatch.fnmatch(f.name.lower(), pat.lower())
                                                                          for pat in patterns):
                names.append((f.stem, str(f)))
    else:
        for line in (source.get("items") or "").splitlines() if isinstance(source.get("items"), str) \
                else source.get("items") or []:
            if line.strip():
                names.append((line.strip(), None))
    if not names:
        raise ValueError("The batch has no items. Check the folder and file types, or the list.")
    seen = set()
    items = []
    for i, (name, path) in enumerate(names[:200]):
        slug = slugify(name, f"item {i + 1}")
        while slug.lower() in seen:
            slug += " 2"
        seen.add(slug.lower())
        items.append({"n": i + 1, "name": name, "path": path, "status": "pending", "run_id": None, "verdict": None,
                      "usage": None, "outdir": f"batch-output/{slug}"})
    return items


class Batch:
    def __init__(self, ps, request=None, source=None, state=None):
        st = state or {}
        self.ps = ps
        self.pid = ps.pid
        self.id = st.get("id") or "batch-" + time.strftime("%Y%m%d-%H%M%S")
        self.request = st.get("request", request)
        self.source = st.get("source", source)
        self.items = st.get("items") or batch_items(ps.project, source)
        self.started = st.get("started", now_iso())
        self.finished = None
        self.status = "running"
        self.stop_flag = False

    def public(self):
        done = sum(1 for i in self.items if i["status"] == "done")
        return {"id": self.id, "status": self.status, "request": self.request, "items": self.items,
                "done": done, "total": len(self.items), "started": self.started, "finished": self.finished,
                "source": self.source}

    def save(self):
        write_json(batches_dir(self.pid) / f"{self.id}.json", self.public())
        BUS.publish("batch", pid=self.pid, batch=self.public())

    def start(self):
        threading.Thread(target=self._main, daemon=True).start()

    def stop(self):
        self.stop_flag = True
        if self.ps.run and self.ps.run.status in ACTIVE:
            self.ps.run.stop()

    def _prepare(self, item):
        """Privacy check on the item's file. If private details are found, the AIs get a copy with them replaced."""
        p = self.ps.project
        if not item.get("path"):
            return None
        if not p.get("addons", {}).get("privacy"):
            return item["path"]
        from . import privacy
        scan = privacy.scan_attachment(item["path"])
        if not scan["findings"]:
            item["privacy"] = scan["summary"] if not scan["scannable"] else ""
            return item["path"]
        text = privacy.extract_text(item["path"]) or ""
        dest = Path(p["root"]) / "inputs" / "batch" / (Path(item["path"]).stem + " (private details replaced).txt")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(privacy.apply(text, scan["findings"], {}, True), encoding="utf-8")
        item["privacy"] = scan["summary"] + ". The AIs got a copy with them replaced and can't read the linked folders."
        item["private"] = True
        return dest.relative_to(p["root"]).as_posix()

    def _main(self):
        ps = self.ps
        try:
            self.save()
            for item in self.items:
                if self.stop_flag:
                    break
                if item["status"] in ("done", "skipped"):
                    continue
                ps.reload()
                old = read_json(runs_dir(self.pid) / item["run_id"] / "state.json") if item.get("run_id") else None
                if old and old.get("status") in ("stopped", "interrupted", "failed"):
                    run = Run(ps, old.get("request", ""), state=old)
                else:
                    ref = self._prepare(item)
                    req = self.request.replace("{item}", item["name"]) if "{item}" in self.request \
                        else f"{self.request}\n\nThis run is for: {item['name']}"
                    run = Run(ps, req, item={"name": item["name"], "ref": ref, "outdir": item["outdir"],
                                             "private": bool(item.get("private"))}, batch_id=self.id)
                    (Path(ps.project["root"]) / item["outdir"]).mkdir(parents=True, exist_ok=True)
                ps.run = run
                item["run_id"] = run.id
                item["status"] = "running"
                self.save()
                run.start()
                while not run.done_event.wait(1):
                    pass
                item["verdict"] = run.verdict
                item["usage"] = run.usage_report
                if run.status != "done":
                    item["status"] = run.status
                    self.status = "stopped"
                    self.save()
                    BUS.publish("notice", pid=self.pid, level="warn",
                                text=f"Batch paused at item {item['n']} of {len(self.items)}. Resume it when ready.")
                    return
                item["status"] = "done"
                self.save()
            if self.stop_flag:
                self.status = "stopped"
                self.save()
                return
            self.status = "done"
            self.finished = now_iso()
            self.save()
            BUS.publish("notice", pid=self.pid, text=f"Batch finished: {len(self.items)} items.", level="done")
            ps.queue_recap(f"A batch finished. Request: {short(self.request, 1500)}\nItems:\n" + "\n".join(
                f"- {i['name']}: {i.get('verdict') or i['status']}, saved in {i.get('outdir')}" for i in self.items[:60]))
        except Exception as exc:
            self.status = "failed"
            self.save()
            BUS.publish("notice", pid=self.pid, text=f"The batch stopped: {exc}", level="error")


def last_batch(pid):
    best = None
    for f in batches_dir(pid).glob("*.json"):
        st = read_json(f)
        if st and (best is None or st.get("started", "") > best.get("started", "")):
            best = st
    return best


# ====================================================================== the hub
class Hub:
    def __init__(self):
        self.states = {}
        self._lock = threading.RLock()
        self._mark_interrupted()

    def _mark_interrupted(self):
        for p in P.list_projects():
            try:
                for d in runs_dir(p["id"]).iterdir():
                    st = read_json(d / "state.json")
                    if st and st.get("status") in ACTIVE:
                        st["status"] = "interrupted"
                        write_json(d / "state.json", st)
                for f in batches_dir(p["id"]).glob("*.json"):
                    st = read_json(f)
                    if st and st.get("status") == "running":
                        st["status"] = "interrupted"
                        write_json(f, st)
            except OSError:
                pass

    def state(self, pid):
        with self._lock:
            if pid not in self.states:
                if not P.load(pid):
                    raise KeyError(pid)
                self.states[pid] = ProjectState(self, pid)
            return self.states[pid]

    def emit(self, pid, agent, kind, **data):
        try:
            self.state(pid).add(agent, kind, data)
        except KeyError:
            pass
        BUS.publish("agent", pid=pid, agent=agent, kind=kind, **data)

    def ask(self, pid, agent, kind, title, detail, options):
        return self.state(pid).ask(agent, kind, title, detail, options)

    def any_active(self):
        with self._lock:
            for ps in self.states.values():
                if ps.run and ps.run.status in ACTIVE:
                    return True
                if ps.chat_busy:
                    return True
                if ps.batch and ps.batch.status == "running":
                    return True
        return False

    # ---------------------------------------------------------------- runs
    def start_run(self, pid, request, attachments):
        ps = self.state(pid)
        ps.reload()
        if ps.run and ps.run.status in ACTIVE:
            raise RuntimeError("A run is already going in this project.")
        saved = self._save_attachments(ps.project, attachments)
        ps.run = Run(ps, request, attachments=saved)
        ps.run.start()
        return ps.run.public()

    def start_batch(self, pid, request, source):
        ps = self.state(pid)
        ps.reload()
        if (ps.run and ps.run.status in ACTIVE) or (ps.batch and ps.batch.status == "running"):
            raise RuntimeError("A run is already going in this project.")
        ps.batch = Batch(ps, request, source)
        ps.batch.start()
        return ps.batch.public()

    def resume_batch(self, pid, batch_id):
        ps = self.state(pid)
        ps.reload()
        if (ps.run and ps.run.status in ACTIVE) or (ps.batch and ps.batch.status == "running"):
            raise RuntimeError("A run is already going in this project.")
        st = read_json(batches_dir(pid) / f"{batch_id}.json")
        if not st:
            raise FileNotFoundError("That batch's record is gone.")
        ps.batch = Batch(ps, state=st)
        ps.batch.start()
        return ps.batch.public()

    def resume_run(self, pid, run_id):
        ps = self.state(pid)
        ps.reload()
        if ps.run and ps.run.status in ACTIVE:
            raise RuntimeError("A run is already going in this project.")
        st = read_json(runs_dir(pid) / run_id / "state.json")
        if not st:
            raise FileNotFoundError("That run's record is gone.")
        ps.run = Run(ps, st.get("request", ""), state=st)
        ps.run.start()
        return ps.run.public()

    @staticmethod
    def _save_attachments(project, attachments):
        out = []
        root = Path(project["root"])
        inputs = root / "inputs"
        for a in attachments or []:
            decision = a.get("decision", "keep")
            if decision == "dont_send":
                out.append({"name": a["name"], "decision": decision})
                continue
            inputs.mkdir(exist_ok=True)
            if decision == "replaced":
                dest = inputs / (Path(a["name"]).stem + " (private details replaced).txt")
                dest.write_text(a.get("sanitized_text", ""), encoding="utf-8")
            else:
                dest = inputs / Path(a["name"]).name
                shutil.copy2(a["staged_path"], dest)
            out.append({"name": a["name"], "decision": decision, "saved_as": dest.relative_to(root).as_posix()})
        return out


HUB = None


def hub():
    global HUB
    if HUB is None:
        HUB = Hub()
    return HUB
