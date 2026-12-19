"""Standard RC detail drawings from Member-design results (BS 8666 / IStructE detailing practice).

Each function turns a design result into true-size geometry (mm) – elevation/plan plus cross-sections,
bars with their bends, links, BS 8666 call-ups with bar marks ("3Y20-01", "25Y10-03-200"),
dimensions, grid bubbles and view titles – and the matching bar bending schedule rows. The sheet is then
composed by the re-layout engine (standard scale per view, section marks, title block, BBS), so the
same drawing comes out as PDF or DXF.
"""
from __future__ import annotations

import math
import re

from . import dxf_engine, standards

L_CONC, L_BAR, L_LINK, L_DIM, L_TXT, L_GRID = "S-CONC", "S-REBAR", "S-REBAR-LINK", "S-DIMS", "S-TEXT", "S-GRID"
HEX = {L_CONC: "#1b2433", L_BAR: "#c62828", L_LINK: "#2e7d32", L_DIM: "#1565c0", L_TXT: "#1b2433", L_GRID: "#7a869a"}
ROLE = {L_CONC: "outline", L_BAR: "rebar", L_LINK: "rebar", L_DIM: "dim", L_TXT: "text", L_GRID: "centre"}
TH = 60          # body text height (real mm before the sheet normalises it to 2.5 mm)


def _bars(s):
    m = re.search(r"(\d+)\s*[YHTRB]?\s*(\d+)", s or "")
    return (int(m.group(1)), int(m.group(2))) if m else (2, 12)


def _spaced(s):
    m = re.search(r"[YHTRB]?\s*(\d+)\s*@\s*(\d+)", s or "")
    return (int(m.group(1)), int(m.group(2))) if m else (10, 200)


