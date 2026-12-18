from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from fastapi.testclient import TestClient
from app.main import app

c = TestClient(app)


def test_meta():
    r = c.get("/api/meta"); assert r.status_code == 200
    assert "UB" in r.json()["steel"]


def test_dxf_flow():
    r = c.post("/api/dxf/preview", json={"file_id": "sample:beam_detail.dxf", "code": "BS"})
    assert r.status_code == 200, r.text
    d = r.json(); assert d["filleted"] >= 2 and d["bbs"]
    r = c.post("/api/dxf/export", json={"file_id": "sample:beam_detail.dxf", "code": "EC", "title": {"project": "X"},
                                         "options": {"sheet": "A2"}, "bbs": d["bbs"]})
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    assert c.post("/api/bbs/xlsx", json=d["bbs"]).status_code == 200


def test_analysis_flow():
    for t in ("portal", "truss", "frame2d", "beam", "frame3d"):
        m = c.post("/api/analysis/template", json={"template": t, "code": "EC"}).json()
        r = c.post("/api/analysis/run", json=m); assert r.status_code == 200, r.text
    m = c.post("/api/analysis/import-sample", json={"name": "frame_3d.dxf"}).json()
    assert m["dim"] == 3 and len(m["members"]) == 26
    r = c.post("/api/analysis/report", json={"model": c.post("/api/analysis/template", json={"template": "portal"}).json(), "info": {}})
    assert r.content[:4] == b"%PDF"


def test_design_all():
    from app.main import DESIGN
    for el in DESIGN:
        if el == "steel-optimise":
            continue
        r = c.post(f"/api/design/{el}", json={} if el == "foundation-advisor" else {"code": "EC"})
        assert r.status_code == 200, (el, r.text)
        r = c.post(f"/api/design/{el}", json={} if el == "foundation-advisor" else {"code": "BS"})
        assert r.status_code == 200, (el, r.text)
    r = c.post("/api/design/steel-optimise", json={"code": "BS", "family": "UB", "L": 6, "My": 200, "Vy": 80})
    assert r.json()["section"]


def test_beme():
    r = c.post("/api/beme/takeoff", json={"file_id": "sample:house_plan.dxf"}); assert r.status_code == 200
    q = r.json()["quantities"]; assert abs(q["gross_floor_area_m2"] - 120) < 0.5
    b = c.post("/api/beme/build", json={"quantities": q, "params": {"storeys": 2}}).json()
    assert b["summary"]["total"] > 0 and any(x["no"] == 4 for x in b["bills"])
    assert c.post("/api/beme/pdf", json={"quantities": q}).content[:4] == b"%PDF"
    assert c.post("/api/beme/xlsx", json={"quantities": q}).status_code == 200
    m = c.post("/api/beme/manual", json={"length": 15, "width": 9}).json()["quantities"]
    assert c.post("/api/beme/build", json={"quantities": m}).status_code == 200


def test_stateless_payload():
    """Vercel mode: the browser sends the DXF gzip+base64 with each request."""
    import base64, gzip
    raw = open(os.path.join(os.path.dirname(os.path.dirname(__file__)), "samples", "house_plan.dxf"), "rb").read()
    gz = base64.b64encode(gzip.compress(raw)).decode()
    assert len(gz) < len(raw) / 3
    r = c.post("/api/beme/takeoff", json={"file_gz": gz}); assert r.status_code == 200, r.text
    r = c.post("/api/dxf/preview", json={"file_gz": gz, "code": "EC"}); assert r.status_code == 200
    r = c.post("/api/dxf/export", json={"file_gz": gz, "options": {"sheet": "A3"}}); assert r.content[:4] == b"%PDF"
    raw3 = open(os.path.join(os.path.dirname(os.path.dirname(__file__)), "samples", "frame_3d.dxf"), "rb").read()
    m = c.post("/api/analysis/import-dxf", json={"file_gz": base64.b64encode(gzip.compress(raw3)).decode()}).json()
    assert m["dim"] == 3


def test_pdf_intake():
    import base64
    root = os.path.dirname(os.path.dirname(__file__))
    pdf = open(os.path.join(root, "samples", "house_plan.pdf"), "rb").read()
    gz = base64.b64encode(pdf).decode()
    r = c.post("/api/beme/takeoff", json={"file_gz": gz}); assert r.status_code == 200, r.text
    q = r.json()["quantities"]
    assert q["source"]["scale_detected"] == 50 and abs(q["gross_floor_area_m2"] - 120) < 2
    r = c.post("/api/dxf/preview", json={"file_gz": gz, "pdf_scale": 100}); assert r.json()["source"]["scale"] == 100
    r = c.post("/api/dxf/export", json={"file_gz": gz}); assert r.content[:4] == b"%PDF"
    r = c.post("/api/analysis/import-dxf", json={"file_gz": gz}); assert r.status_code == 200


