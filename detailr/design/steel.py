"""Steel member, purlin, truss, connection and roofing design.

BS 5950-1:2000  (code="BS")  and  BS EN 1993-1-1 / -1-3 / -1-8 + UK NA (code="EC").
Forces: kN, kN·m; lengths in m unless stated; section geometry in mm.
Sign: N > 0 tension, N < 0 compression.
"""
from __future__ import annotations

import math

from .. import standards
from ..sections import steel as lib
from .common import DesignResult, perry, chi_ec, moment_factor_from_diagram

STRUT_ALPHA_BS = {"a": 2.0, "b": 3.5, "c": 5.5, "d": 8.0}
IMP_EC = {"a0": 0.13, "a": 0.21, "b": 0.34, "c": 0.49, "d": 0.76}


# ============================================================================ helpers
def _thk(s):
    return max(s.tf, s.tw)


def _classify_bs(s, py, Fc_N=0.0):
    e = math.sqrt(275 / py)
    fam = s.family
    if fam in ("UB", "UC", "PFC"):
        b_T = (s.b / 2 if fam != "PFC" else s.b) / s.tf
        d = s.h - 2 * s.tf - 2 * s.r
        d_t = d / s.tw
        fl = 1 if b_T <= 9 * e else 2 if b_T <= 10 * e else 3 if b_T <= 15 * e else 4
        r1 = min(max(Fc_N / (d * s.tw * py), -1), 1) if Fc_N > 0 else 0
        r2 = Fc_N / (s.A * py) if Fc_N > 0 else 0
        l1 = max(80 * e / (1 + r1), 40 * e)
        l2 = max(100 * e / (1 + 1.5 * r1), 40 * e)
        l3 = max(120 * e / (1 + 2 * r2), 40 * e)
        wb = 1 if d_t <= l1 else 2 if d_t <= l2 else 3 if d_t <= l3 else 4
        return max(fl, wb), {"b/T": b_T, "d/t": d_t, "eps": e, "limit3_web": l3, "limit3_fl": 15 * e}
    if fam == "SHS":
        bt = (s.b - 3 * s.tw) / s.tw
        c = 1 if bt <= 28 * e else 2 if bt <= 32 * e else 3 if bt <= 40 * e else 4
        return c, {"b/t": bt, "eps": e, "limit3_fl": 40 * e}
    if fam == "CHS":
        dt = s.h / s.tw
        c = 1 if dt <= 40 * e * e else 2 if dt <= 50 * e * e else 3 if dt <= 140 * e * e else 4
        return c, {"D/t": dt, "eps": e}
    if fam == "EA":
        bt = s.b / s.tw
        c = 3 if bt <= 15 * e and 2 * s.b / s.tw <= 24 * e else 4
        return c, {"b/t": bt, "eps": e, "limit3_fl": 15 * e}
    return 3, {"eps": e}


def _classify_ec(s, fy, NEd=0.0):
    e = math.sqrt(235 / fy)
    fam = s.family
    if fam in ("UB", "UC", "PFC"):
        c_f = ((s.b - s.tw - 2 * s.r) / 2 if fam != "PFC" else s.b - s.tw - s.r) / s.tf
        c_w = s.h - 2 * s.tf - 2 * s.r
        ct = c_w / s.tw
        fl = 1 if c_f <= 9 * e else 2 if c_f <= 10 * e else 3 if c_f <= 14 * e else 4
        if NEd > 0:
            alpha = min(max(0.5 * (1 + NEd * 1e3 / (c_w * s.tw * fy)), 0.5), 1.0)
            psi = max(2 * NEd * 1e3 / (s.A * fy) - 1, -1.0)
        else:
            alpha, psi = 0.5, -1.0
        l1 = 396 * e / (13 * alpha - 1) if alpha > 0.5 else 72 * e
        l2 = 456 * e / (13 * alpha - 1) if alpha > 0.5 else 83 * e
        l3 = 42 * e / (0.67 + 0.33 * psi) if psi > -1 else 124 * e
        wb = 1 if ct <= l1 else 2 if ct <= l2 else 3 if ct <= l3 else 4
        return max(fl, wb), {"c/tf": c_f, "c/tw": ct, "eps": e, "limit3_web": l3, "limit3_fl": 14 * e}
    if fam == "SHS":
        ct = (s.b - 3 * s.tw) / s.tw
        lim = (33, 38, 42) if NEd > 0 else (72, 83, 124)
        c = 1 if ct <= lim[0] * e else 2 if ct <= lim[1] * e else 3 if ct <= lim[2] * e else 4
        return c, {"c/t": ct, "eps": e, "limit3_fl": lim[2] * e}
    if fam == "CHS":
        dt = s.h / s.tw
        c = 1 if dt <= 50 * e * e else 2 if dt <= 70 * e * e else 3 if dt <= 90 * e * e else 4
        return c, {"d/t": dt, "eps": e}
    if fam == "EA":
        ht = s.b / s.tw
        c = 3 if ht <= 15 * e and s.b / s.tw <= 11.5 * e else 4
        return c, {"h/t": ht, "eps": e, "limit3_fl": 15 * e}
    return 3, {"eps": e}


def _curves(s, code):
    fam = s.family
    if code == "BS":
        if fam == "UB":
            return ("a", "b") if s.tf <= 40 else ("b", "c")
        if fam == "UC":
            return ("b", "c") if s.tf <= 40 else ("c", "d")
        if fam in ("SHS", "CHS"):
            return ("a", "a")
        return ("c", "c")
    if fam in ("UB", "UC"):
        if s.h / s.b > 1.2:
            return ("a", "b") if s.tf <= 40 else ("b", "c")
        return ("b", "c") if s.tf <= 100 else ("d", "d")
    if fam in ("SHS", "CHS"):
        return ("a", "a")
    if fam == "EA":
        return ("b", "b")
    return ("c", "c")


