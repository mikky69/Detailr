"""Quantity take-off from an architectural DXF floor plan.

Detects (by layer-name keywords, all overridable):
  walls (external / internal double lines or outlines), doors & windows (block
  inserts), rooms (closed polylines), columns (small closed polylines).
"""
from __future__ import annotations

import math
import re
from collections import defaultdict

from ezdxf import bbox as ezbbox

from .. import dxf_engine

KEYS = {
    "wall_ext": ("A-WALL", "WALL", "EXT-WALL", "WALLS"),
    "wall_int": ("WALL-INT", "INT-WALL", "PARTITION", "INTERNAL", "A-WALL-INT", "WALL_INT"),
    "door": ("DOOR", "DR-", "A-DOOR"),
    "window": ("WIND", "WIN", "GLAZ", "A-GLAZ"),
    "room": ("AREA", "ROOM", "SPACE", "A-AREA", "FLOOR"),
    "column": ("COL", "S-COL", "PILLAR"),
}


def classify_layer(name: str) -> str | None:
    u = name.upper()
    for key in ("wall_int", "door", "window", "room", "column", "wall_ext"):
        if any(k in u for k in KEYS[key]):
            return key
    return None


def _area(pts):
    a = 0.0
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        a += x1 * y2 - x2 * y1
    return abs(a) / 2


def _perim(pts, closed=True):
    seq = pts + pts[:1] if closed else pts
    return sum(math.dist(a, b) for a, b in zip(seq, seq[1:]))


def _inside(pt, poly):
    x, y = pt
    inside = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1:
            inside = not inside
    return inside


def _parallel_gap(segs, lo=60, hi=400):
    """Most common distance between parallel, overlapping wall lines (wall thickness estimate)."""
    gaps = defaultdict(int)
    segs = [s for s in segs if math.dist(*s) > 500][:600]
    for i, (a, b) in enumerate(segs):
        ux, uy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(ux, uy); ux, uy = ux / L, uy / L
        for c, d in segs[i + 1:]:
            vx, vy = d[0] - c[0], d[1] - c[1]
            L2 = math.hypot(vx, vy)
            if abs(ux * vy - uy * vx) / L2 > 0.02:
                continue
            dist = abs((c[0] - a[0]) * -uy + (c[1] - a[1]) * ux)
            if lo <= dist <= hi:
                gaps[round(dist / 5) * 5] += 1
    return max(gaps.items(), key=lambda kv: kv[1])[0] if gaps else None


