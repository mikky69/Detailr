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

from fastapi import FastAPI, File, HTTPException, UploadFile, Body, Form
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from detailr import standards, dxf_engine, sheet, converters, review as drev, __version__
from detailr.titleblock import TitleInfo, SHEETS
from detailr.sections import steel as steel_lib
from detailr.analysis import frame, templates, design_link, dxf_import
from detailr.design import steel as sd, rc, timber, composite
from detailr.beme import takeoff as bt, bills, document as bdoc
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


def _safe_name(name: str) -> str:
    """HTTP headers only take plain ASCII: titles read from drawings ("S-101 – Beams", "Ø16") broke the
    download. ASCII fallback + RFC 5987 UTF-8 name."""
    import re as _re, unicodedata, urllib.parse
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode() or "drawing.pdf"
    plain = _re.sub(r'[^A-Za-z0-9._ -]+', "_", plain).strip() or "drawing.pdf"
    return f'filename="{plain}"; filename*=UTF-8\'\'{urllib.parse.quote(name)}'


ON_VERCEL = bool(os.environ.get("VERCEL"))
# Vercel refuses function bodies above ~4.5 MB; other hosts (Render, Docker, local) have no such limit
MAX_RESPONSE = int(4.3 * 1024 * 1024) if ON_VERCEL else int(200 * 1024 * 1024)


def _shrink_pdf(data: bytes) -> bytes:
    try:
        from pypdf import PdfReader, PdfWriter
        w = PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
        for pg in w.pages:
            pg.compress_content_streams(level=9)
        w.compress_identical_objects(remove_identicals=True, remove_orphans=True)
        b = io.BytesIO(); w.write(b)
        return b.getvalue() if len(b.getvalue()) < len(data) else data
    except Exception:
        return data


def _pdf(data: bytes, name: str, attachment: bool = False) -> Response:
    if len(data) > MAX_RESPONSE:
        data = _shrink_pdf(data)
    if len(data) > MAX_RESPONSE:
        raise HTTPException(413, f"The PDF is {len(data) / 1048576:.1f} MB – over the 4.5 MB the online server can send back. "
                                 "Untick 'Export every page' and export the sheets a few at a time, or untick the bar bending schedule.")
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'{"attachment" if attachment else "inline"}; {_safe_name(name)}',
                             "Cache-Control": "no-store"})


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
        "host": "vercel" if ON_VERCEL else "server",
        "max_upload_mb": 4.2 if ON_VERCEL else 60,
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
    """Trim coordinates for the browser. Precision follows the drawing size: a page read from a PDF
    without a scale is in paper millimetres, and rounding that to whole mm destroyed small lettering."""
    xs = [x for p in prims[:limit] for x, _ in p.get("pts", [])[:2]]
    span = (max(xs) - min(xs)) if xs else 1e5
    nd = 2 if span < 3000 else 1 if span < 30000 else 0
    out = []
    for p in prims[:limit]:
        q = {k: v for k, v in p.items() if k not in ("verts",)}
        if "pts" in q:
            q["pts"] = [[round(x, nd), round(y, nd)] for x, y in q["pts"]] if nd else [[round(x), round(y)] for x, y in q["pts"]]
        if "c" in q:
            q["c"] = [round(q["c"][0], nd), round(q["c"][1], nd)]
        out.append(q)
    return out


@app.post("/api/dxf/upload")
async def dxf_upload(file: UploadFile = File(...)):
    data = await _read_upload(file)
    return {"file_id": _store(data, file.filename or "drawing.dxf"), "name": file.filename}


def _scale_prims(prims, k):
    for p in prims:
        if "pts" in p:
            p["pts"] = [[x * k, y * k] for x, y in p["pts"]]
        if p["t"] == "circle":
            p["c"] = [p["c"][0] * k, p["c"][1] * k]; p["r"] *= k
        if p["t"] == "text":
            p["p"] = [p["p"][0] * k, p["p"][1] * k]; p["h"] *= k
        if p.get("w"):
            p["w"] *= k


