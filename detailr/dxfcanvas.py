"""A drop-in stand-in for reportlab's Canvas that writes DXF instead of PDF.

The sheet code (title block, re-laid-out views, bar schedule, review clouds) draws through a small set
of canvas calls. Giving it this object instead of a PDF canvas produces the same sheet as a DXF:
lines, polylines, circles, solid fills, text – on standard CAD layers, at true paper size (1 unit =
1 mm on the sheet). Several sheets are placed side by side in model space.

Layers follow a BS EN ISO 13567 / AIA-style naming: S-CONC (concrete outline), S-REBR (main bars),
S-DIMS, S-TEXT, S-GRID, S-ANNO-SECT (section marks), S-ANNO-TTLV (view titles), S-ANNO-SCHD (bar
schedule), S-ANNO-REVS (review clouds), S-SHEET-TTLB (frame and title block).
"""
from __future__ import annotations

import io
import math

import ezdxf
from ezdxf.enums import TextEntityAlignment
from reportlab.pdfbase.pdfmetrics import stringWidth as _sw

PT_MM = 25.4 / 72

LAYERS = {   # name: (ACI colour, lineweight 1/100 mm, linetype, description)
    "S-SHEET-TTLB": (7, 35, "Continuous", "Sheet frame and title block"),
    "S-CONC": (7, 50, "Continuous", "Concrete outline"),
    "S-REBR": (1, 50, "Continuous", "Reinforcement – main bars"),
    "S-REBR-LINK": (3, 35, "Continuous", "Reinforcement – links"),
    "S-DIMS": (2, 18, "Continuous", "Dimensions"),
    "S-TEXT": (7, 18, "Continuous", "Notes, call-ups, labels"),
    "S-GRID": (8, 18, "CENTER", "Grid lines and bubbles"),
    "S-HATCH": (8, 13, "Continuous", "Hatching"),
    "S-DETL": (7, 25, "Continuous", "Other detail linework"),
    "S-ANNO-SECT": (7, 50, "Continuous", "Section marks"),
    "S-ANNO-TTLV": (7, 35, "Continuous", "View titles and scales"),
    "S-ANNO-SCHD": (7, 18, "Continuous", "Bar bending schedule"),
    "S-ANNO-REVS": (1, 35, "Continuous", "Review clouds and comments"),
}
ROLE_LAYER = {"outline": "S-CONC", "rebar": "S-REBR", "dim": "S-DIMS", "text": "S-TEXT", "centre": "S-GRID",
              "hatch": "S-HATCH", "default": "S-DETL"}
_LW = [0, 5, 9, 13, 15, 18, 20, 25, 30, 35, 40, 50, 53, 60, 70, 80, 90, 100, 106, 120, 140, 158, 200, 211]


def set_layer(c, name):
    """Hint for the DXF canvas; harmless on a PDF canvas."""
    if hasattr(c, "set_layer"):
        c.set_layer(name)


def role_layer(c, role, layer_name=""):
    if not hasattr(c, "set_layer"):
        return
    if str(layer_name).startswith("_SECTION"):
        c.set_layer("S-ANNO-SECT")
    elif role == "rebar" and any(k in str(layer_name).upper() for k in ("LINK", "STIRRUP", "TIE")):
        c.set_layer("S-REBR-LINK")
    else:
        c.set_layer(ROLE_LAYER.get(role, "S-DETL"))


class _Path:
    def __init__(self):
        self.subs, self.cur = [], None

    def moveTo(self, x, y):
        self.cur = [(x, y)]; self.subs.append([self.cur, False])

    def lineTo(self, x, y):
        if self.cur is None:
            self.moveTo(x, y)
        else:
            self.cur.append((x, y))

    def curveTo(self, x1, y1, x2, y2, x3, y3):
        p0 = self.cur[-1] if self.cur else (x1, y1)
        for k in range(1, 13):
            t = k / 12; u = 1 - t
            self.lineTo(u ** 3 * p0[0] + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t ** 3 * x3,
                        u ** 3 * p0[1] + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t ** 3 * y3)

    def arc(self, x1, y1, x2, y2, startAng=0, extent=90):
        cx, cy, rx, ry = (x1 + x2) / 2, (y1 + y2) / 2, abs(x2 - x1) / 2, abs(y2 - y1) / 2
        n = max(4, int(abs(extent) / 10))
        for k in range(n + 1):
            a = math.radians(startAng + extent * k / n)
            self.lineTo(cx + rx * math.cos(a), cy + ry * math.sin(a))

    def rect(self, x, y, w, h):
        self.moveTo(x, y); self.lineTo(x + w, y); self.lineTo(x + w, y + h); self.lineTo(x, y + h); self.close()

    def close(self):
        if self.subs:
            self.subs[-1][1] = True
        self.cur = None


