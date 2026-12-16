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