def _prepare_sheet(dxf_bytes, body, code, meta=None):
    """Read → (Prota-style sheets: find true scale) → redraw bend radii → engineering review."""
    from detailr import prota
    s = dxf_engine.read_summary(dxf_bytes, layer_roles=body.get("layer_roles") or {})
    pa = None
    if sum(1 for p in s["prims"] if p["t"] == "text" and prota.parse_callup(p["s"])) >= 3:
        pdf_unscaled = bool(meta and meta.get("source") == "pdf" and not meta.get("scale_detected") and not body.get("pdf_scale"))
        pa = prota.analyse_page(s["prims"], 1)
        if pdf_unscaled and pa.get("scale") and pa.get("scale_support", 0) >= 5:
            k = pa["scale"]
            _scale_prims(s["prims"], k)
            for b in pa["bars"]:
                b["pos"] = [b["pos"][0] * k, b["pos"][1] * k]
            for z in pa.get("zone_mismatch", []):
                z["pos"] = [z["pos"][0] * k, z["pos"][1] * k]
            s["extents"] = dxf_engine.extents(s["prims"])
            s["marks"] = dxf_engine.find_bar_marks(s["prims"])
            s["true_scale_from_drawing"] = round(k, 1)
            s["_k"] = k
        s["prota"] = {"kind": pa["kind"], "scale": pa.get("scale"), "bars": len(pa["bars"])}
        # Prota call-ups carry no bar marks: build the schedule from the call-ups instead
        s["marks"] = []
        agg = {}
        for b in pa["bars"]:
            key = (b.get("tag") or "", b["text"], b["dia"], b["length"])
            r = agg.setdefault(key, {"member": b.get("tag") or pa["kind"].title(), "mark": b["text"], "type": b["grade"],
                                     "dia": b["dia"], "n_members": 1, "n_each": 0, "length": b["length"], "shape": "",
                                     "A": b["length"], "B": 0, "C": 0, "D": 0, "E": 0})
            r["n_each"] += b["n"]
        s["bbs"] = [dxf_engine.finish_bbs_row(r) for r in agg.values()]
        s["issues"] = []
    hidden = set(body.get("hidden_layers") or [])
    lc = body.get("layer_colors") or {}
    if lc:
        for p in s["prims"]:
            if p.get("layer") in lc:
                p["hex"] = lc[p["layer"]]
    if hidden:
        s["prims"] = [p for p in s["prims"] if p["layer"] not in hidden]
    opts = body.get("options", body)
    if pa and (meta or {}).get("source") == "pdf":   # Prota PDF sheets: bends are drawn, red lines are dimensions
        for p in s["prims"]:
            if p.get("role") == "rebar":
                p["role"] = "dim"
    n = dxf_engine.apply_bend_radii(s["prims"], code, float(opts.get("bar_dia", 16))) if (opts.get("fillet", True) and not pa) else 0
    s["_meta"] = meta or {}
    s["filleted"] = n
    s["review"] = drev.run(s, code, fix=opts.get("autofix", True), filleted=n, prota_page=pa)
    return s


@app.post("/api/dxf/preview")
def dxf_preview(body: dict = Body(...)):
    code = standards.code(body.get("code", "BS"))
    data, meta = _load(body=body)
    s = _prepare_sheet(data, body, code, meta)
    s["source"] = meta
    if body.get("relayout", True) and (meta or {}).get("source") != "pdf":
        from detailr import relayout
        try:
            lp, lay = relayout.preview(s["prims"], body.get("sheet") or "auto", code)
            s["layout"] = lay
            s["layout_prims"] = _round_prims(lp)
        except Exception as e:      # never block the preview
            s["layout"] = {"error": str(e)}
    s.pop("_meta", None)
    s["prims"] = _slim(s["prims"])
    return s


def _round_prims(prims, nd=1):
    out = []
    for p in prims[:40000]:
        q = {k: v for k, v in p.items() if k in ("t", "role", "layer", "hex", "closed", "s", "align", "rot", "h", "w", "lw", "ph", "bold")}
        if "pts" in p:
            q["pts"] = [[round(x, nd), round(y, nd)] for x, y in p["pts"]]
        if "c" in p:
            q["c"] = [round(p["c"][0], nd), round(p["c"][1], nd)]; q["r"] = round(p["r"], 2)
        if "p" in p:
            q["p"] = [round(p["p"][0], nd), round(p["p"][1], nd)]
        out.append(q)
    return out


@app.post("/api/dxf/export")
def dxf_export(body: dict = Body(...)):
    try:
        return _dxf_export(body)
    except HTTPException:
        raise
    except Exception as e:          # say exactly what went wrong instead of a bare 500
        import traceback
        tb = traceback.extract_tb(e.__traceback__)[-1]
        raise HTTPException(500, f"PDF export failed: {type(e).__name__}: {e} (at {tb.name}, line {tb.lineno}). "
                                 "Please send this message to support.")