def test_dwg_needs_browser():
    import base64
    r = c.post("/api/dxf/preview", json={"file_gz": base64.b64encode(b"AC1015\x00\x00binary").decode()})
    assert r.status_code == 415


def test_drawing_set_beme():
    """Multi-page set: cover/notes skipped, plan measured once, bars collected without double counting."""
    r = c.post("/api/beme/document", json={"file_id": "sample:drawing_set.pdf"}); assert r.status_code == 200, r.text
    d = r.json()
    kinds = {p["page"]: p["kind"] for p in d["pages"]}
    assert kinds[1] == "cover" and kinds[2] == "notes" and kinds[3] == "arch_plan" and kinds[7] == "schedule"
    assert not d["pages"][0]["include"] and d["plan_page"] == 3
    assert abs(d["quantities"]["gross_floor_area_m2"] - 120) < 2
    assert d["merged"] and all(r["length"] for r in d["rebar"])
    assert d["footings"][0]["n"] == 8 and d["columns"][0]["tag"] == "C1"
    q = d["quantities"]; q["structural"] = {"rebar": d["rebar"], "footings": d["footings"], "columns": d["columns"]}
    b = c.post("/api/beme/build", json={"quantities": q}).json()
    assert b["structural_used"]["rebar_kg_measured"] > 400
    assert any("pad footing F1" in i["desc"] for bl in b["bills"] for i in bl["items"])


def test_bar_size_choice_and_cantilever():
    r = c.post("/api/design/rc-beam", json={"code": "BS", "b": 300, "h": 600, "M_sag": 200, "M_hog": 120, "V": 150,
                                            "bot_dia": "20", "top_dia": "16", "grade": "C16/20"}).json()
    assert r["outputs"]["detail"]["bottom"].endswith("Y20") and r["outputs"]["detail"]["top"].endswith("Y16")
    assert any("C16/20" in w for w in r["warnings"])
    r = c.post("/api/design/rc-beam", json={"code": "BS", "b": 230, "h": 450, "support": "cant", "span": 3,
                                            "gk": 12, "qk": 5, "M_sag": 0, "V": 0}).json()
    assert r["inputs"]["M_hog"] > 100 and "post_tensioning" in r["outputs"]


def test_review_and_all_pages():
    j = c.post("/api/dxf/preview", json={"file_id": "sample:beam_detail.dxf"}).json()
    sev = [i["severity"] for i in j["review"]["issues"]]
    assert sev.count("error") == 0, "clean sample must not report errors"
    assert {m["dia"] for m in j["marks"]} <= {10, 16, 20}
    layers = j["layers"]; hexes = [l["hex"] for l in layers.values() if "hex" in l]
    assert len(hexes) == len(set(hexes)), "every layer gets its own colour"
    # a drawing with deliberately bad marks
    import ezdxf, io, base64, gzip
    doc = ezdxf.readfile(str(ROOT / "samples" / "beam_detail.dxf"))
    doc.modelspace().add_text("Y50-08-150", dxfattribs={"layer": "S-TEXT", "height": 80, "insert": (7500, -700)})
    doc.modelspace().add_text("Y10-03-200", dxfattribs={"layer": "S-TEXT", "height": 80, "insert": (7500, -850)})
    buf = io.StringIO(); doc.write(buf)
    gz = base64.b64encode(gzip.compress(buf.getvalue().encode())).decode()
    j = c.post("/api/dxf/preview", json={"file_gz": gz}).json()
    assert [i["severity"] for i in j["review"]["issues"]].count("error") == 2
    j = c.post("/api/dxf/preview", json={"file_id": "sample:drawing_set.pdf", "pdf_page": 5}).json()
    assert any("link spacing" in i["title"] for i in j["review"]["issues"])
    r = c.post("/api/dxf/export", json={"file_id": "sample:drawing_set.pdf", "options": {"all_pages": True, "sheet": "A3"}})
    assert r.status_code == 200 and r.content[:4] == b"%PDF"


def test_relayout_prota_style_export():
    """Prota-style DWG/DXF: frame removed, enlarged sections recognised, standard scales chosen."""
    j = c.post("/api/dxf/preview", json={"file_id": "sample:prota_style.dxf"}).json()
    L = j["layout"]
    assert L["frames_removed"] >= 1 and L["harvested"].get("project") == "TERRACE DUPLEX"
    v = {x["title"]: x for x in L["views"]}
    assert v["SECTION 1-1"]["enlarged"] == 2.5 and v["SECTION 1-1"]["scale"] == "1:10"
    assert v["B1 (230x450)"]["kind"] == "elevation" and v["B1 (230x450)"]["enlarged"] is None
    assert not [i for i in j["review"]["issues"] if i["severity"] in ("error", "warning")]
    marks = [p["s"] for p in j["layout_prims"] if p.get("layer") == "_SECTION-MARK" and p["t"] == "text"]
    assert sorted(marks) == ["1", "1", "2", "2"], "each section is marked on the elevation"
    r = c.post("/api/dxf/export", json={"file_id": "sample:prota_style.dxf", "options": {"sheet": "auto"}})
    assert r.status_code == 200 and r.content[:4] == b"%PDF"


