"""DXF reading, normalisation and bar extraction.

Every entity in model space (blocks and dimensions exploded) is converted to a
small set of JSON-friendly primitives in **millimetres**:

    {"t": "pl", "layer": str, "role": str, "pts": [[x, y], ...], "closed": bool, "w": width, "color": aci}
    {"t": "circle", "layer", "role", "c": [x, y], "r": r}
    {"t": "text", "layer", "role", "p": [x, y], "h": h, "rot": deg, "s": "text", "align": "left|center|right"}
    {"t": "fill", "layer", "role", "pts": [...]}  (solid hatch / SOLID)

These primitives feed the preview canvas, the PDF sheet composer, the
analysis importer and the BEME take-off.
"""
from __future__ import annotations

import io
import math
import re
from collections import defaultdict

import ezdxf
from ezdxf import disassemble, path as ezpath
from ezdxf.recover import readfile as recover_readfile

from . import standards

UNITS_TO_MM = {0: 1.0, 1: 25.4, 2: 304.8, 4: 1.0, 5: 10.0, 6: 1000.0, 14: 100.0}
BAR_RE = re.compile(r"(?<![A-Z0-9])(?P<n>\d{1,4})?\s*(?P<grade>[YTHRB])\s?(?P<dia>\d{1,2})\s*[-–]\s*(?P<mark>\d{1,3})"
                    r"(?:\s*[-–]\s*(?P<spacing>\d{2,4}))?(?![0-9])")
LEN_RE = re.compile(r"L\s*=\s*(\d{2,5})")


def load(src) -> ezdxf.document.Drawing:
    """src: path, bytes or file-like."""
    if isinstance(src, (bytes, bytearray)):
        data = bytes(src)
        try:
            return ezdxf.read(io.StringIO(data.decode("utf-8", errors="ignore")))
        except Exception:
            import tempfile, os
            with tempfile.NamedTemporaryFile(suffix=".dxf", delete=False) as f:
                f.write(data)
                tmp = f.name
            try:
                doc, _ = recover_readfile(tmp)
                return doc
            finally:
                os.unlink(tmp)
    if hasattr(src, "read"):
        return load(src.read())
    try:
        return ezdxf.readfile(src)
    except Exception:
        doc, _ = recover_readfile(src)
        return doc


def units_scale(doc) -> float:
    try:
        u = int(doc.header.get("$INSUNITS", 4))
    except Exception:
        u = 4
    return UNITS_TO_MM.get(u, 1.0)


def _flatten_path(p, tol):
    try:
        return [(v.x, v.y) for v in p.flattening(distance=tol, segments=8)]
    except Exception:
        return []


