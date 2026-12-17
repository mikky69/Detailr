"""Generate the sample DXF files used by the demo and the tests.

    python samples/make_samples.py
"""
import math
import os
import sys

import ezdxf

HERE = os.path.dirname(os.path.abspath(__file__))


def beam_detail(path):
    """RC beam elevation + section, Prota-style: sharp-cornered bars, bar marks, dims."""
    doc = ezdxf.new("R2010", setup=True)
    doc.header["$INSUNITS"] = 4
    for name, col in [("S-CONC", 7), ("S-REIN", 1), ("S-TEXT", 3), ("S-DIMS", 2), ("S-GRID", 8)]:
        doc.layers.add(name, color=col)
    m = doc.modelspace()
    L, H = 6000, 600
    # elevation outline + supports
    m.add_lwpolyline([(0, 0), (L, 0), (L, H), (0, H)], close=True, dxfattribs={"layer": "S-CONC"})
    for x in (0, L):
        m.add_lwpolyline([(x - 150, -900), (x + 150, -900), (x + 150, 0), (x - 150, 0)], close=True,
                         dxfattribs={"layer": "S-CONC"})
        m.add_line((x, -1200), (x, H + 600), dxfattribs={"layer": "S-GRID", "linetype": "CENTER"})
    c = 50
    # bottom bars with 90° end hooks (sharp corners – to be filleted)
    m.add_lwpolyline([(c, H - 250), (c, c), (L - c, c), (L - c, H - 250)], dxfattribs={"layer": "S-REIN", "const_width": 20})
    # top bars
    m.add_lwpolyline([(c, H - 300), (c, H - c), (L - c, H - c), (L - c, H - 300)], dxfattribs={"layer": "S-REIN", "const_width": 16})
    # links
    for i in range(0, 26):
        x = 150 + i * 228
        m.add_line((x, c - 10), (x, H - c + 10), dxfattribs={"layer": "S-REIN"})
    m.add_text("4Y20-01", dxfattribs={"layer": "S-TEXT", "height": 100, "insert": (2400, -250)})
    m.add_text("3Y16-02", dxfattribs={"layer": "S-TEXT", "height": 100, "insert": (2400, H + 120)})
    m.add_text("26Y10-03-225", dxfattribs={"layer": "S-TEXT", "height": 100, "insert": (3600, H + 120)})
    m.add_text("B1 ELEVATION", dxfattribs={"layer": "S-TEXT", "height": 180, "insert": (0, -1600)})
    d = m.add_linear_dim(base=(0, -600), p1=(0, 0), p2=(L, 0), dimstyle="Standard", dxfattribs={"layer": "S-DIMS"})
    d.render()
    # section A-A
    sx = L + 1500
    m.add_lwpolyline([(sx, 0), (sx + 300, 0), (sx + 300, H), (sx, H)], close=True, dxfattribs={"layer": "S-CONC"})
    m.add_lwpolyline([(sx + 40, 40), (sx + 260, 40), (sx + 260, H - 40), (sx + 40, H - 40)], close=True,
                     dxfattribs={"layer": "S-REIN"})
    for x in (sx + 60, sx + 120, sx + 180, sx + 240):
        m.add_circle((x, 60), 10, dxfattribs={"layer": "S-REIN"})
    for x in (sx + 60, sx + 150, sx + 240):
        m.add_circle((x, H - 58), 8, dxfattribs={"layer": "S-REIN"})
    m.add_text("SECTION A-A", dxfattribs={"layer": "S-TEXT", "height": 120, "insert": (sx - 100, -400)})
    doc.saveas(path)


