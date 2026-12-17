"""Read a whole drawing set (multi-page PDF, or a DXF/DWG) and work out what each sheet is.

* Classifies every page: cover, notes, architectural plan, roof plan, elevation/section,
  foundation, column, beam, slab, stair, structural detail, bar-bending schedule.
* Measures the building from the best floor plan only (never from covers or title blocks).
* Collects reinforcement once:
    1. bar-bending schedule tables (most reliable) →
    2. bar labels on detail sheets, grouped per sheet, multiplied by "(n NO.)" and "B.W." →
    3. duplicates removed – a bar already in a schedule, or the same bar shown on two sheets,
       is counted once (each merge is reported).
* Reads member schedules such as "PAD FOOTING F1 1200 x 1200 x 450 (8 NO.)" and
  "COLUMN C1 230 x 230 (8 NO.)" for concrete quantities.
"""
from __future__ import annotations

import re
from collections import defaultdict

from .. import dxf_engine, standards, converters
from . import takeoff as bt

STRUCT_KINDS = ("foundation", "column", "beam", "slab", "stair", "detail")
KIND_LABEL = {
    "layout": "Layout plan (counts)",
    "cover": "Cover / drawing list", "notes": "General notes", "arch_plan": "Floor plan", "roof_plan": "Roof plan",
    "elevation": "Elevation / section", "foundation": "Foundation details", "column": "Column details",
    "beam": "Beam details", "slab": "Slab details", "stair": "Staircase details", "detail": "Structural details",
    "schedule": "Bar bending schedule", "other": "Other",
}
FLOOR_WORDS = ["BASEMENT", "GROUND", "FIRST", "SECOND", "THIRD", "FOURTH", "FIFTH", "TYPICAL", "UPPER"]
SIZE_RE = re.compile(r"(\d{3,4})\s*[xX×]\s*(\d{3,4})(?:\s*[xX×]\s*(\d{3,4}))?")
NO_RE = re.compile(r"\(?\s*(\d{1,3})\s*(?:NO\.?|NOS\.?|NR\.?|OFF)\s*\)?", re.I)
TAG_RE = re.compile(r"\b(PF|F|C|B|SL|S)(\d{1,3}[A-Z]?)\b")


def _title_candidates(texts_items):
    """Short, prominent text lines – likely drawing titles. Returns uppercase strings, biggest first."""
    c = []
    for x, y, h, s in texts_items:
        u = s.strip().upper()
        if not u or len(u) > 70 or re.match(r"^\d+\.\s", u) or u.startswith("SCALE"):
            continue
        if sum(ch.isalpha() for ch in u) < 4:
            continue
        c.append((h, u))
    c.sort(key=lambda t: -t[0])
    return [u for _, u in c[:8]]


def classify(page: dict, n_marks: int) -> tuple[str, str]:
    titles = _title_candidates(page.get("text_items", []))
    alltxt = " ".join(page.get("text", [])).upper()
    title = titles[0].title() if titles else f"Page {page.get('page', 1)}"
    head = " | ".join(titles[:4])
    drawing_words = ("PLAN", "ELEVATION", "SECTION", "LAYOUT", "DETAIL", "FOUNDATION", "BEAM", "COLUMN", "SLAB", "ROOF")
    listed = any(k in alltxt for k in ("DRAWING LIST", "LIST OF DRAWINGS", "CONTENTS", "INDEX", "COVER SHEET", "COVER PAGE"))
    # a cover sheet is page 1 of a SET, with a drawing list or almost no linework – never a lone plan
    if page.get("page", 1) == 1 and n_marks == 0 and page.get("n_pages", 1) > 1 and \
            (listed or (page["paths"] < 40 and not any(k in head for k in drawing_words))):
        return "cover", title
    if ("BAR MARK" in alltxt and ("SHAPE" in alltxt or "LENGTH" in alltxt)) or ("BENDING SCHEDULE" in head and page["paths"] > 10):
        return "schedule", title
    if n_marks == 0 and page["paths"] < 25 and page["texts"] > 8:
        return "notes", title
    def has(*kw):
        return any(k in head for k in kw)
    if n_marks == 0:
        if has("ROOF PLAN"):
            return "roof_plan", title
        if has("FLOOR PLAN", "GROUND PLAN", "FIRST PLAN") or (has("PLAN") and not has("FOUNDATION", "SLAB", "BEAM", "COLUMN")):
            return "arch_plan", title
        if has("ELEVATION", "SECTION"):
            return "elevation", title
    for kind, kws in (("foundation", ("FOUNDATION", "FOOTING", "PAD", "PILE", "BASE ")), ("column", ("COLUMN",)),
                      ("beam", ("BEAM", "LINTEL")), ("slab", ("SLAB",)), ("stair", ("STAIR",))):
        if has(*kws):
            return kind, title
    if n_marks >= 2:
        return "detail", title
    return "other", title