@app.post("/api/dxf/export-direct")
async def dxf_export_direct(payload: str = Form(...)):
    """Same as /api/dxf/export but posted as an ordinary HTML form, so the browser itself saves the
    file (works where scripted downloads are blocked, e.g. some phones and locked-down PCs)."""
    import json as _json
    r = dxf_export(_json.loads(payload))
    cd = r.headers.get("content-disposition", "")
    if cd.startswith("inline;"):
        r.headers["content-disposition"] = "attachment;" + cd[len("inline;"):]
    return r


def _dxf_export(body: dict):
    if (body.get("options") or {}).get("format") == "dxf":
        return _dxf_export_cad(body)
    return _dxf_export_pdf(body)


def _dxf_export_cad(body: dict):
    """The approval sheet as DXF: re-laid-out views (DWG/DXF sources) or the redrawn sheet (PDF sources),
    with section marks, link hooks, title block, review clouds and bar schedule on standard layers."""
    from detailr import relayout
    code = standards.code(body.get("code", "BS"))
    opts = dict(body.get("options", {}))
    info = TitleInfo.from_dict({**body.get("title", {}), "standard": code})
    data, meta = _load(body=body)
    s = _prepare_sheet(data, body, code, meta)
    rows = body.get("bbs")
    if rows is not None:
        rows = [dxf_engine.finish_bbs_row({**r, "recalc": r.get("recalc", False)}) for r in rows]
    rows = rows if rows is not None else s.get("bbs")
    issues = s["review"]["issues"] if opts.get("issues", True) else None
    sheet_opt = opts.get("sheet", "auto")
    name = f"{info.sheet_no or 'drawing'}.dxf"
    if opts.get("relayout", True) and (meta or {}).get("source") != "pdf":
        out, lay = relayout.render_pdf(s["prims"], info, sheet=sheet_opt, family=code, mono=opts.get("mono", False),
                                       issues=issues, bbs_rows=rows, include_bbs=opts.get("bbs", True), fmt="dxf")
        if lay["views"]:
            return _dxf(out, name)
    out = sheet.compose_pdf({"prims": s["prims"]}, info, scale=opts.get("scale") or s.get("scale"),
                            sheet=sheet_opt if sheet_opt not in (None, "", "auto") else "A1", mono=opts.get("mono", False),
                            fit_text=opts.get("fit_text", True), fillet_bars=False, include_bbs=opts.get("bbs", True),
                            bbs_rows=rows, review=issues, fmt="dxf")
    return _dxf(out, name)


