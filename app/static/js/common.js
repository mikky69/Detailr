// Shared helpers: API calls, state, toasts, PDF viewer, pan/zoom canvas, form builder.
export const $ = (s, el = document) => el.querySelector(s);
export const $$ = (s, el = document) => [...el.querySelectorAll(s)];

export const state = {
  code: localStorage.getItem("detailr.code") || "BS",
  meta: null,
  project: JSON.parse(localStorage.getItem("detailr.project") || "null") || {
    firm: "Your Engineering Firm", firm_address: "", project: "Project name", client: "", job_no: "",
    drawn_by: "", checked_by: "", approved_by: "", date: new Date().toISOString().slice(0, 10), accent: "#1b3a6b",
  },
  listeners: [],
};
export function onCodeChange(fn) { state.listeners.push(fn); }
export function setCode(c) {
  state.code = c; localStorage.setItem("detailr.code", c);
  document.querySelectorAll("#codeswitch button").forEach((x) => x.classList.toggle("active", x.dataset.code === c));
  state.listeners.forEach((f) => f(c));
}
export function saveProject() { localStorage.setItem("detailr.project", JSON.stringify(state.project)); }
export function reportInfo() {
  const p = state.project;
  return { firm: p.firm, project: p.project, job_no: p.job_no, by: p.drawn_by, checked: p.checked_by, date: p.date, logo: p.logo || "" };
}

let toastTimer;
export function toast(msg, err = false) {
  const t = $("#toast");
  t.textContent = msg; t.className = "toast on" + (err ? " err" : "");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => (t.className = "toast"), err ? 5000 : 2600);
}

async function handle(r) {
  if (!r.ok) {
    if (r.status === 413) throw new Error("Request too large for the server (drawing too big). Purge/split the DXF or run Detailr locally.");
    if (r.status === 504) throw new Error("The server took too long (timeout). Try a smaller model or drawing.");
    let msg = r.statusText;
    try { const j = await r.json(); msg = j.detail || JSON.stringify(j); } catch (_) {}
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return r;
}
export async function api(path, body, method) {
  const opt = { method: method || (body === undefined ? "GET" : "POST"), headers: {} };
  if (body instanceof FormData) opt.body = body;
  else if (body !== undefined) { opt.body = JSON.stringify(body); opt.headers["Content-Type"] = "application/json"; }
  const r = await handle(await fetch(path, opt));
  return r.json();
}
export async function apiBlob(path, body) {
  const r = await handle(await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }));
  return r.blob();
}
export async function upload(path, file, extra = {}) { // legacy (local server only)
  const fd = new FormData(); fd.append("file", file);
  Object.entries(extra).forEach(([k, v]) => fd.append(k, v));
  return api(path, fd);
}

export function showPdf(blob, title, filename) {
  const url = URL.createObjectURL(blob);
  $("#pdf-title").textContent = title;
  $("#pdf-frame").src = url;
  const a = $("#pdf-download"); a.href = url; a.download = filename;
  openModal("#modal-pdf");
}
export function download(blob, filename) {
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = filename;
  document.body.appendChild(a); a.click(); a.remove();
}
export function openModal(sel) { $(sel).classList.add("on"); }
export function closeModals() { $$(".modal-bg").forEach((m) => m.classList.remove("on")); }

