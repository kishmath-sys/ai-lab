/* AI Workspace window. Plain JavaScript, no build step. */
"use strict";
const TOKEN = new URLSearchParams(location.search).get("token") || "";
const store = {get: k => { try { return localStorage.getItem(k); } catch (e) { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* storage off */ } }};
const G = {st: null, pid: store.get("aiw.pid"), ps: null, view: "workspace", uploads: [],
  files: null, fileSel: null, fileView: null, newp: null, flow: null, selftest: null, agentState: {},
  draftReq: "", chatText: "", update: null, runMode: "once",
  batchSrc: {kind: "folder", folder: "", pattern: "*.docx, *.pdf, *.txt, *.md", items: ""}};
const BATCH_SPLIT = "\n\n=== BATCH ITEMS ===\n";
const THINK = ["low", "medium", "high"];
const STATUS = {running: ["Working", "work"], paused: ["Paused", "warn"], needs_you: ["Needs you", "warn"],
  finishing: ["Checking", "work"], done: ["Done", "ok"], stopped: ["Stopped", "bad"], failed: ["Failed", "bad"],
  interrupted: ["Interrupted", "warn"]};
const VERDICT = {verified: ["Checks passed", "ok"], refuted: ["A check failed", "bad"], unverified: ["Not fully checked", "warn"]};
const HIDDEN_ROLES = ["draft", "merge", "discuss", "sign_off", "team_plan", "team_task", "team_combine", "verdict"];

