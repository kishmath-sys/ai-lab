"""Stand-in ACP agent (acts like codex-acp or agy acp). Used in practice mode and tests."""
import json
import sys
import threading
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mock_work import do_work, once  # noqa: E402

NAME = sys.argv[1] if len(sys.argv) > 1 else "codex"
LOCK = threading.Lock()
PENDING = {}
SESSIONS = {}
CANCELLED = set()
_next = [1000]


def send(obj):
    with LOCK:
        sys.stdout.write(json.dumps(obj) + "\n")
        sys.stdout.flush()


def call_client(method, params):
    with LOCK:
        _next[0] += 1
        rid = _next[0]
        ev = threading.Event()
        PENDING[rid] = {"ev": ev, "msg": None}
    send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
    ev.wait(120)
    return PENDING.pop(rid)["msg"]


def update(sid, upd):
    send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": sid, "update": upd}})


def handle_prompt(rid, params):
    sid = params["sessionId"]
    cwd = SESSIONS[sid]["cwd"]
    prompt = "".join(b.get("text", "") for b in params.get("prompt", []))
    if "[perm-test]" in prompt.lower() and once(cwd, f"perm-{NAME}"):
        res = call_client("session/request_permission", {
            "sessionId": sid,
            "toolCall": {"toolCallId": "t0", "title": "Run npm install", "kind": "execute",
                         "locations": [{"path": "/somewhere/else"}]},
            "options": [{"optionId": "allow", "name": "Allow once", "kind": "allow_once"},
                        {"optionId": "deny", "name": "Deny", "kind": "reject_once"}]})
        outcome = ((res or {}).get("result") or {}).get("outcome", {})
        update(sid, {"sessionUpdate": "agent_message_chunk",
                     "content": {"type": "text", "text": f"Permission answer: {outcome.get('optionId', 'cancelled')}\n"}})

    def write(rel, text):
        path = str(Path(cwd) / rel)
        update(sid, {"sessionUpdate": "tool_call", "toolCallId": rel, "title": f"Write {rel}", "kind": "edit",
                     "status": "in_progress", "locations": [{"path": path}]})
        call_client("fs/write_text_file", {"sessionId": sid, "path": path, "content": text})
        update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": rel, "status": "completed"})

    text, err = do_work(NAME, prompt, cwd, write)
    if err == "limit":
        send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32000, "message": text}})
        return
    for piece in [text[i:i + 40] for i in range(0, len(text), 40)]:
        if sid in CANCELLED:
            CANCELLED.discard(sid)
            send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "cancelled"}})
            return
        update(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": piece}})
    send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})


def main():
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        msg = json.loads(raw)
        if "method" not in msg:
            w = PENDING.get(msg.get("id"))
            if w:
                w["msg"] = msg
                w["ev"].set()
            continue
        m, p, rid = msg["method"], msg.get("params") or {}, msg.get("id")
        if m == "initialize":
            send({"jsonrpc": "2.0", "id": rid, "result": {
                "protocolVersion": 1, "agentCapabilities": {"loadSession": False},
                "agentInfo": {"name": f"mock-{NAME}", "version": "0.0-practice"},
                "authMethods": [{"id": "chatgpt", "name": "Sign in"}, {"id": "api-key", "name": "Use API key"}]}})
        elif m == "session/new":
            sid = uuid.uuid4().hex
            SESSIONS[sid] = {"cwd": p.get("cwd")}
            send({"jsonrpc": "2.0", "id": rid, "result": {
                "sessionId": sid,
                "models": {"availableModels": [{"modelId": "big/low", "name": "Big (low)"},
                                               {"modelId": "big/medium", "name": "Big (medium)"},
                                               {"modelId": "big/high", "name": "Big (high)"},
                                               {"modelId": "big-mini/medium", "name": "Big mini (medium)"}],
                           "currentModelId": "big/high"},
                "modes": {"availableModes": [{"id": "read-only", "name": "Read Only"}, {"id": "auto", "name": "Auto"},
                                             {"id": "full-access", "name": "Full Access"}], "currentModeId": "auto"}}})
        elif m in ("session/set_model", "session/set_mode", "session/set_config_option", "authenticate"):
            send({"jsonrpc": "2.0", "id": rid, "result": {}})
        elif m == "session/prompt":
            threading.Thread(target=handle_prompt, args=(rid, p), daemon=True).start()
        elif m == "session/cancel":
            CANCELLED.add(p.get("sessionId"))
        elif rid is not None:
            send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"no {m}"}})


if __name__ == "__main__":
    main()
