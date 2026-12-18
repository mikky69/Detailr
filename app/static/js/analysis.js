import { mFocus } from "./common.js";
import { $, $$, state, api, apiBlob, prepareFile, pdfOptions, toast, showPdf, download, PanZoom, busy, esc, fmt, utilColor, onCodeChange, buildForm } from "./common.js";

// ------------------------------------------------------------------ state
let M = null;          // model
let R = null, D = null; // results, design
let sel = null;        // {type:'node'|'member', id}
let tool = "select", show = "model", view = "2d", combo = 0, pendingNode = null;
let probe = null;                       // {mid, t} – live read-out along a member
let labels = true, fontK = 1, gridOn = true;
let envMode = false, envSide = null;    // envelope of all ULS combinations
let anim = { on: false, t0: 0 }, deflK = 1;
let live = false, liveTimer = null;
let pz, three = null;
const loadTool = { case: "G", dir: "Y", value: -10, kind: "udl", where: "click", at: 0 };
let hist = [], hidx = -1;

// ------------------------------------------------------------------ undo / redo
function record() {
  if (!M) return;
  const snap = JSON.stringify(M);
  if (hist[hidx] === snap) return;
  hist = hist.slice(0, hidx + 1); hist.push(snap);
  if (hist.length > 200) hist.shift();
  hidx = hist.length - 1; histButtons();
}
function restore(i) {
  hidx = i; M = JSON.parse(hist[hidx]);
  M.member_loads ||= []; M.node_loads ||= []; M.supports ||= []; M.sections ||= [];
  R = null; D = null; pendingNode = null;
  if (sel && !(sel.type === "node" ? nodeById(sel.id) : memberById(sel.id))) sel = null;
  $("#an-combo").innerHTML = ""; $("#an-legend").style.display = "none";
  $("#an-name").value = M.name || "";
  renderTable(); renderSelection(); renderResults(); refresh(); histButtons();
}
function undo() { if (hidx > 0) { restore(hidx - 1); toast("Undo"); } }
function redo() { if (hidx < hist.length - 1) { restore(hidx + 1); toast("Redo"); } }
function histButtons() {
  const u = $("#an-undo"), r = $("#an-redo"), d = $("#an-delsel");
  if (u) u.disabled = hidx <= 0; if (r) r.disabled = hidx >= hist.length - 1; if (d) d.disabled = !sel;
}
function deleteItem(p) {
  if (!M || !p) return;
  if (p.type === "member") { M.members = M.members.filter((m) => String(m.id) !== String(p.id)); M.member_loads = M.member_loads.filter((l) => String(l.member) !== String(p.id)); }
  else {
    const gone = new Set(M.members.filter((m) => String(m.i) === String(p.id) || String(m.j) === String(p.id)).map((m) => String(m.id)));
    M.members = M.members.filter((m) => !gone.has(String(m.id))); M.member_loads = M.member_loads.filter((l) => !gone.has(String(l.member)));
    M.nodes = M.nodes.filter((n) => String(n.id) !== String(p.id)); M.supports = M.supports.filter((s) => String(s.node) !== String(p.id));
    M.node_loads = M.node_loads.filter((l) => String(l.node) !== String(p.id));
  }
  if (sel && sel.type === p.type && String(sel.id) === String(p.id)) sel = null;
  invalidate(); renderSelection();
  toast(`Deleted ${p.type} ${p.id} – Ctrl+Z to undo`);
}

const TPARAMS = {
  portal: [{ k: "span", label: "Span", def: 20, unit: "m" }, { k: "eaves", label: "Eaves height", def: 6, unit: "m" }, { k: "apex", label: "Apex rise", def: 1.5, unit: "m" }],
  truss: [{ k: "kind", label: "Type", type: "sel", def: "pratt", opts: ["pratt", "howe", "warren", "fink"] }, { k: "span", label: "Span", def: 12, unit: "m" },
    { k: "height", label: "Height", def: 2, unit: "m" }, { k: "panels", label: "Panels", def: 6 }, { k: "spacing", label: "Truss spacing", def: 4, unit: "m" },
    { k: "load_g", label: "Dead load", def: 1.0, unit: "kN/m²" }, { k: "load_q", label: "Imposed load", def: 0.75, unit: "kN/m²" }],
  frame2d: [{ k: "bays", label: "Bays", def: 3 }, { k: "storeys", label: "Storeys", def: 3 }, { k: "bay", label: "Bay width", def: 6, unit: "m" }, { k: "storey", label: "Storey height", def: 3.5, unit: "m" },
    { k: "material", label: "Material", type: "sel", def: "rc", opts: [["rc", "Reinforced concrete"], ["steel", "Steel"]] }, { k: "udl_g", label: "Beam UDL Gk", def: 25, unit: "kN/m" }, { k: "udl_q", label: "Beam UDL Qk", def: 10, unit: "kN/m" }, { k: "wind", label: "Wind", def: 5, unit: "kN/m (height)" }],
  beam: [{ k: "spans", label: "Spans (comma sep.)", type: "text", def: "5,6,5", unit: "m" }, { k: "material", label: "Material", type: "sel", def: "rc", opts: [["rc", "Reinforced concrete"], ["steel", "Steel"]] },
    { k: "udl_g", label: "UDL Gk", def: 20, unit: "kN/m" }, { k: "udl_q", label: "UDL Qk", def: 12, unit: "kN/m" },
    { k: "point_g", label: "Point load Gk", def: 0, unit: "kN" }, { k: "point_q", label: "Point load Qk", def: 0, unit: "kN" },
    { k: "point_span", label: "…on span no.", def: 1 }, { k: "point_a", label: "…at distance from left support (0 = mid-span)", def: 0, unit: "m" }],
  frame3d: [{ k: "bays_x", label: "Bays in X", def: 2 }, { k: "bays_z", label: "Bays in Z", def: 2 }, { k: "storeys", label: "Storeys", def: 2 }, { k: "bay_x", label: "Bay X", def: 6, unit: "m" },
    { k: "bay_z", label: "Bay Z", def: 5, unit: "m" }, { k: "storey", label: "Storey height", def: 3.5, unit: "m" },
    { k: "material", label: "Material", type: "sel", def: "steel", opts: [["steel", "Steel"], ["rc", "Reinforced concrete"]] }, { k: "udl_g", label: "Beam UDL Gk", def: 15, unit: "kN/m" }, { k: "udl_q", label: "Beam UDL Qk", def: 7.5, unit: "kN/m" }],
};

export function init() {
  pz = new PanZoom($("#an-canvas"), draw2d);
  const tsel = $("#an-template");
  const renderT = () => buildForm($("#an-tparams"), TPARAMS[tsel.value].map((f) => ({ type: "num", ...f })), {});
  tsel.addEventListener("change", renderT); renderT();
  $("#an-make").addEventListener("click", makeTemplate);
  $("#an-blank2").addEventListener("click", () => setModel(blank(2)));
  $("#an-blank3").addEventListener("click", () => setModel(blank(3)));
  const drop = $("#an-drop"), file = $("#an-file");
  drop.addEventListener("click", () => file.click());
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); importDxf(e.dataTransfer.files[0]); });
  file.addEventListener("change", () => { const f = file.files[0]; file.value = ""; if (f) importDxf(f); });
  $("#an-sample").addEventListener("click", async () => {
    try { const m = await api("/api/analysis/import-sample", { name: "frame_3d.dxf", code: state.code }); addDefaultLoads(m); setModel(m); toast("Imported 3D frame: beams loaded with 10 kN/m G + 5 kN/m Q"); } catch (e) { toast(e.message, true); }
  });
  $$("#an-tools button").forEach((b) => b.addEventListener("click", () => setTool(b.dataset.tool)));
  $$("#an-viewmode button").forEach((b) => b.addEventListener("click", () => setView(b.dataset.v)));
  $$("#an-show button").forEach((b) => b.addEventListener("click", () => setShow(b.dataset.s)));
  // ---- view bar: labels, text size, grid, deflection animation, live solve, keys
  $("#an-vb-labels").addEventListener("click", (e) => { labels = !labels; e.currentTarget.classList.toggle("on", labels); refresh(); });
  $("#an-vb-grid").addEventListener("click", (e) => { gridOn = !gridOn; e.currentTarget.classList.toggle("on", gridOn); refresh(); });
  $("#an-vb-aminus").addEventListener("click", () => { fontK = Math.max(0.7, fontK - 0.15); refresh(); });
  $("#an-vb-aplus").addEventListener("click", () => { fontK = Math.min(2, fontK + 0.15); refresh(); });
  $("#an-vb-anim").addEventListener("click", (e) => {
    anim.on = !anim.on; anim.t0 = performance.now(); e.currentTarget.classList.toggle("on", anim.on);
    if (anim.on) { if (show !== "defl") setShow("defl"); animLoop(); } else refresh();
  });
  $("#an-vb-deflk").addEventListener("input", (e) => { deflK = Number(e.target.value); $("#an-vb-deflk-v").textContent = "×" + deflK.toFixed(1); refresh(); });
  $("#an-live").addEventListener("change", (e) => { live = e.target.checked; $("#an-live-state").textContent = live ? "re-solves as you edit" : ""; if (live) scheduleLive(); });
  $("#an-vb-keys").addEventListener("click", () => $("#an-keys").classList.toggle("on"));
  $("#an-keys").addEventListener("click", () => $("#an-keys").classList.remove("on"));
  $("#an-combo").addEventListener("change", (e) => {
    envMode = e.target.value === "env";
    if (!envMode) combo = Number(e.target.value);
    else combo = Math.max(0, R.combos.findIndex((c) => !c.sls));
    refresh(); renderSelection();
  });
  $("#an-fit").addEventListener("click", fit);
  $("#an-run").addEventListener("click", run);
  $("#an-report").addEventListener("click", report);
  $("#an-save").addEventListener("click", () => M && download(new Blob([JSON.stringify(M, null, 1)], { type: "application/json" }), (M.name || "model").replace(/\W+/g, "_") + ".json"));
  $("#an-open").addEventListener("click", () => $("#an-open-file").click());
  $("#an-open-file").addEventListener("change", async (e) => { const f = e.target.files[0]; e.target.value = ""; if (!f) return; try { setModel(JSON.parse(await f.text())); } catch (err) { toast("That file is not a Detailr model (.json): " + err.message, true); } });
  $("#an-name").addEventListener("input", (e) => M && (M.name = e.target.value));
  $("#an-sw").addEventListener("change", (e) => { if (M) { M.self_weight = e.target.checked; invalidate(); } });
  $("#an-grade").addEventListener("change", (e) => { if (M) { M.grade = e.target.value; invalidate(); } });
  $$("#an-tabletabs button").forEach((b) => b.addEventListener("click", () => { $$("#an-tabletabs button").forEach((x) => x.classList.toggle("on", x === b)); renderTable(); }));
  $("#an-add-row").addEventListener("click", addRow);
  $("#an-undo").addEventListener("click", undo);
  $("#an-redo").addEventListener("click", redo);
  $("#an-delsel").addEventListener("click", () => deleteItem(sel));
  document.addEventListener("keydown", (e) => {
    if (!$("#view-analysis").classList.contains("active")) return;
    if (/INPUT|SELECT|TEXTAREA/.test(document.activeElement?.tagName || "")) return;
    const mod = e.ctrlKey || e.metaKey;
    if (mod && e.key.toLowerCase() === "z" && !e.shiftKey) { e.preventDefault(); undo(); }
    else if (mod && (e.key.toLowerCase() === "y" || (e.key.toLowerCase() === "z" && e.shiftKey))) { e.preventDefault(); redo(); }
    else if ((e.key === "Delete" || e.key === "Backspace") && sel) { e.preventDefault(); deleteItem(sel); }
    else if (e.key === "Escape") { pendingNode = null; sel = null; probe = null; $("#an-keys").classList.remove("on"); renderSelection(); histButtons(); refresh(); }
    else if (mod && e.key === "Enter") { e.preventDefault(); run(); }
    else if (!mod && !e.altKey) {
      const k = e.key.toLowerCase();
      const tools = { "1": "select", "2": "node", "3": "member", "4": "support", "5": "load", "6": "delete" };
      const shows = { "0": "model", b: "M", s: "V", n: "N", d: "defl", u: "util" };
      if (tools[k]) setTool(tools[k]);
      else if (shows[k]) setShow(shows[k]);
      else if (k === "f") fit();
      else if (k === "l") $("#an-vb-labels").click();
      else if (k === "g") $("#an-vb-grid").click();
      else if (k === "a" && show === "defl") $("#an-vb-anim").click();
      else if (k === "r") run();
      else if (k === "?" || k === "k") $("#an-keys").classList.toggle("on");
      else if (k === "x" && sel) deleteItem(sel);
    }
  });
  pz.onClick = onClick2d;
  pz.onDown = onDown2d;
  pz.onMove = ([x, y], e) => {
    if (!M) return;
    if (R && show !== "util" && view === "2d") {
      const pr = probeAt(x, y);
      const r = $("#an-canvas").getBoundingClientRect();
      probe = pr ? { ...pr, sx: e.clientX - r.left, sy: e.clientY - r.top } : null;
      pz.redraw();
    }
    const s = snap(x, y);
    $("#an-statusbar").textContent = `${M.dim === 3 ? "3D model (isometric view)" : "2D model"} · ${M.nodes.length} nodes · ${M.members.length} members · cursor x ${fmt(s[0], 2)} y ${fmt(s[1], 2)} m · tool: ${tool}` + (pendingNode ? " · pick end node" : "");
  };
  onCodeChange((c) => { if (M) { M.code = c; invalidate(); } });
  setModel(null);
}