# ============================================================================ member
def member(code="BS", section="UB 457x191x67", grade="S275", L=6.0, Ly=None, Lz=None, L_LT=None,
           N=0.0, My=0.0, Mz=0.0, Vy=0.0, Vz=0.0, M_diagram=None, defl_mm=0.0, span_for_defl=None,
           defl_limit=360, destabilising=False, discontinuous_angle=False, connected_leg_bolted=False,
           title=None) -> DesignResult:
    code = standards.code(code)
    s = lib.get(section)
    Ly = Ly if Ly is not None else L
    Lz = Lz if Lz is not None else L
    L_LT = L_LT if L_LT is not None else Lz
    if destabilising:
        L_LT *= 1.2
    t = _thk(s)
    fy = standards.steel_fy(grade, t, code)
    E = standards.steel_E(code)
    Nc = max(-N, 0.0)
    Nt = max(N, 0.0)
    My, Mz, Vy = abs(My), abs(Mz), abs(Vy)
    mf = moment_factor_from_diagram(M_diagram or [])
    R = DesignResult("steel-member", code, title or f"Steel member {s.name}",
                     inputs={"section": s.name, "grade": grade, "L": L, "Ly": Ly, "Lz": Lz, "L_LT": L_LT,
                             "N": N, "My": My, "Mz": Mz, "V": Vy})
    R.step(f"Section {s.name}: A={s.A/100:.1f} cm², Iy={s.Iy/1e4:.0f} cm⁴, Iz={s.Iz/1e4:.0f} cm⁴, "
           f"Wpl,y={s.Wpl_y/1e3:.0f} cm³, iy={s.iy/10:.2f} cm, iz={s.iz/10:.2f} cm, mass {s.mass:.1f} kg/m")
    R.step(f"Grade {grade}, t = {t:.1f} mm → {'py' if code=='BS' else 'fy'} = {fy:.0f} N/mm², E = {E:.0f} N/mm²")
    if code == "BS":
        _member_bs(R, s, fy, E, Ly, Lz, L_LT, Nc, Nt, My, Mz, Vy, mf, discontinuous_angle, connected_leg_bolted)
    else:
        _member_ec(R, s, fy, E, Ly, Lz, L_LT, Nc, Nt, My, Mz, Vy, mf, discontinuous_angle, connected_leg_bolted)
    if defl_mm:
        sp = (span_for_defl or L) * 1000
        R.add("Deflection", "BS 5950 Tab.8" if code == "BS" else "EN 1993 NA 2.23", abs(defl_mm), sp / defl_limit,
              "mm", f"limit span/{defl_limit}")
    R.outputs["mass_kg_m"] = s.mass
    R.outputs["moment_factors"] = mf
    return R