export function busy(sel, on) { const el = $(sel); if (el) el.classList.toggle("on", !!on); }
export const fmt = (v, d = 2) => (v === null || v === undefined || isNaN(v) ? "–" : Number(v).toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d }));
export const naira = (v) => "₦" + fmt(v, 2);
export function utilColor(u) {
  if (u === undefined || u === null) return "#7a869a";
  const stops = [[0, [31, 138, 76]], [0.5, [124, 195, 90]], [0.75, [224, 192, 0]], [0.95, [224, 154, 0]], [1.0, [198, 40, 40]]];
  u = Math.max(0, Math.min(1.05, u));
  for (let i = 1; i < stops.length; i++) {
    if (u <= stops[i][0]) {
      const [u0, c0] = stops[i - 1], [u1, c1] = stops[i], t = (u - u0) / (u1 - u0);
      return `rgb(${c0.map((c, k) => Math.round(c + (c1[k] - c) * t)).join(",")})`;
    }
  }
  return "rgb(198,40,40)";
}
export const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// ------------------------------------------------------------ pan/zoom canvas
export class PanZoom {
  constructor(canvas, draw, { yUp = true } = {}) {
    this.c = canvas; this.ctx = canvas.getContext("2d"); this.draw = draw; this.yUp = yUp;
    this.s = 1; this.ox = 0; this.oy = 0; this.dragging = false; this.panEnabled = true;
    this.onClick = null; this.onMove = null; this.onDragNode = null;
    const ro = new ResizeObserver(() => this.resize()); ro.observe(canvas);
    canvas.addEventListener("wheel", (e) => {
      e.preventDefault();
      const r = canvas.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top;
      const [wx, wy] = this.toWorld(mx, my);
      const f = Math.exp(-e.deltaY * 0.0015);
      this.s *= f;
      this.ox = mx - wx * this.s; this.oy = this.yUp ? my + wy * this.s : my - wy * this.s;
      this.redraw();
    }, { passive: false });
    let down = null;
    canvas.addEventListener("mousedown", (e) => {
      const r = canvas.getBoundingClientRect();
      down = { x: e.clientX, y: e.clientY, ox: this.ox, oy: this.oy, mx: e.clientX - r.left, my: e.clientY - r.top, moved: false, btn: e.button };
      if (this.onDown) this.onDown(this.toWorld(down.mx, down.my), e, down);
    });
    window.addEventListener("mousemove", (e) => {
      const r = canvas.getBoundingClientRect();
      const mx = e.clientX - r.left, my = e.clientY - r.top;
      if (down) {
        const dx = e.clientX - down.x, dy = e.clientY - down.y;
        if (Math.abs(dx) + Math.abs(dy) > 3) down.moved = true;
        if (down.drag) { down.drag(this.toWorld(mx, my)); return; }
        if (down.moved && this.panEnabled) { this.ox = down.ox + dx; this.oy = down.oy + dy; this.redraw(); }
      } else if (e.target === canvas && this.onMove) this.onMove(this.toWorld(mx, my), e);
    });
    window.addEventListener("mouseup", (e) => {
      if (!down) return;
      const d = down; down = null;
      if (d.drag && d.dragEnd) d.dragEnd();
      if (!d.moved && this.onClick && e.target === canvas) this.onClick(this.toWorld(d.mx, d.my), e);
    });
    canvas.addEventListener("contextmenu", (e) => e.preventDefault());
  }
  resize() {
    const dpr = window.devicePixelRatio || 1, r = this.c.getBoundingClientRect();
    if (!r.width) return;
    this.c.width = r.width * dpr; this.c.height = r.height * dpr; this.dpr = dpr; this.w = r.width; this.h = r.height;
    this.redraw();
  }
  toScreen(x, y) { return [this.ox + x * this.s, this.yUp ? this.oy - y * this.s : this.oy + y * this.s]; }
  toWorld(sx, sy) { return [(sx - this.ox) / this.s, this.yUp ? (this.oy - sy) / this.s : (sy - this.oy) / this.s]; }
  fit(ext, pad = 40) {
    if (!ext || !this.w) return;
    const [x0, y0, x1, y1] = ext, w = Math.max(x1 - x0, 1e-6), h = Math.max(y1 - y0, 1e-6);
    this.s = Math.min((this.w - 2 * pad) / w, (this.h - 2 * pad - 40) / h);
    this.ox = (this.w - w * this.s) / 2 - x0 * this.s;
    this.oy = this.yUp ? (this.h + 30 + h * this.s) / 2 + y0 * this.s : (this.h - h * this.s) / 2 - y0 * this.s;
    this.redraw();
  }
  redraw() {
    if (!this.dpr) return;
    const ctx = this.ctx; ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    ctx.clearRect(0, 0, this.w, this.h);
    this.draw(ctx, this);
  }
}

