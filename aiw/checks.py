"""Checks the app runs itself, with the proof saved, so a pass never rests on an AI's word alone.

Each run ends as (the window shows these as Checks passed, A check failed and Not fully checked):
  verified   - every check this kind of project needs ran and passed
  refuted    - a check failed, or an AI changed the tests the checks rely on
  unverified - a check this kind of project needs couldn't run (for example no tests found), or nothing ran
These checks catch common problems. Passing them doesn't prove the work is correct or complete.
"""
import json
import re
import subprocess
from pathlib import Path

from . import a11y
from .projects import project_data_dir
from .util import NO_WINDOW, clean_env, file_hash, iter_project_files, now_iso, write_json

TEST_FILE_RE = re.compile(r"(^|/)(tests?/|test_[^/]+\.py$|[^/]+_test\.py$|[^/]+\.(test|spec)\.(js|ts|mjs)$)")


def test_files(root):
    return [rel for rel in iter_project_files(root) if TEST_FILE_RE.search(rel)]


def hash_tests(root):
    root = Path(root)
    return {rel: file_hash(root / rel) for rel in test_files(root)}


def _detect_tests(root):
    root = Path(root)
    pkg = root / "package.json"
    if pkg.exists():
        try:
            if json.loads(pkg.read_text(encoding="utf-8")).get("scripts", {}).get("test"):
                return ["npm", "test", "--silent"]
        except (OSError, ValueError):
            pass
    if any(rel.endswith(".py") for rel in test_files(root)):
        from .agents import python_exe
        return [python_exe(), "-m", "pytest", "-q"]
    return None


def _run(cmd, cwd, timeout=600):
    try:
        shell = isinstance(cmd, str)
        r = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, env=clean_env(), creationflags=NO_WINDOW, shell=shell)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except FileNotFoundError as exc:
        return None, f"Could not run: {exc}"
    except subprocess.TimeoutExpired:
        return 1, "Timed out."


def run_checks(project, run_id, changed, tests_before):
    root = Path(project["root"])
    proof = project_data_dir(project["id"]) / "proof" / run_id
    proof.mkdir(parents=True, exist_ok=True)
    wanted = list(project.get("checks") or [])
    if project.get("addons", {}).get("accessibility") and "html_scan" not in wanted:
        wanted.append("html_scan")
    results = []

    def add(name, status, detail, log=None):
        item = {"check": name, "status": status, "detail": detail}
        if log is not None:
            fname = f"{len(results) + 1:02d}-{re.sub(r'[^a-z0-9]+', '-', name.lower())}.txt"
            (proof / fname).write_text(log, encoding="utf-8")
            item["proof_file"] = fname
        results.append(item)

    if "files_changed" in wanted:
        if changed:
            add("Files were made or changed", "pass", ", ".join(changed[:12]) + (" ..." if len(changed) > 12 else ""))
        else:
            add("Files were made or changed", "fail", "No file in the project folder changed during this run.")

    if "html_scan" in wanted:
        pages = [c for c in changed if c.lower().endswith((".html", ".htm"))]
        if not pages:
            add("Accessibility scan", "skip", "No HTML page changed in this run.")
        for rel in pages[:10]:
            try:
                report = a11y.scan_html((root / rel).read_text(encoding="utf-8", errors="replace"))
            except OSError as exc:
                add(f"Accessibility scan: {rel}", "fail", str(exc))
                continue
            lines = [f"{i['level'].upper()} {i['rule']} {i['message']} {i['where']}" for i in report["issues"]]
            status = "fail" if report["errors"] else "pass"
            add(f"Accessibility scan: {rel}", status,
                f"{report['errors']} errors, {report['warnings']} warnings (screening, not a conformance test)",
                "\n".join(lines) or "No issues found.")

    if "tests_auto" in wanted:
        cmd = _detect_tests(root)
        if cmd:
            code, out = _run(cmd, root)
            add("Tests: " + " ".join(cmd), "pass" if code == 0 else "fail",
                "All tests passed." if code == 0 else "Tests failed or could not run.", out[-20000:])
        else:
            add("Tests", "skip", "No tests found to run.")

    for cmd in project.get("commands") or []:
        code, out = _run(cmd, root)
        add(f"Command: {cmd}", "pass" if code == 0 else "fail", f"Exit code {code}", out[-20000:])

    if "tamper" in wanted and tests_before:
        now = hash_tests(root)
        edited = sorted(rel for rel, h in tests_before.items() if now.get(rel) != h)
        if edited:
            add("Tests left as they were", "fail", "An AI changed or removed tests the checks rely on: "
                + ", ".join(edited) + ". If you asked for that, check the changes yourself.")
        else:
            add("Tests left as they were", "pass", "No existing test was changed.")

    ran = [r for r in results if r["status"] in ("pass", "fail")]
    skipped = [r for r in results if r["status"] == "skip"]
    reason = ""
    if any(r["status"] == "fail" for r in ran):
        verdict = "refuted"
        reason = "Failed: " + ", ".join(r["check"] for r in ran if r["status"] == "fail")
    elif not ran:
        verdict = "unverified"
        reason = "Nothing could be checked for this kind of work."
    elif skipped:  # a check this project needs didn't run, so don't call it a pass
        verdict = "unverified"
        reason = "Didn't run: " + "; ".join(f"{r['check']} ({r['detail']})" for r in skipped)
    else:
        verdict = "verified"
    summary = {"run": run_id, "at": now_iso(), "verdict": verdict, "reason": reason, "results": results,
               "proof_folder": str(proof)}
    write_json(proof / "checks.json", summary)
    return summary