def _member_bs(R, s, py, E, Ly, Lz, L_LT, Nc, Nt, Mx, My, Fv, mf, disc_angle, leg_bolted):
    cls, cinfo = _classify_bs(s, py, Nc * 1e3)
    R.step(f"Classification (BS 5950 Table 11/12): ε = {cinfo['eps']:.3f}; "
           + ", ".join(f"{k} = {v:.1f}" for k, v in cinfo.items() if k != "eps") + f" → Class {cls}")
    pyr = py
    if cls == 4:
        lim = cinfo.get("limit3_web") or cinfo.get("limit3_fl") or 1
        ratio = max(v for k, v in cinfo.items() if "/" in k)
        pyr = py * min(1.0, (lim / ratio) ** 2)
        R.warnings.append(f"Class 4 slender section – reduced design strength pyr = {pyr:.0f} N/mm² used (cl. 3.6.5).")
    R.outputs["class"] = cls
    # shear
    if s.family in ("UB", "UC", "PFC"):
        Av = s.tw * s.h
    elif s.family in ("SHS",):
        Av = s.A * 0.5
    elif s.family == "CHS":
        Av = 0.6 * s.A
    else:
        Av = 0.9 * s.b * s.tw
    Pv = 0.6 * pyr * Av / 1e3
    if Fv:
        R.add("Shear Fv ≤ Pv", "4.2.3", Fv, Pv, "kN", f"Av = {Av:.0f} mm²")
    # moment capacity
    S, Z = s.Wpl_y, s.Wel_y
    if cls <= 2:
        Mcx = min(pyr * S, 1.2 * pyr * Z) / 1e6
    else:
        Mcx = pyr * Z / 1e6
    if Fv > 0.6 * Pv and s.family in ("UB", "UC", "PFC"):
        rho = (2 * Fv / Pv - 1) ** 2
        Sv = s.tw * s.h ** 2 / 4
        Mcx = min(Mcx, pyr * (S - rho * Sv) / 1e6)
        R.step(f"High shear: ρ = {rho:.3f}, reduced Mcx = {Mcx:.1f} kN·m (4.2.5.3)")
    Mcy = (min(pyr * s.Wpl_z, 1.2 * pyr * s.Wel_z) if cls <= 2 else pyr * s.Wel_z) / 1e6
    if Mx:
        R.add("Moment Mx ≤ Mcx", "4.2.5", Mx, Mcx, "kN·m", f"Class {cls}")
    if My:
        R.add("Moment My ≤ Mcy", "4.2.5", My, Mcy, "kN·m")
    # LTB
    Mb = Mcx
    if Mx and s.family in ("UB", "UC", "PFC") and L_LT > 0:
        lam = L_LT * 1000 / s.iz
        v = 1 / (1 + 0.05 * (lam / s.x) ** 2) ** 0.25
        bw = 1.0 if cls <= 2 else Z / S
        lam_lt = s.u * v * lam * math.sqrt(bw)
        lam_l0 = 0.4 * math.sqrt(math.pi ** 2 * E / pyr)
        pb = perry(lam_lt, pyr, E, 7.0, lam_l0) if lam_lt > lam_l0 else pyr
        Mb = pb * (S if cls <= 2 else Z) / 1e6
        R.step(f"LTB (4.3.6): LE = {L_LT:.2f} m, λ = {lam:.1f}, u = {s.u:.3f}, x = {s.x:.1f}, v = {v:.3f}, "
               f"λLT = {lam_lt:.1f}, pb = {pb:.0f} N/mm², Mb = {Mb:.1f} kN·m, mLT = {mf['mLT']}")
        R.add("LTB: mLT·Mx ≤ Mb", "4.3.6", mf["mLT"] * Mx, Mb, "kN·m")
    # tension
    if Nt:
        Ae = s.A
        if s.family == "EA" and leg_bolted:
            a1 = s.b * s.tw
            a2 = s.A - a1
            Pt = pyr * (a1 + a2 - 0.5 * a2) / 1e3  # 4.6.3.1 simplified (Ae ~ Ag)
            note = "single angle bolted through one leg (4.6.3.1)"
        else:
            Pt = pyr * Ae / 1e3
            note = "Ae taken = Ag (no holes)"
        R.add("Tension Ft ≤ Pt", "4.6.1", Nt, Pt, "kN", note)
        if Mx or My:
            R.add("Tension + bending", "4.8.2", Nt / Pt + Mx / Mcx + (My / Mcy if My else 0), 1.0, "–")
    # compression
    if Nc:
        ca_x, ca_y = _curves(s, "BS")
        lam0 = 0.2 * math.sqrt(math.pi ** 2 * E / pyr)
        if s.family == "EA" and disc_angle:
            lv = Lz * 1000 / s.iv
            lam = max(0.85 * lv, 0.7 * lv + 15)
            pc = perry(lam, pyr, E, STRUT_ALPHA_BS["c"], lam0)
            Pcx = Pcy = s.A * pc / 1e3
            R.step(f"Discontinuous angle strut (4.7.10.2): λ = {lam:.1f}, pc = {pc:.0f} N/mm²")
        else:
            lx, ly = Ly * 1000 / s.iy, Lz * 1000 / s.iz
            if s.family == "EA":
                lx = ly = Lz * 1000 / s.iv
            pcx = perry(lx, pyr, E, STRUT_ALPHA_BS[ca_x], lam0)
            pcy = perry(ly, pyr, E, STRUT_ALPHA_BS[ca_y], lam0)
            Pcx, Pcy = s.A * pcx / 1e3, s.A * pcy / 1e3
            R.step(f"Compression (4.7.4): λx = {lx:.1f} (curve {ca_x}) pcx = {pcx:.0f}; "
                   f"λy = {ly:.1f} (curve {ca_y}) pcy = {pcy:.0f} N/mm²")
            if max(lx, ly) > 180:
                R.warnings.append(f"Slenderness {max(lx, ly):.0f} > 180 limit for members resisting loads other than wind (4.7.3.2).")
        Pc = min(Pcx, Pcy)
        R.add("Compression Fc ≤ Pc", "4.7.4", Nc, Pc, "kN")
        if Mx or My:
            loc = Nc / (s.A * pyr / 1e3) + Mx / Mcx + (My / Mcy if My else 0)
            R.add("Combined – cross-section", "4.8.3.2", loc, 1.0, "–")
            ov1 = Nc / Pc + mf["Cm"] * Mx / (pyr * Z / 1e6) + (My / (pyr * s.Wel_z / 1e6) if My else 0)
            ov2 = Nc / Pcy + mf["mLT"] * Mx / Mb + (My / (pyr * s.Wel_z / 1e6) if My else 0)
            R.add("Combined – member buckling (x)", "4.8.3.3.1", ov1, 1.0, "–", "simplified method")
            R.add("Combined – member buckling (LTB)", "4.8.3.3.1", ov2, 1.0, "–", "simplified method")


