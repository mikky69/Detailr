import { $, $$, state, api, apiBlob, toast, showPdf, buildForm, readForm, esc, fmt, utilColor, onCodeChange, debounce, reportInfo, setCode } from "./common.js";
import * as rebar3d from "./rebar3d.js";
import { mFocus } from "./common.js";

const steelOpts = (fams) => () => fams.flatMap((f) => (state.meta.steel[f] || []).map((n) => [n, n]));
const conc = () => state.meta.concrete_grades.map((g) => [g, state.code === "BS" ? `${g} (fcu ${g.split("/")[1]})` : g]);
const tgr = () => state.meta.timber_grades;
const defConc = () => (state.code === "BS" ? "C25/30" : "C30/37");
// bar size picker: blank = let the design choose
const barOpts = (sizes = [10, 12, 16, 20, 25, 32]) => () => [["", "Auto (design chooses)"], ...sizes.map((d) => [String(d), `${state.code === "BS" ? "Y" : "H"}${d}`])];
const num = (k, label, def, unit, step) => ({ k, label, def, unit, type: "num", step });
const sel = (k, label, opts, def, extra = {}) => ({ k, label, type: "sel", opts, def, ...extra });

const ELEMENTS = [
  { grp: "Structural steel", items: [
    { id: "steel-member", icon: "Ⅰ", name: "Beam / column (UB, UC, SHS…)", fields: [
      sel("section", "Section", steelOpts(["UB", "UC", "PFC", "SHS", "CHS", "EA"]), "UB 457x191x67"), sel("grade", "Steel grade", ["S275", "S355"], "S275"),
      num("L", "Member length", 6, "m"), num("Ly", "Buckling length y-y", 6, "m"), num("Lz", "Buckling length z-z", 6, "m"), num("L_LT", "LTB length (0 = restrained)", 6, "m"),
      num("N", "Axial force (− compression)", 0, "kN"), num("My", "Major-axis moment", 200, "kN·m"), num("Mz", "Minor-axis moment", 0, "kN·m"), num("Vy", "Shear force", 100, "kN"),
      num("defl_mm", "SLS deflection (from analysis)", 0, "mm"), num("defl_limit", "Deflection limit span/", 360), { k: "destabilising", label: "Destabilising load (top flange)", type: "bool", def: false }], opt: "UB" },
    { id: "purlin", icon: "⫽", name: "Purlin (cold-formed / angle)", fields: [
      sel("family", "Purlin type", [["Z", "Lipped Z (cold-formed)"], ["C", "Lipped C (cold-formed)"], ["ANGLE", "Angle (BS empirical)"], ["CHS", "CHS (BS empirical)"], ["SHS", "SHS/RHS (BS empirical)"]], "Z"),
      sel("section", "Section", () => [["auto", "Auto – lightest passing"], ...steelOpts(["Purlin-Z", "Purlin-C", "EA", "CHS", "SHS"])()], "auto"),
      num("span", "Span (rafter spacing)", 6, "m"), num("spacing", "Purlin spacing", 1.2, "m"), num("slope_deg", "Roof slope", 10, "°"),
      num("dead", "Dead load (sheeting + services)", 0.15, "kN/m²"), num("imposed", "Imposed roof load", 0.75, "kN/m²"), num("wind_uplift", "Wind uplift (suction)", 0.8, "kN/m²"),
      num("py", "Cold-formed yield fy", 390, "N/mm²"), num("sag_rods", "Rows of sag rods", 1), { k: "continuous", label: "Continuous over rafters (sleeved)", type: "bool", def: false }] },
    { id: "truss-member", icon: "△", name: "Truss member", fields: [
      sel("section", "Section", steelOpts(["EA", "SHS", "CHS", "UC"]), "L 70x70x7"), sel("grade", "Grade", ["S275", "S355"], "S275"),
      num("L", "Length (node to node)", 2.0, "m"), num("N", "Axial force (− compression)", -60, "kN"), { k: "chord", label: "Chord member (k = 0.85)", type: "bool", def: false },
      { k: "discontinuous", label: "Single-angle discontinuous strut", type: "bool", def: true }] },
    { id: "bolt-group", icon: "⁘", name: "Bolted connection", fields: [
      sel("grade", "Bolt grade", ["4.6", "8.8", "10.9"], "8.8"), sel("dia", "Bolt size M", [12, 16, 20, 22, 24, 27, 30], 20, { numeric: true }),
      num("rows", "Rows", 3), num("cols", "Columns", 1), num("pitch", "Pitch", 70, "mm"), num("gauge", "Gauge", 90, "mm"), num("e1", "End distance e1", 40, "mm"), num("e2", "Edge distance e2", 40, "mm"),
      num("V", "Shear force", 150, "kN"), num("ecc", "Eccentricity", 0, "mm"), num("N_t", "Tension (total)", 0, "kN"), num("plate_t", "Thinnest ply", 10, "mm"),
      sel("plate_grade", "Plate grade", ["S275", "S355"], "S275"), num("shear_planes", "Shear planes", 1)] },
    { id: "fin-plate", icon: "⊟", name: "Fin-plate shear connection", fields: [
      num("V", "End shear", 120, "kN"), sel("dia", "Bolt size M", [16, 20, 24], 20, { numeric: true }), num("rows", "Bolt rows", 3), num("plate_t", "Plate thickness", 10, "mm"),
      num("beam_tw", "Beam web thickness", 8.5, "mm"), num("weld", "Fillet weld leg", 6, "mm"), num("ecc", "Bolt line eccentricity", 50, "mm"), sel("plate_grade", "Grade", ["S275", "S355"], "S275")] },
    { id: "fillet-weld", icon: "⌇", name: "Fillet weld", fields: [
      num("size", "Leg length s", 6, "mm"), num("length", "Length of each run", 200, "mm"), num("sides", "Number of runs", 2), num("F", "Force", 150, "kN"), num("ecc", "Eccentricity (in plane)", 0, "mm"), sel("grade", "Parent grade", ["S275", "S355"], "S275")] },
    { id: "base-plate", icon: "▭", name: "Column base plate", fields: [
      sel("section", "Column", steelOpts(["UC", "UB", "SHS"]), "UC 203x203x46"), num("N", "Axial load (ULS)", 800, "kN"), num("fcu", "Foundation concrete fcu", 30, "N/mm²"), sel("plate_grade", "Plate grade", ["S275", "S355"], "S275")] },
    { id: "roof-sheeting", icon: "⌒", name: "Roofing sheet", fields: [
      sel("profile", "Profile", () => state.meta.sheet_profiles, state.meta?.sheet_profiles?.[0]), num("purlin_spacing", "Purlin spacing", 1.2, "m"),
      num("dead", "Sheet self-weight", 0.05, "kN/m²"), num("imposed", "Imposed load", 0.75, "kN/m²"), num("wind_suction", "Wind suction", 0.8, "kN/m²"), num("slope_deg", "Slope", 10, "°"),
      num("roof_length", "Roof length (along eaves)", 12, "m"), num("rafter_length", "Plan length of slope", 6, "m")] },
  ] },
  { grp: "Reinforced concrete", items: [
    { id: "rc-beam", icon: "▬", name: "Beam", fields: [
      num("b", "Width b", 300, "mm"), num("h", "Depth h", 600, "mm"), num("cover", "Cover", 30, "mm"), num("link", "Link Ø", 10, "mm"), sel("grade", "Concrete", conc, defConc),
      num("fy", "Steel fy (blank = code default)", null, "N/mm²"), num("M_sag", "Sagging moment", 200, "kN·m"), num("M_hog", "Hogging moment", 0, "kN·m"), num("V", "Shear force", 150, "kN"),
      num("span", "Span (cantilever: projection)", 6, "m"), sel("support", "Support condition", [["ss", "Simply supported"], ["cont", "Continuous (end span)"], ["int", "Interior span"], ["cant", "Cantilever"], ["line", "Continuous beam with overhangs (spans below)"]], "ss"),
      { k: "spans", label: "Spans left → right (continuous beam)", type: "text", def: "6, 6", help: "e.g. 5, 6.5, 5 – used when support = Continuous beam with overhangs" },
      num("oh_left", "Left overhang (0 = none)", 0, "m"), num("oh_right", "Right overhang (0 = none)", 0, "m"),
      { type: "title", label: "Bars – blank = auto. Layer 2 sits inside layer 1 (T2 under T1, B2 above B1)" },
      sel("top_dia", "Top layer 1 (T1) size", barOpts(), ""), num("top_n", "T1 number", null, "no."),
      sel("top2_dia", "Top layer 2 (T2) size", barOpts(), ""), num("top2_n", "T2 number (0 = no 2nd layer)", null, "no."),
      sel("bot_dia", "Bottom layer 1 (B1) size", barOpts(), ""), num("bot_n", "B1 number", null, "no."),
      sel("bot2_dia", "Bottom layer 2 (B2) size", barOpts(), ""), num("bot2_n", "B2 number (0 = no 2nd layer)", null, "no."),
      { k: "auto", label: "Auto-design: try every bar size, number, 2nd layer and link until it passes", type: "bool", def: true },
      { type: "title", label: "Loads (optional – if given, M and V are worked out for you)" },
      num("gk", "Dead UDL gk incl. self-weight", null, "kN/m"), num("qk", "Imposed UDL qk", null, "kN/m"),
      num("Pg", "Dead point load (mid-span / cantilever or overhang tip)", null, "kN"), num("Pq", "Imposed point load", null, "kN"),
      { k: "pt", label: "Show post-tensioning option", type: "bool", def: false },
      num("bf", "Flange width (T-beam, optional)", null, "mm"), num("hf", "Flange depth", null, "mm")], sketch: "beam" },
    { id: "rc-slab", icon: "▤", name: "Slab", fields: [
      num("lx", "Short span lx", 4, "m"), num("ly", "Long span ly", 6, "m"), num("h", "Thickness", 175, "mm"), num("cover", "Cover", 25, "mm"), sel("grade", "Concrete", conc, defConc),
      num("gk", "Dead load gk (incl. self-weight)", 5.0, "kN/m²"), num("qk", "Imposed qk", 2.5, "kN/m²"), sel("support", "Edges", [["ss", "Simply supported"], ["cont", "Continuous"], ["cant", "Cantilever (balcony / canopy)"]], "ss"), num("continuous_spans", "No. of continuous spans (one-way)", 1),
      sel("bar_dia", "Main bar size", barOpts([10, 12, 16, 20]), "")] },
    { id: "rc-column", icon: "▮", name: "Column", fields: [
      num("b", "Width b", 300, "mm"), num("h", "Depth h", 300, "mm"), num("cover", "Cover", 35, "mm"), num("link", "Link Ø", 8, "mm"), sel("grade", "Concrete", conc, defConc),
      num("N", "Axial load", 1200, "kN"), num("Mx", "Moment about x (lever h)", 40, "kN·m"), num("My", "Moment about y (lever b)", 20, "kN·m"),
      num("lex", "Effective length lex", 3.0, "m"), num("ley", "Effective length ley", 3.0, "m"), { k: "braced", label: "Braced column", type: "bool", def: true },
      sel("main_dia", "Main bar size", barOpts([12, 16, 20, 25, 32]), "")], sketch: "column" },
    { id: "pad-footing", icon: "▣", name: "Pad footing", fields: [
      num("col_b", "Column b", 300, "mm"), num("col_h", "Column h", 300, "mm"), num("Gk", "Dead load Gk", 600, "kN"), num("Qk", "Imposed load Qk", 300, "kN"), num("M", "Moment (service)", 0, "kN·m"),
      num("q_allow", "Allowable bearing pressure", 150, "kN/m²"), num("h", "Depth (blank = auto)", null, "mm"), sel("grade", "Concrete", conc, defConc), num("cover", "Cover", 50, "mm"), num("ratio", "Length/width ratio", 1.0),
      sel("bar_dia", "Bar size", barOpts([12, 16, 20, 25]), "")], sketch: "pad" },
    { id: "strip-footing", icon: "═", name: "Strip footing", fields: [
      num("wall_t", "Wall thickness", 225, "mm"), num("Gk", "Dead load Gk", 60, "kN/m"), num("Qk", "Imposed load Qk", 20, "kN/m"), num("q_allow", "Allowable bearing", 100, "kN/m²"),
      sel("grade", "Concrete", conc, "C25/30"), num("cover", "Cover", 50, "mm"), num("h", "Thickness (blank = auto)", null, "mm"),
      sel("bar_dia", "Bar size", barOpts([10, 12, 16]), "")] },
    { id: "foundation-advisor", icon: "?", name: "Foundation type advisor", fields: [
      num("N_col_kN", "Typical column load (service)", 800, "kN"), num("q_allow", "Allowable bearing pressure", 150, "kN/m²"), num("grid_x", "Column grid X", 5, "m"), num("grid_y", "Column grid Y", 5, "m"), num("n_cols", "Number of columns", 12)] },
  ] },
  { grp: "Timber", items: [
    { id: "timber-beam", icon: "▭", name: "Joist / beam", fields: [
      num("b", "Breadth b", 75, "mm"), num("h", "Depth h", 225, "mm"), sel("grade", "Strength class", tgr, "C24"), num("span", "Span", 4, "m"),
      num("gk", "Dead UDL gk", 1.0, "kN/m"), num("qk", "Imposed UDL qk", 1.5, "kN/m"), sel("duration", "Load duration", ["permanent", "long", "medium", "short"], "medium"),
      { k: "load_sharing", label: "Load-sharing system (≥4 at ≤610 mm)", type: "bool", def: false }, num("bearing", "Bearing length", 100, "mm"), num("service_class", "Service class", 1)] },
    { id: "timber-column", icon: "▯", name: "Post / column", fields: [
      num("b", "b", 100, "mm"), num("h", "h", 100, "mm"), sel("grade", "Strength class", tgr, "C24"), num("L", "Height", 2.7, "m"), num("k_eff", "Effective length factor", 1.0),
      num("N", "Axial load", 20, "kN"), num("M", "Moment", 0, "kN·m"), sel("duration", "Load duration", ["permanent", "long", "medium", "short"], "medium")] },
  ] },
  { grp: "Composite / floors", items: [
    { id: "composite-beam", icon: "⊤", name: "Composite / non-composite beam", fields: [
      { k: "composite", label: "Composite action (shear studs)", type: "bool", def: true }, sel("section", "Steel beam", steelOpts(["UB"]), "UB 406x178x54"), sel("grade", "Grade", ["S275", "S355"], "S275"),
      num("span", "Span", 9, "m"), num("spacing", "Beam spacing", 3, "m"), num("slab_h", "Overall slab depth", 130, "mm"), num("deck_h", "Deck profile height (0 = solid)", 50, "mm"),
      num("rib_spacing", "Rib spacing", 300, "mm"), num("rib_width", "Mean rib width", 150, "mm"), sel("grade_c", "Concrete", conc, defConc), num("stud_d", "Stud diameter", 19, "mm"), num("stud_h", "Stud height", 100, "mm"),
      num("studs_per_rib", "Studs per rib", 1), num("gk", "Superimposed dead (excl. beam)", 3.5, "kN/m²"), num("qk", "Imposed", 4.0, "kN/m²"), num("construction_q", "Construction load", 0.75, "kN/m²")] },
  ] },
];

