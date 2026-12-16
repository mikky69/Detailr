"""Reader for ProtaStructure-style detail sheets (and similar CAD output) without bar marks.

Call-up formats understood
    12x1Y10-300     link sets: 12 sets × 1 link, Y10 at 300 (beam elevations)
    8Y12-150        distributed bars: 8 No. Y12 at 150 (bases, slabs)  – optional (TT)/(BB)/(TB)/(BT)
    2Y16(TT)        longitudinal beam bars with layer code (TT top, BB bottom, TB/BT extra)
    6Y16            column main bars
    L=1400 (Hook:120)  stated length for the call-up just above it

Lengths are measured from the drawing: the bar drawn next to each call-up. The drawing
scale is found from the drawing itself (link-set extents and dimension figures), so PDFs
printed "fit to page" still measure correctly.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

from . import standards

RE_SET = re.compile(r"^(\d+)\s*[xX×]\s*(\d+)\s*([YTHR])(\d{1,2})\s*[-–]\s*(\d{2,3})$")
RE_DIST = re.compile(r"^(\d+)\s*([YTHR])(\d{1,2})\s*[-–@]\s*(\d{2,3})\s*(?:\((TT|BB|TB|BT|T|B)\))?\s*(B\.?W\.?|E\.?W\.?|T|B)?$")
RE_LONG = re.compile(r"^(\d+)?\s*([YTHR])(\d{1,2})\s*\((TT|BB|TB|BT|T|B)\)$")
RE_MAIN = re.compile(r"^(\d+)\s*([YTHR])(\d{1,2})$")
RE_L = re.compile(r"L\s*=\s*(\d{2,5})")
RE_TAG = re.compile(r"^(BT|CT|PB|PC|F|C)\s*-?\s*(\d{1,3}[A-Z]?)$")
RE_SIZE = re.compile(r"\(?\s*(\d{3,4})\s*[xX×]\s*(\d{3,4})\s*\)?|\(\s*D\s*=\s*(\d{3,4})\s*\)")


def parse_callup(s: str):
    t = s.strip().upper().replace(" ", "")
    m = RE_SET.match(t)
    if m:
        n, legs, g, d, sp = m.groups()
        return {"kind": "link", "n": int(n) * int(legs), "grade": g, "dia": int(d), "spacing": int(sp), "text": s}
    m = RE_DIST.match(t)
    if m:
        n, g, d, sp, layer, bw = m.groups()
        return {"kind": "dist", "n": int(n) * (2 if bw and bw[0] in "BE" and "W" in bw else 1), "grade": g, "dia": int(d),
                "spacing": int(sp), "layer": layer, "text": s}
    m = RE_LONG.match(t)
    if m:
        n, g, d, layer = m.groups()
        return {"kind": "long", "n": int(n or 1), "grade": g, "dia": int(d), "layer": layer, "text": s}
    m = RE_MAIN.match(t)
    if m:
        n, g, d = m.groups()
        if int(d) in standards.REBAR:
            return {"kind": "main", "n": int(n), "grade": g, "dia": int(d), "text": s}
    return None


def _center(t):
    w = len(t["s"]) * t["h"] * 0.6
    r = math.radians(t.get("rot", 0) or 0)
    return (t["p"][0] + math.cos(r) * w / 2 - math.sin(r) * t["h"] * 0.4,
            t["p"][1] + math.sin(r) * w / 2 + math.cos(r) * t["h"] * 0.4)


def _seg_d(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    t = 0 if L2 == 0 else max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _plen(pts):
    return sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def _merged_lines(prims, min_len=4.0):
    """Horizontal / vertical segments of each layer joined end-to-end (dimension and distribution
    lines are often drawn in pieces between arrowheads). Returns (a, b, L, layer, orient)."""
    buckets = defaultdict(list)
    for p in prims:
        if p["t"] != "pl":
            continue
        for a, b in zip(p["pts"], p["pts"][1:]):
            if abs(a[1] - b[1]) < 0.15 and abs(a[0] - b[0]) > 0.2:
                buckets[(p["layer"], "h", round((a[1] + b[1]) / 2 / 0.3))].append((min(a[0], b[0]), max(a[0], b[0]), (a[1] + b[1]) / 2))
            elif abs(a[0] - b[0]) < 0.15 and abs(a[1] - b[1]) > 0.2:
                buckets[(p["layer"], "v", round((a[0] + b[0]) / 2 / 0.3))].append((min(a[1], b[1]), max(a[1], b[1]), (a[0] + b[0]) / 2))
    out = []
    for (lay, o, _), spans in buckets.items():
        spans.sort()
        cur = list(spans[0])
        for s0, s1, c in spans[1:]:
            if s0 <= cur[1] + 0.6:
                cur[1] = max(cur[1], s1)
            else:
                out.append((cur, lay, o)); cur = [s0, s1, c]
        out.append((cur, lay, o))
    res = []
    for (s0, s1, c), lay, o in out:
        L = s1 - s0
        if L < min_len:
            continue
        a, b = ((s0, c), (s1, c)) if o == "h" else ((c, s0), (c, s1))
        res.append((a, b, L, lay, o))
    return res


def detect_scale(prims, callups, exclude_layers=(), extra=0.0):
    """Model-mm per paper-mm. Votes come from distribution lines under bar/link call-ups
    ((n-1)·spacing) and from dimension figures; each vote is weighted by its length in mm and the
    heaviest cluster (±5 %) wins – so elevations beat small section views."""
    lines = [l for l in _merged_lines(prims, 8.0) if l[3] not in exclude_layers]
    votes = []

    def within(pt, a, b, o):
        lo, hi = (min(a[0], b[0]), max(a[0], b[0])) if o == "h" else (min(a[1], b[1]), max(a[1], b[1]))
        v = pt[0] if o == "h" else pt[1]
        return lo - 1 <= v <= hi + 1

    for c in callups:
        if c["kind"] not in ("link", "dist") or c["n"] < 3:
            continue
        target = (c["n"] - 1) * c["spacing"] + (extra + c["dia"] if extra else 0)
        o_text = "v" if abs(abs(c.get("rot", 0)) - 90) < 30 else "h"
        for a, b, L, lay, o in lines:
            if o == o_text and within(c["c"], a, b, o) and _seg_d(c["c"], a, b) < 6:
                votes.append((target / L, target))
    for p in prims:
        if p["t"] != "text" or not re.fullmatch(r"\d{3,5}", p["s"].strip()):
            continue
        if abs(p.get("rot", 0) or 0) > 5:
            continue          # rotated figures are mostly bar-shape dimensions (sketches are not to scale)
        v = float(p["s"])
        cx, cy = _center(p)
        o_text = "h"
        for a, b, L, lay, o in lines:
            if o == o_text and _seg_d((cx, cy), a, b) < max(p["h"] * 1.6, 1.5):
                mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                if math.dist(mid, (cx, cy)) < max(L * 0.4, p["h"] * 2):
                    votes.append((v / L, v))
    votes = [(r, w) for r, w in votes if 2 <= r <= 2000]
    if len(votes) < 3:
        return None, len(votes)
    best, wbest, nbest = None, 0, 0
    for r, _ in votes:
        grp = [(q, w) for q, w in votes if abs(q / r - 1) < 0.05]
        W = sum(w for _, w in grp)
        if W > wbest:
            best, wbest, nbest = r, W, len(grp)
    if nbest < 3:
        return None, nbest
    near = sorted(q for q, _ in votes if abs(q / best - 1) < 0.05)
    sc = near[len(near) // 2]
    for std in (10, 20, 25, 50, 75, 100, 125, 150, 200, 250, 500):
        if abs(sc / std - 1) < 0.015:
            sc = float(std)
    return sc, nbest


def page_kind(texts, callups):
    u = " ".join(t["s"] for t in texts).upper()
    kinds = Counter(c["kind"] for c in callups)
    tags = Counter(m.group(1) for t in texts for m in [RE_TAG.match(t["s"].strip().upper().replace(" ", ""))] if m)
    if not texts:
        return "notes"
    if kinds["link"] >= 3 and ("BEAM" in u):
        return "beam"
    if tags.get("CT", 0) and RE_L.search(u) and (kinds["main"] or kinds["dist"]):
        return "column"
    if tags.get("BT", 0) and kinds["dist"] >= 3:
        return "foundation"
    if kinds["dist"] >= 5 and sum(1 for c in callups if c.get("layer")) >= 3:
        return "slab"
    if tags and not callups:
        return "layout"
    if re.search(r"\b\d?S\d+\b", u) and "D=" in u.replace(" ", ""):
        return "layout"
    if "SECTION" in u and not callups:
        return "stair"
    return "detail" if callups else "other"


def analyse_page(prims, page_no=1, scale_hint=None, beam_width=230, cover=25, force_scale=False):
    texts = [p for p in prims if p["t"] == "text"]
    callups = []
    for i, t in enumerate(texts):
        c = parse_callup(t["s"])
        if c:
            c["rot"] = t.get("rot", 0) or 0
            c["c"] = _center(t)
            c["pos"] = t["p"]
            c["h"] = t["h"]
            callups.append(c)
    # stated lengths ("L=1400") belong to the call-up immediately above/beside
    for t in texts:
        m = RE_L.search(t["s"].upper())
        if not m:
            continue
        cx, cy = _center(t)
        cand = [c for c in callups if c["kind"] in ("dist", "link", "main") and "L" not in c and
                math.hypot(c["c"][0] - cx, c["c"][1] - cy) < max(t["h"] * 4, 4)]
        if cand:
            min(cand, key=lambda c: math.hypot(c["c"][0] - cx, c["c"][1] - cy))["L"] = int(m.group(1))
    kind = page_kind(texts, callups)
    # base plans: Prota draws the distribution line across the full base (bars + 75 mm cover each side)
    sc, support = (scale_hint, 99) if (force_scale and scale_hint) else detect_scale(
        prims, callups, extra=150.0 if kind == "foundation" else 0.0)
    if not sc and scale_hint:
        sc = scale_hint
    out = {"page": page_no, "kind": kind, "scale": sc, "scale_support": support, "bars": [], "tags": [], "sizes": {},
           "callups": len(callups)}
    # tags & member sizes (e.g. "CT-1" then "(450x230)")
    for t in texts:
        u = t["s"].strip().upper().replace(" ", "")
        m = RE_TAG.match(u)
        if m:
            out["tags"].append({"tag": f"{m.group(1)}-{m.group(2)}", "pos": _center(t)})
    for t in texts:
        m = RE_SIZE.fullmatch(t["s"].strip().upper().replace(" ", ""))
        if not m:
            continue
        cx, cy = _center(t)
        near = [g for g in out["tags"] if math.dist(g["pos"], (cx, cy)) < max(t["h"] * 6, 8)]
        if near:
            g = min(near, key=lambda g: math.dist(g["pos"], (cx, cy)))
            if m.group(3):
                out["sizes"][g["tag"]] = {"d": int(m.group(3))}
            else:
                out["sizes"][g["tag"]] = {"a": int(m.group(1)), "b": int(m.group(2))}
    if not sc:
        out["warning"] = "drawing scale could not be found – enter it for this page"
        sc = 1.0
    # candidate bar polylines (paper units)
    polys = [p for p in prims if p["t"] == "pl" and len(p["pts"]) >= 2]
    for p in polys:
        p["_len"] = _plen(p["pts"])
    # bar colour: colour of the polyline nearest to longitudinal/main call-ups
    votes = Counter()
    voters = [c for c in callups if c["kind"] in ("long", "main")] or [c for c in callups if c["kind"] == "dist"]
    for c in voters:
        if True:
            best = None
            for p in polys:
                if p["_len"] * sc < 600:
                    continue
                d = min(_seg_d(c["c"], p["pts"][i], p["pts"][i + 1]) for i in range(len(p["pts"]) - 1))
                if d < 6 and (best is None or d < best[0]):
                    best = (d, p["color"], p["layer"])
            if best:
                votes[best[2]] += 1
    bar_layers = {l for l, _ in votes.most_common(2)} if votes else set()
    bars_poly = [p for p in polys if p["layer"] in bar_layers] if bar_layers else polys

    def nearest_bar(c, min_len_mm, max_d_paper):
        best = None
        for p in bars_poly:
            if p["_len"] * sc < min_len_mm:
                continue
            d = min(_seg_d(c["c"], p["pts"][i], p["pts"][i + 1]) for i in range(len(p["pts"]) - 1))
            if d <= max_d_paper and (best is None or d < best[0]):
                best = (d, p)
        return best

    def nearest_tag(c, prefix):
        cand = [g for g in out["tags"] if g["tag"].startswith(prefix)]
        if not cand:
            return None
        # type tags sit at the left / top-left of their detail: prefer tags to the left of the call-up
        if prefix == "CT":      # column tags sit under the section, below the elevation
            pool = [g for g in cand if g["pos"][0] <= c["c"][0] + 2 and g["pos"][1] <= c["c"][1] + 15]
        else:                   # base tags are titles above-left of each detail
            pool = [g for g in cand if g["pos"][0] <= c["c"][0] + 2 and g["pos"][1] >= c["c"][1] - 5]
        pool = pool or [g for g in cand if g["pos"][0] <= c["c"][0] + 2] or cand
        return min(pool, key=lambda g: abs(g["pos"][0] - c["c"][0]) * 0.6 + abs(g["pos"][1] - c["c"][1]))["tag"]

    hs = []
    for c in callups:
        if c["dia"] not in standards.REBAR:
            continue
        L, how = None, ""
        if c.get("L"):
            L, how = c["L"], "stated"
        elif c["kind"] in ("long", "main"):
            nb = nearest_bar(c, 900 if c["kind"] == "long" else 1500, 7.0)
            if not nb:
                continue                    # a label in a section view – the elevation already counts it
            L, how = nb[1]["_len"] * sc, "measured"
        elif c["kind"] == "dist":
            if kind == "beam":
                continue                    # "13Y10-300" in beam sections repeats the "13x1Y10-300" elevation call-up
            if kind == "column" or any(o.get("L") and o["text"].replace(" ", "") == c["text"].replace(" ", "") for o in callups):
                continue                    # link zone label on the elevation – the same links are counted with their L=
            nb = nearest_bar(c, 300, 6.0)
            if nb:
                L, how = nb[1]["_len"] * sc, "measured"
        elif c["kind"] == "link":
            # link size from the bars drawn above and below the call-up (beam depth), width from beam_width
            up = dn = None
            for p in bars_poly:
                if p["_len"] * sc < 900:
                    continue
                for i in range(len(p["pts"]) - 1):
                    a, b = p["pts"][i], p["pts"][i + 1]
                    if abs(a[1] - b[1]) > 0.3 or not (min(a[0], b[0]) <= c["c"][0] <= max(a[0], b[0])):
                        continue
                    dy = a[1] - c["c"][1]
                    if 0 < dy < 25 and (up is None or dy < up):
                        up = dy
                    if -25 < dy < 0 and (dn is None or -dy < dn):
                        dn = -dy
            if up and dn:
                h_in = (up + dn) * sc            # ≈ distance between top and bottom bars
                hs.append(h_in)
                h_in = max(h_in - 2 * cover, 150)
                b_in = beam_width - 2 * cover - c["dia"]
                L = 2 * (h_in + b_in) + 2 * max(10 * c["dia"], 70)
                how = "from beam depth"
        if not L:
            continue
        L = math.ceil(L / 25) * 25
        tag = nearest_tag(c, "BT") if kind == "foundation" else nearest_tag(c, "CT") if kind == "column" else None
        out["bars"].append({"text": c["text"], "kind": c["kind"], "n": c["n"], "grade": c["grade"], "dia": c["dia"],
                            "spacing": c.get("spacing"), "layer": c.get("layer"), "length": L, "how": how, "tag": tag,
                            "pos": [round(c["c"][0], 1), round(c["c"][1], 1)]})
    # count × spacing against the zone actually drawn (only where the distribution line is clear)
    out["zone_mismatch"] = []
    if sc and support >= 5:
        lines = _merged_lines(prims, 8.0)
        for c in callups:
            if c["kind"] not in ("link", "dist") or c["n"] < 4 or c.get("L"):
                continue
            o_text = "v" if abs(abs(c.get("rot", 0)) - 90) < 30 else "h"
            target = (c["n"] - 1) * c["spacing"] + (150 + c["dia"] if kind == "foundation" else 0)
            best = None
            for a, b, L, lay, o in lines:
                if o != o_text or _seg_d(c["c"], a, b) > 2.0:
                    continue
                lo, hi = (min(a[0], b[0]), max(a[0], b[0])) if o == "h" else (min(a[1], b[1]), max(a[1], b[1]))
                v = c["c"][0] if o == "h" else c["c"][1]
                if not (lo <= v <= hi):
                    continue
                dev = abs(L * sc / target - 1)
                if best is None or dev < best[0]:
                    best = (dev, L * sc)
            if best and 0.18 < best[0] < 0.6:
                out["zone_mismatch"].append({"text": c["text"], "n": c["n"], "s": c["spacing"], "drawn": best[1],
                                             "pos": [round(c["c"][0], 1), round(c["c"][1], 1)]})
    # beam clear lengths (for concrete) from link sets
    if hs:
        hs.sort()
        out["beam_h"] = max(int(round(hs[len(hs) // 2] / 25) * 25), 300)
    out["link_run_mm"] = sum((c["n"] - 1) * c["spacing"] for c in callups if c["kind"] == "link")
    out["slab_d"] = [int(m.group(1)) for t in texts for m in [re.search(r"D\s*=\s*(\d{2,3})", t["s"].upper())] if m]
    for p in polys:
        p.pop("_len", None)
    return out


# ------------------------------------------------------------------ grid-based scale for plan sheets
GRID_RE = re.compile(r"^(?:[A-Z]'{0,2}|\d{1,2}'{0,2})$")


def grid_labels(prims):
    out = defaultdict(list)
    for p in prims:
        if p["t"] == "text" and GRID_RE.match(p["s"].strip()) and abs(p.get("rot", 0) or 0) < 5:
            out[p["s"].strip()].append(_center(p))
    return out


def grid_spacings_from_details(prims, scale):
    """On elevation sheets the grid bubbles above each beam give true spacings (paper × scale)."""
    pairs = defaultdict(list)
    lab = [(k, c) for k, cs in grid_labels(prims).items() for c in cs]
    rows = defaultdict(list)
    for k, (x, y) in lab:
        rows[round(y / 1.5)].append((x, k))
    for row in rows.values():
        row.sort()
        for (x1, k1), (x2, k2) in zip(row, row[1:]):
            if k1 != k2 and x2 - x1 > 3:
                key = tuple(sorted((k1, k2)))
                pairs[key].append((x2 - x1) * scale)
    return {k: sorted(v)[len(v) // 2] for k, v in pairs.items()}


def plan_scale_from_grid(prims, spacings):
    lab = grid_labels(prims)
    if len(lab) < 6 or not spacings:
        return None, 0
    pos = {}
    for k, cs in lab.items():
        if len(cs) < 2:
            continue
        xs = sorted(c[0] for c in cs); ys = sorted(c[1] for c in cs)
        # letters label vertical grid lines (vary in x), numbers label horizontal ones (vary in y) – or the reverse:
        spread_x, spread_y = xs[-1] - xs[0], ys[-1] - ys[0]
        pos[k] = ("x", xs[len(xs) // 2]) if spread_x < spread_y else ("y", ys[len(ys) // 2])
    ratios = []
    for (a, b), D in spacings.items():
        if a in pos and b in pos and pos[a][0] == pos[b][0]:
            d = abs(pos[a][1] - pos[b][1])
            if d > 3:
                ratios.append(D / d)
    if len(ratios) < 3:
        return None, len(ratios)
    best, n = None, 0
    for r in ratios:
        m = sum(1 for q in ratios if abs(q / r - 1) < 0.04)
        if m > n:
            best, n = r, m
    near = sorted(q for q in ratios if abs(q / best - 1) < 0.04)
    return near[len(near) // 2], n
