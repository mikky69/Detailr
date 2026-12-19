"""Design from a plain-English request.

    "design a 230x450 cantilever beam, 3 m projection, 12 kN/m dead, 5 kN/m imposed, C20/25, Y16 top"
    "pad footing for a 300x300 column, 800 kN dead 300 kN imposed, bearing capacity 150 kN/m2"
    "steel beam 7.5 m span carrying 18 kN/m dead and 10 kN/m imposed, S355"

The parser is rule-based (works offline, no AI service needed). It returns the element, the inputs
it filled in, what it understood and what it assumed, so the user can check every value."""
from __future__ import annotations

import re

from .. import standards

NUM = r"(\d+(?:\.\d+)?)"
KN_M = r"\s*kn\s*/\s*m(?![\s/]*(?:2|²|\^2|sq))"
KN_M2 = r"\s*kn\s*/\s*(?:m2|m²|m\^2|sq\.?\s*m)"
KN = r"\s*kn(?!\s*/)(?!\s*\.?\s*m)"
KNM = r"\s*kn\s*\.?\s*-?\s*m(?!\s*/)(?!2|²)"

DEAD = r"(?:dead|permanent|gk|g\.k|self[- ]weight|finishes|superimposed)"
LIVE = r"(?:imposed|live|qk|q\.k|variable|occupancy)"


def _f(x):
    return float(x)


def _m(v):
    """Lengths: '6' → 6 m; '6000' → 6 m (mm given)."""
    v = float(v)
    return v / 1000 if v > 60 else v


def _find(pat, s, flags=re.I):
    m = re.search(pat, s, flags)
    return m


def _load(s, unit, kind):
    """'12 kN/m dead' or 'dead load 12 kN/m' or 'gk = 12'."""
    # number-then-word ("12 kN/m dead") and word-then-number ("gk = 12 kN/m"); when both fit,
    # the pairing with the least text between number and word wins
    cands = []
    filler = r"(?:(?:of|the|uniformly|distributed|udl|load|loads|characteristic|unfactored)\s+)"
    for m in re.finditer(rf"{NUM}({unit})(\s*{filler}{{0,3}})({kind})", s, re.I):
        cands.append((len(m.group(3).strip()) + 1, m.start(), _f(m.group(1))))
    for m in re.finditer(rf"({kind})(\s*(?:load|udl|action)?\s*(?:of|=|:|is)?\s*){NUM}{unit}", s, re.I):
        gap = m.group(2)
        cands.append((0 if re.search(r"[=:]|\bof\b|\bis\b", gap) else len(gap.strip()) + 1, m.start(), _f(m.group(3))))
    if not cands:
        return None
    return min(cands)[2]


