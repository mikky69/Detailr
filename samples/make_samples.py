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
    # bad marks for the validator
    m.add_text("Y50-08-150", dxfattribs={"layer": "S-TEXT", "height": 80, "insert": (sx, -700)})
    m.add_text("Y10-03-200", dxfattribs={"layer": "S-TEXT", "height": 80, "insert": (sx, -850)})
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


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else HERE
    beam_detail(os.path.join(out, "beam_detail.dxf"))
    house_plan(os.path.join(out, "house_plan.dxf"))
    frame_lines(os.path.join(out, "frame_3d.dxf"))
    print("samples written to", out)