function blank(dim) {
  return { name: dim === 3 ? "New 3D model" : "New 2D model", dim, code: state.code, self_weight: true, nodes: [], members: [],
    sections: [{ id: "S1", type: "steel", name: "UB 305x165x40" }, { id: "C1", type: "steel", name: "UC 203x203x46" }],
    supports: [], member_loads: [], node_loads: [] };
}

function addDefaultLoads(m) {
  m.member_loads = m.members.filter((x) => x.section === "BM").flatMap((x) => [{ member: x.id, case: "G", w: [0, -10, 0] }, { member: x.id, case: "Q", w: [0, -5, 0] }]);
}

async function makeTemplate() {
  const t = $("#an-template").value;
  const p = {};
  $$("#an-tparams [data-k]").forEach((el) => { p[el.dataset.k] = el.type === "number" ? Number(el.value) : el.value; });
  try { setModel(await api("/api/analysis/template", { template: t, code: state.code, ...p })); } catch (e) { toast(e.message, true); }
}

let lastSrc = null;
async function reimport() {
  const m = await api("/api/analysis/import-dxf", { ...lastSrc, code: state.code, support: $("#an-support").value });
  pdfOptions($("#an-pdfopts"), lastSrc, m.source, () => { busy("#an-busy", true); reimport().catch((e) => toast(e.message, true)).finally(() => busy("#an-busy", false)); });
  setModel(m);
  toast(`Imported ${m.members.length} members. Add loads, then run.`);
}

async function importDxf(f) {
  if (!f) return;
  busy("#an-busy", true);
  try {
    lastSrc = await prepareFile(f);
    await reimport();
  } catch (e) { toast(e.message, true); } finally { busy("#an-busy", false); }
}

function setModel(m) {
  M = m; R = null; D = null; sel = null; pendingNode = null;
  if (M) {
    M.code = state.code; M.member_loads ||= []; M.node_loads ||= []; M.supports ||= []; M.sections ||= [];
    hist = [JSON.stringify(M)]; hidx = 0;
    $("#an-name").value = M.name || ""; $("#an-sw").checked = M.self_weight !== false;
    if (M.dim === 3 && view === "2d") setView("3d", true); else if (M.dim === 2 && view === "3d") setView("2d", true);
  }
  if (!M) { hist = []; hidx = -1; }
  $("#an-combo").innerHTML = ""; $("#an-legend").style.display = "none";
  renderTable(); renderSelection(); renderResults(); fit();
}
function invalidate() {
  record();
  if (live && R) { renderTable(); refresh(); scheduleLive(); return; }   // keep old results on screen while re-solving
  if (R) { R = null; D = null; probe = null; $("#an-combo").innerHTML = ""; renderResults(); }
  renderTable(); refresh();
  scheduleLive();
}

function setShow(v) {
  show = v; probe = null;
  $$("#an-show button").forEach((x) => x.classList.toggle("on", x.dataset.s === v));
  $("#an-legend").style.display = v === "util" && R ? "block" : "none";
  $("#an-vb-deflrow").style.display = v === "defl" ? "" : "none";
  if (v !== "defl" && anim.on) { anim.on = false; $("#an-vb-anim").classList.remove("on"); }
  refresh();
}

function setTool(t) { tool = t; pendingNode = null; $$("#an-tools button").forEach((b) => b.classList.toggle("on", b.dataset.tool === t)); pz.panEnabled = true; renderSelection(); refresh(); }
async function setView(v, silent) {
  view = v; $$("#an-viewmode button").forEach((b) => b.classList.toggle("on", b.dataset.v === v));
  $("#an-canvas").style.display = v === "2d" ? "block" : "none";
  $("#three-host").style.display = v === "3d" ? "block" : "none";
  if (v === "3d") { await ensureThree(); }
  refresh(); if (!silent) fit();
}

// ------------------------------------------------------------------ geometry helpers
const nodeById = (id) => M.nodes.find((n) => String(n.id) === String(id));
const memberById = (id) => M.members.find((m) => String(m.id) === String(id));
function proj(n) {
  if (!M || M.dim !== 3) return [n.x, n.y];
  const b = -35 * Math.PI / 180, a = 30 * Math.PI / 180;
  const X = n.x * Math.cos(b) - (n.z || 0) * Math.sin(b), Z = n.x * Math.sin(b) + (n.z || 0) * Math.cos(b);
  return [X, n.y * Math.cos(a) + Z * Math.sin(a) * 0.5];
}
function projXYZ(x, y, z) { return proj({ x, y, z }); }
function extents() {
  if (!M || !M.nodes.length) return [-2, -2, 12, 8];
  const p = M.nodes.map(proj);
  const xs = p.map((q) => q[0]), ys = p.map((q) => q[1]);
  return [Math.min(...xs) - 1, Math.min(...ys) - 1, Math.max(...xs) + 1, Math.max(...ys) + 1];
}
function fit() { if (view === "2d") pz.fit(extents(), R && show !== "model" ? 120 : 50); else if (three) three.fit(); }
function snap(x, y) { const g = Number($("#an-snap").value); return g ? [Math.round(x / g) * g, Math.round(y / g) * g] : [x, y]; }
function nextId(list, prefix) { let k = list.length + 1; const ids = new Set(list.map((x) => String(x.id))); while (ids.has(prefix + k) || ids.has(String(k))) k++; return prefix ? prefix + k : k; }
function memberLen(m) { const a = nodeById(m.i), b = nodeById(m.j); return Math.hypot(b.x - a.x, b.y - a.y, (b.z || 0) - (a.z || 0)); }
function supportOf(id) { return M.supports.find((s) => String(s.node) === String(id)); }
function secLabel(sid) { const s = M.sections.find((x) => String(x.id) === String(sid)); if (!s) return sid; return s.type === "steel" ? s.name : `${s.type.toUpperCase()} ${s.b}×${s.h}${s.grade ? " " + s.grade : ""}`; }
function designOf(id) { return D ? D.members.find((x) => x.id === String(id)) : null; }

// picking in projected 2D
function pick(wx, wy) {
  const tol = 8 / pz.s;
  let best = null, bd = tol;
  for (const n of M.nodes) { const [x, y] = proj(n); const d = Math.hypot(x - wx, y - wy); if (d < bd) { bd = d; best = { type: "node", id: n.id }; } }
  if (best) return best;
  bd = tol;
  for (const m of M.members) {
    const a = proj(nodeById(m.i)), b = proj(nodeById(m.j));
    const dx = b[0] - a[0], dy = b[1] - a[1], L2 = dx * dx + dy * dy || 1;
    const t = Math.max(0, Math.min(1, ((wx - a[0]) * dx + (wy - a[1]) * dy) / L2));
    const d = Math.hypot(wx - a[0] - t * dx, wy - a[1] - t * dy);
    if (d < bd) { bd = d; best = { type: "member", id: m.id, t }; }
  }
  return best;
}

// ------------------------------------------------------------------ interaction
function onDown2d([wx, wy], e, down) {
  if (!M || tool !== "select" || M.dim === 3) return;
  const p = pick(wx, wy);
  if (p && p.type === "node") {
    const n = nodeById(p.id);
    sel = p; renderSelection();
    down.drag = ([x, y]) => { const s = snap(x, y); n.x = +s[0].toFixed(4); n.y = +s[1].toFixed(4); if (R) { R = null; D = null; renderResults(); } pz.redraw(); };
    down.dragEnd = () => { record(); renderTable(); renderSelection(); };
  }
}

