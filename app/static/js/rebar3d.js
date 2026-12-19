// 3D reinforcement viewer for RC design results – drag to orbit 360°, scroll to zoom, right-drag to pan.
// Built from the design output call-ups (e.g. "3Y20", "Y10@300 (2 legs)", "Y12@125 B.W.").

let V = null;           // { THREE, renderer, scene, camera, controls, group, clip, el, kind }

const COL = { bottom: 0xc62828, top: 0x1565c0, link: 0x2e7d32, mesh: 0xe0701a, mesh2: 0x8e24aa, starter: 0x6d4c41 };

export const parseBars = (s) => { const m = /(\d+)\s*[YHTRB]?\s*(\d+)/i.exec(s || ""); return m ? { n: +m[1], d: +m[2] } : null; };
export const parseSpaced = (s) => { const m = /[YHTRB]?\s*(\d+)\s*@\s*(\d+)/i.exec(s || ""); return m ? { d: +m[1], s: +m[2] } : null; };

async function init(el) {
  const THREE = await import("three");
  const { OrbitControls } = await import("three/addons/controls/OrbitControls.js");
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.localClippingEnabled = true;
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0xf4f6fa);
  const camera = new THREE.PerspectiveCamera(38, 1, 0.01, 200);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x8899aa, 1.1));
  const sun = new THREE.DirectionalLight(0xffffff, 1.4); sun.position.set(3, 6, 4); scene.add(sun);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true; controls.dampingFactor = 0.08;
  const clip = new THREE.Plane(new THREE.Vector3(-1, 0, 0), 1e6);
  V = { THREE, renderer, scene, camera, controls, group: null, clip, el, kind: null, showConcrete: true, spin: false };
  const loop = () => {
    requestAnimationFrame(loop);
    if (!V.el || !V.el.isConnected) return;
    if (V.spin) { V.group && (V.group.rotation.y += 0.004); }
    controls.update(); renderer.render(scene, camera);
  };
  loop();
  new ResizeObserver(() => resize()).observe(document.body);
}

function resize() {
  if (!V || !V.el || !V.el.isConnected) return;
  const w = V.el.clientWidth || 400, h = V.el.clientHeight || 320;
  V.renderer.setSize(w, h, false); V.renderer.domElement.style.width = "100%"; V.renderer.domElement.style.height = "100%";
  V.camera.aspect = w / h; V.camera.updateProjectionMatrix();
}

// ------------------------------------------------------------------ geometry helpers (metres)
function mats(T) {
  const clipping = [V.clip];
  const steel = (c) => new T.MeshStandardMaterial({ color: c, metalness: 0.35, roughness: 0.55, clippingPlanes: clipping });
  return {
    concrete: new T.MeshStandardMaterial({ color: 0xb9bec6, transparent: true, opacity: 0.16, depthWrite: false, roughness: 0.95, clippingPlanes: clipping, side: T.DoubleSide }),
    edge: new T.LineBasicMaterial({ color: 0x6b7686, clippingPlanes: clipping }),
    bottom: steel(COL.bottom), top: steel(COL.top), link: steel(COL.link), mesh: steel(COL.mesh), mesh2: steel(COL.mesh2), starter: steel(COL.starter),
  };
}

function box(T, g, M, w, h, d, x, y, z) {       // w along X, h along Y, d along Z
  const geo = new T.BoxGeometry(w, h, d);
  const m = new T.Mesh(geo, M.concrete); m.position.set(x, y, z); m.renderOrder = 2; m.userData.concrete = true; g.add(m);
  const e = new T.LineSegments(new T.EdgesGeometry(geo), M.edge); e.position.copy(m.position); e.userData.concrete = true; g.add(e);
}