class Sketch:
    def __init__(self, family="BS"):
        self.p = []
        self.rows = []
        self.family = standards.code(family)
        self.G = "Y" if self.family == "BS" else "H"
        self.mark = 0
        self.k = 25.0      # expected scale of the view being drawn (real mm per paper mm) – sizes the annotation

    # ---------------------------------------------------------------- primitives
    def pl(self, pts, layer, closed=False):
        self.p.append({"t": "pl", "pts": [list(map(float, q)) for q in pts], "closed": closed, "layer": layer,
                       "role": ROLE[layer], "hex": HEX[layer], "color": 7})

    def line(self, a, b, layer):
        self.pl([a, b], layer)

    def circle(self, c, r, layer):
        self.p.append({"t": "circle", "c": [float(c[0]), float(c[1])], "r": float(r), "layer": layer,
                       "role": ROLE[layer], "hex": HEX[layer], "color": 7})

    def text(self, s, p, h=TH, layer=L_TXT, align="left", rot=0, **kw):
        self.p.append({"t": "text", "s": s, "p": [float(p[0]), float(p[1])], "h": float(h), "align": align,
                       "rot": rot, "layer": layer, "role": ROLE[layer], "hex": HEX[layer], "color": 7, **kw})

    def rect(self, x0, y0, x1, y1, layer=L_CONC):
        self.pl([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], layer, closed=True)

    def cut_hint(self, label, x, y):
        """Where section `label` is taken – the re-layout engine draws the section mark there."""
        self.text("", (x, y), h=TH, cut=label)

    # ---------------------------------------------------------------- annotation
    def dim_h(self, x1, x2, y, y_from, text=None):
        """Horizontal dimension: extension lines (1 mm gap, 2 mm overshoot), oblique ticks, figure above
        the line – BS EN ISO 129 / BS 8888 building practice. Sizes are paper mm × view scale."""
        k = self.k
        g = k * 1.0 * (1 if y_from > y else -1)
        for x in (x1, x2):
            self.line((x, y_from - g), (x, y - g * 2), L_DIM)
            self.line((x - 1.2 * k, y - 1.2 * k), (x + 1.2 * k, y + 1.2 * k), L_DIM)
        self.line((x1 - 2 * k, y), (x2 + 2 * k, y), L_DIM)
        self.text(text or str(int(round(abs(x2 - x1)))), ((x1 + x2) / 2, y + 0.8 * k), align="center", layer=L_DIM)

    def dim_v(self, y1, y2, x, x_from, text=None):
        k = self.k
        g = k * 1.0 * (1 if x_from > x else -1)
        for y in (y1, y2):
            self.line((x_from - g, y), (x - g * 2, y), L_DIM)
            self.line((x - 1.2 * k, y - 1.2 * k), (x + 1.2 * k, y + 1.2 * k), L_DIM)
        self.line((x, y1 - 2 * k), (x, y2 + 2 * k), L_DIM)
        self.text(text or str(int(round(abs(y2 - y1)))), (x - 0.8 * k, (y1 + y2) / 2), align="center", layer=L_DIM, rot=90)

    def leader(self, tip, at, s, align="left"):
        k = self.k
        self.line(tip, at, L_TXT)
        self.circle(tip, 0.5 * k, L_TXT)
        self.line(at, (at[0] + (1 if align == "left" else -1) * 3 * k, at[1]), L_TXT)     # short shoulder
        self.text(s, (at[0] + (3.8 if align == "left" else -3.8) * k, at[1] - 0.9 * k), align=align)

    def bubble(self, x, y, label, r=None):
        r = r or 4.5 * self.k
        self.circle((x, y), r, L_GRID)
        self.text(label, (x, y - 1.2 * self.k), h=3.5 * self.k, layer=L_GRID, align="center")

    def title(self, s, x, y):
        self.text(s, (x, y), h=130, layer=L_TXT)

    # ---------------------------------------------------------------- schedule
    def callup(self, n, dia, spacing=None, pos=""):
        """Next bar mark and its BS 8666 call-up text, e.g. 3Y20-01 or 25Y10-03-200."""
        self.mark += 1
        s = f"{n}{self.G}{dia}-{self.mark:02d}" + (f"-{int(spacing)}" if spacing else "") + (f" {pos}" if pos else "")
        return self.mark, s

    def schedule(self, member, mark, dia, n_each, shape, n_members=1, **dims):
        r = {"member": member, "mark": f"{mark:02d}", "type": self.G, "dia": dia, "n_members": n_members,
             "n_each": int(n_each), "shape": shape, "A": 0, "B": 0, "C": 0, "D": 0, "E": 0, "recalc": True}
        r.update({k: int(round(v)) for k, v in dims.items()})
        self.rows.append(dxf_engine.finish_bbs_row(r))

    def section_box(self, ox, oy, b, h, cover, lk, top, bot, marks, member, sides=None, label="A", k=None, top2=None, bot2=None):
        """Rectangular cross-section: concrete, link with corner bends, bars, labels and dimensions."""
        keep = self.k
        self.k = k or (10.0 if max(b, h) <= 700 else 20.0)
        self.rect(ox, oy, ox + b, oy + h)
        c = cover + lk / 2
        self.pl([(ox + c, oy + c), (ox + b - c, oy + c), (ox + b - c, oy + h - c), (ox + c, oy + h - c)], L_LINK, closed=True)
        def row(n, d, y):
            span = b - 2 * (cover + lk) - d
            xs = [ox + b / 2] if n == 1 else [ox + cover + lk + d / 2 + span * k / (n - 1) for k in range(n)]
            for x in xs:
                self.circle((x, y), d / 2, L_BAR)
            return xs
        xt = row(top[0], top[1], oy + h - cover - lk - top[1] / 2) if top else []
        xb = row(bot[0], bot[1], oy + cover + lk + bot[1] / 2) if bot else []
        if top2 and top:
            y2 = oy + h - cover - lk - top[1] - max(25, top[1]) - top2[1] / 2
            x2 = row(top2[0], top2[1], y2)
            if marks.get("top2"):
                self.leader((x2[-1], y2), (ox + b + 6 * self.k, y2 - 4 * self.k), marks["top2"])
        if bot2 and bot:
            y2 = oy + cover + lk + bot[1] + max(25, bot[1]) + bot2[1] / 2
            x2 = row(bot2[0], bot2[1], y2)
            if marks.get("bot2"):
                self.leader((x2[-1], y2), (ox + b + 6 * self.k, y2 + 4 * self.k), marks["bot2"])
        for (n, d), xs, y, txt in ((top, xt, oy + h - cover - lk - (top or (0, 0))[1] / 2, marks.get("top")),
                                   (bot, xb, oy + cover + lk + (bot or (0, 0))[1] / 2, marks.get("bot"))):
            if xs and txt:
                self.leader((xs[-1], y), (ox + b + 6 * self.k, y), txt)
        if sides:
            for k in range(1, sides[0] + 1):
                y = oy + h * k / (sides[0] + 1)
                for x in (ox + cover + lk + sides[1] / 2, ox + b - cover - lk - sides[1] / 2):
                    self.circle((x, y), sides[1] / 2, L_BAR)
        if marks.get("link"):
            self.leader((ox + b - c, oy + h / 2), (ox + b + 6 * self.k, oy + h / 2), marks["link"])
        self.dim_h(ox, ox + b, oy - 7 * self.k, oy)
        self.dim_v(oy, oy + h, ox - 7 * self.k, ox)
        self.title(f"SECTION {label}-{label}", ox, oy - 16 * self.k)
        self.k = keep


# ============================================================================ elements
def _layers(d, key, label):
    lay = d.get(key)
    if lay:
        return [(int(n), int(x)) for n, x in lay]
    return [_bars(label)]


def beam(r: dict, member="B1", family="BS") -> Sketch:
    if r["inputs"].get("support") == "line":
        return beam_line(r, member, family)
    return beam_single(r, member, family)