function memberLength(m) {
  const a = nodeById(m.i), b = nodeById(m.j);
  return Math.hypot((b.x || 0) - (a.x || 0), (b.y || 0) - (a.y || 0), (b.z || 0) - (a.z || 0));
}

// add the current load-tool load at a picked node / member (t = 0…1 along the member, where clicked)
function addLoadAt(p) {
  const dirv = { X: [1, 0, 0], Y: [0, 1, 0], Z: [0, 0, 1] }[loadTool.dir].map((c) => c * loadTool.value);
  if (p.type === "node") {
    M.node_loads.push({ node: p.id, case: loadTool.case, F: [...dirv, 0, 0, 0] });
    invalidate(); toast(`Added ${loadTool.case} point load ${loadTool.value} kN at node ${p.id}`); return;
  }
  if (loadTool.kind === "udl") {
    M.member_loads.push({ member: p.id, case: loadTool.case, w: dirv, kind: "udl" });
    invalidate(); toast(`Added ${loadTool.case} UDL ${loadTool.value} kN/m on member ${p.id}`); return;
  }
  const m = memberById(p.id), L = memberLength(m);
  let a = loadTool.where === "mid" ? L / 2 : loadTool.where === "at" ? Math.min(Math.max(+loadTool.at || 0, 0), L) : (p.t ?? 0.5) * L;
  a = Math.round(a / 0.05) * 0.05;
  M.member_loads.push({ member: p.id, case: loadTool.case, P: dirv, kind: "point", a: +a.toFixed(3), relative: false });
  invalidate(); toast(`Added ${loadTool.case} point load ${loadTool.value} kN on member ${p.id}, ${fmt(a, 2)} m from node ${m.i}`);
}

function onClick2d([wx, wy], e) {
  if (R && tool === "select" && show !== "util" && show !== "model") {     // tap/click on results: read values there
    const pr = probeAt(wx, wy);
    if (pr) { const r = $("#an-canvas").getBoundingClientRect(); probe = { ...pr, sx: e.clientX - r.left, sy: e.clientY - r.top }; pz.redraw(); return; }
  }
  if (!M) { toast("Generate a template or start a blank model first."); return; }
  const p = pick(wx, wy);
  const [sx, sy] = snap(wx, wy);
  if (tool === "select") { sel = p; pendingNode = null; renderSelection(); histButtons(); refresh(); return; }
  if (tool === "node") {
    if (M.dim === 3) { toast("In 3D add nodes in the Nodes table (left)."); return; }
    if (p && p.type === "node") return;
    M.nodes.push({ id: nextId(M.nodes, ""), x: +sx.toFixed(4), y: +sy.toFixed(4), z: 0 }); invalidate(); return;
  }
  if (tool === "member") {
    let nid = p && p.type === "node" ? p.id : null;
    if (!nid) {
      if (M.dim === 3) { toast("Pick existing nodes in 3D."); return; }
      nid = nextId(M.nodes, ""); M.nodes.push({ id: nid, x: +sx.toFixed(4), y: +sy.toFixed(4), z: 0 });
    }
    if (!pendingNode) { pendingNode = nid; refresh(); return; }
    if (String(pendingNode) !== String(nid)) {
      const a = nodeById(pendingNode), b = nodeById(nid);
      const vertical = Math.abs(b.y - a.y) > 0.9 * Math.hypot(b.x - a.x, b.y - a.y, (b.z || 0) - (a.z || 0));
      const secId = (M.sections.find((s) => vertical ? /COL|^C/i.test(s.id) : !/COL|^C/i.test(s.id)) || M.sections[0] || {}).id;
      M.members.push({ id: nextId(M.members, "M"), i: pendingNode, j: nid, section: secId });
    }
    pendingNode = nid; invalidate(); return;
  }
  if (!p) return;
  if (tool === "support" && p.type === "node") {
    const order = [null, "fixed", "pinned", "roller"];
    const s = supportOf(p.id), cur = s ? s.fix : null;
    const nxt = order[(order.indexOf(typeof cur === "string" ? cur : cur ? "fixed" : null) + 1) % order.length];
    M.supports = M.supports.filter((x) => String(x.node) !== String(p.id));
    if (nxt) M.supports.push({ node: p.id, fix: nxt });
    invalidate(); toast(nxt ? `Node ${p.id}: ${nxt} support` : `Node ${p.id}: support removed`); return;
  }
  if (tool === "load") {
    if (!p) return;
    addLoadAt(p);
    return;
  }
  if (tool === "delete") deleteItem(p);
}

// ------------------------------------------------------------------ 2D drawing
function refresh() { if (view === "2d") pz.redraw(); else if (three) three.update(); }

function drawGrid(ctx, pz) {
  ctx.fillStyle = "#fbfcfe"; ctx.fillRect(0, 0, pz.w, pz.h);
  let g = Number($("#an-snap").value) || 1;
  while (g * pz.s < 12) g *= 2;
  const [x0, y1] = pz.toWorld(0, 0), [x1, y0] = pz.toWorld(pz.w, pz.h);
  ctx.lineWidth = 1;
  for (let x = Math.floor(x0 / g) * g; x <= x1; x += g) { const [sx] = pz.toScreen(x, 0); ctx.strokeStyle = Math.abs(x) < 1e-9 ? "#c5cee0" : "#eef1f6"; ctx.beginPath(); ctx.moveTo(sx, 0); ctx.lineTo(sx, pz.h); ctx.stroke(); }
  for (let y = Math.floor(y0 / g) * g; y <= y1; y += g) { const [, sy] = pz.toScreen(0, y); ctx.strokeStyle = Math.abs(y) < 1e-9 ? "#c5cee0" : "#eef1f6"; ctx.beginPath(); ctx.moveTo(0, sy); ctx.lineTo(pz.w, sy); ctx.stroke(); }
}

const F = (px, bold) => `${bold ? "bold " : ""}${Math.round(px * fontK)}px Segoe UI, Arial`;
function resMember(id) {
  if (!R) return null;
  if (envMode && envSide && R.env) { const e = R.env[String(id)]; return e ? e[envSide] : null; }
  return R.combos[combo].members.find((m) => m.id === String(id));
}

// envelope: for each member and station the max and min over every ULS combination
function buildEnvelope() {
  R.env = {};
  const uls = R.combos.filter((c) => !c.sls);
  if (!uls.length) return;
  for (const m0 of uls[0].members) {
    const mk = (fn) => {
      const o = { id: m0.id, x: m0.x, defl: m0.defl };
      for (const q of ["Mmaj", "Vy", "N"]) o[q] = m0[q].map((_, k) => fn(...uls.map((c) => (c.members.find((m) => m.id === m0.id) || m0)[q][k])));
      return o;
    };
    R.env[m0.id] = { max: mk(Math.max), min: mk(Math.min) };
  }
}
function resInfo(id) { return R ? R.members_info.find((m) => m.id === String(id)) : null; }

function diagramPath(m, q, scale) {
  const info = resInfo(m.id), rm = resMember(m.id);
  if (!info || !rm) return null;
  const a = nodeById(m.i), Rx = info.axes;
  const pts = [];
  rm.x.forEach((x, k) => {
    const base = [a.x + Rx[0][0] * x, a.y + Rx[0][1] * x, (a.z || 0) + Rx[0][2] * x];
    let p3;
    if (q === "defl") {
      const u = rm.defl.u[k] / 1000, v = rm.defl.v[k] / 1000, w = rm.defl.w[k] / 1000;
      p3 = base.map((c, t) => c + (Rx[0][t] * u + Rx[1][t] * v + Rx[2][t] * w) * scale);
    } else {
      const val = rm[q][k] * (q === "Mmaj" ? -1 : 1);
      p3 = base.map((c, t) => c + Rx[1][t] * val * scale);
    }
    pts.push({ p: projXYZ(...p3), base: projXYZ(...base), val: q === "defl" ? null : rm[q][k] });
  });
  return pts;
}