// ------------------------------------------------------------------ helpers
const $ = (s, r = document) => r.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
async function api(path, body) {
  const opt = body === undefined ? {headers: {"X-Token": TOKEN}} :
    {method: "POST", headers: {"X-Token": TOKEN, "Content-Type": "application/json"}, body: JSON.stringify(body)};
  const r = await fetch(path + (body === undefined ? (path.includes("?") ? "&" : "?") + "token=" + encodeURIComponent(TOKEN) : ""), opt);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || ("Request failed: " + r.status));
  return data;
}
function toast(text, ms = 6000) {
  const d = document.createElement("div"); d.textContent = text; $("#toast").appendChild(d);
  while ($("#toast").children.length > 4) $("#toast").firstElementChild.remove();
  setTimeout(() => d.remove(), ms);
}
async function guard(fn) { try { return await fn(); } catch (e) { toast(e.message, 9000); } }
const agentCfg = a => (G.st?.settings?.agents || {})[a] || {label: a, color: "#555"};
const label = a => a === "you" ? "You" : a === "run" ? "Run" : agentCfg(a).label;
const color = a => agentCfg(a).color || "#555";
const proj = () => G.ps?.project;
const run = () => G.ps?.run;
const active = () => ["running", "paused", "needs_you", "finishing"].includes(run()?.status) || G.ps?.batch?.status === "running";
const icon = {
  pause: '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M9 5v14M15 5v14"/></svg>',
  play: '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><path d="M7 5l12 7-12 7z"/></svg>',
  stop: '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="6" y="6" width="12" height="12" rx="1"/></svg>',
  move: '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v18M3 12h18M12 3l-3 3M12 3l3 3M12 21l-3-3M12 21l3-3M3 12l3-3M3 12l3 3M21 12l-3-3M21 12l-3 3"/></svg>',
  arrow: '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#57606A" stroke-width="2" stroke-linecap="round"><path d="M5 12h14M13 6l6 6-6 6"/></svg>',
  gear: '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>'
};
function fmtText(t) {
  const parts = String(t || "").split(/```[a-zA-Z0-9]*\n?/);
  return parts.map((p, i) => i % 2 ? `<pre>${esc(p)}</pre>` : esc(p)).join("");
}

// ------------------------------------------------------------------ boot and live updates
async function boot() {
  if (!TOKEN) { document.body.innerHTML = "<p style='padding:24px'>Open AI Workspace from its desktop shortcut.</p>"; return; }
  G.st = await api("/api/state");
  if (!G.st.projects.find(p => p.id === G.pid)) G.pid = G.st.projects[0]?.id || null;
  if (G.pid) await loadProject(G.pid);
  else G.view = "new";
  render();
  connect();
  checkUpdate(); setInterval(checkUpdate, 120000);
  setupDropAndPaste();
  // The left menu stays in view below the top bar; it needs the top bar's height, which can change.
  const setTop = () => document.documentElement.style.setProperty("--toph", ($("#top")?.offsetHeight || 64) + "px");
  setTop(); if (window.ResizeObserver) new ResizeObserver(setTop).observe($("#top"));
}
async function checkUpdate() {
  try { const r = await api("/api/update/check"); G.update = r.update; renderUpdateBanner(); } catch (e) { /* offline is fine */ }
}
function renderUpdateBanner() {
  let el = $("#updBanner");
  if (!G.update) { if (el) el.remove(); return; }
  if (!el) { el = document.createElement("div"); el.id = "updBanner"; el.className = "banner ok"; el.style.margin = "12px 16px 0";
    el.setAttribute("role", "region"); el.setAttribute("aria-label", "Update available");
    $("#app").insertBefore(el, $(".body")); }
  el.innerHTML = `<b>AI Workspace ${esc(G.update.version)} is ready to install.</b><span class="muted">Found ${esc(G.update.name)} in your Downloads.</span>
    <div class="grow"></div><button class="btn primary small" id="updGo">Install update</button>`;
  $("#updGo").onclick = () => installUpdate(G.update.path);
}
async function installUpdate(path) {
  if (!confirm("Install the update now? AI Workspace closes and reopens in a new window. Your projects and settings are kept.")) return;
  await guard(async () => {
    const r = await api("/api/update/apply", {path});
    document.body.innerHTML = `<p style="padding:24px">Updated to version ${esc(r.version)}. AI Workspace is reopening in a new window. You can close this one.</p>`;
  });
}
async function loadProject(pid) {
  G.pid = pid; store.set("aiw.pid", pid);
  G.ps = await api(`/api/project/${pid}`);
  G.uploads = []; G.files = null; G.fileSel = null; G.flow = null; G.addonsEdit = null;
  if (G.ps.run) lastStatus["run" + G.ps.run.id] = G.ps.run.status;
  if (G.ps.batch) lastStatus["batch" + G.ps.batch.id] = G.ps.batch.status;
}
async function refreshState() { G.st = await api("/api/state"); }

// ------------------------------------------------------------------ Windows notifications
const notifyPerm = () => ("Notification" in window) ? Notification.permission : "unsupported";
function notifyStateText() {
  return {granted: "Notifications are allowed.", denied: "Notifications are blocked for AI Workspace. To allow them, click the lock or tune icon at the left of the window's title bar, then turn on Notifications.",
    default: "AI Workspace needs your permission once to show notifications.", unsupported: "This browser can't show notifications. Open AI Workspace in Chrome or Edge."}[notifyPerm()];
}
function firstRunNotifyAsk() {
  // The first time you start a run, let Windows ask once whether AI Workspace may show notifications.
  const asked = store.get("aiw.notifyAsked") === "1"; store.set("aiw.notifyAsked", "1");
  if (!asked && notifyPerm() === "default") askNotifyPermission();
}
async function askNotifyPermission() { if (notifyPerm() === "default") { try { await Notification.requestPermission(); } catch (e) { /* older browsers */ } } }
const lastStatus = {};
function notify(title, body, pid, always) {
  if (notifyPerm() !== "granted") return;
  if (!always && document.visibilityState === "visible" && document.hasFocus()) return;  // you're looking at it already
  try {
    const n = new Notification(title, {body, tag: pid ? "aiw-" + pid : "aiw", renotify: true});
    n.onclick = () => { window.focus(); n.close(); if (pid && pid !== G.pid) guard(async () => { await loadProject(pid); G.view = "workspace"; render(); }); };
  } catch (e) { /* notifications unavailable */ }
}
function notifyFor(ev) {
  const nt = (G.st && G.st.settings && G.st.settings.notifications) || {};
  const pname = id => ((G.st && G.st.projects) || []).find(p => p.id === id)?.name || "A project";
  if (ev.type === "run" && ev.run) {
    const key = "run" + ev.run.id, prev = lastStatus[key], st = ev.run.status; lastStatus[key] = st;
    if (!prev || prev === st || ev.run.batch_id) return;
    if (nt.finished !== false && ["done", "failed", "stopped"].includes(st)) {
      const v = st === "done" ? (VERDICT[ev.run.verdict] || ["Done"])[0] : STATUS[st][0];
      notify(`${pname(ev.pid)}: run finished`, `Result: ${v}. ${(ev.run.request || "").slice(0, 90)}`, ev.pid);
    }
  } else if (ev.type === "batch" && ev.batch) {
    const key = "batch" + ev.batch.id, prev = lastStatus[key], st = ev.batch.status; lastStatus[key] = st;
    if (prev && prev !== st && nt.finished !== false && ["done", "failed"].includes(st))
      notify(`${pname(ev.pid)}: batch ${st === "done" ? "finished" : "stopped with a problem"}`, `${ev.batch.done} of ${ev.batch.total} items done.`, ev.pid);
  } else if (ev.type === "discussion" && ev.discussion) {
    const key = "disc" + ev.discussion.id, prev = lastStatus[key], st = ev.discussion.status; lastStatus[key] = st;
    if (prev === "running" && st !== "running" && nt.finished !== false)
      notify(`${pname(ev.pid)}: discussion ${st === "done" ? "finished" : "stopped"}`, discText(ev.discussion), ev.pid);
  } else if (ev.type === "pending" && ev.item && nt.needs_you !== false) {
    notify(`${label(ev.item.agent)} needs you`, `${pname(ev.pid)}: ${ev.item.title}`, ev.pid);
  }
}

function connect() {
  const es = new EventSource("/api/events?token=" + encodeURIComponent(TOKEN));
  es.onmessage = e => { try { onEvent(JSON.parse(e.data)); } catch (err) { console.error(err); } };
  es.onerror = () => { $("#conn") && ($("#conn").textContent = "Reconnecting..."); };
  es.onopen = () => { $("#conn") && ($("#conn").textContent = ""); };
}
let panelTimers = {};
function onEvent(ev) {
  const mine = ev.pid && ev.pid === G.pid && G.ps;
  notifyFor(ev);
  switch (ev.type) {
    case "agent":
      if (!mine) return;
      if (ev.kind === "turn_end") announce(`${label(ev.agent)} finished its turn. Its messages are in its ${layout() === "canvas" ? "card" : "panel"}.`);
      if (ev.kind === "turn_start" && ev.label) announce(`${label(ev.agent)} started: ${ev.label}.`);
      addToTranscript(ev.agent, ev.kind, ev);
      if (G.view === "workspace") schedulePanel(ev.agent);
      break;
    case "agent_state":
      G.agentState[ev.pid + ev.agent] = ev.state;
      if (mine && G.view === "workspace") schedulePanel(ev.agent, true);
      break;
    case "run":
      if (!mine) return;
      G.ps.run = ev.run;
      if (G.view === "workspace") { renderRunArea(); for (const a of proj().agents) schedulePanel(a, true); }
      break;
    case "pending":
      if (!mine) return;
      G.ps.pending = (G.ps.pending || []).filter(p => p.id !== ev.item.id).concat([ev.item]);
      if (G.view !== "workspace") toast(`${label(ev.item.agent)} needs you: ${ev.item.title}`);
      else announce(`${label(ev.item.agent)} needs you: ${ev.item.title}. The choices are in its ${layout() === "canvas" ? "card" : "panel"}.`);
      rerenderWorkspaceBits(ev.item.agent);
      break;
    case "pending_done":
      if (!mine) return;
      G.ps.pending = (G.ps.pending || []).filter(p => p.id !== ev.id);
      rerenderWorkspaceBits();
      break;
    case "notice":
      if (mine) toast(ev.text);
      break;
    case "usage":
      G.st.usage = ev.usage; renderTop();
      if (G.view === "usage") renderMain();
      break;
    case "files":
      if (mine && G.view === "files") loadFiles();
      break;
    case "settings":
      G.st.settings = ev.settings; break;
    case "discussion":
      if (!mine) return;
      G.ps.discussion = ev.discussion;
      if (G.view === "workspace") renderDisc();
      if (ev.discussion.status !== "running") announce(discText(ev.discussion));
      break;
    case "batch":
      if (!mine) return;
      G.ps.batch = ev.batch;
      if (G.view === "workspace") { renderRunArea(); if (!active()) renderRequest(); for (const a of proj().agents) schedulePanel(a, true); }
      break;
    case "project":
      if (mine) { G.ps.project = ev.project; }
      break;
  }
}
function rerenderWorkspaceBits(agent) {
  if (G.view !== "workspace" || !G.ps) return;
  renderRunArea();
  for (const a of proj().agents) schedulePanel(a, true);
}
function addToTranscript(agent, kind, d) {
  const T = G.ps.transcripts; const msgs = T[agent] = T[agent] || [];
  const last = msgs[msgs.length - 1];
  if (kind === "chunk") {
    if (last && last.role === "agent" && last.open) last.text += d.text || "";
    else msgs.push({role: "agent", text: d.text || "", open: true});
  } else if (kind === "turn_start") msgs.push({role: "turn", text: d.label || ""});
  else if (kind === "turn_end") { for (let i = msgs.length - 1; i >= 0; i--) if (msgs[i].open) { msgs[i].open = false; break; } }
  else if (kind === "thinking") return;
  else if (kind === "tool" && d.tool_id && msgs.slice(-12).some(m => m.role === "tool" && m.tool_id === d.tool_id)) {
    const m = msgs.slice(-12).reverse().find(m => m.role === "tool" && m.tool_id === d.tool_id);
    m.status = d.status; if (d.title) m.text = d.title;
  } else if (kind === "tool" && !(d.title || "").trim()) {
    return;
  } else if (["tool", "system", "you", "plan", "error"].includes(kind)) {
    msgs.push({role: kind, text: d.text || d.title || "", status: d.status, tool_id: d.tool_id, entries: d.entries});
  }
  if (msgs.length > 400) msgs.splice(0, msgs.length - 400);
}
const panelHdr = {};
function schedulePanel(agent, header = false) {
  panelHdr[agent] = panelHdr[agent] || header;
  if (panelTimers[agent]) return;
  panelTimers[agent] = requestAnimationFrame(() => {
    panelTimers[agent] = null; const h = panelHdr[agent]; panelHdr[agent] = false; renderPanel(agent, h);
  });
}

// ------------------------------------------------------------------ top bar and side bar
function render() { renderTop(); renderSide(); renderMain(); }
function renderTop() {
  const u = G.st?.usage || {};
  const chips = G.st.agent_order.map(a => {
    const e = u[a]; if (!e) return "";
    const left = e.five_h?.left; const txt = left == null ? "?" : `${e.live ? "" : "~"}${Math.round(left)}% left`;
    return `<button class="chip ${e.low ? "low" : ""}" data-go="usage" title="5-hour window, ${esc(e.source)}"><b style="color:${color(a)}">${esc(label(a))}</b> ${txt}</button>`;
  }).join("");
  const p = proj();
  const projSel = G.st.projects.length ? `<label class="row muted" style="gap:8px">Project
      <select id="projSel">${G.st.projects.map(x => `<option value="${x.id}" ${x.id === G.pid ? "selected" : ""}>${esc(x.name)}</option>`).join("")}</select></label>` : "";
  const controls = p && G.view === "workspace" && p.flow.mode !== "chat" ? `
      <div class="row" style="gap:8px">
        ${run()?.paused ? `<button class="btn" id="resumeAll" title="Resume all">${icon.play} <span class="lbl">Resume all</span></button>` : `<button class="btn" id="pauseAll" title="Pause all" ${active() ? "" : "disabled"}>${icon.pause} <span class="lbl">Pause all</span></button>`}
        <button class="btn danger" id="stopAll" title="Stop all" ${active() ? "" : "disabled"}>${icon.stop} <span class="lbl">Stop all</span></button>
      </div>` : "";
  $("#top").innerHTML = `
    <div class="logo"><div class="mark" aria-hidden="true">AW</div><h1>AI Workspace</h1></div>
    ${projSel}
    ${G.ps ? `<div class="seg" role="group" aria-label="Layout">
      <button data-layout="panels" aria-pressed="${layout() === "panels"}">Panels</button>
      <button data-layout="canvas" aria-pressed="${layout() === "canvas"}">Canvas</button>
    </div>` : ""}
    <span id="conn" class="muted small" aria-live="polite"></span>
    <div class="grow"></div>
    <div class="row chips" style="gap:8px" aria-label="Usage left">${chips}</div>
    ${controls}
    <button class="btn icon" data-go="settings" aria-label="Settings">${icon.gear}</button>`;
  $("#projSel")?.addEventListener("change", e => guard(async () => { await loadProject(e.target.value); G.view = "workspace"; render(); }));
  $("#pauseAll")?.addEventListener("click", () => control("pause_all"));
  $("#resumeAll")?.addEventListener("click", () => control("resume_all"));
  $("#stopAll")?.addEventListener("click", () => control("stop_all"));
  document.querySelectorAll("#top [data-layout]").forEach(b => b.onclick = () => guard(async () => {
    if (layout() === b.dataset.layout) return;
    G.ps.project = await api(`/api/project/${G.pid}/update`, {layout: b.dataset.layout});
    G.view = "workspace"; render();
    const live = $("#boardLive") || $("#conn"); if (live) live.textContent = b.dataset.layout === "canvas" ? "Canvas layout on." : "Panels layout on.";
  }));
  bindGo($("#top"));
}
function bindGo(root) { root.querySelectorAll("[data-go]").forEach(b => b.addEventListener("click", () => go(b.dataset.go))); }
function go(view) { G.view = view; render(); $("#main").focus(); }
function renderSide() {
  const links = [["workspace", "Workspace"], ["flow", "Flow builder"], ["files", "Files and undo points"], ["usage", "Usage and backups"], ["settings", "Settings"]];
  $("#side").innerHTML = `
    <button class="btn" data-go="new" style="border-style:dashed;margin-bottom:8px">New project</button>
    ${G.pid ? links.map(([v, t]) => `<button class="link" data-go="${v}" ${G.view === v ? 'aria-current="true"' : ""}>${t}</button>`).join("") : ""}
    <h2>Projects</h2>
    ${G.st.projects.map(p => `<button class="proj" data-pid="${p.id}" ${p.id === G.pid ? 'aria-current="true"' : ""}>${esc(p.name)}<small>${esc(G.st.templates[p.template]?.label || p.template)}${p.exists ? "" : " (folder missing)"}</small></button>`).join("") || '<p class="muted small">No projects yet.</p>'}`;
  bindGo($("#side"));
  $("#side").querySelectorAll("[data-pid]").forEach(b => b.addEventListener("click", () => guard(async () => {
    await loadProject(b.dataset.pid); G.view = "workspace"; render();
  })));
}
const VIEW_NAMES = {workspace: "Workspace", new: "New project", flow: "Flow builder", files: "Files and undo points", usage: "Usage and backups", settings: "Settings"};
function renderMain() {
  const views = {workspace: viewWorkspace, new: viewNew, flow: viewFlow, files: viewFiles, usage: viewUsage, settings: viewSettings};
  if (!G.pid && !["new", "settings"].includes(G.view)) G.view = "new";
  (views[G.view] || viewWorkspace)();
  const pn = G.ps && G.view !== "new" && G.view !== "settings" ? proj().name + " - " : "";
  document.title = `${VIEW_NAMES[G.view] || "Workspace"} - ${pn}AI Workspace`;
}
// Screen reader announcements for things that happen while you're elsewhere on the page.
let announceTimer = null;
function announce(text) {
  const el = $("#announce"); if (!el) return;
  text = text.replace(/([.?!])\./g, "$1");
  el.textContent = ""; clearTimeout(announceTimer);
  announceTimer = setTimeout(() => { el.textContent = text; }, 60);
}
async function control(action, agent) { await guard(() => api(`/api/project/${G.pid}/control`, {action, agent})); }

// ------------------------------------------------------------------ workspace
function viewWorkspace() {
  const p = proj();
  const practice = G.st.settings.practice_mode ? `<div class="banner warn"><b>Practice mode is on.</b> Stand-in AIs answer, so no usage is spent. Turn it off in Settings for real work.</div>` : "";
  const chat = p.flow.mode === "chat";
  $("#main").innerHTML = `
    ${practice}
    <div class="row"><h2 style="margin:0;font-size:18px">${esc(p.name)}</h2>
      <span class="pill">${esc(G.st.templates[p.template]?.label || "")}</span>
      <span class="pill">${{auto: "AIs work on their own", ask: "Ask me first", plan: "Plan only"}[p.permission]}${p.ask_commands && p.permission === "auto" ? ", asks before commands" : ""}</span>
      <div class="grow"></div>
      <button class="btn small" id="openFolder">Open project folder</button>
      <button class="btn small danger" id="removeProj">Remove project</button></div>
    <div class="row small" id="ctxRow"></div>
    <section class="card" id="reqCard" aria-label="${chat ? "Ask the AIs" : "Request"}"></section>
    <div id="runArea" class="col"></div>
    ${layout() === "canvas" ? `<div class="board-tools row"><span class="muted small" id="boardHelp">Drag a card by its title to move it, or focus its Move button and use the arrow keys. Drag the bottom-right corner to resize.</span>
        <div class="grow"></div><span class="sr" aria-live="polite" id="boardLive"></span><button class="btn small" id="boardReset">Tidy up the cards</button></div>
      <div class="board-wrap" role="region" aria-label="Canvas" tabindex="-1"><div class="board" id="panels">
        <svg class="links" id="links" aria-hidden="true"></svg>
        ${p.agents.map(a => `<section class="panel" id="panel-${a}" aria-label="${esc(label(a))} card"></section>`).join("")}
        <p class="sr" id="linkText"></p></div></div>` :
      `<div class="panels" id="panels">${p.agents.map(a => `<section class="panel" id="panel-${a}" aria-label="${esc(label(a))} panel"></section>`).join("")}</div>`}`;
  $("#openFolder").onclick = () => guard(() => api(`/api/project/${G.pid}/open`, {}));
  $("#removeProj").onclick = removeProjectDialog;
  renderContext(); renderRequest(); renderRunArea();
  for (const a of p.agents) renderPanel(a, true);
  if (layout() === "canvas") setupBoard();
}

// ------------------------------------------------------------------ canvas layout
const CARD_W = 380, CARD_H = 470, GAP = 110;
const layout = () => (G.ps && proj().layout === "canvas") ? "canvas" : "panels";
function defaultSpots(p) {
  const out = {};
  if (p.flow.mode === "team") {
    const lead = p.agents.includes(p.flow.leader) ? p.flow.leader : p.agents[0];
    const others = p.agents.filter(a => a !== lead);
    const rowW = others.length * (CARD_W + GAP) - GAP;
    out[lead] = {x: Math.max(20, 20 + rowW / 2 - CARD_W / 2), y: 20};
    others.forEach((a, i) => out[a] = {x: 20 + i * (CARD_W + GAP), y: 20 + CARD_H + GAP});
    return out;
  }
  const order = p.flow.mode === "relay" ? [...new Set(p.flow.steps.map(s => s.agent).concat(p.agents))].filter(a => p.agents.includes(a)) : p.agents;
  order.forEach((a, i) => out[a] = {x: 20 + i * (CARD_W + GAP), y: 20});
  return out;
}
function cardSpot(a) {
  const p = proj(); const saved = (p.canvas || {})[a]; const d = defaultSpots(p)[a] || {x: 20, y: 20};
  return Object.assign({x: d.x, y: d.y, w: CARD_W, h: CARD_H}, saved || {});
}
function placeCards() {
  const board = $("#panels.board"); if (!board) return;
  let maxX = 0, maxY = 0;
  for (const a of proj().agents) {
    const el = $(`#panel-${a}`), s = cardSpot(a); if (!el) continue;
    Object.assign(el.style, {left: s.x + "px", top: s.y + "px", width: s.w + "px", height: s.h + "px"});
    maxX = Math.max(maxX, s.x + s.w); maxY = Math.max(maxY, s.y + s.h);
  }
  board.style.width = Math.max(maxX + 260, board.parentElement.clientWidth - 2) + "px";
  board.style.height = Math.max(maxY + 160, 560) + "px";
  drawLinks();
}
function flowLinks(p) {
  const f = p.flow, A = p.agents, out = [];
  if (f.mode === "relay") f.steps.forEach((s, i) => { const prev = f.steps[i - 1];
    if (prev && prev.agent !== s.agent && A.includes(prev.agent) && A.includes(s.agent)) out.push({from: prev.agent, to: s.agent, text: G.st.roles[s.role] || s.role}); });
  else if (f.mode === "draft_merge") { const m = A.includes(f.merger) ? f.merger : A[0]; A.filter(a => a !== m).forEach(a => out.push({from: a, to: m, text: "Draft"})); }
  else if (f.mode === "team") { const l = A.includes(f.leader) ? f.leader : A[0]; A.filter(a => a !== l).forEach(a => out.push({from: l, to: a, text: "Tasks", two: true})); }
  else if (f.mode === "discussion") A.forEach((a, i) => A.slice(i + 1).forEach(b => out.push({from: a, to: b, text: "", two: true})));
  return out;
}
function edgePoint(r, toward) {  // where the line from the card's center toward a point leaves the card
  const cx = r.x + r.w / 2, cy = r.y + r.h / 2, dx = toward.x - cx, dy = toward.y - cy;
  if (!dx && !dy) return {x: cx, y: cy};
  const t = Math.min(dx ? (r.w / 2) / Math.abs(dx) : Infinity, dy ? (r.h / 2) / Math.abs(dy) : Infinity);
  return {x: cx + dx * t, y: cy + dy * t};
}
function drawLinks() {
  const svg = $("#links"); if (!svg) return;
  const p = proj(), r = run(), cur = r && active() && r.current ? r.current.agent : null;
  const links = flowLinks(p);
  const parts = links.map(l => {
    const a = cardSpot(l.from), b = cardSpot(l.to);
    const p1 = edgePoint(a, {x: b.x + b.w / 2, y: b.y + b.h / 2}), p2 = edgePoint(b, {x: a.x + a.w / 2, y: a.y + a.h / 2});
    const live = cur && (l.to === cur || (l.two && l.from === cur));
    const mx = (p1.x + p2.x) / 2, my = (p1.y + p2.y) / 2;
    return `<line x1="${p1.x}" y1="${p1.y}" x2="${p2.x}" y2="${p2.y}" class="${live ? "live" : ""}" marker-end="url(#${live ? "headLive" : "head"})" ${l.two && !l.text ? "" : ""}/>
      ${l.text ? `<g class="lbl"><rect x="${mx - 4 - l.text.length * 3.6}" y="${my - 12}" width="${8 + l.text.length * 7.2}" height="22" rx="11"/><text x="${mx}" y="${my + 4}" text-anchor="middle">${esc(l.text)}</text></g>` : ""}`;
  }).join("");
  svg.innerHTML = `<defs><marker id="head" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0,0L10,5L0,10z" fill="#57606A"/></marker>
    <marker id="headLive" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0,0L10,5L0,10z" fill="#1D4ED8"/></marker></defs>${parts}`;
  const t = $("#linkText");
  if (t) t.textContent = links.length ? "How work moves between the cards: " + links.map(l => `${label(l.from)} to ${label(l.to)}${l.text ? " (" + l.text + ")" : ""}`).join("; ") + "." : "";
}
let saveSpotsTimer = null;
function saveSpots(spots) {
  const p = proj(); p.canvas = Object.assign({}, p.canvas || {}, spots);
  clearTimeout(saveSpotsTimer);
  saveSpotsTimer = setTimeout(() => guard(async () => { G.ps.project = await api(`/api/project/${G.pid}/update`, {canvas: proj().canvas}); }), 400);
}
function setupBoard() {
  const board = $("#panels.board"); if (!board) return;
  placeCards();
  $("#boardReset").onclick = () => guard(async () => { G.ps.project = await api(`/api/project/${G.pid}/update`, {canvas: {}}); placeCards(); toast("Cards tidied up."); });
  let drag = null;
  board.addEventListener("pointerdown", e => {
    const head = e.target.closest(".panel .ph .t"); if (!head || e.button !== 0) return;
    if (e.target.closest("button, select, input, a, label")) return;
    const card = head.closest(".panel"), a = card.id.slice(6), s = cardSpot(a);
    drag = {a, card, sx: e.clientX, sy: e.clientY, x0: s.x, y0: s.y};
    card.classList.add("dragging"); head.setPointerCapture(e.pointerId); e.preventDefault();
  });
  board.addEventListener("pointermove", e => {
    if (!drag) return;
    const x = Math.max(0, drag.x0 + e.clientX - drag.sx), y = Math.max(0, drag.y0 + e.clientY - drag.sy);
    proj().canvas = Object.assign({}, proj().canvas || {}, {[drag.a]: Object.assign(cardSpot(drag.a), {x, y})});
    drag.card.style.left = x + "px"; drag.card.style.top = y + "px"; drawLinks();
  });
  const end = () => { if (!drag) return; drag.card.classList.remove("dragging"); saveSpots({[drag.a]: cardSpot(drag.a)}); drag = null; placeCards(); };
  board.addEventListener("pointerup", end); board.addEventListener("pointercancel", end);
  board.addEventListener("keydown", e => {
    const btn = e.target.closest("[data-move]"); if (!btn) return;
    const step = e.shiftKey ? 80 : 20, d = {ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step]}[e.key];
    if (!d) return; e.preventDefault();
    const a = btn.dataset.move, s = cardSpot(a); s.x = Math.max(0, s.x + d[0]); s.y = Math.max(0, s.y + d[1]);
    saveSpots({[a]: s}); placeCards();
    const live = $("#boardLive"); if (live) live.textContent = `${label(a)} card moved to ${s.x}, ${s.y}.`;
  });
  if (window.ResizeObserver) {
    const ro = new ResizeObserver(entries => { for (const en of entries) {
      const card = en.target, a = card.id.slice(6), s = cardSpot(a), w = Math.round(card.offsetWidth), h = Math.round(card.offsetHeight);
      if (Math.abs(w - s.w) > 4 || Math.abs(h - s.h) > 4) { saveSpots({[a]: Object.assign(s, {w, h})}); drawLinks(); } } });
    proj().agents.forEach(a => { const el = $(`#panel-${a}`); if (el) ro.observe(el); });
  }
}
function removeProjectDialog() {
  const dlg = $("#dlg"); const p = proj();
  if (active()) { toast("Stop the run in this project first."); return; }
  dlg.innerHTML = `<div class="dh"><h2 id="dlg-title" style="margin:0">Remove ${esc(p.name)}?</h2>
      <p class="muted" style="margin:4px 0 0">Its undo points, run records and proof are deleted either way.</p></div>
    <div class="db"><fieldset style="border:0;margin:0;padding:0" class="col"><legend class="sr">What happens to the project folder</legend>
      <label class="row" style="gap:10px;align-items:flex-start"><input type="radio" name="rmHow" value="list" checked><span><b>Remove it from the list only</b><br><span class="muted">The folder stays where it is: ${esc(p.root)}</span></span></label>
      <label class="row" style="gap:10px;align-items:flex-start"><input type="radio" name="rmHow" value="recycle"><span><b>Also move its folder to the Recycle Bin</b><br><span class="muted">You can restore it from the Recycle Bin if you change your mind.</span></span></label>
    </fieldset></div>
    <div class="df"><div class="grow"></div><button class="btn" id="rmCancel">Cancel</button><button class="btn danger" id="rmGo">Remove project</button></div>`;
  $("#rmCancel").onclick = () => dlg.close();
  $("#rmGo").onclick = () => guard(async () => {
    const recycle = dlg.querySelector("input[name=rmHow]:checked").value === "recycle";
    const r = await api(`/api/project/${G.pid}/remove`, {recycle});
    dlg.close();
    await refreshState();
    G.pid = G.st.projects[0]?.id || null; store.set("aiw.pid", G.pid || "");
    if (G.pid) await loadProject(G.pid); else G.ps = null;
    G.view = G.pid ? "workspace" : "new"; render();
    toast(`${p.name} was removed. ${r.message || ""}`);
  });
  dlg.showModal(); $("#rmCancel").focus();
}
// ------------------------------------------------------------------ open chat discussion
function discText(d) {
  if (!d) return "The AIs take turns: each reads the others' latest answers and replies. Then one writes a summary, saved as a file in the project folder.";
  if (d.status === "running") return d.phase === "summary" ? `${label(d.speaker)} is writing the summary.` : `Round ${d.round} of ${d.rounds}: ${label(d.speaker)} is answering.`;
  if (d.status === "done") return d.file ? `Discussion finished. ${label(d.summarizer)}'s summary is saved as ${d.file}.` : `Discussion finished. ${d.error || ""}`;
  if (d.status === "stopped") return "Discussion stopped.";
  return `The discussion stopped with a problem: ${d.error || "unknown"}`;
}
function renderDisc() {
  const box = $("#discBox"); if (!box) return;
  const p = proj(); const d = G.ps.discussion; const running = d && d.status === "running";
  const f = p.flow || {};
  const sumNow = running ? d.summarizer : p.agents.includes(f.summarizer) ? f.summarizer : (p.agents.includes("claude") ? "claude" : p.agents[0]);
  box.innerHTML = `<div class="row" role="group" aria-label="Discussion">
      <label class="row">Discuss for <select id="discRounds" ${running ? "disabled" : ""}>${[1, 2, 3, 4, 5].map(n => `<option value="${n}" ${(running ? d.rounds : (f.chat_rounds || 3)) === n ? "selected" : ""}>${n}</option>`).join("")}</select> rounds</label>
      <label class="row">then <select id="discSum" ${running ? "disabled" : ""}>${p.agents.map(a => `<option value="${a}" ${a === sumNow ? "selected" : ""}>${esc(label(a))}</option>`).join("")}</select> sums it up</label>
      ${running ? `<button class="btn danger" id="discStop">Stop discussion</button>` : `<button class="btn" id="discBtn">Start discussion</button>`}
      ${d && d.status === "done" && d.file ? `<button class="btn small" id="discOpen">Open the summary</button>` : ""}</div>
    <p class="muted small" style="margin:0">${esc(discText(d))}${running ? "" : " If the box above has a question, they discuss that. If it's empty, they discuss their latest answers."}</p>`;
  $("#discStop")?.addEventListener("click", () => guard(() => api(`/api/project/${G.pid}/discuss_stop`, {})));
  $("#discOpen")?.addEventListener("click", () => { G.fileSel = d.file; go("files"); });
  $("#discBtn")?.addEventListener("click", () => guard(async () => {
    if (p.agents.length < 2) { toast("A discussion needs at least two AIs in this project. Add one under Usage and backups."); return; }
    const topic = ($("#askAll")?.value || "").trim(); let decisions = {};
    if (topic && p.addons.privacy) {
      const {findings} = await api("/api/privacy/scan", {text: topic});
      if (findings.length) { const res = await privacyDialog(topic, findings, []); if (!res) return; decisions = res.decisions; }
    }
    firstRunNotifyAsk();
    const rounds = +$("#discRounds").value, summarizer = $("#discSum").value;
    G.ps.discussion = await api(`/api/project/${G.pid}/discuss`, {topic, decisions, rounds, summarizer});
    p.flow = Object.assign({}, p.flow, {chat_rounds: rounds, summarizer});
    if (topic) { G.chatText = ""; $("#askAll").value = ""; }
    renderDisc();
  }));
}
function renderContext() {
  const p = proj(); const row = $("#ctxRow"); if (!row) return;
  const linked = p.linked || [];
  row.innerHTML = `<button class="btn small" id="notesBtn">Project notes${(p.notes || "").trim() ? " (on)" : ""}</button>
    <button class="btn small" id="pastBtn">Past projects${(p.past || []).length ? ` (${p.past.length})` : ""}</button>
    <span class="muted">Linked folders (read only):</span>
    ${linked.length ? linked.map((l, i) => `<span class="chip" title="${esc(l.path)}">${esc(l.name)}<button class="btn small" style="min-height:28px;padding:0 8px" data-unlink="${i}" aria-label="Unlink ${esc(l.name)}">Remove</button></span>`).join("") : '<span class="muted">none</span>'}
    <button class="btn small" id="linkBtn">Link a folder</button>`;
  $("#notesBtn").onclick = editNotes;
  $("#pastBtn").onclick = () => guard(pickPastProjects);
  $("#linkBtn").onclick = () => guard(linkFolder);
  row.querySelectorAll("[data-unlink]").forEach(b => b.onclick = () => guard(async () => {
    const r = await api(`/api/project/${G.pid}/unlink`, {path: linked[+b.dataset.unlink].path});
    G.ps.project = r.project; renderContext(); renderRequest(); }));
}
async function pickPastProjects() {
  const p = proj(); const {recaps, own} = await api(`/api/recaps?pid=${encodeURIComponent(G.pid)}`);
  const others = recaps.filter(r => r.file !== own);
  const chosen = new Set(p.past || []);
  const dlg = $("#dlg");
  dlg.innerHTML = `<div class="dh"><h2 id="dlg-title" style="margin:0">Bring in past projects</h2>
      <p class="muted" style="margin:4px 0 0">Each project keeps a short recap, updated after every run. The ones you check here are given to every AI at the start of each run in ${esc(p.name)}.</p></div>
    <div class="db col" style="gap:10px">${others.length ? `<fieldset style="border:0;margin:0;padding:0" class="col"><legend class="sr">Past project recaps</legend>${others.map(r => `
      <label class="row" style="gap:10px;align-items:flex-start"><input type="checkbox" value="${esc(r.file)}" ${chosen.has(r.file) ? "checked" : ""}>
        <span><b>${esc(r.name)}</b> <span class="muted small">updated ${new Date(r.updated * 1000).toLocaleDateString()}</span><br>
        <span class="muted small">${esc(r.preview)}</span>
        ${r.private.length ? `<br><span class="small" style="color:var(--warn)">Mentions ${esc(r.private.join(", "))}. These are replaced before the AIs see it.</span>` : ""}</span></label>`).join("")}</fieldset>`
      : `<p class="muted" style="margin:0">No recaps yet. A project's recap is written after its first run.</p>`}</div>
    <div class="df"><button class="btn" id="pastOpen">Open the Recaps folder</button><div class="grow"></div><button class="btn" id="pastCancel">Cancel</button>${others.length ? '<button class="btn primary" id="pastSave">Use these</button>' : ""}</div>`;
  $("#pastCancel").onclick = () => dlg.close();
  $("#pastOpen").onclick = () => guard(() => api("/api/recaps/open", {}));
  $("#pastSave")?.addEventListener("click", () => guard(async () => {
    const past = [...dlg.querySelectorAll("input[type=checkbox]:checked")].map(c => c.value);
    G.ps.project = await api(`/api/project/${G.pid}/update`, {past});
    dlg.close(); renderContext();
    toast(past.length ? `${past.length} past project${past.length === 1 ? "" : "s"} will be given to the AIs.` : "No past projects are brought in.");
  }));
  dlg.showModal();
}
function editNotes() {
  const dlg = $("#dlg"); const p = proj();
  dlg.innerHTML = `<div class="dh"><h2 id="dlg-title" style="margin:0">Project notes</h2><p class="muted" style="margin:4px 0 0">Standing instructions every AI gets in this project. Leave it empty if you don't need it.</p></div>
    <div class="db"><label class="sr" for="notesTx">Project notes</label><textarea id="notesTx" rows="8" placeholder="For example: Students use Desmos, so skip hand calculations. Write at a 9th grade reading level.">${esc(p.notes || "")}</textarea></div>
    <div class="df"><div class="grow"></div><button class="btn" id="nCancel">Cancel</button><button class="btn primary" id="nSave">Save notes</button></div>`;
  $("#nCancel").onclick = () => dlg.close();
  $("#nSave").onclick = () => guard(async () => {
    const text = $("#notesTx").value; let decisions = {};
    dlg.close();
    if (p.addons.privacy && text.trim()) {
      const {findings} = await api("/api/privacy/scan", {text});
      if (findings.length) { const res = await privacyDialog(text, findings, []); if (!res) return; decisions = res.decisions; }
    }
    G.ps.project = await api(`/api/project/${G.pid}/update`, {notes: text, decisions});
    toast("Project notes saved."); renderContext(); });
  dlg.showModal(); $("#notesTx").focus();
}
async function linkFolder() {
  const {folder} = await api("/api/pick-folder", {}); if (!folder) return;
  let r = await api(`/api/project/${G.pid}/link`, {path: folder});
  if (r.needs_confirm) {
    const list = r.flagged.slice(0, 12).map(f => `- ${f.file}: ${f.summary}`).join("\n");
    if (!confirm(`The privacy check found private details in ${r.flagged.length} file(s) in this folder:\n\n${list}\n\nThe AIs will be able to read these files. Batch runs give the AIs copies with details replaced, but other runs can read the originals. Link it anyway?`)) return;
    r = await api(`/api/project/${G.pid}/link`, {path: folder, confirm: true});
  }
  G.ps.project = r.project; toast("Folder linked. The AIs can read it but are told never to change it.");
  renderContext(); renderRequest();
}
function renderRequest() {
  const p = proj(); const card = $("#reqCard"); if (!card) return;
  if (p.flow.mode === "chat") {
    card.innerHTML = `<h2>Ask all the AIs</h2>
      <div class="row"><label class="sr" for="askAll">Message to every AI</label>
      <input id="askAll" type="text" style="flex:1;min-height:44px" placeholder="Ask every AI the same thing" value="${esc(G.chatText)}">
      <button class="btn primary" id="askAllBtn">Send to all</button>
</div>
      <p class="muted small" style="margin:6px 0 0">Or type into one AI's panel to talk to it alone.</p>
      <div id="discBox" class="col" style="gap:6px;margin-top:10px"></div>
      <ul class="plain col" id="atts" style="margin-top:8px;gap:6px"></ul>
      <div class="row" style="margin-top:8px"><label class="btn small" for="fileIn">Attach files</label><input id="fileIn" type="file" multiple class="sr">
        <span class="muted small">${DROP_HINT} Files go with your next message.</span></div>`;
    $("#fileIn").onchange = e => guard(() => addFiles([...e.target.files]));
    renderAttachments();
    $("#askAll").oninput = e => G.chatText = e.target.value;
    renderDisc();
    const send = () => sendMessage("all", $("#askAll").value).then(ok => { if (ok) { G.chatText = ""; $("#askAll").value = ""; } });
    $("#askAllBtn").onclick = send;
    $("#askAll").onkeydown = e => { if (e.key === "Enter") send(); };
    return;
  }
  if (active()) {
    const b = G.ps.batch && G.ps.batch.status === "running" ? G.ps.batch : null;
    card.innerHTML = `<h2>${b ? "Batch request" : "Request"}</h2><p class="msg" style="margin:0">${esc(b ? b.request : (run() || {}).request)}</p>`;
    return;
  }
  const batch = G.runMode === "batch"; const B = G.batchSrc; const linked = p.linked || [];
  if (!B.folder && linked.length) B.folder = linked[0].path;
  card.innerHTML = `<div class="row" style="margin-bottom:8px"><h2 style="margin:0"><label for="req">What should the AIs do?</label></h2><div class="grow"></div>
      <div class="seg" role="group" aria-label="Run once or batch"><button aria-pressed="${!batch}" data-mode="once">Run once</button><button aria-pressed="${batch}" data-mode="batch">Batch</button></div></div>
    <textarea id="req" placeholder="${batch ? "Describe the work. Write {item} where each item's name should go, for example: Make a one page review sheet for {item}." : "Describe the work. Attach any files they need."}">${esc(G.draftReq)}</textarea>
    ${batch ? `<fieldset style="border:1px solid var(--line);border-radius:10px;margin:10px 0 0;padding:10px 12px" class="col">
      <legend style="font-weight:600">Run the flow once for each</legend>
      <label class="row" style="gap:8px"><input type="radio" name="bsrc" value="folder" ${B.kind === "folder" ? "checked" : ""}> File in a linked folder</label>
      <div class="row" style="padding-left:26px">${linked.length ? `<label class="row">Folder <select id="bFolder">${linked.map(l => `<option value="${esc(l.path)}" ${l.path === B.folder ? "selected" : ""}>${esc(l.name)}</option>`).join("")}</select></label>
        <label class="row">File types <input type="text" id="bPattern" value="${esc(B.pattern)}" style="width:240px"></label>` : `<span class="muted">Link a folder first (above).</span>`}</div>
      <label class="row" style="gap:8px"><input type="radio" name="bsrc" value="list" ${B.kind === "list" ? "checked" : ""}> Line of a list</label>
      <div style="padding-left:26px"><label class="sr" for="bList">Batch items, one per line</label><textarea id="bList" rows="4" placeholder="Section 2.1&#10;Section 2.2&#10;Section 2.3">${esc(B.items)}</textarea></div>
      <div class="row"><button class="btn small" id="bPreview">Preview items</button><span class="muted small" id="bCount">Each item's files go in batch-output, in a folder named for the item.</span></div>
    </fieldset>` : `<ul class="plain col" id="atts" style="margin-top:8px;gap:6px"></ul>`}
    <div class="row" style="margin-top:10px">
      ${batch ? "" : `<label class="btn" for="fileIn">Attach files</label><input id="fileIn" type="file" multiple class="sr"><span class="muted small">${DROP_HINT}</span>`}
      <span class="muted small">Flow: ${esc(flowSummary(p.flow))}</span>
      <div class="grow"></div>
      <button class="btn primary" id="runBtn">${batch ? "Run batch" : "Run flow"}</button></div>`;
  $("#req").oninput = e => G.draftReq = e.target.value;
  card.querySelectorAll("[data-mode]").forEach(b => b.onclick = () => { G.runMode = b.dataset.mode; renderRequest(); });
  $("#runBtn").onclick = () => guard(batch ? startBatch : startRun);
  if (batch) {
    card.querySelectorAll("input[name=bsrc]").forEach(r => r.onchange = () => { B.kind = r.value; });
    $("#bFolder")?.addEventListener("change", e => B.folder = e.target.value);
    $("#bPattern")?.addEventListener("input", e => B.pattern = e.target.value);
    $("#bList").oninput = e => B.items = e.target.value;
    $("#bPreview").onclick = () => guard(async () => {
      const r = await api(`/api/project/${G.pid}/batch_preview`, {source: batchSource()});
      $("#bCount").textContent = `${r.items.length} item${r.items.length === 1 ? "" : "s"}: ${r.items.slice(0, 8).map(i => i.name).join(", ")}${r.items.length > 8 ? ", ..." : ""}`; });
  } else {
    $("#fileIn").onchange = e => guard(() => addFiles([...e.target.files]));
    renderAttachments();
  }
}
function batchSource() {
  const B = G.batchSrc;
  return B.kind === "folder" ? {kind: "folder", folder: B.folder, pattern: B.pattern} :
    {kind: "list", items: B.items.split("\n").map(x => x.trim()).filter(Boolean)};
}
async function startBatch() {
  firstRunNotifyAsk();
  const p = proj(); const text = ($("#req")?.value || "").trim();
  if (!text) { toast("Write what the AIs should do for each item first."); $("#req")?.focus(); return; }
  const source = batchSource();
  if (source.kind === "folder" && !source.folder) { toast("Link a folder first, or use a list."); return; }
  if (source.kind === "list" && !source.items.length) { toast("Type at least one item, one per line."); return; }
  let decisions = {};
  if (p.addons.privacy) {
    const combined = source.kind === "list" ? text + BATCH_SPLIT + source.items.join("\n") : text;
    const {findings} = await api("/api/privacy/scan", {text: combined});
    if (findings.length) { const res = await privacyDialog(combined.replace(BATCH_SPLIT, "\n\nItems:\n"), findings, []); if (!res) return; decisions = res.decisions; }
  }
  G.ps.batch = await api(`/api/project/${G.pid}/batch`, {request: text, decisions, source});
  G.draftReq = ""; renderRequest(); renderRunArea();
}
function renderAttachments() {
  const ul = $("#atts"); if (!ul) return;
  ul.innerHTML = G.uploads.map((u, i) => `<li class="row">${u.preview ? `<img class="att-thumb" src="${u.preview}" alt="">` : ""}<b>${esc(u.name)}</b>
    <span class="muted small">${esc(u.scan.summary)}</span>
    <button class="btn small" data-rm="${i}" aria-label="Remove ${esc(u.name)}">Remove</button></li>`).join("");
  ul.querySelectorAll("[data-rm]").forEach(b => b.onclick = () => { G.uploads.splice(+b.dataset.rm, 1); renderAttachments(); });
}
const DROP_HINT = "You can also drag files here or paste a screenshot with Ctrl+V.";
const MAX_FILES = 20, MAX_MB = 50;
async function addFiles(list) {
  if (!list.length) return;
  const big = list.filter(f => f.size > MAX_MB * 1024 * 1024);
  let ok = list.filter(f => f.size <= MAX_MB * 1024 * 1024);
  if (ok.length > MAX_FILES) { toast(`Only the first ${MAX_FILES} files were added. Link the folder to give the AIs more.`); ok = ok.slice(0, MAX_FILES); }
  if (big.length) toast(`Skipped ${big.map(f => f.name).join(", ")}: files over ${MAX_MB} MB are too big to attach. Link its folder instead.`, 9000);
  for (const f of ok) {
    const url = await new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(r.result); r.onerror = rej; r.readAsDataURL(f); });
    const up = await api("/api/upload", {name: f.name, data: url.split(",")[1]});
    if ((f.type || "").startsWith("image/") && f.size < 8 * 1024 * 1024) up.preview = url;
    G.uploads.push(up);
  }
  renderAttachments();
  if (ok.length && active()) toast(`Attached ${ok.length === 1 ? ok[0].name : ok.length + " files"}. ${ok.length === 1 ? "It goes" : "They go"} with your next request.`);
}
function pastedName(f, i) {
  const d = new Date(), p = n => String(n).padStart(2, "0");
  const ext = ({"image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"})[f.type] || (f.name.split(".").pop() || "png");
  return `pasted-image-${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}${i ? "-" + (i + 1) : ""}.${ext}`;
}
function setupDropAndPaste() {
  const hasFiles = e => [...(e.dataTransfer?.types || [])].includes("Files");
  const card = () => G.view === "workspace" ? $("#reqCard") : null;
  let depth = 0;
  const clear = () => { depth = 0; card()?.classList.remove("dropping"); };
  window.addEventListener("dragenter", e => { if (!hasFiles(e)) return; depth++; card()?.classList.add("dropping"); }, true);
  window.addEventListener("dragleave", e => { if (!hasFiles(e)) return; if (--depth <= 0) clear(); }, true);
  window.addEventListener("dragover", e => { if (!hasFiles(e)) return; e.preventDefault(); e.dataTransfer.dropEffect = card() ? "copy" : "none"; }, true);
  window.addEventListener("drop", e => {
    if (!hasFiles(e)) return;
    e.preventDefault(); clear();  // never let the browser open the file in place of the app
    if (!card()) { toast("Open a project, then drop files into it."); return; }
    // Read everything now: the browser empties the drop data once this handler returns.
    const items = [...(e.dataTransfer.items || [])].filter(i => i.kind === "file");
    const entries = items.map(i => (i.webkitGetAsEntry ? i.webkitGetAsEntry() : null));
    const files = [...e.dataTransfer.files].filter((f, i) => !(entries[i] && entries[i].isDirectory));
    const folders = entries.filter(en => en && en.isDirectory).map(en => en.name);
    guard(() => handleDropped(files, folders));
  }, true);
  window.addEventListener("paste", e => {
    if (!card()) return;
    const files = [...(e.clipboardData?.files || [])];
    if (!files.length) return;  // plain text pastes as usual
    e.preventDefault();
    const named = files.map((f, i) => (!f.name || /^image\.\w+$/i.test(f.name)) ? new File([f], pastedName(f, i), {type: f.type}) : f);
    guard(() => handleDropped(named, []));
  });
}
async function handleDropped(files, folders) {
  if (folders.length) {
    if (confirm(`Link the folder "${folders[0]}" to this project? The AIs can read it but are told never to change it.\n\nWindows will ask you to pick the folder once, because the browser can't see where it is saved.`)) await linkFolder();
  }
  if (!files.length) return;
  if (proj().flow.mode !== "chat" && G.runMode === "batch" && !active()) {
    toast("Batch runs take their files from a linked folder or a list. Switch to Run once to attach files."); return;
  }
  await addFiles(files);
}
function flowSummary(f) {
  if (f.mode === "discussion") return `Discussion, ${f.rounds} rounds, then ${label(f.builder)} builds`;
  if (f.mode === "draft_merge") return `Draft separately, ${label(f.merger)} merges, others sign off`;
  if (f.mode === "chat") return "Open chat";
  if (f.mode === "team") return `Team: ${label(f.leader || proj().agents[0])} leads and combines, the others build parts at the same time`;
  return f.steps.map(s => `${label(s.agent)} ${G.st.roles[s.role] || s.role}`).join(", then ");
}
async function startRun() {
  firstRunNotifyAsk();
  const p = proj(); const text = ($("#req")?.value || "").trim();
  if (!text) { toast("Write what the AIs should do first."); $("#req")?.focus(); return; }
  let decisions = {}, attachments = G.uploads.map(u => ({id: u.id, decision: "keep"})), always = null;
  if (p.addons.privacy) {
    const {findings} = await api("/api/privacy/scan", {text});
    const flagged = G.uploads.filter(u => !u.scan.scannable || u.scan.findings.length);
    if (findings.length || flagged.length) {
      const res = await privacyDialog(text, findings, G.uploads);
      if (!res) return;
      ({decisions, attachments, always} = res);
    }
  }
  await api(`/api/project/${G.pid}/run`, {request: text, decisions, attachments, always_replace_names: always});
  G.draftReq = ""; G.uploads = [];
  renderRequest();
}
async function sendMessage(agent, text) {
  text = (text || "").trim();
  const ups = proj().flow.mode === "chat" ? G.uploads : [];
  if (!text && ups.length) text = ups.length === 1 ? "Please take a look at the attached file." : "Please take a look at the attached files.";
  if (!text) return false;
  return await guard(async () => {
    let decisions = {}, attachments = ups.map(u => ({id: u.id, decision: "keep"})), always = null;
    if (proj().addons.privacy) {
      const {findings} = await api("/api/privacy/scan", {text});
      const flagged = ups.filter(u => !u.scan.scannable || u.scan.findings.length);
      if (findings.length || flagged.length) {
        const res = await privacyDialog(text, findings, ups); if (!res) return false;
        ({decisions} = res); if (res.attachments) attachments = res.attachments; if (res.always !== undefined) always = res.always;
      }
    }
    await api(`/api/project/${G.pid}/message`, {agent, text, decisions, attachments, always_replace_names: always});
    if (ups.length) { G.uploads = []; renderAttachments(); }
    return true;
  });
}

