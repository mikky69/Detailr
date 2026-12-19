"""Reinforced concrete design: beams, slabs, columns and foundations.

BS 8110-1:1997 (code="BS", fy default 460, γs = 1.05 → 0.95fy) and
BS EN 1992-1-1 + UK NA (code="EC", fyk default 500, γs = 1.15 → 0.87fyk).
Forces kN, kN·m; dimensions mm (spans in m).
"""
from __future__ import annotations

import math

from .. import standards
from ..standards import REBAR, choose_bars, choose_spacing
from .common import DesignResult

BETA_BIAX = [(0.0, 1.0), (0.1, 0.88), (0.2, 0.77), (0.3, 0.65), (0.4, 0.53), (0.5, 0.42), (0.6, 0.30)]


def _interp(tbl, x):
    if x <= tbl[0][0]:
        return tbl[0][1]
    for (x0, y0), (x1, y1) in zip(tbl, tbl[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return tbl[-1][1]


def _mat(code, grade, fy):
    if not grade:
        grade = "C25/30" if code == "BS" else "C30/37"
    c = standards.concrete(grade)
    if code == "BS":
        fy = fy or 460
        return c, fy, 0.95 * fy
    fy = fy or 500
    return c, fy, fy / 1.15


def _grade_note(R, code, c):
    """Low grades (C16/20, fcu 20) are still common on site – allowed, but flagged."""
    if c["fck"] < 20:
        R.warnings.append(
            f"{c['grade']} (fcu {c['fcu']}) is below the usual minimum for reinforced concrete "
            f"({'BS 8110 durability tables start at C25/30–C30/37' if code == 'BS' else 'EC2 Table E.1N indicative minimum C20/25 for XC1'}). "
            "Acceptable for blinding / mass concrete; for structural members increase cover and confirm durability with the engineer.")


def _dias(choice, default):
    """User-chosen bar size (blank = let the design choose)."""
    try:
        d = int(float(str(choice).upper().replace("Y", "").replace("H", "").replace("T", "").replace("B", "") or 0))
    except ValueError:
        d = 0
    return (d,) if d in REBAR else default


# ---------------------------------------------------------------- post-tensioning (preliminary, load balancing)
STRAND = {"name": "15.2 mm 7-wire strand (BS 5896 / EN 10138 Y1860S7)", "A": 140.0, "Fpk": 260.7}


def pt_option(code, b, h, span, support, w_bal, cover=30, link=10, fc=30):
    """Preliminary load-balancing estimate. w_bal = load to balance (kN/m), usually permanent load.
    Cantilever: tendon high over the support, at the centroid at the tip → P = w L² / (2e).
    Simply supported: parabolic drape → P = w L² / (8e).  Continuous: ≈ wL²/(10e)."""
    duct = 70  # flat/round duct for 4–5 strands, mm
    e = h / 2 - cover - link - duct / 2
    if e <= 40:
        return None
    k = {"cant": 2.0, "ss": 8.0, "cont": 10.0, "int": 12.0}.get(support, 8.0)
    P = w_bal * span ** 2 / (k * e / 1000)   # kN
    Pj = 0.75 * STRAND["Fpk"]                 # jacking force per strand
    Pe = 0.80 * Pj                            # after ~20 % short + long-term losses (preliminary)
    n = max(2, math.ceil(P / Pe))
    sig = n * Pe * 1e3 / (b * h)
    out = {"P_req_kN": round(P, 1), "e_mm": round(e), "strand": STRAND["name"], "n_strands": n,
           "P_eff_per_strand_kN": round(Pe, 1), "precompression_Nmm2": round(sig, 2),
           "w_balanced_kNm": round(w_bal, 2)}
    notes = []
    if sig > 0.33 * fc * 0.6:
        notes.append("Mean precompression is high – increase the section or balance less load.")
    if sig < 0.7:
        notes.append("Precompression below ~0.7 N/mm² – PT gives little benefit here; a deeper RC section may be cheaper.")
    out["notes"] = notes
    return out


def _letter(code):
    return standards.DRAWING[code]["grade_letter"]


# ============================================================================ flexure helper
def flexure(code, M, b, d, d2, fc, fy):
    """Return dict(As, As2, z, K, Kp) for a rectangular section. fc = fcu (BS) or fck (EC)."""
    M = abs(M) * 1e6
    if code == "BS":
        K = M / (fc * b * d * d); Kp = 0.156
        if K <= Kp:
            z = min(d * (0.5 + math.sqrt(max(0.25 - K / 0.9, 0))), 0.95 * d)
            return {"As": M / (0.95 * fy * z), "As2": 0.0, "z": z, "K": K, "Kp": Kp}
        z = d * (0.5 + math.sqrt(0.25 - Kp / 0.9))
        As2 = (K - Kp) * fc * b * d * d / (0.95 * fy * (d - d2))
        return {"As": Kp * fc * b * d * d / (0.95 * fy * z) + As2, "As2": As2, "z": z, "K": K, "Kp": Kp}
    K = M / (fc * b * d * d); Kp = 0.167
    if K <= Kp:
        z = min(d / 2 * (1 + math.sqrt(max(1 - 3.53 * K, 0))), 0.95 * d)
        return {"As": M / (0.87 * fy * z), "As2": 0.0, "z": z, "K": K, "Kp": Kp}
    z = d / 2 * (1 + math.sqrt(1 - 3.53 * Kp))
    As2 = (K - Kp) * fc * b * d * d / (0.87 * fy * (d - d2))
    return {"As": Kp * fc * b * d * d / (0.87 * fy * z) + As2, "As2": As2, "z": z, "K": K, "Kp": Kp}


def vc_bs(As, b, d, fcu, links=True):
    p = min(100 * As / (b * d), 3.0)
    f4 = (400 / d) ** 0.25
    f4 = max(f4, 1.0 if links else 0.67)
    return 0.79 * p ** (1 / 3) * f4 / 1.25 * (min(fcu, 40) / 25) ** (1 / 3)


def vrdc_ec(As, b, d, fck):
    k = min(1 + math.sqrt(200 / d), 2.0)
    rho = min(As / (b * d), 0.02)
    vmin = 0.035 * k ** 1.5 * math.sqrt(fck)
    return max(0.12 * k * (100 * rho * fck) ** (1 / 3), vmin)


# ============================================================================ beam
def beam(*a, **k) -> DesignResult:
    """RC beam – see rc_beam.design (auto bar search, 2 layers each face, continuous beams with overhangs)."""
    from .rc_beam import design
    return design(*a, **k)


def beam_simple(code="BS", b=300, h=600, cover=30, link=10, grade=None, fy=None, fyv=None, M_sag=200.0,
         M_hog=0.0, V=150.0, span=6.0, support="ss", bf=None, hf=None, title=None,
         bot_dia=None, top_dia=None, gk=0.0, qk=0.0, Pg=0.0, Pq=0.0, pt=False) -> DesignResult:
    """RC beam. Bar sizes: leave bot_dia/top_dia blank for the design to choose, or give e.g. 20 / 16
    to redesign with those sizes. If gk/qk (UDL, kN/m, incl. self-weight) or Pg/Pq (point load at
    mid-span, or at the tip of a cantilever) are given, the design moments and shear are worked out."""
    code = standards.code(code)
    c, fy, fyd = _mat(code, grade, fy)
    fyv = fyv or fy
    fc = c["fcu"] if code == "BS" else c["fck"]
    L = _letter(code)
    link = int(link or 10)
    bot = _dias(bot_dia, None); top = _dias(top_dia, None)
    cant = support == "cant"
    main = (top if cant else bot) or (20,)
    dia_guess = main[0]
    d = h - cover - link - dia_guess / 2
    d2 = cover + link + ((bot if cant else top) or (16,))[0] / 2
    R = DesignResult("rc-beam", code, title or (f"RC cantilever beam {b}×{h}" if cant else f"RC beam {b}×{h}"),
                     inputs={"b": b, "h": h, "cover": cover, "grade": grade, "fy": fy, "M_sag": M_sag,
                             "M_hog": M_hog, "V": V, "span": span, "support": support,
                             "bot_dia": bot_dia or "auto", "top_dia": top_dia or "auto"})
    _grade_note(R, code, c)
    gG, gQ = (1.4, 1.6) if code == "BS" else (1.35, 1.5)
    if (gk or qk or Pg or Pq) and span:
        w = gG * (gk or 0) + gQ * (qk or 0)
        P = gG * (Pg or 0) + gQ * (Pq or 0)
        if cant:
            M_sag, M_hog, V = 0.0, w * span ** 2 / 2 + P * span, w * span + P
            R.step(f"Cantilever, L = {span} m: w = {gG}×{gk or 0}+{gQ}×{qk or 0} = {w:.2f} kN/m, tip load P = {P:.1f} kN → "
                   f"M = wL²/2 + PL = {M_hog:.1f} kN·m (hogging, top steel), V = wL + P = {V:.1f} kN")
        elif support == "ss":
            M_sag, M_hog, V = w * span ** 2 / 8 + P * span / 4, 0.0, w * span / 2 + P / 2
            R.step(f"Simply supported, L = {span} m: w = {w:.2f} kN/m, P = {P:.1f} kN at mid-span → "
                   f"M = wL²/8 + PL/4 = {M_sag:.1f} kN·m, V = {V:.1f} kN")
        else:
            M_sag, M_hog, V = 0.086 * w * span ** 2 + P * span / 5, 0.086 * w * span ** 2 + P * span / 6, 0.6 * w * span + P / 2
            R.step(f"Continuous (BS 8110 Table 3.5 style coefficients): w = {w:.2f} kN/m → M+ ≈ {M_sag:.1f}, M− ≈ {M_hog:.1f} kN·m, V ≈ {V:.1f} kN")
        R.inputs.update({"M_sag": round(M_sag, 1), "M_hog": round(M_hog, 1), "V": round(V, 1)})
    elif cant and M_sag and not M_hog:
        M_hog, M_sag = M_sag, 0.0
        R.step("Cantilever: the moment is hogging – main steel goes in the top.")
    R.step(f"{'fcu' if code=='BS' else 'fck'} = {fc} N/mm², fy = {fy} N/mm², d = {h}−{cover}−{link}−{dia_guess/2:.0f} = {d:.0f} mm")
    if bot or top:
        R.step("Bar sizes fixed by the user: " + ", ".join(x for x in (f"bottom {L}{bot[0]}" if bot else "", f"top {L}{top[0]}" if top else "") if x))
    out = {}
    for label, M, width in (("bottom (sagging)", M_sag, bf or b), ("top (hogging)", M_hog, b)):
        if not M:
            continue
        if width != b and hf and label.startswith("bottom"):
            # T-beam: check NA within flange
            Mf = (0.45 * fc * width * hf * (d - hf / 2) if code == "BS" else 0.567 * fc * width * hf * (d - hf / 2)) / 1e6
            if M <= Mf:
                R.step(f"T-beam: Mf = {Mf:.1f} kN·m ≥ M → neutral axis in flange, design as {width}-wide rectangle")
            else:
                width = b
                R.warnings.append("Neutral axis below flange – designed conservatively as rectangular web.")
        f = flexure(code, M, width, d, d2, fc, fyd if code == "BS" else fy)
        Amin = (0.0013 if code == "BS" else max(0.26 * c["fctm"] / fy, 0.0013)) * b * (h if code == "BS" else d)
        Areq = max(f["As"], Amin)
        user = bot if label.startswith("bottom") else top
        bars = choose_bars(Areq, b, cover, link, dias=user or (12, 16, 20, 25, 32))
        bars["label"] = f"{bars['n']}{L}{bars['dia']}" + (" (2 layers)" if bars.get("clear", 1) == 0 else "")
        if user and bars.get("clear", 1) == 0:
            R.warnings.append(f"{L}{user[0]} {label}: {bars['n']} bars do not fit in one layer of a {b} mm beam – "
                              "use a larger bar size or a wider beam.")
        R.step(f"{label}: M = {M:.1f} kN·m, K = {f['K']:.4f} (K' = {f['Kp']}), z = {f['z']:.0f} mm, "
               f"As,req = {f['As']:.0f} mm² (min {Amin:.0f}) → provide {bars['label']} ({bars['As']:.0f} mm²)")
        R.add(f"Flexure {label}", "3.4.4.4" if code == "BS" else "6.1 / UK NA", Areq, bars["As"], "mm²")
        out[label] = {**bars, "As_req": f["As"]}
        if f["As2"] > 0:
            b2 = choose_bars(f["As2"], b, cover, link, dias=(top if label.startswith("bottom") else bot) or (12, 16, 20, 25))
            b2["label"] = f"{b2['n']}{L}{b2['dia']}"
            out[label + " compression"] = b2
            R.step(f"Compression steel required As' = {f['As2']:.0f} mm² → {b2['label']}")
        R.add(f"Max steel {label}", "3.12.6.1" if code == "BS" else "9.2.1.1(3)", bars["As"], 0.04 * b * h, "mm²")
    As_t = out.get("top (hogging)" if cant else "bottom (sagging)", {"As": 2 * REBAR[16], "As_req": 0})
    # shear
    if V:
        if code == "BS":
            v = V * 1e3 / (b * d)
            vc = vc_bs(As_t["As"], b, d, fc)
            vmax = min(0.8 * math.sqrt(fc), 5.0)
            R.add("Shear stress v ≤ 0.8√fcu", "3.4.5.2", v, vmax, "N/mm²")
            if v < vc + 0.4:
                Asv_sv = 0.4 * b / (0.95 * fyv)
                kind = "minimum"
            else:
                Asv_sv = b * (v - vc) / (0.95 * fyv)
                kind = "designed"
            sv_max = 0.75 * d
            R.step(f"v = {v:.2f} N/mm², vc = {vc:.2f} N/mm² → {kind} links Asv/sv = {Asv_sv:.3f} mm²/mm")
        else:
            vrd = vrdc_ec(As_t["As"], b, d, fc)
            VRdc = vrd * b * d / 1e3
            z = 0.9 * d
            nu1 = 0.6 * (1 - fc / 250)
            cot = 2.5
            VRdmax = b * z * nu1 * fc / 1.5 / (cot + 1 / cot) / 1e3
            if V > VRdmax:
                cot = 1.0
                VRdmax = b * z * nu1 * fc / 1.5 / 2 / 1e3
            R.add("VEd ≤ VRd,max", "6.2.3(3)", V, VRdmax, "kN", f"cotθ = {cot}")
            rho_min = 0.08 * math.sqrt(fc) / fyv
            Asv_sv = max(V * 1e3 / (z * 0.87 * fyv * cot) if V > VRdc else 0, rho_min * b)
            kind = "designed" if V > VRdc else "minimum"
            sv_max = 0.75 * d
            R.step(f"VRd,c = {VRdc:.1f} kN; {kind} links Asw/s = {Asv_sv:.3f} mm²/mm (ρw,min = {rho_min:.5f})")
        legs = 2
        sv = min(sv_max, legs * REBAR[link] / Asv_sv)
        sv = max(75, int(sv // 25 * 25))
        R.add("Links Asv/sv provided", "3.4.5.3" if code == "BS" else "6.2.3", Asv_sv, legs * REBAR[link] / sv, "mm²/mm")
        out["links"] = {"label": f"{L}{link}@{sv} ({legs} legs)", "dia": link, "s": sv}
    # deflection
    if span:
        prov = As_t["As"]; req = max(As_t.get("As_req", 0), 1)
        if code == "BS":
            basic = {"ss": 20, "cont": 26, "cant": 7}.get(support, 20)
            if span > 10 and support != "cant":
                basic *= 10 / span
            fs = 2 * fy * req / (3 * prov)
            Mbd = (M_hog if cant else M_sag) * 1e6 / (b * d * d) if (M_hog if cant else M_sag) else 0.5
            mf = min(0.55 + (477 - fs) / (120 * (0.9 + Mbd)), 2.0)
            allow = basic * mf
            R.step(f"Deflection (3.4.6): basic L/d = {basic:.1f}, fs = {fs:.0f}, MF = {mf:.2f} → allowable {allow:.1f}")
        else:
            K = {"ss": 1.0, "cont": 1.3, "int": 1.5, "cant": 0.4}.get(support, 1.0)
            r0 = math.sqrt(fc) * 1e-3
            rho = req / (b * d)
            if rho <= r0:
                ld = K * (11 + 1.5 * math.sqrt(fc) * r0 / rho + 3.2 * math.sqrt(fc) * (r0 / rho - 1) ** 1.5)
            else:
                ld = K * (11 + 1.5 * math.sqrt(fc) * r0 / rho)
            ld *= min(prov / req, 1.5)
            if span > 7 and support != "cant":
                ld *= 7 / span
            allow = ld
            R.step(f"Deflection (7.4.2 eq.7.16): ρ = {rho:.4f}, ρ0 = {r0:.4f}, allowable L/d = {allow:.1f}")
        chk = R.add("Span/effective depth", "3.4.6" if code == "BS" else "7.4.2", span * 1000 / d, allow, "–")
        ld_fail = span * 1000 / d > allow
        if ld_fail:
            h_req = math.ceil((span * 1000 / allow + cover + link + dia_guess / 2) / 25) * 25
            R.warnings.append(f"Deflection governs: increase depth to about h = {h_req} mm, or use post-tensioning (see below).")
            R.outputs["h_required_mm"] = h_req
        # post-tensioning option
        long_span = (cant and span >= 3.0) or (not cant and span >= 9.0)
        if pt or ld_fail or long_span:
            # permanent load to balance; a point load P is replaced by the UDL giving the same moment (2P/L)
            wg = ((gk or 0) + 2 * (Pg or 0) / max(span, 0.1)) if (gk or Pg) else b * h * 24e-6
            o = pt_option(code, b, h, span, support, wg, cover, link, fc)
            if o:
                R.outputs["post_tensioning"] = o
                R.step(f"Post-tensioning option (preliminary, load balancing): balance w = {o['w_balanced_kNm']} kN/m "
                       f"with drape e = {o['e_mm']} mm → P = wL²/({'2' if cant else '8' if support == 'ss' else '10'}e) = {o['P_req_kN']} kN "
                       f"→ {o['n_strands']} no. {o['strand']} at {o['P_eff_per_strand_kN']} kN effective each; "
                       f"mean precompression {o['precompression_Nmm2']} N/mm²")
                R.warnings.append(
                    f"Post-tensioning: about {o['n_strands']} × 15.2 mm strands ({o['P_req_kN']:.0f} kN effective) would balance the permanent load"
                    + (", anchored at the back span / supporting beam and profiled high over the support" if cant else ", draped parabolically")
                    + ". Keep the designed rebars as the bonded/ULS reinforcement; PT controls deflection and cracking. "
                    "Final PT design (losses, anchorage zones, transfer stresses) by a PT specialist to "
                    + ("BS 8110 Section 4 / Concrete Society TR43." if code == "BS" else "EC2 5.10 / Concrete Society TR43.")
                    + (" " + " ".join(o["notes"]) if o["notes"] else ""))
        if cant:
            R.warnings.append("Cantilever: anchor the top bars into the back span or support at least a full tension "
                              "lap/anchorage length beyond the face, and check the back span against uplift/overturning.")
    R.outputs["reinforcement"] = out
    R.outputs["detail"] = {"b": b, "h": h, "cover": cover, "bottom": out.get("bottom (sagging)", {}).get("label", f"2{L}{(bot or (12,))[0]}"),
                           "top": out.get("top (hogging)", {}).get("label", f"2{L}{(top or (12,))[0]}"),
                           "links": out.get("links", {}).get("label", f"{L}8@200")}
    return R


# ============================================================================ slabs
ONEWAY_COEF = {  # BS 8110 Table 3.12 (moments ×FL, shears ×F)
    "end_support": 0.0, "end_span": 0.086, "first_interior_support": -0.086,
    "interior_span": 0.063, "interior_support": -0.063,
}


def slab(code="BS", lx=4.0, ly=6.0, h=175, cover=25, grade=None, fy=None, gk=5.0, qk=2.5,
         support="ss", continuous_spans=1, bar_dia=None) -> DesignResult:
    """Slab design. One-way if ly/lx > 2 (or continuous_spans>1 one-way), else two-way simply supported (BS 8110 eq.13)."""
    code = standards.code(code)
    c, fy, fyd = _mat(code, grade, fy)
    fc = c["fcu"] if code == "BS" else c["fck"]
    L = _letter(code)
    n = (1.4 * gk + 1.6 * qk) if code == "BS" else (1.35 * gk + 1.5 * qk)
    d = h - cover - 6
    R = DesignResult("rc-slab", code, f"RC slab {lx}×{ly} m, h = {h}",
                     inputs={"lx": lx, "ly": ly, "h": h, "gk": gk, "qk": qk, "support": support, "cover": cover})
    R.step(f"Design load n = {n:.2f} kN/m² (gk = {gk}, qk = {qk}); d = {d:.0f} mm")
    _grade_note(R, code, c)
    ratio = ly / lx
    res = {}
    if support == "cant":
        R.step(f"Cantilever slab (balcony/canopy), projection lx = {lx} m: M = n·lx²/2, main bars in the TOP")
        Ms = {"top (cantilever)": n * lx ** 2 / 2}
        V = n * lx
    elif ratio > 2 or continuous_spans > 1:
        R.step("One-way spanning slab")
        if continuous_spans > 2 and code == "BS":
            F = n * lx
            Ms = {"span": ONEWAY_COEF["end_span"] * F * lx, "support": abs(ONEWAY_COEF["first_interior_support"]) * F * lx}
            V = 0.6 * F
            R.step(f"BS 8110 Table 3.12 coefficients: F = {F:.1f} kN/m → end span M = 0.086FL = {Ms['span']:.1f} kN·m/m")
        else:
            Ms = {"span": n * lx ** 2 / 8}
            V = n * lx / 2
    else:
        a4 = ratio ** 4
        asx = a4 / (8 * (1 + a4))
        asy = ratio ** 2 / (8 * (1 + a4))
        Ms = {"short span": asx * n * lx ** 2, "long span": asy * n * lx ** 2}
        V = n * lx / 2 * 0.67
        R.step(f"Two-way simply supported (BS 8110 eq. 13/14): αsx = {asx:.3f}, αsy = {asy:.3f}")
    Amin = (0.0013 if code == "BS" else max(0.26 * c["fctm"] / fy, 0.0013)) * 1000 * h
    for k, M in Ms.items():
        dd = d if k != "long span" else d - 10
        f = flexure(code, M, 1000, dd, 30, fc, fyd if code == "BS" else fy)
        req = max(f["As"], Amin)
        sp = choose_spacing(req, dias=_dias(bar_dia, (10, 12, 16, 20)), smax=min(3 * dd, 300) if code == "BS" else min(3 * h, 400))
        sp["label"] = f"{L}{sp['dia']}@{sp['s']}"
        R.step(f"{k}: M = {M:.1f} kN·m/m, As,req = {f['As']:.0f} mm²/m → {sp['label']} ({sp['As']:.0f} mm²/m)")
        R.add(f"Flexure – {k}", "3.5" if code == "BS" else "6.1", req, sp["As"], "mm²/m")
        res[k] = sp
    if code == "BS":
        v = V * 1e3 / (1000 * d)
        vc = vc_bs(list(res.values())[0]["As"], 1000, d, fc, links=False)
        R.add("Shear v ≤ vc (no links)", "3.5.5", v, vc, "N/mm²")
        basic = {"ss": 20, "cant": 7}.get(support, 26)
        allow = basic * 1.4
    else:
        vr = vrdc_ec(list(res.values())[0]["As"], 1000, d, fc)
        R.add("Shear VEd ≤ VRd,c", "6.2.2", V, vr * 1000 * d / 1e3, "kN/m")
        allow = 20 * {"ss": 1.0, "cant": 0.4}.get(support, 1.3) * 1.3
    R.add("Span/depth", "3.4.6" if code == "BS" else "7.4.2", lx * 1000 / d, allow, "–", "approx. MF")
    if support == "cant":
        R.warnings.append("Cantilever slab: top bars must run back into the internal slab at least the cantilever length "
                          "(or a full anchorage length, whichever is more); provide distribution bars and edge U-bars.")
        if lx >= 2.0:
            o = pt_option(code, 1000, h, lx, "cant", gk, cover, 0, fc)
            if o:
                R.outputs["post_tensioning"] = o
                R.warnings.append(f"Long cantilever slab: post-tensioning (≈{o['n_strands']} strands per metre width) or a "
                                  "deeper/back-propped slab may be needed – PT specialist to confirm.")
    R.outputs["reinforcement"] = res
    return R


# ============================================================================ columns
def _bars_layout(b, h, n, dia, cover, link):
    """Symmetric layout: returns list of (y_from_top_along_h, As) for bending about the axis parallel to b."""
    e = cover + link + dia / 2
    a = REBAR[dia]
    per_face = max(2, n // 2 if n <= 4 else (n - 4) // 4 + 2)
    # faces perpendicular to h (top/bottom) take per_face bars each; remainder along sides
    rem = n - 2 * per_face
    pos = [(e, per_face * a), (h - e, per_face * a)]
    if rem > 0:
        k = rem // 2
        for i in range(1, k + 1):
            y = e + (h - 2 * e) * i / (k + 1)
            pos.append((y, 2 * a))
    return pos


def section_moment(code, b, h, bars, N, fc, fy):
    """Moment capacity (kN·m) of rectangular section for axial load N (kN, compression +)."""
    Es, ecu = 200000.0, 0.0035
    if code == "BS":
        fcd, lam = 0.45 * fc, 0.9
        fyd = 0.95 * fy
    else:
        fcd, lam = 0.567 * fc, 0.8
        fyd = fy / 1.15

    def forces(x):
        s = min(lam * x, h)
        Cc = fcd * b * s
        Mc = Cc * (h / 2 - s / 2)
        Nt, Mt = Cc, Mc
        for y, A in bars:
            eps = ecu * (x - y) / x if x > 0 else -fyd / Es
            sig = max(min(Es * eps, fyd), -fyd)
            if y < s:
                sig -= fcd
            Nt += sig * A
            Mt += sig * A * (h / 2 - y)
        return Nt, Mt

    Nn = N * 1e3
    lo, hi = 1e-3, 50 * h
    if forces(hi)[0] < Nn:
        return 0.0
    if forces(lo)[0] > Nn:
        return forces(lo)[1] / 1e6
    for _ in range(80):
        mid = (lo + hi) / 2
        if forces(mid)[0] < Nn:
            lo = mid
        else:
            hi = mid
    return forces((lo + hi) / 2)[1] / 1e6


def column(code="BS", b=300, h=300, cover=35, link=8, grade=None, fy=None, N=1200.0, Mx=40.0, My=20.0,
           lex=3.0, ley=3.0, braced=True, title=None, main_dia=None) -> DesignResult:
    """Rectangular column: Mx bends about the axis parallel to b (lever arm h), My about axis parallel to h."""
    code = standards.code(code)
    c, fy, fyd = _mat(code, grade, fy)
    fc = c["fcu"] if code == "BS" else c["fck"]
    L = _letter(code)
    R = DesignResult("rc-column", code, title or f"RC column {b}×{h}",
                     inputs={"b": b, "h": h, "N": N, "Mx": Mx, "My": My, "lex": lex, "ley": ley, "grade": grade,
                             "braced": braced, "cover": cover})
    Mx, My = abs(Mx), abs(My)
    Ac = b * h
    _grade_note(R, code, c)
    # slenderness + additional moments
    if code == "BS":
        limit = 15 if braced else 10
        sx, sy = lex * 1000 / h, ley * 1000 / b
        R.step(f"Slenderness (3.8.1.3): lex/h = {sx:.1f}, ley/b = {sy:.1f}, limit {limit} → "
               f"{'short' if max(sx, sy) < limit else 'slender'}")
        emin = min(0.05 * h, 20) / 1000, min(0.05 * b, 20) / 1000
        Madd_x = N * (sx ** 2 / 2000) * h / 1000 if sx >= limit else 0
        Madd_y = N * (sy ** 2 / 2000) * b / 1000 if sy >= limit else 0
        Mx_d = max(Mx + Madd_x, N * emin[0])
        My_d = max(My + Madd_y, N * emin[1])
        if Madd_x or Madd_y:
            R.step(f"Additional moments (3.8.3): Madd,x = {Madd_x:.1f}, Madd,y = {Madd_y:.1f} kN·m")
    else:
        fcd = 0.567 * fc
        n = N * 1e3 / (Ac * fcd)
        lam_lim = 20 * 0.7 * 1.1 * 0.7 / math.sqrt(max(n, 0.05))
        lx, ly = lex * 1000 / (h / math.sqrt(12)), ley * 1000 / (b / math.sqrt(12))
        R.step(f"Slenderness (5.8.3.1): λx = {lx:.1f}, λy = {ly:.1f}, λlim = {lam_lim:.1f}")
        def m2(lam, l0, dd):
            if lam <= lam_lim:
                return 0.0
            curv = (fy / 1.15) / (200000 * 0.45 * dd)
            return N * curv * (l0 * 1000) ** 2 / 10 / 1000
        dx, dy = h - cover - link - 10, b - cover - link - 10
        M2x, M2y = m2(lx, lex, dx), m2(ly, ley, dy)
        eix, eiy = lex / 400, ley / 400
        e0x, e0y = max(h / 30, 20) / 1000, max(b / 30, 20) / 1000
        Mx_d = max(Mx + N * eix + M2x, N * e0x)
        My_d = max(My + N * eiy + M2y, N * e0y)
        R.step(f"Imperfections ei = l0/400; nominal curvature M2,x = {M2x:.1f}, M2,y = {M2y:.1f} kN·m")
    R.step(f"Design moments: Mx = {Mx_d:.1f} kN·m, My = {My_d:.1f} kN·m, N = {N:.0f} kN")
    best = None
    for n_b in (4, 6, 8, 10, 12, 16):
        for dia in _dias(main_dia, (12, 16, 20, 25, 32)):
            As = n_b * REBAR[dia]
            if As < (0.004 * Ac if code == "BS" else max(0.1 * N * 1e3 / fyd, 0.002 * Ac)):
                continue
            if As > 0.06 * Ac if code == "BS" else As > 0.04 * Ac:
                continue
            clear = (b - 2 * cover - 2 * link - (n_b // 2 if n_b <= 4 else (n_b - 4) // 4 + 2) * dia)
            if clear < 0:
                continue
            bx = _bars_layout(b, h, n_b, dia, cover, link)
            by = _bars_layout(h, b, n_b, dia, cover, link)
            Mrx = section_moment(code, b, h, bx, N, fc, fy)
            Mry = section_moment(code, h, b, by, N, fc, fy)
            if Mrx <= 0 or Mry <= 0:
                continue
            if code == "BS":
                hp, bp = h - cover - link - dia / 2, b - cover - link - dia / 2
                beta = _interp(BETA_BIAX, N * 1e3 / (b * h * fc))
                if Mx_d / hp >= My_d / bp:
                    Meq, cap = Mx_d + beta * hp / bp * My_d, Mrx
                else:
                    Meq, cap = My_d + beta * bp / hp * Mx_d, Mry
                util = Meq / cap
            else:
                NRd = (Ac * 0.567 * fc + As * fyd) / 1e3
                a = _interp([(0.1, 1.0), (0.7, 1.5), (1.0, 2.0)], N / NRd)
                util = ((Mx_d / Mrx) ** a + (My_d / Mry) ** a)
            if util <= 1.0 and (best is None or As < best["As"]):
                best = {"n": n_b, "dia": dia, "As": As, "Mrx": Mrx, "Mry": Mry, "util": util}
            if util <= 1.0:
                break
    if best is None:
        R.warnings.append("No practical arrangement found – increase section size or concrete grade.")
        R.add("Section capacity", "3.8.4" if code == "BS" else "5.8 / 6.1", N, (0.45 * fc * Ac + 0.06 * Ac * fyd) / 1e3, "kN")
        return R
    Nmax = ((0.4 * fc * Ac + 0.75 * best["As"] * fy) if code == "BS" else (0.567 * fc * Ac + best["As"] * fyd)) / 1e3
    R.add("Axial N ≤ Nuz", "eq. 38" if code == "BS" else "6.1", N, Nmax, "kN")
    R.add("Biaxial bending interaction", "3.8.4.5" if code == "BS" else "5.8.9 eq.5.39", best["util"], 1.0, "–")
    lk = max(6 if code == "EC" else 8, best["dia"] / 4)
    lk = 8 if lk <= 8 else 10
    sl = int(min(12 * best["dia"] if code == "BS" else min(20 * best["dia"], b, 400), 300) // 25 * 25)
    R.step(f"Provide {best['n']}{L}{best['dia']} (As = {best['As']:.0f} mm², {100*best['As']/Ac:.2f}%) "
           f"→ Mrx = {best['Mrx']:.1f}, Mry = {best['Mry']:.1f} kN·m; links {L}{lk}@{sl}")
    R.outputs["detail"] = {"b": b, "h": h, "main": f"{best['n']}{L}{best['dia']}", "links": f"{L}{lk}@{sl}",
                           "As": best["As"], "rho_pct": round(100 * best["As"] / Ac, 2)}
    return R


# ============================================================================ foundations
def pad_footing(code="BS", col_b=300, col_h=300, Gk=600.0, Qk=300.0, M=0.0, q_allow=150.0, h=None,
                grade=None, fy=None, cover=50, ratio=1.0, bar_dia=None) -> DesignResult:
    code = standards.code(code)
    c, fy, fyd = _mat(code, grade, fy)
    fc = c["fcu"] if code == "BS" else c["fck"]
    L = _letter(code)
    Ns = Gk + Qk
    Nu = (1.4 * Gk + 1.6 * Qk) if code == "BS" else (1.35 * Gk + 1.5 * Qk)
    R = DesignResult("pad-footing", code, f"Pad footing under {col_b}×{col_h} column",
                     inputs={"Gk": Gk, "Qk": Qk, "M": M, "q_allow": q_allow, "grade": grade, "col_b": col_b, "col_h": col_h, "cover": cover})
    _grade_note(R, code, c)
    A = 1.1 * Ns / q_allow
    B = math.sqrt(A / ratio)
    B = math.ceil(B * 1000 / 50) * 50
    D = math.ceil(B * ratio / 50) * 50
    if M:
        # enlarge until no tension and pressure ok
        while True:
            P = 1.1 * Ns / (B * D / 1e6)
            e = M / Ns
            qmax = P * (1 + 6 * e / (D / 1000))
            if qmax <= q_allow and e <= D / 6000:
                break
            B += 50; D = math.ceil(B * ratio / 50) * 50
    R.step(f"Service load {Ns:.0f} kN (+10% self-weight) / q_allow {q_allow} kN/m² → A,req = {A:.2f} m² "
           f"→ provide {B:.0f} × {D:.0f} mm")
    qs = 1.1 * Ns / (B * D / 1e6)
    R.add("Bearing pressure (SLS)", "BS 8004" if code == "BS" else "EN 1997-1", qs * (1 + (6 * M / Ns / (D / 1000) if M else 0)), q_allow, "kN/m²")
    qu = Nu / (B * D / 1e6)
    a = (D - col_h) / 2 / 1000
    Mu = qu * (B / 1000) * a * a / 2
    hh = h or max(300, math.ceil((a * 1000 * 0.45 + cover) / 50) * 50)
    for _ in range(20):
        d = hh - cover - 16
        f = flexure(code, Mu, B, d, 50, fc, fyd if code == "BS" else fy)
        # punching
        if code == "BS":
            u = 2 * (col_b + col_h) + 12 * d
            inside = (col_b + 3 * d) * (col_h + 3 * d) / 1e6
            Vp = Nu - qu * min(inside, B * D / 1e6)
            vp = Vp * 1e3 / (u * d)
            vc = vc_bs(max(f["As"], 0.0013 * B * hh), B, d, fc, links=False)
            vface = Nu * 1e3 / (2 * (col_b + col_h) * d)
            vline_V = qu * (B / 1000) * max(a - d / 1000, 0)
            vl = vline_V * 1e3 / (B * d)
            ok = vp <= vc and vl <= vc and vface <= min(0.8 * math.sqrt(fc), 5)
        else:
            worst = 0.0
            vrd = vrdc_ec(max(f["As"], 0.0013 * B * hh), B, d, fc)
            for aa in (d, 1.5 * d, 2 * d):
                u = 2 * (col_b + col_h) + 2 * math.pi * aa
                area = (col_b * col_h + 2 * aa * (col_b + col_h) + math.pi * aa * aa) / 1e6
                Vred = Nu - qu * min(area, B * D / 1e6)
                vEd = Vred * 1e3 / (u * d)
                cap = vrd * 2 * d / aa
                worst = max(worst, vEd / cap)
            vp, vc = worst, 1.0
            vline_V = qu * (B / 1000) * max(a - d / 1000, 0)
            vl = vline_V * 1e3 / (B * d) / vrd
            vface = Nu * 1e3 / (2 * (col_b + col_h) * d)
            ok = worst <= 1.0 and vl <= 1.0 and vface <= 0.5 * 0.6 * (1 - fc / 250) * fc / 1.5
        if ok or h:
            break
        hh += 50
    R.step(f"ULS pressure qu = {qu:.1f} kN/m²; cantilever a = {a*1000:.0f} mm, M at column face = {Mu:.1f} kN·m; "
           f"h = {hh} mm, d = {d:.0f} mm")
    Amin = 0.0013 * B * hh
    req = max(f["As"], Amin)
    per_m = req / (B / 1000)
    sp = choose_spacing(per_m, dias=_dias(bar_dia, (12, 16, 20, 25)), smax=250)
    sp["label"] = f"{L}{sp['dia']}@{sp['s']} B.W."
    nbar = math.ceil(B / sp["s"]) + 1
    R.step(f"As,req = {f['As']:.0f} mm² (min {Amin:.0f}) → {sp['label']} bottom both ways ({nbar} bars each way)")
    R.add("Flexure (both ways)", "3.11.2.2" if code == "BS" else "9.8.2", per_m, sp["As"], "mm²/m")
    if code == "BS":
        R.add("Punching shear at 1.5d", "3.7.7", vp, vc, "N/mm²")
        R.add("Shear at d from face", "3.11.3.3", vl, vc, "N/mm²")
        R.add("Shear at column face ≤ 0.8√fcu", "3.7.6", vface, min(0.8 * math.sqrt(fc), 5), "N/mm²")
    else:
        R.add("Punching (control perimeters ≤ 2d)", "6.4.4", vp, 1.0, "–")
        R.add("Beam shear at d", "6.2.2", vl, 1.0, "–")
    R.outputs["detail"] = {"B": B, "D": D, "h": hh, "bars": sp["label"], "n_each_way": nbar,
                           "concrete_m3": round(B * D * hh / 1e9, 3),
                           "steel_kg": round(2 * nbar * (B / 1000 - 2 * cover / 1000 + 0.3) * standards.bar_mass(sp["dia"]), 1),
                           "starter": "as column main bars"}
    return R


def strip_footing(code="BS", wall_t=225, Gk=60.0, Qk=20.0, q_allow=100.0, grade="C25/30", fy=None,
                  cover=50, h=None, bar_dia=None) -> DesignResult:
    code = standards.code(code)
    c, fy, fyd = _mat(code, grade, fy)
    fc = c["fcu"] if code == "BS" else c["fck"]
    L = _letter(code)
    Ns = Gk + Qk
    Nu = (1.4 * Gk + 1.6 * Qk) if code == "BS" else (1.35 * Gk + 1.5 * Qk)
    B = max(math.ceil(1.1 * Ns / q_allow * 1000 / 50) * 50, wall_t + 300, 450)
    hh = h or max(225, math.ceil(((B - wall_t) / 2 * 0.4 + cover) / 25) * 25)
    d = hh - cover - 6
    qu = Nu / (B / 1000)
    a = (B - wall_t) / 2 / 1000
    M = qu * a * a / 2
    f = flexure(code, M, 1000, d, 50, fc, fyd if code == "BS" else fy)
    req = max(f["As"], 0.0013 * 1000 * hh)
    sp = choose_spacing(req, dias=_dias(bar_dia, (10, 12, 16)), smax=250)
    R = DesignResult("strip-footing", code, f"Strip footing under {wall_t} mm wall",
                     inputs={"Gk": Gk, "Qk": Qk, "q_allow": q_allow, "wall_t": wall_t, "cover": cover})
    _grade_note(R, code, c)
    R.step(f"Width B = {B} mm, thickness h = {hh} mm; qu = {qu:.1f} kN/m², M = {M:.1f} kN·m/m")
    R.add("Bearing (SLS)", "BS 8004" if code == "BS" else "EN 1997-1", 1.1 * Ns / (B / 1000), q_allow, "kN/m²")
    R.add("Transverse flexure", "3.11" if code == "BS" else "9.8", req, sp["As"], "mm²/m")
    V = qu * max(a - d / 1000, 0)
    if code == "BS":
        R.add("Shear at d", "3.11.3.3", V * 1e3 / (1000 * d), vc_bs(sp["As"], 1000, d, fc, False), "N/mm²")
    else:
        R.add("Shear at d", "6.2.2", V, vrdc_ec(sp["As"], 1000, d, fc) * d, "kN/m")
    dist = choose_spacing(0.0013 * B * hh / (B / 1000) * 0.5, dias=(10, 12), smax=300)
    R.outputs["detail"] = {"B": B, "h": hh, "transverse": f"{L}{sp['dia']}@{sp['s']}",
                           "distribution": f"{L}{dist['dia']}@{dist['s']}", "concrete_m3_per_m": round(B * hh / 1e6, 3)}
    return R


def foundation_advisor(N_col_kN=800.0, q_allow=150.0, grid_x=5.0, grid_y=5.0, n_cols=12) -> dict:
    """Simple guidance on foundation type from load intensity vs bearing capacity."""
    A_pad = 1.1 * N_col_kN / q_allow
    side = math.sqrt(A_pad)
    ratio_cover = n_cols * A_pad / (n_cols * grid_x * grid_y)
    if q_allow < 50:
        t, why = "Piled foundation", "very low allowable bearing pressure (< 50 kN/m²)"
    elif ratio_cover > 0.5:
        t, why = "Raft foundation", f"pads would cover {ratio_cover*100:.0f}% of the plan area"
    elif side > 0.6 * min(grid_x, grid_y):
        t, why = "Combined / strip footings", f"pad side {side:.2f} m is large relative to the column grid"
    else:
        t, why = "Isolated pad footings", f"pad ≈ {side:.2f} m square is economical"
    return {"recommendation": t, "reason": why, "pad_side_m": round(side, 2), "coverage": round(ratio_cover, 3)}