function draw2d(ctx, pz) {
  if (gridOn) drawGrid(ctx, pz); else { ctx.fillStyle = "#fbfcfe"; ctx.fillRect(0, 0, pz.w, pz.h); }
  if (!M) {
    ctx.fillStyle = "#9aa6bb"; ctx.font = F(15); ctx.textAlign = "center";
    ctx.fillText("Generate a template, import a DXF, or start a blank model", pz.w / 2, pz.h / 2); return;
  }
  const S = (n) => pz.toScreen(...proj(n));
  const span = Math.max(extents()[2] - extents()[0], extents()[3] - extents()[1]);
  // diagrams
  const qmap = { M: "Mmaj", V: "Vy", N: "N", defl: "defl" };
  if (R && qmap[show]) {
    const q = qmap[show];
    let vmax = 1e-9;
    const envOn = envMode && q !== "defl" && R.env;
    if (q === "defl") R.combos[combo].members.forEach((m) => ["u", "v", "w"].forEach((k) => m.defl[k].forEach((v) => (vmax = Math.max(vmax, Math.abs(v))))));
    else if (envOn) Object.values(R.env).forEach((e) => ["max", "min"].forEach((sd) => e[sd][q].forEach((v) => (vmax = Math.max(vmax, Math.abs(v))))));
    else R.combos[combo].members.forEach((m) => m[q].forEach((v) => (vmax = Math.max(vmax, Math.abs(v)))));
    let scale = q === "defl" ? 0.06 * span / (vmax / 1000) * deflK : 0.1 * span / vmax;
    if (q === "defl" && anim.on) scale *= Math.sin((performance.now() - anim.t0) / 420);
    const col = { Mmaj: "#c62828", Vy: "#1565c0", N: "#6a1b9a", defl: "#2e7d32" }[q];
    R._scale = scale; R._q = q;
    const placed = [];          // labels already drawn – equal values at a shared joint are written once
    for (const side of envOn ? ["max", "min"] : [null]) {
    envSide = side;
    for (const m of M.members) {
      const pts = diagramPath(m, q, scale); if (!pts) continue;
      ctx.strokeStyle = col; ctx.lineWidth = 1.4;
      ctx.beginPath();
      if (q !== "defl") {
        const a = pz.toScreen(...pts[0].base); ctx.moveTo(...a);
        pts.forEach((o) => ctx.lineTo(...pz.toScreen(...o.p)));
        ctx.lineTo(...pz.toScreen(...pts[pts.length - 1].base)); ctx.closePath();
        ctx.fillStyle = col + "22"; ctx.fill(); ctx.stroke();
        // label the peak positive and the peak negative value on every member
        let kp = -1, kn = -1;
        pts.forEach((o, k) => { if (o.val > 0 && (kp < 0 || o.val > pts[kp].val)) kp = k; if (o.val < 0 && (kn < 0 || o.val < pts[kn].val)) kn = k; });
        for (const k of [kp, kn]) {
          if (k < 0 || Math.abs(pts[k].val) < 0.03 * vmax) continue;
          const [x, y] = pz.toScreen(...pts[k].p), [bx0, by0] = pz.toScreen(...pts[k].base);
          if (placed.some((q) => Math.hypot(q[0] - x, q[1] - y) < 34 && Math.abs(q[2] - pts[k].val) <= 0.01 * Math.abs(pts[k].val) + 0.05)) continue;
          placed.push([x, y, pts[k].val]);
          const off = y >= by0 ? 14 : -5;
          ctx.fillStyle = col; ctx.font = F(11, true); ctx.textAlign = "center"; ctx.fillText(fmt(pts[k].val, 1), x, y + off);
        }
      } else {
        pts.forEach((o, k) => { const s = pz.toScreen(...o.p); k ? ctx.lineTo(...s) : ctx.moveTo(...s); }); ctx.setLineDash([]); ctx.stroke();
      }
    }
    }
    envSide = null;
  }
  // members
  for (const m of M.members) {
    const a = nodeById(m.i), b = nodeById(m.j); if (!a || !b) continue;
    const [ax, ay] = S(a), [bx, by] = S(b);
    const d = designOf(m.id);
    let col = m.truss ? "#5b6b8c" : "#33405a";
    if (show === "util" && d) col = utilColor(d.util);
    const isSel = sel && sel.type === "member" && String(sel.id) === String(m.id);
    ctx.strokeStyle = isSel ? "#f2a541" : col;
    ctx.lineWidth = isSel ? 5 : show === "util" && d ? 4 : (m.truss ? 2 : 3);
    ctx.globalAlpha = show !== "model" && show !== "util" && R ? 0.45 : 1;
    ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke(); ctx.globalAlpha = 1;
    // releases
    const drawHinge = (x, y) => { ctx.fillStyle = "#fff"; ctx.strokeStyle = "#33405a"; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.arc(x, y, 4, 0, 7); ctx.fill(); ctx.stroke(); };
    const L = Math.hypot(bx - ax, by - ay) || 1, ux = (bx - ax) / L, uy = (by - ay) / L;
    if (m.release_start || m.truss) drawHinge(ax + ux * 9, ay + uy * 9);
    if (m.release_end || m.truss) drawHinge(bx - ux * 9, by - uy * 9);
    if (show === "util" && d && pz.s > 18) { ctx.fillStyle = col; ctx.font = F(11, true); ctx.textAlign = "center"; ctx.fillText(d.util.toFixed(2), (ax + bx) / 2 - uy * 10, (ay + by) / 2 + ux * 10); }
    else if (show === "model" && labels) { ctx.fillStyle = "#7a869a"; ctx.font = F(10); ctx.textAlign = "center"; ctx.fillText(`${m.id} · ${secLabel(m.section)}`, (ax + bx) / 2 - uy * 10, (ay + by) / 2 + ux * 10 + 3); }
  }
  // loads (model view)
  if (show === "model") {
    for (const l of M.member_loads) {
      const m = memberById(l.member); if (!m) continue;
      const a = nodeById(m.i), b = nodeById(m.j);
      const w = l.w || l.P || [0, 0, 0];
      const mag = Math.hypot(...w); if (!mag) continue;
      const dir = projXYZ(w[0] / mag, w[1] / mag, w[2] / mag), d0 = projXYZ(0, 0, 0);
      let dx = dir[0] - d0[0], dy = dir[1] - d0[1]; const dl = Math.hypot(dx, dy) || 1; dx /= dl; dy /= dl;
      const col = { G: "#455a64", Q: "#1565c0", W: "#2e7d32" }[l.case] || "#6a1b9a";
      ctx.strokeStyle = col; ctx.fillStyle = col; ctx.lineWidth = 1;
      if (l.kind === "point") {     // single arrow at its position along the member
        const L = memberLength(m) || 1;
        const t = l.relative === false || (l.a ?? 0.5) > 1 ? (l.a ?? L / 2) / L : (l.a ?? 0.5);
        const [ax, ay] = S(a), [bx, by] = S(b);
        const x = ax + (bx - ax) * t, y = ay + (by - ay) * t;
        ctx.lineWidth = 2;
        ctx.beginPath(); ctx.moveTo(x - dx * 44, y + dy * 44); ctx.lineTo(x - dx * 7, y + dy * 7); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x - dx * 10 - dy * 4.5, y + dy * 10 - dx * 4.5); ctx.lineTo(x - dx * 10 + dy * 4.5, y + dy * 10 + dx * 4.5); ctx.fill();
        ctx.font = F(10, true); ctx.textAlign = "center";
        ctx.fillText(`${l.case} ${fmt(mag, 1)} kN @ ${fmt(t * L, 2)} m`, x - dx * 52, y + dy * 52);
        continue;
      }
      const off = { G: 22, Q: 34, W: 26 }[l.case] || 28;
      const n = 6;
      const [ax, ay] = S(a), [bx, by] = S(b);
      const tail = (x, y) => [x - dx * off, y + dy * off];
      ctx.beginPath(); ctx.moveTo(...tail(ax, ay)); ctx.lineTo(...tail(bx, by)); ctx.stroke();
      for (let k = 0; k <= n; k++) {
        const x = ax + (bx - ax) * k / n, y = ay + (by - ay) * k / n, [tx, ty] = tail(x, y);
        ctx.beginPath(); ctx.moveTo(tx, ty); ctx.lineTo(x, y); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x - dx * 6 - dy * 3, y + dy * 6 - dx * 3); ctx.lineTo(x - dx * 6 + dy * 3, y + dy * 6 + dx * 3); ctx.fill();
      }
      if (pz.s > 15) { const [tx, ty] = tail((ax + bx) / 2, (ay + by) / 2); ctx.font = F(10); ctx.textAlign = "center"; ctx.fillText(`${l.case} ${fmt(mag, 1)}`, tx, ty - 3); }
    }
    for (const l of M.node_loads) {
      const n = nodeById(l.node); if (!n) continue;
      const F = l.F.slice(0, 3), mag = Math.hypot(...F); if (!mag) continue;
      const dir = projXYZ(F[0] / mag, F[1] / mag, F[2] / mag), d0 = projXYZ(0, 0, 0);
      let dx = dir[0] - d0[0], dy = dir[1] - d0[1]; const dl = Math.hypot(dx, dy) || 1; dx /= dl; dy /= dl;
      const [x, y] = S(n), col = { G: "#455a64", Q: "#1565c0", W: "#2e7d32" }[l.case] || "#6a1b9a";
      ctx.strokeStyle = col; ctx.fillStyle = col; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(x - dx * 40, y + dy * 40); ctx.lineTo(x - dx * 6, y + dy * 6); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x - dx * 9 - dy * 4, y + dy * 9 - dx * 4); ctx.lineTo(x - dx * 9 + dy * 4, y + dy * 9 + dx * 4); ctx.fill();
      ctx.font = F(10); ctx.textAlign = "center"; ctx.fillText(`${l.case} ${fmt(mag, 1)} kN`, x - dx * 46, y + dy * 46);
    }
  }
  // supports
  for (const s of M.supports) {
    const n = nodeById(s.node); if (!n) continue;
    const [x, y] = S(n), kind = typeof s.fix === "string" ? s.fix : (s.fix || []).slice(3).some(Boolean) ? "fixed" : "pinned";
    ctx.fillStyle = "#1b3a6b"; ctx.strokeStyle = "#1b3a6b"; ctx.lineWidth = 1.5;
    if (kind === "fixed") { ctx.fillRect(x - 12, y + 2, 24, 5); for (let k = -12; k < 12; k += 5) { ctx.beginPath(); ctx.moveTo(x + k, y + 7); ctx.lineTo(x + k - 4, y + 12); ctx.stroke(); } }
    else { ctx.beginPath(); ctx.moveTo(x, y + 2); ctx.lineTo(x - 9, y + 15); ctx.lineTo(x + 9, y + 15); ctx.closePath(); ctx.fill(); if (kind.startsWith("roller")) { ctx.beginPath(); ctx.moveTo(x - 11, y + 19); ctx.lineTo(x + 11, y + 19); ctx.stroke(); } }
  }
  // nodes
  for (const n of M.nodes) {
    const [x, y] = S(n);
    const isSel = sel && sel.type === "node" && String(sel.id) === String(n.id);
    const isPend = pendingNode && String(pendingNode) === String(n.id);
    ctx.fillStyle = isSel || isPend ? "#f2a541" : "#fff"; ctx.strokeStyle = "#1b3a6b"; ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.arc(x, y, isSel || isPend ? 5.5 : 3.8, 0, 7); ctx.fill(); ctx.stroke();
    if (labels && (show === "model" || pz.s > 30)) { ctx.fillStyle = "#1b3a6b"; ctx.font = F(10); ctx.textAlign = "left"; ctx.fillText(n.id, x + 6, y - 6); }
  }
  // reactions
  if (R && show !== "model") drawReactions(ctx, S);
  if (probe && R) drawProbe(ctx, pz);
}

