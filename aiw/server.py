"""Local web server for the AI Workspace window. Listens on this computer only (127.0.0.1)."""
import base64
import json
import mimetypes
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import privacy, projects as P, settings as S, usage
from .acp import ACPClient, ACPError
from .agents import python_exe
from .bus import BUS
from .engine import ACTIVE, hub
from .notify import draft_to_eml
from . import updater
from .util import APP_DIR, NO_WINDOW, clean_env, data_dir, find_tool, inside
from .version import VERSION

BATCH_SPLIT = "\n\n=== BATCH ITEMS ===\n"
LOGIN = {"codex": ["codex", "login"], "copilot": ["copilot", "login"], "claude": ["claude"], "antigravity": ["agy"]}
INSTALL = {"copilot": "@github/copilot", "codex": "@agentclientprotocol/codex-acp"}

WEB = APP_DIR / "web"
UPLOADS = {}
STATE = {"token": "", "last_client": time.time(), "quit": False}


def open_path(path):
    path = str(path)
    if os.name == "nt":
        os.startfile(path)  # noqa: S606 - opens with the file's normal program
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def pick_file():
    code = ("import tkinter as t;from tkinter import filedialog as f;r=t.Tk();r.withdraw();"
            "r.attributes('-topmost',1);print(f.askopenfilename(title='Pick the AI Workspace update zip',"
            "filetypes=[('Zip files','*.zip')]) or '')")
    try:
        out = subprocess.run([python_exe(), "-c", code], capture_output=True, text=True, timeout=600,
                             creationflags=NO_WINDOW)
        return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def open_console(title, argv):
    """Open a command window so you can finish a sign-in yourself."""
    if os.name == "nt":
        subprocess.Popen(["cmd", "/c", "start", title, "cmd", "/k"] + argv)
    else:
        subprocess.Popen(argv)


def install_agent(agent):
    pkg = INSTALL.get(agent)
    npm = find_tool("npm")
    if not pkg or not npm:
        BUS.publish("notice", text="Node.js (npm) wasn't found, so this can't be installed here.", level="warn")
        return
    r = subprocess.run([npm, "install", "-g", pkg], capture_output=True, text=True, creationflags=NO_WINDOW,
                       timeout=900)
    ok = r.returncode == 0
    BUS.publish("notice", level="done" if ok else "warn",
                text=f"{'Installed' if ok else 'Could not install'} {pkg}." + ("" if ok else " " + (r.stderr or "")[-300:]))


def scan_folder(folder, limit=400):
    flagged, scanned, unscannable = [], 0, 0
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in ("node_modules", "__pycache__")]
        for name in filenames:
            if scanned >= limit:
                break
            path = Path(dirpath) / name
            try:
                if path.stat().st_size > 5_000_000:
                    continue
            except OSError:
                continue
            scanned += 1
            res = privacy.scan_attachment(path)
            if not res["scannable"]:
                unscannable += 1
            elif res["findings"]:
                flagged.append({"file": str(path.relative_to(folder)), "summary": res["summary"]})
    return {"scanned": scanned, "flagged": flagged, "unscannable": unscannable}