function renderRunArea() {
  const area = $("#runArea"); if (!area || !G.ps) return;
  const r = run(); const p = proj();
  const needs = (G.ps.pending || []).filter(x => x.kind === "needs");
  let html = "";
  const b = G.ps.batch;
  if (b) {
    const bst = {running: ["Working", "work"], done: ["Done", "ok"], stopped: ["Paused", "warn"], interrupted: ["Interrupted", "warn"], failed: ["Failed", "bad"]}[b.status] || [b.status, ""];
    const pill = st => st === "done" ? "ok" : st === "running" ? "work" : st === "pending" ? "" : "warn";
    html += `<section class="card col" aria-label="Batch"><div class="row"><b>Batch</b><span class="pill ${bst[1]}">${bst[0]}</span><span>${b.done} of ${b.total} done</span>
        <span class="muted small">${esc((b.request || "").slice(0, 90))}</span><div class="grow"></div>
        ${b.status === "running" ? `<button class="btn small danger" id="bStop">Stop batch</button>` : ""}
        ${["stopped", "interrupted", "failed"].includes(b.status) ? `<button class="btn small primary" id="bResume">Resume batch</button>` : ""}</div>
      <ol class="plain row" style="gap:6px">${b.items.slice(0, 60).map(i => `<li class="step"><span>${i.n}. ${esc(i.name)}</span><span class="pill ${pill(i.status)}">${esc(i.status === "pending" ? "Waiting" : i.status === "running" ? "Working" : i.status === "done" ? (VERDICT[i.verdict] || ["Done"])[0] : i.status)}</span></li>`).join("")}</ol>
      ${b.status === "done" ? `<p class="muted small" style="margin:0">Used about: ${usageLine(sumUsage(b.items.map(i => i.usage)))}</p>` : ""}</section>`;
  }
  if (r) {
    const [st, cls] = STATUS[r.status] || [r.status, ""];
    const v = r.verdict ? VERDICT[r.verdict] : null;
    let cur = r.current ? ` ${esc(r.current.label)}${r.current.agent && r.current.agent !== "run" ? " (" + esc(label(r.current.agent)) + ")" : ""}` : "";
    const waitingOn = (G.ps.pending || []).find(x => x.kind !== "needs");
    if (r.status === "needs_you" && waitingOn) cur = ` ${esc(label(waitingOn.agent))} is waiting for your answer in its panel.`;
    const resumable = ["stopped", "interrupted", "failed"].includes(r.status);
    html += `<div class="banner ${r.status === "done" ? (r.verdict === "refuted" ? "bad" : "ok") : (cls === "warn" || cls === "bad" ? "warn" : "")}">
      <span class="pill ${cls}">${st}</span><span>${cur || (r.status === "done" ? " Finished." : "")}</span>
      ${v ? `<span class="pill ${v[1]}">${v[0]}</span><span class="muted small">by the app's own checks${r.checks && r.checks.reason ? ". " + esc(r.checks.reason) : ""}</span>` : ""}
      <div class="grow"></div>
      ${r.status === "done" ? `<button class="btn small" data-go="files">See files and proof</button>` : ""}
      ${resumable ? `<button class="btn small primary" id="resumeRun">Resume from last finished step</button>` : ""}
    </div>`;
    if (r.usage && Object.keys(r.usage).length && !active()) html += `<p class="muted small" style="margin:0">This run used about: ${usageLine(r.usage)}</p>`;
    const notes = (r.notes || []).slice(-3);
    if (notes.length && active()) html += `<ul class="plain col small muted" style="gap:2px">${notes.map(n => `<li>${esc(n.text)}</li>`).join("")}</ul>`;
    if (r.team && r.team.length) html += taskBoard(r);
    if (r.status === "done" && r.checks) html += `<div class="card"><h3>What the app checked</h3><ul class="plain col" style="gap:4px">${r.checks.results.map(c =>
      `<li><span class="pill ${c.status === "pass" ? "ok" : c.status === "fail" ? "bad" : "warn"}">${{pass: "passed", fail: "failed", skip: "didn't run"}[c.status] || c.status}</span> ${esc(c.check)} <span class="muted small">${esc(c.detail)}</span></li>`).join("")}</ul>
      <p class="muted small" style="margin:6px 0 0">These checks catch common problems. Passing them doesn't prove the work is right, so look it over before you use it.</p></div>`;
  }
  for (const n of needs) html += pendingCard(n);
  if (p.flow.mode !== "chat") html += flowStrip(p, r);
  area.innerHTML = html;
  bindGo(area);
  $("#resumeRun")?.addEventListener("click", () => guard(() => api(`/api/project/${G.pid}/resume`, {run_id: r.id})));
  $("#bStop")?.addEventListener("click", () => guard(() => api(`/api/project/${G.pid}/batch_stop`, {})));
  $("#bResume")?.addEventListener("click", () => guard(async () => { G.ps.batch = await api(`/api/project/${G.pid}/batch_resume`, {batch_id: b.id}); renderRunArea(); }));
  bindPending(area);
  renderTop();
  drawLinks();
  if (!active()) { const rc = $("#reqCard"); if (rc && !$("#req") && p.flow.mode !== "chat") renderRequest(); }
}
const TASK_STATE = {waiting: ["Waiting", ""], working: ["Working", "work"], done: ["Done", "ok"], failed: ["Failed", "bad"], skipped: ["Skipped", "warn"]};
function taskBoard(r) {
  const done = r.team.filter(t => t.status === "done").length;
  return `<section class="card col" aria-label="Team tasks"><div class="row"><h3 style="margin:0">Team tasks</h3><span class="muted small">${done} of ${r.team.length} done</span></div>
    <ol class="plain taskboard">${r.team.map(t => { const [txt, cls] = TASK_STATE[t.status] || [t.status, ""];
      return `<li class="task" style="border-left-color:${color(t.agent)}"><div class="row" style="gap:8px"><b>${t.n}. ${esc(t.title)}</b><span class="grow"></span><span class="pill ${cls}">${txt}</span></div>
        <span class="small"><b style="color:${color(t.agent)}">${esc(label(t.agent))}</b> <span class="muted">${esc((t.detail || "").slice(0, 140))}</span></span>
        ${t.notes ? `<span class="small" style="color:var(--warn)">Sent back: ${esc(t.notes.slice(0, 140))}</span>` : ""}
        <span class="muted small">Folder: ${esc(t.folder)}</span></li>`; }).join("")}</ol></section>`;
}
function usageLine(u) {
  const parts = Object.entries(u || {}).map(([a, x]) => `${label(a)} ${x.live ? "" : "~"}${x.pct}%`);
  return parts.length ? parts.join(", ") + " of each 5-hour window" : "nothing measured";
}
function sumUsage(list) {
  const out = {};
  for (const u of list) for (const [a, x] of Object.entries(u || {})) {
    out[a] = out[a] || {pct: 0, live: true}; out[a].pct = Math.round((out[a].pct + x.pct) * 10) / 10; out[a].live = out[a].live && x.live; }
  return out;
}
function flowStrip(p, r) {
  // Show the run's own flow while it runs; once it's over, show the project's flow if it has been changed since.
  if (r && !active() && JSON.stringify(r.flow) !== JSON.stringify(p.flow)) r = null;
  const f = (r && r.flow) || p.flow;
  let items;
  if (f.mode === "relay") {
    items = f.steps.map((s, i) => {
      let state = "";
      if (r && r.status !== "done") state = i < r.step_index ? "Done" : i === r.step_index && active() ? "Working" : "Waiting";
      else if (r && r.status === "done") state = "Done";
      const now = r && active() && i === r.step_index;
      const who = (r && r.handoffs && r.handoffs[s.agent]) || s.agent;
      return `<span class="step ${now ? "now" : ""}"><b style="color:${color(who)}">${esc(label(who))}</b> ${esc(G.st.roles[s.role] || s.role)}${s.lighter ? " (lighter)" : ""} ${state ? `<span class="pill ${state === "Done" ? "ok" : state === "Working" ? "work" : ""}">${state}</span>` : ""}</span>`;
    }).join(icon.arrow);
  } else if (f.mode === "team") {
    const lead = f.leader || p.agents[0];
    items = `<span class="step"><b style="color:${color(lead)}">${esc(label(lead))}</b> leads</span>${icon.arrow}<span class="step">The team builds parts at the same time</span>${icon.arrow}<span class="step"><b style="color:${color(lead)}">${esc(label(lead))}</b> combines</span>`;
  } else items = `<span class="step">${esc(flowSummary(f))}</span>`;
  const tries = r && active() ? Object.entries(r.tries || {}).map(([k, v]) => `Step ${+k + 1}: ${v} sent back`).join(", ") : "";
  return `<section class="card flowstrip" aria-label="Flow"><b>${{relay: "Relay", discussion: "Discussion", draft_merge: "Draft and merge", team: "Team"}[f.mode] || f.mode}</b>${items}
    <span class="grow"></span><span class="muted small">${f.mode === "team" ? `Stops when the leader accepts every part or after ${f.max_tries} rounds of redos` : `Stops when the checker approves or after ${f.max_tries} tries`}${tries ? ". " + esc(tries) : ""}</span>
    <button class="btn small" data-go="flow">Edit flow</button></section>`;
}
function pendingCard(item) {
  return `<div class="cardq ${item.kind === "needs" ? "needs" : ""}" data-pending="${item.id}" role="group" aria-label="${esc(item.title)}">
    <b>${esc(item.title)}</b>${item.detail ? `<div class="detail">${fmtText(item.detail)}</div>` : ""}
    <div class="row">${item.options.map((o, i) => `<button class="btn small ${i === 0 ? "primary" : ""}" data-answer="${esc(o)}">${esc(o)}</button>`).join("")}</div></div>`;
}
function bindPending(root) {
  root.querySelectorAll("[data-pending]").forEach(card => card.querySelectorAll("[data-answer]").forEach(b =>
    b.onclick = () => guard(() => api(`/api/project/${G.pid}/answer`, {id: card.dataset.pending, value: b.dataset.answer}))));
}