const S = { el: null, values: {}, last: null, pkg: [], member: {} };

export function init() {
  const host = $("#ds-list");
  host.innerHTML = ELEMENTS.map((g) => `<div class="grp">${g.grp}</div>` + g.items.map((it) => `<button data-id="${it.id}"><span style="width:18px;text-align:center">${it.icon}</span>${it.name}</button>`).join("")).join("");
  host.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => { select(b.dataset.id); mFocus("view-design", 1); }));
  $("#ds-run").addEventListener("click", () => { run(); mFocus("view-design", 2); });
  $("#ds-ask-go").addEventListener("click", ask);
  $("#ds-ask-text").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(); } });
  $$("#ds-ask .ask-ex button").forEach((b) => b.addEventListener("click", () => { $("#ds-ask-text").value = b.dataset.ex; ask(); }));
  $("#ds-opt").addEventListener("click", optimise);
  $("#ds-add").addEventListener("click", () => { if (S.last) { S.pkg.push(S.last); renderPkg(); toast("Added to calculation package"); } });
  $("#ds-clear").addEventListener("click", () => { S.pkg = []; renderPkg(); });
  $("#ds-pdf").addEventListener("click", pdf);
  onCodeChange(() => S.el && run());
  select("steel-member");
}

function find(id) { for (const g of ELEMENTS) for (const it of g.items) if (it.id === id) return it; }

