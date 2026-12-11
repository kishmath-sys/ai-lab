"""Click-through test for the canvas layout with stand-in AIs. Usage: python ui_canvas.py URL OUTDIR"""
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

URL, OUT = sys.argv[1], Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)
errors = []


def spot(pg, a):
    return pg.evaluate(f"(() => {{ const s = cardSpot('{a}'); return [s.x, s.y]; }})()")


with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("dialog", lambda d: d.accept())
    pg.goto(URL)
    pg.wait_for_selector("#npName")
    pg.fill("#npName", "Canvas test")
    pg.click("#npCreate")
    pg.wait_for_selector("#req")
    pg.click("#top [data-layout=canvas]")
    pg.wait_for_selector(".board .panel")
    assert pg.evaluate("document.querySelectorAll('#links line').length") == 2  # relay: Codex to Claude, Claude to Antigravity
    assert "Codex to Claude Code (Build)" in pg.text_content("#linkText")
    x0, y0 = spot(pg, "codex")
    g0 = spot(pg, "antigravity")

    # drag a card by its title
    head = pg.locator("#panel-antigravity .ph .t h2").bounding_box()
    pg.mouse.move(head["x"] + 20, head["y"] + 8)
    pg.mouse.down()
    pg.mouse.move(head["x"] + 60, head["y"] + 208, steps=8)
    pg.mouse.up()
    time.sleep(0.8)
    ax, ay = spot(pg, "antigravity")
    assert [ax, ay] == [g0[0] + 40, g0[1] + 200], (g0, ax, ay)

    # move a card with the keyboard
    pg.focus("[data-move=codex]")
    pg.keyboard.press("ArrowRight")
    pg.keyboard.press("Shift+ArrowDown")
    time.sleep(0.8)
    assert spot(pg, "codex") == [x0 + 20, y0 + 80], spot(pg, "codex")
    assert "Codex card moved" in pg.text_content("#boardLive")

    # positions are saved with the project
    pg.reload()
    pg.wait_for_selector(".board .panel")
    assert spot(pg, "codex") == [x0 + 20, y0 + 80]
    assert spot(pg, "antigravity") == [g0[0] + 40, g0[1] + 200]
    print("move and save: ok")

    # a run on the canvas: the arrow into the working AI lights up
    pg.fill("#req", "Make a short lesson.")
    pg.click("#runBtn")
    pg.wait_for_function("document.querySelectorAll('#links line.live').length > 0", timeout=60000)
    pg.screenshot(path=str(OUT / "canvas-running.png"))
    pg.wait_for_selector(".banner .pill.ok", timeout=90000)
    pg.click("#boardReset")
    time.sleep(0.8)
    assert spot(pg, "codex") == [x0, y0]
    pg.screenshot(path=str(OUT / "canvas-done.png"))
    print("run and tidy: ok")

    # switch back to panels
    pg.click("#top [data-layout=panels]")
    pg.wait_for_selector(".panels .panel")
    assert not pg.query_selector(".board")
    print("panels again: ok")
    b.close()
print("console errors:", errors)
