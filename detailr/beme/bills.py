"""Bill of Engineering Measurement and Evaluation (BEME) builder.

Takes take-off quantities (from a DXF plan or entered manually) plus design
assumptions, produces measured bills (Nigerian BEME / SMM7–NRM2 style
descriptions), rate build-ups from a material price list, a general summary
and a schedule of materials (cement bags, sand, granite, blocks, rebar …).

DEFAULT PRICES are indicative for Nigeria, December 2026. Cement, 12 mm rebar
and 0.55 mm long-span sheets follow published market guides (Legit.ng /
Finelib, Oct–Dec 2026); all other prices are placeholders to be replaced with
current local quotations.
"""
from __future__ import annotations

import math
from copy import deepcopy

PRICES = {  # ₦ per unit (supply to site)
    "cement_bag": (12750, "bag (50 kg)", "Legit.ng Dec 2026: ₦11,500–₦13,500"),
    "sharp_sand_m3": (18400, "m³", "~₦230k per 20 t trip (Finelib Oct 2026)"),
    "granite_m3": (38000, "m³", "placeholder – confirm locally"),
    "laterite_m3": (6500, "m³", "placeholder"),
    "hardcore_m3": (12000, "m³", "placeholder"),
    "block_9in": (950, "nr", "placeholder – 450×225×225 sandcrete"),
    "block_6in": (800, "nr", "placeholder – 450×225×150 sandcrete"),
    "rebar_t": (950000, "tonne", "Finelib Oct 2026: ₦0.8–1.1m/t"),
    "binding_wire_kg": (2000, "kg", "placeholder"),
    "brc_mesh_m2": (3500, "m²", "placeholder – A142"),
    "dpm_m2": (450, "m²", "placeholder – 1000 g polythene"),
    "anti_termite_m2": (600, "m²", "placeholder"),
    "formwork_m2": (6000, "m²", "placeholder – materials + labour"),
    "longspan_m2": (6950, "m²", "Finelib Oct 2026: ₦5,800–8,100/m² (0.55 mm)"),
    "ridge_cap_m": (4500, "m", "placeholder"),
    "timber_2x4_m": (1100, "m", "placeholder – 50×100 hardwood"),
    "timber_2x6_m": (1650, "m", "placeholder – 50×150 hardwood"),
    "timber_2x3_m": (850, "m", "placeholder – 50×75 hardwood"),
    "fascia_m": (3500, "m", "placeholder – 25×225 board"),
    "ceiling_m2": (6500, "m²", "placeholder – PVC/board incl. noggins"),
    "floor_tile_m2": (9000, "m²", "placeholder – 600×600 ceramic"),
    "wall_tile_m2": (8500, "m²", "placeholder"),
    "emulsion_m2": (900, "m²", "placeholder – 2 coats incl. labour"),
    "texcote_m2": (1800, "m²", "placeholder – external textured coating"),
    "door_flush": (150000, "nr", "placeholder – flush door + frame + ironmongery"),
    "door_security": (450000, "nr", "placeholder – steel security door"),
    "window_alu_m2": (75000, "m²", "placeholder – aluminium sliding incl. glazing"),
    "labour_day": (12000, "man-day", "placeholder – skilled labour"),
}

MIXES = {  # parts cement:sand:aggregate (aggregate 0 for mortar); dry-volume factor
    "1:2:4": ((1, 2, 4), 1.54), "1:3:6": ((1, 3, 6), 1.54), "1:1.5:3": ((1, 1.5, 3), 1.54),
    "1:6 mortar": ((1, 6, 0), 1.33), "1:4 mortar": ((1, 4, 0), 1.33), "1:3 screed": ((1, 3, 0), 1.33),
}
CEMENT_DENSITY = 1440  # kg/m³

DEFAULTS = {
    "storeys": 1, "wall_height": 3.0, "door_height": 2.1, "window_height": 1.2,
    "found_width": 0.675, "found_depth": 0.9, "strip_thickness": 0.225, "blinding": 0.05,
    "dpc_height": 0.15, "fill_depth": 0.45, "slab_thickness": 0.15, "slab_mix": "1:2:4",
    "found_mix": "1:2:4", "column_size": 0.225, "columns": None, "lintel_depth": 0.225,
    "ring_beam_depth": 0.45, "roof_pitch": 25.0, "overhang": 0.6, "roof_type": "hip",
    "floor_finish": "tiles", "ceiling": True, "plaster_thk": 0.012, "screed_thk": 0.025,
    "rebar_col_kgm3": 160, "rebar_beam_kgm3": 130, "rebar_slab_kgm3": 85, "rebar_found_kgm3": 50,
    "labour_pct": 30.0, "overhead_profit_pct": 15.0, "waste_pct": 5.0,
    "prelim_pct": 5.0, "contingency_pct": 5.0, "vat_pct": 7.5, "services_per_m2": 25000.0,
    "external_works_sum": 0.0, "security_doors": 1, "reinforced_strip": False,
    "upper_floor_slab": 0.15, "pad_depth": 1.2, "title": "Proposed bungalow", "client": "", "location": "Ilorin, Kwara State",
}