function renderPanel(agent, header = true) {
  const el = $(`#panel-${agent}`); if (!el || !G.ps) return;
  const p = proj(); const r = run();
  const working = G.agentState[G.pid + agent] === "working" || (G.ps.busy || []).includes(agent) && G.agentState[G.pid + agent] !== "idle";
  const paused = r && (r.agent_paused || []).includes(agent);
  const cur = r && active() && r.current && r.current.agent === agent ? r.current.label : "";
  const panel = p.panels[agent] || {};
  el.classList.toggle("working", !!working);
  if (header || !el.querySelector(".tx")) {
    const oldInput = el.querySelector(`#msg-${agent}`);
    const keep = oldInput ? {value: oldInput.value, focus: document.activeElement === oldInput,
      start: oldInput.selectionStart} : null;
    const oldTx = el.querySelector(".tx");
    const keepScroll = oldTx ? {top: oldTx.scrollTop, bottom: oldTx.scrollHeight - oldTx.scrollTop - oldTx.clientHeight < 60} : null;
    const pill = working ? ["Working", "work"] : paused ? ["Paused", "warn"] : (r && r.status === "done" ? ["Done", "ok"] : ["Idle", ""]);
    el.innerHTML = `<div class="ph"><div class="t"><span class="dot" style="background:${color(agent)}" aria-hidden="true"></span>
        ${layout() === "canvas" ? `<button class="btn icon small move" data-move="${agent}" aria-label="Move ${esc(label(agent))} card" aria-describedby="boardHelp" title="Move: arrow keys, or drag the title">${icon.move}</button>` : ""}
        <h2>${esc(label(agent))}</h2><span class="muted small">${esc(cur)}</span><span class="grow"></span><span class="pill ${pill[1]}">${pill[0]}</span></div>
      <div class="row" style="gap:8px">
        <span class="muted small">Best available model</span>
        <label><span class="sr">${esc(label(agent))} thinking level</span><select data-think>${THINK.map(t => `<option value="${t}" ${(panel.thinking || G.st.settings.thinking) === t ? "selected" : ""}>Thinking: ${t[0].toUpperCase() + t.slice(1)}</option>`).join("")}</select></label>
        <label class="row" style="gap:6px"><input type="checkbox" data-lighter ${panel.lighter ? "checked" : ""}> Lighter model</label>
        <button class="btn small" data-clear title="Clear this panel and start this AI fresh">Clear</button>
      </div></div>
      <div class="tx" role="log" aria-live="off" tabindex="0" aria-label="${esc(label(agent))} messages"></div>
      <div class="pending"></div>
      <div class="pf"><label class="sr" for="msg-${agent}">Message ${esc(label(agent))}</label>
        <input id="msg-${agent}" type="text" placeholder="Message ${esc(label(agent))}${working ? " while it works" : ""}">
        <button class="btn icon" data-send aria-label="Send to ${esc(label(agent))}">${icon.arrow}</button>
        ${r && active() ? (paused ? `<button class="btn icon" data-resume aria-label="Resume ${esc(label(agent))}">${icon.play}</button>` : `<button class="btn icon" data-pause aria-label="Pause ${esc(label(agent))}">${icon.pause}</button>`) : ""}
        <button class="btn icon" data-stop aria-label="Stop ${esc(label(agent))}" ${working ? "" : "disabled"}>${icon.stop}</button></div>`;
    const savePanel = changes => guard(async () => {
      const panels = Object.assign({}, proj().panels); panels[agent] = Object.assign({}, panels[agent], changes);
      G.ps.project = await api(`/api/project/${G.pid}/update`, {panels});
    });
    el.querySelector("[data-think]").onchange = e => savePanel({thinking: e.target.value});
    el.querySelector("[data-lighter]").onchange = e => savePanel({lighter: e.target.checked});
    el.querySelector("[data-clear]").onclick = () => guard(async () => {
      G.ps.transcripts[agent] = []; renderPanel(agent, false);
      const r = await api(`/api/project/${G.pid}/control`, {action: "clear_panel", agent});
      toast(r.fresh ? `Cleared. ${label(agent)} starts fresh next time.` : `Cleared the panel. ${label(agent)} keeps its place in the current run.`); });
    const input = el.querySelector(`#msg-${agent}`);
    const send = () => sendMessage(agent, input.value).then(ok => { if (ok) input.value = ""; });
    el.querySelector("[data-send]").onclick = send;
    input.onkeydown = e => { if (e.key === "Enter") send(); };
    el.querySelector("[data-pause]")?.addEventListener("click", () => control("pause_agent", agent));
    el.querySelector("[data-resume]")?.addEventListener("click", () => control("resume_agent", agent));
    el.querySelector("[data-stop]").onclick = () => control("stop_agent", agent);
    if (keep) { input.value = keep.value; if (keep.focus) { input.focus(); input.setSelectionRange(keep.start, keep.start); } }
    if (keepScroll) { el._keepScroll = keepScroll; }
  }
  const tx = el.querySelector(".tx");
  let atBottom = tx.scrollHeight - tx.scrollTop - tx.clientHeight < 60;
  if (el._keepScroll) { atBottom = el._keepScroll.bottom; const top = el._keepScroll.top; el._keepScroll = null;
    if (!atBottom) requestAnimationFrame(() => { tx.scrollTop = top; }); }
  const msgs = (G.ps.transcripts[agent] || []).slice(-150);
  tx.innerHTML = msgs.length ? msgs.map(m => {
    if (m.role === "plan") return `<div class="msg system">Plan:<ul>${(m.entries || []).map(e => `<li>${esc(e)}</li>`).join("")}</ul></div>`;
    if (m.role === "tool") return `<div class="msg tool">${m.status === "completed" ? "Done" : m.status === "failed" ? "Failed" : "Working"}: ${esc(m.text)}</div>`;
    if (m.role === "you") return `<div class="msg you"><b>You</b><br>${esc(m.text)}</div>`;
    return `<div class="msg ${m.role}">${fmtText(m.text)}</div>`;
  }).join("") : `<p class="muted">Nothing here yet.</p>`;
  if (atBottom) tx.scrollTop = tx.scrollHeight;
  const pend = el.querySelector(".pending");
  const mine = (G.ps.pending || []).filter(x => x.agent === agent && x.kind !== "needs");
  const ids = mine.map(m => m.id).join(",");
  if (pend.dataset.ids !== ids) {
    G.seenPending = G.seenPending || new Set();
    const fresh = mine.some(m => !G.seenPending.has(m.id));
    mine.forEach(m => G.seenPending.add(m.id));
    pend.dataset.ids = ids;
    pend.innerHTML = mine.map(pendingCard).join("");
    pend.style.padding = mine.length ? "0 13px 10px" : "0";
    bindPending(pend);
    if (fresh) pend.querySelector("button")?.focus();
  }
}

