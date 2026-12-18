import { mountLogo, mFocus } from "./common.js";
import { $, $$, state, api, apiBlob, prepareFile, pdfOptions, ACCEPT_RE, toast, showPdf, download, PanZoom, drawPrims, busy, esc, fmt, onCodeChange, debounce } from "./common.js";

const ROLES = ["outline", "rebar", "dim", "text", "hidden", "centre", "hatch", "default"];
const S = { src: null, fileId: null, name: "", data: null, roles: {}, hidden: new Set(), colors: {}, bbs: [], raw: false };
let pz;

export function init() {
  pz = new PanZoom($("#det-canvas"), draw);
  const drop = $("#det-drop"), file = $("#det-file");
  drop.addEventListener("click", () => file.click());
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); if (e.dataTransfer.files[0]) loadFile(e.dataTransfer.files[0]); });
  file.addEventListener("change", () => { const f = file.files[0]; file.value = ""; if (f) loadFile(f); });
  $("#det-sample").addEventListener("click", () => { S.src = { file_id: "sample:beam_detail.dxf" }; S.fileId = 1; S.name = "beam_detail.dxf (sample)"; S.roles = {}; S.hidden.clear(); S.colors = {}; preview(true); });
  $("#det-sample-prota").addEventListener("click", () => { S.src = { file_id: "sample:prota_style.dxf" }; S.fileId = 1; S.name = "prota_style.dxf (sample)"; S.roles = {}; S.hidden.clear(); S.colors = {}; S.mode = "layout"; preview(true); });
  $("#det-sample-set").addEventListener("click", () => { S.src = { file_id: "sample:drawing_set.pdf", pdf_page: 6 }; S.fileId = 1; S.name = "drawing_set.pdf (sample)"; S.roles = {}; S.hidden.clear(); S.colors = {}; preview(true); });
  const sc = $("#det-scale");
  (state.meta.scales || []).forEach((s) => sc.insertAdjacentHTML("beforeend", `<option value="${s}">1:${s}</option>`));
  $("#det-fit-view").addEventListener("click", () => S.data && fitView());
  $("#det-zin").addEventListener("click", () => zoom(1.25));
  $("#det-zout").addEventListener("click", () => zoom(0.8));
  $("#det-toggle-raw").addEventListener("click", (e) => { S.raw = !S.raw; e.target.classList.toggle("on", S.raw); e.target.textContent = S.raw ? "Show cleaned" : "Show original"; preview(false); });
  ["#det-fillet", "#det-bardia", "#det-autofix"].forEach((id) => $(id).addEventListener("change", () => preview(false)));
  $("#det-export").addEventListener("click", () => exportPdf("pdf"));
  $("#det-export-dxf").addEventListener("click", () => exportPdf("dxf"));
  $("#det-bbs-add").addEventListener("click", () => { S.bbs.push({ member: "", mark: String(S.bbs.length + 1).padStart(2, "0"), type: state.code === "EC" ? "H" : "Y", dia: 12, n_members: 1, n_each: 1, shape: "00", A: 1000, B: 0, C: 0, D: 0, E: 0, length: 0 }); recalc(); });
  $("#det-bbs-recalc").addEventListener("click", () => recalc(true));
  $("#det-bbs-xlsx").addEventListener("click", async () => { try { download(await apiBlob("/api/bbs/xlsx", S.bbs), "bar_bending_schedule.xlsx"); } catch (e) { toast(e.message, true); } });
  onCodeChange(() => S.fileId && preview(false));
  pz.onMove = ([x, y]) => { if (S.data) $("#det-status-bar").textContent = `${S.name} · ${S.data.count} entities · x ${fmt(x, 0)}  y ${fmt(y, 0)} mm`; };
}

function zoom(f) { pz.s *= f; pz.ox = pz.w / 2 - (pz.w / 2 - pz.ox) * f; pz.oy = pz.h / 2 - (pz.h / 2 - pz.oy) * f; pz.redraw(); }

