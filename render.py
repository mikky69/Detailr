"""Draws starter bars with true bend radii (the fix for Prota's sharp corners)."""
from reportlab.lib.colors import black, HexColor

K = 0.5523  # bezier constant for a quarter circle


def draw_starter(c, bar, x, y, scale):
    """x,y = bottom-left of the foot. Bar rises vertically, bends 90 deg at the base into the foot."""
    s = 1 / scale  # mm -> pt-ish (1mm = 2.8346pt)
    mm = 2.8346
    r = bar.centre_radius * s * mm
    v, f = bar.vertical * s * mm, bar.foot * s * mm
    w = bar.dia * s * mm
    # path: top of vertical -> down -> arc -> foot end (foot runs to the right)
    p = c.beginPath()
    p.moveTo(x, y + v)
    p.lineTo(x, y + r)
    p.curveTo(x, y + r - K * r, x + r - K * r, y, x + r, y)
    p.lineTo(x + f, y)
    c.setStrokeColor(HexColor("#1b3a6b"))
    c.setLineWidth(max(w, 0.6))
    c.setLineCap(0)
    c.drawPath(p, stroke=1, fill=0)
    # label
    c.setFillColor(black)
    c.setFont("Helvetica", 7)
    c.drawString(x + 6, y + v / 2, f"{bar.mark}  L={bar.length:.0f}")
    c.setFont("Helvetica", 6)
    c.drawString(x + 6, y + v / 2 - 8, f"R={bar.inner_radius:.0f} (BS 8666)")
