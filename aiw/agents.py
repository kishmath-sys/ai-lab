"""The AIs: Claude Code (run directly on your plan) and ACP agents (Codex through codex-acp, Antigravity
through agy acp). In practice mode, stand-in AIs answer instead so nothing uses your plans."""
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import settings as S
from . import usage
from .acp import ACPClient, ACPError
from .util import (APP_DIR, AUTH_RE, BAD_FLAG_RE, LIMIT_RE, MODEL_RE, NO_WINDOW, clean_env, find_tool, inside,
                   kill_tree)

CLAUDE_INSTRUCTION = "Complete the task described in the input. Follow its rules for your reply."
CLAUDE_TOOLS = "Bash,Edit,Write,MultiEdit,Read,Glob,Grep,LS,WebSearch,WebFetch,TodoWrite,NotebookEdit"
LIGHT_RE = re.compile(r"mini|flash|lite|haiku|small|nano|fast|sonnet", re.I)
EFFORT_RE = re.compile(r"\b(minimal|low|medium|high|xhigh|max)\b", re.I)


def python_exe():
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        alt = exe.with_name("python.exe")
        if alt.exists():
            return str(alt)
    return str(exe)


class TurnResult:
    def __init__(self, text="", kind="ok", error="", note=""):
        self.text = text
        self.kind = kind  # ok | limit | auth | stopped | missing | error
        self.error = error
        self.note = note

    @property
    def ok(self):
        return self.kind == "ok"


def classify(text):
    if LIMIT_RE.search(text or ""):
        return "limit"
    if AUTH_RE.search(text or ""):
        return "auth"
    return "error"


class Agent:
    def __init__(self, key, hub, project):
        self.key = key
        self.hub = hub
        self.project = project  # dict with id, root, permission
        self.cfg = S.load()
        self.acfg = self.cfg["agents"][key]
        self.label = self.acfg.get("label", key)
        self.practice = bool(self.cfg.get("practice_mode"))
        self.busy = False
        self.block_linked = False  # set for batch items whose private originals must stay out of reach
        self.side_task = False  # a recap: read only, no approval cards
        self.cancelled = False
        self._lock = threading.Lock()

    @property
    def root(self):
        return Path(self.project["root"])

    def emit(self, kind, **data):
        self.hub.emit(self.project["id"], self.key, kind, **data)

    def refresh(self, project):
        self.project = project
        self.cfg = S.load()
        self.acfg = self.cfg["agents"][self.key]
        practice = bool(self.cfg.get("practice_mode"))
        if practice != self.practice:
            self.practice = practice
            self.reset_session()

    def reset_session(self):
        pass

    def close(self):
        pass

    def cancel(self):
        self.cancelled = True

    def run_turn(self, prompt, lighter=False, thinking="medium"):
        raise NotImplementedError

    def _record(self, prompt, text):
        usage.record(self.key, len(prompt or "") + len(text or ""), practice=self.practice)


