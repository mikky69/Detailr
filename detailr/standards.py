"""Design-code and drawing-standard parameters.

Two code families are supported throughout Detailr:

* ``"BS"`` – British Standards: BS 8110-1:1997, BS 5950-1:2000, BS 5268-2:2002,
  BS 5950-3.1, BS 8666:2020, BS 8004, BS 6399, BS 1192 / BS 8888 drawing practice.
* ``"EC"`` – Eurocodes with UK National Annex values: EN 1990, EN 1991,
  EN 1992-1-1, EN 1993-1-1/-1-3/-1-8, EN 1994-1-1, EN 1995-1-1, EN 1997-1.
"""
from __future__ import annotations

CODES = {
    "BS": {
        "label": "British Standards (BS 8110 / BS 5950 / BS 5268)",
        "concrete": "BS 8110-1:1997", "steel": "BS 5950-1:2000", "timber": "BS 5268-2:2002",
        "composite": "BS 5950-3.1:1990", "bending": "BS 8666:2020", "foundation": "BS 8004:2015",
        "loads": "BS 6399", "drawing": "BS 1192 / BS EN ISO 3098 / BS 8888",
    },
    "EC": {
        "label": "Eurocodes + UK NA (EN 1992 / EN 1993 / EN 1995)",
        "concrete": "BS EN 1992-1-1:2004+A1", "steel": "BS EN 1993-1-1:2005+A1",
        "timber": "BS EN 1995-1-1:2004+A2", "composite": "BS EN 1994-1-1:2004",
        "bending": "BS 8666:2020 / EN 1992 8.3", "foundation": "BS EN 1997-1:2004",
        "loads": "BS EN 1990 / BS EN 1991", "drawing": "BS EN ISO 7519 / ISO 3766 / ISO 3098",
    },
}


def code(c: str) -> str:
    c = (c or "BS").upper()
    if c.startswith("E"):
        return "EC"
    return "BS"


# ---------------------------------------------------------------- loads
LOAD_COMBOS = {
    "BS": [
        {"name": "ULS 1.4G+1.6Q", "G": 1.4, "Q": 1.6, "W": 0.0},
        {"name": "ULS 1.2(G+Q+W)", "G": 1.2, "Q": 1.2, "W": 1.2},
        {"name": "ULS 1.4G+1.4W", "G": 1.4, "Q": 0.0, "W": 1.4},
        {"name": "ULS 1.0G+1.4W (uplift)", "G": 1.0, "Q": 0.0, "W": 1.4},
        {"name": "SLS G+Q", "G": 1.0, "Q": 1.0, "W": 0.0, "sls": True},
    ],
    "EC": [
        {"name": "ULS 1.35G+1.5Q (6.10)", "G": 1.35, "Q": 1.5, "W": 0.0},
        {"name": "ULS 1.35G+1.5Q+0.75W", "G": 1.35, "Q": 1.5, "W": 0.75},
        {"name": "ULS 1.35G+1.5W+1.05Q", "G": 1.35, "Q": 1.05, "W": 1.5},
        {"name": "ULS 1.0G+1.5W (uplift)", "G": 1.0, "Q": 0.0, "W": 1.5},
        {"name": "SLS G+Q", "G": 1.0, "Q": 1.0, "W": 0.0, "sls": True},
    ],
}

# ---------------------------------------------------------------- steel
STEEL_GRADES = {"S275": [(16, 275), (40, 265), (63, 255), (80, 245), (100, 235)],
                "S355": [(16, 355), (40, 345), (63, 335), (80, 325), (100, 315)],
                "S235": [(16, 235), (40, 225), (63, 215), (100, 205)]}
STEEL_FU = {"S235": 360, "S275": 410, "S355": 470}
E_STEEL = 205000.0  # BS 5950 (EC3 uses 210000)


def steel_fy(grade: str, t: float, family: str = "BS") -> float:
    tbl = STEEL_GRADES.get(grade.upper(), STEEL_GRADES["S275"])
    for lim, fy in tbl:
        if t <= lim:
            if family == "EC" and lim > 16:
                # EN 10025-2: steps at 16 / 40 / 63 mm – same table
                return fy
            return fy
    return tbl[-1][1]


def steel_E(family: str) -> float:
    return 205000.0 if family == "BS" else 210000.0


# ---------------------------------------------------------------- concrete
CONCRETE_GRADES = {  # name: (fck cylinder, fcu cube)
    "C16/20": (16, 20), "C20/25": (20, 25), "C25/30": (25, 30), "C28/35": (28, 35), "C30/37": (30, 37),
    "C32/40": (32, 40), "C35/45": (35, 45), "C40/50": (40, 50), "C45/55": (45, 55), "C50/60": (50, 60),
}