// ------------------------------------------------------------------ privacy dialog
function privacyDialog(text, findings, uploads) {
  return new Promise(resolve => {
    const dlg = $("#dlg");
    const choice = {}; findings.forEach(f => choice[f.id] = f.default);
    const attChoice = {}; uploads.forEach(u => attChoice[u.id] = (!u.scan.scannable || u.scan.findings.length) ? (u.scan.scannable ? "replaced" : "keep") : "keep");
    let always = !!proj().always_replace_names;
    const highlight = () => { let h = esc(text); [...findings].sort((a, b) => b.text.length - a.text.length).forEach(f => { h = h.split(esc(f.text)).join(`<mark>${esc(f.text)}</mark>`); }); return h; };
    const preview = () => { let t = text; [...findings].sort((a, b) => b.text.length - a.text.length).forEach(f => {
      const c = always && f.kind === "name" ? "placeholder" : choice[f.id];
      if (c !== "keep") t = t.split(f.text).join(c === "placeholder" ? f.placeholder : ""); });
      return t.replace(/\(\s*\)/g, "").replace(/[ \t]{2,}/g, " ").replace(/ +([,.;:])/g, "$1"); };
    const row = (f) => `<div class="finding" role="radiogroup" aria-label="${esc(f.label)}">
        <span style="flex:1 1 240px"><b>${esc(f.label)}</b>${f.count > 1 ? ` (${f.count} times)` : ""}<br><span class="muted">${esc(f.text)}</span>${f.note ? `<br><span class="muted small">${esc(f.note)}</span>` : ""}</span>
        ${["remove", "placeholder", "keep"].map(o => `<label class="opt"><input type="radio" name="${f.id}" value="${o}" ${choice[f.id] === o ? "checked" : ""}> ${o === "remove" ? "Remove" : o === "placeholder" ? "Use " + esc(f.placeholder) : "Keep"}</label>`).join("")}</div>`;
    const att = (u) => {
      const opts = u.scan.scannable ? [["dont_send", "Don't send"], ["replaced", "Send with private details replaced"], ["keep", "Send as is"]] : [["dont_send", "Don't send"], ["keep", "Send as is"]];
      return `<div class="finding" role="radiogroup" aria-label="Attachment ${esc(u.name)}"><span style="flex:1 1 240px"><b>Attachment: ${esc(u.name)}</b><br><span class="muted">${esc(u.scan.summary)}</span></span>
        ${opts.map(([v, t]) => `<label class="opt"><input type="radio" name="att-${u.id}" value="${v}" ${attChoice[u.id] === v ? "checked" : ""}> ${t}</label>`).join("")}</div>`;
    };
    const flagged = uploads.filter(u => !u.scan.scannable || u.scan.findings.length);
    dlg.innerHTML = `<div class="dh"><h2 id="dlg-title" style="margin:0">Privacy check</h2><p class="muted" style="margin:4px 0 0">Nothing has been sent yet. Choose what to do with each item, then send.</p></div>
      <div class="db"><div><h3 style="margin:0 0 6px;font-size:14px">Your text</h3><p style="margin:0;padding:12px 14px;background:#F3F4F6;border-radius:10px;line-height:1.7;white-space:pre-wrap">${highlight()}</p></div>
      <div><h3 style="margin:0 0 6px;font-size:14px">What was found</h3><div style="border:1px solid var(--line);border-radius:10px">${findings.map(row).join("")}${flagged.map(att).join("")}</div></div>
      <div><h3 style="margin:0 0 6px;font-size:14px">What the AIs will see</h3><p id="pvw" style="margin:0;padding:12px 14px;border:1px solid #BBF7D0;background:#F0FDF4;border-radius:10px;white-space:pre-wrap"></p></div></div>
      <div class="df"><label class="row" style="gap:8px"><input type="checkbox" id="alwaysNames" ${always ? "checked" : ""}> Always replace people's names in this project</label>
      <div class="grow"></div><button class="btn" id="pvCancel">Cancel</button><button class="btn primary" id="pvSend">Send</button></div>`;
    const upd = () => { $("#pvw").textContent = preview(); };
    dlg.querySelectorAll("input[type=radio]").forEach(i => i.onchange = () => {
      if (i.name.startsWith("att-")) attChoice[i.name.slice(4)] = i.value; else choice[i.name] = i.value; upd(); });
    $("#alwaysNames").onchange = e => { always = e.target.checked; upd(); };
    upd();
    const done = val => { dlg.close(); resolve(val); };
    $("#pvCancel").onclick = () => done(null);
    dlg.oncancel = e => { e.preventDefault(); done(null); };
    $("#pvSend").onclick = () => done({decisions: choice, always,
      attachments: uploads.map(u => ({id: u.id, decision: attChoice[u.id] || "keep"}))});
    dlg.showModal();
  });
}

