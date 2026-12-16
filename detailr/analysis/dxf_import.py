"""Build an analysis model from line work in a DXF (2D elevation or 3D wireframe)."""
from __future__ import annotations

import math

from ezdxf import disassemble

from .. import dxf_engine


def lines_from_dxf(src, layers=None):
    doc = dxf_engine.load(src)
    k = dxf_engine.units_scale(doc) / 1000.0  # -> metres
    segs = []
    for e in disassemble.recursive_decompose(doc.modelspace()):
        lay = e.dxf.get("layer", "0")
        if layers and lay not in layers:
            continue
        t = e.dxftype()
        try:
            if t == "LINE":
                s, en = e.dxf.start, e.dxf.end
                segs.append(((s.x * k, s.y * k, s.z * k), (en.x * k, en.y * k, en.z * k), lay))
            elif t == "LWPOLYLINE":
                el = e.dxf.get("elevation", 0) * k
                pts = [(p[0] * k, p[1] * k, el) for p in e.get_points("xy")]
                if e.closed:
                    pts.append(pts[0])
                segs += [(a, b, lay) for a, b in zip(pts, pts[1:])]
            elif t == "POLYLINE":
                pts = [(v.dxf.location.x * k, v.dxf.location.y * k, v.dxf.location.z * k) for v in e.vertices]
                if e.is_closed:
                    pts.append(pts[0])
                segs += [(a, b, lay) for a, b in zip(pts, pts[1:])]
        except Exception:
            continue
    return segs


def build_model(segs, code="BS", tol=0.005, support="fixed", section_by_role=None, dim=None):
    if not segs:
        raise ValueError("No LINE/POLYLINE entities found on the selected layers.")
    is3d = any(abs(a[2]) > 1e-6 or abs(b[2]) > 1e-6 for a, b, _ in segs)

    def to_model(p):
        # CAD convention: Z up in 3D; in 2D elevations Y is up
        return (p[0], p[2], p[1]) if is3d else (p[0], p[1], 0.0)

    segs = [(to_model(a), to_model(b), lay) for a, b, lay in segs]
    # shift to origin
    minx = min(min(a[0], b[0]) for a, b, _ in segs)
    miny = min(min(a[1], b[1]) for a, b, _ in segs)
    minz = min(min(a[2], b[2]) for a, b, _ in segs)
    segs = [((a[0] - minx, a[1] - miny, a[2] - minz), (b[0] - minx, b[1] - miny, b[2] - minz), lay) for a, b, lay in segs]
    nodes = []

    def node_id(p):
        for i, q in enumerate(nodes):
            if math.dist(p, q) <= tol:
                return i
        nodes.append(p)
        return len(nodes) - 1

    raw = []
    for a, b, lay in segs:
        if math.dist(a, b) <= tol:
            continue
        raw.append((node_id(a), node_id(b), lay))
    # split members where another node lies on them (T-junctions)
    members = []
    for i, j, lay in raw:
        pi, pj = nodes[i], nodes[j]
        L = math.dist(pi, pj)
        inner = []
        for n, p in enumerate(nodes):
            if n in (i, j):
                continue
            t = sum((p[k] - pi[k]) * (pj[k] - pi[k]) for k in range(3)) / (L * L)
            if 0 < t < 1:
                proj = [pi[k] + t * (pj[k] - pi[k]) for k in range(3)]
                if math.dist(proj, p) <= tol:
                    inner.append((t, n))
        chain = [i] + [n for _, n in sorted(inner)] + [j]
        for a, b in zip(chain, chain[1:]):
            members.append((a, b, lay))
    # dedupe
    seen, uniq = set(), []
    for a, b, lay in members:
        key = (min(a, b), max(a, b))
        if key not in seen:
            seen.add(key)
            uniq.append((a, b, lay))
    sec = section_by_role or {}
    sections = [{"id": "COL", "type": "steel", "name": sec.get("column", "UC 203x203x46")},
                {"id": "BM", "type": "steel", "name": sec.get("beam", "UB 356x171x51")},
                {"id": "TR", "type": "steel", "name": sec.get("truss", "L 70x70x7")}]
    mlist = []
    for k, (a, b, lay) in enumerate(uniq):
        pa, pb = nodes[a], nodes[b]
        L = math.dist(pa, pb)
        vertical = abs(pb[1] - pa[1]) / L > 0.97
        u = lay.upper()
        truss = any(s in u for s in ("TRUSS", "BRAC", "WEB", "LACING"))
        sid = "TR" if truss else ("COL" if vertical else "BM")
        mlist.append({"id": f"M{k+1}", "i": a + 1, "j": b + 1, "section": sid, "truss": truss, "layer": lay})
    ymin = min(p[1] for p in nodes)
    supports = [{"node": n + 1, "fix": support} for n, p in enumerate(nodes) if abs(p[1] - ymin) <= tol]
    model = {"name": "Imported from DXF", "dim": dim or (3 if is3d else 2), "code": code, "self_weight": True,
             "nodes": [{"id": n + 1, "x": round(p[0], 4), "y": round(p[1], 4), "z": round(p[2], 4)} for n, p in enumerate(nodes)],
             "sections": sections, "members": mlist, "supports": supports, "member_loads": [], "node_loads": []}
    return model


def model_from_dxf(src, layers=None, **kw):
    return build_model(lines_from_dxf(src, layers), **kw)