async function loadFile(f) {
  if (!ACCEPT_RE.test(f.name)) { toast("Please choose a DWG, DXF or PDF drawing.", true); return; }
  busy("#det-busy", true);
  try {
    S.src = await prepareFile(f); S.fileId = 1; S.name = f.name; S.roles = {}; S.hidden.clear(); S.colors = {};
    await preview(true);
  } catch (e) { toast(e.message, true); } finally { busy("#det-busy", false); }
}

async function preview(refit) {
  if (!S.fileId) return;
  busy("#det-busy", true);
  try {
    const d = await api("/api/dxf/preview", { ...S.src, layer_roles: S.roles, code: state.code,
      relayout: $("#det-relayout").checked, sheet: $("#det-sheet").value,
      fillet: !S.raw && $("#det-fillet").checked, autofix: !S.raw && $("#det-autofix").checked, bar_dia: Number($("#det-bardia").value) });
    S.data = d;
    pdfOptions($("#det-pdfopts"), S.src, d.source, () => preview(true));
    $("#det-allpages-row").style.display = d.source && d.source.pages > 1 ? "flex" : "none";
    if (refit || !S.bbs.length) S.bbs = d.bbs || [];
    renderLayers(); renderIssues(); renderBBS(); renderLayout();
    $("#det-status-bar").textContent = `${S.name || "Drawing"} · ${S.data.count} entities` + (S.data.layout && S.data.layout.views ? ` · ${S.data.layout.views.length} views on ${S.data.layout.sheets} × ${S.data.layout.sheet}` : "");
    $("#det-fileinfo").innerHTML = `<b>${esc(S.name)}</b><br>${d.count} entities · ${Object.keys(d.layers).length} layers · ${d.source && d.source.source === "pdf" ? "from PDF" : S.src.kind === "dwg" ? "from DWG" : "DXF " + esc(d.dxfversion)}` +
      "";
    $("#det-export").disabled = false; $("#det-export-dxf").disabled = false;
    if (refit) { mFocus("view-detailing", 1); requestAnimationFrame(() => fitView()); } else pz.redraw();
  } catch (e) { toast(e.message, true); } finally { busy("#det-busy", false); }
}

const showLayout = () => S.data && S.data.layout_prims && S.mode !== "model" && $("#det-relayout").checked;

function fitView() {
  if (showLayout()) {
    let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    for (const p of S.data.layout_prims) if (p.layer === "_sheet" && p.pts) for (const [x, y] of p.pts) { x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y); }
    pz.fit([x0, y0, x1, y1]);
  } else pz.fit(S.data.extents);
}

function renderLayout() {
  const L = S.data.layout, ok = L && L.views && S.data.layout_prims;
  $("#det-viewmode").style.display = ok ? "" : "none";
  $("#det-layout-box").style.display = ok && $("#det-relayout").checked ? "" : "none";
  $("#det-relayout-row").style.display = S.data.source && S.data.source.source === "pdf" ? "none" : "";
  if (!ok) return;
  $("#det-layout-sum").textContent = `${L.views.length} views · ${L.sheets} × ${L.sheet}` + (L.frames_removed ? " · exported frame removed" : "");
  $("#det-layout tbody").innerHTML = L.views.map((v) => `<tr><td title="${esc(v.title)}">${esc(v.title.length > 18 ? v.title.slice(0, 17) + "…" : v.title)}</td><td>${esc(v.kind)}</td><td><b>${esc(v.scale)}</b></td>
    <td class="small muted">${v.enlarged ? "×" + v.enlarged + " enlarged" : v.kind === "notes" || v.kind === "table" ? "–" : "true size"}</td></tr>`).join("");
  if (L.harvested && L.harvested.drawing && $("#det-title").value === "Reinforcement details") $("#det-title").value = L.harvested.drawing;
}