def pick_folder():
    code = ("import tkinter as t;from tkinter import filedialog as f;r=t.Tk();r.withdraw();"
            "r.attributes('-topmost',1);print(f.askdirectory(title='Pick a project folder') or '')")
    try:
        out = subprocess.run([python_exe(), "-c", code], capture_output=True, text=True, timeout=600,
                             creationflags=NO_WINDOW)
        return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def selftest(ping=False):
    cfg = S.load()
    out = {}
    for key in S.agent_order(cfg):
        a = cfg["agents"][key]
        item = {"label": a["label"], "found": None, "ok": False, "detail": ""}
        if cfg.get("practice_mode"):
            item.update(found="stand-in", ok=True, detail="Practice mode is on, so stand-in AIs answer.")
            out[key] = item
            continue
        exe = find_tool(a.get("command"))
        item["found"] = exe
        if not exe:
            item["detail"] = f"Not installed or not on PATH ({a.get('command')}). Run the installer again."
            out[key] = item
            continue
        if a.get("kind") == "claude":
            try:
                r = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=60,
                                   env=clean_env(), creationflags=NO_WINDOW)
                item["ok"] = r.returncode == 0
                item["detail"] = (r.stdout or r.stderr).strip()[:200]
                if ping and item["ok"]:
                    r = subprocess.run([exe, "-p", "Reply with the single word OK.", "--model",
                                        a.get("lighter_model", "sonnet")], capture_output=True, text=True,
                                       timeout=180, env=clean_env(), creationflags=NO_WINDOW)
                    item["ok"] = r.returncode == 0
                    item["detail"] += " | sign-in test: " + ((r.stdout or r.stderr).strip()[:200] or "no answer")
            except (OSError, subprocess.SubprocessError) as exc:
                item["detail"] = str(exc)
        else:
            client = None
            try:
                client = ACPClient([exe] + list(a.get("args") or []), data_dir(), clean_env(),
                                   lambda m, p: None, lambda m, p: (_ for _ in ()).throw(ACPError(-32601, "no")))
                info = client.initialize() or {}
                ver = (info.get("agentInfo") or {}).get("version", "")
                item["detail"] = f"Connected{(' (version ' + ver + ')') if ver else ''}."
                item["ok"] = True
                if ping:
                    try:
                        client.request("session/new", {"cwd": str(data_dir()), "mcpServers": []}, timeout=90)
                        item["detail"] += " Signed in."
                    except ACPError as exc:
                        item["ok"] = False
                        item["detail"] += f" Not signed in: {a.get('login_hint', '')} ({exc})"
            except (ACPError, OSError) as exc:
                tail = "\n".join(list(client.stderr_tail)[-3:]) if client else ""
                item["detail"] = f"Could not connect: {exc} {tail}"[:400]
            finally:
                if client:
                    client.close()
        out[key] = item
    return out


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "AIWorkspace/1"

    def log_message(self, fmt, *args):
        pass

    # ---------------------------------------------------------------- helpers
    def _q(self):
        return {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}

    def _send(self, code, body, ctype="application/json; charset=utf-8", headers=None):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        return json.loads(self.rfile.read(n).decode("utf-8"))

    def _authed(self, allow_query=False):
        tok = self.headers.get("X-Token")
        if not tok and allow_query:
            tok = self._q().get("token")
        return tok == STATE["token"]

    # ---------------------------------------------------------------- GET
    def do_GET(self):
        path = urlparse(self.path).path
        try:
            if path in ("/", "/index.html"):
                return self._static("index.html")
            if path.startswith("/static/"):
                return self._static(path[len("/static/"):])
            if path == "/api/events":
                return self._events()
            if not self._authed(allow_query=True):
                return self._send(403, {"error": "Not allowed."})
            if path == "/api/state":
                return self._send(200, self._state())
            if path.startswith("/api/project/"):
                pid, _, rest = path[len("/api/project/"):].partition("/")
                ps = hub().state(pid)
                if rest == "":
                    return self._send(200, ps.public())
                if rest == "files":
                    p = ps.reload()
                    from .engine import runs_dir
                    runs = []
                    for d in sorted(runs_dir(pid).iterdir(), reverse=True)[:30]:
                        st = (d / "state.json")
                        if st.exists():
                            data = json.loads(st.read_text(encoding="utf-8"))
                            runs.append({k: data.get(k) for k in ("id", "status", "started", "finished", "verdict",
                                                                   "request", "checks", "usage")})
                    return self._send(200, {"files": P.list_files(p), "undo": P.list_undo(pid), "runs": runs})
                if rest == "file":
                    return self._file(ps.project, self._q())
            if path == "/api/usage":
                return self._send(200, usage.snapshot())
            if path == "/api/recaps":
                from . import recaps
                pid = self._q().get("pid", "")
                own = (P.load(pid) or {}).get("recap_file") if pid else None
                return self._send(200, {"recaps": recaps.list_all(), "own": own, "folder": str(recaps.folder())})
            if path == "/api/update/check":
                return self._send(200, {"version": VERSION, "update": updater.find_update()})
            return self._send(404, {"error": "Not found."})
        except KeyError:
            return self._send(404, {"error": "That project isn't in the list."})
        except Exception as exc:
            return self._send(500, {"error": f"{type(exc).__name__}: {exc}"})

    def _static(self, rel):
        target = (WEB / unquote(rel)).resolve()
        if not inside(WEB, target) or not target.is_file():
            return self._send(404, b"Not found", "text/plain")
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript",):
            ctype += "; charset=utf-8"
        return self._send(200, target.read_bytes(), ctype)

    def _file(self, project, q):
        root = Path(project["root"])
        target = (root / q.get("path", "")).resolve()
        if not inside(root, target) or not target.is_file():
            return self._send(404, {"error": "File not found."})
        if q.get("mode") == "raw":
            ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
            if ctype.startswith("text/"):
                ctype += "; charset=utf-8"
            return self._send(200, target.read_bytes(), ctype,
                              {"Content-Security-Policy": "sandbox allow-scripts allow-forms allow-modals"})
        size = target.stat().st_size
        text = target.read_text(encoding="utf-8", errors="replace")[:400_000] if size < 5_000_000 else ""
        return self._send(200, {"path": q.get("path"), "size": size, "text": text})

    def _events(self):
        if self._q().get("token") != STATE["token"]:
            return self._send(403, {"error": "Not allowed."})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        q = BUS.subscribe()
        try:
            self.wfile.write(b": hello\n\n")
            self.wfile.flush()
            while not STATE["quit"]:
                STATE["last_client"] = time.time()
                try:
                    line = q.get(timeout=15)
                    self.wfile.write(f"data: {line}\n\n".encode("utf-8"))
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            BUS.unsubscribe(q)
            STATE["last_client"] = time.time()

    def _state(self):
        cfg = S.load()
        return {"settings": S.public(cfg), "projects": P.list_projects(), "templates": P.TEMPLATES,
                "version": VERSION, "all_agents": S.ALL_AGENTS,
                "roles": P.ROLE_LABELS, "addons": P.ADDONS, "usage": usage.snapshot(cfg),
                "agent_order": S.agent_order(cfg), "check_roles": sorted(P.CHECK_ROLES)}

    # ---------------------------------------------------------------- POST
    def do_POST(self):
        path = urlparse(self.path).path
        if not self._authed():
            return self._send(403, {"error": "Not allowed."})
        try:
            body = self._json()
            if path == "/api/projects":
                p = P.create(body.get("name") or "New project", body.get("template", "blank"),
                             folder=body.get("folder") or None, addons=body.get("addons"),
                             permission=body.get("permission", "auto"), agents=body.get("agents"))
                return self._send(200, p)
            if path == "/api/upload":
                return self._send(200, self._upload(body))
            if path == "/api/recaps/open":
                from . import recaps
                open_path(recaps.folder())
                return self._send(200, {"ok": True})
            if path == "/api/settings":
                changes = body or {}
                changes.pop("gmail", None)
                cfg = S.update(changes)
                for ps in list(hub().states.values()):
                    ps.reload()
                BUS.publish("settings", settings=S.public(cfg))
                return self._send(200, S.public(cfg))
            if path == "/api/usage/calibrate":
                return self._send(200, usage.calibrate(body["agent"], body["five_h_left"], body.get("week_left")))
            if path == "/api/selftest":
                return self._send(200, selftest(bool(body.get("ping"))))
            if path == "/api/pick-folder":
                return self._send(200, {"folder": pick_folder()})
            if path == "/api/pick-file":
                return self._send(200, {"file": pick_file()})
            if path == "/api/update/apply":
                if hub().any_active():
                    raise RuntimeError("Wait for the run to finish, or stop it, before updating.")
                res = updater.apply(body["path"])

                def restart():
                    time.sleep(1.0)
                    updater.restart_later()
                    STATE["quit"] = True
                threading.Thread(target=restart, daemon=True).start()
                return self._send(200, res)
            if path == "/api/agent/install":
                threading.Thread(target=install_agent, args=(body.get("agent"),), daemon=True).start()
                return self._send(200, {"ok": True})
            if path == "/api/agent/signin":
                argv = list(LOGIN.get(body.get("agent"), []))
                exe = find_tool(argv[0]) if argv else None
                if not exe:
                    raise RuntimeError("That AI isn't installed yet.")
                open_console(f"Sign in to {body.get('agent')}", [exe] + argv[1:])
                return self._send(200, {"ok": True})
            if path == "/api/privacy/scan":
                return self._send(200, {"findings": privacy.scan_text(body.get("text", ""))})
            if path == "/api/quit":
                if hub().any_active() and not body.get("force"):
                    return self._send(200, {"ok": False, "reason": "A run is still going."})
                STATE["quit"] = True
                return self._send(200, {"ok": True})
            if path.startswith("/api/project/"):
                pid, _, rest = path[len("/api/project/"):].partition("/")
                return self._project_post(pid, rest, body)
            return self._send(404, {"error": "Not found."})
        except KeyError as exc:
            return self._send(404, {"error": f"Not found: {exc}"})
        except (RuntimeError, FileNotFoundError, ValueError) as exc:
            return self._send(400, {"error": str(exc)})
        except Exception as exc:
            return self._send(500, {"error": f"{type(exc).__name__}: {exc}"})

    def _upload(self, body):
        uid = uuid.uuid4().hex[:12]
        name = Path(body.get("name") or "file").name
        folder = data_dir() / "uploads" / uid
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / name
        target.write_bytes(base64.b64decode(body.get("data", "")))
        scan = privacy.scan_attachment(target)
        UPLOADS[uid] = {"path": str(target), "name": name, "scan": scan}
        return {"id": uid, "name": name, "size": target.stat().st_size, "scan": scan}

    @staticmethod
    def _attachments(body):
        """Turn uploaded file ids and privacy choices into items the engine saves in the project's inputs folder."""
        out = []
        for a in body.get("attachments") or []:
            up = UPLOADS.get(a.get("id"))
            if not up:
                continue
            item = {"name": up["name"], "staged_path": up["path"], "decision": a.get("decision", "keep")}
            if item["decision"] == "replaced":
                text = privacy.extract_text(up["path"]) or ""
                item["sanitized_text"] = privacy.apply(text, up["scan"]["findings"], {}, True)
            out.append(item)
        return out

    def _sanitize(self, project, text, decisions):
        if not project.get("addons", {}).get("privacy"):
            return text
        findings = privacy.scan_text(text)
        return privacy.apply(text, findings, decisions or {}, project.get("always_replace_names", False))

    def _project_post(self, pid, rest, body):
        h = hub()
        ps = h.state(pid)
        p = ps.project
        if rest == "update":
            allowed = {k: body[k] for k in ("name", "flow", "addons", "permission", "agents", "panels", "checks",
                                            "hint", "commands", "always_replace_names", "root", "notes", "layout", "canvas",
                                            "ask_commands", "past")
                       if k in body}
            if "notes" in allowed:
                allowed["notes"] = self._sanitize(ps.project, allowed["notes"] or "", body.get("decisions"))
            p = P.save(dict(ps.project, **allowed))
            ps.reload()
            BUS.publish("project", pid=pid, project=p)
            return self._send(200, p)
        if rest == "run":
            request = self._sanitize(p, body.get("request", ""), body.get("decisions"))
            attachments = self._attachments(body)
            if body.get("always_replace_names") is not None:
                P.save(dict(p, always_replace_names=bool(body["always_replace_names"])))
                ps.reload()
            return self._send(200, h.start_run(pid, request, attachments))
        if rest == "link":
            folder = Path(body.get("path") or "")
            if not folder.is_dir():
                raise ValueError("That folder doesn't exist.")
            if inside(p["root"], folder) or inside(folder, p["root"]):
                raise ValueError("Pick a folder outside the project folder.")
            if p.get("addons", {}).get("privacy") and not body.get("confirm"):
                scan = scan_folder(folder)
                if scan["flagged"]:
                    return self._send(200, {"needs_confirm": True, **scan})
            linked = [l for l in p.get("linked") or [] if Path(l["path"]).resolve() != folder.resolve()]
            linked.append({"path": str(folder), "name": folder.name})
            p = P.save(dict(ps.project, linked=linked))
            ps.reload()
            return self._send(200, {"project": p})
        if rest == "unlink":
            linked = [l for l in p.get("linked") or [] if l["path"] != body.get("path")]
            p = P.save(dict(ps.project, linked=linked))
            ps.reload()
            return self._send(200, {"project": p})
        if rest == "batch":
            source = dict(body.get("source") or {})
            combined = (body.get("request") or "") + BATCH_SPLIT + "\n".join(source.get("items") or []) \
                if source.get("kind") == "list" else (body.get("request") or "")
            clean = self._sanitize(p, combined, body.get("decisions"))
            request = clean.split(BATCH_SPLIT)[0]
            if source.get("kind") == "list":
                source["items"] = clean.split(BATCH_SPLIT, 1)[1].splitlines() if BATCH_SPLIT in clean else []
            return self._send(200, h.start_batch(pid, request, source))
        if rest == "batch_resume":
            return self._send(200, h.resume_batch(pid, body.get("batch_id")))
        if rest == "batch_stop":
            if ps.batch:
                ps.batch.stop()
            return self._send(200, {"ok": True})
        if rest == "batch_preview":
            from .engine import batch_items
            return self._send(200, {"items": batch_items(p, body.get("source"))})
        if rest == "discuss":
            topic = self._sanitize(p, body.get("topic", "") or "", body.get("decisions")).strip()
            flow = dict(p.get("flow") or {}, chat_rounds=int(body.get("rounds") or 3),
                        summarizer=body.get("summarizer") or "")
            P.save(dict(p, flow=flow))
            ps.reload()
            try:
                return self._send(200, ps.start_discussion(topic, body.get("rounds"), body.get("summarizer")))
            except RuntimeError as exc:
                return self._send(409, {"error": str(exc)})
        if rest == "discuss_stop":
            ps.stop_discussion()
            return self._send(200, {"ok": True})
        if rest == "message":
            text = self._sanitize(p, body.get("text", ""), body.get("decisions"))
            if body.get("attachments"):
                if body.get("always_replace_names") is not None:
                    P.save(dict(p, always_replace_names=bool(body["always_replace_names"])))
                    ps.reload()
                saved = [s["saved_as"] for s in h._save_attachments(p, self._attachments(body)) if s.get("saved_as")]
                if saved:
                    text += ("\n\nI attached " + ("this file" if len(saved) == 1 else "these files") +
                             " in the project folder:\n" + "\n".join(f"- {s}" for s in saved))
            targets = p["agents"] if body.get("agent") == "all" else [body.get("agent")]
            return self._send(200, {"result": [ps.message(t, text) for t in targets if t in p["agents"]]})
        if rest == "control":
            action, agent = body.get("action"), body.get("agent")
            run = ps.run
            if action == "stop_agent":
                ps.stop_agent(agent)
            elif action == "pause_agent" and run:
                run.agent_paused.add(agent)
                run.save()
            elif action == "resume_agent" and run:
                run.agent_paused.discard(agent)
                run.save()
            elif action == "pause_all" and run:
                run.paused = True
                run.save()
            elif action == "resume_all" and run:
                run.paused = False
                run.save()
            elif action == "stop_all":
                ps.stop_discussion()
                if run:
                    run.stop()
                for k in list(ps.agents):
                    ps.stop_agent(k)
            elif action == "clear_panel":
                return self._send(200, {"ok": True, "fresh": ps.clear_transcript(agent)})
            return self._send(200, {"ok": True})
        if rest == "answer":
            return self._send(200, {"ok": ps.answer(body.get("id"), body.get("value"))})
        if rest == "resume":
            return self._send(200, h.resume_run(pid, body.get("run_id")))
        if rest == "rollback":
            if ps.run and ps.run.status in ("running", "finishing"):
                raise RuntimeError("Pause or stop the run before rolling back.")
            safety = P.rollback(p, body.get("undo_id"))
            BUS.publish("files", pid=pid)
            return self._send(200, {"ok": True, "safety_point": safety})
        if rest == "open":
            target = Path(p["root"]) / body.get("path", "") if body.get("path") else Path(p["root"])
            if body.get("proof_run"):
                target = P.project_data_dir(pid) / "proof" / body["proof_run"]
            if not body.get("proof_run") and not inside(p["root"], target):
                raise ValueError("That file isn't in this project.")
            open_path(target)
            return self._send(200, {"ok": True})
        if rest == "email":
            target = Path(p["root"]) / body.get("path", "")
            if not inside(p["root"], target):
                raise ValueError("That file isn't in this project.")
            eml = draft_to_eml(target)
            open_path(eml)
            return self._send(200, {"ok": True, "eml": eml.name})
        if rest == "remove":
            if (ps.run and ps.run.status in ACTIVE) or (ps.batch and ps.batch.status == "running"):
                return self._send(409, {"error": "Stop the run in this project first."})
            msg = P.remove_project(pid, recycle=bool(body.get("recycle")))
            h.states.pop(pid, None)
            BUS.publish("projects")
            return self._send(200, {"ok": True, "message": msg})
        return self._send(404, {"error": "Not found."})


def make_server(port, token):
    STATE["token"] = token
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    return srv
