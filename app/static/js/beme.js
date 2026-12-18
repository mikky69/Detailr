import { mFocus } from "./common.js";
import { $, $$, state, api, apiBlob, prepareFile, pdfOptions, toast, showPdf, download, PanZoom, drawPrims, busy, esc, fmt, naira, buildForm, readForm, debounce, openModal, reportInfo } from "./common.js";

const CLASSES = ["", "wall_ext", "wall_int", "door", "window", "room", "column"];
const CLASS_COL = { wall_ext: "#13284b", wall_int: "#5b6b8c", door: "#2e7d32", window: "#1565c0", room: "#b07acc", column: "#c62828" };
const PARAMS = [
  { type: "title", label: "General" },
  { k: "title", label: "Project title", type: "text", def: "Proposed bungalow" }, { k: "location", label: "Location", type: "text", def: "Ilorin, Kwara State" },
  { k: "storeys", label: "Storeys", type: "num", def: 1 }, { k: "wall_height", label: "Floor-to-ceiling height", type: "num", def: 3.0, unit: "m" },
  { k: "door_height", label: "Door height", type: "num", def: 2.1, unit: "m" }, { k: "window_height", label: "Window height", type: "num", def: 1.2, unit: "m" },
  { type: "title", label: "Substructure" },
  { k: "found_width", label: "Strip footing width", type: "num", def: 0.675, unit: "m" }, { k: "found_depth", label: "Depth to formation", type: "num", def: 0.9, unit: "m" },
  { k: "strip_thickness", label: "Strip concrete thickness", type: "num", def: 0.225, unit: "m" }, { k: "found_mix", label: "Foundation mix", type: "sel", opts: ["1:2:4", "1:3:6", "1:1.5:3"], def: "1:2:4" },
  { k: "reinforced_strip", label: "Reinforced strip footing", type: "bool", def: false }, { k: "fill_depth", label: "Average laterite fill", type: "num", def: 0.45, unit: "m" },
  { k: "slab_thickness", label: "Ground slab thickness", type: "num", def: 0.15, unit: "m" },
  { type: "title", label: "Frame & roof" },
  { k: "columns", label: "Columns per floor (blank = from DXF)", type: "num", def: null }, { k: "column_size", label: "Column size", type: "num", def: 0.225, unit: "m" },
  { k: "lintel_depth", label: "Lintel band depth", type: "num", def: 0.225, unit: "m" }, { k: "ring_beam_depth", label: "Ring beam depth", type: "num", def: 0.45, unit: "m" },
  { k: "roof_type", label: "Roof type", type: "sel", opts: ["hip", "gable"], def: "hip" }, { k: "roof_pitch", label: "Roof pitch", type: "num", def: 25, unit: "°" },
  { k: "overhang", label: "Eaves overhang", type: "num", def: 0.6, unit: "m" }, { k: "ceiling", label: "Ceiling boards", type: "bool", def: true },
  { type: "title", label: "Finishes & services" },
  { k: "floor_finish", label: "Floor finish", type: "sel", opts: [["tiles", "Ceramic tiles"], ["screed", "Screed only"]], def: "tiles" },
  { k: "security_doors", label: "Security doors", type: "num", def: 1 }, { k: "services_per_m2", label: "Services allowance", type: "num", def: 25000, unit: "₦/m²" },
  { k: "external_works_sum", label: "External works sum", type: "num", def: 0, unit: "₦" },
  { type: "title", label: "Rate build-up & summary" },
  { k: "waste_pct", label: "Waste", type: "num", def: 5, unit: "%" }, { k: "labour_pct", label: "Labour", type: "num", def: 30, unit: "%" },
  { k: "overhead_profit_pct", label: "Overheads & profit", type: "num", def: 15, unit: "%" }, { k: "prelim_pct", label: "Preliminaries", type: "num", def: 5, unit: "%" },
  { k: "contingency_pct", label: "Contingency", type: "num", def: 5, unit: "%" }, { k: "vat_pct", label: "VAT", type: "num", def: 7.5, unit: "%" },
];
const S = { src: null, fileId: null, q: null, prims: [], layerMap: {}, prices: {}, beme: null, doc: null, overrides: {}, scales: {}, rebar: [], footings: [], columns: [], beams: [], slabs: [] };
let pz;

