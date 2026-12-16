"""Whole-set reading for ProtaStructure-style drawing sets (call-ups without bar marks).

Steps
 1. every sheet is read at paper size; its own scale is found from its link/bar distribution
    lines and dimension figures (works for "fit to page" prints).
 2. grid spacings measured on the beam elevation sheets give the scale of plan sheets.
 3. reinforcement is collected once per sheet: beam call-ups that only repeat in section views
    are ignored; base (BT-n) and column (CT-n) bars are multiplied by how many times each type
    appears on the layout plans.
 4. concrete: column sizes "(450x230)", base plan sizes, beam lengths from link runs, slab panels
    bounded by beams on the floor layout.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

from .. import dxf_engine, prota, standards

KIND_MAP = {"foundation": "foundation", "column": "column", "beam": "beam", "slab": "slab", "layout": "layout",
            "stair": "stair", "notes": "notes", "detail": "detail", "other": "other"}


def is_prota_style(page_prims: list) -> bool:
    hits = 0
    for prims in page_prims:
        for p in prims:
            if p["t"] == "text":
                c = prota.parse_callup(p["s"])
                if c and c["kind"] in ("link", "long") or (c and c["kind"] == "dist" and "-" in p["s"]):
                    hits += 1
    return hits >= 8


def _slab_panels(prims, scale):
    lines = prota._merged_lines(prims, 8)
    heavy = Counter(l[3] for l in lines if l[2] > 20).most_common(4)
    keep = {l for l, _ in heavy}
    labs = [(p["s"], prota._center(p)) for p in prims if p["t"] == "text" and re.match(r"^\d?S\d+[A-Z]?$", p["s"].strip())]
    d_vals = [int(m.group(1)) for p in prims if p["t"] == "text" for m in [re.search(r"D\s*=\s*(\d{2,3})", p["s"].upper())] if m]
    panels = []
    for s, (x, y) in labs:
        L = R = D = U = None
        for a, b, Ln, lay, o in lines:
            if lay not in keep:
                continue
            if o == "v" and min(a[1], b[1]) <= y <= max(a[1], b[1]):
                if a[0] < x and (L is None or a[0] > L): L = a[0]
                if a[0] > x and (R is None or a[0] < R): R = a[0]
            if o == "h" and min(a[0], b[0]) <= x <= max(a[0], b[0]):
                if a[1] < y and (D is None or a[1] > D): D = a[1]
                if a[1] > y and (U is None or a[1] < U): U = a[1]
        if None in (L, R, D, U):
            continue
        w, h = (R - L) * scale, (U - D) * scale
        if 300 < w < 15000 and 300 < h < 15000:
            panels.append({"tag": s, "w": round(w), "h": round(h), "area": round(w * h / 1e6, 2)})
    thick = Counter(d_vals).most_common(1)[0][0] if d_vals else 150
    return panels, thick


def _base_sizes(prims, scale):
    tags = [(p["s"].strip(), prota._center(p)) for p in prims if p["t"] == "text" and re.match(r"^BT-?\d+$", p["s"].strip())]
    closed = []
    for p in prims:
        if p["t"] != "pl" or len(p["pts"]) < 4 or "REINF" in p["layer"]:
            continue
        if p.get("closed") or math.dist(p["pts"][0], p["pts"][-1]) < 0.5:
            xs = [q[0] for q in p["pts"]]; ys = [q[1] for q in p["pts"]]
            w, h = max(xs) - min(xs), max(ys) - min(ys)
            if 6 < w < 80 and 6 < h < 80:
                closed.append((min(xs), max(ys), w, h))
    out = {}
    for t, (x, y) in tags:
        best = min(closed, key=lambda r: math.hypot(r[0] - x, r[1] - y), default=None)
        if best and math.hypot(best[0] - x, best[1] - y) < 10:
            a, b = round(best[2] * scale / 25) * 25, round(best[3] * scale / 25) * 25
            out[t.replace("BT", "BT-").replace("--", "-")] = {"a": a, "b": b}
    return out


def analyse_set(pages: list, overrides: dict | None = None) -> dict:
    ov = {int(k): v for k, v in (overrides or {}).items()}
    prims_by = {}
    res = {}
    for pg in pages:
        if not pg.get("dxf"):
            continue
        prims_by[pg["page"]] = dxf_engine.extract(dxf_engine.load(pg["dxf"]))["prims"]
    forced = {p: ov[p].get("scale") for p in ov if ov[p].get("scale")}
    # pass 1 – per sheet
    for n, prims in prims_by.items():
        res[n] = prota.analyse_page(prims, n, scale_hint=forced.get(n))
        if forced.get(n):
            res[n] = prota.analyse_page(prims, n, scale_hint=forced[n], force_scale=True)
    # grid spacings from beam elevations → plan sheets
    spacing = defaultdict(list)
    for n, r in res.items():
        if r["kind"] == "beam" and r["scale"] and r["scale_support"] >= 5:
            for k, v in prota.grid_spacings_from_details(prims_by[n], r["scale"]).items():
                spacing[k].append(v)
    spacing = {k: sorted(v)[len(v) // 2] for k, v in spacing.items()}
    plan_scale = {}
    for n, r in res.items():
        if r["kind"] in ("layout", "slab") or (r["kind"] not in ("beam", "column", "foundation") and not r["scale"]):
            sc, sup = prota.plan_scale_from_grid(prims_by[n], spacing)
            if sc and not forced.get(n):
                plan_scale[n] = sc
                if r["kind"] == "slab" and (not r["scale"] or abs(r["scale"] / sc - 1) > 0.05):
                    res[n] = prota.analyse_page(prims_by[n], n, scale_hint=sc, force_scale=True)
                res[n]["scale"] = sc
                res[n]["scale_support"] = sup
                res[n]["scale_from"] = "grid"
    # pass 2 – kinds, counts
    info, warnings = [], []
    tag_count = defaultdict(int)
    for n, r in res.items():
        if r["kind"] == "layout":
            c = Counter(t["tag"] for t in r["tags"])
            for k, v in c.items():
                tag_count[k] = max(tag_count[k], v)
    roof_pages = {n for n, prims in prims_by.items() if sum(1 for p in prims if p["t"] == "text" and p["s"].upper().startswith("RF.")) >= 3}
    for pg in pages:
        n = pg["page"]
        r = res.get(n)
        if not r:
            info.append({"page": n, "kind": "other", "title": f"Page {n} (image only)", "include": False, "scale": None,
                         "scale_detected": None, "marks": 0})
            continue
        o = ov.get(n, {})
        kind = o.get("kind") or KIND_MAP.get(r["kind"], "other")
        title = {"foundation": "Bases (BT) detailing", "column": "Column (CT) detailing", "slab": "Slab bar layout",
                 "layout": "Layout plan", "stair": "Staircase details", "notes": "Notes (drawn as lines)"}.get(kind, kind.title())
        if kind == "beam":
            title = "Roof beams detailing" if n in roof_pages else "Floor beams detailing"
        if kind == "layout" and r.get("slab_d"):
            title = "Floor beams & slab layout"
        include = o.get("include", kind not in ("notes", "other", "layout"))
        info.append({"page": n, "kind": kind, "title": title, "include": bool(include),
                     "scale": round(r["scale"], 1) if r["scale"] else None,
                     "scale_detected": round(r["scale"], 1) if r["scale"] else None,
                     "scale_from": r.get("scale_from", "drawing") if r["scale"] else None,
                     "marks": r["callups"], "roof": n in roof_pages})
        if r.get("warning") and include and kind not in ("layout", "notes", "stair"):
            warnings.append(f"Page {n}: {r['warning']}.")
    # pass 3 – reinforcement rows
    rows = []
    for i in info:
        if not i["include"]:
            continue
        r = res[i["page"]]
        el = i["kind"] if i["kind"] in ("foundation", "column", "beam", "slab", "stair") else "detail"
        agg = defaultdict(lambda: {"n": 0})
        for b in r["bars"]:
            mult = 1
            member = i["title"]
            if el in ("foundation", "column") and b.get("tag"):
                mult = tag_count.get(b["tag"], 0) or 1
                member = b["tag"]
                if not tag_count.get(b["tag"]):
                    warnings.append(f"{b['tag']} not found on a layout plan – counted once.")
            key = (member, b["kind"], b["grade"], b["dia"], b["length"], b.get("layer") or "", mult)
            a = agg[key]
            a["n"] += b["n"]
            a["text"] = b["text"]; a["how"] = b["how"]
        for (member, kind, g, dia, L, layer, mult), a in agg.items():
            rows.append({"member": member, "mark": a["text"], "type": g, "dia": dia, "n_members": mult,
                         "n_each": a["n"], "length": L, "shape": "", "source": a["how"], "element": el,
                         "pages": [i["page"]], "kind": kind,
                         "include": True})
    for r in rows:
        r["total"] = r["n_members"] * r["n_each"]
        r["kg"] = round(r["total"] * r["length"] / 1000 * standards.bar_mass(r["dia"]), 2)
    # pass 4 – concrete schedules
    footings, columns, beams, slabs = [], [], [], []
    for i in info:
        if not i["include"]:
            continue
        n = i["page"]; r = res[n]
        if i["kind"] == "foundation" and r["scale"]:
            for tag, sz in _base_sizes(prims_by[n], r["scale"]).items():
                footings.append({"tag": tag, "a": sz["a"], "b": sz["b"], "c": 450, "n": tag_count.get(tag, 1) or 1,
                                 "page": n, "count_found": bool(tag_count.get(tag)), "include": True})
            if footings:
                warnings.append("Base depths are not readable from this PDF – 450 mm assumed (edit in the member table).")
        if i["kind"] == "column":
            levels = [float(m.group(0).replace("±", "")) for p in prims_by[n] if p["t"] == "text"
                      for m in [re.fullmatch(r"[+\-±]\d+\.\d{2}", p["s"].strip())] if m]
            h = round((max(levels) - min(levels)) * 1000) if len(levels) >= 2 else None
            for tag, sz in r["sizes"].items():
                if "a" in sz:
                    columns.append({"tag": tag, "a": sz["a"], "b": sz["b"], "n": tag_count.get(tag, 1) or 1, "h": h,
                                    "page": n, "count_found": bool(tag_count.get(tag)), "include": True})
                elif "d" in sz:
                    a = round(sz["d"] * math.sqrt(math.pi) / 2)
                    columns.append({"tag": tag + f" (Ø{sz['d']})", "a": a, "b": a, "n": tag_count.get(tag, 1) or 1, "h": h,
                                    "page": n, "count_found": bool(tag_count.get(tag)), "include": True})
            if h:
                warnings.append(f"Column height taken as {h/1000:.2f} m (lowest to highest level on the column sheet) – "
                                "adjust if some columns stop at the first floor.")
        if i["kind"] == "beam" and r.get("link_run_mm"):
            hs = r.get("beam_h") or 450
            beams.append({"tag": i["title"], "length_m": round(r["link_run_mm"] / 1000 * 1.06, 1), "b": 230, "h": hs,
                          "page": n, "include": True})
    for n, r in res.items():
        if r["kind"] == "layout" and r.get("slab_d") and r["scale"]:
            panels, thick = _slab_panels(prims_by[n], r["scale"])
            if panels:
                slabs.append({"tag": f"Slab (page {n})", "area": round(sum(p["area"] for p in panels), 1), "d": thick,
                              "panels": len(panels), "page": n, "include": True})
    if beams:
        warnings.append("Beam concrete from link runs × 230 mm × depth estimated from the bar positions – check sizes.")
    # storeys: floor beams + roof beams → 2 suspended levels → ground + first
    floor_b = any(i["kind"] == "beam" and not i["roof"] for i in info)
    storeys = 2 if floor_b else 1
    total = sum(r["kg"] for r in rows)
    by_el = defaultdict(float)
    for r in rows:
        by_el[r["element"]] += r["kg"]
    # approximate building quantities from the slab panels (no architectural plan in a structural set)
    q = None
    if slabs:
        A = slabs[0]["area"]
        side = math.sqrt(A)
        q = {"gross_floor_area_m2": A, "net_floor_area_m2": round(A * 0.88, 1), "external_perimeter_m": round(4.4 * side, 1),
             "external_wall_centreline_m": round(4.4 * side - 0.9, 1), "internal_wall_centreline_m": round(A / 4.5, 1),
             "external_wall_thickness_mm": 225, "internal_wall_thickness_mm": 150, "rooms": [], "openings": {},
             "columns": {"count": sum(c["n"] for c in columns), "sizes": []}, "estimated_from_structure": True}
        warnings.append("No architectural plan in this set: walls, finishes and roof are estimated from the slab area "
                        f"({A:.0f} m²). Load the architectural plan or edit the take-off for accuracy.")
    return {"pages": info, "plan_page": None, "storeys_detected": storeys, "quantities": q, "rebar": rows,
            "footings": footings, "columns": columns, "beams": beams, "slabs": slabs, "merged": [],
            "warnings": list(dict.fromkeys(warnings)),
            "rebar_summary": {"total_kg": round(total, 1), "by_element": {k: round(v, 1) for k, v in by_el.items()}},
            "style": "prota", "grid_spacings": len(spacing)}
