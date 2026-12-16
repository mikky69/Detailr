from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A3, landscape
from reportlab.lib.units import mm
from .render import draw_starter
from .titleblock import draw_frame, TitleInfo


def export_starter_sheet(path, bars, info: TitleInfo, scale=20):
    w, h = landscape(A3)
    c = canvas.Canvas(path, pagesize=(w, h))
    draw_frame(c, w, h, info)
    x = 40 * mm
    for b in bars:
        draw_starter(c, b, x, 80 * mm, scale)
        x += 45 * mm
    c.save()