def _dxf_export_pdf(body: dict):
    code = standards.code(body.get("code", "BS"))
    opts = body.get("options", {})
    info = TitleInfo.from_dict({**body.get("title", {}), "standard": code})
    scale = opts.get("scale")
    scale = float(scale) if scale not in (None, "", "auto") else None
    raw = _raw(body.get("file_id"), body)
    sheet_opt = opts.get("sheet", "A1")
    if sheet_opt in (None, "", "auto") and not (opts.get("relayout", True) and converters.sniff(_raw(body.get("file_id"), body)) != "pdf"):
        opts["sheet"] = sheet_opt = "A3" if converters.sniff(_raw(body.get("file_id"), body)) == "pdf" else "A1"
    kw = dict(sheet=sheet_opt if sheet_opt not in (None, "", "auto") else "A1", mono=opts.get("mono", True), fit_text=opts.get("fit_text", True),
              fillet_bars=False, overall_dims=opts.get("dims", True), review_marks=opts.get("issues", True))
    if converters.sniff(raw) == "pdf" and opts.get("keep_original", True):
        want = None if opts.get("all_pages") else {int(body.get("pdf_page") or 1)}
        pages = converters.pdf_document(raw, scales=body.get("scales"), pages=want)   # only the pages asked for
        page_issues, comments, rows = {}, [], []
        for pg in pages:
            if not pg.get("dxf") or (want and pg["page"] not in want):
                continue
            s = _prepare_sheet(pg["dxf"], body, code, {"source": "pdf", "scale_detected": pg.get("scale_detected")})
            kk = (pg.get("scale") or 1) * s.get("_k", 1)
            its = []
            for it in s["review"]["issues"]:
                it = {**it, "page_tag": f"S{pg['page']}-", "label": f"{pg['page']}.{it['n']}"}
                if it.get("pos"):
                    it["paper"] = [it["pos"][0] / kk, it["pos"][1] / kk]
                its.append(it)
            page_issues[pg["page"]] = its
            comments += its
            for r in s["bbs"]:
                rows.append({**r, "member": f"S{pg['page']} {r.get('member', '')}"[:22]})
        # multiply base/column details by how often each type appears on the layout plans
        from detailr import prota as _pr
        tagc = {}
        for pg in pages:
            if not pg.get("dxf"):
                continue
            cnt = {}
            for t in pg.get("text", []):
                m = _pr.RE_TAG.match(t.strip().upper().replace(" ", ""))
                if m:
                    k2 = f"{m.group(1)}-{m.group(2)}"
                    cnt[k2] = cnt.get(k2, 0) + 1
            for k2, v in cnt.items():
                if v > 1:
                    tagc[k2] = max(tagc.get(k2, 0), v)
        for r in rows:
            tg = r["member"].split(" ", 1)[-1]
            if tg in tagc:
                r["n_members"] = tagc[tg]
                dxf_engine.finish_bbs_row(r)
        from pypdf import PdfReader, PdfWriter
        stamped = sheet.overlay_review(raw, page_issues)
        out = PdfWriter()
        rd = PdfReader(io.BytesIO(stamped))
        for i, p in enumerate(rd.pages, 1):
            if not want or i in want:
                out.add_page(p)
        t = TitleInfo.from_dict({**info.__dict__}); t.drawing = (info.drawing or "Drawing set") + " – engineering review"
        out.append(PdfReader(io.BytesIO(sheet.summary_pdf(t, rows if opts.get("bbs", True) else [], comments,
                                                          opts.get("sheet", "A3")))))
        buf = io.BytesIO(); out.write(buf)
        return _pdf(buf.getvalue(), f"{info.sheet_no or 'drawings'}-reviewed.pdf")
    if opts.get("all_pages") and converters.sniff(raw) == "pdf":
        from pypdf import PdfWriter, PdfReader
        from detailr.beme.document import _title_candidates
        pages = converters.pdf_document(raw, scales=body.get("scales"))
        out = PdfWriter()
        all_rows, all_comments = [], []
        for pg in pages:
            if not pg.get("dxf"):
                continue
            s = _prepare_sheet(pg["dxf"], body, code, {"source": "pdf", "scale_detected": pg.get("scale_detected")})
            titles = _title_candidates(pg.get("text_items", []))
            t = TitleInfo.from_dict({**info.__dict__})
            t.drawing = (titles[0].title() if titles else f"Sheet {pg['page']}")
            t.sheet_no = f"{info.sheet_no}-{pg['page']:02d}"
            t.notes = []
            pdf = sheet.compose_pdf(s, t, scale=None, include_bbs=False, review=s["review"]["issues"], filleted=s["filleted"], **kw)
            out.append(PdfReader(io.BytesIO(pdf)))
            for r in s["bbs"]:
                all_rows.append(dxf_engine.finish_bbs_row({**r, "member": t.drawing[:30]}))
            for it in s["review"]["issues"]:
                all_comments.append({**it, "page_tag": f"P{pg['page']}-"})
        if opts.get("bbs", True) or all_comments:
            t = TitleInfo.from_dict({**info.__dict__}); t.drawing = info.drawing or "Drawing set"
            out.append(PdfReader(io.BytesIO(sheet.summary_pdf(t, all_rows if opts.get("bbs", True) else [], all_comments,
                                                              opts.get("sheet", "A1")))))
        buf = io.BytesIO(); out.write(buf)
        return _pdf(buf.getvalue(), f"{info.sheet_no or 'drawings'}.pdf")
    data, meta = _load(body=body)
    s = _prepare_sheet(data, body, code, meta)
    rows = body.get("bbs")
    if rows is not None:
        rows = [dxf_engine.finish_bbs_row({**r, "recalc": r.get("recalc", False)}) for r in rows]
    if opts.get("relayout", True) and (meta or {}).get("source") != "pdf":
        from detailr import relayout
        pdf, lay = relayout.render_pdf(s["prims"], info, sheet=sheet_opt, family=code, mono=opts.get("mono", False),
                                       issues=s["review"]["issues"] if opts.get("issues", True) else None,
                                       bbs_rows=rows if rows is not None else s.get("bbs"),
                                       include_bbs=opts.get("bbs", True))
        if lay["views"]:
            return _pdf(pdf, f"{info.sheet_no or 'drawing'}.pdf")
        # nothing recognisable as separate views – fall back to the single-scale sheet below
    pdf = sheet.compose_pdf(s, info, scale=scale, include_bbs=opts.get("bbs", True), bbs_rows=rows,
                            review=s["review"]["issues"] if opts.get("issues", True) else None, filleted=s["filleted"],
                            default_bar_dia=float(opts.get("bar_dia", 16)), **kw)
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