def _multiplier(texts_items, titles):
    for u in titles + [s.upper() for _, _, _, s in texts_items]:
        m = NO_RE.search(u)
        if m and ("NO" in u):
            v = int(m.group(1))
            if 1 <= v <= 500:
                return v
    return 1


# ------------------------------------------------------------------ bar bending schedule tables
def parse_schedule(page: dict) -> list[dict]:
    rows_by_y = defaultdict(list)
    items = page.get("text_items", [])
    for x, y, h, s in items:
        key = round(y / max(h * 0.6, 1.0))
        rows_by_y[key].append((x, s))
    rows = []
    member = ""
    for key in sorted(rows_by_y, reverse=True):
        toks = []
        for x, s in sorted(rows_by_y[key]):
            toks += s.split()
        size_i = None
        for i, t in enumerate(toks):
            if re.fullmatch(r"[YTHRB]\d{1,2}", t, re.I) and int(t[1:]) in standards.REBAR:
                size_i, dia, grade = i, int(t[1:]), t[0].upper()
                break
            if t.upper() in ("Y", "T", "H", "R") and i + 1 < len(toks) and toks[i + 1].isdigit() and int(toks[i + 1]) in standards.REBAR:
                size_i, dia, grade = i + 1, int(toks[i + 1]), t.upper()
                break
        if size_i is None or size_i == 0:
            continue
        mark_tok = toks[size_i - 1] if toks[size_i - 1].upper() not in ("Y", "T", "H", "R") else toks[size_i - 2] if size_i >= 2 else ""
        if not re.fullmatch(r"\d{1,3}[A-Z]?", mark_tok or ""):
            continue
        name_toks = [t for t in toks[:max(size_i - 1, 0)] if not re.fullmatch(r"[\d.]+", t) and t != mark_tok]
        if name_toks:
            member = " ".join(name_toks)
        nums = [t for t in toks[size_i + 1:] if re.fullmatch(r"\d+(\.\d+)?", t)]
        ints = [int(float(t)) for t in nums]
        if len(ints) < 3:
            continue
        n_m, n_e, tot = 1, 1, None
        if len(ints) >= 3 and ints[0] * ints[1] == ints[2]:
            n_m, n_e, tot = ints[0], ints[1], ints[2]
            rest = ints[3:]
        elif ints[0] * 1 == ints[1]:
            n_m, n_e, tot = 1, ints[0], ints[1]
            rest = ints[2:]
        else:
            tot = ints[0]; n_e = tot
            rest = ints[1:]
        length = next((v for v in rest if v >= 150), 0)
        idx = rest.index(length) if length in rest else -1
        shape = "00"
        if idx >= 0 and idx + 1 < len(rest) and rest[idx + 1] < 100:
            shape = f"{rest[idx + 1]:02d}"
        if not length:
            continue
        rows.append({"member": member, "mark": mark_tok.zfill(2), "type": grade, "dia": dia, "n_members": n_m,
                     "n_each": n_e, "total": tot, "length": length, "shape": shape, "source": "schedule",
                     "pages": [page["page"]]})
    return rows


def _element_from_name(name, default):
    u = (name or "").upper()
    for kind, kws in (("foundation", ("FOUND", "FOOT", "PAD", "BASE", "F")), ("column", ("COL", "C")),
                      ("beam", ("BEAM", "B", "LINTEL")), ("slab", ("SLAB", "S")), ("stair", ("STAIR",))):
        for k in kws:
            if (len(k) > 1 and k in u) or re.match(rf"^{k}\d", u):
                return kind
    return default