// ---------------------------------------------------------------- detail drawings (PDF / DXF)
const DETAILABLE = new Set(["rc-beam", "rc-column", "pad-footing", "rc-slab", "strip-footing"]);
async function detailDrawing(r, fmt, btn) {
  const label = btn.textContent; btn.disabled = true; btn.innerHTML = `<span class="spinner"></span> ${fmt === "dxf" ? "Writing DXF…" : "Drawing…"}`;
  try {
    const p = state.project;
    const body = { result: r, fmt, code: state.code, member: S.member[r.element] || undefined,
      title: { firm: p.firm, project: p.project, client: p.client, job_no: p.job_no, drawn_by: p.drawn_by, checked_by: p.checked_by,
               date: p.date, logo: p.logo || "", sheet_no: "D-01", revision: "A", status: "FOR APPROVAL" } };
    const res = await fetch("/api/design-detail", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!res.ok) { let m = res.statusText; try { m = (await res.json()).detail || m; } catch (_) {} throw new Error(m); }
    const blob = await res.blob();
    const cd = res.headers.get("content-disposition") || "";
    const fname = (/filename="([^"]+)"/.exec(cd) || [])[1] || `detail.${fmt}`;
    if (fmt === "pdf") showPdf(blob, "Detail drawing", fname);
    else { const u = URL.createObjectURL(blob); const a = document.createElement("a"); a.href = u; a.download = fname; document.body.appendChild(a); a.click(); a.remove();
           toast("DXF saved – open in AutoCAD / BricsCAD (Save As DWG if needed)"); }
  } catch (e) { toast(e.message, true); }
  finally { btn.disabled = false; btn.textContent = label; }
}