export function init() {
  pz = new PanZoom($("#bm-canvas"), draw);
  const drop = $("#bm-drop"), file = $("#bm-file");
  drop.addEventListener("click", () => file.click());
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); if (e.dataTransfer.files[0]) loadFile(e.dataTransfer.files[0]); });
  file.addEventListener("change", () => { const f = file.files[0]; file.value = ""; if (f) loadFile(f); });  // value reset: picking the same file again works
  $("#bm-sample").addEventListener("click", () => loadSample("house_plan.dxf"));
  $("#bm-sample-set").addEventListener("click", () => loadSample("drawing_set.pdf"));
  $("#bm-manual-btn").addEventListener("click", () => { const m = $("#bm-manual"); m.style.display = m.style.display === "none" ? "block" : "none"; });
  $("#bmm-go").addEventListener("click", manual);
  $("#bm-remeasure").addEventListener("click", measure);
  $("#bm-fit").addEventListener("click", fitView);
  $("#bm-prices-toggle").addEventListener("click", () => { const p = $("#bm-prices"); p.style.display = p.style.display === "none" ? "block" : "none"; });
  buildForm($("#bm-params"), PARAMS, {}, debounce(build, 400));
  renderPrices();
  $("#bm-pdf").addEventListener("click", async () => { try { showPdf(await apiBlob("/api/beme/pdf", body()), "BEME", "BEME.pdf"); } catch (e) { toast(e.message, true); } });
  $("#bm-xlsx").addEventListener("click", async () => { try { download(await apiBlob("/api/beme/xlsx", body()), "BEME.xlsx"); } catch (e) { toast(e.message, true); } });
  $("#bm-view").addEventListener("click", showBills);
}

function renderPrices() {
  const P = state.meta.prices;
  $("#bm-prices").innerHTML = `<table class="grid"><thead><tr><th>Item</th><th>₦</th><th>Unit</th></tr></thead><tbody>${Object.entries(P).map(([k, v]) =>
    `<tr title="${esc(v.source)}"><td>${esc(k.replace(/_/g, " "))}</td><td><input type="number" data-p="${k}" value="${S.prices[k] ?? v.rate}" style="width:84px"></td><td class="small muted">${esc(v.unit)}</td></tr>`).join("")}</tbody></table>
    <div class="small muted" style="padding:6px">Hover a row for its source. Cement, rebar and long-span prices follow Dec 2026 market guides; the rest are placeholders – enter your own quotations.</div>`;
  $$("#bm-prices [data-p]").forEach((el) => el.addEventListener("input", debounce(() => { S.prices[el.dataset.p] = Number(el.value); build(); }, 400)));
}

// busy overlay with a message and elapsed time, so a long drawing set never looks frozen
let _tick = null;
function working(msg) {
  const el = $("#bm-busy");
  if (!el) return;
  clearInterval(_tick);
  if (!msg) { el.classList.remove("on"); const m = el.querySelector(".busy-msg"); if (m) m.remove(); return; }
  el.classList.add("on");
  let m = el.querySelector(".busy-msg");
  if (!m) { m = document.createElement("div"); m.className = "busy-msg"; el.appendChild(m); }
  const t0 = Date.now();
  const draw = () => { const s = Math.round((Date.now() - t0) / 1000); m.innerHTML = `${msg}<br><span class="small muted">${s} s${s > 20 ? " · large sets can take up to a minute or two" : ""}</span>`; };
  draw(); _tick = setInterval(draw, 1000);
}

