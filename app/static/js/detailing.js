import { $, state, api, apiBlob, prepareFile, pdfOptions, ACCEPT_RE, toast, showPdf, download, PanZoom, drawPrims, busy, esc, fmt, onCodeChange, debounce } from "./common.js";

const ROLES = ["outline", "rebar", "dim", "text", "hidden", "centre", "hatch", "default"];
const S = { src: null, fileId: null, name: "", data: null, roles: {}, hidden: new Set(), bbs: [], raw: false };
let pz;

export function init() {
  pz = new PanZoom($("#det-canvas"), draw);
  const drop = $("#det-drop"), file = $("#det-file");
  drop.addEventListener("click", () => file.click());
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); if (e.dataTransfer.files[0]) loadFile(e.dataTransfer.files[0]); });
  file.addEventListener("change", () => file.files[0] && loadFile(file.files[0]));
  $("#det-sample").addEventListener("click", () => { S.src = { file_id: "sample:beam_detail.dxf" }; S.fileId = 1; S.name = "beam_detail.dxf (sample)"; S.roles = {}; S.hidden.clear(); preview(true); });
  const sc = $("#det-scale");
  (state.meta.scales || []).forEach((s) => sc.insertAdjacentHTML("beforeend", `<option value="${s}">1:${s}</option>`));
  $("#det-fit-view").addEventListener("click", () => S.data && pz.fit(S.data.extents));
  $("#det-zin").addEventListener("click", () => zoom(1.25));
  $("#det-zout").addEventListener("click", () => zoom(0.8));
  $("#det-toggle-raw").addEventListener("click", (e) => { S.raw = !S.raw; e.target.classList.toggle("on", S.raw); e.target.textContent = S.raw ? "Show cleaned" : "Show original"; preview(false); });
  ["#det-fillet", "#det-bardia"].forEach((id) => $(id).addEventListener("change", () => preview(false)));
  $("#det-export").addEventListener("click", exportPdf);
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
    S.src = await prepareFile(f); S.fileId = 1; S.name = f.name; S.roles = {}; S.hidden.clear();
    await preview(true);
  } catch (e) { toast(e.message, true); } finally { busy("#det-busy", false); }
}

async function preview(refit) {
  if (!S.fileId) return;
  busy("#det-busy", true);
  try {
    const d = await api("/api/dxf/preview", { ...S.src, layer_roles: S.roles, code: state.code,
      fillet: !S.raw && $("#det-fillet").checked, bar_dia: Number($("#det-bardia").value) });
    S.data = d;
    pdfOptions($("#det-pdfopts"), S.src, d.source, () => preview(true));
    if (refit || !S.bbs.length) S.bbs = d.bbs || [];
    renderLayers(); renderIssues(); renderBBS();
    $("#det-fileinfo").innerHTML = `<b>${esc(S.name)}</b><br>${d.count} entities · ${Object.keys(d.layers).length} layers · ${d.source && d.source.source === "pdf" ? "from PDF" : S.src.kind === "dwg" ? "from DWG" : "DXF " + esc(d.dxfversion)}` +
      (d.filleted ? `<br><span class="pill ok">${d.filleted} bars redrawn to ${state.code === "BS" ? "BS 8666" : "EN 1992 Tab. 8.1N"} radii</span>` : "");
    $("#det-export").disabled = false;
    if (refit) pz.fit(d.extents); else pz.redraw();
  } catch (e) { toast(e.message, true); } finally { busy("#det-busy", false); }
}

function draw(ctx, pz) {
  ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, pz.w, pz.h);
  if (!S.data) {
    ctx.fillStyle = "#9aa6bb"; ctx.font = "15px Segoe UI, Arial"; ctx.textAlign = "center";
    ctx.fillText("Drop a DXF on the left – preview appears here", pz.w / 2, pz.h / 2);
    return;
  }
  drawPrims(ctx, pz, S.data.prims.filter((p) => !S.hidden.has(p.layer)));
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
    tr.innerHTML = `<td><input type="checkbox" ${S.hidden.has(name) ? "" : "checked"}></td><td title="${esc(name)}">${esc(name.length > 22 ? name.slice(0, 21) + "…" : name)}</td>
      <td><select>${ROLES.map((r) => `<option ${r === l.role ? "selected" : ""}>${r}</option>`).join("")}</select></td>`;
    tr.querySelector("input").addEventListener("change", (e) => { e.target.checked ? S.hidden.delete(name) : S.hidden.add(name); pz.redraw(); });
    tr.querySelector("select").addEventListener("change", (e) => { S.roles[name] = e.target.value; preview(false); });
    tb.appendChild(tr);
  });
}

function renderIssues() {
  const ul = $("#det-issues-list");
  const iss = S.data.issues || [];
  ul.innerHTML = iss.length ? iss.map((s) => `<li>${esc(s)}</li>`).join("") :
    `<li style="color:var(--ok)">✓ No bar-mark conflicts found (${(S.data.marks || []).length} marks read).</li>`;
}

function renderBBS() {
  const tb = $("#det-bbs-table tbody"); tb.innerHTML = "";
  const shapes = Object.keys(state.meta.shape_codes);
  S.bbs.forEach((r, i) => {
    const tr = document.createElement("tr");
    const num = (k, w = 52) => `<input type="number" data-k="${k}" value="${r[k] ?? 0}" style="width:${w}px">`;
    tr.innerHTML = `<td><input type="text" data-k="mark" value="${esc(r.mark)}" style="width:38px"></td>
      <td><select data-k="dia">${[6, 8, 10, 12, 16, 20, 25, 32, 40].map((d) => `<option ${+r.dia === d ? "selected" : ""}>${d}</option>`).join("")}</select></td>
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

async function exportPdf() {
  if (!S.fileId) return;
  const btn = $("#det-export"); btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> Composing sheet…';
  try {
    const p = state.project;
    const title = { ...p, drawing: $("#det-title").value, sheet_no: $("#det-no").value, revision: $("#det-rev").value, status: $("#det-status").value };
    const blob = await apiBlob("/api/dxf/export", {
      ...S.src, code: state.code, title, layer_roles: S.roles, hidden_layers: [...S.hidden], bbs: S.bbs,
      options: { sheet: $("#det-sheet").value, scale: $("#det-scale").value, mono: $("#det-mono").checked, fit_text: $("#det-fit").checked,
        fillet: $("#det-fillet").checked, dims: $("#det-dims").checked, bbs: $("#det-bbs").checked, issues: $("#det-issues").checked,
        bar_dia: Number($("#det-bardia").value) },
    });
    showPdf(blob, `${title.sheet_no} – ${title.drawing}`, `${title.sheet_no}_${title.drawing.replace(/\W+/g, "_")}.pdf`);
  } catch (e) { toast(e.message, true); } finally { btn.disabled = false; btn.textContent = "Generate PDF for approval"; }
}