// a bar along a polyline of [x,y,z] points (bends become smooth via a curve)
function bar(T, g, mat, pts, dia, radius) {
  const r = dia / 2000;
  const v = pts.map((p) => new T.Vector3(...p));
  let curve;
  if (v.length === 2) curve = new T.LineCurve3(v[0], v[1]);
  else {
    const path = new T.CurvePath();
    const rb = (radius || dia * 2) / 1000;
    // straight segments with quadratic fillets at the corners
    let start = v[0];
    for (let i = 1; i < v.length - 1; i++) {
      const a = v[i - 1], b = v[i], c = v[i + 1];
      const d1 = b.clone().sub(a).normalize(), d2 = c.clone().sub(b).normalize();
      const l = Math.min(rb, b.distanceTo(a) / 2, c.distanceTo(b) / 2);
      const p1 = b.clone().addScaledVector(d1, -l), p2 = b.clone().addScaledVector(d2, l);
      if (start.distanceTo(p1) > 1e-6) path.add(new T.LineCurve3(start, p1));
      path.add(new T.QuadraticBezierCurve3(p1, b, p2));
      start = p2;
    }
    path.add(new T.LineCurve3(start, v[v.length - 1]));
    curve = path;
  }
  const len = curve.getLength();
  const segs = Math.max(2, Math.min(240, Math.round(len / 0.03) + v.length * 8));
  const m = new T.Mesh(new T.TubeGeometry(curve, segs, r, 10, false), mat);
  g.add(m);
  return m;
}

// closed link (stirrup) in the plane normal to `axis`, many copies via InstancedMesh
function links(T, g, mat, w, h, dia, positions, axis = "x", hook = true) {
  if (!positions.length) return;
  const r = dia / 2000, rb = Math.max(dia * 2, 16) / 1000;
  const hw = w / 2, hh = h / 2;
  const P = [[-hw, -hh], [hw, -hh], [hw, hh], [-hw, hh]];
  const path = new T.CurvePath();
  const V3 = (u, v) => (axis === "x" ? new T.Vector3(0, v, u) : axis === "y" ? new T.Vector3(u, 0, v) : new T.Vector3(u, v, 0));
  // start at top-left going right, with 135° hooks
  const pts = [P[3], P[2], P[1], P[0], P[3], [P[3][0] + rb * 3, P[3][1] - rb * 3]];
  let start = V3(pts[0][0] + rb, pts[0][1]);
  if (hook) path.add(new T.LineCurve3(V3(pts[0][0] + rb + 6 * dia / 1000, pts[0][1] - 6 * dia / 1000), start));
  for (let i = 1; i < pts.length - 1; i++) {
    const [ax, ay] = pts[i - 1], [bx, by] = pts[i], [cx, cy] = pts[i + 1];
    const d1 = [Math.sign(bx - ax), Math.sign(by - ay)], d2 = [Math.sign(cx - bx), Math.sign(cy - by)];
    const p1 = V3(bx - d1[0] * rb, by - d1[1] * rb), p2 = V3(bx + d2[0] * rb, by + d2[1] * rb);
    path.add(new T.LineCurve3(start, p1)); path.add(new T.QuadraticBezierCurve3(p1, V3(bx, by), p2)); start = p2;
  }
  const geo = new T.TubeGeometry(path, 120, r, 8, false);
  const inst = new T.InstancedMesh(geo, mat, positions.length);
  const mtx = new T.Matrix4();
  positions.forEach((p, i) => { mtx.makeTranslation(p[0], p[1], p[2]); inst.setMatrixAt(i, mtx); });
  g.add(inst);
}

const spread = (n, w) => (n <= 1 ? [0] : Array.from({ length: n }, (_, i) => -w / 2 + (w * i) / (n - 1)));