def _member_ec(R, s, fy, E, Ly, Lz, L_LT, Nc, Nt, My, Mz, Vz, mf, disc_angle, leg_bolted):
    gM0, gM1, gM2 = 1.0, 1.0, 1.25
    G = 81000.0
    cls, cinfo = _classify_ec(s, fy, Nc)
    R.step(f"Classification (EN 1993-1-1 Table 5.2): ε = {cinfo['eps']:.3f}; "
           + ", ".join(f"{k} = {v:.1f}" for k, v in cinfo.items() if k != "eps") + f" → Class {cls}")
    fyr = fy
    if cls == 4:
        lim = cinfo.get("limit3_web") or cinfo.get("limit3_fl") or 1
        ratio = max(v for k, v in cinfo.items() if "/" in k)
        fyr = fy * min(1.0, (lim / ratio) ** 2)
        R.warnings.append(f"Class 4 section – an effective-width analysis (EN 1993-1-5) is required; "
                          f"a reduced fy = {fyr:.0f} N/mm² has been used as an approximation.")
    R.outputs["class"] = cls
    Wy = s.Wpl_y if cls <= 2 else s.Wel_y
    Wz = s.Wpl_z if cls <= 2 else s.Wel_z
    Npl = s.A * fyr / gM0 / 1e3
    if s.family in ("UB", "UC"):
        hw = s.h - 2 * s.tf
        Av = max(s.A - 2 * s.b * s.tf + (s.tw + 2 * s.r) * s.tf, hw * s.tw)
    elif s.family == "PFC":
        Av = s.A - 2 * s.b * s.tf + (s.tw + s.r) * s.tf
    elif s.family == "SHS":
        Av = s.A / 2
    elif s.family == "CHS":
        Av = 2 * s.A / math.pi
    else:
        Av = s.b * s.tw
    Vpl = Av * fyr / math.sqrt(3) / gM0 / 1e3
    if Vz:
        R.add("Shear VEd ≤ Vpl,Rd", "6.2.6", Vz, Vpl, "kN", f"Av = {Av:.0f} mm²")
    Mc_y = Wy * fyr / gM0 / 1e6
    Mc_z = Wz * fyr / gM0 / 1e6
    if Vz > 0.5 * Vpl and s.family in ("UB", "UC"):
        rho = (2 * Vz / Vpl - 1) ** 2
        Aw = (s.h - 2 * s.tf) * s.tw
        Mc_y = min(Mc_y, (Wy - rho * Aw ** 2 / (4 * s.tw)) * fyr / gM0 / 1e6)
        R.step(f"High shear (6.2.8): ρ = {rho:.3f} → My,V,Rd = {Mc_y:.1f} kN·m")
    if Nc or Nt:
        n = (Nc or Nt) / Npl
        if s.family in ("UB", "UC") and cls <= 2:
            a = min((s.A - 2 * s.b * s.tf) / s.A, 0.5)
            MN = min(Mc_y, Mc_y * (1 - n) / (1 - 0.5 * a)) if n > 0 else Mc_y
            if My:
                R.add("Bending + axial: My ≤ MN,y,Rd", "6.2.9.1", My, max(MN, 1e-6), "kN·m", f"n = {n:.3f}")
        elif My or Mz:
            R.add("Bending + axial (linear)", "6.2.1(7)", n + My / Mc_y + (Mz / Mc_z if Mz else 0), 1.0, "–")
    if My:
        R.add("Bending My ≤ Mc,y,Rd", "6.2.5", My, Mc_y, "kN·m", f"Class {cls}")
    if Mz:
        R.add("Bending Mz ≤ Mc,z,Rd", "6.2.5", Mz, Mc_z, "kN·m")
    # LTB
    chi_lt = 1.0
    Mb = Mc_y
    if My and s.family in ("UB", "UC", "PFC") and L_LT > 0:
        Lm = L_LT * 1000
        C1 = mf["C1"]
        Mcr = C1 * math.pi ** 2 * E * s.Iz / Lm ** 2 * math.sqrt(s.Iw / s.Iz + Lm ** 2 * G * s.It / (math.pi ** 2 * E * s.Iz)) / 1e6
        lam_lt = math.sqrt(Wy * fyr / (Mcr * 1e6))
        curve = "b" if s.h / s.b <= 2 else "c"
        chi_lt = chi_ec(lam_lt, IMP_EC[curve], 0.4, 0.75)
        kc = 1 / math.sqrt(C1)
        f = min(1 - 0.5 * (1 - kc) * (1 - 2 * (lam_lt - 0.8) ** 2), 1.0)
        chi_lt = min(chi_lt / f, 1.0, 1 / lam_lt ** 2 if lam_lt > 0 else 1.0)
        Mb = chi_lt * Wy * fyr / gM1 / 1e6
        R.step(f"LTB (6.3.2.3): Lcr = {L_LT:.2f} m, C1 = {C1}, Mcr = {Mcr:.1f} kN·m, λ̄LT = {lam_lt:.3f}, "
               f"curve {curve}, χLT,mod = {chi_lt:.3f}, Mb,Rd = {Mb:.1f} kN·m")
        R.add("LTB: My ≤ Mb,Rd", "6.3.2", My, Mb, "kN·m")
    if Nt:
        if s.family == "EA" and leg_bolted:
            Nu = 0.7 * s.A * 0.9 * standards.STEEL_FU.get("S275", 410) / gM2 / 1e3
            R.add("Tension NEd ≤ Nu,Rd (angle, one leg)", "EN 1993-1-8 3.10.3", Nt, min(Npl, Nu), "kN", "β ≈ 0.7")
        else:
            R.add("Tension NEd ≤ Npl,Rd", "6.2.3", Nt, Npl, "kN", "no holes")
    if Nc:
        cy, cz = _curves(s, "EC")
        def lam_bar(Lcr, I):
            Ncr = math.pi ** 2 * E * I / (Lcr * 1000) ** 2
            return math.sqrt(s.A * fyr / Ncr)
        if s.family == "EA":
            Iv = s.extra.get("Iv", s.iv ** 2 * s.A)
            lb = lam_bar(Lz, Iv)
            if disc_angle:
                lb = 0.5 + 0.7 * lb   # EN 1993-1-1 Annex BB.1.2
            ly_ = lz_ = lb
        else:
            ly_, lz_ = lam_bar(Ly, s.Iy), lam_bar(Lz, s.Iz)
        chy, chz = chi_ec(ly_, IMP_EC[cy]), chi_ec(lz_, IMP_EC[cz])
        Nby, Nbz = chy * s.A * fyr / gM1 / 1e3, chz * s.A * fyr / gM1 / 1e3
        R.step(f"Flexural buckling (6.3.1): λ̄y = {ly_:.3f} (curve {cy}, χ = {chy:.3f}), "
               f"λ̄z = {lz_:.3f} (curve {cz}, χ = {chz:.3f})")
        R.add("Buckling NEd ≤ Nb,Rd", "6.3.1", Nc, min(Nby, Nbz), "kN")
        if My or Mz:
            ny, nz = Nc / Nby, Nc / Nbz
            Cmy = Cmz = mf["Cm"]
            kyy = min(Cmy * (1 + (ly_ - 0.2) * ny), Cmy * (1 + 0.8 * ny))
            kzz = min(Cmz * (1 + (2 * lz_ - 0.6) * nz), Cmz * (1 + 1.4 * nz))
            kyz = 0.6 * kzz
            CmLT = max(mf["Cm"], 0.4)
            if lz_ < 0.4:
                kzy = min(0.6 + lz_, 1 - 0.1 * lz_ * nz / (CmLT - 0.25))
            else:
                kzy = max(1 - 0.1 * lz_ * nz / (CmLT - 0.25), 1 - 0.1 * nz / (CmLT - 0.25))
            MyRk, MzRk = Wy * fyr / 1e6, Wz * fyr / 1e6
            e61 = ny + kyy * My / (chi_lt * MyRk) + kyz * Mz / MzRk
            e62 = nz + kzy * My / (chi_lt * MyRk) + kzz * Mz / MzRk
            R.step(f"Interaction (Annex B): kyy = {kyy:.3f}, kyz = {kyz:.3f}, kzy = {kzy:.3f}, kzz = {kzz:.3f}")
            R.add("Interaction eq. 6.61", "6.3.3", e61, 1.0, "–")
            R.add("Interaction eq. 6.62", "6.3.3", e62, 1.0, "–")


