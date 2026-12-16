"""Detailr web application (FastAPI).

Run:  uvicorn app.main:app --reload      then open http://127.0.0.1:8000
"""
from __future__ import annotations

import base64
import gzip
import io
import os
import time
import uuid

os.environ.setdefault("XDG_CACHE_HOME", "/tmp/.cache")  # serverless: only /tmp is writable
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile, Body
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from detailr import standards, dxf_engine, sheet, converters, __version__
from detailr.titleblock import TitleInfo, SHEETS
from detailr.sections import steel as steel_lib
from detailr.analysis import frame, templates, design_link, dxf_import
from detailr.design import steel as sd, rc, timber, composite
from detailr.beme import takeoff as bt, bills
from detailr.reports import pdf as rpdf, xlsx as rxlsx

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SAMPLES = os.path.join(ROOT, "samples")
MAX_UPLOAD = 40 * 1024 * 1024

app = FastAPI(title="Detailr", version=__version__)
_FILES: dict[str, tuple[float, bytes, str]] = {}


def _store(data: bytes, name: str) -> str:
    """Local/dev convenience only – serverless deployments send the file with every request instead."""
    now = time.time()
    for k in [k for k, v in _FILES.items() if now - v[0] > 7200]:
        _FILES.pop(k, None)
    while len(_FILES) > 30:
        _FILES.pop(next(iter(_FILES)))
    fid = uuid.uuid4().hex
    _FILES[fid] = (now, data, name)
    return fid


def _get(fid: str | None = None, body: dict | None = None) -> bytes:
    return _load(fid, body)[0]


def _load(fid: str | None = None, body: dict | None = None) -> tuple[bytes, dict]:
    """Like _raw but converts PDF (vector) to DXF; returns (dxf_bytes, meta)."""
    body = body or {}
    data = _raw(fid, body)
    kind = converters.sniff(data)
    if kind == "pdf":
        return converters.pdf_to_dxf(data, scale=body.get("pdf_scale") or None, page=body.get("pdf_page") or 1)
    if kind == "dwg":
        raise HTTPException(415, "DWG must be converted in the browser first – please reload the page and drop the file again.")
    return data, {"source": "dxf"}


def _raw(fid: str | None = None, body: dict | None = None) -> bytes:
    """Return DXF bytes from (a) gzip+base64 payload sent by the browser (stateless, Vercel-safe),
    (b) a bundled sample, or (c) a file id stored by a long-running local server."""
    body = body or {}
    if body.get("file_gz"):
        raw = base64.b64decode(body["file_gz"])
        try:
            return gzip.decompress(raw)
        except OSError:
            return raw
    fid = fid or body.get("file_id") or ""
    if fid.startswith("sample:"):
        path = os.path.join(SAMPLES, os.path.basename(fid[7:]))
        if not os.path.exists(path):
            raise HTTPException(404, "Sample not found")
        return open(path, "rb").read()
    if fid not in _FILES:
        raise HTTPException(404, "File not available – please load it again.")
    return _FILES[fid][1]


async def _read_upload(f: UploadFile) -> bytes:
    data = await f.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "File too large (40 MB max).")
    if not data:
        raise HTTPException(400, "Empty file.")
    return data


def _pdf(data: bytes, name: str) -> Response:
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{name}"'})


def _xlsx(data: bytes, name: str) -> Response:
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.exception_handler(ValueError)
async def _value_error(_, exc: ValueError):
    return JSONResponse({"detail": str(exc)}, status_code=422)


# ------------------------------------------------------------------ meta
@app.get("/api/meta")
def meta():
    cat = steel_lib.catalogue()
    return {
        "version": __version__,
        "codes": standards.CODES,
        "steel": {fam: list(d.keys()) for fam, d in cat.items()},
        "steel_grades": list(standards.STEEL_GRADES),
        "concrete_grades": list(standards.CONCRETE_GRADES),
        "timber_grades": list(standards.TIMBER_EN338),
        "timber_sizes": standards.TIMBER_SIZES,
        "sheet_profiles": list(sd.SHEET_PROFILES),
        "sheets": list(SHEETS),
        "scales": standards.DRAWING["BS"]["scales"],
        "combos": standards.LOAD_COMBOS,
        "shape_codes": {k: v[0] for k, v in dxf_engine.SHAPE_FORMULAE.items()},
        "templates": list(templates.TEMPLATES),
        "beme_defaults": bills.DEFAULTS,
        "prices": {k: {"rate": v[0], "unit": v[1], "source": v[2]} for k, v in bills.PRICES.items()},
        "samples": sorted(f for f in os.listdir(SAMPLES) if f.endswith(".dxf")) if os.path.isdir(SAMPLES) else [],
    }