def extract(doc, tol_mm=1.0, max_entities=60000, layer_roles: dict | None = None) -> dict:
    k = units_scale(doc)
    msp = doc.modelspace()
    prims = []
    layers = {}
    for lay in doc.layers:
        try:
            layers[lay.dxf.name] = {"color": abs(lay.color), "on": lay.is_on() and not lay.is_frozen()}
        except Exception:
            pass
    roles = dict(layer_roles or {})

    def role_of(layer):
        if layer in roles:
            return roles[layer]
        return standards.layer_role(layer)

    count = 0
    for e in disassemble.recursive_decompose(msp):
        if count >= max_entities:
            break
        t = e.dxftype()
        layer = e.dxf.get("layer", "0")
        if layer in layers and not layers[layer]["on"]:
            continue
        color = e.dxf.get("color", 256)
        if color == 256:
            color = layers.get(layer, {}).get("color", 7)
        base = {"layer": layer, "role": role_of(layer), "color": int(color)}
        lwt = e.dxf.get("lineweight", -1)
        if isinstance(lwt, int) and 0 < lwt <= 20:      # hairline entities (e.g. letters exported as lines)
            base["lw"] = lwt / 100.0
        try:
            if t == "LINE":
                s, en = e.dxf.start, e.dxf.end
                prims.append({**base, "t": "pl", "pts": [[s.x * k, s.y * k], [en.x * k, en.y * k]], "closed": False})
            elif t in ("LWPOLYLINE", "POLYLINE"):
                if t == "POLYLINE" and (e.is_polygon_mesh or e.is_poly_face_mesh):
                    continue
                p = ezpath.make_path(e)
                pts = _flatten_path(p, tol_mm / k)
                if len(pts) >= 2:
                    w = 0.0
                    if t == "LWPOLYLINE":
                        w = float(e.dxf.get("const_width", 0) or 0)
                    prims.append({**base, "t": "pl", "pts": [[x * k, y * k] for x, y in pts],
                                  "closed": bool(e.closed if t == "LWPOLYLINE" else e.is_closed), "w": w * k,
                                  "verts": [[v[0] * k, v[1] * k, v[4] if len(v) > 4 else 0] for v in e.get_points("xyseb")]
                                  if t == "LWPOLYLINE" else None})
            elif t == "CIRCLE":
                c = e.dxf.center
                prims.append({**base, "t": "circle", "c": [c.x * k, c.y * k], "r": e.dxf.radius * k})
            elif t in ("ARC", "ELLIPSE", "SPLINE"):
                p = ezpath.make_path(e)
                pts = _flatten_path(p, tol_mm / k)
                if len(pts) >= 2:
                    prims.append({**base, "t": "pl", "pts": [[x * k, y * k] for x, y in pts], "closed": False})
            elif t in ("TEXT", "ATTRIB"):
                txt = e.dxf.get("text", "")
                if not txt.strip():
                    continue
                ins = e.dxf.insert
                halign = e.dxf.get("halign", 0)
                if halign in (1, 2, 4) and e.dxf.hasattr("align_point"):
                    ins = e.dxf.align_point
                prims.append({**base, "t": "text", "p": [ins.x * k, ins.y * k], "h": e.dxf.get("height", 2.5) * k,
                              "rot": e.dxf.get("rotation", 0.0), "s": txt,
                              "align": {1: "center", 2: "right", 4: "center"}.get(halign, "left")})
            elif t == "MTEXT":
                txt = e.plain_text()
                if not txt.strip():
                    continue
                ins = e.dxf.insert
                ap = e.dxf.get("attachment_point", 1)
                lines = txt.split("\n")
                h = e.dxf.get("char_height", 2.5) * k
                rot = e.get_rotation() if hasattr(e, "get_rotation") else e.dxf.get("rotation", 0.0)
                for i, line in enumerate(lines):
                    if line.strip():
                        prims.append({**base, "t": "text", "p": [ins.x * k, ins.y * k - (i + 1) * h * 1.5 + h * 0.5],
                                      "h": h, "rot": rot, "s": line.strip(),
                                      "align": {2: "center", 5: "center", 8: "center", 3: "right", 6: "right", 9: "right"}.get(ap, "left")})
            elif t in ("SOLID", "TRACE", "3DFACE"):
                vs = [e.dxf.get(f"vtx{i}") for i in range(4)]
                vs = [v for v in vs if v is not None]
                if len(vs) >= 3:
                    if t != "3DFACE" and len(vs) == 4:
                        vs = [vs[0], vs[1], vs[3], vs[2]]
                    prims.append({**base, "t": "fill", "pts": [[v.x * k, v.y * k] for v in vs]})
            elif t == "HATCH":
                solid = bool(e.dxf.get("solid_fill", 0))
                for bp in e.paths:
                    try:
                        p = ezpath.from_hatch_boundary_path(bp, ocs=e.ocs(), elevation=0)
                    except Exception:
                        continue
                    pts = _flatten_path(p, tol_mm / k)
                    if len(pts) >= 3:
                        prims.append({**base, "role": "hatch", "t": "fill" if solid else "pl",
                                      "pts": [[x * k, y * k] for x, y in pts], "closed": True})
            elif t == "POINT":
                continue
            else:
                continue
            count += 1
        except Exception:
            continue
    ext = extents(prims)
    used = sorted({p["layer"] for p in prims})
    for n in used:
        layers.setdefault(n, {"color": 7, "on": True})
    allnames = used + sorted(n for n in layers if n not in set(used))   # drawn layers pick first
    hexes = layer_palette(allnames, {n: layers[n].get("color", 7) for n in allnames})
    for p in prims:
        p["hex"] = hexes.get(p["layer"], "#333333")
    for n in allnames:
        layers[n]["hex"] = hexes[n]
    return {"prims": prims, "extents": ext, "layers": {n: {**v, "role": role_of(n)} for n, v in layers.items()},
            "units_scale": k, "count": len(prims), "truncated": count >= max_entities}