function draw(ctx, pz) {
  ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, pz.w, pz.h);
  if (!S.data) {
    ctx.fillStyle = "#9aa6bb"; ctx.font = "15px Segoe UI, Arial"; ctx.textAlign = "center";
    ctx.fillText("Drop a DXF on the left – preview appears here", pz.w / 2, pz.h / 2);
    return;
  }
  const mono = $("#det-mono").checked;
  if (showLayout()) {   // the re-laid-out sheet, in paper millimetres
    ctx.fillStyle = "#eef1f6"; ctx.fillRect(0, 0, pz.w, pz.h);
    for (const p of S.data.layout_prims) if (p.layer === "_sheet" && p.pts && p.hex === "#9aa5b6") {
      const [ax, ay] = pz.toScreen(p.pts[0][0], p.pts[2][1]), [bx, by] = pz.toScreen(p.pts[2][0], p.pts[0][1]);
      ctx.fillStyle = "#fff"; ctx.fillRect(ax, ay, bx - ax, by - ay);
    }
    drawPrims(ctx, pz, S.data.layout_prims.filter((p) => !S.hidden.has(p.layer)).map((p) => S.colors[p.layer] ? { ...p, hex: S.colors[p.layer] } : p), { byLayer: true, mono });
    return;
  }
  drawPrims(ctx, pz, S.data.prims.filter((p) => !S.hidden.has(p.layer)).map((p) => S.colors[p.layer] ? { ...p, hex: S.colors[p.layer] } : p),
    { byLayer: true, mono });
  for (const it of (S.data.review || {}).issues || []) {
    if (!it.pos || !(it.severity === "error" || it.severity === "warning")) continue;
    const [sx, sy] = pz.toScreen(it.pos[0], it.pos[1]);
    ctx.strokeStyle = it.severity === "error" ? "#c62828" : "#e08a00"; ctx.lineWidth = S.flash === it.n ? 3 : 1.5;
    ctx.setLineDash([5, 3]); ctx.beginPath(); ctx.arc(sx, sy, 26, 0, 7); ctx.stroke(); ctx.setLineDash([]);
    ctx.fillStyle = ctx.strokeStyle; ctx.beginPath(); ctx.arc(sx + 20, sy - 20, 9, 0, 7); ctx.fill();
    ctx.fillStyle = "#fff"; ctx.font = "bold 10px Segoe UI, Arial"; ctx.textAlign = "center"; ctx.fillText(it.n, sx + 20, sy - 16.5);
  }
  // highlight bar marks
  ctx.strokeStyle = "rgba(242,165,65,.9)"; ctx.lineWidth = 1.5;
  for (const m of S.data.marks || []) {
    const [sx, sy] = pz.toScreen(m.pos[0], m.pos[1]);
    ctx.strokeRect(sx - 3, sy - 14, Math.max(40, m.text.length * 7), 18);
  }
}

function renderLayers() {
  const tb = $("#det-layers tbody"); tb.innerHTML = "";
  Object.entries(S.data.layers).sort().forEach(([name, l]) => {
    const tr = document.createElement("tr");
    const hex = S.colors[name] || l.hex || "#333333";
    tr.innerHTML = `<td><input type="checkbox" ${S.hidden.has(name) ? "" : "checked"}></td>
      <td><input type="color" class="swatch" value="${hex}" title="Layer colour – click to change"></td><td title="${esc(name)}">${esc(name.length > 20 ? name.slice(0, 19) + "…" : name)}</td>
      <td><select>${ROLES.map((r) => `<option ${r === l.role ? "selected" : ""}>${r}</option>`).join("")}</select></td>`;
    tr.querySelector(".swatch").addEventListener("input", (e) => { S.colors[name] = e.target.value; pz.redraw(); });
    tr.querySelector("input").addEventListener("change", (e) => { e.target.checked ? S.hidden.delete(name) : S.hidden.add(name); pz.redraw(); });
    tr.querySelector("select").addEventListener("change", (e) => { S.roles[name] = e.target.value; preview(false); });
    tb.appendChild(tr);
  });
}