// ------------------------------------------------------------------ new project
function viewNew() {
  const T = G.st.templates;
  G.newp = G.newp || {name: "", template: "course_materials", folder: "", permission: "auto", agents: [...G.st.agent_order], addons: Object.assign({}, T.course_materials.addons)};
  const n = G.newp;
  $("#main").innerHTML = `<h2 style="margin:0;font-size:18px">New project</h2>
    <div class="files">
    <div class="col" style="flex:999 1 560px;min-width:0">
      <label class="col" style="gap:6px;font-weight:600">Project name<input id="npName" type="text" value="${esc(n.name)}" style="min-height:44px"></label>
      <h3 style="margin:6px 0 0">Pick a template</h3>
      <div class="grid2" style="grid-template-columns:repeat(auto-fit,minmax(230px,1fr))">${Object.entries(T).map(([k, t]) =>
        `<button class="tmpl" data-t="${k}" aria-pressed="${n.template === k}"><b style="font-size:15px">${esc(t.label)}</b><span class="muted">${esc(t.desc)}</span></button>`).join("")}</div>
      <section class="card col"><h2>Project folder</h2>
        <div class="row"><input id="npFolder" type="text" style="flex:1 1 320px" placeholder="Leave blank to use ${esc(G.st.settings.projects_dir)}" value="${esc(n.folder)}">
        <button class="btn" id="npBrowse">Browse</button></div>
        <fieldset style="border:0;margin:0;padding:0" class="col"><legend style="font-weight:600;margin-bottom:6px">Inside this folder the AIs can create files, run commands and install tools</legend>
          ${[["auto", "On their own"], ["ask", "Ask me first (they show a plan or ask permission)"], ["plan", "Plan only (read and research, no changes)"]].map(([v, t]) =>
            `<label class="row" style="gap:8px"><input type="radio" name="perm" value="${v}" ${n.permission === v ? "checked" : ""}> ${t}</label>`).join("")}
        </fieldset><p class="muted small" style="margin:0">AI Workspace only lets them read and write inside this folder. Commands run by Claude Code could still reach outside it, so keep important files elsewhere.</p></section>
    </div>
    <aside class="col" style="flex:1 1 320px">
      <section class="card col"><h2>Add-ons for this project</h2>${Object.entries(G.st.addons).map(([k, t]) =>
        `<label class="row" style="gap:8px"><input type="checkbox" data-addon="${k}" ${n.addons[k] ? "checked" : ""}> ${esc(t)}</label>`).join("")}</section>
      <section class="card col"><h2>AIs in this project</h2>${G.st.agent_order.map(a =>
        `<label class="row" style="gap:8px"><input type="checkbox" data-agent="${a}" ${n.agents.includes(a) ? "checked" : ""}> <b style="color:${color(a)}">${esc(label(a))}</b></label>`).join("")}</section>
      <button class="btn primary" id="npCreate" style="min-height:48px">Create project</button>
    </aside></div>`;
  $("#npName").oninput = e => n.name = e.target.value;
  $("#npFolder").oninput = e => n.folder = e.target.value;
  $("#npBrowse").onclick = () => guard(async () => { const {folder} = await api("/api/pick-folder", {}); if (folder) { n.folder = folder; $("#npFolder").value = folder; } });
  document.querySelectorAll("[data-t]").forEach(b => b.onclick = () => { n.template = b.dataset.t; n.addons = Object.assign({}, T[n.template].addons); viewNew(); });
  document.querySelectorAll("input[name=perm]").forEach(r => r.onchange = () => n.permission = r.value);
  document.querySelectorAll("[data-addon]").forEach(c => c.onchange = () => n.addons[c.dataset.addon] = c.checked);
  document.querySelectorAll("[data-agent]").forEach(c => c.onchange = () => { n.agents = G.st.agent_order.filter(a => document.querySelector(`[data-agent=${a}]`).checked); });
  $("#npCreate").onclick = () => guard(async () => {
    if (!n.name.trim()) { toast("Give the project a name."); $("#npName").focus(); return; }
    if (!n.agents.length) { toast("Pick at least one AI."); return; }
    const p = await api("/api/projects", n);
    const steps = (p.flow.steps || []).map(s => n.agents.includes(s.agent) ? s : Object.assign({}, s, {agent: n.agents[0]}));
    if (steps.length) await api(`/api/project/${p.id}/update`, {flow: Object.assign({}, p.flow, {steps})});
    G.newp = null; await refreshState(); await loadProject(p.id); G.view = "workspace"; render();
  });
}