// ------------------------------------------------------------------ element models
function beamModel(T, g, M, r) {
  const i = r.inputs, d = r.outputs.detail || {}, env = r.outputs.envelope;
  const b = (+i.b || 300) / 1000, h = (+i.h || 600) / 1000, c = (+i.cover || 30) / 1000;
  const line = i.support === "line" && env;
  const cant = i.support === "cant";
  // geometry: beam from 0 to L; supports at sups[]; free ends where there is an overhang (or a cantilever tip)
  let L, sups, freeL = false, freeR = false;
  if (line) {
    L = Math.min(env.x1 - env.x0, 40); sups = env.supports.map((x) => x - env.x0).filter((x) => x <= L + 1e-6);
    freeL = (i.oh_left || 0) > 0; freeR = (i.oh_right || 0) > 0;
  } else { L = Math.min(Math.max(+i.span || 4, 1), 12); sups = cant ? [0] : [0, L]; freeR = cant; }
  const parse = (lay, lab) => (lay && lay.length ? lay.map(([n, dd]) => ({ n, d: dd })) : [parseBars(lab) || { n: 2, d: 12 }]);
  const botL = parse(d.bot_layers, d.bottom), topL = parse(d.top_layers, d.top);
  const lk = parseSpaced(d.links) || { d: 10, s: 200 };
  const ld = lk.d / 1000;
  const sup = 0.3;
  box(T, g, M, L, h, b, L / 2, h / 2, 0);
  const sm = new T.MeshStandardMaterial({ color: 0x8d96a3, transparent: true, opacity: 0.35, clippingPlanes: [V.clip] });
  const col = (x) => { const m = new T.Mesh(new T.BoxGeometry(sup, 1.2, b + 0.02), sm); m.position.set(x, -0.6 + h, 0); m.userData.concrete = true; g.add(m); };
  if (line) sups.forEach(col); else if (cant) col(-sup / 2); else { col(-sup / 2); col(L + sup / 2); }
  const dmax = Math.max(botL[0].d, topL[0].d);
  const zw = b - 2 * (c + ld) - dmax / 1000;
  const x0 = line ? c : -sup + c, x1 = line ? L - c : (cant ? L - c : L + sup - c);
  let yb = c + ld + botL[0].d / 2000;
  botL.forEach((ly, li) => {
    const y = li ? c + ld + botL[0].d / 1000 + Math.max(25, botL[0].d) / 1000 + ly.d / 2000 : yb;
    const up = Math.min(12 * ly.d / 1000, h - 2 * c);
    for (const z of spread(ly.n, zw)) {
      const pts = line ? [[x0, y, z], [x1, y, z]] : cant ? [[0.05, y, z], [L - c, y, z]] : [[x0, y + up, z], [x0, y, z], [x1, y, z], [x1, y + up, z]];
      bar(T, g, M.bottom, pts, ly.d, 3.5 * ly.d);
    }
  });
  topL.forEach((ly, li) => {
    const y = li ? h - c - ld - topL[0].d / 1000 - Math.max(25, topL[0].d) / 1000 - ly.d / 2000 : h - c - ld - ly.d / 2000;
    const dn = Math.min(12 * ly.d / 1000, h - 2 * c);
    for (const z of spread(ly.n, zw)) {
      let pts;
      if (line) pts = [...(freeL ? [[x0, y - dn, z]] : []), [x0, y, z], [x1, y, z], ...(freeR ? [[x1, y - dn, z]] : [])];
      else pts = cant ? [[-sup - 0.9, y, z], [L - c, y, z], [L - c, y - dn, z]] : [[x0, y - dn, z], [x0, y, z], [x1, y, z], [x1, y - dn, z]];
      bar(T, g, M.top, pts, ly.d, 3.5 * ly.d);
    }
  });
  const lw = b - 2 * c - ld, lh = h - 2 * c - ld;
  const pos = [];
  const step = Math.max(lk.s / 1000, L / 150);
  for (let x = 0.05; x <= L - 0.04 && pos.length < 160; x += step) pos.push([x, h / 2, 0]);
  links(T, g, M.link, lw, lh, lk.d, pos, "x");
  return { size: Math.max(L, 1.5), centre: [L / 2, h / 2, 0], legend: [["Bottom " + (d.bottom || ""), COL.bottom], ["Top " + (d.top || ""), COL.top], ["Links " + (d.links || ""), COL.link]], axis: "x", len: L };
}