@app.post("/api/design-prompt")
def design_prompt(body: dict = Body(...)):
    """Plain-English design request → element, inputs (shown back to the user) and the design result."""
    from detailr.design import prompt as dprompt
    text = (body.get("text") or "").strip()
    if not text:
        raise HTTPException(422, "Type what you want designed, e.g. '230x450 beam, 5 m span, 15 kN/m dead, 8 kN/m imposed'")
    try:
        return dprompt.run(text, body.get("code", "BS"), DESIGN)
    except TypeError as e:
        raise HTTPException(422, f"Could not design that: {e}")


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


def _dxf(data: bytes, name: str) -> Response:
    if len(data) > MAX_RESPONSE:
        raise HTTPException(413, f"The DXF is {len(data) / 1048576:.1f} MB – over the 4.5 MB the online server can send back. Export fewer pages at a time.")
    return Response(data, media_type="application/dxf",
                    headers={"Content-Disposition": f'attachment; {_safe_name(name)}', "Cache-Control": "no-store"})


@app.post("/api/design-detail")
def design_detail(body: dict = Body(...)):
    """Standard RC detail drawing (elevation/plan, sections, call-ups, BBS) from a Member-design result,
    as PDF (fmt=pdf) or DXF (fmt=dxf)."""
    from detailr import rc_detail, relayout
    res = body.get("result") or {}
    fmt = body.get("fmt", "pdf")
    try:
        S = rc_detail.build(res, member=body.get("member"), family=body.get("code") or res.get("code"))
    except ValueError as e:
        raise HTTPException(422, str(e))
    info = TitleInfo.from_dict({**body.get("title", {}), "standard": S.family})
    names = {"rc-beam": "BEAM", "rc-column": "COLUMN", "pad-footing": "PAD FOOTING", "rc-slab": "SLAB", "strip-footing": "STRIP FOOTING"}
    member = body.get("member") or {"rc-beam": "B1", "rc-column": "C1", "pad-footing": "F1", "rc-slab": "S1", "strip-footing": "SF1"}[res["element"]]
    if not body.get("title", {}).get("drawing"):
        info.drawing = f"{names[res['element']]} {member} – REINFORCEMENT DETAILS"
    info.sheet_size = body.get("sheet", "auto")
    data, lay = relayout.render_pdf(S.p, info, sheet=body.get("sheet", "auto"), family=S.family, mono=body.get("mono", False),
                                    bbs_rows=S.rows, include_bbs=True, fmt=fmt, true_size=True)
    fname = f"{info.sheet_no or 'D-01'}_{names[res['element']].replace(' ', '_')}_{member}"
    return _dxf(data, fname + ".dxf") if fmt == "dxf" else _pdf(data, fname + ".pdf")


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


@app.post("/api/beme/document")
def beme_document(body: dict = Body(...)):
    """Whole drawing set: classify pages, measure the plan, collect reinforcement without double counting."""
    raw = _raw(body.get("file_id"), body)
    if converters.sniff(raw) == "dwg":
        raise HTTPException(415, "DWG must be converted in the browser first – please reload the page and drop the file again.")
    from detailr.beme import prota_set
    pages = bdoc.pages_from_upload(raw)
    ov = {str(k): dict(v) for k, v in (body.get("overrides") or {}).items()}
    scales = body.get("scales") or {}
    sample = [dxf_engine.extract_bytes(p["dxf"])["prims"] for p in pages[:14] if p.get("dxf")]
    if prota_set.is_prota_style(sample):
        for k, v in scales.items():
            if v:
                ov.setdefault(str(k), {})["scale"] = float(v)
    elif scales:
        pages = bdoc.pages_from_upload(raw, scales=scales)
    r = bdoc.analyse(pages, overrides=ov, defaults=body.get("defaults"))
    q = r.get("quantities")
    prims = []
    if q:
        prims = _slim(q.pop("prims", []), 30000)
    r["prims"] = prims
    r["page_count"] = len(pages)
    return r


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