def optimise(code="BS", family="UB", grade="S275", **kw) -> dict:
    """Return the lightest section in a family that passes all checks."""
    cands = sorted(lib.catalogue().get(family, {}).values(), key=lambda s: s.mass)
    for s in cands:
        r = member(code, s.name, grade, **kw)
        if r.ok:
            return {"section": s.name, "mass": s.mass, "result": r.to_dict()}
    return {"section": None, "result": None}


# ============================================================================ purlins
def purlin(code="BS", span=6.0, spacing=1.2, slope_deg=10.0, dead=0.15, imposed=0.75, wind_uplift=0.8,
           section="auto", family="Z", py=390.0, sag_rods=1, continuous=False) -> DesignResult:
    """Purlin check. Loads in kN/m² on slope (dead incl. sheeting), wind uplift as a positive suction.

    * Hot-rolled angle / CHS / SHS: BS 5950-1 cl. 4.12.4.3 empirical rules (Table 27) + a stress check.
    * Cold-formed lipped Z/C (code families BS 5950-5 / EN 1993-1-3): simplified effective-section
      bending check with 0.85·Zgross, restraint of the top flange by sheeting under gravity and LTB of
      the free flange under uplift between sag rods.
    """
    code = standards.code(code)
    gG, gQ, gW, gGmin = (1.4, 1.6, 1.4, 1.0) if code == "BS" else (1.35, 1.5, 1.5, 1.0)
    cos = math.cos(math.radians(slope_deg))
    w_dn_sls = (dead + imposed) * spacing            # kN/m normal approx
    w_dn = (gG * dead + gQ * imposed) * spacing * cos
    w_up = (gW * wind_uplift - gGmin * dead * cos) * spacing
    kM = 0.1 if continuous else 0.125
    kD = 2.6 if continuous else 5.0
    M_dn, M_up = kM * w_dn * span ** 2, kM * max(w_up, 0) * span ** 2
    fam = family.upper()
    pool = {"Z": "Purlin-Z", "C": "Purlin-C", "ANGLE": "EA", "EA": "EA", "CHS": "CHS", "SHS": "SHS"}.get(fam, "Purlin-Z")
    cands = sorted(lib.catalogue().get(pool, {}).values(), key=lambda s: s.mass) if section == "auto" else [lib.get(section)]

    def evaluate(s):
        R = DesignResult("purlin", code, f"Purlin {s.name}",
                         inputs={"span": span, "spacing": spacing, "slope": slope_deg, "dead": dead,
                                 "imposed": imposed, "wind_uplift": wind_uplift, "section": s.name})
        R.step(f"Gravity ULS w = ({gG}·{dead} + {gQ}·{imposed})·{spacing}·cos{slope_deg}° = {w_dn:.2f} kN/m; "
               f"M = {kM}·w·L² = {M_dn:.2f} kN·m")
        R.step(f"Uplift ULS w = {gW}·{wind_uplift}·{spacing} − {gGmin}·{dead}·{spacing} = {w_up:.2f} kN/m; "
               f"M = {M_up:.2f} kN·m")
        if pool in ("EA", "CHS", "SHS"):
            W = max(dead + imposed, wind_uplift - dead) * spacing * span  # kN total unfactored
            Lmm = span * 1000
            if pool == "EA":
                Zreq, Dreq, Breq = W * Lmm / 1800, Lmm / 45, Lmm / 60
            elif pool == "CHS":
                Zreq, Dreq, Breq = W * Lmm / 2250, Lmm / 65, 0
            else:
                Zreq, Dreq, Breq = W * Lmm / 1800, Lmm / 70, Lmm / 150
            R.add("Empirical Z ≥ WL/k", "BS 5950-1 4.12.4.3 Tab.27", Zreq, s.Wel_y / 1e3, "cm³")
            R.add("Depth D ≥ L/k", "Tab.27", Dreq, s.h, "mm")
            if Breq:
                R.add("Width B ≥ L/k", "Tab.27", Breq, s.b, "mm")
            pyy = standards.steel_fy("S275", s.tw, code)
            R.add("Bending (gravity)", "4.2.5", M_dn, pyy * s.Wel_y / 1e6, "kN·m")
            if slope_deg > 30 or span > 6.5:
                R.warnings.append("Empirical rules valid only for slope ≤ 30° and span ≤ 6.5 m.")
        else:
            Zeff = 0.85 * s.Wel_y
            Mc = py * Zeff / 1e6 / (1.0 if code == "BS" else 1.0)
            R.step(f"Effective section modulus Zeff ≈ 0.85·Zgross = {Zeff/1e3:.1f} cm³, fy = {py:.0f} N/mm², "
                   f"Mc = {Mc:.2f} kN·m")
            R.add("Bending – gravity (top flange restrained)", "BS 5950-5 / EN 1993-1-3 cl.10.1", M_dn, Mc, "kN·m")
            Lb = span * 1000 / (sag_rods + 1)
            lam = Lb / max(s.iz, 1)
            E = 205000.0
            lam0 = 0.4 * math.sqrt(math.pi ** 2 * E / py)
            pb = perry(lam * 0.6, py, E, 7.0, lam0)
            Mb = pb * Zeff / 1e6
            R.step(f"Uplift: free flange unrestrained over {Lb/1000:.2f} m (sag rods: {sag_rods}); "
                   f"λ = {lam:.0f}, pb ≈ {pb:.0f} N/mm², Mb = {Mb:.2f} kN·m")
            if w_up > 0:
                R.add("Bending – uplift (free flange LTB)", "EN 1993-1-3 10.1.4", M_up, Mb, "kN·m")
        defl = kD * w_dn_sls * (span * 1000) ** 4 / (384 * 205000 * s.Iy) if pool not in () else 0
        R.add("Deflection (SLS)", "span/200", defl, span * 1000 / 200, "mm")
        R.outputs.update({"section": s.name, "mass_kg_m": s.mass, "w_uls": w_dn, "w_uplift": w_up,
                          "purlins_per_100m2": round(100 / (spacing * span), 1)})
        return R

    last = None
    for s in cands:
        r = evaluate(s)
        last = r
        if r.ok:
            return r
    if last:
        last.warnings.append("No section in the chosen family passes – increase depth, reduce spacing or add sag rods.")
    return last