# print-safe, clearly different colours (on white paper and on screen)
LAYER_PALETTE = ["#1b2433", "#c62828", "#1565c0", "#2e7d32", "#ef6c00", "#6a1b9a", "#00838f", "#ad1457",
                 "#5d4037", "#827717", "#283593", "#d84315", "#00695c", "#7b1fa2", "#9e9d24", "#4e342e",
                 "#0277bd", "#558b2f", "#c2185b", "#455a64", "#f9a825", "#3949ab", "#8d6e63", "#00acc1"]
_ACI_HEX = {1: "#c62828", 2: "#b59a00", 3: "#2e7d32", 4: "#00838f", 5: "#1565c0", 6: "#ad1457", 7: "#1b2433",
            8: "#616161", 9: "#9e9e9e", 30: "#ef6c00", 40: "#f9a825", 140: "#0277bd", 150: "#1e5bd6", 250: "#333333"}


def layer_palette(names, aci=None):
    """Give every layer its own colour. A layer keeps its CAD colour if no other layer has
    already taken it; clashes get the next unused palette colour."""
    aci = aci or {}
    taken, out = set(), {}
    for n in names:
        h = _ACI_HEX.get(int(aci.get(n, 7) or 7))
        if h and h not in taken:
            out[n] = h; taken.add(h)
    free = [c for c in LAYER_PALETTE if c not in taken]
    i = 0
    for n in names:
        if n in out:
            continue
        if i < len(free):
            out[n] = free[i]
        else:   # more layers than palette entries: spread hues
            import colorsys
            r, g, b = colorsys.hls_to_rgb(((i * 0.618) % 1), 0.38, 0.75)
            out[n] = "#%02x%02x%02x" % (int(r * 255), int(g * 255), int(b * 255))
        taken.add(out[n]); i += 1
    return out


# ---------------------------------------------------------------- parse each drawing once per request
_EXTRACT_CACHE: dict = {}


def extract_bytes(data: bytes) -> dict:
    """load()+extract() with a small in-memory cache keyed by content hash. A drawing set is read
    several times while it is analysed; parsing the DXF again each time was most of the run time.
    Returns a fresh copy every call, so callers may change it freely."""
    import hashlib, pickle
    key = hashlib.sha1(data).hexdigest()
    hit = _EXTRACT_CACHE.get(key)
    if hit is None:
        hit = pickle.dumps(extract(load(data)), protocol=pickle.HIGHEST_PROTOCOL)
        if len(_EXTRACT_CACHE) > 48:
            _EXTRACT_CACHE.pop(next(iter(_EXTRACT_CACHE)))
        _EXTRACT_CACHE[key] = hit
    return pickle.loads(hit)


def extents(prims):
    xs, ys = [], []
    for p in prims:
        if p["t"] in ("pl", "fill"):
            for x, y in p["pts"]:
                xs.append(x); ys.append(y)
        elif p["t"] == "circle":
            xs += [p["c"][0] - p["r"], p["c"][0] + p["r"]]; ys += [p["c"][1] - p["r"], p["c"][1] + p["r"]]
        elif p["t"] == "text":
            xs.append(p["p"][0]); ys.append(p["p"][1])
            xs.append(p["p"][0] + len(p["s"]) * p["h"] * 0.6); ys.append(p["p"][1] + p["h"])
    if not xs:
        return [0, 0, 1000, 1000]
    # robust extents: ignore far outliers (stray entities far from the drawing)
    xs.sort(); ys.sort()
    n = len(xs)
    if n > 50:
        lo, hi = int(n * 0.002), int(n * 0.998) - 1
        return [xs[lo], ys[lo], xs[hi], ys[hi]]
    return [xs[0], ys[0], xs[-1], ys[-1]]


