"""Window walkthrough for version 1.1 features with stand-in AIs. Usage: python ui_walkthrough2.py URL OUTDIR NOTES_DIR"""
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

URL, OUT, NOTES = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
OUT.mkdir(parents=True, exist_ok=True)
errors = []

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1600, "height": 1000})
    pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("dialog", lambda d: d.accept())
    pg.goto(URL)
    pg.wait_for_selector("#updBanner", timeout=15000)
    pg.screenshot(path=str(OUT / "01-update-banner.png"))
    pg.wait_for_selector("#npName")
    pg.fill("#npName", "Unit review sheets")
    pg.click("#npCreate")
    pg.wait_for_selector("#notesBtn")
    # project notes
    pg.click("#notesBtn")
    pg.fill("#notesTx", "Students use Desmos, so skip hand calculations.")
    pg.click("#nSave")
    time.sleep(0.5)
    # link a folder through the API (the folder picker needs a desktop)
    pid = pg.evaluate("G.pid")
    pg.evaluate(f"""async () => {{ const r = await api(`/api/project/${{G.pid}}/link`, {{path: {NOTES!r}, confirm: true}});
        G.ps.project = r.project; renderContext(); renderRequest(); }}""")
    time.sleep(0.3)
    pg.click("[data-mode=batch]")
    pg.fill("#req", "Make a one page review sheet for {item}")
    pg.click("#bPreview")
    time.sleep(0.5)
    pg.screenshot(path=str(OUT / "02-batch-setup.png"), full_page=True)
    pg.click("#runBtn")
    pg.wait_for_selector("section[aria-label=Batch] .pill.ok", timeout=90000)
    time.sleep(1)
    pg.screenshot(path=str(OUT / "03-batch-done.png"), full_page=True)
    pg.click("button.link[data-go=files]")
    pg.wait_for_selector(".flist [data-f]")
    time.sleep(0.5)
    pg.screenshot(path=str(OUT / "04-files.png"), full_page=True)
    pg.click("button.link[data-go=settings]")
    pg.wait_for_selector("#cpOn")
    pg.check("#cpOn")
    time.sleep(1)
    pg.click("button.link[data-go=settings]")
    pg.wait_for_selector("#sTest")
    pg.click("#sTest")
    pg.wait_for_selector("table.simple")
    pg.screenshot(path=str(OUT / "05-settings.png"), full_page=True)
    b.close()
print("console errors:", errors)