def house_plan(path):
    """12 m × 10 m bungalow plan for BEME take-off."""
    doc = ezdxf.new("R2010", setup=True)
    doc.header["$INSUNITS"] = 4
    for name, col in [("A-WALL", 7), ("A-WALL-INT", 8), ("A-DOOR", 3), ("A-WIND", 4), ("A-AREA", 6),
                      ("A-TEXT", 2), ("S-COLS", 1)]:
        doc.layers.add(name, color=col)
    m = doc.modelspace()
    W, D, t, ti = 12000, 10000, 225, 150
    m.add_lwpolyline([(0, 0), (W, 0), (W, D), (0, D)], close=True, dxfattribs={"layer": "A-WALL"})
    m.add_lwpolyline([(t, t), (W - t, t), (W - t, D - t), (t, D - t)], close=True, dxfattribs={"layer": "A-WALL"})
    # internal walls (double lines)
    for x in (4500, 8000):
        m.add_line((x, t), (x, D - t), dxfattribs={"layer": "A-WALL-INT"})
        m.add_line((x + ti, t), (x + ti, D - t), dxfattribs={"layer": "A-WALL-INT"})
    for y in (5000,):
        m.add_line((t, y), (4500, y), dxfattribs={"layer": "A-WALL-INT"})
        m.add_line((t, y + ti), (4500, y + ti), dxfattribs={"layer": "A-WALL-INT"})
        m.add_line((8000 + ti, y), (W - t, y), dxfattribs={"layer": "A-WALL-INT"})
        m.add_line((8000 + ti, y + ti), (W - t, y + ti), dxfattribs={"layer": "A-WALL-INT"})
    # blocks
    door = doc.blocks.new("DOOR-900")
    door.add_line((0, 0), (900, 0)); door.add_arc((0, 0), 900, 0, 90); door.add_line((0, 0), (0, 900))
    ddoor = doc.blocks.new("DOOR-1200")
    ddoor.add_line((0, 0), (1200, 0)); ddoor.add_arc((0, 0), 1200, 0, 90)
    win = doc.blocks.new("WIN-1200")
    win.add_lwpolyline([(0, 0), (1200, 0), (1200, 225), (0, 225)], close=True); win.add_line((0, 112), (1200, 112))
    win2 = doc.blocks.new("WIN-600")
    win2.add_lwpolyline([(0, 0), (600, 0), (600, 225), (0, 225)], close=True)
    m.add_blockref("DOOR-1200", (5600, 0), dxfattribs={"layer": "A-DOOR"})
    for p in [(2000, 5000), (9500, 5000), (4500, 7000), (8000, 2000), (8000, 7500)]:
        m.add_blockref("DOOR-900", p, dxfattribs={"layer": "A-DOOR"})
    for p in [(1500, 0), (9500, 0), (1500, D - t), (5600, D - t), (9500, D - t)]:
        m.add_blockref("WIN-1200", p, dxfattribs={"layer": "A-WIND"})
    for p in [(0, 2500), (W - t, 7500), (W - t, 2500)]:
        m.add_blockref("WIN-1200", p, dxfattribs={"layer": "A-WIND", "rotation": 90})
    m.add_blockref("WIN-600", (0, 7500), dxfattribs={"layer": "A-WIND", "rotation": 90})
    rooms = [("BEDROOM 1", (t, t, 4500, 5000)), ("BEDROOM 2", (t, 5150, 4500, D - t)),
             ("LIVING / DINING", (4650, t, 8000, D - t)), ("KITCHEN", (8150, t, W - t, 5000)),
             ("MASTER BED", (8150, 5150, W - t, D - t))]
    for name, (x1, y1, x2, y2) in rooms:
        m.add_lwpolyline([(x1, y1), (x2, y1), (x2, y2), (x1, y2)], close=True, dxfattribs={"layer": "A-AREA"})
        m.add_text(name, dxfattribs={"layer": "A-TEXT", "height": 200, "insert": ((x1 + x2) / 2 - 600, (y1 + y2) / 2)})
    for x in (0, 4500, 8000, W - t):
        for y in (0, D - t):
            m.add_lwpolyline([(x, y), (x + 225, y), (x + 225, y + 225), (x, y + 225)], close=True,
                             dxfattribs={"layer": "S-COLS"})
    m.add_text("GROUND FLOOR PLAN", dxfattribs={"layer": "A-TEXT", "height": 350, "insert": (0, -1200)})
    doc.saveas(path)


