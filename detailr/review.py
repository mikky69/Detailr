"""Engineering review of a detail drawing: fixes what can be fixed safely, flags the rest.

Each issue: {"n", "severity": "fixed"|"error"|"warning"|"info", "title", "detail", "clause", "pos": [x, y] | None}

Automatic fixes (drawing only – never changes design intent):
  • duplicate / overlapping line work removed (common in exported drawings)
  • zero-length segments removed
  • overlapping labels moved apart
  • bars redrawn with code minimum bend radii (done by dxf_engine.apply_bend_radii, counted here)
Checks (flagged with clouds on the PDF for the engineer to resolve):
  • non-standard bar sizes, one mark used for two diameters/spacings
  • link spacing (beams 0.75d / columns 12Ø or 20Ø) and link diameter ≥ main bar Ø/4
  • very close spacing (congestion), bars longer than 12 m stock length
  • cover notes below code minimum (foundations, general)
  • dimension text that does not match the drawn length (DXF/DWG)
  • reinforcement drawn without a bar mark, gaps in bar-mark numbering
"""
from __future__ import annotations

import math
import re
from collections import defaultdict

from . import standards

CL = {
    "BS": {"size": "BS 4449 Table 1", "mark": "BS 8666 cl. 5", "link_beam": "BS 8110-1 cl. 3.4.5.5 (≤ 0.75d)",
           "link_col": "BS 8110-1 cl. 3.12.7.1 (≤ 12Ø smallest main bar)", "link_dia": "BS 8110-1 cl. 3.12.7.1 (≥ Ø/4)",
           "clear": "BS 8110-1 cl. 3.12.11.1", "cover": "BS 8110-1 Tables 3.3/3.4, cl. 3.3.1.4", "stock": "BS 8666 / BS 4449 stock lengths",
           "slab": "BS 8110-1 cl. 3.12.11.2.7 (≤ 3d, 750 mm)", "dims": "BS 8888 / BS EN ISO 129-1"},
    "EC": {"size": "BS 4449 / EN 10080", "mark": "BS 8666 cl. 5", "link_beam": "EN 1992-1-1 cl. 9.2.2(6) (≤ 0.75d)",
           "link_col": "EN 1992-1-1 cl. 9.5.3(3) + UK NA (≤ min(20Ø, b, 400))", "link_dia": "EN 1992-1-1 cl. 9.5.3(1) (≥ max(6, Ø/4))",
           "clear": "EN 1992-1-1 cl. 8.2(2)", "cover": "EN 1992-1-1 cl. 4.4.1 / BS 8500-1", "stock": "BS 8666 / BS 4449 stock lengths",
           "slab": "EN 1992-1-1 cl. 9.3.1.1(3) (≤ 3h, 400 mm)", "dims": "BS EN ISO 129-1"},
}


def _key(pts, q=1.0):
    a = tuple((round(x / q), round(y / q)) for x, y in pts)
    return min(a, a[::-1])


def _tbox(t):
    w = len(t["s"]) * t["h"] * 0.6
    x, y = t["p"]
    if t.get("align") == "center":
        x -= w / 2
    elif t.get("align") == "right":
        x -= w
    return [x, y, x + w, y + t["h"]]


def _overlap(a, b):
    ix = min(a[2], b[2]) - max(a[0], b[0])
    iy = min(a[3], b[3]) - max(a[1], b[1])
    if ix <= 0 or iy <= 0:
        return 0.0
    return ix * iy / max(min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])), 1e-9)