@app.get("/api/section/{name:path}")
def section(name: str):
    try:
        return steel_lib.get(name).to_dict()
    except KeyError as e:
        raise HTTPException(404, str(e))


# ------------------------------------------------------------------ DXF detailing
def _slim(prims, limit=25000):
    out = []
    for p in prims[:limit]:
        q = {k: v for k, v in p.items() if k not in ("verts",)}
        if "pts" in q:
            q["pts"] = [[round(x), round(y)] for x, y in q["pts"]]
        out.append(q)
    return out


@app.post("/api/dxf/upload")
async def dxf_upload(file: UploadFile = File(...)):
    data = await _read_upload(file)
    return {"file_id": _store(data, file.filename or "drawing.dxf"), "name": file.filename}


@app.post("/api/dxf/preview")
def dxf_preview(body: dict = Body(...)):
    data, meta = _load(body=body)
    roles = body.get("layer_roles") or {}
    s = dxf_engine.read_summary(data, layer_roles=roles)
    s["source"] = meta
    if body.get("fillet", True):
        n = dxf_engine.apply_bend_radii(s["prims"], standards.code(body.get("code", "BS")), float(body.get("bar_dia", 16)))
        s["filleted"] = n
    s["prims"] = _slim(s["prims"])
    return s


@app.post("/api/dxf/export")
def dxf_export(body: dict = Body(...)):
    data = _get(body=body)
    opts = body.get("options", {})
    info = TitleInfo.from_dict({**body.get("title", {}), "standard": standards.code(body.get("code", "BS"))})
    s = dxf_engine.read_summary(data, layer_roles=body.get("layer_roles") or {})
    hidden = set(body.get("hidden_layers") or [])
    if hidden:
        s["prims"] = [p for p in s["prims"] if p["layer"] not in hidden]
    rows = body.get("bbs")
    if rows is not None:
        rows = [dxf_engine.finish_bbs_row({**r, "recalc": r.get("recalc", False)}) for r in rows]
    scale = opts.get("scale")
    pdf = sheet.compose_pdf(s, info, scale=float(scale) if scale not in (None, "", "auto") else None,
                            sheet=opts.get("sheet", "A1"), mono=opts.get("mono", True), fit_text=opts.get("fit_text", True),
                            fillet_bars=opts.get("fillet", True), overall_dims=opts.get("dims", True),
                            include_bbs=opts.get("bbs", True), bbs_rows=rows, issues=s["issues"] if opts.get("issues", True) else [],
                            default_bar_dia=float(opts.get("bar_dia", 16)))
    return _pdf(pdf, f"{info.sheet_no or 'drawing'}.pdf")


@app.post("/api/bbs/recalc")
def bbs_recalc(rows: list[dict] = Body(...)):
    rows = [dxf_engine.finish_bbs_row(dict(r)) for r in rows]
    return {"rows": rows, "summary": dxf_engine.bbs_summary(rows)}


@app.post("/api/bbs/xlsx")
def bbs_xlsx(rows: list[dict] = Body(...)):
    return _xlsx(rxlsx.bbs_xlsx(rows), "bar_bending_schedule.xlsx")


# ------------------------------------------------------------------ analysis
@app.post("/api/analysis/template")
def analysis_template(body: dict = Body(...)):
    params = {k: v for k, v in body.items() if k != "template"}
    return templates.make(body.get("template", "portal"), **params)


@app.post("/api/analysis/import-dxf")
def analysis_import(body: dict = Body(...)):
    data, meta = _load(body=body)
    lay = [x.strip() for x in (body.get("layers") or "").split(",") if x.strip()] or None
    if lay is None and meta.get("source") == "pdf":
        lay = None  # all line layers; text is ignored by the importer
    m = dxf_import.model_from_dxf(data, layers=lay, code=standards.code(body.get("code", "BS")),
                                  support=body.get("support", "fixed"))
    m["source"] = meta
    return m


@app.post("/api/analysis/import-sample")
def analysis_import_sample(body: dict = Body(...)):
    data = _get("sample:" + body.get("name", "frame_3d.dxf"))
    return dxf_import.model_from_dxf(data, layers=body.get("layers"), code=standards.code(body.get("code", "BS")))


