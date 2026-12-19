"""Re-layout of exported detail drawings (ProtaStructure, Orion, Tekla, AutoCAD…) to standard scales.

Exported detail drawings usually put every view in one model space: the beam elevation at true size,
the cross-sections ENLARGED by some factor (so they read at 1:20 next to a 1:50 elevation), the
software's own frame and title block, notes and schedules – all plotted at one scale. On paper the
sections come out tiny and the text unreadable.

This module:
  1. removes the exported sheet frame(s) and title block,
  2. splits the drawing into separate views (elevations, sections, details, notes, tables),
  3. finds each view's TRUE size from its own dimension figures (so an enlarged section is recognised),
  4. picks a standard scale for each view by type (sections 1:10/1:20, elevations 1:25/1:50…),
  5. normalises text to ISO 3098 heights (2.5 mm text, 5 mm titles) and lineweights by role,
  6. packs the views onto sheets with a title and "SCALE 1:x" under each one.
"""
from __future__ import annotations

import io
import math
import re
from collections import defaultdict

from reportlab.lib.colors import HexColor, black
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from . import standards
from .titleblock import SHEETS, TitleInfo, draw_frame, BOLD, REG, draw_scale_bar

PT = 72 / 25.4

VIEW_RE = re.compile(r"\b(SECTION|SECT|SEC|ELEVATION|ELEV|DETAIL|DET|BEAM|COLUMN|COL|BASE|FOOTING|PAD|SLAB|STAIR|STAIRCASE|"
                     r"PLAN|LAYOUT|WALL|LINTEL|PILE|CAP|RAFT|TRUSS|PURLIN|CONNECTION|LANDING|FLIGHT|BT|CT|SCHEDULE)\b"
                     r"|^\s*[A-Z0-9]{1,3}\s*[-–]\s*[A-Z0-9]{1,3}\s*$", re.I)
TB_WORDS = ("DRAWN", "CHECKED", "APPROVED", "PROJECT", "CLIENT", "DRAWING NO", "DWG NO", "SHEET", "DATE", "REV",
            "TITLE", "JOB NO", "CONSULTANT", "ENGINEER", "ARCHITECT", "DESIGNED")
MEMBER_RE = re.compile(r"^\s*(?:R?F\.?\s*|RF\.?\s*)?(?:BEAM|B|RB|GB|FB|TB|LB|C|CT|COL|BT|F|PB|PC|S|SL|ST|W)\s*[-.]?\s*\d+[A-Z]?\b", re.I)
SCALE_RE = re.compile(r"(SCALE\s*[:=]?\s*)?1\s*:\s*(\d{1,4})\b", re.I)
NUM_RE = re.compile(r"^\s*(\d{2,5})\s*$")
STD_DEN = [5, 10, 20, 25, 50, 100, 200, 250, 500]
ALLOWED = {"section": [5, 10, 20, 25], "detail": [10, 20, 25, 50], "elevation": [20, 25, 50, 100, 200],
           "plan": [50, 100, 200, 250, 500]}


# ----------------------------------------------------------------------------- geometry helpers
def _bbox(p):
    if p["t"] == "circle":
        (x, y), r = p["c"], p["r"]
        return (x - r, y - r, x + r, y + r)
    if p["t"] == "text":
        x, y = p["p"]
        h = p.get("h", 2.5)
        w = max(len(p["s"]), 1) * h * 0.62
        a = p.get("align", "left")
        x0 = x - w / 2 if a == "center" else x - w if a == "right" else x
        if abs((p.get("rot") or 0) % 180 - 90) < 5:
            return (x - h, y + (x0 - x), x + 0.2 * h, y + (x0 - x) + w)
        return (x0, y - 0.2 * h, x0 + w, y + h)
    xs = [q[0] for q in p["pts"]]; ys = [q[1] for q in p["pts"]]
    return (min(xs), min(ys), max(xs), max(ys))


def _union(a, b):
    if a is None:
        return b
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def _segments(p):
    if p["t"] != "pl":
        return []
    pts = p["pts"] + ([p["pts"][0]] if p.get("closed") else [])
    return list(zip(pts, pts[1:]))


def _is_rect(pts, tol=1e-3):
    if len(pts) not in (4, 5):
        return False
    q = pts[:4]
    xs = sorted({round(x, 3) for x, _ in q}); ys = sorted({round(y, 3) for _, y in q})
    return len(xs) == 2 and len(ys) == 2


