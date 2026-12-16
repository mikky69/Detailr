"""Composite (steel–concrete) and non-composite floor beams.

BS 5950-3.1 (code="BS") / BS EN 1994-1-1 + UK NA (code="EC").
Simply-supported secondary beam with a solid slab or a profiled metal deck
spanning perpendicular to the beam, headed studs.
"""
from __future__ import annotations

import math

from .. import standards
from ..sections import steel as lib
from .common import DesignResult
from . import steel as steel_design

QK_BS = {25: 95, 30: 100, 35: 104, 40: 109}   # 19 mm × 100 mm studs, BS 5950-3.1 Table 5


def _plastic_moment(s, fy, Nc, hc_top, slab_depth_to_steel):
    """Rigid-plastic moment of composite section with concrete force Nc (N) acting at hc_top/2 from slab top.
    Steel top flange is at depth slab_depth_to_steel below slab top. Returns N·mm."""
    rects = [  # (top_y, height, width) from steel top
        (0.0, s.tf, s.b), (s.tf, s.h - 2 * s.tf, s.tw), (s.h - s.tf, s.tf, s.b)]
    As = s.A
    # find steel PNA depth yp (from steel top) such that  Nc + fy*Acomp = fy*(As - Acomp)
    def comp_area(yp):
        a = 0
        for y0, hh, w in rects:
            a += max(min(yp, y0 + hh) - y0, 0) * w
        return a
    target = (fy * As - Nc) / (2 * fy)   # required steel compression area
    if target <= 0:
        yp = 0.0
    else:
        lo, hi = 0.0, s.h
        for _ in range(60):
            mid = (lo + hi) / 2
            if comp_area(mid) < target:
                lo = mid
            else:
                hi = mid
        yp = (lo + hi) / 2
    # moments about slab top
    M = -Nc * hc_top / 2  # compression (negative sense) – take tension positive * lever
    Mt = 0.0
    for y0, hh, w in rects:
        # compression part
        c0, c1 = y0, min(max(yp, y0), y0 + hh)
        t0, t1 = max(yp, y0), y0 + hh
        if c1 > c0:
            Mt -= fy * (c1 - c0) * w * (slab_depth_to_steel + (c0 + c1) / 2)
        if t1 > t0:
            Mt += fy * (t1 - t0) * w * (slab_depth_to_steel + (t0 + t1) / 2)
    return Mt + M, yp