function columnModel(T, g, M, r) {
  const i = r.inputs, d = r.outputs.detail || {};
  const b = (+i.b || 300) / 1000, h = (+i.h || 300) / 1000, c = (+i.cover || 35) / 1000;
  const H = Math.min(Math.max(+i.lex || 3, 1.5), 6);
  const main = parseBars(d.main) || { n: 4, d: 16 }, lk = parseSpaced(d.links) || { d: 8, s: 200 };
  box(T, g, M, b, H, h, 0, H / 2, 0);
  const off = c + lk.d / 1000 + main.d / 2000;
  const W = b - 2 * off, D = h - 2 * off;
  // corners + remaining bars shared between the longer faces
  const pts = [[-W / 2, -D / 2], [W / 2, -D / 2], [W / 2, D / 2], [-W / 2, D / 2]];
  let rest = Math.max(0, main.n - 4);
  const along = W >= D;
  const per = Math.ceil(rest / 2);
  for (let k = 0; k < 2 && rest > 0; k++) {
    const m = Math.min(per, rest); rest -= m;
    for (let j = 1; j <= m; j++) {
      const t = -0.5 + j / (m + 1);
      pts.push(along ? [t * W, (k ? 1 : -1) * D / 2] : [(k ? 1 : -1) * W / 2, t * D]);
    }
  }
  const lap = 40 * main.d / 1000;
  for (const [x, z] of pts.slice(0, main.n)) bar(T, g, M.bottom, [[x, -0.02, z], [x, H + lap * 0.3, z]], main.d);
  const pos = [];
  for (let y = 0.05; y <= H - 0.04 && pos.length < 120; y += lk.s / 1000) pos.push([0, y, 0]);
  links(T, g, M.link, b - 2 * c - lk.d / 1000, h - 2 * c - lk.d / 1000, lk.d, pos, "y");
  return { size: Math.max(H, 1.5), centre: [0, H / 2, 0], legend: [["Main " + (d.main || ""), COL.bottom], ["Links " + (d.links || ""), COL.link]], axis: "y", len: H };
}

function padModel(T, g, M, r) {
  const i = r.inputs, d = r.outputs.detail || {};
  const B = (+d.B || 2000) / 1000, D = (+d.D || d.B || 2000) / 1000, hh = (+d.h || 500) / 1000, c = (+i.cover || 50) / 1000;
  const cb = (+i.col_b || 300) / 1000, ch = (+i.col_h || 300) / 1000;
  const m = parseSpaced(d.bars) || { d: 12, s: 150 };
  box(T, g, M, B, hh, D, 0, hh / 2, 0);
  box(T, g, M, cb, 0.9, ch, 0, hh + 0.45, 0);
  const md = m.d / 1000, s = m.s / 1000;
  const n1 = Math.min(60, Math.floor((D - 2 * c) / s) + 1), n2 = Math.min(60, Math.floor((B - 2 * c) / s) + 1);
  const up = Math.min(hh - 2 * c, 12 * md);
  for (const z of spread(n1, D - 2 * c - md)) bar(T, g, M.mesh, [[-B / 2 + c, c + up, z], [-B / 2 + c, c + md / 2, z], [B / 2 - c, c + md / 2, z], [B / 2 - c, c + up, z]], m.d, 3 * m.d);
  for (const x of spread(n2, B - 2 * c - md)) bar(T, g, M.mesh2, [[x, c + up + md, -D / 2 + c], [x, c + 1.5 * md, -D / 2 + c], [x, c + 1.5 * md, D / 2 - c], [x, c + up + md, D / 2 - c]], m.d, 3 * m.d);
  // starter bars: 4 corner L-bars into the base
  const so = 0.05, sd = 16;
  for (const [x, z, dx, dz] of [[-cb / 2 + so, -ch / 2 + so, -1, -1], [cb / 2 - so, -ch / 2 + so, 1, -1], [cb / 2 - so, ch / 2 - so, 1, 1], [-cb / 2 + so, ch / 2 - so, -1, 1]]) {
    bar(T, g, M.starter, [[x + dx * 0.35, c + 2.5 * md, z + dz * 0.35], [x, c + 2.5 * md, z], [x, hh + 0.9, z]], sd, 4 * sd);
  }
  return { size: Math.max(B, D, 1.5), centre: [0, hh / 2 + 0.2, 0], legend: [["Bottom mat " + (d.bars || ""), COL.mesh], ["Second layer", COL.mesh2], ["Column starters", COL.starter]], axis: "x", len: B, x0: -B / 2 };
}

