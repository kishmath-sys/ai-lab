"""Stand-in for the Claude Code command line tool (stream-json output). Used in practice mode and tests."""
import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mock_work import do_work  # noqa: E402


def out(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def main():
    args = sys.argv[1:]
    sid = args[args.index("--resume") + 1] if "--resume" in args else uuid.uuid4().hex
    mode = args[args.index("--permission-mode") + 1] if "--permission-mode" in args else "default"
    prompt = sys.stdin.read()
    cwd = Path.cwd()
    out({"type": "system", "subtype": "init", "session_id": sid})

    def write(rel, text):
        if mode == "plan":
            return
        p = cwd / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        tid = "toolu_" + uuid.uuid4().hex[:8]
        out({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Write", "id": tid,
                                                           "input": {"file_path": str(p)}}]}})
        out({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid}]}})

    if mode == "plan" and "Approved." not in prompt:
        text = "Plan: 1. Read the request. 2. Make the files. 3. Report back."
        out({"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}})
        out({"type": "result", "subtype": "success", "is_error": False, "result": text, "session_id": sid})
        return 0
    text, err = do_work("claude", prompt, cwd, write)
    if err == "limit":
        out({"type": "result", "subtype": "error_during_execution", "is_error": True, "result": text,
             "session_id": sid})
        sys.stderr.write(text + "\n")
        return 1
    out({"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}})
    out({"type": "result", "subtype": "success", "is_error": False, "result": text, "session_id": sid})
    return 0


if __name__ == "__main__":
    sys.exit(main())
