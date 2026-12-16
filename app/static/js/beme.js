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
const S = { src: null, fileId: null, q: null, prims: [], layerMap: {}, prices: {}, beme: null };
let pz;

export function init() {
  pz = new PanZoom($("#bm-canvas"), draw);
  const drop = $("#bm-drop"), file = $("#bm-file");
  drop.addEventListener("click", () => file.click());
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); loadFile(e.dataTransfer.files[0]); });
  file.addEventListener("change", () => loadFile(file.files[0]));
  $("#bm-sample").addEventListener("click", () => { S.src = { file_id: "sample:house_plan.dxf" }; S.fileId = 1; S.layerMap = {}; measure(); });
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

async function loadFile(f) {
  if (!f) return;
  busy("#bm-busy", true);
  try { S.src = await prepareFile(f); S.fileId = 1; S.layerMap = {}; await measure(); } catch (e) { toast(e.message, true); } finally { busy("#bm-busy", false); }
}

async function measure() {
  if (!S.fileId) return;
  busy("#bm-busy", true);
  try {
    const r = await api("/api/beme/takeoff", { ...S.src, layer_map: S.layerMap });
    S.q = r.quantities; S.prims = r.prims;
    pdfOptions($("#bm-pdfopts"), S.src, S.q.source, measure);
    if (S.q.source && S.q.source.source === "pdf" && !Object.keys(S.q.openings || {}).length) toast("PDF has no door/window blocks – enter the counts in the Take-off panel.");
    renderQ(); renderLayers(); fitView(); build();
  } catch (e) { toast(e.message, true); } finally { busy("#bm-busy", false); }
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
  return { quantities: stripQ(S.q), params: readForm($("#bm-params"), PARAMS), prices: S.prices, info: { ...reportInfo(), project: readForm($("#bm-params"), PARAMS).title } };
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