const SEV = { error: ["ACTION", "bad", "⛔"], warning: ["CHECK", "warn", "⚠"], fixed: ["CORRECTED", "ok", "✓"], info: ["NOTE", "info", "ℹ"] };
function renderIssues() {
  const rv = S.data.review || { issues: [], counts: {} };
  const c = rv.counts || {};
  $("#det-rev-counts").innerHTML = `${c.fixed ? `<span class="pill ok">${c.fixed} fixed</span> ` : ""}${c.error ? `<span class="pill bad">${c.error} action</span> ` : ""}${c.warning ? `<span class="pill warn">${c.warning} check</span>` : ""}`;
  const host = $("#det-issues-list");
  if (!rv.issues.length) { host.innerHTML = `<div style="color:var(--ok)">✓ No problems found (${(S.data.marks || []).length} bar marks read).</div>`; return; }
  host.innerHTML = rv.issues.map((i) => `<div class="card" style="padding:7px 9px;margin-bottom:6px;cursor:${i.pos ? "pointer" : "default"}" data-n="${i.n}">
      <div style="display:flex;gap:6px;align-items:center"><span class="pill ${SEV[i.severity][1]}">${i.n} · ${SEV[i.severity][0]}</span><b style="font-size:12px">${esc(i.title)}</b></div>
      ${i.detail ? `<div class="muted" style="margin-top:3px">${esc(i.detail)}</div>` : ""}${i.clause ? `<div style="margin-top:2px;color:var(--navy2)">${esc(i.clause)}</div>` : ""}</div>`).join("");
  host.querySelectorAll("[data-n]").forEach((el) => el.addEventListener("click", () => {
    const it = rv.issues.find((x) => x.n === +el.dataset.n); if (!it || !it.pos) return;
    const r = 1500; pz.fit([it.pos[0] - r, it.pos[1] - r, it.pos[0] + r, it.pos[1] + r]); S.flash = it.n; pz.redraw();
  }));
}

function renderBBS() {
  const tb = $("#det-bbs-table tbody"); tb.innerHTML = "";
  const shapes = Object.keys(state.meta.shape_codes);
  S.bbs.forEach((r, i) => {
    const tr = document.createElement("tr");
    const num = (k, w = 52) => `<input type="number" data-k="${k}" value="${r[k] ?? 0}" style="width:${w}px">`;
    tr.innerHTML = `<td><input type="text" data-k="mark" value="${esc(r.mark)}" style="width:38px"></td>
      <td><select data-k="dia">${[...new Set([6, 8, 10, 12, 16, 20, 25, 32, 40, +r.dia])].map((d) => `<option ${+r.dia === d ? "selected" : ""}>${d}</option>`).join("")}</select></td>
      <td>${num("n_each", 44)}</td><td>${num("n_members", 38)}</td>
      <td><select data-k="shape" title="${esc(state.meta.shape_codes[r.shape] || "")}">${shapes.map((s) => `<option ${s === r.shape ? "selected" : ""}>${s}</option>`).join("")}</select></td>
      <td>${num("A")}</td><td>${num("B", 46)}</td><td>${num("C", 46)}</td>
      <td class="num">${fmt(r.length, 0)}</td><td class="num">${fmt(r.kg, 1)}</td><td><button class="btn small" data-del title="Delete row">✕</button></td>`;
    tr.querySelector("[data-del]").addEventListener("click", () => { S.bbs.splice(i, 1); renderBBS(); });
    tr.querySelectorAll("[data-k]").forEach((el) => el.addEventListener("change", () => {
      const k = el.dataset.k; r[k] = el.type === "number" || k === "dia" ? Number(el.value) : el.value;
      if (["shape", "A", "B", "C", "dia"].includes(k)) r.recalc = true;
      recalc();
    }));
    tb.appendChild(tr);
  });
  summary();
}