# ============================================================================ trusses
def truss_member(code="BS", section="L 70x70x7", grade="S275", L=2.0, N=0.0, chord=False, k=None,
                 discontinuous=True) -> DesignResult:
    """Axially loaded truss member. N>0 tension, N<0 compression."""
    k = k if k is not None else (0.85 if chord else 1.0)
    fam = lib.get(section).family
    return member(code, section, grade, L=L, Ly=k * L, Lz=k * L, N=N,
                  discontinuous_angle=(discontinuous and fam == "EA" and not chord),
                  connected_leg_bolted=(fam == "EA"), title=f"Truss {'chord' if chord else 'web'} {section}")


# ============================================================================ connections
BOLT_AS = {12: 84.3, 16: 157, 20: 245, 22: 303, 24: 353, 27: 459, 30: 561}
BOLT_BS = {"4.6": (160, 460, 240), "8.8": (375, 1000, 560), "10.9": (400, 1300, 700)}   # ps, pbb, pt
BOLT_EC = {"4.6": (400, 240, 0.6), "8.8": (800, 640, 0.6), "10.9": (1000, 900, 0.5)}   # fub, fyb, alpha_v
PBS = {"S275": 460, "S355": 550}
PW = {"S275": 220, "S355": 250}


def bolt_group(code="BS", grade="8.8", dia=20, rows=3, cols=1, pitch=70, gauge=90, e1=40, e2=40,
               V=150.0, ecc=0.0, N_t=0.0, plate_t=10.0, plate_grade="S275", shear_planes=1) -> DesignResult:
    """Bolt group in shear (elastic polar method) with optional eccentricity ecc [mm] and tension N_t [kN total]."""
    code = standards.code(code)
    n = rows * cols
    pts = [((c - (cols - 1) / 2) * gauge, (r - (rows - 1) / 2) * pitch) for r in range(rows) for c in range(cols)]
    Ip = sum(x * x + y * y for x, y in pts) or 1.0
    M = V * ecc  # kN·mm
    Fmax = 0
    for x, y in pts:
        fx = -M * y / Ip
        fy = V / n + M * x / Ip
        Fmax = max(Fmax, math.hypot(fx, fy))
    As = BOLT_AS.get(int(dia), 0.78 * math.pi * dia * dia / 4)
    d0 = dia + (2 if dia <= 24 else 3)
    R = DesignResult("bolt-group", code, f"{n} No. M{dia} grade {grade} bolts",
                     inputs={"grade": grade, "dia": dia, "rows": rows, "cols": cols, "pitch": pitch,
                             "gauge": gauge, "V": V, "ecc": ecc, "plate_t": plate_t})
    R.step(f"Bolt group: n = {n}, Σr² = {Ip:.0f} mm², M = V·e = {M/1e3:.2f} kN·m → max bolt force Fs = {Fmax:.1f} kN")
    if code == "BS":
        ps, pbb, pt = BOLT_BS.get(grade, BOLT_BS["8.8"])
        Ps = ps * As * shear_planes / 1e3
        Pbb = dia * plate_t * pbb / 1e3
        pbs = PBS.get(plate_grade, 460)
        Pbs = min(dia * plate_t * pbs, 0.5 * e1 * plate_t * pbs) / 1e3
        R.step(f"ps = {ps}, As = {As} mm² → Ps = {Ps:.1f} kN; Pbb = {Pbb:.1f} kN; Pbs = {Pbs:.1f} kN (6.3.3)")
        R.add("Bolt shear Fs ≤ Ps", "6.3.2", Fmax, Ps, "kN")
        R.add("Bearing on bolt", "6.3.3.2", Fmax, Pbb, "kN")
        R.add("Bearing on ply", "6.3.3.3", Fmax, Pbs, "kN")
        if N_t:
            Ft = N_t / n
            Pnom = 0.8 * pt * As / 1e3
            R.add("Bolt tension Ft ≤ Pnom", "6.3.4.4", Ft, Pnom, "kN")
            R.add("Combined Fs/Ps + Ft/Pnom ≤ 1.4", "6.3.4.4", Fmax / Ps + Ft / Pnom, 1.4, "–")
        R.add("Edge distance e1 ≥ 1.25D", "Table 29", 1.25 * d0, e1, "mm")
        R.add("Pitch ≥ 2.5d", "6.2.1.1", 2.5 * dia, pitch if rows > 1 else 9e9, "mm")
    else:
        fub, fyb, av = BOLT_EC.get(grade, BOLT_EC["8.8"])
        fu = standards.STEEL_FU.get(plate_grade, 410)
        Fv = av * fub * As * shear_planes / 1.25 / 1e3
        k1 = min(2.8 * e2 / d0 - 1.7, 1.4 * gauge / d0 - 1.7 if cols > 1 else 99, 2.5)
        ab = min(e1 / (3 * d0), (pitch / (3 * d0) - 0.25) if rows > 1 else 99, fub / fu, 1.0)
        Fb = k1 * ab * fu * dia * plate_t / 1.25 / 1e3
        R.step(f"Fv,Rd = αv·fub·As/γM2 = {Fv:.1f} kN; k1 = {k1:.2f}, αb = {ab:.2f}, Fb,Rd = {Fb:.1f} kN (Table 3.4)")
        R.add("Bolt shear Fv,Ed ≤ Fv,Rd", "EN 1993-1-8 Tab.3.4", Fmax, Fv, "kN")
        R.add("Bearing Fv,Ed ≤ Fb,Rd", "EN 1993-1-8 Tab.3.4", Fmax, Fb, "kN")
        if N_t:
            Ft = N_t / n
            FtRd = 0.9 * fub * As / 1.25 / 1e3
            R.add("Bolt tension", "Tab.3.4", Ft, FtRd, "kN")
            R.add("Shear + tension", "Tab.3.4", Fmax / Fv + Ft / (1.4 * FtRd), 1.0, "–")
        R.add("End distance e1 ≥ 1.2d0", "Tab.3.3", 1.2 * d0, e1, "mm")
    R.outputs["Fmax"] = Fmax
    return R


