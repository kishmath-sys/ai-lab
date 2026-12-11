"""AI Workspace installer, written in Python so Windows Smart App Control doesn't block it
(Smart App Control blocks unsigned PowerShell scripts, but Python itself is signed).

How to run it:
  1. Open the unzipped ai-workspace folder in File Explorer.
  2. Click the address bar, type  cmd  and press Enter.
  3. Type  py -3 install.py  and press Enter.
     If Windows says 'py' is not recognized, type  python install.py  instead.

It copies the program to C:\\ai-workspace (or the folder you give it), adds what it needs,
makes a desktop shortcut and checks the three AIs. An older AI Lab install is not touched.
"""
import base64
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TARGET = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("C:/ai-workspace")
SKIP = {"docs", ".github", "__pycache__", ".pytest_cache", ".git"}
API_KEYS = ["ANTHROPIC_API_KEY", "OPENAI_API_KEY", "CODEX_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"]


def head(text):
    print(f"\n== {text} ==", flush=True)


def say(text):
    print(f"  {text}", flush=True)


def tool(name):
    extra = [Path(os.environ.get("APPDATA", "")) / "npm", Path(os.environ.get("LOCALAPPDATA", "")) / "Antigravity"]
    found = shutil.which(name)
    if found:
        return found
    for folder in extra:
        for ext in (".cmd", ".exe"):
            p = folder / (name + ext)
            if p.exists():
                return str(p)
    return None


def run(args, **kw):
    try:
        return subprocess.run(args, **kw).returncode
    except OSError as exc:
        say(f"Could not run {args[0]}: {exc}")
        return 1


def copy_program():
    """Copy each file's contents into fresh files (so the copies are your own local files)."""
    count = 0
    if HERE == TARGET.resolve():
        return 0  # never copy a folder onto itself
    for dirpath, dirnames, filenames in os.walk(HERE):
        dirnames[:] = [d for d in dirnames if d not in SKIP]
        for name in filenames:
            src = Path(dirpath) / name
            rel = src.relative_to(HERE)
            dest = TARGET / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists():
                dest.unlink()
            dest.write_bytes(src.read_bytes())
            count += 1
    return count


def desktop():
    try:
        import ctypes
        from ctypes import wintypes
        buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
        ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf)  # the real Desktop, even with OneDrive
        if buf.value:
            return Path(buf.value)
    except (AttributeError, OSError):
        pass
    return Path.home() / "Desktop"


def make_shortcut():
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if not pythonw.exists():
        pythonw = Path(sys.executable)
    target_script = TARGET / "AI Workspace.pyw"
    lnk = desktop() / "AI Workspace.lnk"
    ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}');"
          f"$s.TargetPath='{pythonw}';$s.Arguments='\"{target_script}\"';"
          f"$s.WorkingDirectory='{TARGET}';$s.Description='AI Workspace';$s.Save()")
    encoded = base64.b64encode(ps.encode("utf-16-le")).decode("ascii")
    run(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if lnk.exists():
        return f"Made the 'AI Workspace' shortcut on your desktop."
    launcher = desktop() / "AI Workspace.pyw"
    launcher.write_text(
        "import runpy, sys\n"
        f"sys.path.insert(0, r'{TARGET}')\n"
        f"runpy.run_path(r'{target_script}', run_name='__main__')\n", encoding="utf-8")
    return "Made 'AI Workspace' on your desktop (a small Python launcher). Double-click it to start."


def main():
    if os.name != "nt":
        print("This installer is for Windows.")
        return 1
    version = (HERE / "aiw" / "version.py").read_text(encoding="utf-8").split('"')[1]
    print(f"Installing AI Workspace {version}")

    if HERE == TARGET.resolve():
        head(f"Program folder: {TARGET}")
        say("Running from the install folder already, so there is nothing to copy.")
    else:
        head(f"Copying the program to {TARGET}")
        say(f"Copied {copy_program()} files.")

    head("Python packages")
    run([sys.executable, "-m", "pip", "install", "--user", "--upgrade", "--quiet", "python-docx", "pypdf", "pytest"])
    say("Added python-docx (Word copies), pypdf (privacy check for PDFs) and pytest (code checks).")

    head("Node.js")
    if not tool("npm"):
        say("Node.js not found. Installing it with winget...")
        run(["winget", "install", "-e", "--id", "OpenJS.NodeJS.LTS", "--accept-source-agreements",
             "--accept-package-agreements"])
        say("If Node.js was just installed, close this window, open a new one, and run the installer again.")
        if not tool("npm"):
            return 1
    npm = tool("npm")
    say("Node.js is ready.")

    head("The AI tools (your plans pay for them, no API keys)")
    if not tool("claude"):
        say("Installing Claude Code...")
        run([npm, "install", "-g", "@anthropic-ai/claude-code"])
    else:
        say("Claude Code is installed.")
    if not tool("codex"):
        say("Installing the Codex command line tool...")
        run([npm, "install", "-g", "@openai/codex"])
    else:
        say("Codex is installed.")
    say("Installing or updating the Codex connector (codex-acp)...")
    run([npm, "install", "-g", "@agentclientprotocol/codex-acp"])
    if tool("copilot"):
        say("Copilot is installed (optional; turn it on in Settings).")
    else:
        say("Copilot (optional): when you have it, use Install Copilot in AI Workspace's Settings.")
    if tool("agy"):
        say("Antigravity is installed.")
    else:
        say("Antigravity isn't installed. Install it from https://antigravity.google/cli (Windows),")
        say("then run this installer again.")

    for key in API_KEYS:
        if os.environ.get(key):
            say(f"Note: {key} is set on this computer. AI Workspace removes it before starting an AI,")
            say("so your plans are used, not pay-per-use API billing.")

    head("Desktop shortcut")
    say(make_shortcut())

    head("Checking the AIs")
    run([sys.executable, "-m", "aiw.selftest"], cwd=str(TARGET))

    head("Sign in once to each AI if you haven't already")
    say("Claude Code:  type  claude  in a new window and follow the sign-in (Pro or Max plan).")
    say("Codex:        type  codex login  (sign in with ChatGPT).")
    say("Antigravity:  type  agy  and sign in with Google, or type  agy acp --login")
    say("In AI Workspace, Settings, 'Check sign-ins' confirms all three.")
    print("\nAll set. Open 'AI Workspace' from your desktop.")
    print("Future updates install from inside the app: download the new zip and press Install update.")
    return 0


if __name__ == "__main__":
    code = main()
    try:
        input("\nPress Enter to close")
    except EOFError:
        pass
    sys.exit(code)