# ====================================================================== Claude Code
class ClaudeAgent(Agent):
    def __init__(self, key, hub, project):
        super().__init__(key, hub, project)
        self.session_id = None
        self.proc = None

    def reset_session(self):
        self.session_id = None

    def new_context(self):
        self.session_id = None

    def cancel(self):
        self.cancelled = True
        kill_tree(self.proc)

    def _argv0(self):
        if self.practice:
            return [python_exe(), str(APP_DIR / "mock" / "mock_claude.py")]
        exe = find_tool(self.acfg.get("command", "claude"))
        return [exe] if exe else None

    def run_turn(self, prompt, lighter=False, thinking="medium"):
        self.cancelled = False
        base = self._argv0()
        if not base:
            return TurnResult(kind="missing", error="Claude Code is not installed or not on PATH. Run the installer again.")
        models = [self.acfg.get("lighter_model", "sonnet")] if lighter else list(self.acfg.get("best_models") or ["opus"])
        permission = "readonly" if self.side_task else self.project.get("permission", "auto")
        result = None
        for i, model in enumerate(models):
            if permission == "readonly":  # a side task like a recap: answer in text, no file tools, no cards
                result = self._run_once(base, model, prompt, thinking, "readonly")
            elif permission == "ask":
                result = self._run_once(base, model, prompt, thinking, "plan")
                if result.ok and not self.cancelled:
                    choice = self.hub.ask(self.project["id"], self.key, "plan", f"{self.label} plan",
                                          result.text[-4000:], ["Approve and let it work", "Stop"])
                    if choice == "Approve and let it work":
                        self.emit("system", text="Plan approved. Working now.")
                        result = self._run_once(base, model, "Approved. Carry out your plan now, then reply as the "
                                                "first message's rules say.", thinking, "auto")
                    else:
                        result = TurnResult(kind="stopped", error="You stopped this before it started working.")
            else:
                result = self._run_once(base, model, prompt, thinking, "plan" if permission == "plan" else "auto")
            if result.kind == "model" and i + 1 < len(models):
                self.emit("system", text=f"Model {model} isn't available on your plan. Trying {models[i + 1]}.")
                continue
            break
        if result.kind == "model":
            result.kind = "error"
        return result

    def _run_once(self, base, model, prompt, thinking, mode):
        args = list(base) + ["-p", CLAUDE_INSTRUCTION, "--output-format", "stream-json", "--verbose",
                             "--model", model]
        if mode == "auto":
            tools = CLAUDE_TOOLS if not self.project.get("ask_commands") else CLAUDE_TOOLS.replace("Bash,", "")
            args += ["--permission-mode", "acceptEdits", "--allowedTools", tools]
        elif mode == "readonly":
            args += ["--permission-mode", "default", "--allowedTools", "Read,Glob,Grep,LS",
                     "--disallowedTools", "Bash,Edit,Write,MultiEdit,NotebookEdit"]
        else:
            args += ["--permission-mode", "plan"]
        effort_ok = self.acfg.get("effort_flag_ok")
        if effort_ok is not False and thinking:
            args += ["--effort", thinking]
        for linked in ([] if self.block_linked else self.project.get("linked") or []):
            if linked.get("path") and Path(linked["path"]).exists():
                args += ["--add-dir", linked["path"]]  # read access; the prompt tells it not to change them
        if self.session_id:
            args += ["--resume", self.session_id]
        res = self._spawn(args, prompt)
        if res.kind == "badflag" and effort_ok is not False:
            S.update({"agents": {self.key: {"effort_flag_ok": False}}})
            self.acfg["effort_flag_ok"] = False
            args = [a for a in args if a not in ("--effort", thinking)]
            res = self._spawn(args, prompt)
        elif res.ok and effort_ok is None and "--effort" in args:
            S.update({"agents": {self.key: {"effort_flag_ok": True}}})
            self.acfg["effort_flag_ok"] = True
        if res.kind == "badflag":
            res.kind = "error"
        if res.kind == "error" and "--resume" in args and re.search(r"session|resume|conversation", res.error, re.I):
            i = args.index("--resume")
            args = args[:i] + args[i + 2:]  # an old session that can't be resumed: start fresh once
            self.session_id = None
            res = self._spawn(args, prompt)
        return res

    def _spawn(self, args, prompt):
        self.busy = True
        texts = []
        final = None
        is_error = False
        try:
            self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                         cwd=str(self.root), env=clean_env(), creationflags=NO_WINDOW, bufsize=0)
        except OSError as exc:
            self.busy = False
            return TurnResult(kind="missing", error=f"Claude Code could not start: {exc}")
        err_lines = []
        threading.Thread(target=lambda: err_lines.extend(
            l.decode("utf-8", "replace") for l in iter(self.proc.stderr.readline, b"")), daemon=True).start()
        try:
            self.proc.stdin.write(prompt.encode("utf-8"))
            self.proc.stdin.close()
        except OSError:
            pass
        timeout = float(self.cfg.get("turn_timeout_minutes", 45)) * 60
        start = time.monotonic()
        for raw in iter(self.proc.stdout.readline, b""):
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("{"):
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            kind = ev.get("type")
            if kind == "system" and ev.get("session_id"):
                self.session_id = ev["session_id"]
            elif kind == "assistant":
                for part in (ev.get("message") or {}).get("content") or []:
                    if part.get("type") == "text" and part.get("text"):
                        texts.append(part["text"])
                        self.emit("chunk", text=part["text"] + "\n")
                    elif part.get("type") == "tool_use":
                        self.emit("tool", title=_tool_title(part.get("name"), part.get("input")), status="running",
                                  tool_id=part.get("id"))
            elif kind == "user":
                for part in (ev.get("message") or {}).get("content") or []:
                    if isinstance(part, dict) and part.get("type") == "tool_result" and part.get("tool_use_id"):
                        self.emit("tool", title="", status="failed" if part.get("is_error") else "completed",
                                  tool_id=part["tool_use_id"])
            elif kind == "result":
                final = ev.get("result")
                is_error = bool(ev.get("is_error")) or ev.get("subtype", "success") != "success"
                if ev.get("session_id"):
                    self.session_id = ev["session_id"]
            if time.monotonic() - start > timeout:
                kill_tree(self.proc)
                break
        try:
            self.proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            kill_tree(self.proc)
        code = self.proc.returncode
        self.busy = False
        text = final if isinstance(final, str) and final.strip() else "\n".join(texts)
        self._record(prompt, text)
        errtext = "".join(err_lines)[-3000:]
        if self.cancelled:
            return TurnResult(text=text, kind="stopped", error="Stopped.")
        if code != 0 or is_error:
            blob = (errtext + "\n" + (text or "")).strip()
            if BAD_FLAG_RE.search(errtext):
                return TurnResult(kind="badflag", error=blob)
            if MODEL_RE.search(blob):
                return TurnResult(kind="model", error=blob)
            return TurnResult(text=text, kind=classify(blob), error=blob[-1500:] or f"Claude Code stopped with code {code}.")
        return TurnResult(text=text)


