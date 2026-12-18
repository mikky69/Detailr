"""Turn other drawing formats into DXF so every Detailr module can use them.

* **PDF (vector)** – read with pdfminer.six (MIT). Lines, polylines, rectangles,
  curves and text are rebuilt in a DXF at true size using the drawing scale
  (auto-detected from "1:50"-style text, or given). Layers are created from
  stroke colour + line weight, with role hints in the names
  (PDF-WALL… heaviest, PDF-REINF… red, PDF-DIM… hairlines).
  Scanned (raster-only) PDFs are rejected with a clear message.
* **DWG** – converted in the browser with LibreDWG (WebAssembly), see
  app/static/js/common.js. ``sniff`` lets the server recognise a DWG that
  reached it unconverted.
"""
from __future__ import annotations

import io
import math
import re
from collections import Counter

PT_MM = 25.4 / 72.0
COMMON_SCALES = (1, 2, 5, 10, 20, 25, 50, 75, 100, 125, 200, 250, 500, 1000, 1250, 2500)


def sniff(data: bytes) -> str:
    head = data[:16]
    if head.startswith(b"%PDF"):
        return "pdf"
    if re.match(rb"^AC1\d{3}", head) or head.startswith(b"AC2"):
        return "dwg"
    return "dxf"


def _hex(color) -> str:
    try:
        if color is None:
            return "000000"
        if isinstance(color, (int, float)):
            v = int(max(0, min(1, float(color))) * 255)
            return f"{v:02x}" * 3
        c = list(color)
        if len(c) == 1:
            v = int(max(0, min(1, float(c[0]))) * 255)
            return f"{v:02x}" * 3
        if len(c) == 3:
            return "".join(f"{int(max(0, min(1, float(x))) * 255):02x}" for x in c)
        if len(c) == 4:  # CMYK
            C, M, Y, K = (float(x) for x in c)
            return "".join(f"{int(255 * (1 - min(1, v + K))):02x}" for v in (C, M, Y))
    except Exception:
        pass
    return "000000"


def _is_red(h):
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return r > 150 and g < 110 and b < 110


def _aci_from_hex(h):
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    if max(r, g, b) < 60:
        return 7
    if _is_red(h):
        return 1
    if g > 150 and r < 120 and b < 120:
        return 3
    if b > 150 and r < 120:
        return 5
    if r > 150 and g > 150 and b < 100:
        return 2
    if abs(r - g) < 20 and abs(g - b) < 20:
        return 8
    return 7


def detect_scale(texts: list[str]) -> int | None:
    hits = Counter()
    for t in texts:
        for m in re.finditer(r"(?<![\d:])1\s*:\s*(\d{1,5})(?![\d.]|\s*:)", t):
            v = int(m.group(1))
            if v in COMMON_SCALES and v > 1:
                hits[v] += 1
    return hits.most_common(1)[0][0] if hits else None


def pdf_info(data: bytes) -> dict:
    from pdfminer.pdfpage import PDFPage
    n = sum(1 for _ in PDFPage.get_pages(io.BytesIO(data)))
    return {"pages": n}


def _flatten(path):
    """PDF path operators → polylines, tracing Bézier curves properly. (Using only the curve end
    points turned every circle – grid bubbles, bar dots – into a four-point diamond.)"""
    if not path:
        return []
    subs, cur, start, closed = [], [], None, False

    def flush():
        nonlocal cur, closed
        if len(cur) >= 2:
            subs.append((cur, closed))
        cur, closed = [], False

    for seg in path:
        op, pts = seg[0], list(seg[1:])
        if op == "m":
            flush(); cur = [pts[0]]; start = pts[0]
        elif op == "l":
            if not cur:
                cur = [pts[0]]
            else:
                cur.append(pts[0])
        elif op in ("c", "v", "y"):
            p0 = cur[-1] if cur else pts[-1]
            if op == "c":
                c1, c2, p3 = pts[0], pts[1], pts[2]
            elif op == "v":
                c1, c2, p3 = p0, pts[0], pts[1]
            else:
                c1, c2, p3 = pts[0], pts[1], pts[1]
            L = math.dist(p0, c1) + math.dist(c1, c2) + math.dist(c2, p3)
            n = max(4, min(24, int(L / 1.2) + 4))
            if not cur:
                cur = [p0]
            for k in range(1, n + 1):
                t = k / n; u = 1 - t
                cur.append((u ** 3 * p0[0] + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t ** 3 * p3[0],
                            u ** 3 * p0[1] + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t ** 3 * p3[1]))
        elif op == "h":
            if cur and start is not None and math.dist(cur[-1], start) > 1e-6:
                cur.append(start)
            closed = True
            flush()
        elif op == "re" and len(pts) >= 1:
            flush()
            if len(pts) == 2:
                (x, y), (w, h) = pts
            else:
                x, y, w, h = pts[0][0], pts[0][1], 0, 0
            subs.append(([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], True))
    flush()
    return subs


