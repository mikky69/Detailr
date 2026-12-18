"""Compose professional, scaled PDF drawing sheets from DXF primitives."""
from __future__ import annotations

import io
import math

from reportlab.lib.colors import black, HexColor, Color
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.lib.utils import simpleSplit

from .fonts import REG, BOLD

from . import standards, dxf_engine
from .titleblock import TitleInfo, draw_frame, draw_scale_bar, SHEETS

ACI = {1: "#ff0000", 2: "#ffff00", 3: "#00ff00", 4: "#00ffff", 5: "#0000ff", 6: "#ff00ff", 7: "#000000",
       8: "#808080", 9: "#c0c0c0", 30: "#ff7f00", 40: "#ffbf00", 140: "#00bfff", 150: "#007fff", 250: "#333333"}
PT = 72 / 25.4  # points per mm


def prim_color(pr, mono):
    if mono:
        return black
    if pr.get("hex"):
        return HexColor(pr["hex"])
    return aci_color(pr.get("color", 7), mono)


def aci_color(i, mono):
    if mono:
        return black
    h = ACI.get(int(i) % 256 if i else 7)
    if not h:
        return black
    if h in ("#ffff00", "#00ff00", "#00ffff"):   # too light on white paper
        h = {"#ffff00": "#b59a00", "#00ff00": "#178a17", "#00ffff": "#0a8a9a"}[h]
    return HexColor(h)


def choose_scale(ext, area_w_mm, area_h_mm, family="BS"):
    w = max(ext[2] - ext[0], 1.0); h = max(ext[3] - ext[1], 1.0)
    for s in standards.DRAWING[family]["scales"]:
        if w / s <= area_w_mm and h / s <= area_h_mm:
            return s
    return standards.DRAWING[family]["scales"][-1]


def snap_text(h_paper, family):
    std = standards.DRAWING[family]["text_heights"]
    return min(std, key=lambda v: abs(v - h_paper)) if h_paper < 8 else h_paper


def _dim_line(c, x1, y1, x2, y2, off, text, lw=0.18):
    """Simple aligned dimension in paper points with arrowheads, offset perpendicular by off (pt)."""
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy)
    if L < 1:
        return
    ux, uy = dx / L, dy / L
    nx, ny = -uy, ux
    a1 = (x1 + nx * off, y1 + ny * off); a2 = (x2 + nx * off, y2 + ny * off)
    c.setLineWidth(lw * PT)
    c.setStrokeColor(black)
    ext = 2 * mm * (1 if off > 0 else -1)
    c.line(x1 + nx * 1.5 * mm * (1 if off > 0 else -1), y1 + ny * 1.5 * mm * (1 if off > 0 else -1), a1[0] + nx * ext * 0.6, a1[1] + ny * ext * 0.6)
    c.line(x2 + nx * 1.5 * mm * (1 if off > 0 else -1), y2 + ny * 1.5 * mm * (1 if off > 0 else -1), a2[0] + nx * ext * 0.6, a2[1] + ny * ext * 0.6)
    c.line(*a1, *a2)
    ah = 2.5 * mm
    for (px, py), sgn in ((a1, 1), (a2, -1)):
        p = c.beginPath()
        p.moveTo(px, py)
        p.lineTo(px + sgn * ux * ah + nx * ah * 0.3, py + sgn * uy * ah + ny * ah * 0.3)
        p.lineTo(px + sgn * ux * ah - nx * ah * 0.3, py + sgn * uy * ah - ny * ah * 0.3)
        p.close()
        c.setFillColor(black)
        c.drawPath(p, stroke=0, fill=1)
    c.saveState()
    mx, my = (a1[0] + a2[0]) / 2, (a1[1] + a2[1]) / 2
    c.translate(mx + nx * 1.2 * mm, my + ny * 1.2 * mm)
    ang = math.degrees(math.atan2(uy, ux))
    if ang > 90 or ang < -90:
        ang += 180
    c.rotate(ang)
    c.setFont(REG, 2.5 * PT)
    c.drawCentredString(0, 0, text)
    c.restoreState()