@app.post("/api/analysis/run")
def analysis_run(model: dict = Body(...)):
    res = frame.analyse(model)
    des = design_link.design_model(model, res, model.get("grade", "S275"))
    return {"results": res, "design": des}


@app.post("/api/analysis/report")
def analysis_report(body: dict = Body(...)):
    model = body["model"]
    res = frame.analyse(model)
    des = design_link.design_model(model, res, model.get("grade", "S275"))
    return _pdf(rpdf.analysis_report(model, res, des, body.get("info", {})), "analysis_report.pdf")


# ------------------------------------------------------------------ member design
DESIGN = {
    "steel-member": sd.member, "steel-optimise": sd.optimise, "purlin": sd.purlin, "truss-member": sd.truss_member,
    "bolt-group": sd.bolt_group, "fillet-weld": sd.fillet_weld, "base-plate": sd.base_plate, "fin-plate": sd.fin_plate,
    "roof-sheeting": sd.roof_sheeting, "rc-beam": rc.beam, "rc-slab": rc.slab, "rc-column": rc.column,
    "pad-footing": rc.pad_footing, "strip-footing": rc.strip_footing, "foundation-advisor": rc.foundation_advisor,
    "timber-beam": timber.beam, "timber-column": timber.column, "composite-beam": composite.beam,
}


def _clean(params: dict) -> dict:
    """Drop empty values; turn "true"/"false" strings into booleans. Numbers arrive as JSON numbers."""
    out = {}
    for k, v in params.items():
        if v in ("", None):
            continue
        if isinstance(v, str) and v.strip().lower() in ("true", "false"):
            v = v.strip().lower() == "true"
        out[k] = v
    return out


@app.post("/api/design/{element}")
def design(element: str, params: dict = Body(...)):
    fn = DESIGN.get(element)
    if not fn:
        raise HTTPException(404, f"Unknown element {element}")
    try:
        r = fn(**_clean(params))
    except TypeError as e:
        raise HTTPException(422, f"Bad parameters: {e}")
    except KeyError as e:
        raise HTTPException(422, f"Unknown value: {e}")
    if r is None:
        raise HTTPException(422, "No result")
    return r if isinstance(r, dict) else r.to_dict()


@app.post("/api/design-report")
def design_report(body: dict = Body(...)):
    return _pdf(rpdf.calc_sheets(body.get("results", []), body.get("info", {})), "calculations.pdf")


# ------------------------------------------------------------------ BEME
def _beme_q(q):
    q = dict(q)
    prims = q.pop("prims", [])
    q.pop("opening_list", None)
    return q, prims


@app.post("/api/beme/takeoff")
def beme_takeoff(body: dict = Body(...)):
    data, meta = _load(body=body)
    q = bt.takeoff(data, layer_map=body.get("layer_map"), defaults=body.get("defaults"))
    q["source"] = meta
    openings = q.get("opening_list", [])
    q, prims = _beme_q(q)
    q["opening_list"] = openings
    return {"quantities": q, "prims": _slim(prims, 30000)}


@app.post("/api/beme/manual")
def beme_manual(params: dict = Body(...)):
    return {"quantities": bills.manual_quantities(**_clean(params)), "prims": []}


@app.post("/api/beme/build")
def beme_build(body: dict = Body(...)):
    q = {k: v for k, v in body["quantities"].items() if k not in ("opening_list",)}
    return bills.build_beme(q, _clean(body.get("params", {})), body.get("prices"))


@app.post("/api/beme/pdf")
def beme_pdf(body: dict = Body(...)):
    b = bills.build_beme(body["quantities"], _clean(body.get("params", {})), body.get("prices"))
    return _pdf(rpdf.beme_pdf(b, body.get("info", {})), "BEME.pdf")


@app.post("/api/beme/xlsx")
def beme_xlsx(body: dict = Body(...)):
    b = bills.build_beme(body["quantities"], _clean(body.get("params", {})), body.get("prices"))
    return _xlsx(rxlsx.beme_xlsx(b), "BEME.xlsx")


# ------------------------------------------------------------------ static
@app.get("/")
def index():
    return FileResponse(os.path.join(HERE, "static", "index.html"))


@app.get("/api/health")
def health():
    return {"ok": True, "version": __version__}


app.mount("/static", StaticFiles(directory=os.path.join(HERE, "static")), name="static")