def _walk_page(lay):
    """Collect (paths, texts, images) from one pdfminer LTPage. Coordinates in PDF points."""
    from pdfminer.layout import (LTChar, LTCurve, LTFigure, LTImage, LTLine, LTRect, LTTextContainer, LTTextLine)
    paths, texts, rotated = [], [], []
    images = 0

    def walk(obj):
        nonlocal images
        for o in obj:
            if isinstance(o, LTImage):
                images += 1
            elif isinstance(o, LTFigure):
                walk(o)
            elif isinstance(o, LTTextContainer):
                for line in (o if not isinstance(o, LTTextLine) else [o]):
                    if not isinstance(line, LTTextLine):
                        continue
                    chars = [c for c in line if isinstance(c, LTChar)]
                    if chars:
                        a0, b0 = chars[0].matrix[0], chars[0].matrix[1]
                        rot = math.degrees(math.atan2(b0, a0))
                    else:
                        rot = 0.0
                    if abs(rot) > 45:            # rotated text: pdfminer splits it – regroup ourselves
                        rotated.extend(chars)
                        continue
                    s = line.get_text().strip()
                    if not s:
                        continue
                    h = (sum(c.size for c in chars) / len(chars)) if chars else (line.y1 - line.y0)
                    col = _hex(getattr(chars[0].graphicstate, "ncolor", None)) if chars else "000000"
                    texts.append((line.x0, line.y0, h * 0.72, rot, s, col))
            elif isinstance(o, (LTLine, LTRect, LTCurve)):
                stroke = bool(getattr(o, "stroke", True))
                fill = bool(getattr(o, "fill", False))
                lw = float(getattr(o, "linewidth", 0) or 0)
                col = _hex(o.stroking_color if stroke else o.non_stroking_color)
                subs = _flatten(getattr(o, "original_path", None))
                if not subs:      # older pdfminer: only the end points are known
                    pts = list(getattr(o, "pts", []) or [])
                    if isinstance(o, LTRect) and len(pts) < 4:
                        pts = [(o.x0, o.y0), (o.x1, o.y0), (o.x1, o.y1), (o.x0, o.y1)]
                    subs = [(pts, isinstance(o, LTRect))]
                for pts, cl in subs:
                    if len(pts) < 2:
                        continue
                    closed = cl or isinstance(o, LTRect) or (len(pts) > 2 and math.dist(pts[0], pts[-1]) < 0.01)
                    paths.append((pts, lw, col, stroke, fill, closed))
            elif hasattr(o, "__iter__"):
                walk(o)

    walk(lay)
    # regroup rotated characters into strings (column by column, reading along the rotation)
    groups = {}
    cols = []   # [up, baseline, [chars]]
    for ch in sorted(rotated, key=lambda c: (c.matrix[1] > 0, c.x1 if c.matrix[1] > 0 else c.x0)):
        up = ch.matrix[1] > 0
        base = ch.x1 if up else ch.x0
        if cols and cols[-1][0] == up and abs(cols[-1][1] - base) < ch.size * 0.35:
            cols[-1][2].append(ch)
        else:
            cols.append([up, base, [ch]])
    for i, (up, base, chs) in enumerate(cols):
        groups[(up, i)] = chs
    for (up, _), chs in groups.items():
        chs.sort(key=lambda c: c.y0 if up else -c.y0)
        run = [chs[0]]
        def flush(run):
            txt = "".join(c.get_text() for c in run).strip()
            if txt:
                size = sum(c.size for c in run) / len(run)
                x = (run[0].x0 + run[0].x1) / 2 + (size * 0.36 if up else -size * 0.36)
                y = run[0].y0 if up else run[0].y1
                col = _hex(getattr(run[0].graphicstate, "ncolor", None))
                texts.append((x, y, size * 0.72, 90.0 if up else -90.0, txt, col))
        for c in chs[1:]:
            prev = run[-1]
            gap = (c.y0 - prev.y1) if up else (prev.y0 - c.y1)
            if gap > prev.size * 1.2:
                flush(run); run = [c]
            else:
                run.append(c)
        flush(run)
    return paths, texts, images