def frame_lines(path):
    """Two-bay, two-storey 3D frame as lines (metres), CAD convention: Z is vertical."""
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    doc.layers.add("COLUMNS", color=1); doc.layers.add("BEAMS", color=5); doc.layers.add("TRUSS", color=3)
    m = doc.modelspace()
    xs, zs, ys = (0, 6, 12), (0, 5), (0, 3.5, 7)
    for x in xs:
        for z in zs:
            for y0, y1 in zip(ys, ys[1:]):
                m.add_line((x, z, y0), (x, z, y1), dxfattribs={"layer": "COLUMNS"})
    for y in ys[1:]:
        for z in zs:
            for x0, x1 in zip(xs, xs[1:]):
                m.add_line((x0, z, y), (x1, z, y), dxfattribs={"layer": "BEAMS"})
        for x in xs:
            m.add_line((x, 0, y), (x, 5, y), dxfattribs={"layer": "BEAMS"})
    doc.saveas(path)


if __name__ == "__main__" and "--set" not in sys.argv and "--prota" not in sys.argv:
    out = sys.argv[1] if len(sys.argv) > 1 else HERE
    beam_detail(os.path.join(out, "beam_detail.dxf"))
    house_plan(os.path.join(out, "house_plan.dxf"))
    frame_lines(os.path.join(out, "frame_3d.dxf"))
    print("samples written to", out)


# ----------------------------------------------------------------------------- drawing set (multi-page PDF)
def _footing_detail(path):
    doc = ezdxf.new("R2010"); doc.header["$INSUNITS"] = 4
    for n, c in [("S-CONC", 7), ("S-REIN", 1), ("S-TEXT", 3)]:
        doc.layers.add(n, color=c)
    m = doc.modelspace()
    # plan of pad 1200x1200 + section
    m.add_lwpolyline([(0, 0), (1200, 0), (1200, 1200), (0, 1200)], close=True, dxfattribs={"layer": "S-CONC"})
    m.add_lwpolyline([(485, 485), (715, 485), (715, 715), (485, 715)], close=True, dxfattribs={"layer": "S-CONC"})
    for i in range(9):
        x = 75 + i * 131
        m.add_line((x, 60), (x, 1140), dxfattribs={"layer": "S-REIN"})
        m.add_line((60, x), (1140, x), dxfattribs={"layer": "S-REIN"})
    m.add_text("9Y12-05-150 B.W.", dxfattribs={"layer": "S-TEXT", "height": 60, "insert": (0, -150)})
    m.add_text("PAD FOOTING F1 1200 x 1200 x 450 (8 NO.)", dxfattribs={"layer": "S-TEXT", "height": 80, "insert": (0, -350)})
    sx = 1800
    m.add_lwpolyline([(sx, 0), (sx + 1200, 0), (sx + 1200, 450), (sx, 450)], close=True, dxfattribs={"layer": "S-CONC"})
    m.add_lwpolyline([(sx + 485, 450), (sx + 715, 450), (sx + 715, 1400), (sx + 485, 1400)], close=True, dxfattribs={"layer": "S-CONC"})
    m.add_lwpolyline([(sx + 60, 300), (sx + 60, 60), (sx + 1140, 60), (sx + 1140, 300)], dxfattribs={"layer": "S-REIN", "const_width": 12})
    m.add_lwpolyline([(sx + 540, 1400), (sx + 540, 80), (sx + 300, 80)], dxfattribs={"layer": "S-REIN", "const_width": 16})
    m.add_text("4Y16-06 STARTERS", dxfattribs={"layer": "S-TEXT", "height": 60, "insert": (sx + 760, 900)})
    m.add_text("COVER 30", dxfattribs={"layer": "S-TEXT", "height": 50, "insert": (sx + 760, 120)})
    doc.saveas(path)