def beam(code="BS", section="UB 406x178x54", grade="S275", span=9.0, spacing=3.0, slab_h=130, deck_h=50,
         rib_spacing=300, rib_width=150, grade_c=None, stud_d=19, stud_h=100, studs_per_rib=1,
         gk=3.5, qk=4.0, construction_q=0.75, composite=True, title=None) -> DesignResult:
    code = standards.code(code)
    grade_c = grade_c or ("C25/30" if code == "BS" else "C30/37")
    s = lib.get(section)
    fy = standards.steel_fy(grade, s.tf, code)
    c = standards.concrete(grade_c)
    hc = slab_h - deck_h
    L = span * 1000
    R = DesignResult("composite-beam" if composite else "floor-beam", code,
                     title or f"{'Composite' if composite else 'Non-composite'} beam {s.name}",
                     inputs={"section": s.name, "span": span, "spacing": spacing, "slab_h": slab_h, "deck_h": deck_h,
                             "gk": gk, "qk": qk, "concrete": grade_c})
    gG, gQ = (1.4, 1.6) if code == "BS" else (1.35, 1.5)
    slab_w = (slab_h - deck_h / 2) * 1e-3 * 24 if deck_h else slab_h * 1e-3 * 24
    # construction stage (wet concrete + construction load), beam restrained by deck
    w_con = gG * (slab_w * spacing + s.mass * 9.81e-3) + gQ * construction_q * spacing
    Mcon = w_con * span ** 2 / 8
    R.step(f"Construction stage: wet slab {slab_w:.2f} kN/m², w = {w_con:.2f} kN/m, M = {Mcon:.1f} kN·m")
    bare = steel_design.member(code, s.name, grade, L=span, L_LT=0 if composite else span, My=Mcon,
                               Vy=w_con * span / 2)
    for ch in bare.checks:
        ch.name = "Construction: " + ch.name
        R.checks.append(ch)
    w = gG * (gk * spacing + s.mass * 9.81e-3) + gQ * qk * spacing
    M = w * span ** 2 / 8
    V = w * span / 2
    R.step(f"Normal stage: w = {gG}·({gk}·{spacing} + sw) + {gQ}·{qk}·{spacing} = {w:.2f} kN/m, "
           f"M = {M:.1f} kN·m, V = {V:.1f} kN")
    if not composite:
        nc = steel_design.member(code, s.name, grade, L=span, L_LT=0, My=M, Vy=V)
        R.checks += nc.checks
        I = s.Iy
        E = standards.steel_E(code)
        d = 5 * qk * spacing * L ** 4 / (384 * E * I)
        R.add("Imposed load deflection", "span/360", d, L / 360, "mm")
        return R
    beff = min(L / 4, spacing * 1000)
    if code == "BS":
        fcu = c["fcu"]
        Rc = 0.45 * fcu * beff * hc
        Qk = QK_BS.get(min(QK_BS, key=lambda k: abs(k - fcu)), 100) * (stud_d / 19) ** 2
        Qp = 0.8 * Qk
        if deck_h:
            k = min(0.85 / math.sqrt(studs_per_rib) * (rib_width / deck_h) * (stud_h / deck_h - 1),
                    1.0 if studs_per_rib == 1 else 0.8)
            Qp *= k
        else:
            k = 1.0
        R.step(f"Be = {beff:.0f} mm, Rc = 0.45·fcu·Be·(Ds−Dp) = {Rc/1e3:.0f} kN; Qk = {Qk:.0f} kN, k = {k:.2f}, "
               f"Qp = {Qp:.1f} kN per stud")
        Pstud = Qp * 1e3
        Fc = 0.45 * fcu
    else:
        fck = c["fck"]
        Rc = 0.85 * fck / 1.5 * beff * hc
        fu = 450
        alpha = 1.0 if stud_h / stud_d > 4 else 0.2 * (stud_h / stud_d + 1)
        P1 = 0.8 * fu * math.pi * stud_d ** 2 / 4 / 1.25
        P2 = 0.29 * alpha * stud_d ** 2 * math.sqrt(fck * c["Ecm"]) / 1.25
        PRd = min(P1, P2)
        if deck_h:
            kt = min(0.7 / math.sqrt(studs_per_rib) * (rib_width / deck_h) * (stud_h / deck_h - 1),
                     0.85 if studs_per_rib == 1 else 0.70)
        else:
            kt = 1.0
        Pstud = PRd * kt
        R.step(f"beff = {beff:.0f} mm, Nc,f = 0.85·fcd·beff·hc = {Rc/1e3:.0f} kN; PRd = min({P1/1e3:.1f}, {P2/1e3:.1f}) kN, "
               f"kt = {kt:.2f} → {Pstud/1e3:.1f} kN per stud")
        Fc = 0.85 * fck / 1.5
    Rs = s.A * fy
    n_half = (L / 2 / rib_spacing) * studs_per_rib if deck_h else (L / 2 / 150)
    n_half = math.floor(n_half)
    Nq = n_half * Pstud
    Nc = min(Rc, Rs, Nq)
    eta = Nq / min(Rc, Rs)
    R.step(f"Rs = A·fy = {Rs/1e3:.0f} kN; studs per half-span = {n_half} → Nq = {Nq/1e3:.0f} kN, "
           f"degree of shear connection η = {min(eta,1):.2f}")
    eta_min = max(1 - (355 / fy) * (0.75 - 0.03 * span), 0.4) if span <= 25 else 1.0
    R.add("Degree of shear connection η ≥ ηmin", "EN 1994 6.6.1.2" if code == "EC" else "BS 5950-3.1 5.5.2",
          eta_min, min(eta, 1.0) if eta < 1 else 1.0, "–", lower_is_better=True)
    xc = Nc / (Fc * beff)
    Mpl, yp = _plastic_moment(s, fy, Nc, xc, slab_h)
    Mpl /= 1e6
    R.step(f"Rigid-plastic analysis: concrete depth {xc:.0f} mm, steel PNA {yp:.0f} mm below top flange → "
           f"M,Rd = {Mpl:.1f} kN·m")
    R.add("Composite moment M ≤ M,Rd", "5.2" if code == "BS" else "6.2.1.3", M, Mpl, "kN·m")
    Av = s.tw * s.h if code == "BS" else max(s.A - 2 * s.b * s.tf + (s.tw + 2 * s.r) * s.tf, (s.h - 2 * s.tf) * s.tw)
    Vr = (0.6 * fy * Av if code == "BS" else Av * fy / math.sqrt(3)) / 1e3
    R.add("Vertical shear", "5.3" if code == "BS" else "6.2.2", V, Vr, "kN")
    # SLS deflection with transformed section
    E = standards.steel_E(code)
    n_mod = 10 if code == "BS" else E / (c["Ecm"] / 2)
    Ac = beff * hc / n_mod
    yc = slab_h - hc / 2 if deck_h else hc / 2
    ys = slab_h + s.h / 2
    yb = (Ac * (hc / 2) + s.A * ys) / (Ac + s.A)
    Ic = Ac * hc * hc / 12 + Ac * (yb - hc / 2) ** 2 + s.Iy + s.A * (ys - yb) ** 2
    d = 5 * qk * spacing * L ** 4 / (384 * E * Ic)
    if eta < 1:
        d *= 1 + 0.5 * (1 - min(eta, 1)) * (s.Iy and (Ic / s.Iy - 1))  # BS 5950-3 6.1.4 / EN 1994 partial interaction
    R.step(f"Modular ratio {n_mod:.1f}, Ic = {Ic/1e4:.0f} cm⁴ → imposed deflection {d:.1f} mm")
    R.add("Imposed load deflection ≤ L/360", "6.1" if code == "BS" else "7.3.1", d, L / 360, "mm")
    R.outputs.update({"studs": f"{int(2 * n_half)} No. {stud_d}×{stud_h} mm headed studs "
                               f"({studs_per_rib} per rib @ {rib_spacing} mm)", "beff": beff, "Mrd": Mpl,
                      "transverse": "A142 mesh minimum (check transverse shear to EN 1994 6.6.6 / BS 5950-3.1 5.6)"})
    return R