def draw_prims(c, prims, ox, oy, scale, family="BS", mono=True, fit_text=True, lw_overrides=None, clip=None):
    lws = dict(standards.DRAWING[family]["lineweights"])
    lws.update(lw_overrides or {})
    s = PT / scale  # model mm -> points

    def X(x):
        return ox + x * s

    def Y(y):
        return oy + y * s

    if clip:
        c.saveState()
        p = c.beginPath(); p.rect(*clip); c.clipPath(p, stroke=0, fill=0)
    # draw order: hatch, default/outline, hidden, centre, dim, rebar, text
    order = {"hatch": 0, "default": 1, "outline": 2, "hidden": 3, "centre": 3, "dim": 4, "rebar": 5, "text": 6}
    from .dxfcanvas import role_layer
    for pr in sorted(prims, key=lambda p: order.get(p.get("role", "default"), 1)):
        role = pr.get("role", "default")
        col = prim_color(pr, mono)
        if pr["t"] == "text":
            continue
        role_layer(c, role, pr.get("layer", ""))
        lw = lws.get(role, lws["default"])
        if role == "rebar" and pr.get("w"):
            lw = max(lw, min(pr["w"] / scale, 1.2))
        if pr.get("lw"):                 # hairline entities (letters exported as lines)
            lw = min(lw, 0.13)
        c.setStrokeColor(col); c.setFillColor(col)
        c.setLineWidth(lw * PT)
        if role == "hidden":
            c.setDash(3 * PT * 0.8, 1.5 * PT * 0.8)
        elif role == "centre":
            c.setDash([6 * PT * 0.8, 1.2 * PT * 0.8, 1 * PT * 0.8, 1.2 * PT * 0.8])
        else:
            c.setDash()
        c.setLineCap(1 if role == "rebar" else 0)
        c.setLineJoin(1)
        if pr["t"] == "pl":
            pts = pr["pts"]
            p = c.beginPath()
            p.moveTo(X(pts[0][0]), Y(pts[0][1]))
            for x, y in pts[1:]:
                p.lineTo(X(x), Y(y))
            if pr.get("closed"):
                p.close()
            c.drawPath(p, stroke=1, fill=0)
        elif pr["t"] == "circle":
            r = pr["r"] * s
            filled = role == "rebar" and r < 3 * mm
            c.circle(X(pr["c"][0]), Y(pr["c"][1]), r, stroke=1, fill=1 if filled else 0)
        elif pr["t"] == "fill":
            p = c.beginPath()
            pts = pr["pts"]
            p.moveTo(X(pts[0][0]), Y(pts[0][1]))
            for x, y in pts[1:]:
                p.lineTo(X(x), Y(y))
            p.close()
            if role == "hatch":
                c.setFillColor(Color(col.red, col.green, col.blue, alpha=0.18) if not mono else Color(0, 0, 0, alpha=0.12))
            c.drawPath(p, stroke=0, fill=1)
    c.setDash()
    for pr in prims:
        if pr["t"] != "text":
            continue
        hp = pr["h"] / scale
        if fit_text:
            hp = max(snap_text(hp, family), 1.8)
        col = prim_color(pr, mono)
        role_layer(c, "text" if pr.get("role") != "dim" else "dim", pr.get("layer", ""))
        c.saveState()
        c.translate(X(pr["p"][0]), Y(pr["p"][1]))
        c.rotate(pr.get("rot", 0) or 0)
        c.setFillColor(col)
        c.setFont(REG, hp * PT)
        a = pr.get("align", "left")
        if a == "center":
            c.drawCentredString(0, 0, pr["s"])
        elif a == "right":
            c.drawRightString(0, 0, pr["s"])
        else:
            c.drawString(0, 0, pr["s"])
        c.restoreState()
    if clip:
        c.restoreState()