// ------------------------------------------------------------------ flow builder
function viewFlow() {
  const p = proj();
  G.flow = G.flow || JSON.parse(JSON.stringify(p.flow));
  const f = G.flow; const roles = G.st.roles; const agents = p.agents;
  G.addonsEdit = G.addonsEdit || Object.assign({}, p.addons);
  const presets = Object.assign({}, ...Object.entries(G.st.templates).filter(([k]) => k !== "blank").map(([k, t]) => ({[t.label]: t.flow})), G.st.settings.presets || {});
  const sel = (vals, cur, attr) => `<select ${attr}>${vals.map(([v, t]) => `<option value="${v}" ${v === cur ? "selected" : ""}>${esc(t)}</option>`).join("")}</select>`;
  const A = agents.map(a => [a, label(a)]);
  $("#main").innerHTML = `<div class="row"><h2 style="margin:0;font-size:18px">Flow builder</h2><span class="muted">${esc(p.name)}</span><div class="grow"></div>
      <button class="btn" id="fbPreset">Save as preset</button><button class="btn primary" id="fbSave">Use this flow</button></div>
    <div class="files"><div class="col" style="flex:999 1 560px;min-width:0">
      <div class="grid2" role="radiogroup" aria-label="How the AIs work together">${[["relay", "Relay (default)", "One AI at a time. A check step approves or sends work back."], ["discussion", "Discussion", "The AIs talk in one shared thread, then one builds and another checks."], ["draft_merge", "Draft and merge", "Each AI drafts on its own, one merges, the others sign off."], ["team", "Team", "A leader splits a big job into tasks, the others work on them at the same time, then the leader combines them."], ["chat", "Open chat", "No flow. You talk to the AIs directly."]].map(([v, t, d]) =>
        `<label class="card row" style="align-items:flex-start;gap:10px;${f.mode === v ? "border:2px solid var(--accent)" : ""}"><input type="radio" name="mode" value="${v}" ${f.mode === v ? "checked" : ""}><span><b>${t}</b><br><span class="muted">${d}</span></span></label>`).join("")}</div>
      ${f.mode === "relay" ? f.steps.map((s, i) => `<section class="card row" aria-label="Step ${i + 1}">
          <span class="pill" style="font-size:14px">${i + 1}</span>
          <label class="col small muted" style="gap:4px">Who${sel(A, s.agent, `data-i="${i}" data-k="agent"`)}</label>
          <label class="col small muted" style="gap:4px">Does${sel(Object.entries(roles).filter(([k]) => !HIDDEN_ROLES.includes(k)), s.role, `data-i="${i}" data-k="role"`)}</label>
          <label class="row" style="gap:6px;margin-top:14px"><input type="checkbox" data-i="${i}" data-k="lighter" ${s.lighter ? "checked" : ""}> Lighter model</label>
          <span class="muted small" style="flex:1 1 180px;margin-top:14px">${G.st.check_roles.includes(s.role) ? "Checks the step before it: approves or sends it back." : ""}</span>
          <button class="btn small" data-up="${i}" aria-label="Move step ${i + 1} up" ${i ? "" : "disabled"}>Up</button>
          <button class="btn small" data-down="${i}" aria-label="Move step ${i + 1} down" ${i < f.steps.length - 1 ? "" : "disabled"}>Down</button>
          <button class="btn small danger" data-del="${i}" aria-label="Remove step ${i + 1}">Remove</button></section>`).join("") + `<button class="btn" id="fbAdd" style="align-self:flex-start;border-style:dashed">Add step</button>` : ""}
      ${f.mode === "discussion" ? `<section class="card row"><label class="row">Rounds ${sel([[1, "1"], [2, "2"], [3, "3"], [4, "4"], [5, "5"]], +f.rounds, 'id="fbRounds"')}</label>
          <label class="row">Builds the result ${sel(A, f.builder, 'id="fbBuilder"')}</label></section>` : ""}
      ${f.mode === "draft_merge" ? `<section class="card row"><label class="row">Merges the drafts ${sel(A, f.merger, 'id="fbMerger"')}</label></section>` : ""}
      ${f.mode === "team" ? `<section class="card col"><label class="row">Team leader ${sel(A, f.leader || agents[0], 'id="fbLeader"')}</label>
          <p class="muted small" style="margin:0">The leader splits the job into 2 to 8 tasks and gives each one to the best AI for it. Each task gets its own folder under team/, so the AIs never write over each other. The leader then checks the parts, sends any back to be redone, and combines them.</p></section>` : ""}
    </div>
    <aside class="col" style="flex:1 1 320px">
      <section class="card col" aria-labelledby="safeHead"><h2 id="safeHead">What the AIs may do</h2>
        <label class="row">Permission ${sel([["auto", "On their own"], ["ask", "Ask me first"], ["plan", "Plan only"]], G.perm || p.permission, 'id="fbPerm"')}</label>
        <label class="row" style="gap:8px"><input type="checkbox" id="fbCmds" ${(G.askCmds ?? p.ask_commands) ? "checked" : ""}> Ask before an AI runs a command</label>
        <p class="muted small" style="margin:0">On their own: the AIs change files in the project folder without asking, and can run commands. Codex, Antigravity and Copilot are blocked from writing outside the project folder; Claude Code is limited to the project and linked folders. Commands an AI runs are not fenced in, so turn on Ask before commands if that matters. Ask me first: you approve changes and commands. Plan only: read and plan, nothing is saved.</p></section>
      <section class="card col"><h2>Add-ons for this project</h2>${Object.entries(G.st.addons).map(([k, t]) =>
        `<label class="row" style="gap:8px"><input type="checkbox" data-fbaddon="${k}" ${(G.addonsEdit[k] ?? k === "recap") ? "checked" : ""}> ${esc(t)}</label>`).join("")}</section>
      <section class="card col"><h2>When does the run stop?</h2>
        <p class="muted" style="margin:0">When the checker approves. Or after this many tries, then it pauses for you:</p>
        <label class="row">Tries ${sel([[1, "1"], [2, "2"], [3, "3"], [4, "4"], [5, "5"]], +f.max_tries, 'id="fbTries"')}</label>
        <p class="muted small" style="margin:0">You can press Stop any time.</p></section>
      <section class="card col"><h2>Presets</h2>${Object.keys(presets).map(k => `<button class="btn" style="justify-content:flex-start" data-preset="${esc(k)}">${esc(k)}</button>`).join("")}</section>
    </aside></div>`;
  const rerender = () => viewFlow();
  document.querySelectorAll("input[name=mode]").forEach(r => r.onchange = () => { f.mode = r.value; if (f.mode === "relay" && !f.steps.length) f.steps = [{agent: agents[0], role: "build", lighter: false}]; rerender(); });
  document.querySelectorAll("[data-k]").forEach(el => el.onchange = () => { const s = f.steps[+el.dataset.i]; s[el.dataset.k] = el.type === "checkbox" ? el.checked : el.value; rerender(); });
  document.querySelectorAll("[data-up]").forEach(b => b.onclick = () => { const i = +b.dataset.up; [f.steps[i - 1], f.steps[i]] = [f.steps[i], f.steps[i - 1]]; rerender(); });
  document.querySelectorAll("[data-down]").forEach(b => b.onclick = () => { const i = +b.dataset.down; [f.steps[i + 1], f.steps[i]] = [f.steps[i], f.steps[i + 1]]; rerender(); });
  document.querySelectorAll("[data-del]").forEach(b => b.onclick = () => { f.steps.splice(+b.dataset.del, 1); rerender(); });
  $("#fbAdd")?.addEventListener("click", () => { f.steps.push({agent: agents[0], role: "check", lighter: false}); rerender(); });
  $("#fbRounds")?.addEventListener("change", e => f.rounds = +e.target.value);
  $("#fbBuilder")?.addEventListener("change", e => f.builder = e.target.value);
  $("#fbMerger")?.addEventListener("change", e => f.merger = e.target.value);
  $("#fbLeader")?.addEventListener("change", e => f.leader = e.target.value);
  $("#fbTries").onchange = e => f.max_tries = +e.target.value;
  document.querySelectorAll("[data-preset]").forEach(b => b.onclick = () => {
    const pf = JSON.parse(JSON.stringify(presets[b.dataset.preset]));
    pf.steps = (pf.steps || []).map(s => agents.includes(s.agent) ? s : Object.assign(s, {agent: agents[0]}));
    if (!agents.includes(pf.builder)) pf.builder = agents[0]; if (!agents.includes(pf.merger)) pf.merger = agents[0];
    if (pf.mode === "team" && !agents.includes(pf.leader)) pf.leader = agents[0];
    G.flow = pf; rerender(); toast(`Loaded preset: ${b.dataset.preset}. Press "Use this flow" to keep it.`); });
  $("#fbSave").onclick = () => guard(async () => {
    if (f.mode === "relay" && f.steps[0] && G.st.check_roles.includes(f.steps[0].role)) { toast("The first step can't be a check. There's nothing to check yet."); return; }
    G.ps.project = await api(`/api/project/${G.pid}/update`, {flow: f, permission: $("#fbPerm").value, ask_commands: $("#fbCmds").checked, addons: G.addonsEdit});
    G.flow = null; G.perm = null; G.askCmds = null; G.addonsEdit = null; toast("Flow, permissions and add-ons saved."); go("workspace"); });
  document.querySelectorAll("[data-fbaddon]").forEach(c => c.onchange = () => { G.addonsEdit[c.dataset.fbaddon] = c.checked; });
  $("#fbPerm").onchange = e => { G.perm = e.target.value; };
  $("#fbCmds").onchange = e => { G.askCmds = e.target.checked; };
  $("#fbPreset").onclick = () => guard(async () => {
    const name = prompt("Name for this preset"); if (!name) return;
    const presetsNow = Object.assign({}, G.st.settings.presets || {}, {[name]: f});
    G.st.settings = await api("/api/settings", {presets: presetsNow}); toast("Preset saved."); rerender(); });
}

// ------------------------------------------------------------------ usage
function viewUsage() {
  const u = G.st.usage; const s = G.st.settings; const p = proj();
  const low = G.st.agent_order.filter(a => u[a]?.low);
  const meter = (name, e) => { const left = e?.left; const pct = left == null ? 0 : Math.round(left);
    return `<div><div class="row" style="justify-content:space-between"><span>${name}</span><b>${left == null ? "Unknown" : (pct + "% left")}</b></div>
      <div class="meter ${pct < s.warn_below ? "low" : ""}" role="img" aria-label="${left == null ? "Unknown" : pct + " percent left"}"><div style="width:${pct}%"></div></div>
      ${e?.resets_at ? `<span class="muted small">Resets ${new Date(e.resets_at * 1000).toLocaleString()}</span>` : ""}</div>`; };
  $("#main").innerHTML = `<div class="row"><h2 style="margin:0;font-size:18px">Usage and backups</h2><span class="muted">Numbers with ~ are estimates</span><div class="grow"></div>
      <button class="btn" id="usRefresh">Refresh</button></div>
    ${low.map(a => `<div class="banner warn"><b>${esc(label(a))} is running low.</b> If it runs out during a run, its turn moves to ${esc(label(s.backups[a]))} and the run keeps going.</div>`).join("")}
    <div class="grid2">${G.st.agent_order.map(a => { const e = u[a] || {}; return `<section class="card col" style="${e.low ? "border:2px solid #EA580C" : ""}">
        <div class="row"><span class="dot" style="background:${color(a)}"></span><h2 style="margin:0">${esc(label(a))}</h2><span class="grow"></span><span class="pill ${e.live ? "ok" : ""}">${e.live ? "Live" : "Estimate"}</span></div>
        ${meter("5-hour window", e.five_h)}${meter("Week", e.week)}
        <p class="muted small" style="margin:0">${a === "codex" ? (e.live ? "Read from Codex's own records on this computer." : "No Codex records found yet, so this is an estimate.") : `${esc(label(a))} doesn't let outside apps read usage, so this is estimated from what was sent and received.`}</p>
        ${e.live ? "" : `<details><summary>Set from official page</summary><div class="row" style="margin-top:8px">
          <label class="row">5-hour % left <input type="number" min="0" max="100" data-cal5="${a}" style="width:80px"></label>
          <label class="row">Week % left <input type="number" min="0" max="100" data-calw="${a}" style="width:80px"></label>
          <button class="btn small" data-cal="${a}">Save</button></div><p class="muted small">The estimate learns your real rate from these.</p></details>`}
        <label class="row">If it runs out, hand off to <select data-backup="${a}">${G.st.agent_order.filter(b => b !== a).map(b => `<option value="${b}" ${s.backups[a] === b ? "selected" : ""}>${esc(label(b))}</option>`).join("")}</select></label>
        ${p ? `<label class="row" style="gap:8px"><input type="checkbox" data-use="${a}" ${p.agents.includes(a) ? "checked" : ""}> Use in this project</label>` : ""}
      </section>`; }).join("")}</div>
    <section class="card col"><h2>Rules for every project</h2>
      <label class="row">Warn me when an AI has less than <select id="usWarn">${[10, 15, 20, 25, 30].map(v => `<option ${+s.warn_below === v ? "selected" : ""}>${v}</option>`).join("")}</select>% left</label>
      <label class="row" style="gap:8px"><input type="checkbox" id="usAuto" ${s.auto_handoff ? "checked" : ""}> Hand off automatically if an AI runs out during a run</label>
      <label class="row" style="gap:8px"><input type="checkbox" id="usLight" ${s.lighter_before_handoff ? "checked" : ""}> Try the same AI's lighter model before handing off</label></section>`;
  const saveS = c => guard(async () => { G.st.settings = await api("/api/settings", c); });
  $("#usRefresh").onclick = () => guard(async () => { G.st.usage = await api("/api/usage"); viewUsage(); renderTop(); });
  document.querySelectorAll("[data-cal]").forEach(b => b.onclick = () => guard(async () => {
    const a = b.dataset.cal; const v5 = document.querySelector(`[data-cal5=${a}]`).value; const vw = document.querySelector(`[data-calw=${a}]`).value;
    if (v5 === "") { toast("Type the 5-hour number from the official page."); return; }
    G.st.usage = await api("/api/usage/calibrate", {agent: a, five_h_left: +v5, week_left: vw === "" ? null : +vw}); viewUsage(); renderTop(); }));
  document.querySelectorAll("[data-backup]").forEach(sl => sl.onchange = () => saveS({backups: Object.assign({}, s.backups, {[sl.dataset.backup]: sl.value})}));
  document.querySelectorAll("[data-use]").forEach(c => c.onchange = () => guard(async () => {
    const agents = G.st.agent_order.filter(a => document.querySelector(`[data-use=${a}]`).checked);
    if (!agents.length) { toast("Keep at least one AI."); c.checked = true; return; }
    G.ps.project = await api(`/api/project/${G.pid}/update`, {agents}); }));
  $("#usWarn").onchange = e => saveS({warn_below: +e.target.value});
  $("#usAuto").onchange = e => saveS({auto_handoff: e.target.checked});
  $("#usLight").onchange = e => saveS({lighter_before_handoff: e.target.checked});
}