function slabModel(T, g, M, r) {
  const i = r.inputs, re = r.outputs.reinforcement || {};
  const keys = Object.keys(re);
  const cant = i.support === "cant";
  const lx = Math.min(+i.lx || 4, 8), ly = Math.min(cant ? 3 : (+i.ly || 6), 8), hh = (+i.h || 175) / 1000, c = (+i.cover || 25) / 1000;
  const a = re[keys[0]] || { dia: 10, s: 200 }, b2 = re[keys[1]] || a;
  box(T, g, M, lx, hh, ly, lx / 2, hh / 2, ly / 2);
  const d1 = a.dia / 1000, d2 = b2.dia / 1000;
  const y1 = cant ? hh - c - d1 / 2 : c + d1 / 2, y2 = cant ? hh - c - d1 - d2 / 2 : c + d1 + d2 / 2;
  const n1 = Math.min(80, Math.floor((ly - 2 * c) / (a.s / 1000)) + 1), n2 = Math.min(80, Math.floor((lx - 2 * c) / (b2.s / 1000)) + 1);
  for (const z of spread(n1, ly - 2 * c)) bar(T, g, M.bottom, cant ? [[-lx * 0.9, y1, z + ly / 2], [lx - c, y1, z + ly / 2], [lx - c, c + d1, z + ly / 2]] : [[c, y1, z + ly / 2], [lx - c, y1, z + ly / 2]], a.dia, 3 * a.dia);
  for (const x of spread(n2, lx - 2 * c)) bar(T, g, M.top, [[x + lx / 2, y2, c], [x + lx / 2, y2, ly - c]], b2.dia);
  if (cant) {
    const sm = new T.MeshStandardMaterial({ color: 0x8d96a3, transparent: true, opacity: 0.3, clippingPlanes: [V.clip] });
    const m = new T.Mesh(new T.BoxGeometry(lx * 0.9, hh, ly), sm); m.position.set(-lx * 0.45, hh / 2, ly / 2); m.userData.concrete = true; g.add(m);
  }
  return { size: Math.max(lx, ly), centre: [lx / 2, 0, ly / 2], legend: [[(cant ? "Main top " : "Main ") + (a.label || ""), COL.bottom], ["Distribution " + (b2.label || ""), COL.top]], axis: "x", len: lx };
}

function stripModel(T, g, M, r) {
  const i = r.inputs, d = r.outputs.detail || {};
  const B = (+d.B || 900) / 1000, hh = (+d.h || 225) / 1000, c = (+i.cover || 50) / 1000, wt = (+i.wall_t || 225) / 1000;
  const L = 2.4;
  const t = parseSpaced(d.transverse) || { d: 12, s: 200 }, ds = parseSpaced(d.distribution) || { d: 10, s: 300 };
  box(T, g, M, L, hh, B, L / 2, hh / 2, 0);
  const wm = new T.MeshStandardMaterial({ color: 0xc9a27e, transparent: true, opacity: 0.35, clippingPlanes: [V.clip] });
  const w = new T.Mesh(new T.BoxGeometry(L, 0.8, wt), wm); w.position.set(L / 2, hh + 0.4, 0); w.userData.concrete = true; g.add(w);
  for (let x = 0.05; x < L - 0.04; x += t.s / 1000) bar(T, g, M.mesh, [[x, c + t.d / 2000, -B / 2 + c], [x, c + t.d / 2000, B / 2 - c]], t.d);
  for (const z of spread(Math.max(2, Math.floor((B - 2 * c) / (ds.s / 1000)) + 1), B - 2 * c)) bar(T, g, M.top, [[0.03, c + t.d / 1000 + ds.d / 2000, z], [L - 0.03, c + t.d / 1000 + ds.d / 2000, z]], ds.d);
  return { size: Math.max(L, 1.5), centre: [L / 2, hh / 2, 0], legend: [["Transverse " + (d.transverse || ""), COL.mesh], ["Distribution " + (d.distribution || ""), COL.top]], axis: "x", len: L };
}

