"""Click-through test for team mode with stand-in AIs. Usage: python ui_team.py URL OUTDIR"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

URL, OUT = sys.argv[1], Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)
errors = []

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("dialog", lambda d: d.accept())
    pg.goto(URL)
    pg.wait_for_selector("#npName")
    pg.click("[data-t=team]")
    pg.fill("#npName", "Fractions unit")
    pg.click("#npCreate")
    pg.wait_for_selector("#req")
    assert "leads" in pg.inner_text("section[aria-label=Flow]")
    pg.fill("#req", "Make a short fractions lesson with an outline, a page and practice questions. [redo-once]")
    pg.click("#runBtn")
    pg.wait_for_selector("section[aria-label='Team tasks']", timeout=60000)
    pg.wait_for_function("document.querySelectorAll('.taskboard .task .pill.work').length > 0 || "
                         "document.querySelectorAll('.taskboard .task .pill.ok').length > 0", timeout=60000)
    pg.screenshot(path=str(OUT / "team-working.png"), full_page=True)
    pg.wait_for_selector(".banner .pill.ok", timeout=120000)
    text = pg.inner_text("section[aria-label='Team tasks']")
    assert "3 of 3 done" in text and "Sent back" in text, text
    pg.screenshot(path=str(OUT / "team-done.png"), full_page=True)
    pg.click("button.link[data-go=flow]")
    pg.wait_for_selector("#fbLeader")
    pg.select_option("#fbLeader", "codex")
    pg.click("#fbSave")
    pg.wait_for_selector("#req")
    assert "Codex" in pg.inner_text("section[aria-label=Flow]")
    print("team: ok")
    b.close()
print("console errors:", errors)