// ------------------------------------------------------------------ tables
// reactions drawn as arrows with their values (kN, kN·m), like a hand calculation
function drawReactions(ctx, S) {
  const reacts = R.combos[combo].reactions || [];
  ctx.save();
  for (const r of reacts) {
    const n = nodeById(r.node); if (!n) continue;
    const [x, y] = S(n);
    const Fx = r.R[0] || 0, Fy = r.R[1] || 0, Mz = (r.R[5] ?? 0) || 0;
    ctx.strokeStyle = "#0b7a3e"; ctx.fillStyle = "#0b7a3e"; ctx.lineWidth = 2;
    if (Math.abs(Fy) > 0.05) {             // vertical: arrow pointing in the reaction's direction, below the support
      const up = Fy > 0, y0 = y + 26, y1 = y + 60;
      ctx.beginPath(); ctx.moveTo(x, up ? y1 : y0); ctx.lineTo(x, up ? y0 + 2 : y1 - 2); ctx.stroke();
      const ty = up ? y0 : y1, d = up ? 1 : -1;
      ctx.beginPath(); ctx.moveTo(x, ty); ctx.lineTo(x - 5, ty + 9 * d); ctx.lineTo(x + 5, ty + 9 * d); ctx.fill();
      ctx.font = F(11, true); ctx.textAlign = "center"; ctx.fillText(`${fmt(Math.abs(Fy), 1)} kN`, x, y1 + 13);
    }
    if (Math.abs(Fx) > 0.05) {
      const right = Fx > 0, x0 = x - 58, x1 = x - 22;
      ctx.beginPath(); ctx.moveTo(right ? x0 : x1, y + 20); ctx.lineTo(right ? x1 - 2 : x0 + 2, y + 20); ctx.stroke();
      const tx = right ? x1 : x0, d = right ? -1 : 1;
      ctx.beginPath(); ctx.moveTo(tx, y + 20); ctx.lineTo(tx + 9 * d, y + 15); ctx.lineTo(tx + 9 * d, y + 25); ctx.fill();
      ctx.font = F(11, true); ctx.textAlign = "right"; ctx.fillText(`${fmt(Math.abs(Fx), 1)} kN`, x0 - 4, y + 24);
    }
    if (Math.abs(Mz) > 0.05) {
      ctx.beginPath(); ctx.arc(x, y, 17, Math.PI * 0.15, Math.PI * 1.35); ctx.stroke();
      ctx.font = F(11, true); ctx.textAlign = "left"; ctx.fillText(`${fmt(Math.abs(Mz), 1)} kN·m`, x + 20, y - 12);
    }
  }
  ctx.restore();
}

// value of a result array at distance xp along the member (linear between stations)
function interp(xs, ys, xp) {
  if (!xs || !ys) return null;
  for (let k = 0; k < xs.length - 1; k++) if (xp >= xs[k] - 1e-9 && xp <= xs[k + 1] + 1e-9) {
    const d = xs[k + 1] - xs[k]; if (d < 1e-9) return ys[k + 1];
    return ys[k] + (ys[k + 1] - ys[k]) * (xp - xs[k]) / d;
  }
  return ys[xp <= xs[0] ? 0 : ys.length - 1];
}

function probeAt(wx, wy) {
  if (!R || !M) return null;
  const [sx, sy] = pz.toScreen(wx, wy);
  let best = null;
  for (const m of M.members) {
    const a = nodeById(m.i), b = nodeById(m.j); if (!a || !b) continue;
    const [ax, ay] = pz.toScreen(...proj(a)), [bx, by] = pz.toScreen(...proj(b));
    const L2 = (bx - ax) ** 2 + (by - ay) ** 2 || 1;
    const t = Math.max(0, Math.min(1, ((sx - ax) * (bx - ax) + (sy - ay) * (by - ay)) / L2));
    const d = Math.hypot(sx - (ax + t * (bx - ax)), sy - (ay + t * (by - ay)));
    if (d < 26 && (!best || d < best.d)) best = { mid: m.id, t, d };
  }
  return best;
}

function probeValues(pr) {
  const m = memberById(pr.mid), L = memberLen(m), xp = pr.t * L;
  const rm = R.combos[combo].members.find((q) => q.id === String(pr.mid));
  if (!rm) return null;
  const dv = ["u", "v", "w"].map((k) => interp(rm.x, rm.defl[k], xp) || 0);
  const out = { m, L, xp, M: interp(rm.x, rm.Mmaj, xp), V: interp(rm.x, rm.Vy, xp), N: interp(rm.x, rm.N, xp), d: Math.hypot(dv[1], dv[2]) };
  if (envMode && R.env && R.env[String(pr.mid)]) {
    const e = R.env[String(pr.mid)];
    out.envM = [interp(e.max.x, e.max.Mmaj, xp), interp(e.min.x, e.min.Mmaj, xp)];
    out.envV = [interp(e.max.x, e.max.Vy, xp), interp(e.min.x, e.min.Vy, xp)];
  }
  return out;
}

function drawProbe(ctx, pz) {
  const v = probeValues(probe); if (!v) return;
  const a = nodeById(v.m.i), b = nodeById(v.m.j);
  const [ax, ay] = pz.toScreen(...proj(a)), [bx, by] = pz.toScreen(...proj(b));
  const px = ax + (bx - ax) * probe.t, py = ay + (by - ay) * probe.t;
  // cursor line across the member and a dot on the diagram
  const L = Math.hypot(bx - ax, by - ay) || 1, nx = -(by - ay) / L, ny = (bx - ax) / L;
  ctx.save();
  ctx.strokeStyle = "#f2a541"; ctx.lineWidth = 1.5; ctx.setLineDash([4, 3]);
  ctx.beginPath(); ctx.moveTo(px - nx * 70, py - ny * 70); ctx.lineTo(px + nx * 70, py + ny * 70); ctx.stroke(); ctx.setLineDash([]);
  const q = { M: "Mmaj", V: "Vy", N: "N" }[show];
  if (q && R._scale) {
    const info = resInfo(v.m.id), Rx = info.axes, val = (q === "Mmaj" ? -v.M : q === "Vy" ? v.V : v.N);
    const base = [a.x + Rx[0][0] * v.xp, a.y + Rx[0][1] * v.xp, (a.z || 0) + Rx[0][2] * v.xp];
    const p3 = base.map((c, t) => c + Rx[1][t] * val * R._scale);
    const [dx, dy] = pz.toScreen(...projXYZ(...p3));
    ctx.fillStyle = "#f2a541"; ctx.beginPath(); ctx.arc(dx, dy, 5, 0, 7); ctx.fill();
  }
  ctx.fillStyle = "#f2a541"; ctx.beginPath(); ctx.arc(px, py, 4, 0, 7); ctx.fill();
  // read-out box
  const rows = [`Member ${v.m.id} · x = ${fmt(v.xp, 2)} of ${fmt(v.L, 2)} m`,
    envMode && v.envM ? `M = ${fmt(v.envM[0], 1)} / ${fmt(v.envM[1], 1)} kN·m (max/min)` : `M = ${fmt(v.M, 1)} kN·m`,
    envMode && v.envV ? `V = ${fmt(v.envV[0], 1)} / ${fmt(v.envV[1], 1)} kN` : `V = ${fmt(v.V, 1)} kN`,
    `N = ${fmt(v.N, 1)} kN ${v.N > 0.05 ? "(tension)" : v.N < -0.05 ? "(compression)" : ""}`,
    `δ = ${fmt(v.d, 2)} mm`];
  ctx.font = F(12); const w = Math.max(...rows.map((r) => ctx.measureText(r).width)) + 18, h = rows.length * 17 + 10;
  let bxp = (probe.sx ?? px) + 16, byp = (probe.sy ?? py) - h - 12;
  if (bxp + w > pz.w - 6) bxp = (probe.sx ?? px) - w - 16;
  if (byp < 6) byp = (probe.sy ?? py) + 16;
  ctx.fillStyle = "rgba(19,40,75,.93)"; ctx.beginPath(); ctx.roundRect ? ctx.roundRect(bxp, byp, w, h, 7) : ctx.rect(bxp, byp, w, h); ctx.fill();
  ctx.fillStyle = "#fff"; ctx.textAlign = "left";
  rows.forEach((r, k) => { ctx.font = k ? F(12) : F(12, true); ctx.fillText(r, bxp + 9, byp + 19 + k * 17); });
  ctx.restore();
}

function animLoop() {
  if (!anim.on) return;
  if (show === "defl" && view === "2d") pz.redraw();
  requestAnimationFrame(animLoop);
}

function scheduleLive() {
  if (!live || !M || !M.members.length || !M.supports.length) return;
  clearTimeout(liveTimer);
  liveTimer = setTimeout(() => run(true), 650);
}