def takeoff(src, layer_map: dict | None = None, defaults: dict | None = None) -> dict:
    doc = dxf_engine.load(src)
    k = dxf_engine.units_scale(doc)
    data = dxf_engine.extract(doc)
    lm = dict(layer_map or {})
    cls = {name: lm.get(name, classify_layer(name)) for name in data["layers"]}
    for p in data["prims"]:
        cls.setdefault(p["layer"], lm.get(p["layer"], classify_layer(p["layer"])))
    d = {"ext_t": 225, "int_t": 150, "door_w": 900, "win_w": 1200}
    d.update(defaults or {})

    wall_len = {"wall_ext": 0.0, "wall_int": 0.0}
    wall_segs = {"wall_ext": [], "wall_int": []}
    closed_walls = []
    rooms, columns = [], []
    texts = [p for p in data["prims"] if p["t"] == "text"]
    for p in data["prims"]:
        c = cls.get(p["layer"])
        if p["t"] != "pl":
            continue
        pts = [tuple(q) for q in p["pts"]]
        if c in wall_len:
            L = _perim(pts, p.get("closed"))
            wall_len[c] += L
            seq = pts + pts[:1] if p.get("closed") else pts
            wall_segs[c] += list(zip(seq, seq[1:]))
            if p.get("closed"):
                closed_walls.append((pts, _area(pts), c))
        elif c == "room" and p.get("closed") and len(pts) >= 3:
            a = _area(pts) / 1e6
            if a > 0.5:
                name = next((t["s"] for t in texts if _inside(t["p"], pts)), f"Room {len(rooms)+1}")
                rooms.append({"name": name, "area": round(a, 2), "perimeter": round(_perim(pts) / 1000, 2),
                              "pts": pts})
        elif c == "column" and p.get("closed"):
            a = _area(pts)
            if a < 1.5e6:
                xs = [q[0] for q in pts]; ys = [q[1] for q in pts]
                columns.append({"b": round(max(xs) - min(xs)), "h": round(max(ys) - min(ys)),
                                "pos": [(max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2]})
    # wall thickness estimates
    t_ext = _parallel_gap(wall_segs["wall_ext"]) or d["ext_t"]
    t_int = _parallel_gap(wall_segs["wall_int"]) or d["int_t"]
    # building outline: largest closed polyline on wall/room/any layer, else extents
    outline = None
    ex = data["extents"]
    ew, eh = max(ex[2] - ex[0], 1), max(ex[3] - ex[1], 1)

    def is_sheet_frame(pts):
        xs = [q[0] for q in pts]; ys = [q[1] for q in pts]
        return (max(xs) - min(xs)) >= 0.85 * ew and (max(ys) - min(ys)) >= 0.85 * eh

    cands = [cw for cw in closed_walls if not is_sheet_frame(cw[0])]
    if cands:
        outline = max(cands, key=lambda c: c[1])[0]
    if outline is None:
        allpts = [q for p in data["prims"] if p["t"] == "pl" and cls.get(p["layer"]) in ("wall_ext", "wall_int") for q in p["pts"]]
        if not allpts:
            allpts = [q for p in data["prims"] if p["t"] == "pl" for q in p["pts"]]
        xs = [q[0] for q in allpts]; ys = [q[1] for q in allpts]
        outline = [(min(xs), min(ys)), (max(xs), min(ys)), (max(xs), max(ys)), (min(xs), max(ys))]
    gross_area = _area(outline) / 1e6
    ext_perim = _perim(outline) / 1000
    ext_centre = ext_perim - 4 * t_ext / 1000   # centreline of external wall (rectilinear approx)
    # internal walls: double lines → half total length; if lines on the ext layer exceed 2 outlines, treat rest as internal
    int_centre = wall_len["wall_int"] / 2 / 1000
    ext_lines_total = wall_len["wall_ext"] / 1000
    extra_on_ext = max(ext_lines_total - 2 * ext_perim + 8 * t_ext / 1000, 0)
    if extra_on_ext > 0.5:
        int_centre += extra_on_ext / 2
    # openings from INSERTs
    openings = []
    msp = doc.modelspace()
    for ins in msp.query("INSERT"):
        layer = ins.dxf.layer
        name = ins.dxf.name
        c = cls.get(layer) or classify_layer(name)
        if c not in ("door", "window"):
            u = name.upper()
            c = "door" if "DOOR" in u or re.match(r"^D\d", u) else ("window" if "WIN" in u or re.match(r"^W\d", u) else None)
        if not c:
            continue
        m = re.search(r"(\d{3,4})", name)
        width = None
        if m:
            width = float(m.group(1))
        else:
            try:
                bb = ezbbox.extents(doc.blocks[name], fast=True)
                width = max(bb.size.x, bb.size.y) * abs(ins.dxf.get("xscale", 1.0)) * k
            except Exception:
                width = d["door_w"] if c == "door" else d["win_w"]
        p = ins.dxf.insert
        openings.append({"type": c, "name": name, "width": round(width), "pos": [p.x * k, p.y * k],
                         "external": _near_outline((p.x * k, p.y * k), outline, t_ext * 1.5)})
    by_type = defaultdict(lambda: {"count": 0, "width": 0, "external": 0})
    for o in openings:
        key = f"{o['type']}-{o['width']}"
        by_type[key]["count"] += 1
        by_type[key]["width"] = o["width"]
        by_type[key]["type"] = o["type"]
        by_type[key]["external"] += 1 if o["external"] else 0
    net_floor = sum(r["area"] for r in rooms) if rooms else gross_area - (ext_centre * t_ext + int_centre * t_int) / 1000
    return {
        "gross_floor_area_m2": round(gross_area, 2),
        "net_floor_area_m2": round(net_floor, 2),
        "external_perimeter_m": round(ext_perim, 2),
        "external_wall_centreline_m": round(ext_centre, 2),
        "internal_wall_centreline_m": round(int_centre, 2),
        "external_wall_thickness_mm": t_ext,
        "internal_wall_thickness_mm": t_int,
        "rooms": [{k2: v for k2, v in r.items() if k2 != "pts"} for r in rooms],
        "openings": dict(by_type),
        "opening_list": openings,
        "columns": {"count": len(columns), "sizes": sorted({f"{c['b']}x{c['h']}" for c in columns})},
        "layers": cls,
        "outline": [[round(x), round(y)] for x, y in outline],
        "extents": data["extents"],
        "prims": data["prims"],
    }


def _near_outline(pt, outline, tol):
    best = 1e18
    for a, b in zip(outline, outline[1:] + outline[:1]):
        best = min(best, dxf_engine._seg_dist(pt[0], pt[1], a, b))
    return best <= tol + 300