# ------------------------------------------------------------------ bar fillets
def fillet_polyline(pts, radius):
    """Replace sharp vertices of an open polyline by circular arcs of given centreline radius."""
    if len(pts) < 3 or radius <= 0:
        return pts
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        p0, p1, p2 = pts[i - 1], pts[i], pts[i + 1]
        v1 = (p0[0] - p1[0], p0[1] - p1[1]); v2 = (p2[0] - p1[0], p2[1] - p1[1])
        l1, l2 = math.hypot(*v1), math.hypot(*v2)
        if l1 < 1e-9 or l2 < 1e-9:
            continue
        u1 = (v1[0] / l1, v1[1] / l1); u2 = (v2[0] / l2, v2[1] / l2)
        cosang = max(-1.0, min(1.0, u1[0] * u2[0] + u1[1] * u2[1]))
        ang = math.acos(cosang)
        if ang > math.radians(175) or ang < math.radians(5):
            out.append(p1)
            continue
        tlen = radius / math.tan(ang / 2)
        tlen = min(tlen, 0.45 * l1, 0.45 * l2)
        r = tlen * math.tan(ang / 2)
        a = (p1[0] + u1[0] * tlen, p1[1] + u1[1] * tlen)
        b = (p1[0] + u2[0] * tlen, p1[1] + u2[1] * tlen)
        bis = (u1[0] + u2[0], u1[1] + u2[1]); bl = math.hypot(*bis)
        bis = (bis[0] / bl, bis[1] / bl)
        dc = r / math.sin(ang / 2)
        c = (p1[0] + bis[0] * dc, p1[1] + bis[1] * dc)
        sa = math.atan2(a[1] - c[1], a[0] - c[0]); ea = math.atan2(b[1] - c[1], b[0] - c[0])
        da = (ea - sa + math.pi) % (2 * math.pi) - math.pi
        n = max(4, int(abs(da) / math.radians(10)))
        for j in range(n + 1):
            t = sa + da * j / n
            out.append([c[0] + r * math.cos(t), c[1] + r * math.sin(t)])
    out.append(pts[-1])
    return out


def apply_bend_radii(prims, family="BS", default_dia=16.0, dia_by_layer: dict | None = None) -> int:
    """Fillet every rebar polyline with the BS 8666 / EN 1992 minimum former radius. Returns count."""
    n = 0
    for p in prims:
        if p["t"] != "pl" or p["role"] != "rebar" or len(p["pts"]) < 3 or p.get("closed") or p.get("lw"):
            continue      # (p["lw"]: a letter drawn as lines, not a bar)
        xs = [q[0] for q in p["pts"]]; ys = [q[1] for q in p["pts"]]
        d = p.get("w") or (dia_by_layer or {}).get(p["layer"]) or default_dia
        if d < 6 or d > 50:
            d = default_dia
        r = standards.min_mandrel(d, family) / 2 + d / 2
        if max(max(xs) - min(xs), max(ys) - min(ys)) < 4 * r:
            continue      # far too small to be a bent bar at this scale (lettering, symbols)
        p["pts"] = fillet_polyline(p["pts"], r)
        p["bend_r"] = r
        n += 1
    return n