def _glyph_strokes(paths):
    """Indices of paths that are pieces of letters (text exported as lines, as ProtaStructure and some
    plot drivers do): tiny strokes packed together in rows. Real linework – walls, bars, dimension
    lines – is long or sparse, so it is left alone."""
    from collections import defaultdict
    lim = 3.6 / PT_MM          # a glyph stroke is under ~3.6 mm on paper
    cell = 2.5 / PT_MM
    small, grid = [], defaultdict(int)
    for i, (pts, lw, col, stroke, fill, closed) in enumerate(paths):
        xs = [q[0] for q in pts]; ys = [q[1] for q in pts]
        if max(xs) - min(xs) < lim and max(ys) - min(ys) < lim:
            c = (int((min(xs) + max(xs)) / 2 // cell), int((min(ys) + max(ys)) / 2 // cell))
            small.append((i, c)); grid[c] += 1
    out = set()
    for i, (cx, cy) in small:
        n = sum(grid.get((cx + dx, cy + dy), 0) for dx in (-1, 0, 1) for dy in (-1, 0, 1))
        row = grid.get((cx - 1, cy), 0) + grid.get((cx + 1, cy), 0) + grid.get((cx - 2, cy), 0) + grid.get((cx + 2, cy), 0)
        if n >= 8 and row >= 2:
            out.add(i)
    return out


def _build_dxf(paths, texts, sc):
    import ezdxf
    k = PT_MM * sc
    widths = sorted({round(p[1] * PT_MM, 2) for p in paths if p[3]})
    heavy = widths[-1] if len(widths) > 1 else None
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    made = {}

    def layer(name, color):
        if name not in made:
            doc.layers.add(name, color=color)
            made[name] = True
        return name

    glyph = _glyph_strokes(paths)
    for gi, (pts, lw, col, stroke, fill, closed) in enumerate(paths):
        wmm = round(lw * PT_MM, 2)
        if not stroke and fill:
            name = layer(f"PDF-HATCH-{col}", _aci_from_hex(col))
        elif _is_red(col):
            name = layer(f"PDF-REINF-{col}-{wmm:.2f}", 1)
        elif heavy is not None and wmm >= heavy and wmm >= 0.35:
            name = layer(f"PDF-WALL-{col}-{wmm:.2f}", _aci_from_hex(col))
        elif wmm <= 0.13:
            name = layer(f"PDF-THIN-{col}-{wmm:.2f}", _aci_from_hex(col))
        else:
            name = layer(f"PDF-LINE-{col}-{wmm:.2f}", _aci_from_hex(col))
        attrs = {"layer": name}
        if gi in glyph:      # letters drawn as lines: keep the layer, but plot them hairline-thin
            attrs["lineweight"] = 13
        msp.add_lwpolyline([(x * k, y * k) for x, y in pts], close=closed, dxfattribs=attrs)
    for x, y, h, rot, s, col in texts:
        msp.add_text(s, dxfattribs={"layer": layer("PDF-TEXT", 7), "height": max(h * k, 0.1),
                                    "insert": (x * k, y * k), "rotation": rot})
    buf = io.StringIO()
    doc.write(buf)
    return buf.getvalue().encode("utf-8")


def pdf_to_dxf(data: bytes, scale: float | None = None, page: int = 1) -> tuple[bytes, dict]:
    """Return (dxf_bytes, meta) for one page. ``page`` is 1-based."""
    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LAParams
    pages = list(extract_pages(io.BytesIO(data), page_numbers=[max(int(page) - 1, 0)],
                               laparams=LAParams(line_margin=0.3, char_margin=1.5, boxes_flow=None)))
    if not pages:
        raise ValueError(f"The PDF has no page {page}.")
    lay = pages[0]
    paths, texts, images = _walk_page(lay)
    if not paths and not texts:
        if images:
            raise ValueError("This PDF page is a scanned image, not vector line work, so it can't be measured. "
                             "Export the PDF straight from CAD (Plot to PDF), or use the DWG/DXF.")
        raise ValueError("No drawing found on this PDF page.")
    auto = detect_scale([t[4] for t in texts])
    sc = float(scale) if scale else float(auto or 1)
    meta = {"source": "pdf", "page": int(page), "scale": sc, "scale_detected": auto, "paths": len(paths),
            "texts": len(texts), "page_size_mm": [round(lay.width * PT_MM), round(lay.height * PT_MM)]}
    try:
        meta.update(pdf_info(data))
    except Exception:
        pass
    return _build_dxf(paths, texts, sc), meta


def pdf_document(data: bytes, scales: dict | None = None, max_pages: int = 60, pages=None) -> list[dict]:
    """Read every page of a drawing set once (or only `pages`, 1-based). Returns per-page dicts with
    dxf bytes, text and stats."""
    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LAParams
    out = []
    scales = {int(k): v for k, v in (scales or {}).items() if v}
    wanted = sorted({int(p) for p in pages}) if pages else None
    it = extract_pages(io.BytesIO(data), page_numbers=[p - 1 for p in wanted] if wanted else None,
                       laparams=LAParams(line_margin=0.3, char_margin=1.5, boxes_flow=None))
    for k, lay in enumerate(it):
        i = (wanted[k] - 1) if wanted else k
        if k >= max_pages:
            break
        paths, texts, images = _walk_page(lay)
        auto = detect_scale([t[4] for t in texts])
        sc = float(scales.get(i + 1) or auto or 1)
        page = {"page": i + 1, "paths": len(paths), "texts": len(texts), "images": images, "scale": sc,
                "scale_detected": auto, "text": [t[4] for t in texts],
                "text_items": [(t[0], t[1], t[2], t[4]) for t in texts],
                "size_mm": [round(lay.width * PT_MM), round(lay.height * PT_MM)]}
        page["dxf"] = _build_dxf(paths, texts, sc) if (paths or texts) else None
        out.append(page)
    return out