def _seg(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    t = 0 if L2 == 0 else max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def prota_checks(pa: dict, family: str, add, prims=None):
    """Checks for Prota-style sheets (call-ups without bar marks). pa = prota.analyse_page result (model coords)."""
    from . import prota as P
    cl = CL[family]
    kind = pa.get("kind")
    bars = pa.get("bars", [])
    # call-ups without a bar count, e.g. "Y16(BB)"
    for t in (prims or []):
        if t["t"] != "text":
            continue
        u = t["s"].strip().upper().replace(" ", "")
        if re.fullmatch(r"[YTHR]\d{1,2}\((TT|BB|TB|BT)\)", u):
            add("error", f"'{t['s']}' has no number of bars", "Every call-up must state how many bars (e.g. 2Y16(BB)).",
                cl["mark"], t["p"])
    if kind == "column":
        mains = defaultdict(list)
        for b in bars:
            if b["kind"] == "main" and b.get("tag"):
                mains[b["tag"]].append(b["dia"])
        sizes = pa.get("sizes", {})
        for b in bars:
            if b["kind"] != "dist" or not b.get("spacing") or not b.get("tag") or b["dia"] > 12:
                continue
            m = mains.get(b["tag"])
            if not m:
                continue
            phi = min(m)
            sz = sizes.get(b["tag"], {})
            bmin = min(sz.get("a", 999), sz.get("b", 999))
            lim = 12 * phi if family == "BS" else min(20 * phi, bmin, 400)
            if b["spacing"] > lim:
                add("error", f"{b['tag']}: links {b['text']} – spacing {b['spacing']} mm > {lim:.0f} mm",
                    f"Main bars Ø{phi}: maximum link spacing is {'12Ø' if family == 'BS' else 'min(20Ø, b, 400)'}.",
                    cl["link_col"], b["pos"])
            if b["dia"] < max(max(m) / 4, 6):
                add("error", f"{b['tag']}: link Ø{b['dia']} too small for Ø{max(m)} main bars", "", cl["link_dia"], b["pos"])
    if kind == "beam":
        d = (pa.get("beam_h") or 450) - 50
        for b in bars:
            if b["kind"] == "link" and b.get("spacing") and b["spacing"] > 0.75 * d:
                add("warning", f"{b['text']}: link spacing {b['spacing']} mm > 0.75d ≈ {0.75*d:.0f} mm",
                    f"Beam depth read as about {pa.get('beam_h')} mm.", cl["link_beam"], b["pos"])


def run(data: dict, family: str = "BS", fix: bool = True, filleted: int = 0, prota_page: dict | None = None) -> dict:
    family = standards.code(family)
    cl = CL[family]
    prims = data["prims"]
    issues = []

    def add(sev, title, detail="", clause="", pos=None):
        issues.append({"severity": sev, "title": title, "detail": detail, "clause": clause,
                       "pos": [round(pos[0], 1), round(pos[1], 1)] if pos else None})

    # ---------------- automatic clean-up
    if fix:
        # tolerances follow the drawing size: a model in mm uses ~1 mm, a PDF page read without a
        # scale (paper mm) a few hundredths – otherwise small lettering is "de-duplicated" away
        xs = [x for p in prims if p["t"] == "pl" for x, _ in p["pts"][:2]]
        ys = [y for p in prims if p["t"] == "pl" for _, y in p["pts"][:2]]
        diag = math.hypot(max(xs) - min(xs), max(ys) - min(ys)) if xs else 1e5
        q = min(1.0, max(diag * 2e-5, 1e-4))
        seen, keep, dups, zero = set(), [], 0, 0
        for p in prims:
            if p["t"] == "pl":
                if len(p["pts"]) == 2 and math.dist(p["pts"][0], p["pts"][1]) < min(0.5, q * 5):
                    zero += 1
                    continue
                k = (p.get("role"), _key(p["pts"], q))
                if k in seen:
                    dups += 1
                    continue
                seen.add(k)
            keep.append(p)
        prims[:] = keep
        if dups:
            add("fixed", f"{dups} duplicate line(s) removed", "Identical, overlapping line work was drawn twice "
                "(typical of exported drawings) – it prints heavier than intended.")
        if zero:
            add("fixed", f"{zero} zero-length segment(s) removed")
        texts = [p for p in prims if p["t"] == "text" and abs(p.get("rot", 0) or 0) < 1]
        placed, moved = [], 0
        for t in sorted(texts, key=lambda t: (-t["p"][1], t["p"][0])):
            box = _tbox(t)
            tries = 0
            while any(_overlap(box, b) > 0.25 for b in placed) and tries < 6:
                t["p"] = [t["p"][0], t["p"][1] - t["h"] * 1.35]
                box = _tbox(t)
                tries += 1
            if tries:
                moved += 1
            placed.append(box)
        if moved:
            add("fixed", f"{moved} overlapping label(s) moved apart", "Labels that printed on top of each other were "
                "shifted down by one line so every call-up is legible.")
    if filleted:
        add("fixed", f"{filleted} bar(s) redrawn with minimum bend radii",
            "Sharp corners replaced by the minimum former radius (4Ø for Ø ≤ 16, 7Ø above).",
            "BS 8666 Table 2" if family == "BS" else "EN 1992-1-1 Table 8.1N")

    if prota_page:
        prota_checks(prota_page, family, add, prims)
    # ---------------- bar-mark checks
    marks = data.get("marks", [])
    # keywords only from labels/titles – not from general-notes paragraphs (which mention C30, foundations…)
    alltext = " ".join(p["s"] for p in prims if p["t"] == "text" and len(p["s"]) <= 60
                       and not re.match(r"^\s*\d+\.\s", p["s"]) and "NOTE" not in p["s"].upper()).upper()
    by = defaultdict(list)
    for m in marks:
        by[m["mark"]].append(m)
        if m["dia"] not in standards.REBAR:
            add("error", f"{m['text']}: {m['grade']}{m['dia']} is not a standard bar size",
                "Standard sizes: 6, 8, 10, 12, 16, 20, 25, 32, 40 mm.", cl["size"], m["pos"])
        if m.get("length") and m["length"] > 12000:
            add("warning", f"{m['text']}: bar length {m['length']} mm exceeds 12 m stock length",
                "Show a lap (or coupler) position and split the bar mark.", cl["stock"], m["pos"])
    for mk, lst in by.items():
        dias = {x["dia"] for x in lst}
        if len(dias) > 1:
            add("error", f"Bar mark {mk:02d} used for different diameters {sorted(dias)}",
                "Each bar mark must describe one bar type.", cl["mark"], lst[0]["pos"])
        sp = {x["spacing"] for x in lst if x["spacing"]}
        if len(sp) > 1:
            add("error", f"Bar mark {mk:02d} called up at different spacings {sorted(sp)}",
                "Same mark, different spacing – one of the call-ups is wrong or a new mark is needed.", cl["mark"], lst[0]["pos"])
    mains = sorted({m["dia"] for m in marks if not m["spacing"] and m["dia"] >= 10 and m["dia"] in standards.REBAR})
    links = [m for m in marks if m["spacing"] and m["dia"] <= 12]
    is_col = "COLUMN" in alltext
    is_slab = "SLAB" in alltext
    for m in links:
        s = m["spacing"]
        if is_col and mains:
            lim = 12 * mains[0] if family == "BS" else min(20 * mains[0], 400)
            if s > lim:
                add("error", f"{m['text']}: link spacing {s} mm > {lim} mm",
                    f"Column links must not exceed {'12' if family == 'BS' else '20'} × smallest main bar ({mains[0]} mm).",
                    cl["link_col"], m["pos"])
        elif s > 300 and not is_slab:
            add("warning", f"{m['text']}: spacing {s} mm is large for links",
                "Check against 0.75d of the beam (e.g. d = 400 mm → 300 mm max).", cl["link_beam"], m["pos"])
        elif is_slab and s > (750 if family == "BS" else 400):
            add("warning", f"{m['text']}: slab bar spacing {s} mm too wide", "", cl["slab"], m["pos"])
        if s < 75:
            add("warning", f"{m['text']}: spacing {s} mm is very tight", "Check clear gap ≥ max(Ø, aggregate + 5 mm) "
                "and that concrete can be placed.", cl["clear"], m["pos"])
        if mains and m["dia"] < max(mains[-1] / 4, 6):
            add("error", f"{m['text']}: link Ø{m['dia']} too small for Ø{mains[-1]} main bars",
                f"Minimum link size is {max(math.ceil(mains[-1] / 4), 6)} mm.", cl["link_dia"], m["pos"])
    # ---------------- cover notes
    for p in prims:
        if p["t"] != "text":
            continue
        mm = re.search(r"COVER\D{0,12}(\d{2,3})", p["s"].upper())
        if not mm:
            continue
        c = int(mm.group(1))
        found = any(k in alltext for k in ("FOUND", "FOOTING", "PAD", "PILE"))
        need = (50 if family == "BS" else 75) if found else 20
        if c < need:
            add("error" if found else "warning", f"Cover {c} mm below minimum {need} mm",
                "Foundations cast against blinding/earth need 50–75 mm." if found else "Check exposure class.", cl["cover"], p["p"])
    # ---------------- dimension overrides (DXF/DWG)
    for d in data.get("dim_issues", []):
        add("error", f"Dimension text '{d['text']}' but drawn length is {d['measured']:.0f} mm",
            "A dimension was overwritten by hand – check which value is right.", cl["dims"], d["pos"])
    # ---------------- unlabelled reinforcement, numbering gaps
    bars = [p for p in prims if p["t"] == "pl" and p.get("role") == "rebar" and len(p["pts"]) >= 3]
    lone = []
    for b in bars:
        if not any(min(_seg(m["pos"], b["pts"][i], b["pts"][i + 1]) for i in range(len(b["pts"]) - 1)) < 1500 for m in marks):
            lone.append(b)
    if lone and marks:
        add("info", f"{len(lone)} reinforcement bar(s) without a nearby bar mark", "Every bar shown should be called up.",
            cl["mark"], lone[0]["pts"][len(lone[0]["pts"]) // 2])
    nums = sorted(by)
    if nums:
        gaps = sorted(set(range(nums[0], nums[-1] + 1)) - set(nums))
        if gaps and len(gaps) <= 20:
            add("info", f"Bar mark numbers missing: {', '.join(f'{g:02d}' for g in gaps)}",
                "Not an error if they appear on other sheets.", cl["mark"])
    order = {"error": 0, "warning": 1, "fixed": 2, "info": 3}
    issues.sort(key=lambda i: order[i["severity"]])
    for k, i in enumerate(issues, 1):
        i["n"] = k
    counts = defaultdict(int)
    for i in issues:
        counts[i["severity"]] += 1
    return {"issues": issues, "counts": dict(counts)}


def dimension_mismatches(doc, k: float = 1.0) -> list[dict]:
    out = []
    try:
        for d in doc.modelspace().query("DIMENSION"):
            txt = (d.dxf.get("text", "") or "").strip()
            if not txt or "<>" in txt:
                continue
            m = re.search(r"\d+(?:\.\d+)?", txt.replace(",", ""))
            if not m:
                continue
            try:
                meas = float(d.get_measurement()) * k
            except Exception:
                continue
            val = float(m.group(0))
            if meas > 0 and abs(val - meas) / meas > 0.01 and abs(val * 1000 - meas) / meas > 0.01:
                p = d.dxf.get("defpoint")
                out.append({"text": txt, "measured": meas, "val": val, "pos": [p.x * k, p.y * k] if p else None})
    except Exception:
        pass
    # Detail views drawn ENLARGED (Prota, Orion… draw sections ×2.5 next to a 1:50 elevation) show the
    # real size on purpose: several dimensions sharing one standard ratio is a scaled view, not an error.
    STD = (1.25, 2, 2.5, 4, 5, 10, 0.5, 0.4, 0.25, 0.2, 0.1)
    def ratio(o):
        return o["measured"] / o["val"] if o["val"] else 0
    keep = []
    for o in out:
        r = ratio(o)
        same = sum(1 for q in out if r and abs(ratio(q) - r) <= 0.02 * r)
        if any(abs(r - f) <= 0.02 * f for f in STD) and same >= 2:
            continue
        keep.append(o)
    return keep