def test_logo_in_title_block():
    import base64, io
    from PIL import Image
    b = io.BytesIO(); Image.new("RGB", (60, 20), (200, 80, 20)).save(b, "PNG")
    logo = "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()
    r = c.post("/api/dxf/export", json={"file_id": "sample:beam_detail.dxf", "title": {"logo": logo}, "options": {"sheet": "A3"}})
    assert r.status_code == 200 and b"/Image" in r.content


def test_design_from_prompt():
    r = c.post("/api/design-prompt", json={"text": "230x450 cantilever beam, 3 m projection, 12 kN/m dead, 5 kN/m imposed, C20/25, Y16 top"}).json()
    p = r["form_params"]
    assert r["element"] == "rc-beam" and p["support"] == "cant" and p["span"] == 3 and p["qk"] == 5 and p["top_dia"] == "16"
    assert r["result"]["inputs"]["M_hog"] > 100
    r = c.post("/api/design-prompt", json={"text": "gk = 12 kN/m qk=6 kN/m beam 5m span 225x450"}).json()
    assert r["form_params"]["qk"] == 6
    r = c.post("/api/design-prompt", json={"text": "pad footing for a 300x300 column, 800 kN dead 300 kN imposed, bearing 150"}).json()
    assert r["element"] == "pad-footing" and r["form_params"]["Gk"] == 800 and r["result"]["status"]
    r = c.post("/api/design-prompt", json={"text": "steel beam 7.5 m span 18 kN/m dead 10 kN/m imposed S355"}).json()
    assert r["section"].startswith("UB")


def _gz(path_or_bytes):
    import base64, gzip
    raw = path_or_bytes if isinstance(path_or_bytes, bytes) else open(path_or_bytes, "rb").read()
    return base64.b64encode(gzip.compress(raw)).decode()


def test_beme_single_plan_pdf_is_not_a_cover():
    j = c.post("/api/beme/document", json={"file_gz": _gz(str(ROOT / "samples" / "house_plan.pdf"))}).json()
    assert j["pages"][0]["kind"] == "arch_plan" and j["pages"][0]["include"] and j["quantities"]


def test_beme_scanned_pdf_explains():
    import io
    from PIL import Image
    b = io.BytesIO(); Image.new("RGB", (800, 600), "white").save(b, "PDF")
    j = c.post("/api/beme/document", json={"file_gz": _gz(b.getvalue())}).json()
    assert any("scanned" in w for w in j["warnings"]) and not j["quantities"]


def test_dxf_exports():
    import io as _io, ezdxf
    r = c.post("/api/dxf/export", json={"file_id": "sample:prota_style.dxf", "options": {"format": "dxf", "sheet": "auto"}})
    assert r.status_code == 200
    doc = ezdxf.read(_io.StringIO(r.content.decode()))
    layers = {e.dxf.layer for e in doc.modelspace()}
    assert {"S-CONC", "S-REBR", "S-DIMS", "S-ANNO-SECT", "S-SHEET-TTLB"} <= layers
    assert any(e.dxftype() == "CIRCLE" for e in doc.modelspace())          # grid bubbles are circles
    for el, kw in (("rc-beam", {"support": "cant", "span": 2.5, "gk": 12, "qk": 5}), ("rc-column", {}), ("pad-footing", {}),
                   ("rc-slab", {}), ("strip-footing", {})):
        res = c.post(f"/api/design/{el}", json=kw).json()
        for fmt in ("pdf", "dxf"):
            d = c.post("/api/design-detail", json={"result": res, "fmt": fmt})
            assert d.status_code == 200 and len(d.content) > 5000, (el, fmt)


def test_pdf_circles_not_diamonds():
    from detailr.converters import _flatten
    circle = [("m", (10, 0)), ("c", (10, 5.5), (5.5, 10), (0, 10)), ("c", (-5.5, 10), (-10, 5.5), (-10, 0)),
              ("c", (-10, -5.5), (-5.5, -10), (0, -10)), ("c", (5.5, -10), (10, -5.5), (10, 0))]
    (pts, closed), = _flatten(circle)
    import math
    assert len(pts) > 16 and all(abs(math.hypot(x, y) - 10) < 0.3 for x, y in pts)