// ---------------------------------------------------------------- design from a typed request
async function ask() {
  const text = $("#ds-ask-text").value.trim();
  if (!text) { $("#ds-ask-text").focus(); return; }
  const btn = $("#ds-ask-go"); btn.disabled = true; btn.innerHTML = '<span class="spinner"></span>';
  try {
    const r = await api("/api/design-prompt", { text, code: state.code });
    if (r.code && r.code !== state.code) setCode(r.code);
    const el = r.form_element || r.element;
    if (!find(el)) throw new Error("That element can't be designed from a prompt yet.");
    S.values[el] = { ...(S.values[el] || {}), ...r.form_params };
    select(el);
    mFocus("view-design", 2);
    const chip = (t, cls) => `<span class="chip ${cls}">${esc(t)}</span>`;
    $("#ds-ask-out").innerHTML = `<div class="ask-res">
      <div><b>Understood</b> ${r.understood.map((t) => chip(t, "ok")).join("")}</div>
      ${r.assumed.length ? `<div><b>Assumed</b> ${r.assumed.map((t) => chip(t, "warn")).join("")}</div>` : ""}
      ${r.warnings.length ? `<div>${r.warnings.map((t) => chip("⚠ " + t, "bad")).join("")}</div>` : ""}
      ${r.section ? `<div><b>Lightest passing section:</b> ${esc(r.section)}</div>` : ""}
      <div class="small muted">All values are now in the form on the left – change any of them and the design updates.</div></div>`;
  } catch (e) { toast(e.message, true); } finally { btn.disabled = false; btn.textContent = "Design it"; }
}