// draws DXF-style primitives (from the backend) onto a PanZoom canvas
const ROLE_STYLE = {
  outline: ["#1b2433", 1.6], rebar: ["#c62828", 2.2], dim: ["#2563eb", 0.8], text: ["#1b2433", 1], hidden: ["#7a869a", 1],
  centre: ["#8a6d3b", 0.8], hatch: ["#9aa6bb", 0.6], default: ["#33405a", 1.0],
};
export function drawPrims(ctx, pz, prims, { mono = false, colorBy = null, byLayer = false } = {}) {
  ctx.lineJoin = "round"; ctx.lineCap = "round";
  for (const p of prims) {
    const st = ROLE_STYLE[p.role] || ROLE_STYLE.default;
    const col = mono ? "#1b2433" : colorBy ? colorBy(p) || st[0] : (byLayer && p.hex) ? p.hex : st[0];
    ctx.strokeStyle = col; ctx.fillStyle = col;
    ctx.lineWidth = p.role === "rebar" && p.w ? Math.max(st[1], Math.min(p.w * pz.s, 6)) : st[1];
    ctx.setLineDash(p.role === "hidden" ? [6, 4] : p.role === "centre" ? [12, 3, 2, 3] : []);
    if (p.t === "pl" || p.t === "fill") {
      ctx.beginPath();
      p.pts.forEach(([x, y], i) => { const [sx, sy] = pz.toScreen(x, y); i ? ctx.lineTo(sx, sy) : ctx.moveTo(sx, sy); });
      if (p.closed || p.t === "fill") ctx.closePath();
      if (p.t === "fill") { ctx.globalAlpha = 0.18; ctx.fill(); ctx.globalAlpha = 1; } else ctx.stroke();
    } else if (p.t === "circle") {
      const [sx, sy] = pz.toScreen(p.c[0], p.c[1]);
      ctx.beginPath(); ctx.arc(sx, sy, Math.max(p.r * pz.s, 0.8), 0, Math.PI * 2);
      p.role === "rebar" ? ctx.fill() : ctx.stroke();
    } else if (p.t === "text") {
      const hpx = p.h * pz.s;
      if (hpx < 3) continue;
      const [sx, sy] = pz.toScreen(p.p[0], p.p[1]);
      ctx.save(); ctx.translate(sx, sy); ctx.rotate(-(p.rot || 0) * Math.PI / 180);
      ctx.font = `${hpx}px "Segoe UI", Arial, sans-serif`;
      ctx.textAlign = p.align === "center" ? "center" : p.align === "right" ? "right" : "left";
      ctx.fillStyle = (colorBy || byLayer) ? col : "#1b2433";
      ctx.fillText(p.s, 0, 0); ctx.restore();
    }
  }
  ctx.setLineDash([]);
}

// ------------------------------------------------------------ form builder
// field: {k, label, type: num|sel|bool|text, def, unit, opts, step, help}
export function buildForm(host, fields, values = {}, onChange) {
  host.innerHTML = "";
  for (const f of fields) {
    if (f.type === "title") { const d = document.createElement("div"); d.className = "section-title"; d.textContent = f.label; host.appendChild(d); continue; }
    const v = values[f.k] ?? (typeof f.def === "function" ? f.def() : f.def);
    const row = document.createElement(f.type === "bool" ? "label" : "div");
    if (f.type === "bool") {
      row.className = "check";
      row.innerHTML = `<input type="checkbox" data-k="${f.k}" ${v ? "checked" : ""}> ${esc(f.label)}`;
    } else {
      row.className = "field";
      let inp;
      if (f.type === "sel") {
        const opts = (typeof f.opts === "function" ? f.opts() : f.opts) || [];
        inp = `<select data-k="${f.k}">${opts.map((o) => { const [val, lab] = Array.isArray(o) ? o : [o, o]; return `<option value="${esc(val)}" ${String(val) === String(v) ? "selected" : ""}>${esc(lab)}</option>`; }).join("")}</select>`;
      } else if (f.type === "text") inp = `<input type="text" data-k="${f.k}" value="${esc(v)}">`;
      else inp = `<input type="number" data-k="${f.k}" value="${v ?? ""}" step="${f.step || "any"}">`;
      row.innerHTML = `<label title="${esc(f.help || "")}">${esc(f.label)}</label><div class="inp-unit">${inp}${f.unit ? `<span class="unit">${esc(f.unit)}</span>` : ""}</div>`;
    }
    host.appendChild(row);
  }
  host.querySelectorAll("[data-k]").forEach((el) => el.addEventListener(el.tagName === "SELECT" || el.type === "checkbox" ? "change" : "input", () => onChange && onChange(readForm(host, fields))));
  return () => readForm(host, fields);
}
export function readForm(host, fields) {
  const out = {};
  for (const f of fields) {
    if (f.type === "title") continue;
    const el = host.querySelector(`[data-k="${f.k}"]`);
    if (!el) continue;
    if (f.type === "bool") out[f.k] = el.checked;
    else if (f.type === "num") out[f.k] = el.value === "" ? null : Number(el.value);
    else if (f.type === "sel" && f.numeric) out[f.k] = Number(el.value);
    else out[f.k] = el.value;
  }
  return out;
}
export function debounce(fn, ms = 350) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; }