function summary() {
  const by = {};
  let tot = 0;
  S.bbs.forEach((r) => { by[r.dia] = (by[r.dia] || 0) + (r.kg || 0); tot += r.kg || 0; });
  const L = state.code === "EC" ? "H" : "Y";
  $("#det-bbs-sum").innerHTML = S.bbs.length ? `<b>Total ${fmt(tot, 1)} kg</b> · ` + Object.entries(by).map(([d, kg]) => `${L}${d}: ${fmt(kg, 1)} kg`).join(" · ") : "<span class='muted'>No bar marks found – add rows manually.</span>";
}

const recalc = debounce(async (all = false) => {
  try {
    const rows = S.bbs.map((r) => ({ ...r, recalc: all || r.recalc }));
    const res = await api("/api/bbs/recalc", rows.map((r) => (r.recalc ? r : { ...r, recalc: false })));
    S.bbs = res.rows.map((r) => ({ ...r, recalc: false }));
    renderBBS();
  } catch (e) { toast(e.message, true); }
}, 250);

function exportBody() {
  const p = state.project;
  const title = { ...p, drawing: $("#det-title").value, sheet_no: $("#det-no").value, revision: $("#det-rev").value, status: $("#det-status").value };
  return {
    title,
    body: {
      ...S.src, code: state.code, title, layer_roles: S.roles, hidden_layers: [...S.hidden], layer_colors: S.colors, bbs: S.bbs,
      options: { relayout: $("#det-relayout").checked, sheet: $("#det-sheet").value, scale: $("#det-scale").value, mono: $("#det-mono").checked, fit_text: $("#det-fit").checked,
        fillet: $("#det-fillet").checked, autofix: $("#det-autofix").checked, dims: $("#det-dims").checked, bbs: $("#det-bbs").checked, issues: $("#det-issues").checked,
        all_pages: $("#det-allpages-row").style.display !== "none" && $("#det-allpages").checked,
        bar_dia: Number($("#det-bardia").value) },
    },
  };
}

function expStatus(html, kind = "") {
  const el = $("#det-export-status");
  el.className = "export-status " + kind; el.innerHTML = html; el.style.display = html ? "" : "none";
}

