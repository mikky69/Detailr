"""Drawing sheet frame and title block (BS EN ISO 5457 / BS EN ISO 7200 layout).

`draw_frame(c, w, h, info)` draws the border, zone references, revision table,
notes panel and title block, and returns the clear drawing area as
(x0, y0, x1, y1) in points.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from reportlab.lib.colors import black, white, HexColor, Color
from reportlab.lib.units import mm

from .fonts import REG, BOLD

SHEETS = {"A0": (1189, 841), "A1": (841, 594), "A2": (594, 420), "A3": (420, 297), "A4": (297, 210)}


@dataclass
class TitleInfo:
    firm: str = "Your Engineering Firm"
    firm_address: str = ""
    project: str = "Project name"
    client: str = ""
    drawing: str = "Drawing title"
    sheet_no: str = "S-01"
    scale: str = "1:20"
    date: str = ""
    drawn_by: str = ""
    checked_by: str = ""
    approved_by: str = ""
    revision: str = "A"
    status: str = "FOR APPROVAL"
    standard: str = "BS"
    sheet_size: str = "A3"
    logo_path: str | None = None
    logo: str = ""            # data URL (data:image/png;base64,...) uploaded in the app
    accent: str = "#1b3a6b"
    notes: list = field(default_factory=list)
    revisions: list = field(default_factory=list)   # [{"rev","date","desc","by"}]
    job_no: str = ""

    @classmethod
    def from_dict(cls, d: dict) -> "TitleInfo":
        known = {k: v for k, v in (d or {}).items() if k in cls.__dataclass_fields__}
        return cls(**known)


def logo_reader(src):
    """ImageReader for a data URL / base64 string / file path, or None."""
    if not src:
        return None
    try:
        import base64, io as _io
        from reportlab.lib.utils import ImageReader
        if src.startswith("data:"):
            src = src.split(",", 1)[1]
            return ImageReader(_io.BytesIO(base64.b64decode(src)))
        if len(src) > 260:
            return ImageReader(_io.BytesIO(base64.b64decode(src)))
        return ImageReader(src)
    except Exception:
        return None


def draw_logo(c, img, x, y, w, h, pad=0.8 * mm):
    """Logo on a white plate, aspect kept, centred."""
    from reportlab.lib.colors import white as _w
    c.saveState()
    c.setFillColor(_w); c.roundRect(x, y, w, h, 1 * mm, fill=1, stroke=0)
    iw, ih = img.getSize()
    k = min((w - 2 * pad) / iw, (h - 2 * pad) / ih)
    c.drawImage(img, x + (w - iw * k) / 2, y + (h - ih * k) / 2, iw * k, ih * k, mask="auto")
    c.restoreState()


def _text(c, x, y, s, size=7, bold=False, color=black, align="left"):
    c.setFillColor(color)
    c.setFont(BOLD if bold else REG, size)
    s = str(s)
    if align == "center":
        c.drawCentredString(x, y, s)
    elif align == "right":
        c.drawRightString(x, y, s)
    else:
        c.drawString(x, y, s)


def _fit(c, s, maxw, size, bold=False):
    font = BOLD if bold else REG
    while size > 4 and c.stringWidth(str(s), font, size) > maxw:
        size -= 0.25
    return size


def draw_frame(c, w, h, t: TitleInfo, notes_panel=True):
    if hasattr(c, "set_layer"):
        c.set_layer("S-SHEET-TTLB")
    big = w > 450 * mm
    ml = 20 * mm
    m = 10 * mm
    c.setStrokeColor(black)
    # trimmed sheet edge marks + border
    c.setLineWidth(1.4)
    c.rect(ml, m, w - ml - m, h - 2 * m)
    # zone grid (ISO 5457): letters vertical, numbers horizontal
    c.setLineWidth(0.4)
    zone = 50 * mm
    nx = max(2, int((w - ml - m) // zone)); ny = max(2, int((h - 2 * m) // zone))
    zx = (w - ml - m) / nx; zy = (h - 2 * m) / ny
    c.setFont(REG, 6)
    for i in range(nx):
        cx = ml + (i + 0.5) * zx
        c.drawCentredString(cx, m - 6, str(i + 1)); c.drawCentredString(cx, h - m + 2.5, str(i + 1))
        if i:
            x = ml + i * zx
            c.line(x, m, x, m - 3 * mm); c.line(x, h - m, x, h - m + 3 * mm)
    for j in range(ny):
        cy = m + (j + 0.5) * zy
        L = chr(ord("A") + (ny - 1 - j))
        c.drawCentredString(ml - 5, cy - 2, L); c.drawCentredString(w - m + 5, cy - 2, L)
        if j:
            y = m + j * zy
            c.line(ml, y, ml - 3 * mm, y); c.line(w - m, y, w - m + 3 * mm, y)
    # centring marks
    c.setLineWidth(0.8)
    c.line(w / 2, m, w / 2, m - 5 * mm); c.line(w / 2, h - m, w / 2, h - m + 5 * mm)
    c.line(ml, h / 2, ml - 5 * mm, h / 2); c.line(w - m, h / 2, w - m + 5 * mm, h / 2)

    # ---------------- title block (180 mm wide, ISO 7200)
    bw = 180 * mm
    bh = 58 * mm if big or w >= 400 * mm else 50 * mm
    x0, y0 = w - m - bw, m
    acc = HexColor(t.accent)
    c.setLineWidth(1.0)
    c.rect(x0, y0, bw, bh)
    # firm band
    fb = 11 * mm
    c.setFillColor(acc)
    c.rect(x0, y0 + bh - fb, bw, fb, fill=1, stroke=0)
    tx = x0 + 3 * mm
    img = logo_reader(t.logo or t.logo_path)
    if img:
        try:
            draw_logo(c, img, x0 + 1.2 * mm, y0 + bh - fb + 1.0 * mm, 34 * mm, fb - 2.0 * mm)
            tx = x0 + 37.5 * mm
        except Exception:
            pass
    _text(c, tx, y0 + bh - 6 * mm, t.firm.upper(), _fit(c, t.firm.upper(), x0 + bw - 30 * mm - tx, 11, True), True, white)
    if t.firm_address:
        _text(c, tx, y0 + bh - 9.5 * mm, t.firm_address, 6, False, white)
    # status stamp at right of band
    _text(c, x0 + bw - 3 * mm, y0 + bh - 6.8 * mm, t.status.upper(), 8, True, HexColor("#ffd166"), "right")

    # rows
    c.setLineWidth(0.5)
    rows_top = y0 + bh - fb
    r1 = rows_top - 12 * mm
    c.line(x0, r1, x0 + bw, r1)
    _text(c, tx - (tx - x0) + 3 * mm, rows_top - 3.5 * mm, "PROJECT", 5, color=HexColor("#555555"))
    _text(c, x0 + 3 * mm, rows_top - 8.5 * mm, t.project, _fit(c, t.project, 110 * mm, 10, True), True)
    _text(c, x0 + 118 * mm, rows_top - 3.5 * mm, "CLIENT", 5, color=HexColor("#555555"))
    _text(c, x0 + 118 * mm, rows_top - 8.5 * mm, t.client, _fit(c, t.client, 58 * mm, 8))
    c.line(x0 + 115 * mm, rows_top, x0 + 115 * mm, r1)
    r2 = r1 - 12 * mm
    c.line(x0, r2, x0 + bw, r2)
    _text(c, x0 + 3 * mm, r1 - 3.5 * mm, "DRAWING TITLE", 5, color=HexColor("#555555"))
    _text(c, x0 + 3 * mm, r1 - 9 * mm, t.drawing, _fit(c, t.drawing, bw - 6 * mm, 11, True), True)
    # cells grid
    cells = [("SCALE @ " + t.sheet_size, t.scale), ("DATE", t.date), ("DRAWN", t.drawn_by),
             ("CHECKED", t.checked_by), ("APPROVED", t.approved_by),
             ("JOB No.", t.job_no), ("DESIGN CODE", {"BS": "BS 8110/5950", "EC": "EN 1992/1993"}.get(t.standard, t.standard)),
             ("DRAWING No.", t.sheet_no), ("REV", t.revision)]
    cw = bw / 5
    ch = (r2 - y0) / 2
    for i, (k, v) in enumerate(cells[:5]):
        cx = x0 + i * cw
        c.rect(cx, y0 + ch, cw, ch)
        _text(c, cx + 2 * mm, y0 + 2 * ch - 3.5 * mm, k, 5, color=HexColor("#555555"))
        _text(c, cx + 2 * mm, y0 + ch + 2.5 * mm, v, _fit(c, v, cw - 4 * mm, 8, True), True)
    wide = [(0, 1), (1, 1), (2, 2.3), (4.3, 0.7)]
    for (k, v), (start, span) in zip(cells[5:], wide):
        cx = x0 + start * cw
        c.rect(cx, y0, span * cw, ch)
        _text(c, cx + 2 * mm, y0 + ch - 3.5 * mm, k, 5, color=HexColor("#555555"))
        size = 12 if k in ("DRAWING No.", "REV") else 8
        _text(c, cx + 2 * mm, y0 + 2.5 * mm, v, _fit(c, v, span * cw - 4 * mm, size, True), True)

    top = y0 + bh
    # ---------------- revision table
    revs = t.revisions or [{"rev": t.revision, "date": t.date, "desc": "First issue – " + t.status.lower(), "by": t.drawn_by}]
    rh = 4.5 * mm
    rt = top + rh * (len(revs) + 1)
    c.setLineWidth(0.5)
    c.rect(x0, top, bw, rt - top)
    cols = [0, 12, 34, 150, 180]
    for i, hd in enumerate(["REV", "DATE", "DESCRIPTION", "BY"]):
        _text(c, x0 + cols[i] * mm + 1.5 * mm, rt - rh + 1.4 * mm, hd, 5.5, True)
    c.line(x0, rt - rh, x0 + bw, rt - rh)
    for k, r in enumerate(revs):
        yy = rt - rh * (k + 2) + 1.4 * mm
        for i, key in enumerate(["rev", "date", "desc", "by"]):
            _text(c, x0 + cols[i] * mm + 1.5 * mm, yy, r.get(key, ""), 6)
    for cx in cols[1:-1]:
        c.line(x0 + cx * mm, top, x0 + cx * mm, rt)

    # ---------------- notes panel (right column) – only where the sheet is wide enough
    use_column = notes_panel and bool(t.notes) and (w - ml - m - bw) >= 260 * mm
    if use_column:
        ntop = h - m - 4 * mm
        c.setLineWidth(0.5)
        c.line(x0, rt, x0, h - m)
        _text(c, x0 + 3 * mm, ntop - 2 * mm, "GENERAL NOTES", 8, True)
        c.line(x0 + 3 * mm, ntop - 3.2 * mm, x0 + 35 * mm, ntop - 3.2 * mm)
        y = ntop - 8 * mm
        from reportlab.lib.utils import simpleSplit
        for i, n in enumerate(t.notes, 1):
            for ln in simpleSplit(f"{i}. {n}", REG, 6.3, bw - 8 * mm):
                if y < rt + 4 * mm:
                    break
                _text(c, x0 + 3 * mm, y, ln, 6.3)
                y -= 3.0 * mm
            y -= 1.2 * mm
        return (ml + 8 * mm, m + 8 * mm, x0 - 8 * mm, h - m - 8 * mm)
    return (ml + 8 * mm, rt + 6 * mm, w - m - 8 * mm, h - m - 8 * mm)


def draw_scale_bar(c, x, y, scale, units_len_mm=None):
    """Scale bar showing model metres at given 1:scale."""
    model = units_len_mm or _nice_bar(scale)
    paper = model / scale * mm
    segs = 5
    c.setLineWidth(0.4)
    for i in range(segs):
        c.setFillColor(black if i % 2 == 0 else white)
        c.rect(x + i * paper / segs, y, paper / segs, 1.6 * mm, fill=1, stroke=1)
    c.setFillColor(black)
    c.setFont(REG, 5.5)
    for i in range(segs + 1):
        val = model * i / segs
        lab = f"{val/1000:g}" if model >= 1000 else f"{val:g}"
        c.drawCentredString(x + i * paper / segs, y - 2.6 * mm, lab)
    c.drawString(x + paper + 2 * mm, y, ("m" if model >= 1000 else "mm") + f"   SCALE 1:{scale:g}")


def _nice_bar(scale):
    target = 60 * scale  # ~60 mm on paper
    for v in (50, 100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000, 20000, 25000, 50000, 100000):
        if v >= target * 0.6:
            return v
    return 100000