def concrete(grade: str) -> dict:
    fck, fcu = CONCRETE_GRADES.get(grade, (25, 30))
    fcm = fck + 8
    return {"grade": grade, "fck": fck, "fcu": fcu, "fcm": fcm,
            "fctm": 0.30 * fck ** (2 / 3), "Ecm": 22000 * (fcm / 10) ** 0.3}


REBAR = {6: 28.3, 8: 50.3, 10: 78.5, 12: 113.1, 16: 201.1, 20: 314.2, 25: 490.9, 32: 804.2, 40: 1256.6}


def bar_mass(d: float) -> float:
    """kg/m (BS 8666: d^2/162.2)."""
    return d * d / 162.2


def choose_bars(As_req: float, b: float, cover: float, link: float = 10, dias=(12, 16, 20, 25, 32),
                min_n=2, max_layer_gap=25) -> dict:
    """Pick a practical bar arrangement providing at least As_req in width b."""
    best = None
    for d in dias:
        for n in range(min_n, 13):
            As = n * REBAR[d]
            if As < As_req:
                continue
            clear = (b - 2 * cover - 2 * link - n * d) / max(n - 1, 1)
            if clear < max(d, max_layer_gap):
                break
            cand = {"n": n, "dia": d, "As": As, "label": f"{n}Y{d}", "clear": clear}
            if best is None or As < best["As"]:
                best = cand
            break
    if best is None:
        d = dias[-1]
        n = max(min_n, int(-(-As_req // REBAR[d])))
        best = {"n": n, "dia": d, "As": n * REBAR[d], "label": f"{n}Y{d} (2 layers)", "clear": 0}
    return best


def choose_spacing(As_req_per_m: float, dias=(10, 12, 16, 20), smax=300, smin=100) -> dict:
    for d in dias:
        s = REBAR[d] * 1000 / max(As_req_per_m, 1e-6)
        s = min(smax, int(s // 25 * 25))
        if s >= smin:
            return {"dia": d, "s": s, "As": REBAR[d] * 1000 / s, "label": f"Y{d}@{s}"}
    d = dias[-1]
    return {"dia": d, "s": smin, "As": REBAR[d] * 1000 / smin, "label": f"Y{d}@{smin}"}


# ---------------------------------------------------------------- timber
TIMBER_BS5268 = {  # grade stresses N/mm2 (BS 5268-2 Table 8, strength classes)
    #        bend  tens  comp_par comp_perp shear  Emean   Emin   density
    "C16": (5.3, 3.2, 6.8, 2.2, 0.67, 8800, 5800, 370),
    "C24": (7.5, 4.5, 7.9, 2.4, 0.71, 10800, 7200, 420),
    "C27": (10.0, 6.0, 8.2, 2.5, 1.10, 12300, 8200, 450),
    "D30": (9.0, 5.4, 8.1, 2.8, 1.40, 9500, 6000, 640),
    "D40": (12.5, 7.5, 12.6, 3.9, 2.00, 10800, 7500, 700),
    "D50": (16.0, 9.6, 15.2, 4.5, 2.20, 15000, 12600, 780),
}
TIMBER_EN338 = {  # characteristic values (BS EN 338:2016)
    #        fmk  ft0k fc0k fc90k fvk  E0mean E005  rhok rhomean
    "C16": (16, 8.5, 17, 2.2, 3.2, 8000, 5400, 310, 370),
    "C24": (24, 14.5, 21, 2.5, 4.0, 11000, 7400, 350, 420),
    "C27": (27, 16.5, 22, 2.5, 4.0, 11500, 7700, 360, 430),
    "D30": (30, 18.0, 24, 5.3, 3.9, 11000, 9200, 530, 640),
    "D40": (40, 24.0, 27, 5.5, 4.2, 13000, 10900, 550, 660),
    "D50": (50, 30.0, 30, 6.2, 4.5, 14000, 11800, 620, 750),
    "GL24h": (24, 19.2, 24, 2.5, 3.5, 11500, 9600, 385, 420),
    "GL28h": (28, 22.3, 28, 2.5, 3.5, 12600, 10500, 425, 460),
}
KMOD = {"permanent": 0.6, "long": 0.7, "medium": 0.8, "short": 0.9, "instantaneous": 1.1}
K3_BS = {"permanent": 1.0, "long": 1.0, "medium": 1.25, "short": 1.5, "instantaneous": 1.75}
TIMBER_SIZES = [(47, 100), (47, 150), (47, 175), (47, 200), (47, 225), (63, 150), (63, 200),
                (63, 225), (75, 150), (75, 200), (75, 225), (75, 250), (75, 300), (100, 100),
                (100, 200), (100, 250), (100, 300), (150, 150), (150, 300), (200, 200)]

# ---------------------------------------------------------------- drawing standards
DRAWING = {
    "BS": {
        "text_heights": [2.5, 3.5, 5.0, 7.0],
        "font": "Helvetica",
        "lineweights": {"outline": 0.50, "rebar": 0.70, "hidden": 0.25, "dim": 0.18, "text": 0.25,
                        "centre": 0.18, "hatch": 0.13, "default": 0.25},
        "bar_label": "{n}{grade}{dia}-{mark}-{spacing}",
        "grade_letter": "Y",
        "cover_note": "Cover to all reinforcement: 25 mm internal, 40 mm external, 50 mm to "
                      "foundations (BS 8110-1 Table 3.3/3.4) unless noted.",
        "notes": [
            "All dimensions are in millimetres unless otherwise stated. Do not scale.",
            "Concrete grade C30 (fcu = 30 N/mm²) to BS 8500 / BS 8110-1 unless noted.",
            "Reinforcement to BS 4449 grade B500B, fy = 460/500 N/mm².",
            "Bar bending and scheduling to BS 8666:2020.",
            "Laps: 40Ø tension, 30Ø compression unless noted (BS 8110-1 cl. 3.12.8).",
            "Structural steel to BS EN 10025 S275 designed to BS 5950-1:2000.",
            "Timber strength class C24 to BS 5268-2 unless noted.",
        ],
        "scales": [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000],
    },
    "EC": {
        "text_heights": [2.5, 3.5, 5.0, 7.0],
        "font": "Helvetica",
        "lineweights": {"outline": 0.50, "rebar": 0.70, "hidden": 0.25, "dim": 0.18, "text": 0.25,
                        "centre": 0.18, "hatch": 0.13, "default": 0.25},
        "bar_label": "{n}{grade}{dia}-{mark}-{spacing}",
        "grade_letter": "H",
        "cover_note": "Nominal cover cnom = cmin,dur + Δcdev (10 mm) to BS EN 1992-1-1 cl. 4.4 / "
                      "BS 8500-1: XC1 25 mm, XC3/4 35 mm, foundations 75 mm (cast against earth).",
        "notes": [
            "All dimensions are in millimetres unless otherwise stated. Do not scale.",
            "Concrete strength class C30/37 to BS EN 206 / BS 8500, designed to BS EN 1992-1-1 + UK NA.",
            "Reinforcement to BS 4449 grade B500B, fyk = 500 N/mm² (EN 1992 Annex C).",
            "Bar scheduling to BS 8666:2020; bend mandrels to EN 1992-1-1 Table 8.1N.",
            "Laps: l0 = α6·lb,rqd per EN 1992-1-1 cl. 8.7.3 (typ. 50Ø tension).",
            "Structural steel S355 to BS EN 10025, designed to BS EN 1993-1-1 + UK NA.",
            "Timber strength class C24 to BS EN 338, designed to BS EN 1995-1-1 + UK NA.",
        ],
        "scales": [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000],
    },
}

# Layer-name keywords -> drawing role (used when re-styling DXF content)
LAYER_ROLES = [
    (("REBAR", "REINF", "BAR", "S-REIN", "STEEL-R", "DONATI", "STIRRUP", "LINK", "ETRIYE", "TIES"), "rebar"),
    (("DIM", "ANNO-DIM"), "dim"),
    (("TEXT", "NOTE", "ANNO", "LABEL", "TITLE", "MARK"), "text"),
    (("HID", "DASH"), "hidden"),
    (("CENT", "AXIS", "GRID"), "centre"),
    (("HATCH", "PATT"), "hatch"),
    (("CONC", "OUTL", "BEAM", "COL", "SLAB", "WALL", "FOUND", "STRUCT", "S-"), "outline"),
]


def layer_role(layer: str) -> str:
    u = (layer or "").upper()
    for keys, role in LAYER_ROLES:
        if any(k in u for k in keys):
            return role
    return "default"


def min_mandrel(dia: float, family: str = "BS") -> float:
    """Minimum former (mandrel) diameter for bending. BS 8666 Table 2 / EN 1992 Table 8.1N."""
    return 4 * dia if dia <= 16 else 7 * dia
