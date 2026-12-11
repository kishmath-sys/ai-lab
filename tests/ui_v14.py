"""Click-through test for the 1.4 features with stand-in AIs. Usage: python ui_v14.py URL OUTDIR"""
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

URL, OUT = sys.argv[1], Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)
errors = []


def new_project(pg, name, template=None):
    pg.click("button[data-go=new]")
    pg.wait_for_selector("#npName")
    if template:
        pg.click(f"[data-t={template}]")
    pg.fill("#npName", name)
    pg.click("#npCreate")


with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("dialog", lambda d: d.accept())
    pg.goto(URL)
    pg.wait_for_selector("#npName")
    pg.fill("#npName", "Fractions unit")
    pg.click("#npCreate")
    pg.wait_for_selector("#req")

    # 1. a run: honest labels, and the recap gets written
    pg.fill("#req", "Make a short fractions lesson.")
    pg.click("#runBtn")
    pg.wait_for_selector(".banner .pill.ok", timeout=90000)
    assert "Checks passed" in pg.inner_text("#runArea") and "doesn't prove the work is right" in pg.inner_text("#runArea")
    pg.wait_for_function("(G.ps.transcripts.claude || []).some(m => (m.text || '').includes('Updated the project recap'))",
                         timeout=60000)
    print("run and recap: ok")

    # 2. the left menu stays in view when the page scrolls
    pg.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    time.sleep(0.3)
    box = pg.locator("nav.side button[data-go=new]").bounding_box()
    assert box and 0 <= box["y"] < 300, box
    pg.evaluate("window.scrollTo(0, 0)")
    print("left menu stays: ok")

    # 3. Clear starts the AI fresh
    pg.click("#panel-claude [data-clear]")
    pg.wait_for_function("document.querySelector('#toast').innerText.includes('starts fresh')", timeout=10000)
    print("clear: ok")

    # 4. flow builder: permissions and add-ons
    pg.click("button.link[data-go=flow]")
    pg.wait_for_selector("#fbPerm")
    pg.select_option("#fbPerm", "plan")
    pg.check("#fbCmds")
    pg.uncheck("[data-fbaddon=recap]")
    pg.click("#fbSave")
    pg.wait_for_selector("#req")
    pj = pg.evaluate("proj()")
    assert pj["permission"] == "plan" and pj["ask_commands"] is True and pj["addons"]["recap"] is False, pj
    assert "Plan only" in pg.inner_text("#main")
    pg.click("button.link[data-go=flow]")
    pg.wait_for_selector("#fbPerm")
    pg.select_option("#fbPerm", "auto")
    pg.check("[data-fbaddon=recap]")
    pg.click("#fbSave")
    pg.wait_for_selector("#req")
    print("permissions and add-ons: ok")

    # 5. open chat: discussion with an automatic summary
    new_project(pg, "Teaching talk", "open_chat")
    pg.wait_for_selector("#discBtn")
    pg.fill("#askAll", "What is the best way to introduce fractions?")
    pg.select_option("#discRounds", "2")
    pg.click("#discBtn")
    pg.wait_for_selector("#discStop", timeout=10000)
    pg.screenshot(path=str(OUT / "discussion-running.png"), full_page=True)
    pg.wait_for_selector("#discOpen", timeout=90000)
    assert "summary is saved as discussion-summary-" in pg.inner_text("#discBox")
    pg.click("#discOpen")
    pg.wait_for_selector(".flist [data-f]")
    time.sleep(1)
    assert pg.evaluate("G.fileSel").startswith("discussion-summary-")
    print("discussion: ok")

    # 6. past projects: bring the first project's recap in
    pg.click("button.link[data-go=workspace]")
    pg.wait_for_selector("#pastBtn")
    pg.click("#pastBtn")
    pg.wait_for_selector("#dlg[open]")
    assert "Fractions unit" in pg.inner_text("#dlg") and "Teaching talk" not in pg.inner_text("#dlg .db")
    pg.screenshot(path=str(OUT / "past-projects.png"))
    pg.check("#dlg input[value='Fractions unit.md']")
    pg.click("#pastSave")
    pg.wait_for_function("document.querySelector('#pastBtn').innerText.includes('(1)')")
    print("past projects: ok")

    # 7. remove a project, keeping its folder
    pg.click("#removeProj")
    pg.wait_for_selector("#dlg[open] #rmGo")
    pg.screenshot(path=str(OUT / "remove-project.png"))
    pg.click("#rmGo")
    pg.wait_for_function("!G.st.projects.some(x => x.name === 'Teaching talk')", timeout=10000)
    assert not pg.query_selector("#dlg[open]")
    assert pg.evaluate("G.st.projects.length") == 1
    print("remove project: ok")
    assert "of null" not in pg.inner_text("#toast"), pg.inner_text("#toast")
    b.close()
print("console errors:", errors)