// Gzip + base64 a dropped file so it can travel with every request (stateless server, e.g. Vercel).
export const MAX_PAYLOAD = 4.2 * 1024 * 1024;
export async function packFile(file) {
  let bytes = new Uint8Array(await file.arrayBuffer());
  if (typeof CompressionStream !== "undefined") {
    const stream = new Blob([bytes]).stream().pipeThrough(new CompressionStream("gzip"));
    bytes = new Uint8Array(await new Response(stream).arrayBuffer());
  }
  if (bytes.length * 4 / 3 > MAX_PAYLOAD) throw new Error(`"${file.name}" is too large for the online version even after compression (${(bytes.length / 1048576).toFixed(1)} MB). Purge unused blocks/layers or split the drawing, or run Detailr locally.`);
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}

// ------------------------------------------------------------ DWG / PDF / DXF intake
let _dwgModule = null;
async function dwgToDxf(file) {
  if (!_dwgModule) {
    toast("Loading DWG converter (first time only, ~8 MB)…");
    const { default: createModule } = await import("/static/vendor/libredwg/libredwg-web.js");
    _dwgModule = await createModule();
  }
  const m = _dwgModule;
  m.FS.writeFile("in.dwg", new Uint8Array(await file.arrayBuffer()));
  let err;
  try { err = m.dwg_write_dxf("in.dwg", "out.dxf"); } catch (e) { throw new Error("DWG conversion crashed – try saving the DWG as an older version (AutoCAD 2018 or earlier) or export DXF."); }
  const ok = m.FS.analyzePath("out.dxf", false).exists;
  if (!ok || err >= 128) throw new Error(`Could not convert this DWG (LibreDWG error ${err}). Save it as DXF from your CAD program instead.`);
  const out = m.FS.readFile("out.dxf");
  try { m.FS.unlink("in.dwg"); m.FS.unlink("out.dxf"); } catch (_) {}
  return new File([out], file.name.replace(/\.dwg$/i, ".dxf"));
}

export const ACCEPT_RE = /\.(dxf|dwg|pdf)$/i;
// Returns the request fragment for a dropped DXF / DWG / PDF: {file_gz, kind, name}
export async function prepareFile(file) {
  if (!ACCEPT_RE.test(file.name)) throw new Error("Please choose a DXF, DWG or PDF drawing.");
  const kind = file.name.split(".").pop().toLowerCase();
  let f = file;
  if (kind === "dwg") { f = await dwgToDxf(file); toast(`DWG converted to DXF in your browser (${(f.size / 1048576).toFixed(1)} MB)`); }
  return { file_gz: await packFile(f), kind, name: file.name };
}

// Small panel shown for PDF sources: page + drawing scale.
export function pdfOptions(host, src, meta, onChange) {
  if (!meta || meta.source !== "pdf") { host.innerHTML = ""; return; }
  host.innerHTML = `<div class="card" style="margin-top:8px;padding:8px">
    <div class="small"><b>Vector PDF</b> · page ${meta.page} of ${meta.pages || "?"} · ${meta.paths} lines, ${meta.texts} texts</div>
    <div class="field" style="margin-top:6px"><label>Page</label><input type="number" min="1" max="${meta.pages || 99}" value="${meta.page}" data-o="pdf_page"></div>
    <div class="field"><label>Drawing scale 1:</label><input type="number" min="1" value="${meta.scale}" data-o="pdf_scale"></div>
    <div class="small ${meta.scale_detected ? "" : "muted"}" style="color:${meta.scale_detected ? "var(--ok)" : "var(--warn)"}">${meta.scale_detected ? "Scale 1:" + meta.scale_detected + " read from the drawing" : "No scale found on the sheet – enter it so lengths are true size"}</div></div>`;
  host.querySelectorAll("[data-o]").forEach((el) => el.addEventListener("change", () => { src[el.dataset.o] = Number(el.value); onChange(); }));
}
