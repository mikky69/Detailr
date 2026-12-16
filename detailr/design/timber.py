"""Timber design – BS 5268-2:2002 (permissible stress) and BS EN 1995-1-1 + UK NA (limit state).
Rectangular solid / glulam sections. Loads: kN/m (UDL), kN; spans m; sizes mm."""
from __future__ import annotations

import math

from .. import standards
from .common import DesignResult


def _k7(h):
    if h <= 72:
        return 1.17
    if h < 300:
        return (300 / h) ** 0.11
    return 0.81 * (h * h + 92300) / (h * h + 56800)


def _k12(lam, sig_c, Emin):
    if lam < 5:
        return 1.0
    eta = 0.005 * lam
    se = math.pi ** 2 * Emin / lam ** 2
    a = 0.5 * (1 + (1 + eta) * se / (1.5 * sig_c))
    return a - math.sqrt(max(a * a - se / (1.5 * sig_c), 0))


def beam(code="BS", b=75, h=225, grade="C24", span=4.0, gk=1.0, qk=1.5, duration="medium",
         load_sharing=False, bearing=100, service_class=1, lef_factor=0.9, title=None) -> DesignResult:
    """Simply-supported beam/joist with UDL gk, qk (kN/m). Duration refers to the governing load."""
    code = standards.code(code)
    A, I, Z = b * h, b * h ** 3 / 12, b * h * h / 6
    L = span * 1000
    R = DesignResult("timber-beam", code, title or f"Timber beam {b}×{h} {grade}",
                     inputs={"b": b, "h": h, "grade": grade, "span": span, "gk": gk, "qk": qk,
                             "duration": duration, "load_sharing": load_sharing})
    if code == "BS":
        sm, st, sc, scp, tv, Em, Emin, rho = standards.TIMBER_BS5268.get(grade, standards.TIMBER_BS5268["C24"])
        w = gk + qk
        K3 = standards.K3_BS.get(duration, 1.25)
        K7, K8 = _k7(h), (1.1 if load_sharing else 1.0)
        M, V = w * span ** 2 / 8, w * span / 2
        s_m = M * 1e6 / Z
        adm = sm * K3 * K7 * K8
        R.step(f"Grade stresses ({grade}): σm,g = {sm}, τg = {tv}, Emean = {Em}, Emin = {Emin} N/mm²; "
               f"K3 = {K3}, K7 = {K7:.3f}, K8 = {K8}")
        R.add("Bending σm,a ≤ σm,adm", "BS 5268-2 2.10.6", s_m, adm, "N/mm²")
        tau = 1.5 * V * 1e3 / A
        R.add("Shear τa ≤ τadm", "2.10.4", tau, tv * K3 * K8, "N/mm²")
        sb = V * 1e3 / (b * bearing)
        R.add("Bearing σc,⊥", "2.10.2", sb, scp * K3 * K8, "N/mm²")
        E = Em if load_sharing else Emin
        d_b = 5 * w * L ** 4 / (384 * E * I)
        d_s = 19.2 * M * 1e6 / (A * E)  # BS 5268 shear deflection approx (G = E/16, form factor 1.2)
        R.step(f"Deflection with E = {E}: bending {d_b:.1f} mm + shear {d_s:.1f} mm")
        lim = min(0.003 * L, 14) if load_sharing else 0.003 * L
        R.add("Deflection ≤ 0.003L", "2.10.7", d_b + d_s, lim, "mm")
        if h / b > 5:
            R.warnings.append("Depth/breadth > 5: lateral restraint required to Table 16 (ends held, compression edge restrained).")
    else:
        fmk, ft0, fc0, fc90, fvk, E0m, E05, rk, rm = standards.TIMBER_EN338.get(grade, standards.TIMBER_EN338["C24"])
        glulam = grade.startswith("GL")
        gM = 1.25 if glulam else 1.3
        kmod = standards.KMOD.get(duration, 0.8) * (1.0 if service_class < 3 else 0.85)
        ksys = 1.1 if load_sharing else 1.0
        kh = min((150 / h) ** 0.2, 1.3) if h < 150 and not glulam else (min((600 / h) ** 0.1, 1.1) if glulam and h < 600 else 1.0)
        w = 1.35 * gk + 1.5 * qk
        M, V = w * span ** 2 / 8, w * span / 2
        fmd = kmod * ksys * kh * fmk / gM
        lef = lef_factor * L
        sig_crit = 0.78 * b * b * E05 / (h * lef)
        lam_m = math.sqrt(fmk / sig_crit)
        kcrit = 1.0 if lam_m <= 0.75 else (1.56 - 0.75 * lam_m if lam_m <= 1.4 else 1 / lam_m ** 2)
        R.step(f"{grade}: fm,k = {fmk}, fv,k = {fvk}, E0,mean = {E0m} N/mm²; kmod = {kmod}, ksys = {ksys}, "
               f"kh = {kh:.3f}, γM = {gM} → fm,d = {fmd:.2f} N/mm²; λrel,m = {lam_m:.2f}, kcrit = {kcrit:.3f}")
        R.add("Bending σm,d ≤ kcrit·fm,d", "6.1.6 / 6.3.3", M * 1e6 / Z, kcrit * fmd, "N/mm²")
        tau = 1.5 * V * 1e3 / (0.67 * A)
        R.add("Shear τd ≤ fv,d (kcr = 0.67)", "6.1.7", tau, kmod * ksys * fvk / gM, "N/mm²")
        kc90 = 1.5 if not glulam else 1.75
        R.add("Bearing σc,90,d", "6.1.5", V * 1e3 / (b * (bearing + 30)), kc90 * kmod * fc90 / gM, "N/mm²")
        kdef = 0.6 if service_class == 1 else 0.8
        psi2 = 0.3
        G = E0m / 16
        def inst(q):
            return 5 * q * L ** 4 / (384 * E0m * I) * (1 + 0.96 * (E0m / G) * (h / L) ** 2)
        wfin = inst(gk) * (1 + kdef) + inst(qk) * (1 + psi2 * kdef)
        R.step(f"Deflection: winst,G = {inst(gk):.1f}, winst,Q = {inst(qk):.1f}, kdef = {kdef} → wfin = {wfin:.1f} mm")
        R.add("Final deflection ≤ L/250", "7.2 / UK NA", wfin, L / 250, "mm")
    R.outputs["volume_m3_per_m"] = A / 1e6
    return R