function clearAll() {
  resetDoc(); S.q = null; S.prims = []; S.beme = null; S.fileId = null;
  $("#bm-summary").innerHTML = "–"; $("#bm-set").innerHTML = ""; $("#bm-struct").innerHTML = "–";
  ["#bm-pdf", "#bm-xlsx", "#bm-view"].forEach((s) => ($(s).disabled = true));
  renderQ(); renderLayers(); pz.redraw();
}

async function loadSample(name) {
  clearAll();
  S.src = { file_id: "sample:" + name }; S.fileId = 1;
  working(`Reading sample “${name}”…`);
  try { await analyseSet(true); } finally { working(null); }
}

async function loadFile(f) {
  if (!f) return;
  // a new drawing replaces everything from the previous one
  clearAll();
  const isPdf = /\.pdf$/i.test(f.name);
  working(isPdf ? `Reading “${esc(f.name)}” – every page is scanned and members de-duplicated…` : `Reading “${esc(f.name)}”…`);
  try { S.src = await prepareFile(f); S.fileId = 1; await analyseSet(true); }
  catch (e) { toast(e.message, true); }
  finally { working(null); }
}

async function measure() {
  if (!S.fileId) return;
  busy("#bm-busy", true);
  try {
    const r = await api("/api/beme/takeoff", { ...S.src, layer_map: S.layerMap, pdf_page: S.doc?.plan_page || 1, pdf_scale: S.scales[S.doc?.plan_page] || undefined });
    S.q = r.quantities; S.prims = r.prims;

    renderQ(); renderLayers(); fitView(); build();
  } catch (e) { toast(e.message, true); } finally { busy("#bm-busy", false); }
}

function resetDoc() { S.layerMap = {}; S.overrides = {}; S.scales = {}; S.doc = null; S.rebar = []; S.footings = []; S.columns = []; S.beams = []; S.slabs = []; }

async function analyseSet(fromLoad) {
  if (!S.fileId) return;
  if (!fromLoad) working("Re-reading the drawing set with your changes…");
  try {
    const r = await api("/api/beme/document", { ...S.src, overrides: S.overrides, scales: S.scales });
    S.doc = r;
    S.rebar = r.rebar.map((x) => ({ include: true, ...x }));
    S.footings = r.footings.map((x) => ({ include: true, ...x }));
    S.columns = r.columns.map((x) => ({ include: true, ...x }));
    S.beams = (r.beams || []).map((x) => ({ include: true, ...x }));
    S.slabs = (r.slabs || []).map((x) => ({ include: true, ...x }));
    if (r.quantities) { S.q = r.quantities; S.prims = r.prims; }
    else if (!S.q) $("#bm-manual").style.display = "block";
    const scanned = r.warnings.find((w) => /no drawing lines|scanned/i.test(w));
    if (r.storeys_detected && r.storeys_detected > 1) { const el = $('#bm-params [data-k="storeys"]'); if (el) el.value = r.storeys_detected; }
    renderSet(); renderStruct(); if (S.q) { renderQ(); renderLayers(); fitView(); }
    build();
    const plan = r.pages.find((p) => p.page === r.plan_page);
    if (fromLoad && (S.q || r.rebar.length)) mFocus("view-beme", 2);
    if (scanned) toast(scanned, true);
    else if (!r.quantities && !r.rebar.length && !S.footings.length && !S.beams.length)
      toast("Nothing measurable was found in this file. Check the page types on the left, or enter the building dimensions manually.", true);
    else toast(`Read ${r.page_count} page(s): ${r.pages.filter((p) => !p.include).length} skipped (cover/notes), ` +
          `${r.rebar.length} bar marks${r.merged.length ? `, ${r.merged.length} duplicates merged` : ""}` + (plan ? ` · plan from page ${plan.page}` : "") +
          (r.quantities ? "" : " · no floor plan – enter the building dimensions (left)"));
  } catch (e) { toast(e.message, true); } finally { if (!fromLoad) working(null); }
}