def compose_pdf(data: dict, info: TitleInfo, scale=None, sheet="A1", mono=True, fit_text=True,
                fillet_bars=True, overall_dims=True, include_bbs=True, bbs_rows=None, issues=None,
                default_bar_dia=16.0, review=None, review_marks=True, filleted=0, fmt="pdf") -> bytes:
    """review: list of issue dicts from detailr.review.run – clouded on the sheet and listed with the BBS."""
    family = standards.code(info.standard)
    info.standard = family
    if not info.notes:
        info.notes = list(standards.DRAWING[family]["notes"]) + [standards.DRAWING[family]["cover_note"]]
    prims = [dict(p, pts=[list(q) for q in p["pts"]]) if "pts" in p else dict(p) for p in data["prims"]]
    filleted = (dxf_engine.apply_bend_radii(prims, family, default_bar_dia) if fillet_bars else 0) or filleted
    W, H = SHEETS.get(sheet, SHEETS["A1"])
    buf = io.BytesIO()
    if fmt == "dxf":
        from .dxfcanvas import DxfCanvas
        c = DxfCanvas((W * mm, H * mm))
    else:
        c = canvas.Canvas(buf, pagesize=(W * mm, H * mm))
    c.setTitle(f"{info.sheet_no} {info.drawing}")
    c.setAuthor(info.firm)
    c.setSubject(f"Detailr – {standards.CODES[family]['label']}")
    ext = dxf_engine.extents(prims)
    # first pass to know drawing area
    info.sheet_size = sheet
    tmp = canvas.Canvas(io.BytesIO(), pagesize=(W * mm, H * mm))
    area = draw_frame(tmp, W * mm, H * mm, info)
    aw = (area[2] - area[0]) / mm - (18 if overall_dims else 6)
    ah = (area[3] - area[1]) / mm - (22 if overall_dims else 12)
    sc = scale or choose_scale(ext, aw, ah, family)
    info.scale = f"1:{sc:g}"
    area = draw_frame(c, W * mm, H * mm, info)
    dw = (ext[2] - ext[0]) / sc * mm
    dh = (ext[3] - ext[1]) / sc * mm
    cx = (area[0] + area[2]) / 2 + (4 * mm if overall_dims else 0)
    cy = (area[1] + area[3]) / 2 + (5 * mm if overall_dims else 0)
    ox = cx - dw / 2 - ext[0] / sc * mm
    oy = cy - dh / 2 - ext[1] / sc * mm
    draw_prims(c, prims, ox, oy, sc, family, mono, fit_text, clip=(area[0], area[1], area[2] - area[0], area[3] - area[1]))
    if review and review_marks:
        for it in review:
            if it.get("pos") and it["severity"] in ("error", "warning"):
                px, py = ox + it["pos"][0] / sc * mm, oy + it["pos"][1] / sc * mm
                if area[0] <= px <= area[2] and area[1] <= py <= area[3]:
                    _cloud(c, px, py, it["n"], it["severity"])
    if overall_dims:
        x1, y1 = ox + ext[0] / sc * mm, oy + ext[1] / sc * mm
        x2, y2 = ox + ext[2] / sc * mm, oy + ext[3] / sc * mm
        _dim_line(c, x1, y1, x2, y1, -9 * mm, f"{ext[2]-ext[0]:.0f}")
        _dim_line(c, x1, y2, x1, y1, -9 * mm, f"{ext[3]-ext[1]:.0f}")
    # scale bar + view title
    draw_scale_bar(c, area[0] + 2 * mm, area[1] + 3 * mm, sc)
    c.setFont(BOLD, 3.5 * PT)
    title = info.drawing.upper()
    c.drawString(area[0] + 2 * mm, area[3] - 3 * mm, title)
    c.setLineWidth(0.5 * PT)
    tw = c.stringWidth(title, BOLD, 3.5 * PT)
    c.line(area[0] + 2 * mm, area[3] - 4.2 * mm, area[0] + 2 * mm + tw, area[3] - 4.2 * mm)
    c.setFont(REG, 2.5 * PT)
    c.drawString(area[0] + 2 * mm, area[3] - 7.5 * mm, f"SCALE 1:{sc:g} @ {sheet}" +
                 (f"   ·   {filleted} bars redrawn to {'BS 8666' if family=='BS' else 'EN 1992 Tab. 8.1N'} bend radii" if filleted else ""))
    c.showPage()
    small = (W - 210) < 260
    comments = review if review else (issues or [])
    if include_bbs and (bbs_rows or comments or small):
        _bbs_pages(c, info, bbs_rows or [], comments, W, H, family, notes=small)
    c.save()
    return c.getvalue() if fmt == "dxf" else buf.getvalue()