def fillet_weld(code="BS", size=6.0, length=200.0, F=150.0, ecc=0.0, grade="S275", sides=2) -> DesignResult:
    """Fillet weld line(s) of given length each, total force F [kN] with eccentricity [mm]."""
    code = standards.code(code)
    a = 0.7 * size
    Ltot = length * sides
    Zw = sides * length ** 2 / 6  # mm² per unit throat (line elastic modulus)
    fv = F * 1e3 / Ltot
    fm = F * 1e3 * ecc / Zw if ecc else 0
    fr = math.hypot(fv, fm)  # N/mm run
    R = DesignResult("weld", code, f"{size:.0f} mm fillet weld", inputs={"size": size, "length": length, "F": F,
                                                                       "ecc": ecc, "sides": sides})
    if code == "BS":
        pw = PW.get(grade, 220)
        cap = pw * a
        R.step(f"Throat a = 0.7·s = {a:.1f} mm, pw = {pw} N/mm² → capacity {cap:.0f} N/mm (6.8.7)")
        R.add("Weld force per mm ≤ pw·a", "6.8.7.2", fr, cap, "N/mm")
    else:
        fu = standards.STEEL_FU.get(grade, 410)
        bw = 0.85 if grade == "S275" else 0.9
        fvwd = fu / math.sqrt(3) / (bw * 1.25)
        cap = fvwd * a
        R.step(f"fvw,d = fu/(√3·βw·γM2) = {fvwd:.0f} N/mm², a = {a:.1f} mm → Fw,Rd = {cap:.0f} N/mm (4.5.3.3)")
        R.add("Fw,Ed ≤ Fw,Rd", "EN 1993-1-8 4.5.3.3", fr, cap, "N/mm")
    return R


def base_plate(code="BS", section="UC 203x203x46", N=800.0, fcu=30.0, plate_grade="S275", B=None, D=None) -> DesignResult:
    """Axially loaded column base plate (effective area method)."""
    code = standards.code(code)
    s = lib.get(section)
    R = DesignResult("base-plate", code, f"Base plate for {s.name}", inputs={"N": N, "section": s.name, "fcu": fcu})
    if code == "BS":
        w = 0.6 * fcu
        R.step(f"Bearing strength = 0.6·fcu = {w:.1f} N/mm² (4.13.1)")
    else:
        fck = fcu * 0.8
        w = 2 / 3 * 1.5 * 0.85 * fck / 1.5   # fjd = βj·kj·fcd with βj = 2/3, kj ≈ 1.5
        R.step(f"fjd = βj·kj·fcd ≈ {w:.1f} N/mm² (EN 1993-1-8 6.2.5)")
    Areq = N * 1e3 / w
    # effective area around the I-section footprint: solve for c
    per = 2 * s.b + 2 * s.h  # approx perimeter of H footprint
    a_core = s.A
    c = (-per + math.sqrt(per ** 2 + 4 * math.pi * max(Areq - a_core, 0))) / (2 * math.pi) if Areq > a_core else 0
    c = max(c, 0)
    Bp = B or math.ceil((s.b + 2 * c + 40) / 25) * 25
    Dp = D or math.ceil((s.h + 2 * c + 40) / 25) * 25
    t_pl = 25
    fyp = standards.steel_fy(plate_grade, t_pl, code)
    if code == "BS":
        tp = c * math.sqrt(3 * w / fyp)
    else:
        tp = c / math.sqrt(fyp / (3 * w * 1.0))
    tp_prov = max(15, math.ceil(tp / 5) * 5)
    R.step(f"Required effective area = {Areq/1e3:.1f}×10³ mm² → projection c = {c:.0f} mm; "
           f"tp = {tp:.1f} mm → provide {tp_prov} mm plate {Bp:.0f}×{Dp:.0f}")
    R.add("Bearing area ≤ plate", "4.13.2.2" if code == "BS" else "6.2.5", Areq, Bp * Dp, "mm²", lower_is_better=True)
    R.add("Plate thickness tp,req ≤ tp,prov", "4.13.2.2" if code == "BS" else "6.2.5", tp, tp_prov, "mm")
    R.outputs.update({"plate": f"{Bp:.0f} x {Dp:.0f} x {tp_prov} mm {plate_grade}", "c": c,
                      "hd_bolts": "4 No. M20 grade 8.8 HD bolts, 300 mm long (nominal)" if N < 1500 else "4 No. M24 grade 8.8 HD bolts"})
    return R


def fin_plate(code="BS", V=120.0, dia=20, rows=3, plate_t=10.0, beam_tw=8.5, plate_grade="S275", weld=6.0,
              ecc=50.0) -> DesignResult:
    """Simple shear connection (fin plate) – bolt group, plate shear and weld."""
    code = standards.code(code)
    bg = bolt_group(code, "8.8", dia, rows, 1, 70, 0, 40, 50, V, ecc, 0, min(plate_t, beam_tw), plate_grade)
    R = DesignResult("fin-plate", code, f"Fin plate {rows}×M{dia}, {plate_t:.0f} mm plate",
                     inputs={"V": V, "rows": rows, "dia": dia, "plate_t": plate_t})
    R.checks += bg.checks
    R.steps += bg.steps
    hp = (rows - 1) * 70 + 80
    py = standards.steel_fy(plate_grade, plate_t, code)
    Pv = (0.6 * py * 0.9 * hp * plate_t if code == "BS" else hp * plate_t / 1.27 * py / math.sqrt(3)) / 1e3
    R.step(f"Plate depth hp = {hp} mm, shear capacity = {Pv:.1f} kN")
    R.add("Plate gross shear", "6.2.4" if code == "BS" else "EN 1993-1-8 / SCI P358", V, Pv, "kN")
    w = fillet_weld(code, weld, hp, V, 0, plate_grade, 2)
    R.checks += w.checks
    R.steps += w.steps
    R.outputs["plate"] = f"{hp} × 100 × {plate_t:.0f} mm fin plate, {rows} No. M{dia} 8.8 bolts, {weld:.0f} mm FW both sides"
    return R