def mix_materials(mix: str, wet_m3: float) -> dict:
    (c, s, a), f = MIXES[mix]
    tot = c + s + a
    dry = wet_m3 * f
    cement_kg = dry * c / tot * CEMENT_DENSITY
    return {"cement_bags": cement_kg / 50, "sand_m3": dry * s / tot, "granite_m3": dry * a / tot}


class _Bill:
    def __init__(self, no, title):
        self.no, self.title, self.items = no, title, []

    def add(self, desc, unit, qty, rate, code="", note=""):
        if qty is None or qty <= 0:
            return
        self.items.append({"item": f"{self.no}.{len(self.items) + 1:02d}", "desc": desc, "unit": unit,
                           "qty": round(qty, 2), "rate": round(rate, 2), "amount": round(qty * rate, 2),
                           "code": code, "note": note})

    def total(self):
        return round(sum(i["amount"] for i in self.items), 2)

    def to_dict(self):
        return {"no": self.no, "title": self.title, "items": self.items, "total": self.total()}


def build_beme(q: dict, params: dict | None = None, prices: dict | None = None) -> dict:
    p = deepcopy(DEFAULTS); p.update({k: v for k, v in (params or {}).items() if v is not None and v != ""})
    pr = {k: v[0] for k, v in PRICES.items()}
    pr.update({k: float(v) for k, v in (prices or {}).items() if k in pr})
    lab = 1 + float(p["labour_pct"]) / 100
    ohp = 1 + float(p["overhead_profit_pct"]) / 100
    waste = 1 + float(p["waste_pct"]) / 100
    mats = {"cement_bags": 0.0, "sand_m3": 0.0, "granite_m3": 0.0, "blocks_9in": 0, "blocks_6in": 0,
            "rebar_kg": 0.0, "binding_wire_kg": 0.0, "laterite_m3": 0.0, "longspan_m2": 0.0,
            "timber_2x4_m": 0.0, "timber_2x6_m": 0.0, "timber_2x3_m": 0.0, "brc_mesh_m2": 0.0,
            "formwork_m2": 0.0, "paint_litres": 0.0, "tiles_m2": 0.0, "ceiling_m2": 0.0}

    def conc_rate(mix):
        m = mix_materials(mix, 1.0)
        return (m["cement_bags"] * pr["cement_bag"] + m["sand_m3"] * pr["sharp_sand_m3"] +
                m["granite_m3"] * pr["granite_m3"]) * waste * lab * ohp

    def take_conc(mix, vol):
        m = mix_materials(mix, vol * waste)
        for kk in ("cement_bags", "sand_m3", "granite_m3"):
            mats[kk] += m[kk]

    rebar_rate = (pr["rebar_t"] / 1000 + 0.01 * pr["binding_wire_kg"]) * waste * lab * ohp
    st = q.get("structural") or {}
    srebar = [r for r in st.get("rebar", []) if r.get("include", True) and float(r.get("kg") or 0) > 0]
    measured = {}
    for r in srebar:
        measured.setdefault(r.get("element", "detail"), []).append(r)
    rebar_by_dia = {}
    EL_NAME = {"foundation": "foundations", "column": "columns", "beam": "beams and lintels", "slab": "slabs",
               "stair": "staircase", "detail": "structural members"}

    def measured_items(bill, element):
        rows = measured.get(element, [])
        by = {}
        for r in rows:
            key = (r.get("type", "Y"), int(r["dia"]))
            by[key] = by.get(key, 0) + float(r["kg"])
        for (g, d), kg in sorted(by.items(), key=lambda kv: kv[0][1]):
            kind = "mild steel" if g == "R" else "high yield"
            bill.add(f"{g}{d} {kind} bar reinforcement in {EL_NAME.get(element, element)} – cut, bent and fixed "
                     f"(measured from bar schedules/drawings)", "kg", kg, rebar_rate)
            mats["rebar_kg"] += kg
            rebar_by_dia[d] = rebar_by_dia.get(d, 0) + kg
        return sum(by.values())
    storeys = int(p["storeys"])
    H = float(p["wall_height"])
    t_e = q.get("external_wall_thickness_mm", 225) / 1000
    t_i = q.get("internal_wall_thickness_mm", 150) / 1000
    Le, Li = q["external_wall_centreline_m"], q["internal_wall_centreline_m"]
    GFA = q["gross_floor_area_m2"]
    NFA = q.get("net_floor_area_m2", GFA * 0.85)
    perim = q["external_perimeter_m"]
    openings = q.get("openings", {})
    doors = [(v["width"] / 1000, v["count"], v.get("external", 0)) for v in openings.values() if v.get("type") == "door"]
    wins = [(v["width"] / 1000, v["count"]) for v in openings.values() if v.get("type") == "window"]
    door_area = sum(w * float(p["door_height"]) * n for w, n, _ in doors)
    win_area = sum(w * float(p["window_height"]) * n for w, n in wins)
    ext_open = sum(w * float(p["door_height"]) * e for w, n, e in doors) + win_area
    int_open = door_area - sum(w * float(p["door_height"]) * e for w, n, e in doors)

    bills = []
    # ---------------------------------------------------------------- 2 substructure
    b = _Bill(2, "SUBSTRUCTURE")
    site = (math.sqrt(GFA) + 4) ** 2
    b.add("Clear site of all bushes, shrubs and dispose; remove top soil average 150 mm deep", "m²", site,
          0.15 * pr["labour_day"] / 4 * ohp)
    b.add("Set out building", "item", 1, 2 * pr["labour_day"] * ohp)
    trench = (Le + Li) * float(p["found_width"]) * float(p["found_depth"])
    b.add(f"Excavate foundation trench not exceeding {p['found_depth']} m deep, "
          f"{p['found_width']*1000:.0f} mm wide, and get out", "m³", trench, pr["labour_day"] / 1.5 * ohp)
    b.add("Level and compact bottom of excavation to receive concrete", "m²", (Le + Li) * float(p["found_width"]),
          pr["labour_day"] / 40 * ohp)
    blind = (Le + Li) * float(p["found_width"]) * float(p["blinding"])
    b.add(f"Plain concrete (1:3:6) blinding {p['blinding']*1000:.0f} mm thick under strip footings", "m³", blind,
          conc_rate("1:3:6"))
    take_conc("1:3:6", blind)
    strip = (Le + Li) * float(p["found_width"]) * float(p["strip_thickness"])
    b.add(f"{'Reinforced' if p['reinforced_strip'] else 'Plain'} in-situ concrete ({p['found_mix']}) in strip foundation "
          f"{p['found_width']*1000:.0f}×{p['strip_thickness']*1000:.0f} mm", "m³", strip, conc_rate(p["found_mix"]))
    take_conc(p["found_mix"], strip)
    if p["reinforced_strip"]:
        kg = strip * float(p["rebar_found_kgm3"])
        b.add("High-yield reinforcement to BS 4449 in strip footings (cut, bent, fixed)", "kg", kg, rebar_rate)
        mats["rebar_kg"] += kg
    h_sub = float(p["found_depth"]) - float(p["strip_thickness"]) + float(p["dpc_height"])
    sub_wall = (Le + Li) * h_sub
    blk_rate = (10 * pr["block_9in"] + 0.02 * mix_materials("1:6 mortar", 1)["cement_bags"] * pr["cement_bag"]
                + 0.02 * 1.14 * pr["sharp_sand_m3"]) * waste * lab * ohp
    fill_rate = 0.04 * conc_rate("1:3:6")
    b.add("225 mm sandcrete block wall in cement-sand (1:6) mortar below DPC, cavities filled with 1:3:6 concrete",
          "m²", sub_wall, blk_rate + fill_rate)
    mats["blocks_9in"] += sub_wall * 10 * waste
    mm = mix_materials("1:6 mortar", sub_wall * 0.02 * waste)
    for kk in ("cement_bags", "sand_m3"):
        mats[kk] += mm[kk]
    take_conc("1:3:6", sub_wall * 0.04)
    pad_v = 0.0
    for f in st.get("footings", []):
        if not f.get("include", True):
            continue
        a, bb, c, n = float(f["a"]) / 1000, float(f["b"]) / 1000, float(f.get("c") or 450) / 1000, int(f.get("n") or 1)
        dep = float(p.get("pad_depth", 1.2))
        b.add(f"Excavate for pad footing {f['tag']} ({n} No.) not exceeding {dep} m deep", "m³", n * (a + 0.6) * (bb + 0.6) * dep,
              pr["labour_day"] / 1.5 * ohp)
        b.add(f"Plain concrete (1:3:6) blinding 50 mm under pad footing {f['tag']}", "m³", n * a * bb * 0.05, conc_rate("1:3:6"))
        take_conc("1:3:6", n * a * bb * 0.05)
        v = n * a * bb * c
        pad_v += v
        b.add(f"Reinforced concrete (1:2:4) in pad footing {f['tag']} {f['a']}×{f['b']}×{int(c*1000)} mm ({n} No.)", "m³", v,
              conc_rate("1:2:4"))
        take_conc("1:2:4", v)
        b.add(f"Formwork to sides of pad footing {f['tag']}", "m²", n * 2 * (a + bb) * c, pr["formwork_m2"] * ohp)
        mats["formwork_m2"] += n * 2 * (a + bb) * c
    if measured.get("foundation"):
        measured_items(b, "foundation")
    elif pad_v:
        kg = pad_v * float(p["rebar_found_kgm3"]) * 1.6
        b.add("High-yield reinforcement in pad footings (estimated – no bar schedule found)", "kg", kg, rebar_rate)
        mats["rebar_kg"] += kg
    back = trench - strip - blind - (Le * t_e + Li * t_i) * (float(p["found_depth"]) - float(p["strip_thickness"]))
    b.add("Return, fill and ram selected excavated material around foundation", "m³", max(back, 0), pr["labour_day"] / 3 * ohp)
    infill = NFA * float(p["fill_depth"])
    b.add(f"Approved laterite filling in layers, well compacted, to make up levels (avg {p['fill_depth']*1000:.0f} mm)",
          "m³", infill, pr["laterite_m3"] * 1.25 * lab * ohp)
    mats["laterite_m3"] += infill * 1.25
    b.add("Anti-termite treatment to surfaces of filling (approved chemical)", "m²", GFA, pr["anti_termite_m2"] * ohp)
    b.add("1000-gauge polythene damp-proof membrane laid with 150 mm laps", "m²", GFA, pr["dpm_m2"] * 1.1 * lab * ohp)
    slab = GFA * float(p["slab_thickness"])
    b.add(f"In-situ concrete ({p['slab_mix']}) {p['slab_thickness']*1000:.0f} mm ground floor slab", "m³", slab,
          conc_rate(p["slab_mix"]))
    take_conc(p["slab_mix"], slab)
    b.add("A142 BRC fabric reinforcement in ground slab, 150 mm laps", "m²", GFA * 1.1, pr["brc_mesh_m2"] * lab * ohp)
    mats["brc_mesh_m2"] += GFA * 1.1
    bills.append(b)

    # ---------------------------------------------------------------- 3 frame
    b = _Bill(3, "REINFORCED CONCRETE FRAME (COLUMNS, LINTELS, BEAMS)")
    ncol = int(p["columns"] or q.get("columns", {}).get("count") or max(4, round(Le / 3.5)))
    cs = float(p["column_size"])
    scols = [c for c in st.get("columns", []) if c.get("include", True)]
    if scols:
        col_v, fw_col, ncol = 0.0, 0.0, 0
        for c in scols:
            a, bb, n = float(c["a"]) / 1000, float(c["b"]) / 1000, int(c.get("n") or 1)
            hh = float(c["h"]) / 1000 if c.get("h") else (H + 0.6) * storeys
            v = n * a * bb * hh
            col_v += v; fw_col += n * 2 * (a + bb) * hh; ncol += n
            b.add(f"Reinforced concrete (1:2:4) in column {c['tag']} {c['a']}×{c['b']} mm ({n} No. × {hh:.2f} m, from drawings)",
                  "m³", v, conc_rate("1:2:4"))
        take_conc("1:2:4", col_v)
    else:
        col_v = ncol * cs * cs * (H + 0.6) * storeys
        fw_col = ncol * 4 * cs * (H + 0.6) * storeys
        b.add(f"Reinforced concrete (1:2:4) in columns {cs*1000:.0f}×{cs*1000:.0f} mm ({ncol} No. per floor)", "m³", col_v,
              conc_rate("1:2:4"))
        take_conc("1:2:4", col_v)
    lint_v = (Le * t_e + Li * t_i) * float(p["lintel_depth"]) * storeys
    b.add(f"Reinforced concrete (1:2:4) in continuous lintel band {p['lintel_depth']*1000:.0f} mm deep", "m³", lint_v,
          conc_rate("1:2:4"))
    take_conc("1:2:4", lint_v)
    sbeams = [x for x in st.get("beams", []) if x.get("include", True)]
    if sbeams:
        ring_v = 0.0
        for x in sbeams:
            v = float(x["length_m"]) * float(x["b"]) / 1000 * float(x["h"]) / 1000
            ring_v += v
            b.add(f"Reinforced concrete (1:2:4) in {x['tag'].lower()} {x['b']}×{x['h']} mm, {x['length_m']} m run (from drawings)",
                  "m³", v, conc_rate("1:2:4"))
        take_conc("1:2:4", ring_v)
        fw_beams = sum(float(x["length_m"]) * (2 * float(x["h"]) + float(x["b"])) / 1000 for x in sbeams)
    else:
        fw_beams = None
        ring_v = Le * t_e * float(p["ring_beam_depth"])
        b.add(f"Reinforced concrete (1:2:4) in roof ring beam {t_e*1000:.0f}×{p['ring_beam_depth']*1000:.0f} mm", "m³",
              ring_v, conc_rate("1:2:4"))
        take_conc("1:2:4", ring_v)
    if measured.get("column"):
        measured_items(b, "column")
    else:
        kg = col_v * float(p["rebar_col_kgm3"])
        b.add(f"High-yield and mild-steel reinforcement in columns (estimated at {p['rebar_col_kgm3']} kg/m³)", "kg", kg, rebar_rate)
        mats["rebar_kg"] += kg
    if measured.get("beam"):
        measured_items(b, "beam")
    else:
        kg = (lint_v + ring_v) * float(p["rebar_beam_kgm3"])
        b.add(f"High-yield and mild-steel reinforcement in lintels and beams (estimated at {p['rebar_beam_kgm3']} kg/m³)", "kg", kg, rebar_rate)
        mats["rebar_kg"] += kg
    for el in (("stair", "detail") if storeys > 1 else ("slab", "stair", "detail")):
        if measured.get(el):
            measured_items(b, el)
    fw = fw_col + (Le + Li) * 2 * float(p["lintel_depth"]) * storeys + (fw_beams if fw_beams is not None else Le * (2 * float(p["ring_beam_depth"]) + t_e))
    b.add("Sawn formwork to sides and soffits of columns, lintels and beams", "m²", fw, pr["formwork_m2"] * ohp)
    mats["formwork_m2"] += fw
    bills.append(b)

    if storeys > 1:
        b = _Bill(4, "UPPER FLOORS")
        sslabs = [x for x in st.get("slabs", []) if x.get("include", True)]
        if sslabs:
            sl = sum(float(x["area"]) * float(x["d"]) / 1000 for x in sslabs)
            sarea = sum(float(x["area"]) for x in sslabs)
            b.add(f"Reinforced concrete (1:2:4) suspended slab {sslabs[0]['d']} mm thick, {sarea:.0f} m² (panels measured from drawings)",
                  "m³", sl, conc_rate("1:2:4"))
        else:
            sl = GFA * float(p["upper_floor_slab"]) * (storeys - 1)
            sarea = GFA * (storeys - 1)
            b.add(f"Reinforced concrete (1:2:4) suspended floor slab {p['upper_floor_slab']*1000:.0f} mm thick", "m³", sl,
                  conc_rate("1:2:4"))
        take_conc("1:2:4", sl)
        if measured.get("slab"):
            measured_items(b, "slab")
        else:
            kg = sl * float(p["rebar_slab_kgm3"])
            b.add(f"High-yield reinforcement in suspended slabs (estimated at {p['rebar_slab_kgm3']} kg/m³)", "kg", kg, rebar_rate)
            mats["rebar_kg"] += kg
        b.add("Formwork to soffit of suspended slab incl. props", "m²", sarea, pr["formwork_m2"] * ohp)
        mats["formwork_m2"] += sarea
        bills.append(b)

    # ---------------------------------------------------------------- 5 roof
    b = _Bill(5, "ROOF")
    side = math.sqrt(GFA)
    L_b, W_b = (perim / 4 + side / 2), (perim / 4 - side / 2) if perim / 4 > side / 2 else side
    # approximate rectangle from area & perimeter
    s_ = perim / 2
    disc = max(s_ * s_ - 4 * GFA, 0)
    L_b = (s_ + math.sqrt(disc)) / 2; W_b = GFA / L_b
    o = float(p["overhang"])
    pitch = math.radians(float(p["roof_pitch"]))
    plan = (L_b + 2 * o) * (W_b + 2 * o)
    roof_area = plan / math.cos(pitch)
    rafter_len = ((W_b + 2 * o) / 2) / math.cos(pitch)
    n_rafters = math.ceil((L_b + 2 * o) / 0.6 + 1) * 2
    purlin_rows = math.ceil(rafter_len / 0.9) + 1
    purlin_len = purlin_rows * 2 * (L_b + 2 * o)
    ridge = max(L_b - W_b, 0) + (0 if p["roof_type"] == "hip" else 0) if p["roof_type"] == "hip" else L_b + 2 * o
    hips = 4 * math.hypot(W_b / 2 + o, W_b / 2 + o) / math.cos(pitch) * 0.8 if p["roof_type"] == "hip" else 0
    wall_plate = perim
    b.add("50×100 mm sawn hardwood rafters at 600 mm centres (treated)", "m", n_rafters * rafter_len, pr["timber_2x4_m"] * lab * ohp)
    b.add("50×75 mm sawn hardwood purlins/battens at 900 mm centres", "m", purlin_len, pr["timber_2x3_m"] * lab * ohp)
    b.add("50×150 mm hardwood wall plate bolted to ring beam", "m", wall_plate, pr["timber_2x6_m"] * lab * ohp)
    tie = math.ceil(L_b / 1.2) * (W_b + 2 * o)
    b.add("50×150 mm hardwood tie beams / king posts / struts", "m", tie * 1.6, pr["timber_2x6_m"] * lab * ohp)
    mats["timber_2x4_m"] += n_rafters * rafter_len * waste
    mats["timber_2x3_m"] += purlin_len * waste
    mats["timber_2x6_m"] += (wall_plate + tie * 1.6) * waste
    b.add(f"0.55 mm long-span aluminium roofing sheets fixed to purlins incl. laps (pitch {p['roof_pitch']}°)", "m²",
          roof_area * 1.08, pr["longspan_m2"] * lab * ohp)
    mats["longspan_m2"] += roof_area * 1.08
    b.add("Aluminium ridge / hip cap", "m", ridge + hips, pr["ridge_cap_m"] * lab * ohp)
    b.add("25×225 mm fascia board, painted", "m", 2 * (L_b + W_b + 4 * o), pr["fascia_m"] * lab * ohp)
    if p["ceiling"]:
        ceil = NFA + perim * o
        b.add("Ceiling boards (PVC/approved) on 50×50 mm noggins incl. eaves soffit", "m²", ceil, pr["ceiling_m2"] * lab * ohp)
        mats["ceiling_m2"] += ceil
    bills.append(b)

    # ---------------------------------------------------------------- 6 walls
    b = _Bill(6, "BLOCKWORK")
    ext_wall = Le * H * storeys - ext_open * storeys
    int_wall = Li * H * storeys - int_open * storeys
    b.add("225 mm hollow sandcrete block walling in cement-sand (1:6) mortar (external)", "m²", ext_wall, blk_rate)
    blk6 = (10 * pr["block_6in"] + 0.015 * mix_materials("1:6 mortar", 1)["cement_bags"] * pr["cement_bag"]
            + 0.015 * 1.14 * pr["sharp_sand_m3"]) * waste * lab * ohp
    b.add("150 mm hollow sandcrete block walling in cement-sand (1:6) mortar (internal partitions)", "m²", int_wall, blk6)
    mats["blocks_9in"] += ext_wall * 10 * waste
    mats["blocks_6in"] += int_wall * 10 * waste
    for vol in (ext_wall * 0.02, int_wall * 0.015):
        mm = mix_materials("1:6 mortar", vol * waste)
        mats["cement_bags"] += mm["cement_bags"]; mats["sand_m3"] += mm["sand_m3"]
    bills.append(b)

    # ---------------------------------------------------------------- 7 doors & windows
    b = _Bill(7, "DOORS AND WINDOWS")
    sec = int(p["security_doors"])
    for w, n, e in doors:
        ns = min(sec, e) if w >= 1.0 or e else 0
        if ns:
            b.add(f"Steel security door {w*1000:.0f}×{p['door_height']*1000:.0f} mm with frame and locks", "nr", ns, pr["door_security"] * ohp)
            sec -= ns
        if n - ns > 0:
            b.add(f"Flush panel door {w*1000:.0f}×{p['door_height']*1000:.0f} mm with hardwood frame and ironmongery",
                  "nr", n - ns, pr["door_flush"] * ohp)
    for w, n in wins:
        a = w * float(p["window_height"])
        b.add(f"Aluminium sliding window {w*1000:.0f}×{p['window_height']*1000:.0f} mm with 5 mm glazing and burglary proof",
              "nr", n * storeys, pr["window_alu_m2"] * a * ohp)
    bills.append(b)

    # ---------------------------------------------------------------- 8 finishes
    b = _Bill(8, "FINISHES")
    plaster_int = (Le * H * storeys - ext_open * storeys) + 2 * int_wall
    render_ext = (Le + 4 * t_e) * (H * storeys + float(p["dpc_height"])) - ext_open * storeys
    pl_rate = (mix_materials("1:4 mortar", float(p["plaster_thk"]))["cement_bags"] * pr["cement_bag"]
               + mix_materials("1:4 mortar", float(p["plaster_thk"]))["sand_m3"] * pr["sharp_sand_m3"]) * waste * (lab + 0.2) * ohp
    b.add(f"{p['plaster_thk']*1000:.0f} mm cement-sand (1:4) plaster to internal walls", "m²", plaster_int, pl_rate)
    b.add(f"{p['plaster_thk']*1000:.0f} mm cement-sand (1:4) rendering to external walls", "m²", render_ext, pl_rate * 1.1)
    for vol in ((plaster_int + render_ext) * float(p["plaster_thk"]),):
        mm = mix_materials("1:4 mortar", vol * waste)
        mats["cement_bags"] += mm["cement_bags"]; mats["sand_m3"] += mm["sand_m3"]
    floor = NFA * storeys
    sc_rate = (mix_materials("1:3 screed", float(p["screed_thk"]))["cement_bags"] * pr["cement_bag"]
               + mix_materials("1:3 screed", float(p["screed_thk"]))["sand_m3"] * pr["sharp_sand_m3"]) * waste * lab * ohp
    b.add(f"{p['screed_thk']*1000:.0f} mm cement-sand (1:3) floor screed", "m²", floor, sc_rate)
    mm = mix_materials("1:3 screed", floor * float(p["screed_thk"]) * waste)
    mats["cement_bags"] += mm["cement_bags"]; mats["sand_m3"] += mm["sand_m3"]
    if p["floor_finish"] == "tiles":
        b.add("600×600 mm ceramic floor tiles bedded in adhesive, grouted", "m²", floor, pr["floor_tile_m2"] * lab * ohp)
        skirt = sum(r["perimeter"] for r in q.get("rooms", [])) or (Le + 2 * Li)
        b.add("100 mm ceramic tile skirting", "m", skirt * storeys, pr["floor_tile_m2"] * 0.12 * lab * ohp)
        mats["tiles_m2"] += floor * waste
    b.add("Two coats emulsion paint on internal plastered walls (and ceilings)", "m²", plaster_int + (NFA if p["ceiling"] else 0),
          pr["emulsion_m2"] * ohp)
    b.add("Textured weather-resistant coating (Texcote or similar) to external walls", "m²", render_ext, pr["texcote_m2"] * ohp)
    mats["paint_litres"] += (plaster_int + NFA) * 0.25 + render_ext * 0.6
    bills.append(b)

    # ---------------------------------------------------------------- 9 services & external works
    b = _Bill(9, "SERVICES AND EXTERNAL WORKS (PROVISIONAL)")
    sv = float(p["services_per_m2"]) * GFA * storeys
    b.add("Provisional sum: electrical installation (wiring, fittings, distribution board)", "sum", 1, sv * 0.55)
    b.add("Provisional sum: plumbing, sanitary fittings, septic tank & soakaway", "sum", 1, sv * 0.45)
    if float(p["external_works_sum"]):
        b.add("Provisional sum: external works (fence, gate, paving, drainage)", "sum", 1, float(p["external_works_sum"]))
    bills.append(b)

    measured = sum(x.total() for x in bills)
    pre = _Bill(1, "PRELIMINARIES")
    pre.add(f"Preliminaries: site establishment, insurances, temporary works, supervision ({p['prelim_pct']}% of measured work)",
            "item", 1, measured * float(p["prelim_pct"]) / 100)
    bills.insert(0, pre)
    sub = sum(x.total() for x in bills)
    cont = sub * float(p["contingency_pct"]) / 100
    vat = (sub + cont) * float(p["vat_pct"]) / 100
    total = sub + cont + vat
    rebar_t = mats["rebar_kg"] / 1000
    mats["binding_wire_kg"] = mats["rebar_kg"] * 0.01
    schedule = [
        ("Cement (50 kg bags)", math.ceil(mats["cement_bags"]), "bags", pr["cement_bag"]),
        ("Sharp sand", round(mats["sand_m3"], 1), "m³", pr["sharp_sand_m3"]),
        ("  – equivalent 20 t tipper trips", math.ceil(mats["sand_m3"] / 12.5), "trips", None),
        ("Granite 20 mm", round(mats["granite_m3"], 1), "m³", pr["granite_m3"]),
        ("  – equivalent tonnes (1.6 t/m³)", round(mats["granite_m3"] * 1.6, 1), "t", None),
        ("Sandcrete blocks 225 mm (9\")", math.ceil(mats["blocks_9in"]), "nr", pr["block_9in"]),
        ("Sandcrete blocks 150 mm (6\")", math.ceil(mats["blocks_6in"]), "nr", pr["block_6in"]),
        ("Reinforcement bars (Y/R)", round(rebar_t, 3), "t", pr["rebar_t"]),
        *([(f"  – Ø{d} mm (measured {kg:,.0f} kg)", math.ceil(kg / (12 * d * d / 162.2)), "lengths (12 m)", None)
           for d, kg in sorted(rebar_by_dia.items())] +
          ([("  – remainder estimated, Y12/Y16 mix", math.ceil((rebar_t * 1000 - sum(rebar_by_dia.values())) / (12 * 1.2)), "lengths (12 m)", None)]
           if rebar_t * 1000 - sum(rebar_by_dia.values()) > 1 else []) if rebar_by_dia else
          [("  – Y16 main bars (approx. 55%)", math.ceil(rebar_t * 0.55 * 1000 / (12 * 1.58)), "lengths (12 m)", None),
           ("  – Y12 bars (approx. 25%)", math.ceil(rebar_t * 0.25 * 1000 / (12 * 0.888)), "lengths (12 m)", None),
           ("  – R8/Y8 links (approx. 20%)", math.ceil(rebar_t * 0.20 * 1000 / (12 * 0.395)), "lengths (12 m)", None)]),
        ("Binding wire", round(mats["binding_wire_kg"], 1), "kg", pr["binding_wire_kg"]),
        ("BRC mesh A142", round(mats["brc_mesh_m2"], 1), "m²", pr["brc_mesh_m2"]),
        ("Laterite filling", round(mats["laterite_m3"], 1), "m³", pr["laterite_m3"]),
        ("Long-span sheets 0.55 mm", round(mats["longspan_m2"], 1), "m²", pr["longspan_m2"]),
        ("Timber 50×100 (2\"×4\")", math.ceil(mats["timber_2x4_m"] / 3.66), "lengths (12 ft)", pr["timber_2x4_m"] * 3.66),
        ("Timber 50×75 (2\"×3\")", math.ceil(mats["timber_2x3_m"] / 3.66), "lengths (12 ft)", pr["timber_2x3_m"] * 3.66),
        ("Timber 50×150 (2\"×6\")", math.ceil(mats["timber_2x6_m"] / 3.66), "lengths (12 ft)", pr["timber_2x6_m"] * 3.66),
        ("Formwork (area)", round(mats["formwork_m2"], 1), "m²", None),
        ("Floor tiles", round(mats["tiles_m2"], 1), "m²", pr["floor_tile_m2"]),
        ("Ceiling boards", round(mats["ceiling_m2"], 1), "m²", pr["ceiling_m2"]),
        ("Paint (emulsion + texcote)", math.ceil(mats["paint_litres"]), "litres", None),
    ]
    sched = [{"material": n, "qty": qv, "unit": u, "rate": r, "amount": round(qv * r, 2) if r else None}
             for n, qv, u, r in schedule]
    return {
        "title": p["title"], "client": p["client"], "location": p["location"],
        "params": p, "quantities": {k: v for k, v in q.items() if k not in ("prims", "opening_list", "layers", "source", "outline", "extents", "structural")},
        "structural_used": {"rebar_rows": len(srebar), "rebar_kg_measured": round(sum(float(r["kg"]) for r in srebar), 1), "footings": len(st.get("footings", [])), "columns": len(st.get("columns", [])), "beams": len(st.get("beams", [])), "slabs": len(st.get("slabs", []))},
        "bills": [x.to_dict() for x in bills],
        "summary": {"bills": [{"no": x.no, "title": x.title, "total": x.total()} for x in bills],
                    "subtotal": round(sub, 2), "contingency": round(cont, 2), "vat": round(vat, 2),
                    "total": round(total, 2), "cost_per_m2": round(total / max(GFA * storeys, 1), 2),
                    "contingency_pct": p["contingency_pct"], "vat_pct": p["vat_pct"]},
        "materials": sched,
        "prices": {k: {"rate": pr[k], "unit": v[1], "source": v[2]} for k, v in PRICES.items()},
    }


def manual_quantities(length=12.0, width=10.0, internal_walls=25.0, doors=6, windows=9, door_w=0.9, win_w=1.2,
                      ext_t=225, int_t=150, columns=8, rooms=None):
    """Quantities for a rectangular building entered by hand (no DXF)."""
    perim = 2 * (length + width)
    return {"gross_floor_area_m2": length * width, "net_floor_area_m2": round(length * width * 0.86, 2),
            "external_perimeter_m": perim, "external_wall_centreline_m": perim - 4 * ext_t / 1000,
            "internal_wall_centreline_m": internal_walls, "external_wall_thickness_mm": ext_t,
            "internal_wall_thickness_mm": int_t, "rooms": rooms or [],
            "openings": {f"door-{int(door_w*1000)}": {"type": "door", "width": door_w * 1000, "count": doors, "external": 1},
                         f"window-{int(win_w*1000)}": {"type": "window", "width": win_w * 1000, "count": windows, "external": windows}},
            "columns": {"count": columns, "sizes": []}}