function renderSet() {
  const host = $("#bm-set"), d = S.doc;
  if (!d) { host.innerHTML = ""; return; }
  const kinds = Object.entries(d.kind_labels);
  host.innerHTML = `<div class="section-title">Drawing set · ${d.page_count} page(s)</div>
    <div class="tablewrap" style="max-height:260px"><table class="grid"><thead><tr><th>Use</th><th>Pg</th><th>Sheet</th><th>Type</th><th>1:</th></tr></thead><tbody>
    ${d.pages.map((p) => `<tr title="${esc(p.title)}"><td><input type="checkbox" data-inc="${p.page}" ${p.include ? "checked" : ""}></td><td>${p.page}${p.page === d.plan_page ? " 📐" : ""}</td>
      <td class="small">${esc(p.title.length > 26 ? p.title.slice(0, 25) + "…" : p.title)}${p.marks ? ` <span class="pill info">${p.marks} bars</span>` : ""}</td>
      <td><select data-kind="${p.page}" style="max-width:120px">${kinds.map(([k, l]) => `<option value="${k}" ${k === p.kind ? "selected" : ""}>${l}</option>`).join("")}</select></td>
      <td><input type="number" data-sc="${p.page}" value="${p.scale || ""}" style="width:52px" title="${p.scale_from === "grid" ? "from grid spacings on the beam sheets" : p.scale_detected ? "measured from the drawing" : "not found – enter it"}"></td></tr>`).join("")}
    </tbody></table></div><div class="small muted" style="margin:4px 0 8px">📐 = page measured for walls/roof/finishes. Untick pages to leave them out; change a type if it's wrong.</div>`;
  host.querySelectorAll("[data-inc]").forEach((el) => el.addEventListener("change", () => { (S.overrides[el.dataset.inc] ||= {}).include = el.checked; analyseSet(); }));
  host.querySelectorAll("[data-kind]").forEach((el) => el.addEventListener("change", () => { (S.overrides[el.dataset.kind] ||= {}).kind = el.value; (S.overrides[el.dataset.kind]).include = true; analyseSet(); }));
  host.querySelectorAll("[data-sc]").forEach((el) => el.addEventListener("change", () => { S.scales[el.dataset.sc] = Number(el.value); analyseSet(); }));
}

