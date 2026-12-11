"""Accessibility audit of every view with axe-core (WCAG 2.1 A and AA) plus a keyboard focus check.
Uses stand-in AIs. Get axe-core with:  npm install axe-core
Usage: python a11y_audit.py URL path/to/axe.min.js OUTDIR"""
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

URL, AXE, OUT = sys.argv[1], Path(sys.argv[2]).read_text(encoding="utf-8"), Path(sys.argv[3])
OUT.mkdir(parents=True, exist_ok=True)
TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"]
found = {}
errors = []

FOCUS_CHECK = """() => {
  const el = document.activeElement; if (!el || el === document.body) return null;
  // A visually hidden input shows its focus on its label; a checkbox's click target includes its label.
  const lab = el.labels && el.labels[0];
  const shown = el.classList.contains('sr') && lab ? lab : el;
  const cs = getComputedStyle(shown);
  const visible = (cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) >= 2) || (cs.boxShadow && cs.boxShadow !== 'none');
  const r = ((el.type === 'checkbox' || el.type === 'radio') && lab ? lab : shown).getBoundingClientRect();
  return {tag: el.tagName, id: el.id, text: (el.getAttribute('aria-label') || el.textContent || el.value || '').trim().slice(0, 40),
          visible, w: Math.round(r.width), h: Math.round(r.height)};
}"""


def audit(pg, name, context=None):
    pg.evaluate(AXE)
    res = pg.evaluate("""async ([ctx, tags]) => { const r = await axe.run(ctx || document, {runOnly: {type: 'tag', values: tags}});
      return r.violations.map(v => ({id: v.id, impact: v.impact, help: v.help, nodes: v.nodes.slice(0, 6).map(n => n.target.join(' ') + ' :: ' + n.failureSummary.split('\\n').slice(1, 3).join(' '))})); }""",
                      [context, TAGS])
    found[name] = res
    pg.screenshot(path=str(OUT / f"{name}.png"), full_page=True)
    print(f"{name}: {len(res)} problem types")


def tab_walk(pg, name, presses=80):
    bad, seen = [], 0
    for _ in range(presses):
        pg.keyboard.press("Tab")
        info = pg.evaluate(FOCUS_CHECK)
        if not info:
            continue
        seen += 1
        if not info["visible"]:
            bad.append(info)
        if info["w"] < 24 or info["h"] < 24:
            bad.append(dict(info, small=True))
    found[name + "-keyboard"] = [{"id": "focus", "impact": "serious", "help": "focus not visible or target too small",
                                  "nodes": [json.dumps(b) for b in bad[:15]]}] if bad else []
    print(f"{name} keyboard: {seen} stops, {len(bad)} problems")


with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("dialog", lambda d: d.accept())
    pg.goto(URL)
    pg.wait_for_selector("#npName")
    audit(pg, "01-new-project")
    tab_walk(pg, "01-new-project", 60)
    pg.fill("#npName", "Audit")
    pg.click("#npCreate")
    pg.wait_for_selector("#req")
    audit(pg, "02-workspace")
    pg.evaluate("document.activeElement.blur()")
    tab_walk(pg, "02-workspace", 90)
    pg.click("#notesBtn")
    pg.wait_for_selector("#notesTx")
    audit(pg, "03-notes-dialog")
    pg.keyboard.press("Escape")
    pg.fill("#req", "Make a lesson. Jordan Ellis (jellis@example.edu) scored 54. [choice-test]")
    pg.click("#runBtn")
    pg.wait_for_selector("#dlg[open]")
    audit(pg, "04-privacy-dialog")
    pg.click("#pvSend")
    pg.wait_for_selector("[data-pending] [data-answer]", timeout=60000)
    audit(pg, "05-choice-card")
    pg.click("[data-pending] [data-answer] >> nth=0")
    pg.wait_for_selector(".banner .pill.ok", timeout=90000)
    audit(pg, "06-run-done")
    pg.click("#top [data-layout=canvas]")
    pg.wait_for_selector(".board .panel")
    audit(pg, "07-canvas")
    tab_walk(pg, "07-canvas", 60)
    pg.click("#top [data-layout=panels]")
    pg.wait_for_selector(".panels .panel")
    pg.click("[data-mode=batch]")
    audit(pg, "08-batch")
    pg.click("[data-mode=once]")
    pg.click("button.link[data-go=flow]")
    pg.wait_for_selector("#fbSave")
    audit(pg, "09-flow-relay")
    pg.check("input[name=mode][value=team]")
    pg.wait_for_selector("#fbLeader")
    audit(pg, "10-flow-team")
    pg.click("#fbSave")
    pg.wait_for_selector("#req")
    pg.fill("#req", "Build a small lesson as a team.")
    pg.click("#runBtn")
    pg.wait_for_selector("section[aria-label='Team tasks']", timeout=60000)
    pg.wait_for_selector(".banner .pill.ok", timeout=120000)
    audit(pg, "11-team-done")
    pg.click("button.link[data-go=files]")
    pg.wait_for_selector(".flist [data-f]")
    audit(pg, "12-files")
    tab_walk(pg, "12-files", 50)
    pg.click("button.link[data-go=usage]")
    pg.wait_for_selector("#usRefresh")
    audit(pg, "13-usage")
    pg.click("button.link[data-go=settings]")
    pg.wait_for_selector("#ntTest")
    audit(pg, "14-settings")
    tab_walk(pg, "14-settings", 60)
    # 1.4: open chat discussion, Past projects and Remove project
    pg.click("button[data-go=new]")
    pg.wait_for_selector("#npName")
    pg.click("[data-t=open_chat]")
    pg.fill("#npName", "Audit chat")
    pg.click("#npCreate")
    pg.wait_for_selector("#discBtn")
    audit(pg, "15-open-chat")
    pg.fill("#askAll", "How should I introduce fractions?")
    pg.click("#discBtn")
    pg.wait_for_selector("#discStop", timeout=10000)
    audit(pg, "16-discussion-running")
    pg.wait_for_selector("#discOpen", timeout=90000)
    audit(pg, "17-discussion-done")
    pg.click("#pastBtn")
    pg.wait_for_selector("#dlg[open]")
    audit(pg, "18-past-projects")
    pg.keyboard.press("Escape")
    pg.click("#removeProj")
    pg.wait_for_selector("#dlg[open] #rmGo")
    audit(pg, "19-remove-project")
    tab_walk(pg, "19-remove-project", 12)
    pg.keyboard.press("Escape")
    b.close()

(OUT / "report.json").write_text(json.dumps(found, indent=1), encoding="utf-8")
rules = {}
for view, vs in found.items():
    for v in vs:
        rules.setdefault(v["id"], {"impact": v["impact"], "help": v["help"], "views": [], "nodes": []})
        rules[v["id"]]["views"].append(view)
        rules[v["id"]]["nodes"].extend(v["nodes"][:3])
for rid, r in sorted(rules.items(), key=lambda x: x[1]["impact"] or ""):
    print(f"\n[{r['impact']}] {rid}: {r['help']}\n  views: {', '.join(r['views'])}")
    for n in r["nodes"][:5]:
        print("   -", n[:220])
print("\npage errors:", errors)
print("TOTAL problem types:", len(rules))