def beam_line(r: dict, member="B1", family="BS") -> Sketch:
    """Continuous beam with any number of spans and optional end overhangs."""
    i, d = r["inputs"], r["outputs"]["detail"]
    S = Sketch(family)
    b, h, cover = float(d.get("b", 300)), float(d.get("h", 600)), float(d.get("cover", 30))
    spans = [float(x) * 1000 for x in (i.get("spans") or [6])]
    ohl, ohr = float(i.get("oh_left") or 0) * 1000, float(i.get("oh_right") or 0) * 1000
    tl, bl = _layers(d, "top_layers", d.get("top")), _layers(d, "bot_layers", d.get("bottom"))
    (nt, dt), (nb, db) = tl[0], bl[0]
    lk, s = _spaced(d.get("links"))
    sw = 300
    sup = [0.0]
    for L in spans:
        sup.append(sup[-1] + L)
    x0, x1 = -ohl if ohl else -sw / 2, (sup[-1] + ohr) if ohr else sup[-1] + sw / 2
    total = x1 - x0
    S.k = 25.0 if total <= 9000 else 50.0
    S.line((x0, 0), (x1, 0), L_CONC); S.line((x0, h), (x1, h), L_CONC)
    S.line((x0, 0), (x0, h), L_CONC); S.line((x1, 0), (x1, h), L_CONC)
    letters = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    for k, x in enumerate(sup):
        for dx in (-sw / 2, sw / 2):
            S.line((x + dx, -14 * S.k), (x + dx, 0), L_CONC); S.line((x + dx, h), (x + dx, h + 8 * S.k), L_CONC)
        S.line((x, -16 * S.k), (x, h + 16 * S.k), L_GRID)
        S.bubble(x, h + 20.5 * S.k, letters[k % len(letters)])
    gap = lambda d1: d1 + max(25, d1)
    ytop = [h - cover - lk - dt / 2] + ([h - cover - lk - dt - max(25, dt) - tl[1][1] / 2] if len(tl) > 1 else [])
    ybot = [cover + lk + db / 2] + ([cover + lk + db + max(25, db) + bl[1][1] / 2] if len(bl) > 1 else [])
    xa, xb_ = x0 + cover, x1 - cover
    marks = {}
    calls = []
    for li, ((n, dia), y) in enumerate(zip(tl, ytop)):
        dn = min(12 * dia, h - 2 * cover - 2 * lk - (gap(dt) if li else 0))
        pts = ([(xa, y - dn)] if ohl else []) + [(xa, y), (xb_, y)] + ([(xb_, y - dn)] if ohr else [])
        S.pl(pts, L_BAR)
        m, ct = S.callup(n, dia, pos="T" + str(li + 1))
        A = xb_ - xa + dia
        if ohl and ohr:
            S.schedule(member, m, dia, n, "21", A=dn + dia / 2, B=A, C=dn + dia / 2)
        elif ohl or ohr:
            S.schedule(member, m, dia, n, "11", A=A, B=dn + dia / 2)
        else:
            S.schedule(member, m, dia, n, "00", A=A)
        marks["top" if li == 0 else "top2"] = ct; calls.append(("T", li, ct, y))
    for li, ((n, dia), y) in enumerate(zip(bl, ybot)):
        S.pl([(xa, y), (xb_, y)], L_BAR)
        m, cb = S.callup(n, dia, pos="B" + str(li + 1))
        S.schedule(member, m, dia, n, "00", A=xb_ - xa)
        marks["bot" if li == 0 else "bot2"] = cb; calls.append(("B", li, cb, y))
    # links between support faces and along overhangs
    n_l = 0
    xs_l = []
    edges = [(x0 + 50 if ohl else None, sup[0] - sw / 2 - 50 if ohl else None)]
    zones = []
    if ohl:
        zones.append((x0 + cover + 50, -sw / 2 - 50))
    for a_, b_ in zip(sup, sup[1:]):
        zones.append((a_ + sw / 2 + 50, b_ - sw / 2 - 50))
    if ohr:
        zones.append((sup[-1] + sw / 2 + 50, x1 - cover - 50))
    for z0, z1 in zones:
        if z1 <= z0:
            continue
        k = int((z1 - z0) // s) + 1
        for j in range(k):
            xs_l.append(z0 + j * s)
        n_l += k
    for x in xs_l:
        S.line((x, cover + lk / 2), (x, h - cover - lk / 2), L_LINK)
    m_l, cl = S.callup(n_l, lk, s)
    S.schedule(member, m_l, lk, n_l, "51", A=b - 2 * cover, B=h - 2 * cover, C=max(10 * lk, 75))
    marks["link"] = cl
    # call-ups placed in the longest span, clear of section marks
    k_long = max(range(len(spans)), key=lambda k: spans[k])
    sa, sb = sup[k_long], sup[k_long + 1]
    for idx_, (face, li, txt, y) in enumerate(calls):
        if face == "B":
            x = sa + (0.62 + 0.1 * li) * (sb - sa)
            S.leader((x, y), (x, -(6 + 5 * li) * S.k), txt)
        else:
            x = sa + (0.30 - 0.08 * li) * (sb - sa)
            S.leader((x, y), (x, h + (6 + 5 * li) * S.k), txt)
    xl = sa + 0.84 * (sb - sa)
    xl = min(xs_l, key=lambda v: abs(v - xl)) if xs_l else xl
    S.leader((xl, h / 2), (xl + 3 * S.k, -16 * S.k), cl)
    # dimensions: overhangs, spans (grid to grid), overall
    ticks = ([x0] if ohl else []) + sup + ([x1] if ohr else [])
    for a_, b_ in zip(ticks, ticks[1:]):
        S.dim_h(a_, b_, -22 * S.k, -14 * S.k)
    S.dim_h(x0, x1, -28 * S.k, -22 * S.k)
    S.dim_v(0, h, x1 + 10 * S.k, x1)
    # sections: A at mid-span of the longest span, B at the worst support (or overhang root)
    S.cut_hint("A", (sa + sb) / 2, h)
    xB = (sup[1] if len(sup) > 2 else (0.0 if ohl else sup[-1])) + (sw / 2 + 0.1 * max(spans) if len(sup) > 2 else (-(sw / 2 + 0.3 * ohl) if ohl else sw / 2 + 0.3 * ohr))
    S.cut_hint("B", xB, h)
    S.title(f"BEAM {member} – ELEVATION", x0, -36 * S.k)
    gx = x1 + 70 * S.k
    t2 = tl[1] if len(tl) > 1 else None; b2 = bl[1] if len(bl) > 1 else None
    S.section_box(gx, 0, b, h, cover, lk, tl[0], bl[0], marks, member, label="A", top2=t2, bot2=b2)
    S.section_box(gx + b + 2000, 0, b, h, cover, lk, tl[0], bl[0], marks, member, label="B", top2=t2, bot2=b2)
    note = f"Links {lk} mm with 135° hooks (BS 8666 shape 51) at {s} mm centres; first link 50 mm from support face."
    if total > 12000:
        note += " Bars longer than 12 m: lap 40Ø (tension) – top bars at mid-span, bottom bars over supports."
    if ohl or ohr:
        note += " Top bars run continuous over the supports into the overhangs and turn down at the free ends."
    S.notes = _notes(S, r, cover, note)
    return S


def beam_single(r: dict, member="B1", family="BS") -> Sketch:
    i, d = r["inputs"], r["outputs"]["detail"]
    S = Sketch(family)
    b, h, cover = float(d.get("b", i.get("b", 300))), float(d.get("h", i.get("h", 600))), float(d.get("cover", i.get("cover", 30)))
    L = float(i.get("span", 6)) * 1000
    cant = i.get("support") == "cant"
    nb, db = _bars(d.get("bottom")); nt, dt = _bars(d.get("top"))
    lk, s = _spaced(d.get("links"))
    sw = 300                                            # support (column) width drawn
    S.k = 25.0 if L <= 9000 else 50.0
    yb, yt = cover + lk + db / 2, h - cover - lk - dt / 2
    # concrete, supports, grids
    if cant:
        back = max(1500, max(L, 40 * dt) + 400)          # long enough to show the top-bar anchorage
        x0, x1 = -sw / 2 - back, L
        S.line((x0, 0), (x1, 0), L_CONC); S.line((x0, h), (x1, h), L_CONC); S.line((x1, 0), (x1, h), L_CONC)
        S.line((x0, -150), (x0, h + 150), L_CONC)      # break line of the back span
        S.text("BACK SPAN", (x0 + 100, h + 120))
        sup = [0.0]
    else:
        x0, x1 = -sw / 2, L + sw / 2
        S.line((x0, 0), (x1, 0), L_CONC); S.line((x0, h), (x1, h), L_CONC)
        sup = [0.0, L]
    for k, x in enumerate(sup):
        for dx in (-sw / 2, sw / 2):
            S.line((x + dx, -14 * S.k), (x + dx, 0), L_CONC); S.line((x + dx, h), (x + dx, h + 8 * S.k), L_CONC)
        S.line((x, -16 * S.k), (x, h + 16 * S.k), L_GRID)
        S.bubble(x, h + 20.5 * S.k, "AB"[k] if k < 2 else str(k + 1))
    # bars
    m_b, cb = S.callup(nb, db, pos="B")
    m_t, ct = S.callup(nt, dt, pos="T")
    if cant:
        la = max(L, 40 * dt)                            # top bars into the back span
        xs, xe = -sw / 2 - la, L - cover
        down = min(12 * dt, h - 2 * cover - 2 * lk)
        S.pl([(xs, yt), (xe, yt), (xe, yt - down)], L_BAR)
        S.schedule(member, m_t, dt, nt, "11", A=xe - xs, B=down)
        S.pl([(-sw / 2 + cover, yb), (L - cover, yb)], L_BAR)
        S.schedule(member, m_b, db, nb, "00", A=L - cover + sw / 2 - cover)
    else:
        up = min(12 * db, h - 2 * cover - 2 * lk)
        dn = min(12 * dt, h - 2 * cover - 2 * lk)
        xa, xb_ = x0 + cover, x1 - cover
        S.pl([(xa, yb + up), (xa, yb), (xb_, yb), (xb_, yb + up)], L_BAR)
        S.pl([(xa, yt - dn), (xa, yt), (xb_, yt), (xb_, yt - dn)], L_BAR)
        S.schedule(member, m_b, db, nb, "21", A=up + db / 2, B=xb_ - xa + db, C=up + db / 2)
        S.schedule(member, m_t, dt, nt, "21", A=dn + dt / 2, B=xb_ - xa + dt, C=dn + dt / 2)
    # second (inner) layers, same shape as the outer layer, set one bar Ø (min 25) inside
    tl, bl = _layers(d, "top_layers", d.get("top")), _layers(d, "bot_layers", d.get("bottom"))
    t2 = tl[1] if len(tl) > 1 else None; b2 = bl[1] if len(bl) > 1 else None
    extra = {}
    if t2:
        n2, d2 = t2; y2 = yt - dt / 2 - max(25, dt) - d2 / 2
        m2, c2 = S.callup(n2, d2, pos="T2")
        if cant:
            la = max(L, 40 * d2); xs, xe = -sw / 2 - la, L - cover - dt - 25
            dn2 = min(12 * d2, y2 - cover - lk - db - 25)
            S.pl([(xs, y2), (xe, y2), (xe, y2 - dn2)], L_BAR); S.schedule(member, m2, d2, n2, "11", A=xe - xs, B=dn2)
        else:
            xa2, xb2 = x0 + cover + dt + 25, x1 - cover - dt - 25
            dn2 = min(12 * d2, y2 - cover - lk - db - 25)
            S.pl([(xa2, y2 - dn2), (xa2, y2), (xb2, y2), (xb2, y2 - dn2)], L_BAR)
            S.schedule(member, m2, d2, n2, "21", A=dn2 + d2 / 2, B=xb2 - xa2 + d2, C=dn2 + d2 / 2)
        extra["top2"] = (c2, y2)
    if b2:
        n2, d2 = b2; y2 = yb + db / 2 + max(25, db) + d2 / 2
        m2, c2 = S.callup(n2, d2, pos="B2")
        xa2, xb2 = (-sw / 2 + cover + 50, L - cover - db - 25) if cant else (x0 + cover + db + 25, x1 - cover - db - 25)
        S.pl([(xa2, y2), (xb2, y2)], L_BAR); S.schedule(member, m2, d2, n2, "00", A=xb2 - xa2)
        extra["bot2"] = (c2, y2)
    # links
    f0 = sw / 2 + 50
    f1 = (L - cover - 50) if cant else (L - sw / 2 - 50)
    n_l = int((f1 - f0) // s) + 1
    for k in range(n_l):
        x = f0 + k * s
        S.line((x, cover + lk / 2), (x, h - cover - lk / 2), L_LINK)
    m_l, cl = S.callup(n_l, lk, s)
    A_l, B_l = b - 2 * cover, h - 2 * cover
    hook = max(10 * lk, 75)
    S.schedule(member, m_l, lk, n_l, "51", A=A_l, B=B_l, C=hook)
    # call-ups
    # call-ups kept clear of the section marks (A at mid-span / B near the support)
    xb_c = (0.68 * L) if not cant else 0.55 * L
    xt_c = (0.32 * L) if not cant else 0.08 * L
    xl_c = f0 + s * round((0.86 * L - f0) / s) if not cant else f0 + s * round((0.4 * L - f0) / s)
    S.leader((xb_c, yb), (xb_c, -6 * S.k), cb)
    S.leader((xt_c, yt), (xt_c, h + 6 * S.k), ct)
    S.leader((xl_c, h / 2), (xl_c + 3 * S.k, -11 * S.k), cl)
    if "top2" in extra:
        x = xt_c + (0.12 * L if not cant else 0.1 * L); S.leader((x, extra["top2"][1]), (x, h + 11 * S.k), extra["top2"][0])
    if "bot2" in extra:
        x = xb_c - 0.14 * L; S.leader((x, extra["bot2"][1]), (x, -11 * S.k), extra["bot2"][0])
    # dimensions: grid-to-grid, then clear span
    S.dim_h(0, L, -19 * S.k, -14 * S.k if not cant else 0)
    if not cant:
        S.dim_h(sw / 2, L - sw / 2, -25 * S.k, -14 * S.k)
    S.dim_v(0, h, (x1 + 10 * S.k), x1)
    # sections
    if cant:
        S.cut_hint("A", sw / 2 + 0.25 * L, h); S.cut_hint("B", 0.75 * L, h)
    else:
        S.cut_hint("A", L / 2, h); S.cut_hint("B", sw / 2 + 0.12 * L, h)
    S.title(f"BEAM {member} – ELEVATION", x0, -34 * S.k)
    gx = x1 + 70 * S.k
    marks = {"top": ct, "bot": cb, "link": cl, "top2": extra.get("top2", (None,))[0], "bot2": extra.get("bot2", (None,))[0]}
    S.section_box(gx, 0, b, h, cover, lk, (nt, dt), (nb, db), marks, member, label="A", top2=t2, bot2=b2)
    S.section_box(gx + b + 2000, 0, b, h, cover, lk, (nt, dt), (nb, db), marks, member, label="B", top2=t2, bot2=b2)
    S.notes = _notes(S, r, cover, f"Links {lk} mm with 135° hooks (BS 8666 shape 51) at {s} mm centres; first link 50 mm from support face.")
    return S


def column(r: dict, member="C1", family="BS") -> Sketch:
    i, d = r["inputs"], r["outputs"]["detail"]
    S = Sketch(family)
    b, h, cover = float(d.get("b", 300)), float(d.get("h", 300)), float(i.get("cover", 35))
    H = float(i.get("lex", 3.0)) / 0.85 * 1000 if i.get("lex") else 3000
    H = round(H / 50) * 50
    n, dm = _bars(d.get("main")); lk, s = _spaced(d.get("links"))
    kick, slab = 75, 200
    lap = int(math.ceil(40 * dm / 25) * 25)
    S.k = 50.0
    # elevation (vertical): slabs/beams at bottom and top
    w = max(b, h)
    for y0 in (-slab, H):
        S.rect(-w / 2 - 900, y0, w / 2 + 900, y0 + slab)
    S.line((-w / 2, 0), (-w / 2, H), L_CONC); S.line((w / 2, 0), (w / 2, H), L_CONC)
    S.line((-w / 2 - 80, kick), (w / 2 + 80, kick), L_CONC)
    S.text("KICKER", (w / 2 + 120, kick - 20))
    xb = w / 2 - cover - lk - dm / 2
    for x in (-xb, xb):
        S.pl([(x, -slab + cover), (x, H + slab + lap)], L_BAR)          # main bars, lapped above floor
    m_m, cm = S.callup(n, dm)
    S.schedule(member, m_m, dm, n, "00", A=H + slab + lap + slab - cover)
    y = kick + 50; ny = 0
    while y <= H - 50:
        S.line((-w / 2 + cover + lk / 2, y), (w / 2 - cover - lk / 2, y), L_LINK); y += s; ny += 1
    m_l, cl = S.callup(ny, lk, s)
    S.schedule(member, m_l, lk, ny, "51", A=b - 2 * cover, B=h - 2 * cover, C=max(10 * lk, 75))
    S.leader((xb, H * 0.7), (w / 2 + 10 * S.k, H * 0.7), cm)
    S.leader((0, kick + 50 + 3 * s), (w / 2 + 10 * S.k, H * 0.28), cl)
    S.text(f"LAP {lap} (40Ø)", (w / 2 + 6 * S.k, H + slab + lap / 2))
    S.dim_v(0, H, -w / 2 - 26 * S.k, -w / 2 - 18 * S.k)
    S.dim_v(H + slab, H + slab + lap, -w / 2 - 8 * S.k, -xb)
    S.dim_h(-w / 2, w / 2, -slab - 8 * S.k, -slab)
    S.title(f"COLUMN {member} – ELEVATION", -w / 2 - 900, -slab - 20 * S.k)
    # manual section mark (horizontal cut through the column)
    yc = H * 0.5
    for sgn in (-1, 1):                 # cutting plane: thick ends just outside the faces, arrows looking down
        x = sgn * w / 2
        S.p.append({"t": "pl", "pts": [[x, yc], [x + sgn * 420, yc], [x + sgn * 420, yc - 260]], "closed": False,
                    "layer": "_SECTION-MARK", "role": "outline", "hex": "#000000", "color": 7})
        S.p.append({"t": "fill", "pts": [[x + sgn * 420 - 70, yc - 220], [x + sgn * 420 + 70, yc - 220], [x + sgn * 420, yc - 400]],
                    "layer": "_SECTION-MARK", "role": "outline", "hex": "#000000", "color": 7})
        S.text("A", (x + sgn * 600, yc + 40), h=TH, align="center", ph=5.0, bold=True, layer="S-TEXT")
    # section
    side = max(0, (n - 4) // 2)
    ox = w / 2 + 2600
    marks = {"top": None, "bot": None, "link": cl}
    S.section_box(ox, 0, b, h, cover, lk, (2, dm), (2, dm), marks, member, sides=(side, dm) if side else None, label="A")
    S.k = 10.0
    S.leader((ox + b - cover - lk - dm / 2, h - cover - lk - dm / 2), (ox + b + 6 * S.k, h + 4 * S.k), cm)
    S.k = 50.0
    S.notes = _notes(S, r, cover, f"Links {lk} mm at {s} mm centres; first link 50 mm above kicker. Laps 40Ø above floor level.")
    return S


def pad(r: dict, member="F1", family="BS") -> Sketch:
    i, d = r["inputs"], r["outputs"]["detail"]
    S = Sketch(family)
    B, D, h = float(d.get("B", 2000)), float(d.get("D", d.get("B", 2000))), float(d.get("h", 500))
    cover = float(i.get("cover", 50)); cb, ch = float(i.get("col_b", 300)), float(i.get("col_h", 300))
    db, s = _spaced(d.get("bars"))
    n = int(d.get("n_each_way") or (math.floor((B - 2 * cover) / s) + 1))
    # plan
    S.k = 50.0
    S.rect(0, 0, B, D)
    S.rect(B / 2 - cb / 2, D / 2 - ch / 2, B / 2 + cb / 2, D / 2 + ch / 2)
    m1, c1 = S.callup(n, db, s, "B1"); m2, c2 = S.callup(n, db, s, "B2")
    for k in range(n):
        y = cover + (D - 2 * cover) * k / max(n - 1, 1)
        S.line((cover, y), (B - cover, y), L_BAR)
        x = cover + (B - 2 * cover) * k / max(n - 1, 1)
        S.line((x, cover), (x, D - cover), L_BAR)
    up = h - 2 * cover - 2 * db
    S.schedule(member, m1, db, n, "21", A=up, B=B - 2 * cover, C=up)
    S.schedule(member, m2, db, n, "21", A=up, B=D - 2 * cover, C=up)
    S.leader((B * 0.78, cover + (D - 2 * cover) * 3 / max(n - 1, 1)), (B + 6 * S.k, D * 0.2), c1)
    S.leader((cover + (B - 2 * cover) * (n - 3) / max(n - 1, 1), D * 0.8), (B + 6 * S.k, D * 0.85), c2)
    S.dim_h(0, B, -8 * S.k, 0); S.dim_v(0, D, -8 * S.k, 0)
    S.cut_hint("A", B / 2, D)
    S.title(f"PAD FOOTING {member} – PLAN", 0, -20 * S.k)
    # section A-A (bars: B1 as line, B2 as dots), starters, blinding
    ox = B + 3000
    S.k = 25.0
    S.rect(ox, 0, ox + B, h)
    S.line((ox - 100, -50), (ox + B + 100, -50), L_CONC); S.text("50 BLINDING", (ox + B + 150, -80))
    S.rect(ox + B / 2 - cb / 2, h, ox + B / 2 + cb / 2, h + 900)
    y1 = cover + db / 2
    S.pl([(ox + cover, y1 + up), (ox + cover, y1), (ox + B - cover, y1), (ox + B - cover, y1 + up)], L_BAR)
    for k in range(n):
        S.circle((ox + cover + db + (B - 2 * cover - 2 * db) * k / max(n - 1, 1), y1 + db), db / 2, L_BAR)
    ns, ds = 4, 16
    m3, c3 = S.callup(ns, ds, pos="STARTERS")
    for sg in (-1, 1):
        x = ox + B / 2 + sg * (cb / 2 - cover - 8)
        S.pl([(x + sg * 350, y1 + 2 * db), (x, y1 + 2 * db), (x, h + 900 + 40 * ds)], L_BAR)
    S.schedule(member, m3, ds, ns, "11", A=h - cover - 2 * db + 900 + 40 * ds, B=350)
    S.leader((ox + B / 2 + cb / 2 - cover - 8, h + 600), (ox + B / 2 + cb / 2 + 12 * S.k, h + 900), c3)
    S.leader((ox + cover + 200, y1), (ox + B + 6 * S.k, h * 0.3), c1)
    S.dim_h(ox, ox + B, -8 * S.k, 0); S.dim_v(0, h, ox - 8 * S.k, ox)
    S.title("SECTION A-A", ox, -20 * S.k)
    S.notes = _notes(S, r, cover, "Starter bars to match the column main bars; kicker 75 mm. Bottom cover 50 mm on 50 mm blinding.")
    return S


def slab(r: dict, member="S1", family="BS") -> Sketch:
    i, o = r["inputs"], r["outputs"]
    S = Sketch(family)
    re_ = o.get("reinforcement", {}); keys = list(re_)
    lx, ly, h, cover = float(i.get("lx", 4)) * 1000, float(i.get("ly", 6)) * 1000, float(i.get("h", 175)), float(i.get("cover", 25))
    cant = i.get("support") == "cant"
    if cant:
        ly = min(ly, 3000)
    a = re_.get(keys[0], {"dia": 10, "s": 200}) if keys else {"dia": 10, "s": 200}
    b2 = re_.get(keys[1], a) if len(keys) > 1 else {"dia": 10, "s": 300}
    S.k = 50.0
    S.rect(0, 0, lx, ly)
    bw = 230
    if not cant:
        for (p0, p1) in (((-bw, -bw), (lx + bw, 0)), ((-bw, ly), (lx + bw, ly + bw)), ((-bw, 0), (0, ly)), ((lx, 0), (lx + bw, ly))):
            S.rect(p0[0], p0[1], p1[0], p1[1])
    else:
        S.rect(-bw, 0, 0, ly); S.text("SUPPORTING BEAM / WALL", (-bw - 100, ly / 2), align="right")
    n1 = int((ly - 2 * cover) // a["s"]) + 1
    n2 = int((lx - 2 * cover) // b2["s"]) + 1
    m1, c1 = S.callup(n1, a["dia"], a["s"], "T1" if cant else "B1")
    m2, c2 = S.callup(n2, b2["dia"], b2["s"], "T2" if cant else "B2")
    for k in range(n1):
        y = cover + k * a["s"]
        S.line(((-max(lx, 40 * a["dia"]) if cant else cover), y), (lx - cover, y), L_BAR)
    for k in range(n2):
        x = cover + k * b2["s"]
        S.line((x, cover), (x, ly - cover), L_BAR)
    S.schedule(member, m1, a["dia"], n1, "00", A=(lx - cover + max(lx, 40 * a["dia"])) if cant else lx - 2 * cover + 2 * bw - 2 * cover)
    S.schedule(member, m2, b2["dia"], n2, "00", A=ly - 2 * cover)
    S.leader((lx * 0.6, cover + 3 * a["s"]), (lx + 8 * S.k, ly * 0.25), c1)
    S.leader((cover + 2 * b2["s"], ly * 0.7), (lx + 8 * S.k, ly * 0.75), c2)
    S.dim_h(0, lx, -bw - 8 * S.k, -bw); S.dim_v(0, ly, -bw - 8 * S.k, -bw)
    S.cut_hint("A", lx / 2, ly)
    S.title(f"SLAB {member} – PLAN" + (" (CANTILEVER)" if cant else ""), 0, -bw - 22 * S.k)
    # section strip across the short span
    ox, w = lx + 3200, min(lx, 2400)
    S.k = 20.0
    S.rect(ox, 0, ox + w, h)
    yb = (h - cover - a["dia"] / 2) if cant else (cover + a["dia"] / 2)
    S.line((ox + 40, yb), (ox + w - 40, yb), L_BAR)
    yd = yb - a["dia"] if cant else yb + a["dia"]
    k = 0
    while ox + 60 + k * b2["s"] < ox + w - 40:
        S.circle((ox + 60 + k * b2["s"], yd), b2["dia"] / 2, L_BAR); k += 1
    S.leader((ox + w * 0.4, yb), (ox + w + 6 * S.k, h + 6 * S.k), c1)
    S.dim_v(0, h, ox - 8 * S.k, ox)
    S.title("SECTION A-A", ox, -16 * S.k)
    S.notes = _notes(S, r, cover, ("Top bars to run back into the supporting slab at least the cantilever length." if cant
                                   else "Bottom bars B1 (short span) below B2 (long span)."))
    return S


def strip(r: dict, member="SF1", family="BS") -> Sketch:
    i, d = r["inputs"], r["outputs"]["detail"]
    S = Sketch(family)
    B, h, cover, wt = float(d.get("B", 900)), float(d.get("h", 225)), float(i.get("cover", 50)), float(i.get("wall_t", 225))
    dt, st = _spaced(d.get("transverse")); dd, sd = _spaced(d.get("distribution"))
    S.k = 20.0
    S.rect(0, 0, B, h)
    S.rect(B / 2 - wt / 2, h, B / 2 + wt / 2, h + 1200)
    S.text("BLOCKWALL", (B / 2 + wt / 2 + 100, h + 900))
    S.line((-100, -50), (B + 100, -50), L_CONC)
    y = cover + dt / 2
    S.line((cover, y), (B - cover, y), L_BAR)
    n = int((B - 2 * cover) // sd) + 1
    for k in range(n):
        S.circle((cover + dt + (B - 2 * cover - 2 * dt) * k / max(n - 1, 1), y + dt), dd / 2, L_BAR)
    m1, c1 = S.callup("", dt, st); m2, c2 = S.callup(n, dd, sd)
    c1 = c1.replace("-", "-", 1)
    S.schedule(member, m1, dt, max(1, int(1000 // st) + 1), "00", A=B - 2 * cover)
    S.schedule(member, m2, dd, n, "00", A=1000)
    S.leader((B * 0.3, y), (B + 6 * S.k, h * 0.2), c1 + " (per m run)")
    S.leader((cover + dt, y + dt), (B + 6 * S.k, h + 12 * S.k), c2)
    S.dim_h(0, B, -8 * S.k, 0); S.dim_v(0, h, -8 * S.k, 0)
    S.title(f"STRIP FOOTING {member} – SECTION", 0, -20 * S.k)
    S.notes = _notes(S, r, cover, "Schedule per metre run of wall. 50 mm blinding.")
    return S


def _notes(S, r, cover, extra):
    fam = S.family
    grade = r["inputs"].get("grade") or ("C25/30" if fam == "BS" else "C30/37")
    return [f"Concrete {grade}; reinforcement {'B500 high yield (Y)' if fam == 'BS' else 'B500B (H)'} to BS 4449.",
            f"Nominal cover {int(cover)} mm to all reinforcement.",
            "Bars scheduled to BS 8666:2020; bend radii to BS 8666 Table 2.", extra,
            "Do not scale. Dimensions in millimetres."]


ELEMENTS = {"rc-beam": beam, "rc-column": column, "pad-footing": pad, "rc-slab": slab, "strip-footing": strip}


def build(result: dict, member=None, family=None):
    fn = ELEMENTS.get(result.get("element"))
    if not fn:
        raise ValueError("Detail drawings are available for RC beams, columns, slabs, pad and strip footings.")
    fam = family or result.get("code", "BS")
    default = {"rc-beam": "B1", "rc-column": "C1", "pad-footing": "F1", "rc-slab": "S1", "strip-footing": "SF1"}[result["element"]]
    S = fn(result, member or default, fam)
    # general notes as their own block below the details
    ys = [q[1] for p in S.p for q in (p.get("pts") or [p.get("c") or p.get("p")])]
    xs = [q[0] for p in S.p for q in (p.get("pts") or [p.get("c") or p.get("p")])]
    x0, y0 = min(xs), min(ys) - 2600
    S.text("NOTES:", (x0, y0), h=TH)
    for k, n in enumerate(getattr(S, "notes", [])):
        S.text(f"{k + 1}. {n}", (x0, y0 - (k + 1) * 110), h=TH)
    return S