function renderTable() {
  const host = $("#an-tablehost");
  const t = ($("#an-tabletabs .on") || {}).dataset?.t || "nodes";
  if (!M) { host.innerHTML = '<div class="muted small" style="padding:10px">No model</div>'; return; }
  let html = "";
  const inp = (v, attrs, w = 54, type = "number") => `<input type="${type}" ${attrs} value="${esc(v)}" style="width:${w}px">`;
  if (t === "nodes") {
    html = `<table class="grid"><thead><tr><th>ID</th><th>x</th><th>y</th>${M.dim === 3 ? "<th>z</th>" : ""}<th>Support</th></tr></thead><tbody>` +
      M.nodes.map((n, i) => `<tr><td>${esc(n.id)}</td><td>${inp(n.x, `data-n="${i}" data-k="x" step="0.1"`)}</td><td>${inp(n.y, `data-n="${i}" data-k="y" step="0.1"`)}</td>${M.dim === 3 ? `<td>${inp(n.z || 0, `data-n="${i}" data-k="z" step="0.1"`)}</td>` : ""}
      <td><select data-sup="${esc(n.id)}">${["", "fixed", "pinned", "roller"].map((s) => `<option ${((supportOf(n.id) || {}).fix || "") === s ? "selected" : ""} value="${s}">${s || "–"}</option>`).join("")}</select></td></tr>`).join("") + "</tbody></table>";
  } else if (t === "members") {
    html = `<table class="grid"><thead><tr><th>ID</th><th>i</th><th>j</th><th>Section</th><th title="pin-ended truss member">T</th><th title="moment release at start">Rs</th><th title="moment release at end">Re</th></tr></thead><tbody>` +
      M.members.map((m, k) => `<tr><td>${esc(m.id)}</td><td>${inp(m.i, `data-m="${k}" data-k="i"`, 36, "text")}</td><td>${inp(m.j, `data-m="${k}" data-k="j"`, 36, "text")}</td>
      <td><select data-m="${k}" data-k="section">${M.sections.map((s) => `<option value="${esc(s.id)}" ${String(s.id) === String(m.section) ? "selected" : ""}>${esc(s.id)}</option>`).join("")}</select></td>
      <td><input type="checkbox" data-m="${k}" data-k="truss" ${m.truss ? "checked" : ""}></td><td><input type="checkbox" data-m="${k}" data-k="release_start" ${m.release_start ? "checked" : ""}></td><td><input type="checkbox" data-m="${k}" data-k="release_end" ${m.release_end ? "checked" : ""}></td></tr>`).join("") + "</tbody></table>";
  } else if (t === "sections") {
    html = `<table class="grid"><thead><tr><th>ID</th><th>Type</th><th>Section / size</th></tr></thead><tbody>` +
      M.sections.map((s, k) => `<tr><td>${inp(s.id, `data-s="${k}" data-k="id"`, 46, "text")}</td><td><select data-s="${k}" data-k="type">${["steel", "rc", "timber"].map((x) => `<option ${x === s.type ? "selected" : ""}>${x}</option>`).join("")}</select></td>
      <td>${s.type === "steel" ? steelSelect(s.name, `data-s="${k}" data-k="name"`) : `${inp(s.b || 300, `data-s="${k}" data-k="b"`, 46)}×${inp(s.h || 500, `data-s="${k}" data-k="h"`, 46)}${s.type === "timber" ? `<select data-s="${k}" data-k="grade">${state.meta.timber_grades.map((g) => `<option ${g === s.grade ? "selected" : ""}>${g}</option>`).join("")}</select>` : ""}`}</td></tr>`).join("") + "</tbody></table>";
  } else {
    html = `<table class="grid"><thead><tr><th>On</th><th>Case</th><th>Fx/wx</th><th>Fy/wy</th><th>Fz/wz</th><th>at (m)</th><th></th></tr></thead><tbody>` +
      M.member_loads.map((l, k) => { const w = l.w || l.P || [0, 0, 0]; const pt = l.kind === "point";
        const m = memberById(l.member), L = m ? memberLength(m) : 0;
        const a = pt ? (l.relative === false || (l.a ?? 0.5) > 1 ? (l.a ?? L / 2) : (l.a ?? 0.5) * L) : null;
        return `<tr><td title="${pt ? "Point load (kN)" : "UDL (kN/m)"}">M ${esc(l.member)} <span class="small muted">${pt ? "P" : "UDL"}</span></td><td><select data-ml="${k}" data-k="case">${["G", "Q", "W"].map((c) => `<option ${c === l.case ? "selected" : ""}>${c}</option>`).join("")}</select></td>${[0, 1, 2].map((c) => `<td>${inp(w[c], `data-ml="${k}" data-c="${c}"`, 50)}</td>`).join("")}<td>${pt ? inp(+a.toFixed(3), `data-mla="${k}" step="0.05"`, 52) : '<span class="muted small">full</span>'}</td><td><button class="btn small" data-delml="${k}">✕</button></td></tr>`; }).join("") +
      M.node_loads.map((l, k) => `<tr><td>N ${esc(l.node)} <span class="small muted">P</span></td><td><select data-nl="${k}" data-k="case">${["G", "Q", "W"].map((c) => `<option ${c === l.case ? "selected" : ""}>${c}</option>`).join("")}</select></td>${[0, 1, 2].map((c) => `<td>${inp(l.F[c], `data-nl="${k}" data-c="${c}"`, 50)}</td>`).join("")}<td><span class="muted small">node</span></td><td><button class="btn small" data-delnl="${k}">✕</button></td></tr>`).join("") +
      "</tbody></table><div class='small muted' style='padding:6px'>UDLs in kN/m and point loads in kN (global axes, Y up, − = down). <b>at</b> = distance of a point load from the member's start node (m). Use the ⇩ Load tool to add by clicking.</div>";
  }
  if (t === "combos") {
    const own = Array.isArray(M.combos) && M.combos.length;
    const list = own ? M.combos : (state.meta?.combos?.[state.code] || []);
    html = `<div class="small muted" style="padding:6px">${own ? "Your own load combinations." : `Using the ${state.code === "BS" ? "BS 5950 / BS 8110" : "Eurocode (UK NA)"} combinations – edit any value to make your own.`}</div>
      <table class="grid"><thead><tr><th>Name</th><th>G</th><th>Q</th><th>W</th><th title="serviceability (deflection) combination">SLS</th><th></th></tr></thead><tbody>` +
      list.map((c, k) => `<tr><td>${inp(c.name, `data-cb="${k}" data-k="name"`, 120, "text")}</td>${["G", "Q", "W"].map((f) => `<td>${inp(c[f] ?? 0, `data-cb="${k}" data-k="${f}" step="0.05"`, 46)}</td>`).join("")}
        <td><input type="checkbox" data-cb="${k}" data-k="sls" ${c.sls ? "checked" : ""}></td><td>${own ? `<button class="btn small" data-delcb="${k}">✕</button>` : ""}</td></tr>`).join("") +
      `</tbody></table>${own ? '<div class="btn-row" style="padding:6px"><button class="btn small" id="an-cb-reset">Reset to code combinations</button></div>' : ""}`;
  }
  host.innerHTML = html;
  const ownCombos = () => { if (!(Array.isArray(M.combos) && M.combos.length)) M.combos = JSON.parse(JSON.stringify(state.meta?.combos?.[state.code] || [])); return M.combos; };
  host.querySelectorAll("[data-cb]").forEach((el) => el.addEventListener("change", () => {
    const c = ownCombos()[+el.dataset.cb], k = el.dataset.k;
    c[k] = k === "name" ? el.value : k === "sls" ? el.checked : Number(el.value); invalidate();
  }));
  host.querySelectorAll("[data-delcb]").forEach((el) => el.addEventListener("click", () => { M.combos.splice(+el.dataset.delcb, 1); if (!M.combos.length) delete M.combos; invalidate(); }));
  const rs = host.querySelector("#an-cb-reset"); if (rs) rs.addEventListener("click", () => { delete M.combos; invalidate(); });
  host.querySelectorAll("[data-n]").forEach((el) => el.addEventListener("change", () => { M.nodes[+el.dataset.n][el.dataset.k] = Number(el.value); invalidate(); }));
  host.querySelectorAll("[data-sup]").forEach((el) => el.addEventListener("change", () => { M.supports = M.supports.filter((s) => String(s.node) !== el.dataset.sup); if (el.value) M.supports.push({ node: isNaN(+el.dataset.sup) ? el.dataset.sup : +el.dataset.sup, fix: el.value }); invalidate(); }));
  host.querySelectorAll("[data-m]").forEach((el) => el.addEventListener("change", () => { const m = M.members[+el.dataset.m]; const k = el.dataset.k; m[k] = el.type === "checkbox" ? el.checked : (k === "i" || k === "j") && !isNaN(+el.value) ? +el.value : el.value; invalidate(); }));
  host.querySelectorAll("[data-s]").forEach((el) => el.addEventListener("change", () => {
    const s = M.sections[+el.dataset.s], k = el.dataset.k, old = s.id;
    s[k] = el.type === "number" ? Number(el.value) : el.value;
    if (k === "type") { if (s.type === "steel") { s.name = s.name || "UB 305x165x40"; } else { s.b = s.b || (s.type === "timber" ? 75 : 300); s.h = s.h || (s.type === "timber" ? 225 : 500); if (s.type === "timber") s.grade = s.grade || "C24"; } }
    if (k === "id") M.members.forEach((m) => { if (String(m.section) === String(old)) m.section = s.id; });
    invalidate();
  }));
  host.querySelectorAll("[data-ml]").forEach((el) => el.addEventListener("change", () => { const l = M.member_loads[+el.dataset.ml]; if (el.dataset.k) l.case = el.value; else { const arr = l.w || l.P; arr[+el.dataset.c] = Number(el.value); } invalidate(); }));
  host.querySelectorAll("[data-nl]").forEach((el) => el.addEventListener("change", () => { const l = M.node_loads[+el.dataset.nl]; if (el.dataset.k) l.case = el.value; else l.F[+el.dataset.c] = Number(el.value); invalidate(); }));
  host.querySelectorAll("[data-mla]").forEach((el) => el.addEventListener("change", () => {
    const l = M.member_loads[+el.dataset.mla], m = memberById(l.member), L = m ? memberLength(m) : 1e9;
    l.a = Math.min(Math.max(Number(el.value) || 0, 0), L); l.relative = false; invalidate();
  }));
  host.querySelectorAll("[data-delml]").forEach((el) => el.addEventListener("click", () => { M.member_loads.splice(+el.dataset.delml, 1); invalidate(); }));
  host.querySelectorAll("[data-delnl]").forEach((el) => el.addEventListener("click", () => { M.node_loads.splice(+el.dataset.delnl, 1); invalidate(); }));
}

function steelSelect(cur, attrs) {
  const fams = state.meta.steel;
  return `<select ${attrs} style="max-width:150px">${Object.entries(fams).map(([f, list]) => `<optgroup label="${f}">${list.map((n) => `<option ${n === cur ? "selected" : ""}>${n}</option>`).join("")}</optgroup>`).join("")}</select>`;
}

function addRow() {
  if (!M) return;
  const t = $("#an-tabletabs .on").dataset.t;
  if (t === "nodes") { const last = M.nodes[M.nodes.length - 1] || { x: 0, y: 0, z: 0 }; M.nodes.push({ id: nextId(M.nodes, ""), x: last.x + 1, y: last.y, z: last.z || 0 }); }
  else if (t === "members" && M.nodes.length > 1) M.members.push({ id: nextId(M.members, "M"), i: M.nodes[0].id, j: M.nodes[1].id, section: (M.sections[0] || {}).id });
  else if (t === "sections") M.sections.push({ id: "S" + (M.sections.length + 1), type: "steel", name: "UB 356x171x51" });
  else if (t === "loads" && M.members.length) M.member_loads.push({ member: M.members[0].id, case: "G", w: [0, -5, 0] });
  else if (t === "combos") {
    if (!(Array.isArray(M.combos) && M.combos.length)) M.combos = JSON.parse(JSON.stringify(state.meta?.combos?.[state.code] || []));
    M.combos.push({ name: `ULS custom ${M.combos.length + 1}`, G: 1.35, Q: 1.5, W: 0 });
  }
  invalidate();
}