def _column_detail(path):
    doc = ezdxf.new("R2010"); doc.header["$INSUNITS"] = 4
    for n, c in [("S-CONC", 7), ("S-REIN", 1), ("S-TEXT", 3)]:
        doc.layers.add(n, color=c)
    m = doc.modelspace()
    m.add_lwpolyline([(0, 0), (230, 0), (230, 3000), (0, 3000)], close=True, dxfattribs={"layer": "S-CONC"})
    m.add_lwpolyline([(45, 0), (45, 3000)], dxfattribs={"layer": "S-REIN", "const_width": 16})
    m.add_lwpolyline([(185, 0), (185, 3000)], dxfattribs={"layer": "S-REIN", "const_width": 16})
    for i in range(15):
        m.add_line((35, 100 + i * 200), (195, 100 + i * 200), dxfattribs={"layer": "S-REIN"})
    m.add_text("4Y16-06", dxfattribs={"layer": "S-TEXT", "height": 60, "insert": (300, 2000)})
    m.add_text("15Y8-07-350", dxfattribs={"layer": "S-TEXT", "height": 60, "insert": (300, 1500)})
    m.add_text("COLUMN C1 230 x 230 (8 NO.)", dxfattribs={"layer": "S-TEXT", "height": 80, "insert": (0, -300)})
    sx = 900
    m.add_lwpolyline([(sx, 0), (sx + 230, 0), (sx + 230, 230), (sx, 230)], close=True, dxfattribs={"layer": "S-CONC"})
    m.add_lwpolyline([(sx + 35, 35), (sx + 195, 35), (sx + 195, 195), (sx + 35, 195)], close=True, dxfattribs={"layer": "S-REIN"})
    for x, y in [(45, 45), (185, 45), (45, 185), (185, 185)]:
        m.add_circle((sx + x, y), 8, dxfattribs={"layer": "S-REIN"})
    m.add_text("SECTION", dxfattribs={"layer": "S-TEXT", "height": 60, "insert": (sx, -150)})
    doc.saveas(path)


def drawing_set(path):
    """Cover + notes + plan + foundation + column + beam details + BBS → one PDF (for BEME / detailing tests)."""
    import io as _io, tempfile
    sys.path.insert(0, os.path.dirname(HERE))
    from pypdf import PdfWriter, PdfReader
    from reportlab.pdfgen import canvas as _c
    from reportlab.lib.units import mm
    from detailr import dxf_engine, sheet
    from detailr.titleblock import TitleInfo
    tmp = tempfile.mkdtemp()
    w = PdfWriter()
    # cover
    b = _io.BytesIO(); c = _c.Canvas(b, pagesize=(594 * mm, 420 * mm))
    c.setLineWidth(2); c.rect(20 * mm, 10 * mm, 564 * mm, 400 * mm)
    c.setFont("Helvetica-Bold", 40); c.drawCentredString(297 * mm, 300 * mm, "PROPOSED BUNGALOW")
    c.setFont("Helvetica", 20); c.drawCentredString(297 * mm, 270 * mm, "ARCHITECTURAL AND STRUCTURAL DRAWINGS")
    c.setFont("Helvetica-Bold", 14); c.drawString(200 * mm, 200 * mm, "DRAWING LIST")
    for i, t in enumerate(["A-01 GROUND FLOOR PLAN", "S-01 FOUNDATION DETAILS", "S-02 COLUMN DETAILS", "S-03 BEAM DETAILS", "S-04 BAR BENDING SCHEDULE"]):
        c.setFont("Helvetica", 12); c.drawString(200 * mm, (185 - i * 10) * mm, t)
    c.drawString(200 * mm, 80 * mm, "CLIENT: VITA NOVA GROUP")
    c.showPage(); c.save(); w.append(PdfReader(_io.BytesIO(b.getvalue())))
    # notes
    b = _io.BytesIO(); c = _c.Canvas(b, pagesize=(594 * mm, 420 * mm))
    c.rect(20 * mm, 10 * mm, 564 * mm, 400 * mm); c.setFont("Helvetica-Bold", 16); c.drawString(40 * mm, 380 * mm, "GENERAL NOTES")
    c.setFont("Helvetica", 11)
    notes = ["All dimensions in millimetres unless otherwise stated.", "Concrete grade C25 (1:2:4) for all structural members.",
             "Reinforcement: high yield Y bars fy = 460 N/mm2, mild steel R bars fy = 250 N/mm2.",
             "Cover to reinforcement: foundations 50 mm, columns and beams 25 mm, slabs 20 mm.",
             "Laps shall be 40 x bar diameter unless otherwise noted.", "Do not scale drawings.",
             "Blockwork: 225 mm external, 150 mm internal sandcrete blocks.", "Contractor to verify all dimensions on site."] * 3
    for i, t in enumerate(notes):
        c.drawString(40 * mm, (365 - i * 7) * mm, f"{i+1}. {t}")
    c.showPage(); c.save(); w.append(PdfReader(_io.BytesIO(b.getvalue())))
    # drawings
    _footing_detail(os.path.join(tmp, "f.dxf")); _column_detail(os.path.join(tmp, "c.dxf"))
    items = [("house_plan.dxf", "GROUND FLOOR PLAN", "A-01", False),
             (os.path.join(tmp, "f.dxf"), "FOUNDATION DETAILS", "S-01", False),
             (os.path.join(tmp, "c.dxf"), "COLUMN DETAILS", "S-02", False),
             ("beam_detail.dxf", "BEAM B1 DETAILS (2 NO.)", "S-03", True)]
    for src, title, no, bbs in items:
        p = src if os.path.isabs(src) else os.path.join(HERE, src)
        data = dxf_engine.read_summary(p)
        pdf = sheet.compose_pdf(data, TitleInfo(project="PROPOSED BUNGALOW", drawing=title, sheet_no=no, standard="BS"),
                                sheet="A2", include_bbs=bbs, bbs_rows=data["bbs"] if bbs else None, issues=[], fillet_bars=False, mono=False)
        w.append(PdfReader(_io.BytesIO(pdf)))
    with open(path, "wb") as f:
        w.write(f)