// ------------------------------------------------------------------ files and undo points
async function loadFiles() { G.files = await api(`/api/project/${G.pid}/files`); if (G.view === "files") viewFiles(); }
function viewFiles() {
  if (!G.files) { $("#main").innerHTML = `<p class="muted">Loading files...</p>`; loadFiles(); return; }
  const {files, undo, runs} = G.files;
  const sel = G.fileSel;
  const f = files.find(x => x.path === sel);
  $("#main").innerHTML = `<div class="row"><h2 style="margin:0;font-size:18px">Files and undo points</h2><span class="muted">${esc(proj().name)}</span><div class="grow"></div>
      <button class="btn" id="fOpenFolder">Open project folder</button></div>
    <div class="files">
      <nav class="card flist" aria-label="Files"><h2>Files</h2>${files.length ? files.map(x => `<button data-f="${esc(x.path)}" ${x.path === sel ? 'aria-current="true"' : ""} style="${x.email_draft ? "border:1px solid #FDBA74;background:#FFF7ED" : ""}">
          <b>${esc(x.path)}</b><span class="muted small">${x.email_draft ? "Email draft, waiting for your approval" : esc([label(x.agent || "") || "", x.label].filter(Boolean).join(", ")) || new Date(x.mtime * 1000).toLocaleString()}</span></button>`).join("") : '<p class="muted">No files yet.</p>'}</nav>
      <section class="card preview" aria-label="Preview">${f ? `<div class="row" style="margin-bottom:10px"><h2 style="margin:0">${esc(f.path)}</h2><span class="grow"></span>
          ${f.email_draft ? `<button class="btn small primary" id="fEmail">Open in Outlook as a draft</button>` : ""}
          <button class="btn small" id="fOpen">Open</button></div><div id="fBody"></div>` : '<p class="muted">Pick a file to preview it.</p>'}</section>
      <aside class="card timeline" aria-label="Undo points"><h2>Undo points</h2><p class="muted" style="margin:0 0 8px">One is saved before every AI turn. Rolling back undoes everything after it, and saves an undo point first.</p>
        <ol class="plain">${undo.slice(0, 40).map(u => `<li><span style="flex:1"><b style="color:${color(u.agent)}">${esc(label(u.agent) || "")}</b> ${new Date(u.at).toLocaleString()}<br>${esc(u.label)}</span>
          <button class="btn small" data-undo="${u.id}">Roll back</button></li>`).join("") || '<li class="muted">None yet.</li>'}</ol>
        <h2 style="margin-top:14px">Runs and proof</h2><ol class="plain">${runs.map(r => `<li><span style="flex:1">${new Date((r.started || "")).toLocaleString()}<br><span class="pill ${(VERDICT[r.verdict] || STATUS[r.status] || ["", ""])[1]}">${(VERDICT[r.verdict] || STATUS[r.status] || [r.status])[0]}</span> <span class="muted small">${esc((r.request || "").slice(0, 80))}</span>
          ${r.usage && Object.keys(r.usage).length ? `<br><span class="muted small">Used about: ${esc(usageLine(r.usage))}</span>` : ""}</span>
          ${r.checks ? `<button class="btn small" data-proof="${r.id}">Proof</button>` : ""}</li>`).join("") || '<li class="muted">No runs yet.</li>'}</ol></aside>
    </div>`;
  $("#fOpenFolder").onclick = () => guard(() => api(`/api/project/${G.pid}/open`, {}));
  document.querySelectorAll("[data-f]").forEach(b => b.onclick = () => { G.fileSel = b.dataset.f; viewFiles(); });
  document.querySelectorAll("[data-undo]").forEach(b => b.onclick = () => guard(async () => {
    if (!confirm("Roll the project folder back to this point? An undo point is saved first, so you can undo the rollback.")) return;
    await api(`/api/project/${G.pid}/rollback`, {undo_id: b.dataset.undo}); toast("Rolled back."); await loadFiles(); }));
  document.querySelectorAll("[data-proof]").forEach(b => b.onclick = () => guard(() => api(`/api/project/${G.pid}/open`, {proof_run: b.dataset.proof})));
  if (f) {
    $("#fOpen").onclick = () => guard(() => api(`/api/project/${G.pid}/open`, {path: f.path}));
    $("#fEmail")?.addEventListener("click", () => guard(async () => { await api(`/api/project/${G.pid}/email`, {path: f.path}); toast("Opened as an unsent draft. Nothing was sent."); }));
    const raw = `/api/project/${G.pid}/file?mode=raw&path=${encodeURIComponent(f.path)}&token=${encodeURIComponent(TOKEN)}`;
    const ext = f.path.split(".").pop().toLowerCase();
    if (["html", "htm"].includes(ext)) $("#fBody").innerHTML = `<iframe sandbox="allow-scripts allow-forms allow-modals" title="Preview of ${esc(f.path)}" src="${raw}"></iframe>`;
    else if (["png", "jpg", "jpeg", "gif", "svg", "webp"].includes(ext)) $("#fBody").innerHTML = `<img src="${raw}" alt="Preview of ${esc(f.path)}" style="max-width:100%">`;
    else if (["docx", "xlsx", "pptx", "pdf", "zip"].includes(ext)) $("#fBody").innerHTML = `<p class="muted">Press Open to see this file in its normal program.</p>`;
    else guard(async () => { const d = await api(`/api/project/${G.pid}/file?path=${encodeURIComponent(f.path)}`); const fb = $("#fBody"); if (fb) fb.innerHTML = `<pre>${esc(d.text)}</pre>`; });
  }
}

// ------------------------------------------------------------------ settings
function viewSettings() {
  const s = G.st.settings; const nt = s.notifications || {};
  const cp = s.agents.copilot || {};
  $("#main").innerHTML = `<h2 style="margin:0;font-size:18px">Settings</h2>
    <section class="card col"><h2>Version and updates</h2>
      <p style="margin:0">You have AI Workspace ${esc(G.st.version)}. When you download a newer AI Workspace zip, an Install update button appears at the top.</p>
      <div class="row"><button class="btn" id="uCheck">Check Downloads for an update</button><button class="btn" id="uPick">Install from a zip file</button></div></section>
    <section class="card col"><h2>Copilot (optional)</h2>
      <label class="row" style="gap:8px"><input type="checkbox" id="cpOn" ${cp.enabled ? "checked" : ""}> Use Copilot as a fourth AI</label>
      <p class="muted small" style="margin:0">Works with Copilot Free or free Copilot Pro for verified teachers on GitHub Education. Install it, sign in once, then turn it on. New projects include it, and you can add it to older projects under Usage and backups.</p>
      <div class="row"><button class="btn" id="cpInstall">Install Copilot</button><button class="btn" id="cpSign">Sign in to Copilot</button></div></section>
    <section class="card col"><h2>Practice mode</h2>
      <label class="row" style="gap:8px"><input type="checkbox" id="sPractice" ${s.practice_mode ? "checked" : ""}> Use stand-in AIs (no usage spent)</label>
      <p class="muted small" style="margin:0">Good for learning the app. Put [sendback-once], [choice-test], [perm-test] or [limit-codex] in a request to see those features.</p></section>
    <section class="card col"><h2>Check the AIs</h2>
      <div class="row"><button class="btn" id="sTest">Check installs</button><button class="btn" id="sPing">Check sign-ins (uses a tiny bit of usage)</button></div>
      <div id="sTestOut">${G.selftest ? selftestTable(G.selftest) : ""}</div></section>
    <section class="card col" aria-labelledby="ntHead"><h2 id="ntHead">Windows notifications</h2>
      <p class="muted small" style="margin:0">A Windows notification pops up when you're in another window. Clicking it brings you back to the project.</p>
      <label class="row" style="gap:8px"><input type="checkbox" id="ntDone" ${nt.finished !== false ? "checked" : ""}> When a run or batch finishes</label>
      <label class="row" style="gap:8px"><input type="checkbox" id="ntNeeds" ${nt.needs_you !== false ? "checked" : ""}> When an AI needs you (a choice, an approval or a plan to OK)</label>
      <p class="small" style="margin:0" id="ntState">${notifyStateText()}</p>
      <div class="row">${notifyPerm() === "default" ? '<button class="btn primary" id="ntAllow">Allow notifications</button>' : ""}<button class="btn" id="ntTest">Send a test notification</button></div></section>
    <section class="card col"><h2>Defaults</h2>
      <label class="row">Default thinking level <select id="sThink">${THINK.map(t => `<option ${s.thinking === t ? "selected" : ""}>${t}</option>`).join("")}</select></label>
      <label class="row">Stop a single AI turn after <input type="number" id="sTimeout" min="5" max="240" value="${s.turn_timeout_minutes}" style="width:80px"> minutes</label>
      <label class="col">New projects go in<input type="text" id="sDir" value="${esc(s.projects_dir)}"></label>
      <label class="row">Project recaps are written by <select id="sRecap">${G.st.agent_order.map(a => `<option value="${a}" ${(s.recap_writer || "claude") === a ? "selected" : ""}>${esc(label(a))}</option>`).join("")}</select></label>
      <p class="muted small" style="margin:0">On its lighter model, after each run, batch or discussion, if that AI is in the project. Turn recaps off for a project with the Project recap add-on.</p>
      <label class="row">Open AI Workspace in <select id="sBrowser">${[["auto", "Chrome if installed, otherwise Edge"], ["chrome", "Chrome"], ["edge", "Microsoft Edge"], ["default", "My default browser, as a tab"]]
        .map(([v, t]) => `<option value="${v}" ${(s.window_browser || "auto") === v ? "selected" : ""}>${t}</option>`).join("")}</select></label>
      <p class="muted small" style="margin:0">The window uses its own private browser profile that is never signed in to any account. A change takes effect the next time AI Workspace opens.</p>
      <div><button class="btn" id="sSave">Save defaults</button></div></section>
    <details class="card"><summary><b>Advanced: how each AI is started</b></summary><div class="col" style="margin-top:10px">
      ${G.st.agent_order.map(a => { const c = s.agents[a]; return `<div class="row"><b style="width:110px;color:${color(a)}">${esc(c.label)}</b>
        <label class="row">Command <input type="text" data-cmd="${a}" value="${esc(c.command)}"></label>
        ${c.kind === "acp" ? `<label class="row">Arguments <input type="text" data-args="${a}" value="${esc((c.args || []).join(" "))}"></label>` :
        `<label class="row">Best models, in order <input type="text" data-models="${a}" value="${esc((c.best_models || []).join(", "))}"></label>
         <label class="row">Lighter model <input type="text" data-light="${a}" value="${esc(c.lighter_model)}" style="width:110px"></label>`}</div>`; }).join("")}
      <div><button class="btn" id="sAgents">Save</button></div></div></details>
    <section class="card row"><button class="btn danger" id="sQuit">Close AI Workspace</button><span class="muted small">Closing the window also closes the app once no run is going.</span></section>`;
  const saveS = (c, msg) => guard(async () => { G.st.settings = await api("/api/settings", c); toast(msg || "Saved."); });
  $("#sPractice").onchange = e => guard(async () => { G.st.settings = await api("/api/settings", {practice_mode: e.target.checked}); render(); });
  $("#uCheck").onclick = () => guard(async () => { await checkUpdate(); toast(G.update ? `Version ${G.update.version} found. Use Install update at the top.` : "No newer AI Workspace zip in your Downloads."); });
  $("#uPick").onclick = () => guard(async () => { const {file} = await api("/api/pick-file", {}); if (file) await installUpdate(file); });
  $("#cpOn").onchange = e => guard(async () => {
    G.st.settings = await api("/api/settings", {agents: {copilot: {enabled: e.target.checked}}});
    await refreshState(); toast(e.target.checked ? "Copilot is on." : "Copilot is off."); render(); });
  $("#cpInstall").onclick = () => guard(async () => { await api("/api/agent/install", {agent: "copilot"}); toast("Installing Copilot. You'll get a message when it's done."); });
  $("#cpSign").onclick = () => guard(async () => { await api("/api/agent/signin", {agent: "copilot"}); toast("A sign-in window opened. Follow the steps there."); });
  $("#sTest").onclick = () => runSelftest(false);
  $("#sPing").onclick = () => runSelftest(true);
  const saveNt = () => saveS({notifications: {finished: $("#ntDone").checked, needs_you: $("#ntNeeds").checked}}, "Notification settings saved.");
  $("#ntDone").onchange = saveNt; $("#ntNeeds").onchange = saveNt;
  $("#ntAllow")?.addEventListener("click", () => guard(async () => { await askNotifyPermission(); render(); }));
  $("#ntTest").onclick = () => guard(async () => {
    if (notifyPerm() === "default") await askNotifyPermission();
    if (notifyPerm() !== "granted") { toast(notifyStateText()); render(); return; }
    notify("AI Workspace", "Notifications are working. You'll see these when a run finishes or an AI needs you.", null, true);
    toast("Test notification sent. Look at the bottom right of your screen."); });
  $("#sSave").onclick = () => saveS({thinking: $("#sThink").value, turn_timeout_minutes: +$("#sTimeout").value, projects_dir: $("#sDir").value.trim(), window_browser: $("#sBrowser").value, recap_writer: $("#sRecap").value});
  $("#sAgents").onclick = () => { const agents = {};
    G.st.agent_order.forEach(a => { const c = {command: document.querySelector(`[data-cmd=${a}]`).value.trim()};
      const args = document.querySelector(`[data-args=${a}]`); if (args) c.args = args.value.trim() ? args.value.trim().split(/\s+/) : [];
      const m = document.querySelector(`[data-models=${a}]`); if (m) c.best_models = m.value.split(",").map(x => x.trim()).filter(Boolean);
      const l = document.querySelector(`[data-light=${a}]`); if (l) c.lighter_model = l.value.trim(); agents[a] = c; });
    saveS({agents}); };
  $("#sQuit").onclick = () => guard(async () => { let r = await api("/api/quit", {});
    if (!r.ok && confirm(r.reason + " Close anyway? The run stops and can be resumed later.")) r = await api("/api/quit", {force: true});
    if (r.ok) document.body.innerHTML = "<p style='padding:24px'>AI Workspace is closed. You can close this window.</p>"; });
}
function selftestTable(res) {
  setTimeout(() => document.querySelectorAll("[data-signin]").forEach(b => b.onclick = () => guard(async () => {
    await api("/api/agent/signin", {agent: b.dataset.signin}); toast("A sign-in window opened. Follow the steps there."); })), 0);
  return `<table class="simple"><thead><tr><th>AI</th><th>Status</th><th>Details</th><th><span class="sr">Sign in</span></th></tr></thead><tbody>${Object.entries(res).map(([a, r]) =>
    `<tr><td>${esc(r.label)}</td><td><span class="pill ${r.ok ? "ok" : "bad"}">${r.ok ? "Ready" : "Needs attention"}</span></td><td class="small">${esc(r.detail)}</td>
     <td>${r.found && r.found !== "stand-in" ? `<button class="btn small" data-signin="${a}">Open sign-in</button>` : ""}</td></tr>`).join("")}</tbody></table>`;
}
async function runSelftest(ping) {
  $("#sTestOut").innerHTML = `<p class="muted">Checking...</p>`;
  await guard(async () => { G.selftest = await api("/api/selftest", {ping}); if ($("#sTestOut")) $("#sTestOut").innerHTML = selftestTable(G.selftest); });
}

boot().catch(e => { document.body.innerHTML = `<p style="padding:24px">AI Workspace could not start: ${esc(e.message)}</p>`; });