def _tool_title(name, data):
    data = data or {}
    for key in ("file_path", "path", "command", "pattern", "url", "query", "description"):
        if data.get(key):
            return f"{name}: {str(data[key])[:120]}"
    return str(name)


# ====================================================================== ACP agents (Codex, Antigravity)
class ACPAgent(Agent):
    def __init__(self, key, hub, project):
        super().__init__(key, hub, project)
        self.client = None
        self.session_id = None
        self.session_info = {}
        self.texts = []
        self.applied = None

    def reset_session(self):
        self.close()

    def close(self):
        if self.client:
            self.client.close()
        self.client = None
        self.session_id = None
        self.applied = None

    def cancel(self):
        self.cancelled = True
        if self.client and self.session_id:
            try:
                self.client.notify("session/cancel", {"sessionId": self.session_id})
            except ACPError:
                pass

    def _argv(self):
        if self.practice:
            return [python_exe(), str(APP_DIR / "mock" / "mock_acp.py"), self.key]
        exe = find_tool(self.acfg.get("command"))
        if not exe:
            return None
        return [exe] + list(self.acfg.get("args") or [])

    def new_context(self):
        """Start a fresh conversation for a new run, keeping the program itself running."""
        self.session_id = None
        self.applied = None

    def _ensure(self):
        if self.client and self.client.alive and self.session_id:
            return
        if not (self.client and self.client.alive):
            self.close()
            argv = self._argv()
            if not argv:
                raise ACPError(-404, f"{self.label} is not installed or not on PATH. Run the installer again.")
            self.client = ACPClient(argv, self.root, clean_env(), self._on_notify, self._on_request)
            self.init_info = self.client.initialize() or {}
        init = getattr(self, "init_info", {}) or {}
        try:
            res = self._new_session()
        except ACPError as exc:
            if not self._is_auth(exc):
                raise
            method = self._pick_auth(init.get("authMethods") or [])
            if not method:
                raise
            self.emit("system", text=f"{self.label} needs you to sign in. A sign-in page may open.")
            self.client.request("authenticate", {"methodId": method}, timeout=600)
            res = self._new_session()
        self.session_id = res["sessionId"]
        self.session_info = res

    def _new_session(self):
        return self.client.request("session/new", {"cwd": str(self.root.resolve()), "mcpServers": []}, timeout=120)

    @staticmethod
    def _is_auth(exc):
        return exc.code in (-32000, 401) or bool(AUTH_RE.search(str(exc)))

    @staticmethod
    def _pick_auth(methods):
        for m in methods:
            blob = f"{m.get('id', '')} {m.get('name', '')} {m.get('description', '')}".lower()
            if "api" in blob and "key" in blob:
                continue  # never pick pay-per-use API keys
            return m.get("id")
        return None

    # ---------------------------------------------------------------- model and mode
    def _apply(self, lighter, thinking):
        want = (bool(lighter), thinking, "plan" if self.side_task else self.project.get("permission", "auto"))
        if self.applied == want:
            return
        info = self.session_info or {}
        notes = []
        for opt in info.get("configOptions") or []:
            cat = (opt.get("category") or opt.get("id") or "").lower()
            values = [(o.get("value"), o.get("name") or str(o.get("value"))) for o in opt.get("options") or []
                      if isinstance(o, dict)]
            if not values:
                continue
            choice = None
            if cat in ("model",):
                choice = _choose_model(values, opt.get("currentValue"), lighter, thinking)
            elif cat in ("thought_level", "reasoning", "effort", "thinking"):
                choice = next((v for v, n in values if thinking.lower() in f"{v} {n}".lower()), None)
            elif cat == "mode":
                choice = _choose_mode(values, want[2])
            if choice and choice != opt.get("currentValue"):
                try:
                    self.client.request("session/set_config_option",
                                        {"sessionId": self.session_id, "configId": opt.get("id"), "value": choice},
                                        timeout=60)
                    notes.append(f"{cat}: {choice}")
                except ACPError:
                    pass
        models = info.get("models") or {}
        if models.get("availableModels") and not info.get("configOptions"):
            values = [(m.get("modelId"), m.get("name") or m.get("modelId")) for m in models["availableModels"]]
            choice = _choose_model(values, models.get("currentModelId"), lighter, thinking)
            if choice:
                try:
                    self.client.request("session/set_model", {"sessionId": self.session_id, "modelId": choice},
                                        timeout=60)
                    notes.append(f"model: {choice}")
                except ACPError:
                    pass
        modes = info.get("modes") or {}
        if modes.get("availableModes") and not info.get("configOptions"):
            values = [(m.get("id"), m.get("name") or m.get("id")) for m in modes["availableModes"]]
            choice = _choose_mode(values, want[2])
            if choice and choice != modes.get("currentModeId"):
                try:
                    self.client.request("session/set_mode", {"sessionId": self.session_id, "modeId": choice},
                                        timeout=60)
                    notes.append(f"mode: {choice}")
                except ACPError:
                    pass
        if notes:
            self.emit("system", text="Using " + ", ".join(notes))
        self.applied = want

    # ---------------------------------------------------------------- a turn
    def run_turn(self, prompt, lighter=False, thinking="medium"):
        self.cancelled = False
        self.busy = True
        try:
            try:
                self._ensure()
                self._apply(lighter, thinking)
            except ACPError as exc:
                text = str(exc)
                if exc.code == -404:
                    return TurnResult(kind="missing", error=text)
                if self._is_auth(exc):
                    return TurnResult(kind="auth", error=f"{self.label} is not signed in. To fix: "
                                      f"{self.acfg.get('login_hint', 'sign in to it once')}.\n{text}")
                return TurnResult(kind=classify(text), error=self._with_log(text))
            self.texts = []
            timeout = float(self.cfg.get("turn_timeout_minutes", 45)) * 60
            try:
                res = self.client.request("session/prompt", {"sessionId": self.session_id,
                                                             "prompt": [{"type": "text", "text": prompt}]},
                                          timeout=timeout) or {}
            except ACPError as exc:
                text = "".join(self.texts)
                self._record(prompt, text)
                if exc.code == -2:
                    self.cancel()
                    return TurnResult(text=text, kind="error", error="The turn took too long and was stopped.")
                if not self.client.alive:
                    self.close()
                return TurnResult(text=text, kind=classify(str(exc)) if not self.cancelled else "stopped",
                                  error=self._with_log(str(exc)))
            text = "".join(self.texts)
            self._record(prompt, text)
            stop = res.get("stopReason", "end_turn")
            if stop == "cancelled" or self.cancelled:
                return TurnResult(text=text, kind="stopped", error="Stopped.")
            if stop == "refusal":
                return TurnResult(text=text, kind="error", error=f"{self.label} refused this request.")
            note = "" if stop == "end_turn" else f"{self.label} ended its turn early ({stop})."
            return TurnResult(text=text, note=note)
        finally:
            self.busy = False

    def _with_log(self, text):
        tail = "\n".join(list(self.client.stderr_tail)[-8:]) if self.client else ""
        return (text + ("\n" + tail if tail else ""))[-1500:]

    # ---------------------------------------------------------------- messages from the agent
    def _on_notify(self, method, params):
        if method != "session/update":
            return
        u = params.get("update") or {}
        kind = u.get("sessionUpdate")
        if kind == "agent_message_chunk":
            text = _content_text(u.get("content"))
            if text:
                self.texts.append(text)
                self.emit("chunk", text=text)
        elif kind == "agent_thought_chunk":
            self.emit("thinking")
        elif kind == "tool_call":
            self.emit("tool", title=u.get("title") or u.get("kind") or "tool", status=u.get("status", "running"),
                      tool_id=u.get("toolCallId"))
        elif kind == "tool_call_update" and u.get("status") in ("completed", "failed"):
            self.emit("tool", title=u.get("title") or "", status=u.get("status"), tool_id=u.get("toolCallId"))
        elif kind == "plan":
            entries = [e.get("content", "") for e in u.get("entries") or []]
            if entries:
                self.emit("plan", entries=entries)

    def _linked(self, path):
        if self.block_linked:
            return False
        return any(inside(l["path"], path) for l in self.project.get("linked") or [] if l.get("path"))

    def _on_request(self, method, params):
        permission = "plan" if self.side_task else self.project.get("permission", "auto")
        if method == "fs/read_text_file":
            path = Path(params.get("path", ""))
            if not inside(self.root, path) and not self._linked(path):
                raise ACPError(-32000, "AI Workspace only lets AIs read files in the project folder and linked folders.")
            text = path.read_text(encoding="utf-8", errors="replace")
            line, limit = params.get("line"), params.get("limit")
            if line or limit:
                lines = text.splitlines(keepends=True)
                start = max(0, (line or 1) - 1)
                text = "".join(lines[start:start + limit] if limit else lines[start:])
            return {"content": text}
        if method == "fs/write_text_file":
            path = Path(params.get("path", ""))
            if permission == "plan":
                raise ACPError(-32000, "This project is set to plan only, so files can't be changed.")
            if not inside(self.root, path):
                raise ACPError(-32000, "AI Workspace only lets AIs write inside the project folder.")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(params.get("content", ""), encoding="utf-8")
            self.emit("tool", title=f"Wrote {path.name}", status="completed")
            return None
        if method == "session/request_permission":
            return self._permission(params, permission)
        raise ACPError(-32601, f"AI Workspace does not support {method}.")

    def _permission(self, params, permission):
        tool = params.get("toolCall") or {}
        options = params.get("options") or []
        title = tool.get("title") or tool.get("kind") or "an action"
        locations = [l.get("path") for l in tool.get("locations") or [] if l.get("path")]
        tkind = (tool.get("kind") or "").lower()
        reading = tkind in ("read", "search", "think", "fetch")
        all_inside = all(inside(self.root, p) or (reading and self._linked(p)) for p in locations)

        def pick(kinds):
            for k in kinds:
                for o in options:
                    if o.get("kind") == k:
                        return {"outcome": {"outcome": "selected", "optionId": o.get("optionId")}}
            return None

        if permission == "plan":
            if tkind in ("read", "search", "think", "fetch"):
                return pick(["allow_once", "allow_always"]) or {"outcome": {"outcome": "cancelled"}}
            return pick(["reject_once", "reject_always"]) or {"outcome": {"outcome": "cancelled"}}
        command = tkind == "execute" or (not locations and not reading)
        if permission == "auto" and command and all_inside and not self.project.get("ask_commands"):
            # "On their own" lets AIs run commands. A command isn't fenced into the folder, so say what ran.
            self.emit("tool", title=f"Ran without asking: {title}", status="completed")
            return pick(["allow_once", "allow_always"]) or {"outcome": {"outcome": "cancelled"}}
        if permission == "auto" and all_inside and not command:
            self.emit("tool", title=f"Allowed: {title}", status="completed")
            return pick(["allow_once", "allow_always"]) or {"outcome": {"outcome": "cancelled"}}
        detail = title + ("\nFiles: " + ", ".join(locations) if locations else "")
        if permission == "auto" and not all_inside:
            detail += "\nThis reaches outside the project folder."
        names = [o.get("name") or o.get("optionId") for o in options] or ["Allow", "Deny"]
        choice = self.hub.ask(self.project["id"], self.key, "permission", f"{self.label} asks permission", detail, names)
        for o in options:
            if choice and choice == (o.get("name") or o.get("optionId")):
                return {"outcome": {"outcome": "selected", "optionId": o.get("optionId")}}
        return {"outcome": {"outcome": "cancelled"}}