class DxfCanvas:
    def __init__(self, pagesize, gap_mm=40.0, title=""):
        self.W, self.H = pagesize                       # points
        self.doc = ezdxf.new("R2010", setup=True)
        self.doc.units = ezdxf.units.MM
        self.doc.header["$INSUNITS"] = 4
        self.doc.header["$MEASUREMENT"] = 1
        self.doc.header["$LWDISPLAY"] = 1
        self.doc.header["$LTSCALE"] = 1.0
        for name, (aci, lw, lt, desc) in LAYERS.items():
            lay = self.doc.layers.add(name, color=aci, linetype=lt if lt in self.doc.linetypes else "Continuous")
            lay.dxf.lineweight = lw
            try:
                lay.description = desc
            except Exception:
                pass
        if "DETAILR" not in self.doc.styles:
            self.doc.styles.add("DETAILR", font="arial.ttf")
            self.doc.styles.add("DETAILR-BOLD", font="arialbd.ttf")
        self.msp = self.doc.modelspace()
        self.page = 0
        self.gap = gap_mm
        self._reset()
        self.layer = "S-SHEET-TTLB"
        self.title = title

    # ------------------------------------------------------------ state
    def _reset(self):
        self.m = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]         # a b c d e f
        self.stroke = (0, 0, 0); self.fill = (0, 0, 0)
        self.lw = 0.5; self.font = ("DSans", 8.0); self.dash = False
        self.stack = []

    def set_layer(self, name):
        self.layer = name if name in LAYERS else "S-DETL"

    def saveState(self):
        self.stack.append((list(self.m), self.stroke, self.fill, self.lw, self.font, self.dash, self.layer))

    def restoreState(self):
        if self.stack:
            self.m, self.stroke, self.fill, self.lw, self.font, self.dash, self.layer = self.stack.pop()

    def translate(self, dx, dy):
        a, b, c, d, e, f = self.m
        self.m = [a, b, c, d, e + a * dx + c * dy, f + b * dx + d * dy]

    def rotate(self, deg):
        r = math.radians(deg); co, si = math.cos(r), math.sin(r)
        a, b, c, d, e, f = self.m
        self.m = [a * co + c * si, b * co + d * si, -a * si + c * co, -b * si + d * co, e, f]

    def _p(self, x, y):
        a, b, c, d, e, f = self.m
        X, Y = a * x + c * y + e, b * x + d * y + f
        return (X * PT_MM + self.page * (self.W * PT_MM + self.gap), Y * PT_MM)

    def _scale(self):
        a, b, c, d, *_ = self.m
        return math.sqrt(abs(a * d - b * c)) or 1.0

    def _angle(self):
        a, b, *_ = self.m
        return math.degrees(math.atan2(b, a))

    @staticmethod
    def _rgb(col):
        try:
            return (int(round(col.red * 255)), int(round(col.green * 255)), int(round(col.blue * 255)))
        except Exception:
            return (0, 0, 0)

    def setStrokeColor(self, col):
        self.stroke = self._rgb(col)

    def setFillColor(self, col):
        self.fill = self._rgb(col)

    def setLineWidth(self, w):
        self.lw = float(w)

    def setDash(self, *args, **kw):
        self.dash = bool(args and args[0])

    def setFont(self, name, size, leading=None):
        self.font = (name, float(size))

    def stringWidth(self, s, font=None, size=None):
        return _sw(s, font or self.font[0], size or self.font[1])

    def setLineJoin(self, *_):
        pass

    def setLineCap(self, *_):
        pass

    def setTitle(self, t):
        self.title = t

    def setAuthor(self, *_):
        pass

    def setSubject(self, *_):
        pass

    def clipPath(self, *a, **k):
        pass

    def drawImage(self, *a, **k):
        pass          # logos stay in the PDF; DXF keeps the title block text

    def _bylayer(self):
        # CAD convention: drawing linework takes its colour from the layer; only the title-block
        # band and review clouds keep fixed colours
        return self.layer not in ("S-SHEET-TTLB", "S-ANNO-REVS")

    def _attrs(self, fill=False):
        rgb = self.fill if fill else self.stroke
        at = {"layer": self.layer}
        if rgb not in ((0, 0, 0),) and not self._bylayer():
            at["true_color"] = ezdxf.colors.rgb2int(rgb)
        if not fill:
            mm = self.lw * self._scale() * PT_MM * 100
            at["lineweight"] = min(_LW, key=lambda v: abs(v - mm)) if mm > 0 else 13
            if self.dash:
                at["linetype"] = "DASHED"
        return at

    # ------------------------------------------------------------ drawing
    def line(self, x1, y1, x2, y2):
        self.msp.add_line(self._p(x1, y1), self._p(x2, y2), dxfattribs=self._attrs())

    def lines(self, segs):
        for s in segs:
            self.line(*s)

    def _poly(self, pts, closed, stroke=True, fill=False):
        P = [self._p(x, y) for x, y in pts]
        if fill and len(P) >= 3:
            h = self.msp.add_hatch(dxfattribs={"layer": self.layer})
            h.set_solid_fill(rgb=self.fill)
            h.paths.add_polyline_path(P, is_closed=True)
        if stroke and len(P) >= 2:
            self.msp.add_lwpolyline(P, close=closed, dxfattribs=self._attrs())

    def rect(self, x, y, w, h, stroke=1, fill=0):
        self._poly([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], True, bool(stroke), bool(fill))

    def roundRect(self, x, y, w, h, r, stroke=1, fill=0):
        self.rect(x, y, w, h, stroke, fill)

    def circle(self, x, y, r, stroke=1, fill=0):
        c = self._p(x, y); R = r * self._scale() * PT_MM
        if fill:
            h = self.msp.add_hatch(dxfattribs={"layer": self.layer})
            h.set_solid_fill(rgb=self.fill)
            h.paths.add_edge_path().add_arc(c, R, 0, 360)
        if stroke:
            self.msp.add_circle(c, R, dxfattribs=self._attrs())

    def beginPath(self):
        return _Path()

    def drawPath(self, path, stroke=1, fill=0, fillMode=None):
        for pts, closed in path.subs:
            self._poly(pts, closed, bool(stroke), bool(fill))

    def _text(self, x, y, s, align):
        if not s:
            return
        name, size = self.font
        bold = "Bold" in name or name.endswith("-Bold") or "BOLD" in name.upper()
        h = size * self._scale() * PT_MM * 0.72          # cap height
        at = {"layer": self.layer, "height": max(h, 0.5), "style": "DETAILR-BOLD" if bold else "DETAILR",
              "rotation": self._angle()}
        if self.fill not in ((0, 0, 0),) and (not self._bylayer() or min(self.fill) > 235):
            at["true_color"] = ezdxf.colors.rgb2int(self.fill)      # white text on filled bands keeps its colour
        t = self.msp.add_text(s, dxfattribs=at)
        t.set_placement(self._p(x, y), align={"left": TextEntityAlignment.LEFT, "center": TextEntityAlignment.CENTER,
                                               "right": TextEntityAlignment.RIGHT}[align])

    def drawString(self, x, y, s, *a, **k):
        self._text(x, y, s, "left")

    def drawCentredString(self, x, y, s, *a, **k):
        self._text(x, y, s, "center")

    def drawRightString(self, x, y, s, *a, **k):
        self._text(x, y, s, "right")

    def showPage(self):
        self.page += 1
        self._reset()
        self.layer = "S-SHEET-TTLB"

    def save(self):
        pass

    def getvalue(self) -> bytes:
        buf = io.StringIO()
        self.doc.write(buf)
        return buf.getvalue().encode("utf-8")
