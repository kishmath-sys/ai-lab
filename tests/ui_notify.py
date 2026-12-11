"""Click-through test for Windows notifications and the removed Gmail notice, with stand-in AIs.
Usage: python ui_notify.py URL"""
import sys
import time

from playwright.sync_api import sync_playwright

URL = sys.argv[1]
errors = []
SPY = """() => {
  window.__notes = [];
  window.Notification = class { constructor(t, o) { window.__notes.push({title: t, body: (o || {}).body}); }
    static get permission() { return 'granted'; } static requestPermission() { return Promise.resolve('granted'); } close() {} };
  document.hasFocus = () => false;  // pretend you're in another window
}"""

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("dialog", lambda d: d.accept())
    pg.add_init_script(SPY.replace("() => {", "(() => {", 1) + ")();")
    pg.goto(URL)
    pg.wait_for_selector("#npName")
    assert "Gmail" not in pg.inner_text("body"), "Gmail add-on still offered"
    pg.fill("#npName", "Notify test")
    pg.click("#npCreate")
    pg.wait_for_selector("#req")
    pg.fill("#req", "Make a short handout. [choice-test]")
    pg.click("#runBtn")
    pg.wait_for_function("window.__notes.some(n => n.title.includes('needs you'))", timeout=60000)
    pg.wait_for_selector("[data-pending] [data-answer]", timeout=30000)
    pg.click("[data-pending] [data-answer] >> nth=0")
    pg.wait_for_function("window.__notes.some(n => n.title.includes('run finished'))", timeout=90000)
    notes = pg.evaluate("window.__notes")
    print("notifications:", [n["title"] for n in notes])
    pg.click("button.link[data-go=settings]")
    pg.wait_for_selector("#ntTest")
    assert "Gmail" not in pg.inner_text("#main")
    pg.click("#ntTest")
    time.sleep(0.3)
    assert pg.evaluate("window.__notes.some(n => n.body.includes('Notifications are working'))")
    pg.uncheck("#ntDone")
    time.sleep(0.5)
    saved = pg.evaluate("api('/api/settings', {})")
    assert saved["notifications"]["finished"] is False, saved["notifications"]
    assert "gmail" not in saved
    pg.screenshot(path="/tmp/notify-settings.png", full_page=True)
    print("settings: ok")
    b.close()
print("console errors:", errors)