const EL_OPTS = [["foundation", "Foundation"], ["column", "Column"], ["beam", "Beam/lintel"], ["slab", "Slab"], ["stair", "Stair"], ["detail", "Other"]];
function renderStruct() {
  const host = $("#bm-struct"), d = S.doc;
  if (!d || (!S.rebar.length && !S.footings.length && !S.columns.length && !S.beams.length && !S.slabs.length)) { host.innerHTML = d ? '<span class="muted small">No bar marks or member schedules found in this file.</span>' : "–"; return; }
  const kg = S.rebar.filter((r) => r.include).reduce((a, r) => a + (r.kg || 0), 0);
  host.innerHTML = `<div class="kpis"><div class="kpi"><div class="v">${fmt(kg / 1000, 3)} t</div><div class="l">Reinforcement measured</div></div>
      <div class="kpi"><div class="v">${S.rebar.length}</div><div class="l">Bar marks (${d.merged.length} duplicates merged)</div></div></div>
    <div class="tablewrap" style="max-height:240px"><table class="grid"><thead><tr><th></th><th>Element</th><th>Mk</th><th>Ø</th><th>Mbrs</th><th>Each</th><th>L mm</th><th class="num">kg</th><th></th></tr></thead><tbody>
    ${S.rebar.map((r, i) => `<tr title="${esc(r.member)} · page ${r.pages.join(", ")} · from ${r.source}"><td><input type="checkbox" data-ri="${i}" data-k="include" ${r.include ? "checked" : ""}></td>
      <td><select data-ri="${i}" data-k="element">${EL_OPTS.map(([k, l]) => `<option value="${k}" ${k === r.element ? "selected" : ""}>${l}</option>`).join("")}</select></td>
      <td>${esc(r.mark)}</td><td>${esc(r.type)}${r.dia}</td>
      <td><input type="number" data-ri="${i}" data-k="n_members" value="${r.n_members}" style="width:42px"></td>
      <td><input type="number" data-ri="${i}" data-k="n_each" value="${r.n_each}" style="width:46px"></td>
      <td><input type="number" data-ri="${i}" data-k="length" value="${r.length || ""}" style="width:58px;${r.length ? "" : "border-color:var(--bad)"}"></td>
      <td class="num">${fmt(r.kg, 1)}</td><td><button class="btn small" data-rdel="${i}">✕</button></td></tr>`).join("")}</tbody></table></div>
    ${S.footings.length || S.columns.length ? `<div class="section-title">Bases & columns from drawings</div><table class="grid"><thead><tr><th></th><th>Tag</th><th>Size (mm)</th><th>Depth/ht</th><th>No.</th></tr></thead><tbody>
      ${[...S.footings.map((f, i) => ["f", i, f]), ...S.columns.map((c, i) => ["c", i, c])].map(([t, i, m]) => `<tr><td><input type="checkbox" data-m="${t}${i}" data-k="include" ${m.include ? "checked" : ""}></td><td>${esc(m.tag)}</td>
        <td>${m.a}×${m.b}</td><td><input type="number" data-m="${t}${i}" data-k="${t === "f" ? "c" : "h"}" value="${t === "f" ? m.c : (m.h || "")}" style="width:58px" placeholder="auto"></td>
        <td><input type="number" data-m="${t}${i}" data-k="n" value="${m.n}" style="width:46px;${m.count_found ? "" : "border-color:var(--warn)"}"></td></tr>`).join("")}</tbody></table>` : ""}
    ${S.beams.length || S.slabs.length ? `<div class="section-title">Beams & slabs from drawings</div><table class="grid"><thead><tr><th></th><th>Item</th><th>Run / area</th><th>b×h / d</th></tr></thead><tbody>
      ${S.beams.map((m, i) => `<tr><td><input type="checkbox" data-bs="b${i}" data-k="include" ${m.include ? "checked" : ""}></td><td class="small">${esc(m.tag)} (p${m.page})</td>
        <td><input type="number" data-bs="b${i}" data-k="length_m" value="${m.length_m}" style="width:56px"> m</td>
        <td><input type="number" data-bs="b${i}" data-k="b" value="${m.b}" style="width:44px">×<input type="number" data-bs="b${i}" data-k="h" value="${m.h}" style="width:48px"></td></tr>`).join("")}
      ${S.slabs.map((m, i) => `<tr><td><input type="checkbox" data-bs="s${i}" data-k="include" ${m.include ? "checked" : ""}></td><td class="small">${esc(m.tag)} · ${m.panels} panels</td>
        <td><input type="number" data-bs="s${i}" data-k="area" value="${m.area}" style="width:56px"> m²</td>
        <td><input type="number" data-bs="s${i}" data-k="d" value="${m.d}" style="width:48px"> mm</td></tr>`).join("")}</tbody></table>` : ""}
    ${d.warnings.length ? `<details style="margin-top:6px" ${d.warnings.some((w) => /no drawing lines|scanned|no floor plan/i.test(w)) ? "open" : ""}><summary class="small" style="color:var(--warn);cursor:pointer">⚠ ${d.warnings.length} item(s) to check</summary><ul class="small">${d.warnings.map((w) => `<li>${esc(w)}</li>`).join("")}</ul></details>` : ""}
    ${d.merged.length ? `<details><summary class="small muted" style="cursor:pointer">↺ ${d.merged.length} duplicate(s) merged</summary><ul class="small muted">${d.merged.map((w) => `<li>${esc(w)}</li>`).join("")}</ul></details>` : ""}`;
  const recompute = (r) => { r.total = r.n_members * r.n_each; r.kg = +(r.total * (r.length || 0) / 1000 * r.dia * r.dia / 162.2).toFixed(2); };
  host.querySelectorAll("[data-ri]").forEach((el) => el.addEventListener("change", () => {
    const r = S.rebar[+el.dataset.ri], k = el.dataset.k;
    r[k] = el.type === "checkbox" ? el.checked : el.type === "number" ? Number(el.value) : el.value;
    recompute(r); renderStruct(); build();
  }));
  host.querySelectorAll("[data-rdel]").forEach((el) => el.addEventListener("click", () => { S.rebar.splice(+el.dataset.rdel, 1); renderStruct(); build(); }));
  host.querySelectorAll("[data-bs]").forEach((el) => el.addEventListener("change", () => {
    const t = el.dataset.bs[0], i = +el.dataset.bs.slice(1), m = (t === "b" ? S.beams : S.slabs)[i];
    m[el.dataset.k] = el.type === "checkbox" ? el.checked : Number(el.value); build();
  }));
  host.querySelectorAll("[data-m]").forEach((el) => el.addEventListener("change", () => {
    const t = el.dataset.m[0], i = +el.dataset.m.slice(1), m = (t === "f" ? S.footings : S.columns)[i];
    m[el.dataset.k] = el.type === "checkbox" ? el.checked : Number(el.value); m.count_found = true; build();
  }));
}