def column(code="BS", b=100, h=100, grade="C24", L=2.7, N=20.0, M=0.0, k_eff=1.0, duration="medium",
           title=None) -> DesignResult:
    code = standards.code(code)
    A = b * h
    imin = min(b, h) / math.sqrt(12)
    Le = k_eff * L * 1000
    lam = Le / imin
    R = DesignResult("timber-column", code, title or f"Timber post {b}×{h} {grade}",
                     inputs={"b": b, "h": h, "grade": grade, "L": L, "N": N, "M": M})
    Z = b * h * h / 6
    if code == "BS":
        sm, st, sc, scp, tv, Em, Emin, rho = standards.TIMBER_BS5268.get(grade, standards.TIMBER_BS5268["C24"])
        K3 = standards.K3_BS.get(duration, 1.25)
        sc_adm0 = sc * K3
        K12 = _k12(lam, sc_adm0, Emin)
        sa = N * 1e3 / A
        R.step(f"λ = Le/i = {lam:.1f}; σc,g·K3 = {sc_adm0:.2f} N/mm², K12 = {K12:.3f} (Annex B)")
        R.add("Slenderness λ ≤ 180", "2.11.4", lam, 180, "–")
        R.add("Compression σc,a ≤ σc,adm", "2.11.5", sa, sc_adm0 * K12, "N/mm²")
        if M:
            se = math.pi ** 2 * Emin / lam ** 2
            smadm = sm * K3 * _k7(h)
            inter = (M * 1e6 / Z) / (smadm * (1 - 1.5 * sa * K12 / se)) + sa / (sc_adm0 * K12)
            R.add("Combined bending + compression", "2.11.6", inter, 1.0, "–")
    else:
        fmk, ft0, fc0, fc90, fvk, E0m, E05, rk, rm = standards.TIMBER_EN338.get(grade, standards.TIMBER_EN338["C24"])
        gM = 1.25 if grade.startswith("GL") else 1.3
        kmod = standards.KMOD.get(duration, 0.8)
        fc0d = kmod * fc0 / gM
        fmd = kmod * fmk / gM
        lrel = lam / math.pi * math.sqrt(fc0 / E05)
        bc = 0.1 if grade.startswith("GL") else 0.2
        k = 0.5 * (1 + bc * (lrel - 0.3) + lrel ** 2)
        kc = min(1 / (k + math.sqrt(k * k - lrel ** 2)), 1.0) if lrel > 0.3 else 1.0
        sc = N * 1e3 / A
        R.step(f"λ = {lam:.1f}, λrel = {lrel:.3f}, kc = {kc:.3f}; fc,0,d = {fc0d:.2f} N/mm²")
        R.add("Compression σc,0,d ≤ kc·fc,0,d", "6.3.2 eq.6.23", sc + (M * 1e6 / Z) * fc0d * kc / fmd, kc * fc0d, "N/mm²",
              "includes bending term" if M else "")
    return R