# ------------------------------------------------------------------ bar marks & BBS
SHAPE_FORMULAE = {
    "00": ("A", lambda A, B, C, D, E, r, d: A),
    "01": ("A (stock)", lambda A, B, C, D, E, r, d: A),
    "11": ("A+B−0.5r−d", lambda A, B, C, D, E, r, d: A + B - 0.5 * r - d),
    "12": ("A+B−0.43R−1.2d", lambda A, B, C, D, E, r, d: A + B - 0.43 * r - 1.2 * d),
    "13": ("A+0.57B+C−1.6d", lambda A, B, C, D, E, r, d: A + 0.57 * B + C - 1.6 * d),
    "15": ("A+C", lambda A, B, C, D, E, r, d: A + C),
    "21": ("A+B+C−r−2d", lambda A, B, C, D, E, r, d: A + B + C - r - 2 * d),
    "25": ("A+B+C", lambda A, B, C, D, E, r, d: A + B + C),
    "31": ("A+B+C+D−1.5r−3d", lambda A, B, C, D, E, r, d: A + B + C + D - 1.5 * r - 3 * d),
    "41": ("A+B+C+D+E−2r−4d", lambda A, B, C, D, E, r, d: A + B + C + D + E - 2 * r - 4 * d),
    "51": ("2(A+B+C)−2.5r−5d", lambda A, B, C, D, E, r, d: 2 * (A + B + C) - 2.5 * r - 5 * d),
    "63": ("2A+3B+2C−3r−6d", lambda A, B, C, D, E, r, d: 2 * A + 3 * B + 2 * C - 3 * r - 6 * d),
    "77": ("Cπ(A−d)", lambda A, B, C, D, E, r, d: C * math.pi * (A - d)),
}


def shape_length(code, dims: dict, d: float) -> float:
    code = str(code).zfill(2)
    f = SHAPE_FORMULAE.get(code)
    r = standards.min_mandrel(d) / 2
    A, B, C, D, E = (float(dims.get(k, 0) or 0) for k in "ABCDE")
    if not f:
        return A + B + C + D + E
    L = f[1](A, B, C, D, E, r, d)
    # BS 8666: round up to nearest 25 mm
    return math.ceil(L / 25) * 25


def find_bar_marks(prims) -> list[dict]:
    found = []
    for p in prims:
        if p["t"] != "text":
            continue
        s = p["s"].upper().replace(" ", "")
        for m in BAR_RE.finditer(s):
            g = m.groupdict()
            dia = int(g["dia"])
            entry = {"text": m.group(0), "count": int(g["n"] or 1), "grade": g["grade"], "dia": dia,
                     "mark": int(g["mark"]), "spacing": int(g["spacing"]) if g["spacing"] else None,
                     "pos": p["p"], "layer": p["layer"]}
            lm = LEN_RE.search(s)
            if lm:
                entry["length"] = int(lm.group(1))
            found.append(entry)
    return found


def validate(marks: list[dict]) -> list[str]:
    issues = []
    by = defaultdict(list)
    for m in marks:
        if m["dia"] not in standards.REBAR:
            issues.append(f"'{m['text']}': {m['grade']}{m['dia']} is not a standard bar size (BS 4449).")
        by[m["mark"]].append(m)
    for mark, lst in by.items():
        dias = {x["dia"] for x in lst}
        if len(dias) > 1:
            issues.append(f"Bar mark {mark:02d} used for different diameters: {sorted(dias)}")
        sp = {x["spacing"] for x in lst if x["spacing"]}
        if len(sp) > 1:
            issues.append(f"Bar mark {mark:02d} called up at different spacings: {sorted(sp)}")
    return issues


def bbs_from_marks(marks: list[dict], member="", members_count=1) -> list[dict]:
    rows = {}
    for m in marks:
        key = m["mark"]
        r = rows.setdefault(key, {"member": member, "mark": f"{m['mark']:02d}", "type": m["grade"], "dia": m["dia"],
                                  "n_members": members_count, "n_each": 0, "length": 0,
                                  "shape": "00", "A": 0, "B": 0, "C": 0, "D": 0, "E": 0})
        r["n_each"] = max(r["n_each"], m["count"])
        if m.get("shape") and r["shape"] == "00" and not r["length"]:
            r["shape"] = m["shape"]
            r.update({k: m["dims"].get(k, 0) for k in "ABCDE"})
        if m.get("length") and not r["length"]:
            r["length"] = m["length"]
            if not m.get("shape"):
                r["A"] = m["length"]
    out = sorted(rows.values(), key=lambda r: int(r["mark"]))
    for r in out:
        finish_bbs_row(r)
    return out


