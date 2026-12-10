"""Agent Client Protocol (ACP) client: talks to Codex (codex-acp) and Antigravity (agy acp).

ACP is JSON-RPC 2.0, one JSON message per line, over the agent's stdin and stdout.
This side is the "client": it starts the agent, opens a session in the project folder, sends prompts,
and answers the agent's requests to read or write files or to ask permission.
"""
import json
import subprocess
import threading
from collections import deque

from .util import NO_WINDOW, kill_tree

PROTOCOL_VERSION = 1


class ACPError(Exception):
    def __init__(self, code, message, data=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data

    def __str__(self):
        extra = ""
        if self.data:
            extra = " " + (json.dumps(self.data)[:400] if not isinstance(self.data, str) else self.data[:400])
        return f"{self.message}{extra}"


class ACPClient:
    def __init__(self, argv, cwd, env, on_notify, on_request):
        """on_notify(method, params); on_request(method, params) -> result dict (raise ACPError to refuse)."""
        self.on_notify = on_notify
        self.on_request = on_request
        self._id = 0
        self._lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._pending = {}
        self.stderr_tail = deque(maxlen=60)
        self.closed = False
        self.proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     cwd=str(cwd), env=env, creationflags=NO_WINDOW, bufsize=0)
        threading.Thread(target=self._read_out, daemon=True).start()
        threading.Thread(target=self._read_err, daemon=True).start()

    # ------------------------------------------------------------------ plumbing
    def _send(self, obj):
        data = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
        with self._write_lock:
            if self.closed or self.proc.stdin is None:
                raise ACPError(-1, "The AI's connection is closed.")
            try:
                self.proc.stdin.write(data)
                self.proc.stdin.flush()
            except (OSError, ValueError) as exc:
                raise ACPError(-1, f"Could not reach the AI: {exc}")

    def _read_err(self):
        for raw in iter(self.proc.stderr.readline, b""):
            line = raw.decode("utf-8", "replace").rstrip()
            if line:
                self.stderr_tail.append(line)

    def _read_out(self):
        for raw in iter(self.proc.stdout.readline, b""):
            line = raw.decode("utf-8", "replace").strip()
            if not line or not line.startswith("{"):
                if line:
                    self.stderr_tail.append(line)
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                self.stderr_tail.append(line)
                continue
            if "method" in msg and "id" in msg:
                threading.Thread(target=self._handle_request, args=(msg,), daemon=True).start()
            elif "method" in msg:
                try:
                    self.on_notify(msg["method"], msg.get("params") or {})
                except Exception as exc:  # never let a display problem kill the connection
                    self.stderr_tail.append(f"[client] update error: {exc}")
            elif "id" in msg:
                with self._lock:
                    waiter = self._pending.pop(msg["id"], None)
                if waiter:
                    waiter["msg"] = msg
                    waiter["event"].set()
        self.closed = True
        with self._lock:
            waiters = list(self._pending.values())
            self._pending.clear()
        for w in waiters:
            w["msg"] = {"error": {"code": -1, "message": "The AI stopped running.",
                                  "data": "\n".join(list(self.stderr_tail)[-15:])}}
            w["event"].set()

    def _handle_request(self, msg):
        try:
            result = self.on_request(msg["method"], msg.get("params") or {})
            reply = {"jsonrpc": "2.0", "id": msg["id"], "result": result}
        except ACPError as exc:
            reply = {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": exc.code, "message": exc.message}}
        except Exception as exc:
            reply = {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32603, "message": str(exc)}}
        try:
            self._send(reply)
        except ACPError:
            pass

    # ------------------------------------------------------------------ public
    def request(self, method, params, timeout=None):
        with self._lock:
            self._id += 1
            rid = self._id
            waiter = {"event": threading.Event(), "msg": None}
            self._pending[rid] = waiter
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        if not waiter["event"].wait(timeout):
            with self._lock:
                self._pending.pop(rid, None)
            raise ACPError(-2, f"No answer to {method} in time.")
        msg = waiter["msg"]
        if "error" in msg and msg["error"]:
            err = msg["error"]
            raise ACPError(err.get("code", -1), err.get("message", "error"), err.get("data"))
        return msg.get("result")

    def notify(self, method, params):
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def initialize(self):
        return self.request("initialize", {
            "protocolVersion": PROTOCOL_VERSION,
            "clientCapabilities": {"fs": {"readTextFile": True, "writeTextFile": True}, "terminal": False},
            "clientInfo": {"name": "ai-workspace", "title": "AI Workspace", "version": "1.0"},
        }, timeout=90)

    @property
    def alive(self):
        return not self.closed and self.proc.poll() is None

    def close(self):
        self.closed = True
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
        except OSError:
            pass
        kill_tree(self.proc)