# ------------------------------------------------------------------ main
def analyse(pages: list[dict], overrides: dict | None = None, defaults: dict | None = None) -> dict:
    """pages: list of {page, dxf, text, text_items, paths, texts, scale, scale_detected}."""
    from . import prota_set
    sample = [dxf_engine.extract_bytes(p["dxf"])["prims"] for p in pages[:14] if p.get("dxf")]
    if prota_set.is_prota_style(sample):
        r = prota_set.analyse_set(pages, overrides)
        r["kind_labels"] = KIND_LABEL
        return r
    ov = {int(k): v for k, v in (overrides or {}).items()}
    info, warnings = [], []
    schedule_rows, label_rows, footings, columns = [], [], {}, {}
    merged = []
    prims_by_page = {}
    for p in pages:
        p["n_pages"] = len(pages)
    if pages and not any(p.get("dxf") for p in pages):
        warnings.append("This PDF has no drawing lines – it looks like a scanned image or photo. BEME needs a vector PDF "
                        "exported from CAD (AutoCAD, ArchiCAD, Revit, Prota: Print/Export to PDF), or a DWG/DXF file. "
                        "You can still enter the building dimensions manually.")
    for p in pages:
        if not p.get("dxf"):
            info.append({"page": p["page"], "kind": "other", "title": f"Page {p['page']} (image only)", "include": False,
                         "scale": p.get("scale"), "scale_detected": None, "marks": 0, "note": "scanned image – skipped"})
            continue
        data = dxf_engine.extract_bytes(p["dxf"])
        marks = dxf_engine.find_bar_marks(data["prims"])
        kind, title = classify(p, len(marks))
        o = ov.get(p["page"], {})
        kind = o.get("kind") or kind
        include = o.get("include", kind not in ("cover", "notes", "other", "elevation", "roof_plan"))
        info.append({"page": p["page"], "kind": kind, "title": title, "include": bool(include), "scale": p.get("scale"),
                     "scale_detected": p.get("scale_detected"), "marks": len(marks)})
        prims_by_page[p["page"]] = data
        if not include:
            continue
        titles = _title_candidates(p.get("text_items", []))
        mult = _multiplier(p.get("text_items", []), titles)
        if kind == "schedule":
            schedule_rows += parse_schedule(p)
            continue
        # member schedules (sizes) from text
        for s in p.get("text", []):
            u = s.upper()
            m = SIZE_RE.search(u)
            if not m:
                continue
            nm = NO_RE.search(u)
            n = int(nm.group(1)) if nm else None
            tag = TAG_RE.search(u.replace("PAD FOOTING", "").replace("COLUMN", ""))
            a, b, c = (int(g) if g else None for g in m.groups())
            if any(k in u for k in ("FOOTING", "PAD", "BASE")) or (tag and tag.group(1) in ("F", "PF")):
                key = tag.group(0) if tag else f"F?{len(footings)+1}"
                footings.setdefault(key, {"tag": key, "a": a, "b": b, "c": c or 450, "n": n or 1, "page": p["page"],
                                          "count_found": n is not None})
            elif "COLUMN" in u or (tag and tag.group(1) == "C"):
                key = tag.group(0) if tag else f"C?{len(columns)+1}"
                columns.setdefault(key, {"tag": key, "a": a, "b": b, "n": n or 1, "page": p["page"], "count_found": n is not None})
        if kind not in STRUCT_KINDS:
            continue
        dxf_engine.infer_shapes(data["prims"], marks)
        texts_by_mark = {}
        for t in data["prims"]:
            if t["t"] == "text":
                for m in dxf_engine.BAR_RE.finditer(t["s"].upper().replace(" ", "")):
                    texts_by_mark.setdefault(int(m.group("mark")), t["s"].upper())
        grouped = {}
        for mk in marks:
            key = (mk["mark"], mk["dia"])
            g = grouped.setdefault(key, {"member": title, "mark": f"{mk['mark']:02d}", "type": mk["grade"], "dia": mk["dia"],
                                         "n_members": mult, "n_each": 0, "spacing": mk["spacing"], "length": 0,
                                         "shape": mk.get("shape", "00"), "source": "labels", "pages": [p["page"]],
                                         "element": kind})
            n = mk["count"]
            if re.search(r"B\.?\s?W\.?|E\.?\s?W\.?", texts_by_mark.get(mk["mark"], "")):
                n *= 2
            g["n_each"] = max(g["n_each"], n)
            if mk.get("length") and not g["length"]:
                g["length"] = mk["length"]
                g["shape"] = mk.get("shape", g["shape"])
        label_rows += list(grouped.values())
    # ---------------- de-duplicate
    final = []
    sched_keys = {(int(r["mark"].rstrip("ABCDEFGH") or 0), r["dia"]) for r in schedule_rows}
    label_kind = {(int(r["mark"]), r["dia"]): (r["element"], r["member"]) for r in label_rows}
    for r in schedule_rows:
        k2 = (int(r["mark"].rstrip("ABCDEFGH") or 0), r["dia"])
        el, mem = label_kind.get(k2, (None, None))
        r["element"] = _element_from_name(r["member"], el or "detail") if r["member"] else (el or "detail")
        if not r["member"] and mem:
            r["member"] = mem
        final.append(r)
    seen = {}
    for r in label_rows:
        key = (int(r["mark"]), r["dia"])
        if r["dia"] not in standards.REBAR:
            warnings.append(f"Mark {r['mark']} ({r['type']}{r['dia']}, page {r['pages'][0]}) is not a standard bar size – left out of the BEME.")
            continue
        if key in sched_keys:
            merged.append(f"Mark {r['mark']} ({r['type']}{r['dia']}) on page {r['pages'][0]} is already in the bar schedule – counted once.")
            continue
        sig = (key, r["n_each"], r["spacing"], round((r["length"] or 0) / 50))
        if sig in seen:
            first = seen[sig]
            first["pages"] += r["pages"]
            merged.append(f"Mark {r['mark']} ({r['type']}{r['dia']}) repeats on page {r['pages'][0]} (also page {first['pages'][0]}) – counted once.")
            continue
        for other in seen.values():
            if (int(other["mark"]), other["dia"]) == key and other["pages"][0] != r["pages"][0]:
                warnings.append(f"Mark {r['mark']} ({r['type']}{r['dia']}) appears on pages {other['pages'][0]} and {r['pages'][0]} "
                                f"with different lengths ({other['length']} / {r['length']} mm) – both kept; delete one if they are the same bars.")
                break
        seen[sig] = r
        final.append(r)
    for r in final:
        r["total"] = int(r.get("n_members", 1)) * int(r.get("n_each", 1))
        r["kg"] = round(r["total"] * (r["length"] or 0) / 1000 * standards.bar_mass(r["dia"]), 2)
        if not r["length"]:
            warnings.append(f"Mark {r['mark']} ({r['type']}{r['dia']}, page {r['pages'][0]}): length not found – enter it in the reinforcement table.")
    for f in list(footings.values()) + list(columns.values()):
        if not f["count_found"]:
            warnings.append(f"{f['tag']} {f['a']}×{f['b']}: number of members not stated on page {f['page']} – check the count.")
    # ---------------- plan measurement
    plan_pages = [i for i in info if i["kind"] == "arch_plan" and i["include"]]
    def plan_rank(i):
        t = i["title"].upper()
        return (0 if "GROUND" in t else 1, i["page"])
    q, plan_page = None, None
    floors = {w for i in plan_pages for w in FLOOR_WORDS if w in i["title"].upper()}
    if plan_pages:
        plan_page = sorted(plan_pages, key=plan_rank)[0]["page"]
    else:
        lay = [i for i in info if i["include"] and i["kind"] in ("foundation", "slab", "beam") and "PLAN" in i["title"].upper()]
        if lay:
            plan_page = lay[0]["page"]
            warnings.append("No architectural floor plan found – building size measured from a structural layout plan.")
    if plan_page:
        pg = next(p for p in pages if p["page"] == plan_page)
        q = bt.takeoff(pg["dxf"], defaults=defaults)
        q["plan_page"] = plan_page
    else:
        warnings.append("No floor plan in this set – enter the building dimensions manually for walls, roof and finishes.")
    total_kg = sum(r["kg"] for r in final)
    by_el = defaultdict(float)
    for r in final:
        by_el[r.get("element", "detail")] += r["kg"]
    return {"pages": info, "plan_page": plan_page, "storeys_detected": max(len(floors), 1) if floors else None,
            "quantities": q, "rebar": final, "footings": list(footings.values()), "columns": list(columns.values()),
            "merged": merged, "warnings": warnings,
            "rebar_summary": {"total_kg": round(total_kg, 1), "by_element": {k: round(v, 1) for k, v in by_el.items()}},
            "kind_labels": KIND_LABEL}


def pages_from_upload(data: bytes, scales: dict | None = None) -> list[dict]:
    kind = converters.sniff(data)
    if kind == "pdf":
        return converters.pdf_document(data, scales=scales)
    # single DXF (or converted DWG): one "page"; text gathered for classification
    doc = dxf_engine.load(data)
    ex = dxf_engine.extract(doc)
    texts = [p for p in ex["prims"] if p["t"] == "text"]
    return [{"page": 1, "dxf": data, "paths": sum(1 for p in ex["prims"] if p["t"] != "text"), "texts": len(texts),
             "text": [t["s"] for t in texts], "text_items": [(t["p"][0], t["p"][1], t["h"], t["s"]) for t in texts],
             "scale": 1, "scale_detected": None}]