# ============================================================================ roof sheeting
SHEET_PROFILES = {
    "Long-span aluminium 0.55 mm (Nigerian long-span)": {"t": 0.55, "depth": 25, "pitch": 190, "cover": 760, "fy": 165, "E": 70000, "mass": 1.6},
    "Long-span aluminium 0.45 mm": {"t": 0.45, "depth": 25, "pitch": 190, "cover": 760, "fy": 165, "E": 70000, "mass": 1.3},
    "Trapezoidal steel 0.5 mm (32/1000)": {"t": 0.5, "depth": 32, "pitch": 200, "cover": 1000, "fy": 280, "E": 205000, "mass": 4.9},
    "Trapezoidal steel 0.7 mm (32/1000)": {"t": 0.7, "depth": 32, "pitch": 200, "cover": 1000, "fy": 280, "E": 205000, "mass": 6.9},
    "Corrugated galvanised 0.4 mm (zinc)": {"t": 0.4, "depth": 17, "pitch": 76, "cover": 686, "fy": 250, "E": 205000, "mass": 4.0},
    "Stone-coated steel tile 0.45 mm": {"t": 0.45, "depth": 30, "pitch": 185, "cover": 1290, "fy": 280, "E": 205000, "mass": 6.2},
}


def _profile_Z(p):
    """Elastic section modulus per metre width of a trapezoidal profile (thin wall)."""
    pitch, d, t = p["pitch"], p["depth"], p["t"]
    top = 0.25 * pitch; bot = 0.25 * pitch; web_h = d
    web_run = (pitch - top - bot) / 2
    web_len = math.hypot(web_run, web_h)
    A = t * (top + bot + 2 * web_len)
    ybar = (t * top * d + t * 2 * web_len * d / 2) / A
    I = t * top * (d - ybar) ** 2 + t * bot * ybar ** 2 + 2 * (t * web_len * web_h ** 2 / 12 + t * web_len * (d / 2 - ybar) ** 2)
    Z = I / max(ybar, d - ybar)
    per_m = 1000 / pitch
    return I * per_m, Z * per_m


def roof_sheeting(code="BS", profile="Long-span aluminium 0.55 mm (Nigerian long-span)", purlin_spacing=1.2,
                  dead=0.05, imposed=0.75, wind_suction=0.8, slope_deg=10.0, roof_length=12.0, rafter_length=6.0,
                  end_lap=150, side_laps=1) -> DesignResult:
    code = standards.code(code)
    p = SHEET_PROFILES.get(profile, list(SHEET_PROFILES.values())[0])
    I, Z = _profile_Z(p)
    gG, gQ, gW = (1.4, 1.6, 1.4) if code == "BS" else (1.35, 1.5, 1.5)
    L = purlin_spacing * 1000
    w_dn = (gG * dead + gQ * imposed) / 1000  # N/mm per mm width (kN/m² -> N/mm²)
    w_up = (gW * wind_suction - dead) / 1000
    M = 0.1 * max(w_dn, w_up) * 1000 * L ** 2  # N·mm per m width, continuous over 3+ spans
    Mc = p["fy"] * Z / 1.1
    R = DesignResult("roof-sheet", code, f"Roof sheeting: {profile}",
                     inputs={"profile": profile, "purlin_spacing": purlin_spacing, "dead": dead,
                             "imposed": imposed, "wind": wind_suction})
    R.step(f"Profile t = {p['t']} mm, depth {p['depth']} mm, pitch {p['pitch']} mm → I = {I:.0f} mm⁴/m, "
           f"Z = {Z:.0f} mm³/m, fy = {p['fy']} N/mm²")
    R.add("Bending (continuous, 0.1wL²)", "BS 5950-6 / EN 1993-1-3", M / 1e6, Mc / 1e6, "kN·m/m")
    defl = 2.6 * (imposed / 1000) * 1000 * L ** 4 / (384 * p["E"] * I)
    R.add("Deflection under imposed (L/150)", "BS 5427 / EN 1993-1-3", defl, L / 150, "mm")
    # 0.9 kN maintenance point load on 1 m width? spread over 300 mm strip
    Mp = 0.9e3 * L / 6
    R.add("Maintenance point load 0.9 kN", "BS 6399-3 / EN 1991-1-1", Mp / 1e6, Mc * 0.3 / 1e6, "kN·m")
    # quantities for one roof slope
    slope_len = rafter_length / math.cos(math.radians(slope_deg))
    n_sheets_across = math.ceil(roof_length * 1000 / p["cover"])
    area = roof_length * slope_len
    R.outputs.update({
        "slope_length_m": round(slope_len, 2), "sheets_across": n_sheets_across,
        "sheet_length_m": round(slope_len + end_lap / 1000 * 0, 2),
        "area_m2": round(area, 2), "linear_m": round(n_sheets_across * slope_len, 1),
        "fixings": int(n_sheets_across * (math.ceil(slope_len / purlin_spacing) + 1) * (p["cover"] / p["pitch"]) / 2),
        "mass_kg": round(area * p["mass"], 1),
    })
    R.step(f"Quantities per slope: {n_sheets_across} sheets × {slope_len:.2f} m (cover {p['cover']} mm), "
           f"area {area:.1f} m²")
    return R