def finish_bbs_row(r: dict) -> dict:
    d = float(r["dia"])
    if not r.get("length") or r.get("recalc"):
        r["length"] = shape_length(r.get("shape", "00"), r, d)
    r["total"] = int(r.get("n_members", 1)) * int(r.get("n_each", 1))
    r["kg"] = round(r["total"] * r["length"] / 1000 * standards.bar_mass(d), 2)
    return r


def bbs_summary(rows) -> dict:
    by = defaultdict(float)
    for r in rows:
        by[int(r["dia"])] += r.get("kg", 0)
    return {"by_dia_kg": dict(sorted(by.items())), "total_kg": round(sum(by.values()), 1),
            "total_t": round(sum(by.values()) / 1000, 3)}


def _seg_dist(px, py, a, b):
    ax, ay = a; bx, by = b
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0 if L2 == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def infer_shapes(prims, marks):
    """Attach the nearest rebar polyline to each bar mark and infer BS 8666 shape code + leg lengths."""
    bars = [p for p in prims if p["t"] == "pl" and p["role"] == "rebar"]
    if not bars:
        return
    for m in marks:
        if m.get("length"):
            continue
        px, py = m["pos"]
        best, bd, bs = None, 1e18, 1e18
        pool = bars
        closed = [b for b in bars if b.get("closed") and len(b["pts"]) >= 4]
        if m.get("spacing") and m["dia"] <= 12 and closed and m["count"] >= 6:
            pool = closed   # distributed small bars with a spacing are links – use the section link shape
        for b in pool:
            pts = b["pts"]
            d = min(_seg_dist(px, py, pts[i], pts[i + 1]) for i in range(len(pts) - 1))
            w = b.get("w") or 0
            f = 0.3 if abs(w - m["dia"]) < 0.5 else (1.0 if w == 0 else 3.0)
            if not m.get("spacing") and not b.get("closed"):
                blen = sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))
                f /= 1 + blen / 2000     # main bars: favour long bars over nearby link lines
            if d * f < bs:
                best, bd, bs = b, d, d * f
        if best is None or (bd > 1500 and pool is bars):
            continue
        verts = [v[:2] for v in best["verts"]] if best.get("verts") else best["pts"]
        legs = [math.hypot(verts[i + 1][0] - verts[i][0], verts[i + 1][1] - verts[i][1]) for i in range(len(verts) - 1)]
        if best.get("closed") and len(verts) == 4:
            legs.append(math.hypot(verts[0][0] - verts[-1][0], verts[0][1] - verts[-1][1]))
        d = m["dia"]
        if best.get("closed") and len(legs) == 4:
            shape, dims = "51", {"A": round(legs[0] + d), "B": round(legs[1] + d), "C": 10 * d}
        elif len(legs) == 1:
            shape, dims = "00", {"A": round(legs[0])}
        elif len(legs) == 2:
            shape, dims = "11", {"A": round(legs[0] + d / 2), "B": round(legs[1] + d / 2)}
        elif len(legs) == 3:
            shape, dims = "21", {"A": round(legs[0] + d / 2), "B": round(legs[1] + d), "C": round(legs[2] + d / 2)}
        elif len(legs) == 4:
            shape, dims = "31", {k: round(v) for k, v in zip("ABCD", legs)}
        else:
            shape, dims = "99", {"A": round(sum(legs))}
        m["shape"], m["dims"] = shape, dims
        m["length"] = shape_length(shape, dims, d)
        m["inferred"] = True


def read_summary(src, **kw) -> dict:
    doc = load(src)
    data = extract(doc, **kw)
    marks = find_bar_marks(data["prims"])
    infer_shapes(data["prims"], marks)
    data["marks"] = marks
    data["issues"] = validate(marks)
    data["bbs"] = bbs_from_marks(marks)
    data["dxfversion"] = doc.dxfversion
    from .review import dimension_mismatches
    data["dim_issues"] = dimension_mismatches(doc, units_scale(doc))
    return data
