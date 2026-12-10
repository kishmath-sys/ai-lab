"""Double-click (or use the desktop shortcut) to start AI Workspace."""
import os
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.chdir(HERE)

try:
    from aiw.app import main
    main()
except Exception:  # pythonw has no console, so leave a readable note
    from aiw.util import data_dir
    (data_dir() / "last-error.txt").write_text(traceback.format_exc(), encoding="utf-8")
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, "AI Workspace could not start. Details are in last-error.txt in "
                                            f"{data_dir()}", "AI Workspace", 0x10)
    except Exception:
        pass