def _content_text(content):
    if isinstance(content, dict):
        if content.get("type") == "text":
            return content.get("text", "")
        return ""
    if isinstance(content, list):
        return "".join(_content_text(c) for c in content)
    return ""


def _choose_model(values, current, lighter, thinking):
    """values: list of (id, name). Best available = the tool's own default top model; lighter = a mini/flash one."""
    if not values:
        return None
    blob = lambda v: f"{v[0]} {v[1]}"

    def base(v):
        return EFFORT_RE.sub("", blob(v)).strip(" -/()").lower()

    light = [v for v in values if LIGHT_RE.search(blob(v))]
    heavy = [v for v in values if not LIGHT_RE.search(blob(v))]
    pool = (light or values) if lighter else (heavy or values)
    cur = next((v for v in values if v[0] == current), None)
    target_base = base(cur) if cur and cur in pool else base(pool[0])
    best, best_score = None, -1
    for i, v in enumerate(pool):
        score = 0
        if base(v) == target_base:
            score += 2
        m = EFFORT_RE.search(blob(v))
        if m and m.group(1).lower() == thinking.lower():
            score += 1
        if score > best_score:
            best, best_score = v, score
    return best[0] if best else None


def _choose_mode(values, permission):
    prefs = {
        "auto": ["auto", "agent", "default", "accept", "code", "write"],
        "ask": ["read-only", "read only", "ask", "default"],
        "plan": ["plan", "read-only", "read only", "ask"],
    }[permission if permission in ("auto", "ask", "plan") else "auto"]
    for word in prefs:
        for v, name in values:
            text = f"{v} {name}".lower()
            if word in text and "full" not in text and "bypass" not in text and "yolo" not in text:
                return v
    return None


def make_agent(key, hub, project):
    kind = S.load()["agents"][key].get("kind")
    return ClaudeAgent(key, hub, project) if kind == "claude" else ACPAgent(key, hub, project)