// ------------------------------------------------------------------ selection panel
function renderSelection() {
  histButtons();
  const host = $("#an-props");
  if (tool === "load") {
    host.innerHTML = `<div class="card"><h4>⇩ Load tool</h4>
      <div class="field"><label>Load case</label><select id="lt-case">${["G", "Q", "W"].map((c) => `<option ${c === loadTool.case ? "selected" : ""}>${c}</option>`).join("")}</select></div>
      <div class="field"><label>Direction (global)</label><select id="lt-dir">${["X", "Y", "Z"].map((c) => `<option ${c === loadTool.dir ? "selected" : ""}>${c}</option>`).join("")}</select></div>
      <div class="field"><label>Load type</label><select id="lt-kind"><option value="udl" ${loadTool.kind === "udl" ? "selected" : ""}>UDL on member (kN/m)</option><option value="point" ${loadTool.kind === "point" ? "selected" : ""}>Point load on member (kN)</option></select></div>
      <div class="field"><label>Value (− = down)</label><div class="inp-unit"><input type="number" id="lt-val" value="${loadTool.value}"><span class="unit" id="lt-unit">${loadTool.kind === "udl" ? "kN/m" : "kN"}</span></div></div>
      <div id="lt-pos" style="display:${loadTool.kind === "point" ? "" : "none"}">
        <div class="field"><label>Position</label><select id="lt-where"><option value="click" ${loadTool.where === "click" ? "selected" : ""}>Where I click</option><option value="mid" ${loadTool.where === "mid" ? "selected" : ""}>Mid-span</option><option value="at" ${loadTool.where === "at" ? "selected" : ""}>Distance from start node</option></select></div>
        <div class="field" id="lt-at-f" style="display:${loadTool.where === "at" ? "" : "none"}"><label>Distance a</label><div class="inp-unit"><input type="number" step="0.05" id="lt-at" value="${loadTool.at}"><span class="unit">m</span></div></div>
      </div>
      <div class="small muted">Click a member to add the load. Clicking a node adds a point load at that node. Edit positions in the Loads table.</div></div>`;
    $("#lt-kind").onchange = (e) => { loadTool.kind = e.target.value; $("#lt-pos").style.display = loadTool.kind === "point" ? "" : "none"; $("#lt-unit").textContent = loadTool.kind === "udl" ? "kN/m" : "kN"; };
    $("#lt-where").onchange = (e) => { loadTool.where = e.target.value; $("#lt-at-f").style.display = loadTool.where === "at" ? "" : "none"; };
    $("#lt-at").oninput = (e) => (loadTool.at = Number(e.target.value));
    $("#lt-case").onchange = (e) => (loadTool.case = e.target.value);
    $("#lt-dir").onchange = (e) => (loadTool.dir = e.target.value);
    $("#lt-val").oninput = (e) => (loadTool.value = Number(e.target.value));
    return;
  }
  if (!M || !sel) { host.innerHTML = '<span class="muted">Click a member or node to edit it.</span>'; return; }
  if (sel.type === "node") {
    const n = nodeById(sel.id); if (!n) { host.innerHTML = ""; return; }
    const r = R ? R.combos[combo].nodes.find((x) => String(x.id) === String(n.id)) : null;
    const rx = R ? R.combos[combo].reactions.find((x) => String(x.node) === String(n.id)) : null;
    host.innerHTML = `<div class="card"><h4>Node ${esc(n.id)}</h4>
      <div class="small">x ${fmt(n.x)} · y ${fmt(n.y)} · z ${fmt(n.z || 0)} m · support: <b>${esc((supportOf(n.id) || {}).fix || "none")}</b></div>
      ${r ? `<div class="small" style="margin-top:6px">Displacement (${esc(R.combos[combo].name)}): dx ${fmt(r.disp[0])} · dy ${fmt(r.disp[1])} · dz ${fmt(r.disp[2])} mm</div>` : ""}
      <div class="btn-row"><button class="btn small" id="sp-del">🗑 Delete node</button></div>
      ${rx ? `<div class="small">Reaction: Fx ${fmt(rx.R[0], 1)} · Fy ${fmt(rx.R[1], 1)} · Fz ${fmt(rx.R[2], 1)} kN · Mz ${fmt(rx.R[5], 1)} kN·m</div>` : ""}</div>`;
    $("#sp-del").onclick = () => deleteItem(sel);
    return;
  }
  const m = memberById(sel.id); if (!m) { host.innerHTML = ""; return; }
  const d = designOf(m.id), rm = resMember(m.id);
  host.innerHTML = `<div class="card"><h4>Member ${esc(m.id)} <span class="muted small">L = ${fmt(memberLen(m))} m</span></h4>
    <div class="field"><label>Section</label><select id="sp-sec">${M.sections.map((s) => `<option value="${esc(s.id)}" ${String(s.id) === String(m.section) ? "selected" : ""}>${esc(s.id)} – ${esc(secLabel(s.id))}</option>`).join("")}</select></div>
    <div class="field"><label>LTB length L<sub>LT</sub></label><div class="inp-unit"><input type="number" id="sp-llt" value="${m.L_LT ?? ""}" placeholder="= L" step="0.1"><span class="unit">m</span></div></div>
    <label class="check"><input type="checkbox" id="sp-truss" ${m.truss ? "checked" : ""}> Pin-ended (truss/bracing)</label>
    <label class="check"><input type="checkbox" id="sp-rs" ${m.release_start ? "checked" : ""}> Moment release at start</label>
    <label class="check"><input type="checkbox" id="sp-re" ${m.release_end ? "checked" : ""}> Moment release at end</label>
    <div class="btn-row"><button class="btn small" id="sp-del">🗑 Delete member</button></div>
    <div class="small muted">Loads: ${M.member_loads.filter((l) => String(l.member) === String(m.id)).map((l) => `${l.case} ${fmt(Math.hypot(...(l.w || l.P)), 1)}`).join(", ") || "none"}</div></div>
    ${rm ? `<div class="card"><h4>Forces – ${esc(R.combos[combo].name)}</h4>${miniChart(rm, "Mmaj", "#c62828", "M (kN·m)")}${miniChart(rm, "Vy", "#1565c0", "V (kN)")}${miniChart(rm, "N", "#6a1b9a", "N (kN)")}
      <div class="small">δ<sub>max</sub> (relative) ${fmt(rm.max.defl_rel_mm, 1)} mm</div></div>` : ""}
    ${d && d.result ? designCard(d) : ""}`;
  $("#sp-del").onclick = () => deleteItem(sel);
  $("#sp-sec").onchange = (e) => { m.section = e.target.value; invalidate(); renderSelection(); };
  $("#sp-llt").onchange = (e) => { m.L_LT = e.target.value === "" ? undefined : Number(e.target.value); invalidate(); };
  $("#sp-truss").onchange = (e) => { m.truss = e.target.checked; invalidate(); };
  $("#sp-rs").onchange = (e) => { m.release_start = e.target.checked; invalidate(); };
  $("#sp-re").onchange = (e) => { m.release_end = e.target.checked; invalidate(); };
}

function miniChart(rm, q, col, label) {
  const W = 330, H = 70, xs = rm.x, ys = rm[q], L = xs[xs.length - 1] || 1;
  const vmax = Math.max(...ys.map(Math.abs), 1e-9);
  const sx = (x) => 6 + (x / L) * (W - 12), sy = (v) => H / 2 - (v / vmax) * (H / 2 - 10) * (q === "Mmaj" ? -1 : 1);
  const pts = xs.map((x, k) => `${sx(x).toFixed(1)},${sy(ys[k]).toFixed(1)}`).join(" ");
  let km = 0; ys.forEach((v, k) => { if (Math.abs(v) > Math.abs(ys[km])) km = k; });
  return `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:${H}px;background:#fafbfe;border:1px solid #e3e8f0;border-radius:6px;margin-bottom:4px">
    <line x1="6" x2="${W - 6}" y1="${H / 2}" y2="${H / 2}" stroke="#9aa6bb"/>
    <polygon points="6,${H / 2} ${pts} ${W - 6},${H / 2}" fill="${col}22" stroke="${col}" stroke-width="1.3"/>
    <text x="8" y="11" font-size="10" fill="#66728a">${label}</text>
    <text x="${sx(xs[km])}" y="${Math.max(10, Math.min(H - 3, sy(ys[km]) + (ys[km] * (q === "Mmaj" ? -1 : 1) > 0 ? -3 : 11)))}" font-size="10" text-anchor="middle" fill="${col}">${fmt(ys[km], 1)}</text></svg>`;
}

function designCard(d) {
  const r = d.result;
  return `<div class="card"><h4>Code check – ${esc(r.title)} <span class="pill ${r.ok ? "ok" : "bad"}">${r.status} ${r.util.toFixed(2)}</span></h4>
    ${r.checks.map((c) => `<div style="display:grid;grid-template-columns:1fr 70px 40px;gap:6px;align-items:center;margin:3px 0" title="${esc(c.clause)}">
      <span class="small">${esc(c.name)}</span><div class="ubar"><i style="width:${Math.min(c.util, 1) * 100}%;background:${utilColor(c.util)}"></i></div><span class="small" style="text-align:right;color:${utilColor(c.util)}">${c.util.toFixed(2)}</span></div>`).join("")}
    ${(r.warnings || []).map((w) => `<div class="small" style="color:var(--bad)">⚠ ${esc(w)}</div>`).join("")}</div>`;
}

// ------------------------------------------------------------------ run & results
async function run(silent) {
  if (silent !== true) silent = false;
  if (!M || !M.members.length) { if (!silent) toast("Nothing to analyse – add members first.", true); return; }
  if (!M.supports.length) { if (!silent) toast("Add at least one support (⏚ tool or Nodes table).", true); return; }
  if (!silent) busy("#an-busy", true);
  $("#an-live-dot").classList.add("busy");
  try {
    M.code = state.code; M.grade = $("#an-grade").value;
    const out = await api("/api/analysis/run", M);
    const prevCombo = combo, prevEnv = envMode, prevShow = show;
    R = out.results; D = out.design;
    if (!silent) mFocus("view-analysis", 1);
    // plot shear with the textbook convention: +R at the left support drawn above the line
    for (const c of R.combos) for (const m of c.members) { m.Vy = m.Vy.map((v) => -v); m.Vz = m.Vz.map((v) => -v); }
    buildEnvelope();
    const cs = $("#an-combo");
    cs.innerHTML = R.combos.map((c, i) => `<option value="${i}">${esc(c.name)}</option>`).join("") +
      (R.combos.filter((c) => !c.sls).length > 1 ? '<option value="env">Envelope – all ULS (max / min)</option>' : "");
    if (silent && prevCombo < R.combos.length) { combo = prevCombo; envMode = prevEnv; cs.value = envMode ? "env" : String(combo); }
    else { combo = 0; envMode = false; cs.value = "0"; }
    if (!silent || prevShow === "model") { show = silent ? prevShow : "util"; }
    $$("#an-show button").forEach((x) => x.classList.toggle("on", x.dataset.s === show));
    $("#an-legend").style.display = show === "util" ? "block" : "none";
    renderResults(); renderSelection(); refresh();
    const fails = D.members.filter((m) => m.status === "FAIL").length;
    if (!silent) toast(fails ? `Analysis done – ${fails} member(s) fail the ${state.code === "BS" ? "BS" : "Eurocode"} checks` : "Analysis done – all members pass ✓", fails > 0);
    $("#an-live-state").textContent = live ? `solved ${new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}` : "";
  } catch (e) { if (!silent) toast(e.message, true); else $("#an-live-state").textContent = "⚠ " + e.message.slice(0, 60); }
  finally { busy("#an-busy", false); $("#an-live-dot").classList.remove("busy"); }
}