const MODELS = { "rc-beam": beamModel, "rc-column": columnModel, "pad-footing": padModel, "rc-slab": slabModel, "strip-footing": stripModel };
export const has3d = (r) => !!(r && MODELS[r.element] && r.outputs);

// ------------------------------------------------------------------ public: mount into a host div
export async function show(host, r) {
  if (!has3d(r)) return;
  host.innerHTML = `<div class="v3d"><div class="v3d-canvas"></div>
    <div class="v3d-bar"><button class="btn small" data-a="spin">⟳ Auto-rotate</button><button class="btn small" data-a="conc">◻ Concrete</button><button class="btn small" data-a="reset">⤢ Reset</button>
    <label class="small muted" style="display:flex;align-items:center;gap:6px">Section cut <input type="range" min="0" max="100" value="100" data-a="cut" style="width:110px"></label></div>
    <div class="v3d-legend small"></div><div class="v3d-hint small muted">Drag to rotate 360° · scroll to zoom · right-drag to pan</div></div>`;
  const el = host.querySelector(".v3d-canvas");
  if (!V) await init(el);
  V.el = el;
  el.appendChild(V.renderer.domElement);
  resize();
  const T = V.THREE;
  if (V.group) { V.scene.remove(V.group); V.group.traverse((o) => { o.geometry && o.geometry.dispose(); }); }
  const g = new T.Group();
  const M = mats(T);
  const info = MODELS[r.element](T, g, M, r);
  V.scene.add(g); V.group = g; V.info = info;
  g.traverse((o) => { if (o.userData.concrete) o.visible = V.showConcrete; });
  if (V.kind !== r.element) { V.kind = r.element; resetCam(); }
  V.clip.constant = 1e6;
  host.querySelector(".v3d-legend").innerHTML = info.legend.map(([t, c]) => `<span><i style="background:#${c.toString(16).padStart(6, "0")}"></i>${t}</span>`).join("");
  const btn = (a) => host.querySelector(`[data-a="${a}"]`);
  btn("spin").classList.toggle("on", V.spin);
  btn("conc").classList.toggle("on", V.showConcrete);
  btn("spin").onclick = (e) => { V.spin = !V.spin; e.target.classList.toggle("on", V.spin); };
  btn("conc").onclick = (e) => { V.showConcrete = !V.showConcrete; e.target.classList.toggle("on", V.showConcrete); V.group.traverse((o) => { if (o.userData.concrete) o.visible = V.showConcrete; }); };
  btn("reset").onclick = () => { V.group.rotation.set(0, 0, 0); resetCam(); };
  btn("cut").oninput = (e) => {
    const f = +e.target.value / 100;
    if (f >= 0.999) { V.clip.constant = 1e6; return; }
    const ax = info.axis, x0 = info.x0 || 0;
    V.clip.normal.set(ax === "y" ? 0 : -1, ax === "y" ? -1 : 0, 0);
    V.clip.constant = x0 + info.len * f;
  };
}

function resetCam() {
  // frame the whole model: fit its bounding sphere in the view
  const T = V.THREE;
  const bb = new T.Box3().setFromObject(V.group);
  const sph = bb.getBoundingSphere(new T.Sphere());
  const c = sph.center, r = Math.max(sph.radius, 0.2);
  const fov = (V.camera.fov * Math.PI) / 180;
  const dist = (r / Math.sin(fov / 2)) * (V.camera.aspect < 1 ? 1.25 / V.camera.aspect : 1.02);
  const dir = new T.Vector3(0.62, 0.42, 0.66).normalize();
  V.camera.position.copy(c).addScaledVector(dir, dist);
  V.controls.target.copy(c);
  V.camera.near = dist / 200; V.camera.far = dist * 20; V.camera.updateProjectionMatrix();
  V.controls.update();
}