async function manual() {
  const p = {};
  ["length", "width", "internal_walls", "doors", "windows", "columns"].forEach((k) => (p[k] = Number($("#bmm-" + k).value)));
  try { const r = await api("/api/beme/manual", p); S.q = r.quantities; S.prims = []; S.fileId = null; renderQ(); renderLayers(); pz.redraw(); build(); } catch (e) { toast(e.message, true); }
}

function fitView() {
  if (S.q && S.q.extents) pz.fit(S.q.extents);
  else pz.redraw();
}

function draw(ctx, pz) {
  ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, pz.w, pz.h);
  if (!S.q) { ctx.fillStyle = "#9aa6bb"; ctx.font = "15px Segoe UI, Arial"; ctx.textAlign = "center"; ctx.fillText("Load a floor plan DXF – walls, openings and rooms are coloured as measured", pz.w / 2, pz.h / 2); return; }
  if (!S.prims.length) {
    ctx.fillStyle = "#66728a"; ctx.font = "14px Segoe UI, Arial"; ctx.textAlign = "center";
    ctx.fillText(`Manual quantities: ${fmt(S.q.gross_floor_area_m2, 1)} m² floor area`, pz.w / 2, pz.h / 2); return;
  }
  const cls = S.q.layers || {};
  // rooms first (filled)
  for (const p of S.prims) {
    if (cls[p.layer] === "room" && p.t === "pl" && p.closed) {
      ctx.beginPath(); p.pts.forEach(([x, y], i) => { const s = pz.toScreen(x, y); i ? ctx.lineTo(...s) : ctx.moveTo(...s); }); ctx.closePath();
      ctx.fillStyle = "rgba(176,122,204,.10)"; ctx.fill();
    }
  }
  drawPrims(ctx, pz, S.prims, { colorBy: (p) => CLASS_COL[cls[p.layer]] || "#9aa6bb" });
  for (const o of S.q.opening_list || []) {
    const [x, y] = pz.toScreen(o.pos[0], o.pos[1]);
    ctx.fillStyle = o.type === "door" ? "#2e7d32" : "#1565c0";
    ctx.beginPath(); ctx.arc(x, y, 5, 0, 7); ctx.fill();
    if (pz.s > 0.03) { ctx.font = "10px Segoe UI, Arial"; ctx.fillText(`${o.type === "door" ? "D" : "W"}${o.width}`, x + 7, y - 4); }
  }
  for (const r of S.q.rooms || []) { /* labels already in drawing */ }
  const lg = $("#bm-legend");
  lg.style.display = "block";
  lg.innerHTML = Object.entries(CLASS_COL).map(([k, c]) => `<span style="display:inline-flex;align-items:center;gap:4px;margin-right:8px"><i style="width:10px;height:10px;background:${c};display:inline-block;border-radius:2px"></i>${k.replace("_", " ")}</span>`).join("");
}