function renderResults() {
  const host = $("#an-results");
  if (!R) { host.innerHTML = '<span class="muted">Run the analysis to see forces, deflections and code checks.</span>'; return; }
  const maxd = Math.max(...R.combos.filter((c) => c.sls).map((c) => c.max_disp_mm), 0);
  const worst = D.members.reduce((a, b) => (b.util > (a?.util ?? -1) ? b : a), null);
  const q = D.quantities;
  host.innerHTML = `<div class="kpis">
      <div class="kpi"><div class="v">${fmt(maxd, 1)} mm</div><div class="l">Max SLS nodal displacement</div></div>
      <div class="kpi"><div class="v" style="color:${utilColor(worst?.util)}">${worst ? worst.util.toFixed(2) : "–"}</div><div class="l">Worst utilisation (${esc(worst?.id || "")})</div></div>
      <div class="kpi"><div class="v">${fmt(q.steel_kg / 1000, 2)} t</div><div class="l">Structural steel</div></div>
      <div class="kpi"><div class="v">${fmt(q.concrete_m3, 1)} m³</div><div class="l">Concrete (frame)</div></div></div>
    ${R.warnings.map((w) => `<div class="small muted">ℹ ${esc(w)}</div>`).join("")}
    <div class="tablewrap" style="max-height:300px"><table class="grid"><thead><tr><th>Mbr</th><th>Section</th><th>Governing</th><th class="num">Util</th></tr></thead><tbody>
    ${[...D.members].sort((a, b) => b.util - a.util).map((d) => `<tr data-mid="${esc(d.id)}" style="cursor:pointer"><td>${esc(d.id)}</td><td>${esc(d.section || "")}</td><td class="small">${esc(d.governing || "")}</td>
      <td class="num"><b style="color:${utilColor(d.util)}">${d.util.toFixed(2)}</b></td></tr>`).join("")}</tbody></table></div>`;
  host.querySelectorAll("tr[data-mid]").forEach((tr) => tr.addEventListener("click", () => { sel = { type: "member", id: tr.dataset.mid }; renderSelection(); refresh(); }));
}

async function report() {
  if (!M) return;
  try {
    M.code = state.code;
    const p = state.project;
    const blob = await apiBlob("/api/analysis/report", { model: M, info: { firm: p.firm, project: p.project, job_no: p.job_no, by: p.drawn_by, checked: p.checked_by, date: p.date } });
    showPdf(blob, "Analysis report", "analysis_report.pdf");
  } catch (e) { toast(e.message, true); }
}

// ------------------------------------------------------------------ 3D (three.js)
async function ensureThree() {
  if (three) return;
  try {
    const THREE = await import("three");
    const { OrbitControls } = await import("three/addons/controls/OrbitControls.js");
    three = make3d(THREE, OrbitControls);
  } catch (e) {
    $("#three-host").innerHTML = `<div class="empty"><div><div class="big">🧊</div>3D view could not start (${esc(e.message)}).<br>The 2D view still works.</div></div>`;
  }
}

function make3d(THREE, OrbitControls) {
  const host = $("#three-host");
  const renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setPixelRatio(window.devicePixelRatio);
  renderer.setClearColor(0xf4f7fb);
  host.appendChild(renderer.domElement);
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 5000);
  camera.position.set(20, 15, 25);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  scene.add(new THREE.AmbientLight(0xffffff, 0.75));
  const dl = new THREE.DirectionalLight(0xffffff, 0.8); dl.position.set(30, 50, 20); scene.add(dl);
  let group = new THREE.Group(); scene.add(group);
  let grid = null;
  const ray = new THREE.Raycaster(); ray.params.Line.threshold = 0.25;
  const resize = () => { const r = host.getBoundingClientRect(); if (!r.width) return; renderer.setSize(r.width, r.height); camera.aspect = r.width / r.height; camera.updateProjectionMatrix(); };
  new ResizeObserver(resize).observe(host);
  (function loop() { requestAnimationFrame(loop); if (host.style.display !== "none") { controls.update(); renderer.render(scene, camera); } })();
  let pickables = [];
  renderer.domElement.addEventListener("click", (e) => {
    const r = renderer.domElement.getBoundingClientRect();
    const v = new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(v, camera);
    const hit = ray.intersectObjects(pickables, false)[0];
    if (!hit) return;
    const ud = hit.object.userData;
    if (tool === "support" || tool === "load" || tool === "delete") onClick2d(proj(ud.type === "node" ? nodeById(ud.id) : midNode(ud.id)), e);
    else { sel = { type: ud.type, id: ud.id }; renderSelection(); update(); }
  });
  function midNode(mid) { const m = memberById(mid), a = nodeById(m.i), b = nodeById(m.j); return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, z: ((a.z || 0) + (b.z || 0)) / 2 }; }
  function update() {
    scene.remove(group); group = new THREE.Group(); scene.add(group); pickables = [];
    if (!M) return;
    const span = Math.max(...extents().map(Math.abs), 5);
    if (!grid) { grid = new THREE.GridHelper(200, 200, 0xc5cee0, 0xe6eaf2); scene.add(grid); }
    const r0 = Math.max(0.05, span * 0.004);
    for (const m of M.members) {
      const a = nodeById(m.i), b = nodeById(m.j); if (!a || !b) continue;
      const pa = new THREE.Vector3(a.x, a.y, a.z || 0), pb = new THREE.Vector3(b.x, b.y, b.z || 0);
      const d = designOf(m.id);
      let col = m.truss ? 0x5b6b8c : 0x445066;
      if (show === "util" && d) col = new THREE.Color(utilColor(d.util));
      const isSel = sel && sel.type === "member" && String(sel.id) === String(m.id);
      if (isSel) col = 0xf2a541;
      const len = pa.distanceTo(pb);
      const geo = new THREE.CylinderGeometry(r0 * (m.truss ? 0.7 : 1), r0 * (m.truss ? 0.7 : 1), len, 8);
      const mesh = new THREE.Mesh(geo, new THREE.MeshLambertMaterial({ color: col, transparent: show !== "model" && show !== "util" && !!R, opacity: show !== "model" && show !== "util" && R ? 0.35 : 1 }));
      mesh.position.copy(pa.clone().add(pb).multiplyScalar(0.5));
      mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), pb.clone().sub(pa).normalize());
      mesh.userData = { type: "member", id: m.id };
      group.add(mesh); pickables.push(mesh);
    }
    for (const n of M.nodes) {
      const isSel = sel && sel.type === "node" && String(sel.id) === String(n.id);
      const s = new THREE.Mesh(new THREE.SphereGeometry(r0 * 1.8, 10, 8), new THREE.MeshLambertMaterial({ color: isSel ? 0xf2a541 : 0x1b3a6b }));
      s.position.set(n.x, n.y, n.z || 0); s.userData = { type: "node", id: n.id }; group.add(s); pickables.push(s);
    }
    for (const sp of M.supports) {
      const n = nodeById(sp.node); if (!n) continue;
      const fixed = sp.fix === "fixed" || (Array.isArray(sp.fix) && sp.fix.slice(3).some(Boolean));
      const g = fixed ? new THREE.BoxGeometry(r0 * 10, r0 * 2, r0 * 10) : new THREE.ConeGeometry(r0 * 5, r0 * 8, 4);
      const c = new THREE.Mesh(g, new THREE.MeshLambertMaterial({ color: 0x1b3a6b }));
      c.position.set(n.x, n.y - (fixed ? r0 * 1.5 : r0 * 4.5), n.z || 0); group.add(c);
    }
    const qmap = { M: "Mmaj", V: "Vy", N: "N", defl: "defl" };
    if (R && qmap[show]) {
      const q = qmap[show];
      let vmax = 1e-9;
      if (q === "defl") R.combos[combo].members.forEach((m) => ["u", "v", "w"].forEach((k) => m.defl[k].forEach((v) => (vmax = Math.max(vmax, Math.abs(v))))));
      else R.combos[combo].members.forEach((m) => m[q].forEach((v) => (vmax = Math.max(vmax, Math.abs(v)))));
      const scale = q === "defl" ? 0.06 * span / (vmax / 1000) : 0.08 * span / vmax;
      const col = { Mmaj: 0xc62828, Vy: 0x1565c0, N: 0x6a1b9a, defl: 0x2e7d32 }[q];
      for (const m of M.members) {
        const info = resInfo(m.id), rm = resMember(m.id); if (!info || !rm) continue;
        const a = nodeById(m.i), Rx = info.axes;
        const pts = [], base = [];
        rm.x.forEach((x, k) => {
          const b0 = [a.x + Rx[0][0] * x, a.y + Rx[0][1] * x, (a.z || 0) + Rx[0][2] * x];
          let p;
          if (q === "defl") { const u = rm.defl.u[k] / 1000, v = rm.defl.v[k] / 1000, w = rm.defl.w[k] / 1000; p = b0.map((c, t) => c + (Rx[0][t] * u + Rx[1][t] * v + Rx[2][t] * w) * scale); }
          else { const val = rm[q][k] * (q === "Mmaj" ? -1 : 1); p = b0.map((c, t) => c + Rx[1][t] * val * scale); }
          pts.push(new THREE.Vector3(...p)); base.push(new THREE.Vector3(...b0));
        });
        group.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: col })));
        if (q !== "defl") {
          const segs = []; pts.forEach((p, k) => { if (k % 2 === 0) segs.push(base[k], p); });
          group.add(new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(segs), new THREE.LineBasicMaterial({ color: col, transparent: true, opacity: 0.5 })));
        }
      }
    }
  }
  function fit3() {
    if (!M || !M.nodes.length) return;
    const xs = M.nodes.map((n) => n.x), ys = M.nodes.map((n) => n.y), zs = M.nodes.map((n) => n.z || 0);
    const c = new THREE.Vector3((Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2, (Math.min(...zs) + Math.max(...zs)) / 2);
    const size = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), Math.max(...zs) - Math.min(...zs), 4);
    controls.target.copy(c);
    camera.position.set(c.x + size * 1.1, c.y + size * 0.8, c.z + size * 1.4);
    camera.updateProjectionMatrix();
    update();
  }
  resize();
  return { update, fit: fit3 };
}