def _cloud(c, x, y, n, severity):
    """Revision cloud with a numbered tag (BS 8888 practice for marking changes / comments)."""
    col = HexColor("#c62828") if severity == "error" else HexColor("#e08a00")
    if hasattr(c, "set_layer"):
        c.set_layer("S-ANNO-REVS")
    R, k = 9 * mm, 12
    rs = R * math.sin(math.pi / k) * 1.15
    c.saveState()
    c.setStrokeColor(col); c.setLineWidth(0.8)
    p = c.beginPath()
    for i in range(k):
        a = 2 * math.pi * (i + 0.5) / k
        cx, cy = x + R * math.cos(a), y + R * math.sin(a)
        deg = math.degrees(a)
        p.arc(cx - rs, cy - rs, cx + rs, cy + rs, deg - 90, 180)
    c.drawPath(p, stroke=1, fill=0)
    tx, ty = x + R * 0.9, y + R * 0.9
    c.setFillColor(col)
    c.circle(tx, ty, 2.6 * mm, stroke=0, fill=1)
    c.setFillColor(HexColor("#ffffff")); c.setFont(BOLD, 7 if len(str(n)) < 3 else 5)
    c.drawCentredString(tx, ty - 2.4, str(n))
    c.restoreState()


def summary_pdf(info: TitleInfo, rows, comments, sheet="A2") -> bytes:
    """Stand-alone BBS + review-comments sheet(s) – used when several drawings are exported together."""
    family = standards.code(info.standard)
    if not info.notes:
        info.notes = list(standards.DRAWING[family]["notes"]) + [standards.DRAWING[family]["cover_note"]]
    W, H = SHEETS.get(sheet, SHEETS["A2"])
    info.sheet_size = sheet
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(W * mm, H * mm))
    _bbs_pages(c, info, rows, comments, W, H, family, notes=True)
    c.save()
    return buf.getvalue()


def _bbs_pages(c, info, rows, issues, W, H, family, notes=False):
    info2 = TitleInfo(**{**info.__dict__})
    info2.drawing = (info.drawing + " – Bar bending schedule") if rows else (info.drawing + " – Notes")
    info2.sheet_no = info.sheet_no + ("-BBS" if rows else "-N")
    info2.scale = "NTS"
    area = draw_frame(c, W * mm, H * mm, info2, notes_panel=False)
    if hasattr(c, "set_layer"):
        c.set_layer("S-ANNO-SCHD")
    x0, y0, x1, y1 = area
    y = y1 - 4 * mm
    c.setFont(BOLD, 10)
    if rows:
        c.drawString(x0, y, f"BAR BENDING SCHEDULE TO BS 8666:2020")
        y -= 7 * mm
        cols = [("Member", 34), ("Bar mark", 14), ("Type & size", 16), ("No. mbrs", 13), ("No. in each", 14),
                ("Total no.", 13), ("Length (mm)", 18), ("Shape", 12), ("A", 14), ("B", 14), ("C", 14),
                ("D", 14), ("E/r", 14), ("Mass (kg)", 16)]
        tw = sum(wd for _, wd in cols) * mm
        sx = min(1.0, (x1 - x0) / tw)
        rh = 5.2 * mm
        c.setFillColor(HexColor(info.accent))
        c.rect(x0, y - rh + 1.5 * mm, tw * sx, rh, fill=1, stroke=0)
        c.setFillColor(HexColor("#ffffff"))
        c.setFont(BOLD, 6.5)
        xx = x0
        for name, wd in cols:
            c.drawString(xx + 1.2 * mm, y - 2 * mm, name)
            xx += wd * mm * sx
        y -= rh
        c.setFillColor(black)
        c.setFont(REG, 7)
        total = 0
        for i, r in enumerate(rows):
            if y < y0 + 30 * mm:
                c.showPage()
                area = draw_frame(c, W * mm, H * mm, info2, notes_panel=False)
                x0, y0, x1, y1 = area
                y = y1 - 8 * mm
            if i % 2:
                c.setFillColor(HexColor("#eef2f8"))
                c.rect(x0, y - rh + 1.5 * mm, tw * sx, rh, fill=1, stroke=0)
                c.setFillColor(black)
            vals = [str(r.get("member", ""))[:22], r.get("mark", ""), f"{r.get('type','Y')}{r.get('dia','')}", r.get("n_members", 1),
                    r.get("n_each", 1), r.get("total", ""), f"{float(r.get('length',0)):.0f}", r.get("shape", "00"),
                    r.get("A", "") or "", r.get("B", "") or "", r.get("C", "") or "", r.get("D", "") or "",
                    r.get("E", "") or "", f"{r.get('kg',0):.1f}"]
            xx = x0
            for (name, wd), v in zip(cols, vals):
                c.drawString(xx + 1.2 * mm, y - 2 * mm, str(v))
                xx += wd * mm * sx
            total += r.get("kg", 0)
            y -= rh
        c.setLineWidth(0.6)
        c.line(x0, y + 1.5 * mm, x0 + tw * sx, y + 1.5 * mm)
        summ = dxf_engine.bbs_summary(rows)
        c.setFont(BOLD, 8)
        y -= 3 * mm
        c.drawString(x0, y, f"TOTAL MASS: {summ['total_kg']:.1f} kg ({summ['total_t']:.3f} t)   –   " +
                     "   ".join(f"{info.standard=='EC' and 'H' or 'Y'}{d}: {kg:.1f} kg" for d, kg in summ["by_dia_kg"].items()))
        y -= 10 * mm
    if issues:
        c.setFont(BOLD, 9)
        c.setFillColor(HexColor("#b00020"))
        c.drawString(x0, y, "ENGINEERING REVIEW – COMMENTS FOR APPROVAL (numbers match the clouds on the drawing)")
        c.setFillColor(black)
        y -= 5.5 * mm
        sev_col = {"error": HexColor("#c62828"), "warning": HexColor("#b06d00"), "fixed": HexColor("#1f8a4c"), "info": HexColor("#555555")}
        sev_lab = {"error": "ACTION", "warning": "CHECK", "fixed": "CORRECTED", "info": "NOTE"}
        for it in issues:
            if y < y0 + 25 * mm:
                c.showPage()
                x0, y0, x1, y1 = draw_frame(c, W * mm, H * mm, info2, notes_panel=False)
                y = y1 - 8 * mm
            if isinstance(it, str):
                c.setFont(REG, 7.5); c.drawString(x0 + 3 * mm, y, "• " + it); y -= 4 * mm
                continue
            c.setFillColor(sev_col.get(it["severity"], black)); c.setFont(BOLD, 7.5)
            c.drawString(x0 + 2 * mm, y, f"{it.get('page_tag', '')}{it['n']}")
            c.drawString(x0 + 12 * mm, y, sev_lab.get(it["severity"], ""))
            c.setFillColor(black); c.setFont(BOLD, 7.5)
            c.drawString(x0 + 34 * mm, y, it["title"][:120])
            y -= 3.6 * mm
            extra = " – ".join(v for v in (it.get("detail"), it.get("clause")) if v)
            if extra:
                c.setFont(REG, 6.8)
                for ln in simpleSplit(extra, REG, 6.8, (x1 - x0) - 40 * mm)[:2]:
                    c.drawString(x0 + 34 * mm, y, ln); y -= 3.2 * mm
            y -= 1.4 * mm
        y -= 6 * mm
    if notes:
        c.setFont(BOLD, 9)
        c.drawString(x0, y, "GENERAL NOTES")
        y -= 5 * mm
        c.setFont(REG, 7.5)
        for i, n in enumerate(info.notes, 1):
            for ln in simpleSplit(f"{i}. {n}", REG, 7.5, (x1 - x0) * 0.6):
                c.drawString(x0 + 3 * mm, y, ln)
                y -= 3.6 * mm
    c.showPage()