function select(id) {
  S.el = find(id);
  $$("#ds-list button").forEach((b) => b.classList.toggle("on", b.dataset.id === id));
  $("#ds-form-title").textContent = S.el.name;
  $("#ds-opt").style.display = S.el.opt ? "" : "none";
  buildForm($("#ds-form"), S.el.fields, S.values[id] || {}, debounce(() => run(), 300));
  run();
}

function params() {
  const v = readForm($("#ds-form"), S.el.fields);
  S.values[S.el.id] = v;
  const out = { code: state.code };
  for (const [k, x] of Object.entries(v)) if (x !== null && x !== "") out[k] = x;
  if (S.el.id === "foundation-advisor") delete out.code;
  return out;
}

async function run() {
  if (!S.el) return;
  try {
    const r = await api("/api/design/" + S.el.id, params());
    S.last = r.checks ? r : null;
    render(r);
  } catch (e) { $("#ds-result").innerHTML = `<div class="card" style="border-color:var(--bad)"><b style="color:var(--bad)">Cannot compute:</b> ${esc(e.message)}</div>`; }
}

async function optimise() {
  const p = params();
  try {
    const r = await api("/api/design/steel-optimise", { ...p, family: S.el.opt, section: undefined });
    if (!r.section) { toast("No section in the family passes these forces.", true); return; }
    const el = $('#ds-form [data-k="section"]'); el.value = r.section;
    toast(`Lightest passing section: ${r.section} (${fmt(r.mass, 1)} kg/m)`);
    run();
  } catch (e) { toast(e.message, true); }
}

function render(r) {
  const host = $("#ds-result");
  if (!r.checks) { // advisor
    host.innerHTML = `<div class="res-head"><h2>${esc(r.recommendation)}</h2></div><div class="card">${esc(r.reason)}<br><span class="muted">Pad side ≈ ${fmt(r.pad_side_m)} m · plan coverage ${fmt(r.coverage * 100, 0)}%</span></div>`;
    return;
  }
  const pt = (r.outputs || {}).post_tensioning;
  const ptCard = pt ? `<div class="card" style="border-color:#b9d3f5;background:#f5f9ff"><h4>Post-tensioning option (preliminary)</h4>
    <div style="font-size:15px"><b>${pt.n_strands} × 15.2 mm strands</b> · P<sub>eff</sub> ≈ ${fmt(pt.P_req_kN, 0)} kN required</div>
    <div class="small" style="margin-top:4px">Balancing ${fmt(pt.w_balanced_kNm, 2)} kN/m with drape e = ${pt.e_mm} mm ·
      ${fmt(pt.P_eff_per_strand_kN, 0)} kN effective per strand (after ~20 % losses) · mean precompression ${fmt(pt.precompression_Nmm2, 2)} N/mm²</div>
    ${(pt.notes || []).map((n) => `<div class="small" style="color:#8a5a00;margin-top:3px">• ${esc(n)}</div>`).join("")}
    <div class="small muted" style="margin-top:4px">The rebars above remain as the bonded / ULS steel. Final PT design by a PT specialist.</div></div>` : "";
  const outputs = Object.entries(r.outputs || {}).filter(([k]) => !["post_tensioning", "envelope", "analysis", "arrangement"].includes(k)).map(([k, v]) => {
    let txt = v;
    if (v && typeof v === "object") txt = Object.entries(v).map(([a, b]) => `<b>${esc(a)}</b>: ${esc(b && typeof b === "object" ? (b.label ?? JSON.stringify(b)) : (typeof b === "number" ? fmt(b, b % 1 ? 2 : 0) : b))}`).join("<br>");
    else if (typeof v === "number") txt = fmt(v, v % 1 ? 2 : 0);
    return `<div style="margin-bottom:6px"><span class="muted small">${esc(k.replace(/_/g, " "))}</span><br>${typeof txt === "string" && txt.includes("<b>") ? txt : esc(txt)}</div>`;
  }).join("");
  host.innerHTML = `
    <div class="res-head"><h2>${esc(r.title)}</h2><span class="pill ${r.ok ? "ok" : "bad"}" style="font-size:13px">${r.status} · ${r.util.toFixed(2)}</span>
      <span class="pill info">${r.code === "BS" ? "British Standards" : "Eurocode + UK NA"}</span></div>
    <div class="two">
      <div>
        <div class="card"><h4>Code checks</h4>
        ${r.checks.map((c) => `<div style="display:grid;grid-template-columns:1fr 110px 120px 48px;gap:8px;align-items:center;padding:5px 0;border-bottom:1px solid #f0f2f6">
          <div><div>${esc(c.name)}</div><div class="small muted">${esc(c.clause)}${c.note ? " · " + esc(c.note) : ""}</div></div>
          <div class="small" style="text-align:right">${fmt(c.demand)} / ${fmt(c.capacity)} ${esc(c.unit)}</div>
          <div class="ubar"><i style="width:${Math.min(c.util, 1) * 100}%;background:${utilColor(c.util)}"></i></div>
          <b style="text-align:right;color:${utilColor(c.util)}">${c.util.toFixed(2)}</b></div>`).join("")}
        </div>
        ${(r.warnings || []).map((w) => `<div class="card" style="border-color:#f3c3c3;background:#fff7f7;color:#8a1c1c">⚠ ${esc(w)}</div>`).join("")}
      </div>
      <div>
        ${rebar3d.has3d(r) ? `<div class="card"><h4>3D reinforcement</h4><div id="ds-3d"></div></div>` : ""}
        ${arrCard(r)}
        ${sketch(r) ? `<div class="card"><h4>Section</h4><div class="sketch">${sketch(r)}</div></div>` : ""}
        ${outputs ? `<div class="card"><h4>Result / detailing</h4>${outputs}</div>` : ""}
        ${ptCard}
        ${DETAILABLE.has(r.element) ? `<div class="card"><h4>Detail drawing</h4>
          <div class="small muted" style="margin-bottom:8px">Standard RC detail to BS 8666 – ${r.element === "pad-footing" || r.element === "rc-slab" ? "plan" : "elevation"}, sections, bar marks, dimensions, title block and bar bending schedule.</div>
          <div class="btn-row"><button class="btn primary" id="ds-detail-pdf">📐 Detail drawing (PDF)</button><button class="btn" id="ds-detail-dxf">⬇ DXF for CAD</button></div>
          <div class="field" style="margin-top:8px"><label>Member mark</label><input type="text" id="ds-member" value="${esc(S.member[r.element] || "")}" placeholder="${{ "rc-beam": "B1", "rc-column": "C1", "pad-footing": "F1", "rc-slab": "S1", "strip-footing": "SF1" }[r.element]}"></div></div>` : ""}
      </div>
    </div>
    ${envCard(r)}
    <div class="card"><h4>Calculation</h4><div class="steps">${r.steps.map(esc).join("\n")}</div></div>`;
  if (rebar3d.has3d(r)) rebar3d.show($("#ds-3d"), r).catch((e) => console.warn("3D view", e));
  if (DETAILABLE.has(r.element)) {
    $("#ds-member").addEventListener("change", (e) => (S.member[r.element] = e.target.value.trim()));
    $("#ds-detail-pdf").addEventListener("click", (e) => detailDrawing(r, "pdf", e.currentTarget));
    $("#ds-detail-dxf").addEventListener("click", (e) => detailDrawing(r, "dxf", e.currentTarget));
  }
}