function renderQ() {
  const q = S.q;
  if (!q) { $("#bm-q").innerHTML = ""; return; }
  const op = Object.values(q.openings || {});
  $("#bm-q").innerHTML = `<div class="kpis">
    <div class="kpi"><div class="v">${fmt(q.gross_floor_area_m2, 1)} m²</div><div class="l">Gross floor area</div></div>
    <div class="kpi"><div class="v">${fmt(q.external_wall_centreline_m, 1)} m</div><div class="l">External wall (${q.external_wall_thickness_mm} mm)</div></div>
    <div class="kpi"><div class="v">${fmt(q.internal_wall_centreline_m, 1)} m</div><div class="l">Internal walls (${q.internal_wall_thickness_mm} mm)</div></div>
    <div class="kpi"><div class="v">${op.filter((o) => o.type === "door").reduce((a, o) => a + o.count, 0)} / ${op.filter((o) => o.type === "window").reduce((a, o) => a + o.count, 0)}</div><div class="l">Doors / windows</div></div></div>
    ${(q.rooms || []).length ? `<div class="small">${q.rooms.map((r) => `${esc(r.name)}: <b>${fmt(r.area, 1)} m²</b>`).join(" · ")}</div>` : ""}
    <div class="two" style="margin-top:6px">
      <div class="field" style="grid-template-columns:1fr 70px"><label>Doors</label><input type="number" id="bmq-doors" value="${op.filter((o) => o.type === "door").reduce((a, o) => a + o.count, 0)}"></div>
      <div class="field" style="grid-template-columns:1fr 70px"><label>Windows</label><input type="number" id="bmq-wins" value="${op.filter((o) => o.type === "window").reduce((a, o) => a + o.count, 0)}"></div></div>
    <div class="small muted" style="margin-top:4px">Columns detected: ${q.columns?.count ?? 0} ${q.columns?.sizes?.length ? "(" + q.columns.sizes.join(", ") + ")" : ""}</div>`;
  const setOpen = () => {
    const nd = Number($("#bmq-doors").value) || 0, nw = Number($("#bmq-wins").value) || 0;
    const old = Object.values(S.q.openings || {});
    const dw = (old.find((o) => o.type === "door") || { width: 900 }).width, ww = (old.find((o) => o.type === "window") || { width: 1200 }).width;
    S.q.openings = {};
    if (nd) S.q.openings[`door-${dw}`] = { type: "door", width: dw, count: nd, external: Math.min(1, nd) };
    if (nw) S.q.openings[`window-${ww}`] = { type: "window", width: ww, count: nw, external: nw };
    build();
  };
  $("#bmq-doors").addEventListener("change", setOpen); $("#bmq-wins").addEventListener("change", setOpen);
  $("#bm-statusbar").textContent = S.fileId ? `Measured ${S.prims.length} entities · edit layer classes on the right if anything is mis-classified` : "Manual quantities";
}

function renderLayers() {
  const tb = $("#bm-layers tbody");
  const cls = (S.q && S.q.layers) || {};
  tb.innerHTML = Object.entries(cls).sort().map(([l, c]) => `<tr><td title="${esc(l)}">${esc(l.length > 20 ? l.slice(0, 19) + "…" : l)}</td><td><select data-l="${esc(l)}">${CLASSES.map((x) => `<option value="${x}" ${x === (c || "") ? "selected" : ""}>${x ? x.replace("_", " ") : "– ignore –"}</option>`).join("")}</select></td></tr>`).join("");
  $$("#bm-layers select").forEach((el) => el.addEventListener("change", () => { S.layerMap[el.dataset.l] = el.value || null; }));
}

