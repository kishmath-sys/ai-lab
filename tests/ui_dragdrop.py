"""Click-through test for drag and drop, Ctrl+V pasting and chat attachments, with stand-in AIs.
Usage: python ui_dragdrop.py URL PROJECTS_DIR OUTDIR"""
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

URL, PROJECTS, OUT = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
OUT.mkdir(parents=True, exist_ok=True)
errors = []

MAKE_FILES = """async () => {
  const c = document.createElement('canvas'); c.width = 120; c.height = 80;
  const g = c.getContext('2d'); g.fillStyle = '#1D4ED8'; g.fillRect(0, 0, 120, 80); g.fillStyle = '#fff'; g.fillRect(20, 20, 80, 40);
  const png = await new Promise(r => c.toBlob(r, 'image/png'));
  window.__png = png;
  window.__dt = (files) => { const dt = new DataTransfer(); files.forEach(f => dt.items.add(f)); return dt; };
}"""


def drop(pg, js_files):
    pg.evaluate(f"""() => {{
      const dt = __dt({js_files}); const card = document.querySelector('#reqCard');
      card.dispatchEvent(new DragEvent('dragenter', {{bubbles: true, dataTransfer: dt}}));
      window.__hl = card.classList.contains('dropping');
      card.dispatchEvent(new DragEvent('dragover', {{bubbles: true, cancelable: true, dataTransfer: dt}}));
      window.__dropPrevented = !card.dispatchEvent(new DragEvent('drop', {{bubbles: true, cancelable: true, dataTransfer: dt}}));
    }}""")


with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("dialog", lambda d: d.accept())
    pg.goto(URL)
    pg.wait_for_selector("#npName")
    pg.fill("#npName", "Drop test")
    pg.click("#npCreate")
    pg.wait_for_selector("#req")
    pg.evaluate(MAKE_FILES)

    # 1. drop a text file and an image onto the request box
    drop(pg, "[new File(['Chapter notes, nothing private.'], 'notes.txt', {type: 'text/plain'}), new File([__png], 'diagram.png', {type: 'image/png'})]")
    pg.wait_for_function("document.querySelectorAll('#atts li').length === 2")
    assert pg.evaluate("window.__hl"), "drop area did not highlight"
    assert pg.evaluate("window.__dropPrevented"), "browser default drop was not blocked"
    assert pg.evaluate("!document.querySelector('#reqCard').classList.contains('dropping')")
    assert pg.query_selector("#atts img.att-thumb"), "no image preview"
    assert "Images can't be checked" in pg.inner_text("#atts")
    print("drop: ok")

    # 2. paste a screenshot with Ctrl+V
    pg.evaluate("""() => { const dt = __dt([new File([__png], 'image.png', {type: 'image/png'})]);
      document.querySelector('#req').dispatchEvent(new ClipboardEvent('paste', {bubbles: true, cancelable: true, clipboardData: dt})); }""")
    pg.wait_for_function("document.querySelectorAll('#atts li').length === 3")
    names = pg.evaluate("G.uploads.map(u => u.name)")
    assert any(n.startswith("pasted-image-") and n.endswith(".png") for n in names), names
    print("paste: ok", names[-1])
    pg.screenshot(path=str(OUT / "attached.png"), full_page=True)

    # 3. a dropped folder offers to link it
    pg.evaluate("() => { window.linkFolder = async () => { window.__linked = true; }; }")
    pg.evaluate("() => handleDropped([], ['Lecture notes'])")
    time.sleep(0.3)
    assert pg.evaluate("window.__linked === true"), "folder drop did not start linking"
    print("folder: ok")

    # 4. run with the attachments: the privacy check lists the images, then the files land in inputs
    pg.fill("#req", "Make a one page summary of the attached notes and use the diagram.")
    pg.click("#runBtn")
    pg.wait_for_selector("#dlg[open]")
    assert "diagram.png" in pg.inner_text("#dlg")
    pg.screenshot(path=str(OUT / "privacy-images.png"))
    pg.click("#pvSend")
    pg.wait_for_selector(".banner .pill.ok", timeout=90000)
    inputs = sorted(f.name for f in (PROJECTS / "Drop test" / "inputs").iterdir())
    assert "notes.txt" in inputs and "diagram.png" in inputs and any(n.startswith("pasted-image-") for n in inputs), inputs
    print("run inputs: ok", inputs)

    # 5. batch mode turns away dropped files
    pg.click("[data-mode=batch]")
    drop(pg, "[new File(['x'], 'one.txt', {type: 'text/plain'})]")
    time.sleep(0.5)
    assert "Batch runs take their files" in pg.inner_text("#toast")
    assert pg.evaluate("G.uploads.length") == 0
    pg.click("[data-mode=once]")
    print("batch: ok")

    # 6. open chat: a dropped file goes with the next message
    pg.evaluate("""async () => { G.ps.project = await api(`/api/project/${G.pid}/update`, {flow: Object.assign({}, proj().flow, {mode: 'chat'})});
      renderRequest(); renderRunArea(); }""")
    pg.wait_for_selector("#askAll")
    drop(pg, "[new File(['Week 3 outline'], 'outline.txt', {type: 'text/plain'})]")
    pg.wait_for_function("document.querySelectorAll('#atts li').length === 1")
    pg.fill("#askAll", "What would you add to this outline?")
    pg.click("#askAllBtn")
    pg.wait_for_function("G.uploads.length === 0")
    time.sleep(1.5)
    said = pg.evaluate("Object.values(G.ps.transcripts).flat().filter(m => m.role === 'you').map(m => m.text).join('\\n')")
    assert "I attached this file in the project folder" in said and "inputs/outline.txt" in said, said
    print("chat: ok")

    # 7. dropping outside a project does not navigate away
    pg.click("button.link[data-go=settings]")
    pg.wait_for_selector("#sTest")
    pg.evaluate("""() => { const dt = __dt([new File(['x'], 'a.txt')]);
      window.__prevented = !document.body.dispatchEvent(new DragEvent('drop', {bubbles: true, cancelable: true, dataTransfer: dt})); }""")
    assert pg.evaluate("window.__prevented") and "Open a project" in pg.inner_text("#toast")
    print("outside project: ok")
    b.close()
print("console errors:", errors)