if __name__ == "__main__" and "--set" in sys.argv:
    drawing_set(os.path.join(HERE, "drawing_set.pdf"))
    print("drawing_set.pdf written")


# ------------------------------------------------------------------ Prota-style export
def prota_style(path):
    """Mimics a ProtaStructure DWG export: one model space at 1:1 mm, sections drawn ENLARGED
    (x2.5) beside the elevation, small text, a sheet frame + title block, notes and a schedule."""
    doc = ezdxf.new("R2010", setup=True)
    doc.header["$INSUNITS"] = 4
    for n, col in (("BEAM", 7), ("REBAR", 1), ("STIRRUP", 3), ("DIMENSION", 2), ("TEXT", 7), ("AXIS", 8), ("FRAME", 7)):
        doc.layers.add(n, color=col)
    m = doc.modelspace()
    dim_style = doc.dimstyles.new("PROTA")
    dim_style.dxf.dimtxt = 60; dim_style.dxf.dimasz = 40; dim_style.dxf.dimexe = 30; dim_style.dxf.dimexo = 30
    dim_style.dxf.dimgap = 15; dim_style.dxf.dimdec = 0

    def L(a, b, layer): m.add_line(a, b, dxfattribs={"layer": layer})
    def T(s, p, h=60, layer="TEXT", rot=0): m.add_text(s, dxfattribs={"layer": layer, "height": h, "insert": p, "rotation": rot})
    def D(p1, p2, base, angle=0, k=1.0, text=None):
        if k != 1.0:   # enlarged view: show the real size, like Prota
            text = str(round(math.hypot(p2[0] - p1[0], p2[1] - p1[1]) / k))
        d = m.add_linear_dim(base=base, p1=p1, p2=p2, angle=angle, dimstyle="PROTA",
                             text=text or "<>", dxfattribs={"layer": "DIMENSION"})
        d.render()

    # frame: A1 sheet at 1:50 → 42050 x 29700
    W, H = 42050, 29700
    m.add_lwpolyline([(0, 0), (W, 0), (W, H), (0, H)], close=True, dxfattribs={"layer": "FRAME"})
    m.add_lwpolyline([(1000, 500), (W - 500, 500), (W - 500, H - 500), (1000, H - 500)], close=True, dxfattribs={"layer": "FRAME"})
    tb = (W - 9500, 500)
    m.add_lwpolyline([tb, (W - 500, 500), (W - 500, 4500), (W - 9500, 4500)], close=True, dxfattribs={"layer": "FRAME"})
    for y in (1500, 2500, 3500):
        L((W - 9500, y), (W - 500, y), "FRAME")
    for s, y in (("PROJECT: TERRACE DUPLEX", 3800), ("DRAWING: GROUND FLOOR BEAMS", 2800), ("DRAWN BY: ----  CHECKED BY: ----", 1800), ("SCALE 1:50   DATE: 12/2026", 800)):
        T(s, (W - 9300, y), 150)

    # ---- beam elevation B1 (2 spans), true size, origin (3000, 18000)
    x0, y0 = 3000, 18000
    cols = [0, 4230, 7960]
    hb = 450
    L((x0 - 115, y0), (x0 + 7960 + 115, y0), "BEAM"); L((x0 - 115, y0 + hb), (x0 + 7960 + 115, y0 + hb), "BEAM")
    for cx in cols:
        for dx in (-115, 115):
            L((x0 + cx + dx, y0 - 600), (x0 + cx + dx, y0 + hb + 400), "BEAM")
        L((x0 + cx, y0 - 900), (x0 + cx, y0 + hb + 900), "AXIS")
    for i, cx in enumerate(cols):
        m.add_circle((x0 + cx, y0 + hb + 1150), 220, dxfattribs={"layer": "AXIS"})
        T("ABC"[i], (x0 + cx - 50, y0 + hb + 1110), 120, "AXIS")
    c = 40
    m.add_lwpolyline([(x0 - 60, y0 + hb - c - 300), (x0 - 60, y0 + hb - c), (x0 + 7960 + 60, y0 + hb - c), (x0 + 7960 + 60, y0 + hb - c - 300)], dxfattribs={"layer": "REBAR"})
    m.add_lwpolyline([(x0 - 60, y0 + c + 300), (x0 - 60, y0 + c), (x0 + 7960 + 60, y0 + c), (x0 + 7960 + 60, y0 + c + 300)], dxfattribs={"layer": "REBAR"})
    for xs in range(150, 7900, 200):
        if any(abs(xs - cx) < 140 for cx in cols):
            continue
        L((x0 + xs, y0 + c), (x0 + xs, y0 + hb - c), "STIRRUP")
    D((x0 + cols[0], y0), (x0 + cols[1], y0), (x0, y0 - 700))
    D((x0 + cols[1], y0), (x0 + cols[2], y0), (x0, y0 - 700))
    D((x0 + cols[0], y0), (x0 + cols[2], y0), (x0, y0 - 1100))
    D((x0 + 7960 + 115, y0), (x0 + 7960 + 115, y0 + hb), (x0 + 7960 + 500, y0), angle=90)
    T("2Y16(TT)", (x0 + 1500, y0 + hb + 120), 50); T("2Y16(BB)", (x0 + 1500, y0 - 180), 50)
    T("19x1Y10-200", (x0 + 1100, y0 + hb / 2 - 25), 50); T("17x1Y10-200", (x0 + 5300, y0 + hb / 2 - 25), 50)
    T("B1 (230x450)", (x0 + 3000, y0 - 1700), 100)

    # ---- sections drawn at 2.5x real size (as Prota does)
    k = 2.5
    def section(ox, oy, label, top, bot):
        bw, bh = 230 * k, 450 * k
        m.add_lwpolyline([(ox, oy), (ox + bw, oy), (ox + bw, oy + bh), (ox, oy + bh)], close=True, dxfattribs={"layer": "BEAM"})
        cc = 40 * k
        m.add_lwpolyline([(ox + cc, oy + cc), (ox + bw - cc, oy + cc), (ox + bw - cc, oy + bh - cc), (ox + cc, oy + bh - cc)], close=True, dxfattribs={"layer": "STIRRUP"})
        for xx in (ox + cc + 20 * k, ox + bw - cc - 20 * k):
            m.add_circle((xx, oy + bh - cc - 20 * k), 8 * k, dxfattribs={"layer": "REBAR"})
            m.add_circle((xx, oy + cc + 20 * k), 8 * k, dxfattribs={"layer": "REBAR"})
        D((ox, oy), (ox + bw, oy), (ox, oy - 250), k=k)
        D((ox + bw, oy), (ox + bw, oy + bh), (ox + bw + 250, oy), angle=90, k=k)
        T(top, (ox + bw + 450, oy + bh - 100), 50); T(bot, (ox + bw + 450, oy + 60), 50)
        T("Y10-200", (ox + bw + 450, oy + bh / 2), 50)
        T(label, (ox + 100, oy - 750), 100)
    section(13500, 18000, "SECTION 1-1", "2Y16(TT)", "2Y16(BB)")
    section(17500, 18000, "SECTION 2-2", "2Y16(TT)", "3Y16(BB)")

    # ---- column section CT-1 450x230 at 2.5x
    ox, oy = 22500, 18000
    bw, bh = 450 * k, 230 * k
    m.add_lwpolyline([(ox, oy), (ox + bw, oy), (ox + bw, oy + bh), (ox, oy + bh)], close=True, dxfattribs={"layer": "BEAM"})
    cc = 40 * k
    m.add_lwpolyline([(ox + cc, oy + cc), (ox + bw - cc, oy + cc), (ox + bw - cc, oy + bh - cc), (ox + cc, oy + bh - cc)], close=True, dxfattribs={"layer": "STIRRUP"})
    for xx in (ox + cc + 20 * k, ox + bw / 2, ox + bw - cc - 20 * k):
        for yy in (oy + cc + 20 * k, oy + bh - cc - 20 * k):
            m.add_circle((xx, yy), 8 * k, dxfattribs={"layer": "REBAR"})
    D((ox, oy), (ox + bw, oy), (ox, oy - 250), k=k)
    D((ox + bw, oy), (ox + bw, oy + bh), (ox + bw + 250, oy), angle=90, k=k)
    T("6Y16", (ox + bw + 450, oy + bh - 80), 50); T("Y10-150", (ox + bw + 450, oy + 40), 50)
    T("COLUMN CT-1", (ox + 100, oy - 750), 100)

    # ---- notes
    for i, s in enumerate(["NOTES:", "1. ALL DIMENSIONS ARE IN MILLIMETRES.", "2. CONCRETE GRADE C25/30.",
                           "3. COVER TO LINKS 25 mm.", "4. LAPS 40 x BAR DIAMETER."]):
        T(s, (3000, 9000 - i * 160), 80)

    # ---- small bar schedule table
    tx, ty = 14000, 9000
    rows = [("MEMBER", "BAR", "NO.", "LENGTH"), ("B1", "Y16", "4", "8390"), ("B1", "Y10", "36", "1270"), ("CT-1", "Y16", "6", "3600")]
    for r in range(len(rows) + 1):
        L((tx, ty - r * 300), (tx + 4800, ty - r * 300), "TEXT")
    for cx in (0, 1200, 2400, 3600, 4800):
        L((tx + cx, ty), (tx + cx, ty - len(rows) * 300), "TEXT")
    for r, row in enumerate(rows):
        for j, s in enumerate(row):
            T(s, (tx + j * 1200 + 100, ty - r * 300 - 200), 60)
    T("BAR SCHEDULE", (tx, ty + 250), 100)
    doc.saveas(path)


if __name__ == "__main__" and "--prota" in sys.argv:
    prota_style(os.path.join(HERE, "prota_style.dxf"))