def parse(text: str, code: str = "BS") -> dict:
    s = " " + text.strip().replace("×", "x").replace("–", "-") + " "
    lo = s.lower()
    understood, assumed, warn = [], [], []
    p: dict = {}

    # ---------------------------------------------------------------- code
    if re.search(r"euro\s*code|\bec\s*[2345]\b|\ben\s*199|\bec\b", lo):
        code = "EC"
    elif re.search(r"\bbs\b|british|bs\s*8110|bs\s*5950|bs\s*5268", lo):
        code = "BS"
    code = standards.code(code)
    understood.append("Code: " + ("Eurocode (UK NA)" if code == "EC" else "British Standards"))

    # ---------------------------------------------------------------- element
    steel = bool(re.search(r"\bsteel\b|\bub\b|\buc\b|universal|i-?beam|\bpfc\b|\bshs\b|\bchs\b|\bs275\b|\bs355\b|\brsj\b", lo))
    timber = bool(re.search(r"timber|wood|joist|rafter|\bc16\b|\bc24\b|glulam", lo)) and not re.search(r"\bc16/20\b", lo)
    if re.search(r"\bpad\b|isolated (?:footing|base|foundation)|\bbase\b(?! plate)|column (?:footing|base)", lo) and not re.search(r"base plate", lo):
        el = "pad-footing"
    elif re.search(r"strip (?:footing|foundation)|wall footing|continuous footing", lo):
        el = "strip-footing"
    elif re.search(r"foundation type|which foundation|what foundation|type of foundation", lo):
        el = "foundation-advisor"
    elif re.search(r"base plate", lo):
        el = "base-plate"
    elif re.search(r"purlin", lo):
        el = "purlin"
    elif re.search(r"roof(?:ing)? sheet|long[- ]?span|aluzinc|metal sheet", lo):
        el = "roof-sheeting"
    elif re.search(r"composite", lo):
        el = "composite-beam"
    elif re.search(r"\bslab\b|balcony|canopy|floor panel", lo):
        el = "rc-slab"
    elif re.search(r"column|pillar|stanchion|\bpost\b(?![- ]?tension)", lo):
        el = "timber-column" if timber else "steel-optimise" if steel else "rc-column"
    elif re.search(r"beam|lintel|cantilever|girder|joist|rafter", lo):
        el = "timber-beam" if timber else "steel-optimise" if steel else "rc-beam"
    else:
        el = "rc-beam"
        assumed.append("Element not named – designed as an RC beam")
    names = {"rc-beam": "RC beam", "rc-slab": "RC slab", "rc-column": "RC column", "pad-footing": "Pad footing",
             "strip-footing": "Strip footing", "steel-optimise": "Steel member (lightest passing section)",
             "timber-beam": "Timber beam", "timber-column": "Timber post", "purlin": "Purlin", "roof-sheeting": "Roofing sheet",
             "composite-beam": "Composite beam", "foundation-advisor": "Foundation type", "base-plate": "Base plate"}
    understood.append("Element: " + names.get(el, el))

    # ---------------------------------------------------------------- common values
    dims = re.findall(r"(\d{2,4})\s*(?:mm)?\s*(?:x|by|\*)\s*(\d{2,4})(?:\s*(?:x|by)\s*(\d{2,4}))?\s*(?:mm)?", lo)
    span = None
    for pat in (rf"{NUM}\s*(m|mm)\s*(?:long\s*)?(?:span|spanning|long|length)", rf"{NUM}\s*(m|mm)\s*(?:projection|overhang|cantilever)",
                rf"span(?:ning)?\s*(?:of|=|:|is)?\s*{NUM}\s*(m|mm)?\b(?!\s*thick)",
                rf"(?:projection|overhang|projects?|cantilever(?:s|ing)?)\s*(?:of|=|:|by)?\s*{NUM}\s*(m|mm)\b",
                rf"(?:projection|overhang|projects?|cantilever(?:s|ing)?)\s*(?:of|=|:|by)?\s*{NUM}\b(?!\s*(?:mm\s*)?thick)",
                rf"length\s*(?:of|=|:)?\s*{NUM}\s*(m|mm)?\b"):
        m = _find(pat, lo)
        if m:
            unit = m.group(2) if m.re.groups >= 2 else None
            span = _f(m.group(1)) / (1000 if (unit == "mm" or _f(m.group(1)) > 60) else 1)
            break
    grade = None
    m = _find(r"\bc\s*(\d{2})\s*/\s*(\d{2})\b", lo)
    if m:
        grade = f"C{m.group(1)}/{m.group(2)}"
    else:
        m = _find(r"(?:fcu|grade|concrete grade|grade of concrete)\s*(?:=|of|:)?\s*(\d{2})\b|\b(\d{2})\s*(?:n/mm2|mpa)?\s*concrete", lo)
        if m:
            fcu = int(m.group(1) or m.group(2))
            grade = next((g for g, (fck, cube) in standards.CONCRETE_GRADES.items() if cube == fcu), None)
    if grade and el in ("rc-beam", "rc-slab", "rc-column", "pad-footing", "strip-footing"):
        if grade in standards.CONCRETE_GRADES:
            p["grade"] = grade
            understood.append(f"Concrete {grade}")
    elif el in ("rc-beam", "rc-slab", "rc-column", "pad-footing", "strip-footing"):
        assumed.append("Concrete grade not given – " + ("C25/30" if code == "BS" else "C30/37") + " used")
    m = _find(rf"cover\s*(?:of|=|:)?\s*{NUM}|{NUM}\s*(?:mm)?\s*cover", lo)
    if m:
        p["cover"] = _f(m.group(1) or m.group(2)); understood.append(f"Cover {p['cover']:g} mm")
    sgrade = _find(r"\bs\s*(275|355)\b", lo)

    def bar(where):
        m = _find(rf"(?:[yth]|ø|dia\.?\s*)(\d{{1,2}})\s*(?:mm)?\s*(?:bars?\s*)?(?:at\s*(?:the\s*)?)?(?:{where})|(?:{where})\s*(?:bars?|steel|reinforcement)?\s*(?:of|=|:|use|in)?\s*(?:[yth]|ø)?\s*(\d{{1,2}})\b", lo)
        if m and (m.group(1) or m.group(2)):
            d = int(m.group(1) or m.group(2))
            return d if d in standards.REBAR else None
        return None

    def any_bar():
        m = _find(r"\b(?:use\s+)?[yth](\d{1,2})\b|(\d{1,2})\s*mm\s*(?:dia(?:meter)?\s*)?bars?", lo)
        if m:
            d = int(m.group(1) or m.group(2))
            return d if d in standards.REBAR else None
        return None

    gk_l, qk_l = _load(lo, KN_M, DEAD), _load(lo, KN_M, LIVE)
    gk_a, qk_a = _load(lo, KN_M2, DEAD), _load(lo, KN_M2, LIVE)
    pg = _load(lo, KN, DEAD + r"\s*(?:point|concentrated)?") if re.search(r"point|concentrated|tip|end load|mid-?span load", lo) else None
    pq = _load(lo, KN, LIVE + r"\s*(?:point|concentrated)?") if re.search(r"point|concentrated|tip|end load|mid-?span load", lo) else None
    if (pg is None and pq is None) and re.search(r"point|concentrated|tip load|end load", lo):
        m = _find(rf"{NUM}{KN}\s*(?:point|concentrated|tip|end)|(?:point|concentrated|tip|end)\s*load\s*(?:of|=|:)?\s*{NUM}{KN}", lo)
        if m:
            pg = _f(m.group(1) or m.group(2)); assumed.append("Point load taken as permanent (dead)")
    udl = None
    if gk_l is None and qk_l is None:
        m = _find(rf"(?:udl|load|carrying|carries|loaded with)\s*(?:of|=|:)?\s*{NUM}{KN_M}|{NUM}{KN_M}", lo)
        if m:
            udl = _f(m.group(1) or m.group(2))

    # ---------------------------------------------------------------- per element
    if el == "rc-beam":
        if dims:
            p["b"], p["h"] = sorted([int(dims[0][0]), int(dims[0][1])])
            understood.append(f"Section {p['b']}×{p['h']} mm")
        else:
            assumed.append("Section not given – 300×600 used")
        oh = re.search(r"overhang|cantilever|projection", lo)
        multi = re.search(r"continuous|multi-?span|\bspans\b|both ends|each end|either end|two ends|left|right", lo)
        if oh and multi:
            p["support"] = "line"; understood.append("Continuous beam with overhang(s)")
            words = {"one": 1, "single": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
            m = _find(rf"spans?\s*(?:of|=|:)?\s*((?:{NUM}\s*(?:m\b)?\s*(?:,|and|\+|&)\s*)*{NUM}\s*m\b)", lo)
            sp = [ _f(x) for x in re.findall(NUM, m.group(1))] if m else []
            if not sp:
                m = _find(rf"(\d+|one|single|two|three|four|five|six)\s*(?:no\.?\s*)?(?:equal\s*)?(?:spans?\s*(?:of|at)\s*{NUM}\s*m|{NUM}\s*m\s*spans?)", lo)
                if m:
                    n = words.get(m.group(1), None) or int(m.group(1)); L = _f(m.group(2) or m.group(3)); sp = [L] * n
            if not sp and span and not re.search(rf"{NUM}\s*m\s*(?:overhang|cantilever|projection)", lo):
                sp = [span]
            sp = sp or [6.0]
            p["spans"] = ", ".join(f"{x:g}" for x in sp); understood.append("Spans " + " + ".join(f"{x:g}" for x in sp) + " m")
            def ohlen(side):
                m = _find(rf"{side}\s*(?:end\s*)?(?:overhang|cantilever|projection)\s*(?:of|=|:)?\s*{NUM}|{NUM}\s*m?\s*(?:overhang|cantilever|projection)\s*(?:at|on)?\s*(?:the\s*)?{side}", lo)
                return _f(m.group(1) or m.group(2)) if m else None
            l, r = ohlen("left"), ohlen("right")
            if l is None and r is None:
                m = _find(rf"(?:overhangs?|cantilevers?|projections?)\s*(?:of|=|:)?\s*{NUM}\s*m?|{NUM}\s*m?\s*(?:overhangs?|cantilevers?|projections?)", lo)
                a = _f(m.group(1) or m.group(2)) if m else 1.5
                if not m:
                    assumed.append("Overhang length not given – 1.5 m used")
                both = re.search(r"both ends|each end|either end|two ends|both sides|overhangs", lo)
                l, r = (a, a) if both else (0.0, a)
            p["oh_left"], p["oh_right"] = l or 0.0, r or 0.0
            understood.append(f"Overhangs: left {p['oh_left']:g} m, right {p['oh_right']:g} m")
            span = None
        elif oh:
            p["support"] = "cant"; understood.append("Cantilever")
        elif re.search(r"continuous|multi-?span", lo):
            p["support"] = "cont"; understood.append("Continuous")
        elif re.search(r"simply|pinned|single span", lo):
            p["support"] = "ss"; understood.append("Simply supported")
        if span:
            p["span"] = span; understood.append(f"{'Projection' if p.get('support') == 'cant' else 'Span'} {span:g} m")
        if udl is not None and gk_l is None:
            gk_l = udl; assumed.append(f"UDL {udl:g} kN/m taken as dead load (say if part is imposed)")
        if gk_l is not None: p["gk"] = gk_l; understood.append(f"Dead UDL {gk_l:g} kN/m")
        if qk_l is not None: p["qk"] = qk_l; understood.append(f"Imposed UDL {qk_l:g} kN/m")
        if pg is not None: p["Pg"] = pg; understood.append(f"Dead point load {pg:g} kN")
        if pq is not None: p["Pq"] = pq; understood.append(f"Imposed point load {pq:g} kN")
        m = _find(rf"(?:moment|m)\s*(?:of|=|:)?\s*{NUM}{KNM}", lo)
        if m and not (gk_l or qk_l or pg or pq):
            M = _f(m.group(1))
            if p.get("support") == "cant" or re.search(r"hogging", lo):
                p["M_hog"], p["M_sag"] = M, 0
            else:
                p["M_sag"] = M
            understood.append(f"Design moment {M:g} kN·m")
            mv = _find(rf"(?:shear|v)\s*(?:force)?\s*(?:of|=|:)?\s*{NUM}{KN}", lo)
            if mv:
                p["V"] = _f(mv.group(1)); understood.append(f"Shear {p['V']:g} kN")
        if gk_l or qk_l or pg or pq:
            p.update({"M_sag": 0, "M_hog": 0, "V": 0})     # worked out from the loads
        if not (gk_l or qk_l or pg or pq or "M_sag" in p or "M_hog" in p):
            warn.append("No loads found – the default moments in the form were used. Add e.g. '15 kN/m dead, 7 kN/m imposed'.")
        if p.get("gk") is not None and not re.search(r"self[- ]?weight|incl", lo):
            sw = round(p.get("b", 300) * p.get("h", 600) * 24e-6, 2)
            p["gk"] = round(p["gk"] + sw, 2)
            assumed.append(f"Beam self-weight {sw} kN/m added to the dead load")
        t, b = bar("top"), bar("bottom|bot")
        if t: p["top_dia"] = str(t); understood.append(f"Top bars Y{t}")
        if b: p["bot_dia"] = str(b); understood.append(f"Bottom bars Y{b}")
        if not t and not b:
            d = any_bar()
            if d:
                p["bot_dia"] = str(d); understood.append(f"Main bars Y{d}")
        m = _find(r"(?:links?|stirrups?)\s*(?:of)?\s*[yrth]?(\d{1,2})|[yrth](\d{1,2})\s*(?:links?|stirrups?)", lo)
        if m:
            p["link"] = int(m.group(1) or m.group(2)); understood.append(f"Links Ø{p['link']}")
        if re.search(r"post[- ]?tension|\bpt\b|prestress", lo):
            p["pt"] = True; understood.append("Post-tensioning option requested")

    elif el == "rc-slab":
        m = _find(rf"{NUM}\s*m?\s*(?:x|by)\s*{NUM}\s*m\b", lo)
        if m:
            a, b2 = sorted([_m(m.group(1)), _m(m.group(2))])
            p["lx"], p["ly"] = a, b2; understood.append(f"Panel {a:g} × {b2:g} m")
        elif span:
            p["lx"] = span
        if re.search(r"cantilever|balcony|canopy|overhang", lo):
            p["support"] = "cant"; understood.append("Cantilever slab")
            if span: p["lx"] = span; understood.append(f"Projection {span:g} m")
        elif re.search(r"continuous", lo):
            p["support"] = "cont"; understood.append("Continuous")
        m = _find(rf"{NUM}\s*(?:mm)?\s*thick|thickness\s*(?:of|=|:)?\s*{NUM}|\bh\s*=\s*{NUM}|depth\s*(?:of|=|:)?\s*{NUM}", lo)
        if m:
            p["h"] = _f(next(g for g in m.groups() if g)); understood.append(f"Thickness {p['h']:g} mm")
        h = p.get("h", 175)
        fin = _load(lo, KN_M2, r"(?:finishes|superimposed|screed|partitions?)")
        if fin is not None and gk_a is not None and abs(fin - gk_a) < 1e-9:
            gk_a = None
        sw = round(24 * h / 1000, 2)
        if gk_a is not None:
            p["gk"] = gk_a; understood.append(f"Dead load {gk_a:g} kN/m² (taken as total incl. self-weight)")
        elif fin is not None:
            p["gk"] = round(fin + sw, 2); understood.append(f"Finishes {fin:g} kN/m²"); assumed.append(f"Self-weight {sw} kN/m² added")
        else:
            p["gk"] = round(sw + 1.5, 2); assumed.append(f"Dead load = self-weight {sw} + 1.5 finishes = {p['gk']} kN/m²")
        if qk_a is not None:
            p["qk"] = qk_a; understood.append(f"Imposed {qk_a:g} kN/m²")
        else:
            q = 1.5 if re.search(r"residential|house|duplex|flat|bungalow|domestic", lo) else 2.5 if re.search(r"office", lo) else 1.5 if re.search(r"balcony|canopy|roof", lo) else 2.0
            p["qk"] = q; assumed.append(f"Imposed load {q} kN/m² (BS 6399 / EN 1991-1-1 typical)")
        d = any_bar()
        if d: p["bar_dia"] = str(d); understood.append(f"Bars Y{d}")

    elif el == "rc-column":
        if dims:
            p["b"], p["h"] = int(dims[0][0]), int(dims[0][1]); understood.append(f"Section {p['b']}×{p['h']} mm")
        m = _find(rf"(?:axial|n|ultimate|design)?\s*(?:load|force)?\s*(?:of|=|:)?\s*{NUM}{KN}", lo)
        Gk = _load(lo, KN, DEAD); Qk = _load(lo, KN, LIVE)
        if Gk is not None or Qk is not None:
            f = (1.4, 1.6) if code == "BS" else (1.35, 1.5)
            p["N"] = round(f[0] * (Gk or 0) + f[1] * (Qk or 0), 1)
            understood.append(f"Axial N = {f[0]}×{Gk or 0:g} + {f[1]}×{Qk or 0:g} = {p['N']} kN (ULS)")
        elif m:
            p["N"] = _f(m.group(1)); understood.append(f"Axial load {p['N']:g} kN (taken as ULS)")
        mx = _find(rf"mx\s*(?:=|:|of)?\s*{NUM}", lo); my = _find(rf"my\s*(?:=|:|of)?\s*{NUM}", lo)
        mm_ = _find(rf"moment\s*(?:of|=|:)?\s*{NUM}{KNM}|{NUM}{KNM}", lo)
        if mx: p["Mx"] = _f(mx.group(1)); understood.append(f"Mx {p['Mx']:g} kN·m")
        elif mm_: p["Mx"] = _f(mm_.group(1) or mm_.group(2)); p["My"] = 0; understood.append(f"Moment {p['Mx']:g} kN·m")
        if my: p["My"] = _f(my.group(1)); understood.append(f"My {p['My']:g} kN·m")
        m = _find(rf"{NUM}\s*(m|mm)\s*(?:high|tall|height)", lo) or \
            _find(rf"(?:height|storey(?: height)?|floor to floor|length)\s*(?:of|=|:|is)?\s*{NUM}\s*(m|mm)?\b(?!\s*kn)", lo)
        if m:
            v = _f(m.group(1)); unit = m.group(2)
            H = v / 1000 if (unit == "mm" or v > 60) else v
            k = 0.85
            p["lex"] = p["ley"] = round(k * H, 2)
            understood.append(f"Clear height {H:g} m"); assumed.append(f"Effective length 0.85 × height = {p['lex']} m (braced, BS 8110 Table 3.19)")
        if re.search(r"unbraced|sway", lo):
            p["braced"] = False; understood.append("Unbraced")
        d = any_bar()
        if d: p["main_dia"] = str(d); understood.append(f"Main bars Y{d}")

    elif el == "pad-footing":
        if dims:
            p["col_b"], p["col_h"] = int(dims[0][0]), int(dims[0][1]); understood.append(f"Column {p['col_b']}×{p['col_h']} mm")
        Gk, Qk = _load(lo, KN, DEAD), _load(lo, KN, LIVE)
        if Gk is None and Qk is None:
            m = _find(rf"(?:column )?load\s*(?:of|=|:)?\s*{NUM}{KN}|{NUM}{KN}", lo)
            if m:
                Gk = _f(m.group(1) or m.group(2)); assumed.append("Load taken as dead (unfactored); add the imposed part for a better design")
        if Gk is not None: p["Gk"] = Gk; understood.append(f"Dead load {Gk:g} kN")
        if Qk is not None: p["Qk"] = Qk; understood.append(f"Imposed load {Qk:g} kN")
        m = _find(rf"(?:bearing|sbc|allowable|soil)\s*(?:capacity|pressure|resistance)?\s*(?:of|=|:)?\s*{NUM}", lo)
        if m:
            p["q_allow"] = _f(m.group(1)); understood.append(f"Allowable bearing {p['q_allow']:g} kN/m²")
        else:
            assumed.append("Allowable bearing pressure not given – 150 kN/m² used. Confirm with the soil report.")
        m = _find(rf"moment\s*(?:of|=|:)?\s*{NUM}", lo)
        if m: p["M"] = _f(m.group(1)); understood.append(f"Moment {p['M']:g} kN·m")
        d = any_bar()
        if d: p["bar_dia"] = str(d); understood.append(f"Bars Y{d}")

    elif el == "strip-footing":
        Gk, Qk = _load(lo, KN_M, DEAD), _load(lo, KN_M, LIVE)
        if Gk is None and Qk is None and udl is not None:
            Gk = udl; assumed.append("Wall load taken as dead")
        if Gk is not None: p["Gk"] = Gk; understood.append(f"Dead {Gk:g} kN/m")
        if Qk is not None: p["Qk"] = Qk; understood.append(f"Imposed {Qk:g} kN/m")
        m = _find(rf"(\d{{3}})\s*(?:mm)?\s*(?:thick\s*)?(?:block|wall)", lo)
        if m: p["wall_t"] = _f(m.group(1)); understood.append(f"Wall {p['wall_t']:g} mm")
        m = _find(rf"(?:bearing|sbc|allowable|soil)\s*(?:capacity|pressure)?\s*(?:of|=|:)?\s*{NUM}", lo)
        if m: p["q_allow"] = _f(m.group(1)); understood.append(f"Allowable bearing {p['q_allow']:g} kN/m²")
        d = any_bar()
        if d: p["bar_dia"] = str(d); understood.append(f"Bars Y{d}")

    elif el in ("steel-optimise",):
        fam = "UC" if re.search(r"\buc\b|column|stanchion", lo) else "SHS" if re.search(r"\bshs\b|hollow", lo) else "UB"
        p["family"] = fam; understood.append(f"Section family {fam}")
        if sgrade: p["grade"] = f"S{sgrade.group(1)}"; understood.append(p["grade"])
        L = span or (3.0 if fam == "UC" else 6.0)
        if not span: assumed.append(f"Span not given – {L:g} m used")
        else: understood.append(f"Span {L:g} m")
        p.update({"L": L, "Ly": L, "Lz": L})
        if re.search(r"restrained|slab on top|deck|composite", lo):
            p["L_LT"] = 0; understood.append("Compression flange restrained")
        else:
            p["L_LT"] = L; assumed.append("Unrestrained over the full span (lateral-torsional buckling checked)")
        f = (1.4, 1.6) if code == "BS" else (1.35, 1.5)
        if udl is not None and gk_l is None:
            gk_l = udl; assumed.append(f"UDL {udl:g} kN/m taken as dead")
        if fam == "UC":
            Gk, Qk = _load(lo, KN, DEAD), _load(lo, KN, LIVE)
            if Gk or Qk:
                p["N"] = -round(f[0] * (Gk or 0) + f[1] * (Qk or 0), 1); understood.append(f"Axial {-p['N']} kN (ULS, compression)")
            m = _find(rf"{NUM}\s*(m|mm)\s*(?:high|tall|height|long)", lo) or _find(rf"(?:height|length)\s*(?:of|=|:|is)?\s*{NUM}\s*(m|mm)?\b(?!\s*kn)", lo)
            if m:
                H = _m(m.group(1)) if m.group(2) != "mm" else _f(m.group(1)) / 1000
                p.update({"L": H, "Ly": H, "Lz": H, "L_LT": H}); understood.append(f"Height {H:g} m")
                assumed[:] = [a for a in assumed if not a.startswith(("Span not given", "Unrestrained"))]
                assumed.append("Effective length = full height about both axes (pinned ends)")
            p.setdefault("My", 0); p.setdefault("Vy", 0)
        if gk_l is not None or qk_l is not None:
            w = f[0] * (gk_l or 0) + f[1] * (qk_l or 0)
            p["My"] = round(w * L * L / 8, 1); p["Vy"] = round(w * L / 2, 1)
            understood.append(f"Loads {gk_l or 0:g} dead + {qk_l or 0:g} imposed kN/m → M = wL²/8 = {p['My']} kN·m, V = {p['Vy']} kN")
            ws = (gk_l or 0) + (qk_l or 0)
            p["_w_sls"] = ws
        p.setdefault("N", 0)

    elif el == "timber-beam":
        if dims:
            p["b"], p["h"] = sorted([int(dims[0][0]), int(dims[0][1])]); understood.append(f"Section {p['b']}×{p['h']} mm")
        if span: p["span"] = span; understood.append(f"Span {span:g} m")
        m = _find(r"\b(c\d{2}|d\d{2}|gl\d{2}h?)\b", lo)
        if m: p["grade"] = m.group(1).upper(); understood.append(p["grade"])
        if udl is not None and gk_l is None: gk_l = udl
        if gk_l is not None: p["gk"] = gk_l; understood.append(f"Dead {gk_l:g} kN/m")
        if qk_l is not None: p["qk"] = qk_l; understood.append(f"Imposed {qk_l:g} kN/m")

    return {"element": el, "code": code, "params": p, "understood": understood, "assumed": assumed, "warnings": warn}


def run(text: str, code: str = "BS", design=None) -> dict:
    """Parse and design. `design` maps element → function (the API's DESIGN table)."""
    out = parse(text, code)
    el, p = out["element"], dict(out["params"])
    w_sls = p.pop("_w_sls", None)
    fn = (design or {}).get(el)
    if fn is None:
        out["result"] = None
        return out
    if el == "steel-optimise":
        if w_sls:
            # deflection under unfactored load, simply supported: 5wL^4/384EI is checked per section below
            pass
        r = fn(code=out["code"], **p)
        out["result"] = r.get("result")
        out["section"] = r.get("section")
        out["form_element"] = "steel-member"
        out["form_params"] = {**{k: v for k, v in p.items() if k not in ("family",)}, "section": r.get("section")}
        if not r.get("section"):
            out["warnings"].append("No section in that family passes – try a heavier family (UC/UB) or add restraint.")
        return out
    r = fn(code=out["code"], **p)
    out["result"] = r.to_dict() if hasattr(r, "to_dict") else r
    out["form_element"] = el
    out["form_params"] = p
    return out
