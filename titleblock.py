"""A3 landscape frame + compact title block with logo and firm details."""
from dataclasses import dataclass, field
from reportlab.lib.colors import black, HexColor
from reportlab.lib.units import mm


@dataclass
class TitleInfo:
    firm: str = "Your Engineering Firm"
    project: str = "Project name"
    client: str = ""
    drawing: str = "Drawing title"
    sheet_no: str = "S-01"
    scale: str = "1:20"
    date: str = ""
    drawn_by: str = ""
    checked_by: str = ""
    revision: str = "A"
    logo_path: str | None = None
    accent: str = "#1b3a6b"


def draw_frame(c, w, h, t: TitleInfo):
    m = 10 * mm
    c.setStrokeColor(black); c.setLineWidth(1.2)
    c.rect(m, m, w - 2 * m, h - 2 * m)
    # compact title block, bottom right strip
    bw, bh = 180 * mm, 28 * mm
    x0, y0 = w - m - bw, m
    c.setLineWidth(0.8); c.rect(x0, y0, bw, bh)
    c.setFillColor(HexColor(t.accent)); c.rect(x0, y0 + bh - 7 * mm, bw, 7 * mm, fill=1, stroke=0)
    c.setFillColor(HexColor("#ffffff")); c.setFont("Helvetica-Bold", 10)
    c.drawString(x0 + 3 * mm, y0 + bh - 5 * mm, t.firm.upper())
    if t.logo_path:
        c.drawImage(t.logo_path, x0 + 3 * mm, y0 + 2 * mm, width=22 * mm, height=14 * mm,
                    preserveAspectRatio=True, mask="auto")
    c.setFillColor(black); c.setFont("Helvetica-Bold", 9)
    c.drawString(x0 + 28 * mm, y0 + 14 * mm, t.project)
    c.setFont("Helvetica", 8)
    c.drawString(x0 + 28 * mm, y0 + 9 * mm, f"Client: {t.client}")
    c.drawString(x0 + 28 * mm, y0 + 4 * mm, t.drawing)
    c.line(x0 + 120 * mm, y0, x0 + 120 * mm, y0 + bh - 7 * mm)
    cells = [("Sheet", t.sheet_no), ("Scale", t.scale), ("Rev", t.revision), ("Date", t.date)]
    for i, (k, v) in enumerate(cells):
        cx = x0 + 122 * mm + (i % 2) * 29 * mm
        cy = y0 + 14 * mm - (i // 2) * 10 * mm
        c.setFont("Helvetica", 6); c.drawString(cx, cy + 4 * mm, k)
        c.setFont("Helvetica-Bold", 8); c.drawString(cx, cy, v)