# ----------------------------------------------------------------------------- 1. frames & title block
def find_frames(prims):
    """Exported sheet borders: big axis-aligned rectangles (closed polylines or four lines) that
    enclose most of the drawing. Returns (frame prim ids, frame rects)."""
    geo = [i for i, p in enumerate(prims) if p["t"] != "text"]
    if not geo:
        return set(), []
    ext = None
    for i in geo:
        ext = _union(ext, _bbox(prims[i]))
    EW, EH = ext[2] - ext[0], ext[3] - ext[1]
    centres = [((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for b in (_bbox(p) for p in prims)]
    ids, rects = set(), []

    def encloses(r):
        n = sum(1 for (x, y) in centres if r[0] <= x <= r[2] and r[1] <= y <= r[3])
        if n >= 0.4 * len(centres):
            return True
        # one of several sheets laid side by side: ISO-proportioned and holding a fair share
        w, h = r[2] - r[0], r[3] - r[1]
        ar = max(w, h) / max(min(w, h), 1e-9)
        # one of several sheets laid out side by side (ISO proportions, holding real content)
        return 1.35 <= ar <= 1.48 and n >= max(20, 0.015 * len(centres)) and w * h >= 0.005 * EW * EH

    for i in geo:
        p = prims[i]
        if p["t"] != "pl" or len(p["pts"]) < 3:
            continue
        b = _bbox(p)
        if (b[2] - b[0]) * (b[3] - b[1]) < 0.005 * EW * EH or min(b[2] - b[0], b[3] - b[1]) < 0.05 * min(EW, EH):
            continue
        tl = 0.01 * max(b[2] - b[0], b[3] - b[1])
        on_edge = all(min(abs(x - b[0]), abs(x - b[2])) < tl or min(abs(y - b[1]), abs(y - b[3])) < tl for x, y in p["pts"])
        straight = all(abs(a[0] - c[0]) < tl or abs(a[1] - c[1]) < tl for a, c in _segments(p))
        if on_edge and straight and encloses(b):
            ids.add(i); rects.append(b)
    # four-line rectangles
    tol = 0.004 * max(EW, EH)
    hs, vs = [], []
    for i in geo:
        p = prims[i]
        if p["t"] == "pl" and len(p["pts"]) == 2:
            (x1, y1), (x2, y2) = p["pts"]
            if abs(y1 - y2) < tol and abs(x2 - x1) >= 0.08 * EW:
                hs.append((i, min(x1, x2), max(x1, x2), (y1 + y2) / 2))
            elif abs(x1 - x2) < tol and abs(y2 - y1) >= 0.08 * EH:
                vs.append((i, min(y1, y2), max(y1, y2), (x1 + x2) / 2))
    for a in hs:
        for b in hs:
            if b[3] <= a[3] + tol or abs(a[1] - b[1]) > tol or abs(a[2] - b[2]) > tol:
                continue
            l = [v for v in vs if abs(v[3] - a[1]) < tol and v[1] <= a[3] + tol and v[2] >= b[3] - tol]
            r = [v for v in vs if abs(v[3] - a[2]) < tol and v[1] <= a[3] + tol and v[2] >= b[3] - tol]
            if l and r:
                rect = (a[1], a[3], a[2], b[3])
                if encloses(rect):
                    ids.update({a[0], b[0], l[0][0], r[0][0]}); rects.append(rect)
    return ids, rects


def _is_title_block(texts):
    up = " ".join(t["s"].upper() for t in texts)
    return sum(1 for w in TB_WORDS if w in up) >= 3


def harvest_title(texts):
    """Read project / drawing title from the exported title block, to pre-fill ours."""
    out = {}
    for t in texts:
        s = t["s"].strip()
        m = re.match(r"(PROJECT|DRAWING(?: TITLE)?|TITLE|CLIENT|JOB NO\.?|DRAWING NO\.?|DWG NO\.?)\s*[:\-]\s*(.+)", s, re.I)
        if m:
            k = m.group(1).upper()
            key = "project" if k == "PROJECT" else "client" if k == "CLIENT" else "job_no" if k.startswith("JOB") \
                else "sheet_no" if "NO" in k else "drawing"
            out.setdefault(key, m.group(2).strip()[:80])
    return out


# ----------------------------------------------------------------------------- 2. split into views
def _components(prims, idx, cell):
    """Connected groups of geometry: rasterise bounding boxes onto a grid of `cell` and flood-fill."""
    grid = defaultdict(list)
    boxes = {}
    for i in idx:
        b = _bbox(prims[i]); boxes[i] = b
        gx0, gy0 = int(math.floor(b[0] / cell)), int(math.floor(b[1] / cell))
        gx1, gy1 = int(math.floor(b[2] / cell)), int(math.floor(b[3] / cell))
        if (gx1 - gx0 + 1) * (gy1 - gy0 + 1) > 4000:      # very long entity: rasterise its outline only
            cells = [(gx, gy0) for gx in range(gx0, gx1 + 1)] + [(gx, gy1) for gx in range(gx0, gx1 + 1)] + \
                    [(gx0, gy) for gy in range(gy0, gy1 + 1)] + [(gx1, gy) for gy in range(gy0, gy1 + 1)]
        else:
            cells = [(gx, gy) for gx in range(gx0, gx1 + 1) for gy in range(gy0, gy1 + 1)]
        for cc in cells:
            grid[cc].append(i)
    seen, comps = set(), []
    for start in grid:
        if start in seen:
            continue
        stack, members = [start], set()
        seen.add(start)
        while stack:
            gx, gy = stack.pop()
            members.update(grid[(gx, gy)])
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    nb = (gx + dx, gy + dy)
                    if nb in grid and nb not in seen:
                        seen.add(nb); stack.append(nb)
        comps.append(sorted(members))
    # merge comps that share an entity (an entity spans several cells)
    owner, merged = {}, []
    for comp in comps:
        hit = {owner[i] for i in comp if i in owner}
        if hit:
            tgt = min(hit)
            for h in hit - {tgt}:
                merged[tgt] |= merged[h]; merged[h] = set()
            merged[tgt] |= set(comp)
            for i in merged[tgt]:
                owner[i] = tgt
        else:
            merged.append(set(comp))
            for i in comp:
                owner[i] = len(merged) - 1
    return [sorted(m) for m in merged if m]


def split_views(prims):
    frame_ids, frames = find_frames(prims)
    geo = [i for i, p in enumerate(prims) if p["t"] != "text" and i not in frame_ids]
    txt = [i for i, p in enumerate(prims) if p["t"] == "text"]
    if not geo and not txt:
        return [], frames, {}
    ext = None
    for i in geo or txt:
        ext = _union(ext, _bbox(prims[i]))
    diag = math.hypot(ext[2] - ext[0], ext[3] - ext[1]) or 1
    hs = sorted(prims[i]["h"] for i in txt) or [diag / 400]
    h_med = hs[len(hs) // 2]
    cell = max(diag * 0.0045, h_med * 1.6)
    comps = _components(prims, geo, cell)
    views = []
    for comp in comps:
        b = None
        for i in comp:
            b = _union(b, _bbox(prims[i]))
        views.append({"geo": comp, "text": [], "bbox": b})
    # attach text to the nearest view (within reach)
    loose = []
    for i in txt:
        tb = _bbox(prims[i]); cx, cy = (tb[0] + tb[2]) / 2, (tb[1] + tb[3]) / 2
        best, bd = None, 1e18
        for v in views:
            b = v["bbox"]
            dx = max(b[0] - cx, 0, cx - b[2]); dy = max(b[1] - cy, 0, cy - b[3])
            d = math.hypot(dx, dy)
            if d < bd:
                best, bd = v, d
        reach = max(prims[i]["h"] * 9, cell * 2.2)
        if best is not None and bd <= reach:
            best["text"].append(i)
        else:
            loose.append(i)
    # loose text → notes blocks (group by proximity)
    if loose:
        for comp in _components(prims, loose, max(h_med * 3.0, cell)):
            b = None
            for i in comp:
                b = _union(b, _bbox(prims[i]))
            views.append({"geo": [], "text": comp, "bbox": b})
    # fold tiny geometry islands (a stray tick, an arrow) into the nearest real view
    big = [v for v in views if len(v["geo"]) >= 3 or len(v["text"]) >= 2]
    for v in views:
        if v in big or not big:
            continue
        b = v["bbox"]; cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        tgt = min(big, key=lambda w: math.hypot(max(w["bbox"][0] - cx, 0, cx - w["bbox"][2]), max(w["bbox"][1] - cy, 0, cy - w["bbox"][3])))
        tgt["geo"] += v["geo"]; tgt["text"] += v["text"]
    views = big or views
    for v in views:
        b = None
        for i in v["geo"] + v["text"]:
            b = _union(b, _bbox(prims[i]))
        v["bbox"] = b
        gb = None
        for i in v["geo"]:
            gb = _union(gb, _bbox(prims[i]))
        v["gbox"] = gb or b
    # title block
    info = {}
    keep = []
    for v in views:
        tt = [prims[i] for i in v["text"]]
        inside_frame_corner = False
        if _is_title_block(tt) and len(v["geo"]) <= 150 and len(v["text"]) <= 80:
            info.update(harvest_title(tt))
            v["kind"] = "titleblock"
            continue
        keep.append(v)
    return keep, frames, info


# ----------------------------------------------------------------------------- 3. classify + true size
def _classify(v, prims):
    ng, nt = len(v["geo"]), len(v["text"])
    if ng == 0 or (nt >= 4 and nt >= 3 * ng and not _has_numbers(v, prims)):
        return "notes"
    # table: many full-width horizontal and vertical lines on a grid with text in the cells
    segs = [s for i in v["geo"] for s in _segments(prims[i])]
    b = v["gbox"]; W, H = b[2] - b[0], b[3] - b[1]
    if segs and nt >= 8:
        hl = sum(1 for (a, c) in segs if abs(a[1] - c[1]) < 1e-6 and abs(c[0] - a[0]) > 0.9 * W)
        vl = sum(1 for (a, c) in segs if abs(a[0] - c[0]) < 1e-6 and abs(c[1] - a[1]) > 0.9 * H)
        if hl >= 3 and vl >= 3 and len(segs) <= 3 * (hl + vl) + 4:
            return "table"
    return "view"


def _has_numbers(v, prims):
    return sum(1 for i in v["text"] if NUM_RE.match(prims[i]["s"])) >= 2


def _dim_length(t, H, V, vert):
    """Length of the dimension line a figure belongs to. Handles lines broken around the text and
    lines shortened by arrowheads (extended to the extension lines)."""
    tb = _bbox(t)
    h = t.get("h", 1)
    if vert:   # work in a rotated frame: swap axes
        cx, cy = (tb[1] + tb[3]) / 2, (tb[0] + tb[2]) / 2
        tw = tb[3] - tb[1]
        lines, perps = V, H
    else:
        cx, cy = (tb[0] + tb[2]) / 2, (tb[1] + tb[3]) / 2
        tw = tb[2] - tb[0]
        lines, perps = H, V
    win0, win1 = cx - tw / 2 - 3 * h, cx + tw / 2 + 3 * h
    near = [(abs(y - cy), y) for (lo, hi, y) in lines if abs(y - cy) <= 2.6 * h and hi >= win0 and lo <= win1]
    if not near:
        return None
    y = min(near)[1]
    on = sorted((lo, hi) for (lo, hi, yy) in lines if abs(yy - y) <= 0.05 * h)
    span = next(((lo, hi) for lo, hi in on if lo - 0.2 * h <= cx <= hi + 0.2 * h), None)
    if span is None:
        left = [seg for seg in on if win0 <= seg[1] <= cx]
        right = [seg for seg in on if cx <= seg[0] <= win1]
        if not left or not right:
            return None
        span = (max(left, key=lambda q: q[1])[0], min(right, key=lambda q: q[0])[1])
    lo, hi = span
    # extend to the extension lines (perpendicular, crossing the dimension line)
    def ext(end, outward):
        best = None
        for (a, b, x) in perps:
            if a - 3 * h <= y <= b + 3 * h:
                dx = (end - x) if outward < 0 else (x - end)
                if -0.3 * h <= dx <= 2.5 * h and (best is None or abs(dx) < abs(best - end)):
                    best = x
        return best if best is not None else end
    lo, hi = ext(lo, -1), ext(hi, +1)
    return hi - lo


def _merge_collinear(segs):
    """Join touching pieces of the same line (exports often break lines into fragments)."""
    if not segs:
        return segs
    span = max(hi - lo for lo, hi, _ in segs) or 1
    tol = span * 1e-4
    by = defaultdict(list)
    for lo, hi, y in segs:
        by[round(y / max(tol * 10, 1e-6))].append((lo, hi, y))
    out = []
    for grp in by.values():
        grp.sort()
        cur = list(grp[0])
        for lo, hi, y in grp[1:]:
            if lo <= cur[1] + tol:
                cur[1] = max(cur[1], hi)
            else:
                out.append(tuple(cur)); cur = [lo, hi, y]
        out.append(tuple(cur))
    return out


def true_factor(v, prims):
    """Drawing units per real mm, from dimension figures and the dimension line they sit on.
    1.0 for a true-size view; 2.5 for a section drawn 2.5x enlarged. Returns (factor, votes)."""
    H, V = [], []
    for i in v["geo"]:
        for (a, b) in _segments(prims[i]):
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            if L <= 0:
                continue
            if abs(a[1] - b[1]) <= 0.01 * L:
                H.append((min(a[0], b[0]), max(a[0], b[0]), (a[1] + b[1]) / 2))
            elif abs(a[0] - b[0]) <= 0.01 * L:
                V.append((min(a[1], b[1]), max(a[1], b[1]), (a[0] + b[0]) / 2))
    H, V = _merge_collinear(H), _merge_collinear(V)
    votes = []
    for i in v["text"]:
        t = prims[i]
        m = NUM_RE.match(t["s"])
        if not m:
            continue
        val = float(m.group(1))
        if not 20 <= val <= 60000:
            continue
        rot = (t.get("rot") or 0) % 180
        vert = abs(rot - 90) < 3
        if not (vert or rot < 3 or rot > 177):
            continue
        L = _dim_length(t, H, V, vert)
        if L:
            votes.append(L / val)
    if not votes:
        return None, 0
    votes.sort()
    top, tn = None, 0
    for r in votes:
        n = sum(1 for q in votes if abs(q - r) <= 0.03 * r)
        if n > tn:
            top, tn = r, n
    grp = [q for q in votes if abs(q - top) <= 0.03 * top]
    f = grp[len(grp) // 2]
    for sn in (1, 1.25, 2, 2.5, 4, 5, 10, 0.5, 0.4, 0.2, 0.1, 0.02, 0.04, 0.05):
        if abs(f - sn) <= 0.025 * sn:
            f = sn
            break
    return f, tn


def view_kind(real_w, real_h, title=""):
    t = title.upper()
    big, small = max(real_w, real_h), min(real_w, real_h)
    if re.search(r"\bELEVATION\b", t):
        return "elevation"
    if re.search(r"\b(PLAN|LAYOUT)\b", t) or (small > 4000):
        return "plan"
    if re.search(r"\bSECTION|SECT\b|^\s*[A-Z0-9]{1,3}\s*[-–]\s*[A-Z0-9]{1,3}\s*$", t) and big <= 2500:
        return "section"
    if big <= 1300:
        return "section"
    if big >= 2.6 * small and big > 2500:
        return "elevation"
    return "detail"


# ----------------------------------------------------------------------------- 4. titles
def _is_callup(s):
    from .prota import parse_callup
    try:
        return bool(parse_callup(s))
    except Exception:
        return False


def _pick_title(v, prims):
    cands = []
    gb = v["gbox"]
    for i in v["text"]:
        t = prims[i]
        s = t["s"].strip()
        if not (VIEW_RE.search(s) or MEMBER_RE.match(s)) or NUM_RE.match(s) or _is_callup(s):
            continue
        tb = _bbox(t)
        outside = tb[3] <= gb[1] + 0.02 * (gb[3] - gb[1]) or tb[1] >= gb[3] - 0.02 * (gb[3] - gb[1])
        score = t.get("h", 1) * (2.0 if outside else 1.0) * (1.4 if re.search(r"SECTION|ELEVATION|DETAIL|-", s, re.I) else 1)
        cands.append((score, i))
    if not cands:
        return None, None
    cands.sort(reverse=True)
    i = cands[0][1]
    s = SCALE_RE.sub("", prims[i]["s"]).strip(" -–:,")
    return i, s


# ----------------------------------------------------------------------------- the engine
def analyse(prims, sheet="A1", family="BS", info: TitleInfo | None = None, true_size=False):
    """Work out the views, their true sizes and paper scales. Pure data – used by preview and PDF."""
    prims = list(prims)
    views, frames, harvested = split_views(prims)
    W, H = SHEETS.get(sheet, SHEETS["A1"])
    tmp = canvas.Canvas(io.BytesIO(), pagesize=(W * mm, H * mm))
    ti = TitleInfo.from_dict({**(info.__dict__ if info else {}), "notes": []})
    area = draw_frame(tmp, W * mm, H * mm, ti, notes_panel=False)
    aw, ah = (area[2] - area[0]) / mm, (area[3] - area[1]) / mm
    # scale text: anything saying 1:50 etc is removed (we write our own)
    for v in views:
        v["text"] = [i for i in v["text"] if not (SCALE_RE.fullmatch(prims[i]["s"].strip()) or
                                                  re.fullmatch(r"\s*SCALE\s*[:=]?\s*1\s*:\s*\d+.*", prims[i]["s"], re.I))]
        v["class"] = _classify(v, prims)
        ti_i, title = _pick_title(v, prims) if v["class"] == "view" else (None, None)
        if v["class"] == "table":
            ti_i, title = _pick_title(v, prims)
        if v["class"] == "notes" and v["text"]:
            first = min(v["text"], key=lambda i: (-prims[i]["p"][1], prims[i]["p"][0]))
            if re.match(r"^\s*(GENERAL\s+)?NOTES?\s*:?\s*$", prims[first]["s"], re.I):
                ti_i, title = first, "NOTES"
        v["title_idx"] = ti_i
        v["title"] = title
        if ti_i is not None:        # the title is redrawn under the view – it must not size the view
            bb = None
            for i in v["geo"] + [t for t in v["text"] if t != ti_i]:
                bb = _union(bb, _bbox(prims[i]))
            if bb:
                v["bbox"] = bb
        f, nv = ((1.0, 99) if true_size else true_factor(v, prims)) if v["class"] == "view" else (None, 0)
        v["factor"], v["votes"] = f, nv
    known = [(v["factor"], v["votes"]) for v in views if v["factor"]]
    if known:
        tally = defaultdict(int)
        for f, n in known:
            tally[f] += n
        fallback = max(tally, key=tally.get)
    else:
        fallback = 1.0
    sections, elevs = [], []
    for k, v in enumerate(views):
        b = v["gbox"]
        if v["class"] in ("notes", "table"):
            hs = sorted(prims[i]["h"] for i in v["text"]) or [1]
            # scale so the body text prints at 2.5 mm
            v["den"] = None
            v["paper_k"] = hs[len(hs) // 2] / 2.5        # drawing units per paper mm
            v["kind"] = v["class"]
            v["factor_from"] = "text height"
            continue
        f = v["factor"] or fallback
        v["factor_from"] = "dimensions" if v["factor"] else "drawing"
        v["factor"] = f
        rw, rh = (b[2] - b[0]) / f, (b[3] - b[1]) / f
        v["real"] = (round(rw), round(rh))
        kind = view_kind(rw, rh, v["title"] or "")
        v["kind"] = kind
        caps = {"section": (min(110, aw * 0.3), min(120, ah * 0.55)), "detail": (aw * 0.48, ah * 0.6),
                "elevation": (aw * 0.98, ah * 0.62), "plan": (aw * 0.98, ah * 0.95)}[kind]
        # allow for the dimension/text around it
        bb = v["bbox"]
        fw, fh = (bb[2] - bb[0]) / f, (bb[3] - bb[1]) / f
        den = None
        for d in ALLOWED[kind]:
            if fw / d <= caps[0] and fh / d <= caps[1]:
                den = d
                break
        if den is None:
            den = next((d for d in STD_DEN if fw / d <= aw * 0.98 and fh / d <= ah * 0.95), STD_DEN[-1])
        v["den"] = den
        v["paper_k"] = f * den
        (sections if kind == "section" else elevs if kind == "elevation" else []).append(v)
    # one scale for all sections, one for all elevations – a sheet reads better that way
    for grp in (sections, elevs):
        if len(grp) > 1:
            d = max(v["den"] for v in grp)
            for v in grp:
                v["den"] = d; v["paper_k"] = v["factor"] * d
    # reading order: top-to-bottom bands, then left-to-right
    if views:
        hmax = max((v["bbox"][3] - v["bbox"][1]) for v in views) or 1
        views.sort(key=lambda v: (-round(((v["bbox"][1] + v["bbox"][3]) / 2) / (hmax * 0.9)), v["bbox"][0]))
    # untitled views get a name
    n = 0
    for v in views:
        if not v["title"]:
            n += 1
            v["title"] = {"section": f"SECTION {n}", "elevation": f"ELEVATION {n}", "plan": f"PLAN {n}",
                          "detail": f"DETAIL {n}", "table": "SCHEDULE", "notes": "NOTES"}[v["kind"]]
    add_link_hooks(views, prims)
    add_section_marks(views, prims)
    return {"views": views, "frames": frames, "harvested": harvested, "area": (aw, ah), "sheet": sheet, "prims": prims}


def _paper_box(v, prims):
    """View size on paper (mm) incl. its text, with title space below."""
    k = v["paper_k"]
    b = v["bbox"]
    w = (b[2] - b[0]) / k
    h = (b[3] - b[1]) / k
    return w, h


def pack(an, prims, sheet="A1"):
    """Shelf-pack views onto sheets. Leaves the strip left of the title block for small views."""
    W, H = SHEETS.get(sheet, SHEETS["A1"])
    ml, m = 20, 10
    tbw, tbh = 180, 58 + 9 + 6
    main = (ml + 8, m + tbh, W - m - 8, H - m - 8)           # above the title block band
    low = (ml + 8, m + 8, W - m - tbw - 12, m + tbh)          # left of the title block
    gap, title_h = 12, 14
    sheets = [[]]
    regions = None

    def new_regions():
        return [{"r": main, "x": main[0], "y": main[3], "row_h": 0}, {"r": low, "x": low[0], "y": low[3], "row_h": 0}]

    regions = new_regions()

    def place(w, h):
        for R in regions:
            x0, y0, x1, y1 = R["r"]
            if w > x1 - x0 or h > y1 - y0:
                continue
            if R["x"] + w > x1:                     # new row
                R["y"] -= R["row_h"] + gap; R["x"] = x0; R["row_h"] = 0
            if R["y"] - h < y0:
                continue
            pos = (R["x"], R["y"] - h)
            R["x"] += w + gap; R["row_h"] = max(R["row_h"], h)
            return pos
        return None

    for v in an["views"]:
        w, h = _paper_box(v, prims)
        boxw, boxh = max(w, 60), h + title_h
        pos = place(boxw, boxh)
        if pos is None:
            sheets.append([]); regions = new_regions()
            pos = place(boxw, boxh)
            if pos is None:                          # bigger than the sheet: shrink to fit
                R = main
                s = min((R[2] - R[0]) / boxw, (R[3] - R[1]) / boxh)
                for d in STD_DEN:
                    if v.get("den") and d > v["den"] and (w * v["den"] / d) <= R[2] - R[0] and (h * v["den"] / d + title_h) <= R[3] - R[1]:
                        v["paper_k"] = v["factor"] * d; v["den"] = d
                        break
                else:
                    v["paper_k"] /= s * 0.98
                w, h = _paper_box(v, prims)
                pos = place(max(w, 60), h + title_h) or (R[0], R[1])
        v["place"] = (pos[0], pos[1] + title_h, w, h)       # drawing box (paper mm), title below it
        v["sheet"] = len(sheets) - 1
        sheets[-1].append(v)
    return sheets


def _fix_text(v, prims):
    """Uniform text heights on paper: 2.5 mm body text, 3.5 mm for text the original made bigger
    and for grid/section bubble letters."""
    hs = sorted(prims[i]["h"] for i in v["text"] if i != v.get("title_idx")) or [1]
    med = hs[len(hs) // 2]
    out = {}
    for i in v["text"]:
        if i == v.get("title_idx"):
            continue
        out[i] = prims[i]["ph"] if prims[i].get("ph") else 3.5 if prims[i]["h"] >= 1.6 * med else 2.5
    return out


def _bubble_text(v, prims, bub):
    """Re-centre bubble letters in their (resized) circles: {text idx: (cx, cy)}."""
    out = {}
    for i, r in bub.items():
        (cx, cy) = prims[i]["c"]
        for j in v["text"]:
            t = prims[j]
            if len(t["s"].strip()) <= 3 and math.hypot(t["p"][0] - cx, t["p"][1] - cy) <= 1.2 * prims[i]["r"]:
                out[j] = (cx, cy)
    return out


def _bubbles(v, prims):
    """Grid / section bubbles: circles that hold a short label. Returns {prim index: paper radius}."""
    out = {}
    labels = [prims[i] for i in v["text"] if len(prims[i]["s"].strip()) <= 3]
    for i in v["geo"]:
        p = prims[i]
        if p["t"] != "circle" or p.get("role") == "rebar":
            continue
        (cx, cy), r = p["c"], p["r"]
        if any(math.hypot(t["p"][0] - cx, t["p"][1] - cy) <= 1.2 * r for t in labels):
            out[i] = 4.5
    return out


# ----------------------------------------------------------------------------- section marks & link hooks
def _norm(sx):
    return re.sub(r"[^A-Z0-9]", "", sx.upper())


def section_label(title):
    t = (title or "").upper()
    m = re.search(r"\b([A-Z0-9]{1,2})\s*[-–]\s*\1\b", t)
    if m:
        return m.group(1)
    m = re.search(r"SECTION\s+([A-Z0-9]{1,2})\b", t)
    return m.group(1) if m else None


def _beam_frame(v, prims):
    """Top, bottom and x-extent of the beam in an elevation, and the grid lines (spans)."""
    gb = v["gbox"]; W = gb[2] - gb[0]
    hz = []
    vt = []
    for i in v["geo"]:
        p = prims[i]
        for a, b in _segments(p):
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            if p.get("role") == "outline" and abs(a[1] - b[1]) <= 0.01 * L and L >= 0.5 * W:
                hz.append((min(a[0], b[0]), max(a[0], b[0]), (a[1] + b[1]) / 2))
            if p.get("role") == "centre" and abs(a[0] - b[0]) <= 0.01 * L:
                vt.append(((a[0] + b[0]) / 2, min(a[1], b[1]), max(a[1], b[1])))
    if len(hz) < 2:
        return None
    ys = sorted({round(y, 3) for *_, y in hz})
    yb, yt = ys[0], ys[-1]
    if yt - yb <= 0:
        return None
    x0, x1 = min(h[0] for h in hz), max(h[1] for h in hz)
    grids = sorted({round(x, 1) for x, lo, hi in vt if lo <= yb and hi >= yt and x0 - 0.02 * W <= x <= x1 + 0.02 * W})
    merged = []
    for x in grids:
        if not merged or x - merged[-1] > 0.01 * W:
            merged.append(x)
    spans = list(zip(merged, merged[1:])) if len(merged) >= 2 else [(x0, x1)]
    return {"yt": yt, "yb": yb, "x0": x0, "x1": x1, "spans": spans}


def add_section_marks(views, prims):
    """Put a cut line with arrows and the section number on the elevation for every section view
    that is not already marked there. Each section goes to the span whose call-ups it matches."""
    elevs = [v for v in views if v.get("kind") == "elevation"]
    secs = [v for v in views if v.get("kind") == "section" and section_label(v.get("title"))]
    if not elevs or not secs:
        return
    # elevation candidates with their spans and call-up tokens
    frames = []
    for e in elevs:
        fr = _beam_frame(e, prims)
        if not fr:
            continue
        bub = _bubble_text(e, prims, _bubbles(e, prims))
        own = {prims[i]["s"].strip().upper() for i in e["text"] if i not in bub}
        toks = [(_norm(prims[i]["s"]), prims[i]["p"][0]) for i in e["text"] if i not in bub]
        frames.append((e, fr, own, toks))
    if not frames:
        return
    # drawings made by Detailr say where each section is cut ("cut" hints): use those exactly
    hinted = set()
    for e, fr, own, toks in frames:
        for i in e["text"]:
            lab = prims[i].get("cut")
            if lab and any(section_label(sv["title"]) == lab for sv in secs) and lab not in hinted:
                _draw_cut(e, prims, prims[i]["p"][0], fr, lab)
                hinted.add(lab)
    secs = [sv for sv in secs if section_label(sv["title"]) not in hinted]
    if not secs:
        return
    jobs = []
    for sv in secs:
        lab = section_label(sv["title"])
        stoks = [_norm(prims[i]["s"]) for i in sv["text"] if i != sv.get("title_idx") and not NUM_RE.match(prims[i]["s"])]
        stoks = [t for t in stoks if len(t) >= 3]
        best = None
        for e, fr, own, toks in frames:
            if lab in own:          # already marked on this elevation
                best = "skip"; break
            for si, (a, b) in enumerate(fr["spans"]):
                inside = [t for t, x in toks if a <= x <= b]
                sc = sum(1.0 if t in inside else 0.5 if any(t in u or u in t for u in inside if len(u) >= 3) else 0 for t in stoks)
                if best is None or sc > best[0]:
                    best = (sc, e, fr, si)
            # nearest elevation wins ties (the section usually sits beside its beam)
        if best and best != "skip":
            jobs.append((best[0], sv, lab, best[1], best[2], best[3]))
    used = defaultdict(list)
    jobs.sort(key=lambda j: -j[0])
    for sc, sv, lab, e, fr, si in jobs:
        n = len(fr["spans"])
        if used[(id(e), si)]:
            # one section per span while there are spans left: take the best-matching free span
            stoks = [_norm(prims[i]["s"]) for i in sv["text"] if i != sv.get("title_idx") and not NUM_RE.match(prims[i]["s"])]
            toks = next(f[3] for f in frames if f[0] is e)
            free = [k for k in range(n) if not used[(id(e), k)]]
            if free:
                def score(k):
                    a, b = fr["spans"][k]
                    inside = [t for t, x in toks if a <= x <= b]
                    return sum(1.0 if t in inside else 0.5 if any(t in u or u in t for u in inside if len(u) >= 3) else 0 for t in stoks)
                si = max(free, key=lambda k: (score(k), -k))
        used[(id(e), si)].append(lab)
    for (eid, si), labs in used.items():
        e, fr = next((f[0], f[1]) for f in frames if id(f[0]) == eid)
        a, b = fr["spans"][si]
        # keep clear of the call-up text and links' labels inside the span
        boxes = [_bbox(prims[i]) for i in e["text"]]
        k = e["paper_k"]
        placed = []
        for j, lab in enumerate(labs):
            base = (j + 1) / (len(labs) + 1)
            cands = [base + d for d in (0, -0.08, 0.08, -0.15, 0.15, -0.22, 0.22)]
            cands = [c for c in cands if 0.12 <= c <= 0.88] or [base]
            def clash(x):
                return sum(1 for bb in boxes if bb[0] - 2 * k <= x <= bb[2] + 9 * k) + sum(5 for q in placed if abs(q - x) < 14 * k)
            x = min((a + (b - a) * c for c in cands), key=lambda x: (clash(x), abs(x - (a + (b - a) * base))))
            placed.append(x)
            _draw_cut(e, prims, x, fr, lab)


def _draw_cut(e, prims, x, fr, lab):
    k = e["paper_k"]                    # drawing units per paper mm
    yt, yb = fr["yt"], fr["yb"]
    new = []
    def line(p1, p2, w=0.7):
        new.append({"t": "pl", "role": "outline", "layer": "_SECTION-MARK", "hex": "#000000", "pts": [list(p1), list(p2)], "closed": False})
    def arrow(tip, d):                 # d = -1 points left
        L, hw = 3.2 * k, 1.1 * k
        new.append({"t": "fill", "role": "outline", "layer": "_SECTION-MARK", "hex": "#000000",
                    "pts": [list(tip), [tip[0] - d * L, tip[1] + hw], [tip[0] - d * L, tip[1] - hw]]})
    for yy, sgn in ((yt, 1), (yb, -1)):
        y_in, y_out = yy + sgn * 1.5 * k, yy + sgn * 7 * k
        line((x, y_in), (x, y_out))                       # thick end of the cutting plane
        line((x, y_out), (x - 6.5 * k, y_out))            # viewing direction
        arrow((x - 7.5 * k, y_out), -1)
        new.append({"t": "text", "role": "text", "layer": "_SECTION-MARK", "hex": "#000000", "s": lab,
                    "p": [x + 1.2 * k, y_out - 2.2 * k], "h": 5 * k, "ph": 5.0, "bold": True, "align": "left"})
    # thin chain through the beam
    y = yt
    while y > yb + 0.5 * k:
        line((x, y), (x, max(yb, y - 4 * k)))
        y -= 6 * k
    base = len(prims)
    prims.extend(new)
    for n, p in enumerate(new):
        (e["text"] if p["t"] == "text" else e["geo"]).append(base + n)
    for idx in range(base, base + len(new)):
        e["bbox"] = _union(e["bbox"], _bbox(prims[idx]))


def _link_dia(v, prims, default=10):
    for i in v["text"]:
        m = re.search(r"[YRTHB](\d{1,2})\s*[-@]\s*\d{2,3}", prims[i]["s"].upper())
        if m and int(m.group(1)) <= 16:
            return int(m.group(1))
    return default


def add_link_hooks(views, prims):
    """Links in cross-sections drawn as plain closed rectangles get their two 135° hooks
    (BS 8666 shape 51: 10d or 75 mm, whichever is greater) at the top-left corner."""
    for v in views:
        if v.get("kind") not in ("section", "detail") or not v.get("factor"):
            continue
        gb = v["gbox"]; W = gb[2] - gb[0]
        segs = [(a, b) for i in v["geo"] if prims[i].get("role") == "rebar" for a, b in _segments(prims[i])]
        diag = [1 for a, b in segs if 0 < abs(b[0] - a[0]) and 0.7 < abs((b[1] - a[1]) / (b[0] - a[0])) < 1.4
                and math.hypot(b[0] - a[0], b[1] - a[1]) < 0.3 * W]
        if len(diag) >= 2:
            continue                    # hooks already drawn
        d = _link_dia(v, prims)
        f = v["factor"]
        for i in list(v["geo"]):
            p = prims[i]
            if p["t"] != "pl" or p.get("role") != "rebar" or not (p.get("closed") or (len(p["pts"]) > 4 and p["pts"][0] == p["pts"][-1])):
                continue
            b = _bbox(p)
            if (b[2] - b[0]) < 0.3 * W:
                continue
            L = max(10 * d, 75) * f
            g = 1.6 * d * f
            r = 2 * d * f                 # inside bend radius region at the corner
            x0, y1 = b[0], b[3]
            c = L / math.sqrt(2)
            hooks = [[[x0, y1 - r - g * 0.2], [x0 + c, y1 - r - g * 0.2 - c]],
                     [[x0 + r + g * 0.2, y1], [x0 + r + g * 0.2 + c, y1 - c]]]
            base = len(prims)
            for pts in hooks:
                prims.append({**{k2: p[k2] for k2 in ("role", "layer", "hex", "color") if k2 in p}, "t": "pl", "pts": pts, "closed": False})
            v["geo"].extend([base, base + 1])
            break


def _deoverlap(items):
    """items: list of [x0, y0, x1, y1, dy] paper boxes – nudge later labels down until clear."""
    for k, a in enumerate(items):
        for _ in range(4):
            hit = next((b for b in items[:k] if not (a[2] <= b[0] or a[0] >= b[2] or a[3] <= b[1] + b[4] or a[1] + a[4] >= b[3] + b[4])), None)
            if not hit:
                break
            a[4] -= (a[3] - a[1]) * 1.15


def best_sheet(prims, family="BS", info=None, true_size=False):
    """Smallest standard sheet that holds every view on one sheet (views keep their scales)."""
    for sh in ("A3", "A2", "A1", "A0"):
        an = analyse(prims, sh, family, info, true_size)
        if len(pack(an, prims, sh)) == 1:
            return sh
    return "A1"


def render_pdf(prims, info: TitleInfo, sheet="A1", family="BS", mono=False, issues=None, bbs_rows=None,
               include_bbs=True, review_marks=True, fmt="pdf", true_size=False):
    from .sheet import draw_prims, _cloud, _bbs_pages
    if sheet in (None, "", "auto"):
        sheet = best_sheet(prims, family, info, true_size)
    an = analyse(prims, sheet, family, info, true_size)
    prims = an["prims"]
    sheets = pack(an, prims, sheet)
    W, H = SHEETS.get(sheet, SHEETS["A1"])
    if not info.notes:
        info.notes = list(standards.DRAWING[family]["notes"]) + [standards.DRAWING[family]["cover_note"]]
    for k, v in an["harvested"].items():
        if getattr(info, k, None) in ("", None, "Project name", "Drawing title", "S-01"):
            setattr(info, k, v)
    buf = io.BytesIO()
    if fmt == "dxf":
        from .dxfcanvas import DxfCanvas
        c = DxfCanvas((W * mm, H * mm))
    else:
        c = canvas.Canvas(buf, pagesize=(W * mm, H * mm))
    c.setTitle(f"{info.sheet_no} {info.drawing}")
    base_no = info.sheet_no
    dens = sorted({v["den"] for v in an["views"] if v.get("den")})
    info.scale = f"1:{dens[0]:g}" if len(dens) == 1 else "AS SHOWN"
    info.sheet_size = sheet
    placed_issue = set()
    for si, views in enumerate(sheets):
        if len(sheets) > 1:
            info.sheet_no = f"{base_no}/{si + 1}"
        draw_frame(c, W * mm, H * mm, info, notes_panel=False)
        for v in views:
            k = v["paper_k"]
            x, y, w, h = v["place"]
            b = v["bbox"]
            ox = x * mm - b[0] / k * mm
            oy = y * mm - b[1] / k * mm
            sizes = _fix_text(v, prims)
            sub = []
            bub = _bubbles(v, prims)
            for i in v["geo"]:
                sub.append(dict(prims[i], r=bub[i] * k) if i in bub else prims[i])
            centred = _bubble_text(v, prims, bub)
            for i, hp in sizes.items():
                t = dict(prims[i]); t["h"] = hp * k
                if i in centred:
                    t["h"] = 3.5 * k; t["align"] = "center"
                    t["p"] = [centred[i][0], centred[i][1] - 1.25 * k]
                sub.append(t)
            draw_prims(c, [p for p in sub if p["t"] != "text"], ox, oy, k, family, mono, fit_text=False)
            # text, de-overlapped on paper
            tl = [p for p in sub if p["t"] == "text"]
            items = []
            for t in tl:
                bb = _bbox(t)
                items.append([bb[0] / k, bb[1] / k, bb[2] / k, bb[3] / k, 0.0])
            _deoverlap(items)
            for t, it in zip(tl, items):
                if (t.get("align") == "center" and len(t["s"].strip()) <= 3) or t.get("ph"):
                    it[4] = 0.0
            from .dxfcanvas import role_layer, set_layer
            for t, it in zip(tl, items):
                role_layer(c, "dim" if t.get("role") == "dim" else "text", t.get("layer", ""))
                c.saveState()
                c.translate(ox + t["p"][0] / k * mm, oy + t["p"][1] / k * mm + it[4] * mm)
                c.rotate(t.get("rot") or 0)
                from .sheet import prim_color
                c.setFillColor(prim_color(t, mono))
                c.setFont(BOLD if t.get("bold") else REG, t["h"] / k * PT)
                a = t.get("align", "left")
                (c.drawCentredString if a == "center" else c.drawRightString if a == "right" else c.drawString)(0, 0, t["s"])
                c.restoreState()
            # title + scale under the view (BS 8888 style: title underlined, scale beneath)
            tx = x * mm
            ty = (y - 6.5) * mm
            if v["kind"] == "notes":            # "NOTES" heads its list
                ty = (y + h + 3) * mm
            title = (v["title"] or "").upper()
            set_layer(c, "S-ANNO-TTLV")
            c.setFillColor(black); c.setStrokeColor(black)
            c.setFont(BOLD, 5 * PT if v["kind"] in ("elevation", "plan") else 4 * PT)
            c.drawString(tx, ty, title)
            tw = c.stringWidth(title, BOLD, 5 * PT if v["kind"] in ("elevation", "plan") else 4 * PT)
            c.setLineWidth(0.5 * PT); c.line(tx, ty - 1.2 * mm, tx + tw, ty - 1.2 * mm)
            c.setLineWidth(0.25 * PT); c.line(tx, ty - 2.0 * mm, tx + tw, ty - 2.0 * mm)
            c.setFont(REG, 2.5 * PT)
            if v.get("den"):
                c.drawString(tx, ty - 5.2 * mm, f"SCALE 1:{v['den']:g}")
            # clouds
            if issues and review_marks:
                for it in issues:
                    if id(it) in placed_issue or not it.get("pos") or it["severity"] not in ("error", "warning"):
                        continue
                    px, py = it["pos"]
                    if b[0] <= px <= b[2] and b[1] <= py <= b[3]:
                        _cloud(c, ox + px / k * mm, oy + py / k * mm, it.get("label", it["n"]), it["severity"])
                        placed_issue.add(id(it))
        c.setFont(REG, 2.5 * PT); c.setFillColor(HexColor("#555555"))
        c.drawString(30 * mm, (H - 10 - 4) * mm, "Re-laid out by Detailr: every view re-plotted at a standard scale; text to ISO 3098 (2.5 / 5 mm).")
        c.showPage()
    info.sheet_no = base_no
    comments = issues or []
    if include_bbs and (bbs_rows or comments):
        _bbs_pages(c, info, bbs_rows or [], comments, W, H, family, notes=True)
    c.save()
    sm = summary(an, sheets); sm["sheet"] = sheet
    return (c.getvalue() if fmt == "dxf" else buf.getvalue()), sm


def summary(an, sheets):
    return {"sheets": len(sheets), "frames_removed": len(an["frames"]), "harvested": an["harvested"],
            "views": [{"title": v["title"], "kind": v["kind"], "scale": f"1:{v['den']:g}" if v.get("den") else "text 2.5 mm",
                       "enlarged": (round(v["factor"], 2) if v.get("factor") and v["factor"] != 1 else None),
                       "factor_from": v.get("factor_from"), "real_mm": v.get("real"), "sheet": v.get("sheet", 0) + 1,
                       "place": [round(q, 1) for q in v["place"]] if v.get("place") else None}
                      for v in an["views"]]}


def preview(prims, sheet="A1", family="BS", info=None, true_size=False):
    """Paper-space primitives of the re-laid-out sheets for the on-screen preview (mm on paper)."""
    if sheet in (None, "", "auto"):
        sheet = best_sheet(prims, family, info, true_size)
    an = analyse(prims, sheet, family, info, true_size)
    prims = an["prims"]
    sheets = pack(an, prims, sheet)
    W, H = SHEETS.get(sheet, SHEETS["A1"])
    out = []
    off = 0
    for views in sheets:
        ps = [{"t": "pl", "role": "outline", "layer": "_sheet", "closed": True, "hex": "#9aa5b6",
               "pts": [[off, 0], [off + W, 0], [off + W, H], [off, H]]},
              {"t": "pl", "role": "outline", "layer": "_sheet", "closed": True, "hex": "#1b2433",
               "pts": [[off + 20, 10], [off + W - 10, 10], [off + W - 10, H - 10], [off + 20, H - 10]]},
              {"t": "pl", "role": "outline", "layer": "_sheet", "closed": True, "hex": "#1b2433",
               "pts": [[off + W - 190, 10], [off + W - 10, 10], [off + W - 10, 68], [off + W - 190, 68]]},
              {"t": "text", "role": "text", "layer": "_sheet", "p": [off + W - 186, 60], "h": 5, "s": "TITLE BLOCK", "hex": "#1b3a6b"}]
        for v in views:
            k = v["paper_k"]; x, y, w, h = v["place"]; b = v["bbox"]
            def T(q):
                return [off + x + (q[0] - b[0]) / k, y + (q[1] - b[1]) / k]
            sizes = _fix_text(v, prims)
            bub = _bubbles(v, prims)
            for i in v["geo"]:
                p = prims[i]
                if p["t"] == "circle":
                    ps.append({**p, "c": T(p["c"]), "r": bub.get(i, p["r"] / k)})
                else:
                    ps.append({**p, "pts": [T(q) for q in p["pts"]]})
            centred = _bubble_text(v, prims, bub)
            for i, hp in sizes.items():
                p = prims[i]
                if i in centred:
                    q = T(centred[i]); ps.append({**p, "p": [q[0], q[1] - 1.25], "h": 3.5, "align": "center"})
                else:
                    ps.append({**p, "p": T(p["p"]), "h": hp})
            ps.append({"t": "text", "role": "text", "layer": "_title", "p": [off + x, y - 6.5], "h": 4, "s": (v["title"] or "").upper(), "hex": "#000000"})
            if v.get("den"):
                ps.append({"t": "text", "role": "text", "layer": "_title", "p": [off + x, y - 11.7], "h": 2.5, "s": f"SCALE 1:{v['den']:g}", "hex": "#000000"})
        out.extend(ps)
        off += W + 40
    sm = summary(an, sheets); sm["sheet"] = sheet
    return out, sm