// ------------------------------------------------------------------ sketches
function sketch(r) {
  const inp = r.inputs || {};
  if (r.element === "steel-member" || r.element === "purlin" || r.element === "base-plate") return steelSketch(inp.section || (r.outputs || {}).section);
  if (r.element === "rc-beam") { const d = r.outputs.detail || {}; return rcSketch(inp.b, inp.h, inp.cover || 30, d.bottom, d.top, d.links, d.top_layers, d.bot_layers); }
  if (r.element === "rc-column") { const d = r.outputs.detail || {}; return d.main ? colSketch(inp.b, inp.h, d.main, d.links) : ""; }
  if (r.element === "pad-footing") { const d = r.outputs.detail || {}; return padSketch(d); }
  return "";
}
function steelSketch(name) {
  if (!name) return "";
  const m = name.match(/(\d+)x(\d+)/); if (!m) return "";
  const isHollow = /SHS|CHS/.test(name), isAngle = /^L /.test(name);
  const W = 220, H = 220;
  if (isHollow) return `<svg width="${W}" height="${H}"><rect x="50" y="50" width="120" height="120" rx="${/CHS/.test(name) ? 60 : 10}" fill="#dfe6f2" stroke="#1b3a6b" stroke-width="2"/><rect x="62" y="62" width="96" height="96" rx="${/CHS/.test(name) ? 48 : 6}" fill="#fafbfe" stroke="#1b3a6b"/><text x="110" y="200" text-anchor="middle" font-size="12">${esc(name)}</text></svg>`;
  if (isAngle) return `<svg width="${W}" height="${H}"><path d="M60 40 v130 h110 v-16 h-94 v-114 z" fill="#dfe6f2" stroke="#1b3a6b" stroke-width="2"/><text x="110" y="205" text-anchor="middle" font-size="12">${esc(name)}</text></svg>`;
  const h = +m[1], b = +m[2], s = 150 / Math.max(h, b), hh = h * s, bb = b * s, tf = Math.max(6, hh * 0.06), tw = Math.max(4, bb * 0.05);
  const x0 = (W - bb) / 2, y0 = (H - hh) / 2 - 8;
  return `<svg width="${W}" height="${H}"><path d="M${x0} ${y0} h${bb} v${tf} h${-(bb - tw) / 2} v${hh - 2 * tf} h${(bb - tw) / 2} v${tf} h${-bb} v${-tf} h${(bb - tw) / 2} v${-(hh - 2 * tf)} h${-(bb - tw) / 2} z" fill="#dfe6f2" stroke="#1b3a6b" stroke-width="2"/>
    <text x="${W / 2}" y="${H - 6}" text-anchor="middle" font-size="12">${esc(name)}</text></svg>`;
}
function barsFrom(label) { const m = String(label || "").match(/(\d+)\s*[YHT]?(\d+)/); return m ? { n: +m[1], d: +m[2] } : null; }
function rcSketch(b, h, cover, bottom, top, links, topL, botL) {
  const s = 180 / Math.max(b, h), W = b * s, H = h * s, x0 = 20, y0 = 14, c = cover * s;
  const lay = (L, lab) => (L && L.length ? L.map(([n, d]) => ({ n, d })) : [barsFrom(lab)].filter(Boolean));
  const tl = lay(topL, top), bl = lay(botL, bottom);
  const lk = 10 * s;
  const row = (bars, y, col) => Array.from({ length: bars.n }, (_, i) => { const r = Math.max(3, bars.d * s / 2), w = W - 2 * c - 2 * lk - 2 * r; const x = x0 + c + lk + r + (bars.n > 1 ? i * w / (bars.n - 1) : w / 2); return `<circle cx="${x}" cy="${y}" r="${r}" fill="${col}"/>`; }).join("");
  const yOf = (L, k, top_) => { const d1 = L[0].d * s, r = L[k].d * s / 2; const off = c + lk + (k ? d1 + Math.max(25 * s, d1) + r : d1 / 2); return top_ ? y0 + off : y0 + H - off; };
  const tag = (t, y) => `<text x="${x0 + W + 10}" y="${y}" font-size="12">${esc(t)}</text>`;
  return `<svg width="${W + 170}" height="${H + 30}"><rect x="${x0}" y="${y0}" width="${W}" height="${H}" fill="#e9edf3" stroke="#1b2433" stroke-width="2"/>
    <rect x="${x0 + c}" y="${y0 + c}" width="${W - 2 * c}" height="${H - 2 * c}" rx="5" fill="none" stroke="#2e7d32" stroke-width="1.6"/>
    ${tl.map((L, k) => row(L, yOf(tl, k, true), "#1565c0")).join("")}${bl.map((L, k) => row(L, yOf(bl, k, false), "#c62828")).join("")}
    ${tl.map((L, k) => tag(`T${k + 1}: ${L.n}${state.code === "BS" ? "Y" : "H"}${L.d}`, yOf(tl, k, true) + 4)).join("")}
    ${bl.map((L, k) => tag(`B${k + 1}: ${L.n}${state.code === "BS" ? "Y" : "H"}${L.d}`, yOf(bl, k, false) + 4)).join("")}
    ${tag(links || "", y0 + H / 2)}
    <text x="${x0 + W / 2}" y="${y0 + H + 16}" font-size="11" text-anchor="middle">${b} × ${h}</text></svg>`;
}
function arrCard(r) {
  const a = (r.outputs || {}).arrangement; if (!a) return "";
  const cell = (k, v) => `<div style="padding:6px 8px;border:1px solid #e3e8f0;border-radius:6px"><span class="muted small">${k}</span><br><b>${esc(v || "–")}</b></div>`;
  return `<div class="card"><h4>Bar arrangement ${r.ok ? "" : '<span class="pill bad">closest found</span>'}</h4>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px">${cell("T1 top, outer", a.T1)}${cell("T2 top, inner", a.T2)}${cell("B2 bottom, inner", a.B2)}${cell("B1 bottom, outer", a.B1)}</div>
    <div class="small muted" style="margin-top:6px">Main steel ≈ ${fmt(a.steel_kg_per_m, 1)} kg/m${(r.outputs.h_required_mm ? ` · passes at h = ${r.outputs.h_required_mm} mm` : "")}</div></div>`;
}
function envCard(r) {
  const e = (r.outputs || {}).envelope; if (!e) return "";
  const W = 760, H = 230, pad = 34, mid = 118;
  const X = (x) => pad + (x - e.x0) / (e.x1 - e.x0) * (W - 2 * pad);
  const Mabs = Math.max(1e-6, ...e.Mmax.map(Math.abs), ...e.Mmin.map(Math.abs));
  const Y = (m) => mid + m / Mabs * 80;           // sagging drawn below the beam (engineering convention)
  const path = (arr) => e.x.map((x, i) => `${i ? "L" : "M"}${X(x).toFixed(1)} ${Y(arr[i]).toFixed(1)}`).join(" ");
  const iMax = e.Mmax.indexOf(Math.max(...e.Mmax)), iMin = e.Mmin.indexOf(Math.min(...e.Mmin));
  const segs = ((r.outputs.analysis || {}).segments || []);
  let sn = 0; const rows = segs.map((sg) => `<tr><td>${sg.kind === "span" ? "Span " + (++sn) : (sg.side === "oh_l" ? "Left overhang" : "Right overhang")}</td><td>${fmt(sg.L, 2)} m</td><td>${fmt(sg.kind === "span" ? sg.M_sag : sg.M_hog, 1)} kN·m ${sg.kind === "span" ? "sagging" : "hogging at root"}</td><td>${fmt(sg.V, 1)} kN</td></tr>`).join("");
  return `<div class="card"><h4>Bending moment envelope (ULS, pattern loading)</h4>
    <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto">
      <line x1="${X(e.x0)}" y1="${mid}" x2="${X(e.x1)}" y2="${mid}" stroke="#1b2433" stroke-width="3"/>
      ${e.supports.map((x) => `<path d="M${X(x)} ${mid + 2} l-8 13 h16 z" fill="#8d96a3"/>`).join("")}
      <path d="${path(e.Mmax)} L${X(e.x1)} ${mid} L${X(e.x0)} ${mid} Z" fill="rgba(198,40,40,.14)" stroke="#c62828" stroke-width="1.6"/>
      <path d="${path(e.Mmin)} L${X(e.x1)} ${mid} L${X(e.x0)} ${mid} Z" fill="rgba(21,101,192,.14)" stroke="#1565c0" stroke-width="1.6"/>
      <text x="${X(e.x[iMax])}" y="${Y(e.Mmax[iMax]) + 14}" font-size="12" text-anchor="middle" fill="#c62828">+${fmt(e.Mmax[iMax], 1)}</text>
      <text x="${X(e.x[iMin])}" y="${Y(e.Mmin[iMin]) - 6}" font-size="12" text-anchor="middle" fill="#1565c0">${fmt(e.Mmin[iMin], 1)}</text>
      <text x="${pad}" y="${H - 6}" font-size="11" fill="#5b6475">Red: sagging (bottom bars) · Blue: hogging (top bars) · kN·m</text>
    </svg>
    ${rows ? `<table class="tbl small" style="width:100%;margin-top:6px"><tr><th>Part</th><th>Length</th><th>Design moment</th><th>Max shear</th></tr>${rows}</table>` : ""}</div>`;
}
function colSketch(b, h, main, links) {
  const s = 170 / Math.max(b, h), W = b * s, H = h * s, x0 = 20, y0 = 12, c = 40 * s, bars = barsFrom(main);
  let pts = [];
  if (bars) {
    const n = bars.n, per = n <= 4 ? 2 : Math.floor((n - 4) / 4) + 2, rem = n - 2 * per;
    for (let i = 0; i < per; i++) { const x = x0 + c + i * (W - 2 * c) / (per - 1); pts.push([x, y0 + c], [x, y0 + H - c]); }
    for (let i = 1; i <= rem / 2; i++) { const y = y0 + c + i * (H - 2 * c) / (rem / 2 + 1); pts.push([x0 + c, y], [x0 + W - c, y]); }
  }
  return `<svg width="${W + 130}" height="${H + 30}"><rect x="${x0}" y="${y0}" width="${W}" height="${H}" fill="#e9edf3" stroke="#1b2433" stroke-width="2"/>
    <rect x="${x0 + c - 6}" y="${y0 + c - 6}" width="${W - 2 * c + 12}" height="${H - 2 * c + 12}" rx="5" fill="none" stroke="#c62828" stroke-width="1.6"/>
    ${pts.map(([x, y]) => `<circle cx="${x}" cy="${y}" r="${Math.max(3.5, bars.d * s / 2)}" fill="#c62828"/>`).join("")}
    <text x="${x0 + W + 10}" y="${y0 + 18}" font-size="12">${esc(main)}</text><text x="${x0 + W + 10}" y="${y0 + 36}" font-size="12">${esc(links)}</text>
    <text x="${x0 + W / 2}" y="${y0 + H + 16}" font-size="11" text-anchor="middle">${b} × ${h}</text></svg>`;
}
function padSketch(d) {
  if (!d.B) return "";
  const s = 220 / d.D, W = d.B * s, H = d.h * s * 1.5;
  return `<svg width="${W + 40}" height="${H + 90}"><rect x="20" y="40" width="${W}" height="${H}" fill="#e9edf3" stroke="#1b2433" stroke-width="2"/>
    <rect x="${20 + W / 2 - 15}" y="0" width="30" height="40" fill="#cfd8e6" stroke="#1b2433"/>
    <line x1="30" x2="${10 + W}" y1="${40 + H - 8}" y2="${40 + H - 8}" stroke="#c62828" stroke-width="3" stroke-dasharray="2 5"/>
    <text x="${20 + W / 2}" y="${60 + H}" font-size="12" text-anchor="middle">${d.B} × ${d.D} × ${d.h} mm</text>
    <text x="${20 + W / 2}" y="${78 + H}" font-size="12" text-anchor="middle" fill="#c62828">${esc(d.bars)}</text></svg>`;
}

function renderPkg() {
  $("#ds-pkg-count").textContent = S.pkg.length;
  $("#ds-pkg").innerHTML = S.pkg.map((r, i) => `<div style="display:flex;justify-content:space-between;padding:3px 0;border-bottom:1px solid #eef1f6"><span>${i + 1}. ${esc(r.title)}</span><span class="pill ${r.ok ? "ok" : "bad"}">${r.util.toFixed(2)}</span></div>`).join("") || '<span class="muted">Empty – add checked elements</span>';
}

async function pdf() {
  const results = S.pkg.length ? S.pkg : S.last ? [S.last] : [];
  if (!results.length) { toast("Nothing to print yet."); return; }
  try { showPdf(await apiBlob("/api/design-report", { results, info: reportInfo() }), "Structural calculations", "calculations.pdf"); } catch (e) { toast(e.message, true); }
}