function body() {
  return { quantities: { ...stripQ(S.q), structural: { rebar: S.rebar, footings: S.footings, columns: S.columns, beams: S.beams, slabs: S.slabs } }, params: readForm($("#bm-params"), PARAMS), prices: S.prices, info: { ...reportInfo(), project: readForm($("#bm-params"), PARAMS).title } };
}
function stripQ(q) { const o = { ...q }; delete o.opening_list; delete o.prims; return o; }

const build = debounce(async () => {
  if (!S.q) return;
  try {
    S.beme = await api("/api/beme/build", body());
    renderSummary();
    ["#bm-pdf", "#bm-xlsx", "#bm-view"].forEach((s) => ($(s).disabled = false));
  } catch (e) { toast(e.message, true); }
}, 200);

function renderSummary() {
  const s = S.beme.summary;
  const mats = S.beme.materials.filter((m) => !m.material.startsWith("  ")).slice(0, 8);
  $("#bm-summary").innerHTML = `
    <div class="kpis"><div class="kpi"><div class="v">${naira(s.total)}</div><div class="l">Grand total (incl. VAT)</div></div>
    <div class="kpi"><div class="v">${naira(s.cost_per_m2)}</div><div class="l">Cost per m²</div></div></div>
    ${s.bills.map((b) => `<div class="total-line"><span>Bill ${b.no} · ${esc(b.title)}</span><b>${naira(b.total)}</b></div>`).join("")}
    <div class="total-line"><span>Contingency ${s.contingency_pct}%</span><span>${naira(s.contingency)}</span></div>
    <div class="total-line"><span>VAT ${s.vat_pct}%</span><span>${naira(s.vat)}</span></div>
    <div class="total-line grand"><span>TOTAL</span><span>${naira(s.total)}</span></div>
    ${S.beme.structural_used && S.beme.structural_used.rebar_rows ? `<div class="small" style="color:var(--ok);margin-top:4px">✓ ${fmt(S.beme.structural_used.rebar_kg_measured, 0)} kg of reinforcement priced from the drawings (other elements estimated by kg/m³)</div>` : `<div class="small muted" style="margin-top:4px">Reinforcement estimated by kg/m³ – load structural drawings to measure it.</div>`}
    <div class="section-title">Key materials</div>
    <table class="grid">${mats.map((m) => `<tr><td>${esc(m.material)}</td><td class="num"><b>${Number(m.qty).toLocaleString()}</b> ${esc(m.unit)}</td></tr>`).join("")}</table>`;
}

function showBills() {
  const b = S.beme; if (!b) return;
  $("#bills-body").innerHTML = b.bills.map((bl) => `<details class="bill" open><summary><span>BILL No. ${bl.no}: ${esc(bl.title)}</span><span>${naira(bl.total)}</span></summary>
    <table class="grid"><thead><tr><th>Item</th><th>Description</th><th>Unit</th><th class="num">Qty</th><th class="num">Rate (₦)</th><th class="num">Amount (₦)</th></tr></thead><tbody>
    ${bl.items.map((i) => `<tr><td>${i.item}</td><td>${esc(i.desc)}</td><td>${i.unit}</td><td class="num">${fmt(i.qty)}</td><td class="num">${fmt(i.rate)}</td><td class="num">${fmt(i.amount)}</td></tr>`).join("")}
    </tbody></table></details>`).join("") +
    `<details class="bill" open><summary><span>SCHEDULE OF MATERIALS</span><span></span></summary><table class="grid"><thead><tr><th>Material</th><th class="num">Qty</th><th>Unit</th><th class="num">Unit price</th><th class="num">Amount</th></tr></thead><tbody>
    ${b.materials.map((m) => `<tr><td>${esc(m.material)}</td><td class="num">${Number(m.qty).toLocaleString()}</td><td>${esc(m.unit)}</td><td class="num">${m.rate ? fmt(m.rate) : ""}</td><td class="num">${m.amount ? fmt(m.amount) : ""}</td></tr>`).join("")}</tbody></table></details>`;
  openModal("#modal-bills");
}