def overlay_review(original_pdf: bytes, page_issues: dict, accent="#c62828") -> bytes:
    """Keep the engineer's own sheets: stamp numbered revision clouds onto the original PDF pages.
    page_issues: {page_no (1-based): [issue dicts with 'paper' = [x_mm, y_mm]]}."""
    from pypdf import PdfReader, PdfWriter
    rd = PdfReader(io.BytesIO(original_pdf))
    wr = PdfWriter()
    for i, page in enumerate(rd.pages, 1):
        its = [it for it in page_issues.get(i, []) if it.get("paper") and it["severity"] in ("error", "warning")]
        if its:
            box = page.mediabox
            w, h = float(box.width), float(box.height)
            buf = io.BytesIO()
            c = canvas.Canvas(buf, pagesize=(w, h))
            for it in its:
                x = it["paper"][0] * mm + float(box.left)
                y = it["paper"][1] * mm + float(box.bottom)
                _cloud(c, x, y, it.get("label", it["n"]), it["severity"])
            c.setFont(BOLD, 7); c.setFillColor(HexColor(accent))
            c.drawString(20, h - 14, f"DETAILR REVIEW – {len(its)} comment(s) on this sheet, see review sheet")
            c.save()
            page.merge_page(PdfReader(io.BytesIO(buf.getvalue())).pages[0])
        wr.add_page(page)
    out = io.BytesIO()
    wr.write(out)
    return out.getvalue()