async function exportPdf(fmt) {
  if (!S.fileId) { toast("Load a drawing first", true); return; }
  const dxf = fmt === "dxf";
  const btn = dxf ? $("#det-export-dxf") : $("#det-export"); const label = btn.textContent;
  btn.disabled = true; btn.innerHTML = `<span class="spinner"></span> ${dxf ? "Writing DXF…" : "Composing sheet…"}`;
  const { title, body } = exportBody();
  if (dxf) body.options.format = "dxf";
  const filename = `${title.sheet_no || "drawing"}_${(title.drawing || "").replace(/\W+/g, "_")}.${dxf ? "dxf" : "pdf"}`;
  const t0 = Date.now();
  const tick = setInterval(() => expStatus(`⏳ Composing the PDF on the server… ${Math.round((Date.now() - t0) / 1000)} s`), 1000);
  expStatus("⏳ Composing the PDF on the server…");
  const ctl = new AbortController(); const guard = setTimeout(() => ctl.abort(), 290000);
  try {
    const r = await fetch("/api/dxf/export", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal: ctl.signal });
    if (!r.ok) {
      let msg = `${r.status} ${r.statusText}`;
      try { const j = await r.json(); msg = j.detail || msg; } catch (_) { try { msg = (await r.text()).slice(0, 300) || msg; } catch (__) {} }
      if (r.status === 413 && !/PDF is/.test(msg)) msg = "The drawing or the PDF is too large for the online server (4.5 MB limit). Export fewer pages at a time.";
      throw new Error(msg);
    }
    const blob = await r.blob();
    if (!blob.size) throw new Error("The server sent back an empty file.");
    let url;
    if (dxf) {
      url = URL.createObjectURL(blob);
      const a = document.createElement("a"); a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
      toast(`DXF saved – open it in AutoCAD, BricsCAD or ProtaStructure (Save As DWG if you need a .dwg)`);
    } else {
      if (blob.type.indexOf("pdf") < 0) throw new Error("The server did not send a PDF back.");
      showPdf(blob, `${title.sheet_no} – ${title.drawing}`, filename);
      url = $("#pdf-open").href;
    }
    expStatus(`✔ <b>Saved:</b> ${esc(filename)} (${(blob.size / 1048576).toFixed(2)} MB) · ${dxf ? "" : `<a href="${url}" target="_blank" rel="noopener">Open</a> · `}
      <a href="${url}" download="${esc(filename)}">Download again</a> · <a href="#" data-direct="${dxf ? "dxf" : "pdf"}">Didn't save? Direct download</a>`, "ok");
  } catch (e) {
    const msg = e.name === "AbortError" ? "The server took longer than 5 minutes – export fewer pages at a time." : e.message;
    expStatus(`✖ <b>${dxf ? "DXF" : "PDF"} not created:</b> ${esc(msg)}<br><a href="#" data-direct="${dxf ? "dxf" : "pdf"}">Try direct download</a> · <a href="#" data-retry="${dxf ? "dxf" : "pdf"}">Try again</a>`, "bad");
    toast(msg, true);
  } finally {
    clearInterval(tick); clearTimeout(guard);
    btn.disabled = false; btn.textContent = label;
  }
}

// The browser saves the file itself: an ordinary form post to a hidden frame (no script download).
function directDownload(fmt) {
  const { body } = exportBody();
  if (fmt === "dxf") body.options.format = "dxf";
  let fr = $("#det-dl-frame");
  if (!fr) { fr = document.createElement("iframe"); fr.id = "det-dl-frame"; fr.name = "det-dl-frame"; fr.style.display = "none"; document.body.appendChild(fr); }
  const f = document.createElement("form");
  f.method = "POST"; f.action = "/api/dxf/export-direct"; f.target = "det-dl-frame"; f.enctype = "multipart/form-data";
  const i = document.createElement("textarea"); i.name = "payload"; i.value = JSON.stringify(body); f.appendChild(i);
  document.body.appendChild(f); f.submit(); f.remove();
  expStatus("⏳ Your browser is downloading the PDF directly – watch its download bar…", "");
  fr.onload = () => {   // a download does not replace the frame; an error page does
    try { const t = fr.contentDocument && fr.contentDocument.body && fr.contentDocument.body.innerText;
      if (t) { let m = t; try { m = JSON.parse(t).detail || t; } catch (_) {} expStatus(`✖ <b>PDF not created:</b> ${esc(m)}`, "bad"); } } catch (_) {}
  };
}

$("#det-mono").addEventListener("change", () => pz.redraw());
$$("#det-viewmode button").forEach((b) => b.addEventListener("click", () => {
  S.mode = b.dataset.m; $$("#det-viewmode button").forEach((x) => x.classList.toggle("on", x === b)); fitView();
}));
$("#det-relayout").addEventListener("change", () => { renderLayout(); fitView(); });
$("#det-sheet").addEventListener("change", () => S.fileId && $("#det-relayout").checked && preview(false).then(() => fitView()));

mountLogo($("#det-logo"), { compact: true });
$("#det-edit-tb").addEventListener("click", () => $("#btn-project").click());

$("#det-export-status").addEventListener("click", (e) => {
  if (e.target.matches("[data-direct]")) { e.preventDefault(); directDownload(e.target.dataset.direct); }
  if (e.target.matches("[data-retry]")) { e.preventDefault(); exportPdf(e.target.dataset.retry); }
});
