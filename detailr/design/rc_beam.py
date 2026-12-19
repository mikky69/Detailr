"""RC beam design with automatic bar search.

* Support cases: simply supported, continuous end span, interior span, cantilever, and a
  continuous beam line ("line") with any number of spans and an overhang (cantilever) at
  either or both ends – analysed exactly (stiffness method) with pattern loading.
* Up to two layers of bars on each face: T1 (top, outer) + T2 (top, inner),
  B1 (bottom, outer) + B2 (bottom, inner).  Effective depths use the true bar centroid.
* Auto design: every practical arrangement (bar size, number, 1 or 2 layers, top and bottom,
  link size and legs) is tried and the lightest one that passes every check is kept.
  Compression steel is counted in the span/depth check (BS 8110 Table 3.11 / EC2 eq. 7.16),
  which is what makes long cantilevers work.  If nothing passes, the closest arrangement is
  reported as FAIL with the depth that would pass.
"""
from __future__ import annotations

import math

import numpy as np

from .. import standards
from ..standards import REBAR
from .common import DesignResult

DIAS = (12, 16, 20, 25, 32)


# ============================================================================ continuous beam analysis
def beam_line(spans, oh_l=0.0, oh_r=0.0, gk=0.0, qk=0.0, Pg=0.0, Pq=0.0, code="BS"):
    """Beam on knife-edge supports with optional end overhangs.  Pattern loading: every segment
    (span or overhang) independently takes max (γG·G + γQ·Q) or min (1.0·G) – the worst case is
    taken at every point.  Point loads act at mid-span of each span and at the tip of each overhang.
    Returns supports, sampled envelope and per-segment design values (kN, kN·m, m)."""
    gG, gQ = (1.4, 1.6) if code == "BS" else (1.35, 1.5)
    gmin = 1.0
    segs = []                                   # (x0, x1, kind)
    x = 0.0
    if oh_l > 0:
        segs.append((-oh_l, 0.0, "oh_l"))
    for L in spans:
        segs.append((x, x + L, "span")); x += L
    if oh_r > 0:
        segs.append((x, x + oh_r, "oh_r"))
    sup = [0.0]
    for L in spans:
        sup.append(sup[-1] + L)
    # nodes: segment ends + point-load positions
    ppos = []
    for a, b, k in segs:
        ppos.append(a if k == "oh_l" else b if k == "oh_r" else (a + b) / 2)
    xs = sorted(set([round(v, 9) for s in segs for v in s[:2]] + [round(p, 9) for p in ppos]))
    nn = len(xs); nd = 2 * nn
    idx = {v: i for i, v in enumerate(xs)}

    def solve(load_seg, unit_udl=True):
        """Unit UDL (1 kN/m) or unit point load (1 kN) on one segment → reactions at supports."""
        K = np.zeros((nd, nd)); F = np.zeros(nd)
        for i in range(nn - 1):
            l = xs[i + 1] - xs[i]
            k = np.array([[12, 6 * l, -12, 6 * l], [6 * l, 4 * l * l, -6 * l, 2 * l * l],
                          [-12, -6 * l, 12, -6 * l], [6 * l, 2 * l * l, -6 * l, 4 * l * l]]) / l ** 3
            dofs = [2 * i, 2 * i + 1, 2 * i + 2, 2 * i + 3]
            K[np.ix_(dofs, dofs)] += k
            a, b, _ = segs[load_seg]
            if unit_udl and xs[i] >= a - 1e-9 and xs[i + 1] <= b + 1e-9:
                F[dofs] += np.array([-l / 2, -l * l / 12, -l / 2, l * l / 12])
        if not unit_udl:
            F[2 * idx[round(ppos[load_seg], 9)]] += -1.0
        fixed = [2 * idx[round(s, 9)] for s in sup]
        free = [j for j in range(nd) if j not in fixed]
        u = np.zeros(nd)
        u[free] = np.linalg.solve(K[np.ix_(free, free)], F[free])
        Rr = K @ u - F
        return [Rr[j] for j in fixed]

    # sample points
    pts = []
    for a, b, _ in segs:
        n = max(12, int((b - a) / 0.1))
        pts += [a + (b - a) * t / n for t in range(n + 1)]
    pts = np.array(sorted(set(round(p, 6) for p in pts)))

    def diagrams(load_seg, unit_udl):
        R = solve(load_seg, unit_udl)
        a, b, _ = segs[load_seg]
        M = np.zeros_like(pts); Vl = np.zeros_like(pts); Vr = np.zeros_like(pts)
        for s, r in zip(sup, R):
            M += np.where(pts > s, r * (pts - s), 0.0)
            Vl += np.where(pts > s + 1e-9, r, 0.0); Vr += np.where(pts >= s - 1e-9, r, 0.0)
        if unit_udl:
            c = np.clip(pts, a, b)
            M -= np.where(pts > a, (c - a) * (pts - (a + c) / 2), 0.0)
            Vl -= np.where(pts > a, c - a, 0.0); Vr -= np.where(pts > a, c - a, 0.0)
        else:
            p = ppos[load_seg]
            M -= np.where(pts > p, pts - p, 0.0)
            Vl -= np.where(pts > p + 1e-9, 1.0, 0.0); Vr -= np.where(pts >= p - 1e-9, 1.0, 0.0)
        return M, Vl, Vr

    Mmax = np.zeros_like(pts); Mmin = np.zeros_like(pts)
    VL = [np.zeros_like(pts), np.zeros_like(pts)]; VR = [np.zeros_like(pts), np.zeros_like(pts)]
    hi = (gG * gk + gQ * qk, gG * Pg + gQ * Pq)
    lo = (gmin * gk, gmin * Pg)
    for i in range(len(segs)):
        Mu, Vlu, Vru = diagrams(i, True)
        Mp, Vlp, Vrp = diagrams(i, False)
        for u_, p_, tgt in ((Mu, Mp, (Mmax, Mmin)), (Vlu, Vlp, VL), (Vru, Vrp, VR)):
            A = hi[0] * u_ + hi[1] * p_; B = lo[0] * u_ + lo[1] * p_
            np.add(tgt[0], np.maximum(A, B), out=tgt[0]); np.add(tgt[1], np.minimum(A, B), out=tgt[1])
    Vabs = np.maximum.reduce([abs(VL[0]), abs(VL[1]), abs(VR[0]), abs(VR[1])])

    out_segs = []
    for a, b, k in segs:
        m = (pts >= a - 1e-9) & (pts <= b + 1e-9)
        L = b - a
        if k == "span":
            out_segs.append({"kind": "span", "x0": a, "x1": b, "L": L, "M_sag": float(max(Mmax[m].max(), 0.0)),
                             "M_hog_end": float(max(-Mmin[m][0], -Mmin[m][-1], 0.0)), "V": float(Vabs[m].max())})
        else:
            root = b if k == "oh_l" else a
            j = int(np.argmin(abs(pts - root)))
            out_segs.append({"kind": "cant", "side": k, "x0": a, "x1": b, "L": L, "M_hog": float(max(-Mmin[j], 0.0)),
                             "M_sag": float(max(Mmax[m].max(), 0.0)), "V": float(Vabs[m].max())})
    sup_out = []
    for s in sup:
        j = int(np.argmin(abs(pts - s)))
        sup_out.append({"x": s, "M_hog": float(max(-Mmin[j], 0.0)), "M_sag": float(max(Mmax[j], 0.0)), "V": float(Vabs[j])})
    step = max(1, len(pts) // 160)
    env = {"x": [round(float(v), 3) for v in pts[::step]] + [round(float(pts[-1]), 3)],
           "Mmax": [round(float(v), 2) for v in Mmax[::step]] + [round(float(Mmax[-1]), 2)],
           "Mmin": [round(float(v), 2) for v in Mmin[::step]] + [round(float(Mmin[-1]), 2)],
           "V": [round(float(v), 2) for v in Vabs[::step]] + [round(float(Vabs[-1]), 2)]}
    return {"segments": out_segs, "supports": sup_out, "envelope": env, "factors": (gG, gQ, gmin)}


# ============================================================================ section mechanics
def _flex(code, M, b, d, d2, fc, fyd):
    """As (tension) and As2 (compression) for moment M (kN·m).  fyd = 0.95fy (BS) or 0.87fyk (EC)."""
    M = abs(M) * 1e6
    if M <= 0:
        return 0.0, 0.0, 0.95 * d, 0.0
    if code == "BS":
        K = M / (fc * b * d * d); Kp = 0.156
        if K <= Kp:
            z = min(d * (0.5 + math.sqrt(max(0.25 - K / 0.9, 0))), 0.95 * d)
            return M / (fyd * z), 0.0, z, K
        z = d * (0.5 + math.sqrt(0.25 - Kp / 0.9))
    else:
        K = M / (fc * b * d * d); Kp = 0.167
        if K <= Kp:
            z = min(d / 2 * (1 + math.sqrt(max(1 - 3.53 * K, 0))), 0.95 * d)
            return M / (fyd * z), 0.0, z, K
        z = d / 2 * (1 + math.sqrt(1 - 3.53 * Kp))
    if d - d2 <= 0:
        return float("inf"), float("inf"), z, K
    As2 = (K - Kp) * fc * b * d * d / (fyd * (d - d2))
    return Kp * fc * b * d * d / (fyd * z) + As2, As2, z, K


class Arr:
    """Bars on one face: layer 1 (outer) n1·Ø1, layer 2 (inner) n2·Ø2."""
    __slots__ = ("n1", "d1", "n2", "d2", "As", "c")

    def __init__(self, n1, d1, n2=0, d2=0, cover=30, link=10):
        self.n1, self.d1, self.n2, self.d2 = n1, d1, n2, d2 or d1
        A1, A2 = n1 * REBAR[d1], n2 * REBAR[self.d2]
        c1 = cover + link + d1 / 2
        c2 = cover + link + d1 + max(d1, 25) + self.d2 / 2
        self.As = A1 + A2
        self.c = (A1 * c1 + A2 * c2) / self.As       # centroid from the face

    def label(self, G):
        s = f"{self.n1}{G}{self.d1}"
        return s + (f" + {self.n2}{G}{self.d2}" if self.n2 else "")


def _max_in_layer(b, cover, link, d, agg=20):
    gap = max(d, agg + 5)
    return max(2, int((b - 2 * cover - 2 * link + gap) // (d + gap)))


def _options(b, cover, link, fix1=None, n1=None, fix2=None, n2=None, tension=True, two_layers=True):
    """All practical arrangements for a face, lightest first."""
    out = []
    for d1 in ((fix1,) if fix1 else DIAS if tension else (10, 12, 16, 20, 25, 32)):
        nmax = _max_in_layer(b, cover, link, d1)
        for a in ((n1,) if n1 else range(2, nmax + 1)):
            if a > nmax and not n1:
                continue
            out.append(Arr(a, d1, 0, 0, cover, link))
            if not two_layers or n2 == 0:
                continue
            for d2 in ((fix2,) if fix2 else (d1,) if fix1 else sorted({d1, max([x for x in DIAS if x < d1] or [d1])}, reverse=True)):
                if d2 > d1:
                    continue
                for c2 in ((n2,) if n2 else range(2, a + 1)):
                    if c2 > _max_in_layer(b, cover, link, d2) and not n2:
                        continue
                    out.append(Arr(a, d1, c2, d2, cover, link))
    if n2 and not any(o.n2 for o in out):        # user asked for a 2nd layer explicitly
        out = [Arr(o.n1, o.d1, n2, fix2 or o.d1, cover, link) for o in out]
    out.sort(key=lambda o: o.As)
    return out


def _defl(code, kind, L_m, d, M, b, As_req, As_prov, As_comp, fc, fy, span_len_basic=True):
    """Allowable span/effective depth (BS 8110 3.4.6 / EC2 7.4.2) including compression steel."""
    req = max(As_req, 1.0)
    if code == "BS":
        basic = {"ss": 20, "cont": 26, "int": 26, "cant": 7}.get(kind, 20)
        if L_m > 10 and kind != "cant":
            basic *= 10 / L_m
        fs = 2 * fy * req / (3 * As_prov)
        Mbd = max(M * 1e6 / (b * d * d), 0.5)
        mft = min(0.55 + (477 - fs) / (120 * (0.9 + Mbd)), 2.0)
        r = 100 * As_comp / (b * d)
        mfc = min(1 + r / (3 + r), 1.5)
        return basic * mft * mfc, {"basic": basic, "fs": fs, "MFt": mft, "MFc": mfc}
    K = {"ss": 1.0, "cont": 1.3, "int": 1.5, "cant": 0.4}.get(kind, 1.0)
    r0 = math.sqrt(fc) * 1e-3
    rho = req / (b * d); rho2 = As_comp / (b * d)
    if rho <= r0:
        ld = K * (11 + 1.5 * math.sqrt(fc) * r0 / rho + 3.2 * math.sqrt(fc) * (r0 / rho - 1) ** 1.5)
    else:
        ld = K * (11 + 1.5 * math.sqrt(fc) * r0 / max(rho - rho2, 1e-6) + math.sqrt(fc) / 12 * math.sqrt(rho2 / r0))
    ld *= min(As_prov / req, 1.5) * (310 / 310)
    if L_m > 7 and kind != "cant":
        ld *= 7 / L_m
    return ld, {"K": K, "rho": rho, "rho2": rho2, "rho0": r0}


# ============================================================================ evaluation of one arrangement
def _evaluate(ctx, top: Arr, bot: Arr):
    """Return (max utilisation, details) for the bar arrangement (shear handled separately)."""
    code, b, h, fc, fy, fyd = ctx["code"], ctx["b"], ctx["h"], ctx["fc"], ctx["fy"], ctx["fyd"]
    worst = 0.0
    det = {}
    Amax = 0.04 * b * h
    for face, arr in (("top", top), ("bot", bot)):
        if arr.As > Amax:
            worst = max(worst, arr.As / Amax)
        nmax1 = _max_in_layer(b, ctx["cover"], ctx["link"], arr.d1)
        if arr.n1 > nmax1 or (arr.n2 and arr.n2 > _max_in_layer(b, ctx["cover"], ctx["link"], arr.d2)):
            worst = max(worst, 1.5)
    for reg in ctx["regions"]:
        tens, comp = (top, bot) if reg["face"] == "top" else (bot, top)
        d = h - tens.c; d2 = comp.c
        width = ctx["bf"] if (reg["face"] == "bot" and ctx["bf"]) else b
        As, As2, z, K = _flex(code, reg["M"], width, d, d2, fc, fyd)
        Areq = max(As, ctx["Amin"](d)) if reg["M"] > 0 else 0.0
        u = Areq / tens.As if tens.As else 9.0
        if As2 > 0:
            u = max(u, As2 / comp.As)
        dd = {"d": d, "d2": d2, "As": As, "As2": As2, "z": z, "K": K, "Areq": Areq, "u": u}
        if reg.get("L"):
            allow, info = _defl(code, reg["kind"], reg["L"], d, reg["M"], b, As, tens.As, comp.As, fc, fy)
            act = reg["L"] * 1000 / d
            dd.update({"ld": act, "ld_allow": allow, "ld_info": info})
            u = max(u, act / allow)
        dd["util"] = u
        det[reg["name"]] = dd
        worst = max(worst, u)
    return worst, det


def search(ctx, fix):
    """Try every arrangement on both faces; lightest passing pair, else the one with least utilisation."""
    tens_top = any(r["face"] == "top" for r in ctx["regions"])
    tens_bot = any(r["face"] == "bot" for r in ctx["regions"])
    cv, lk, b = ctx["cover"], ctx["link"], ctx["b"]
    T = _options(b, cv, lk, fix.get("top_dia"), fix.get("top_n"), fix.get("top2_dia"), fix.get("top2_n"), tens_top)
    B = _options(b, cv, lk, fix.get("bot_dia"), fix.get("bot_n"), fix.get("bot2_dia"), fix.get("bot2_n"), tens_bot)
    # quick filters: a face in tension must at least carry its moment at the best possible lever arm
    def floor_area(face):
        regs = [r for r in ctx["regions"] if r["face"] == face]
        if not regs:
            return 0.0
        M = max(r["M"] for r in regs)
        return M * 1e6 / (ctx["fyd"] * 0.95 * (ctx["h"] - cv - lk - 6))
    T = [t for t in T if t.As >= floor_area("top") * 0.999] or T[-1:]
    B = [o for o in B if o.As >= floor_area("bot") * 0.999] or B[-1:]
    def cost(a):   # steel area + a little for each bar and for a second layer (labour, congestion)
        return a.As * (1.12 if a.n2 else 1.0) + (150 if a.n2 else 0) + 25 * (a.n1 + a.n2)
    pairs = sorted(((t, o) for t in T for o in B), key=lambda p: cost(p[0]) + cost(p[1]))
    best = None
    for n, (t, o) in enumerate(pairs):
        u, det = _evaluate(ctx, t, o)
        if best is None or u < best[0] - 1e-9:
            best = (u, t, o, det)
        if ctx.get("strength_only"):
            us = max([dd["u"] for dd in det.values()] + [0])
            if us <= 1.0:
                return (u, t, o, det), u <= 1.0, n + 1
        elif u <= 1.0:
            return (u, t, o, det), True, n + 1
        if ctx.get("budget") and n > ctx["budget"]:
            break
    return best, False, len(pairs)


def _links(ctx, V, d, As_t, link_fixed, auto):
    """Lightest link (Ø, legs, spacing) carrying V.  Returns dict and check data."""
    code, b, fc, fyv = ctx["code"], ctx["b"], ctx["fc"], ctx["fyv"]
    from .rc import vc_bs, vrdc_ec
    if code == "BS":
        v = V * 1e3 / (b * d)
        vc = vc_bs(As_t, b, d, fc)
        vmax = min(0.8 * math.sqrt(fc), 5.0)
        need = 0.4 * b / (0.95 * fyv) if v < vc + 0.4 else b * (v - vc) / (0.95 * fyv)
        kind = "minimum" if v < vc + 0.4 else "designed"
        crush = (v, vmax)
        info = f"v = {v:.2f} N/mm², vc = {vc:.2f} N/mm²"
    else:
        vrd = vrdc_ec(As_t, b, d, fc)
        VRdc = vrd * b * d / 1e3
        z = 0.9 * d; nu1 = 0.6 * (1 - fc / 250); cot = 2.5
        VRdmax = b * z * nu1 * fc / 1.5 / (cot + 1 / cot) / 1e3
        if V > VRdmax:
            cot = 1.0; VRdmax = b * z * nu1 * fc / 1.5 / 2 / 1e3
        rho_min = 0.08 * math.sqrt(fc) / fyv
        need = max(V * 1e3 / (z * 0.87 * fyv * cot) if V > VRdc else 0, rho_min * b)
        kind = "designed" if V > VRdc else "minimum"
        crush = (V, VRdmax)
        info = f"VRd,c = {VRdc:.1f} kN, cotθ = {cot}"
    sv_max = 0.75 * d
    legs_min = max(2, math.ceil((b - 2 * ctx["cover"]) / d) + 1) if b > d else 2
    dias = (link_fixed,) if not auto else tuple(x for x in (8, 10, 12, 16) if x >= link_fixed) or (link_fixed,)
    legs_opts = [l for l in (2, 4, 6) if l >= legs_min and (l == 2 or b >= 250 or l == legs_min)]
    best = None
    for dl in dias:
        for legs in legs_opts:
            sv = min(sv_max, legs * REBAR[dl] / need)
            sv = int(sv // 25 * 25)
            if sv < 100 and not (dl == dias[-1] and legs == legs_opts[-1]):
                continue
            sv = max(75, sv)
            prov = legs * REBAR[dl] / sv
            cand = {"dia": dl, "legs": legs, "s": sv, "prov": prov, "w": legs * REBAR[dl] / sv}
            if best is None or (cand["prov"] >= need and (best["prov"] < need or cand["w"] < best["w"])):
                best = cand
        if best and best["prov"] >= need and not auto:
            break
    return best, need, kind, crush, info


# ============================================================================ main entry
def design(code="BS", b=300, h=600, cover=30, link=10, grade=None, fy=None, fyv=None, M_sag=200.0,
           M_hog=0.0, V=150.0, span=6.0, support="ss", bf=None, hf=None, title=None,
           bot_dia=None, top_dia=None, gk=0.0, qk=0.0, Pg=0.0, Pq=0.0, pt=False,
           spans=None, oh_left=0.0, oh_right=0.0, auto=True,
           top_n=None, top2_dia=None, top2_n=None, bot_n=None, bot2_dia=None, bot2_n=None,
           _depth_search=True, _budget=60000) -> DesignResult:
    from .rc import _mat, _grade_note, _letter, _dias, pt_option
    code = standards.code(code)
    c, fy, fyd = _mat(code, grade, fy)
    fyv = fyv or fy
    fc = c["fcu"] if code == "BS" else c["fck"]
    G = _letter(code)
    link = int(link or 10)
    b, h, cover = float(b), float(h), float(cover)
    auto = auto not in (False, "false", 0, "0")
    gG, gQ = (1.4, 1.6) if code == "BS" else (1.35, 1.5)

    def _n(v):
        try:
            return int(float(v)) if v not in (None, "") else None
        except (TypeError, ValueError):
            return None

    def _d(v):
        r = _dias(v, None)
        return r[0] if r else None
    fix = {"top_dia": _d(top_dia), "bot_dia": _d(bot_dia), "top2_dia": _d(top2_dia), "bot2_dia": _d(bot2_dia),
           "top_n": _n(top_n), "bot_n": _n(bot_n), "top2_n": _n(top2_n), "bot2_n": _n(bot2_n)}

    # ---- design actions -------------------------------------------------------------
    line = support == "line"
    if line:
        support = "line"
    span_list = []
    if line:
        if isinstance(spans, (list, tuple)):
            span_list = [float(x) for x in spans if float(x) > 0]
        elif spans:
            span_list = [float(x) for x in str(spans).replace(";", ",").replace(" ", ",").split(",") if x.strip() and float(x) > 0]
        if not span_list:
            span_list = [float(span or 6)]
        oh_left, oh_right = float(oh_left or 0), float(oh_right or 0)
    cant = support == "cant"
    desc = {"ss": "simply supported", "cont": "continuous end span", "int": "interior span", "cant": "cantilever"}
    if line:
        nm = f"RC continuous beam {b:.0f}×{h:.0f} – {len(span_list)} span{'s' if len(span_list) > 1 else ''}"
        if oh_left and oh_right:
            nm += " + overhangs both ends"
        elif oh_left or oh_right:
            nm += " + overhang"
    else:
        nm = f"RC cantilever beam {b:.0f}×{h:.0f}" if cant else f"RC beam {b:.0f}×{h:.0f}"
    R = DesignResult("rc-beam", code, title or nm,
                     inputs={"b": b, "h": h, "cover": cover, "grade": grade, "fy": fy, "M_sag": M_sag,
                             "M_hog": M_hog, "V": V, "span": span, "support": support,
                             "bot_dia": bot_dia or "auto", "top_dia": top_dia or "auto", "auto": auto})
    _grade_note(R, code, c)
    regions = []
    shear_face = "bot"
    env = None
    if line:
        if not (gk or qk or Pg or Pq):
            raise TypeError("a continuous beam with overhangs needs loads – enter the dead and imposed UDL (gk, qk)")
        bl = beam_line(span_list, oh_left, oh_right, gk or 0, qk or 0, Pg or 0, Pq or 0, code)
        env = bl["envelope"]
        R.inputs.update({"spans": span_list, "oh_left": oh_left, "oh_right": oh_right,
                         "span": round(sum(span_list) + oh_left + oh_right, 3)})
        R.step(f"Beam line: overhang {oh_left:g} m | spans {' + '.join(f'{s:g}' for s in span_list)} m | overhang {oh_right:g} m. "
               f"Loads: gk = {gk or 0} kN/m, qk = {qk or 0} kN/m" + (f", point loads Pg = {Pg or 0}, Pq = {Pq or 0} kN (mid-span / overhang tip)" if (Pg or Pq) else "")
               + f". Stiffness analysis with pattern loading: each span/overhang at {gG}G+{gQ}Q or 1.0G, worst case at every point.")
        nspan = len(span_list)
        for k, sg in enumerate([s for s in bl["segments"]]):
            if sg["kind"] == "span":
                si = [s for s in bl["segments"] if s["kind"] == "span"].index(sg) + 1
                end = si in (1, nspan)
                kind = "ss" if (nspan == 1 and not oh_left and not oh_right) else ("cont" if end else "int")
                regions.append({"name": f"Span {si} sagging", "face": "bot", "M": sg["M_sag"], "L": sg["L"], "kind": kind})
                R.step(f"Span {si} ({sg['L']:g} m): M+ = {sg['M_sag']:.1f} kN·m, Vmax = {sg['V']:.1f} kN")
            else:
                side = "left" if sg["side"] == "oh_l" else "right"
                regions.append({"name": f"Overhang {side} (root, hogging)", "face": "top", "M": sg["M_hog"], "L": sg["L"], "kind": "cant"})
                R.step(f"Overhang {side} ({sg['L']:g} m): M− at root = {sg['M_hog']:.1f} kN·m, Vmax = {sg['V']:.1f} kN")
                if sg["M_sag"] > 1.0:
                    regions.append({"name": f"Overhang {side} sagging", "face": "bot", "M": sg["M_sag"], "L": None, "kind": "cant"})
        for j, sp in enumerate(bl["supports"]):
            if 0 < j < len(bl["supports"]) - 1 and sp["M_hog"] > 0.5:
                regions.append({"name": f"Support {j + 1} hogging", "face": "top", "M": sp["M_hog"], "L": None, "kind": "cont"})
                R.step(f"Support {j + 1}: M− = {sp['M_hog']:.1f} kN·m")
            if sp["M_sag"] > 0.5 and (j == 0 or j == len(bl["supports"]) - 1) and not ((j == 0 and oh_left) or (j > 0 and oh_right)):
                pass
        V = max(s["V"] for s in bl["supports"])
        M_sag = max([r["M"] for r in regions if r["face"] == "bot"] or [0.0])
        M_hog = max([r["M"] for r in regions if r["face"] == "top"] or [0.0])
        shear_face = "top" if M_hog > 0 else "bot"
        R.inputs.update({"M_sag": round(M_sag, 1), "M_hog": round(M_hog, 1), "V": round(V, 1)})
        R.outputs["envelope"] = {**env, "supports": [s["x"] for s in bl["supports"]],
                                 "x0": -oh_left, "x1": sum(span_list) + oh_right}
        R.outputs["analysis"] = {"segments": [{k: (round(v, 2) if isinstance(v, float) else v) for k, v in s.items()} for s in bl["segments"]],
                                 "supports": [{k: round(v, 2) for k, v in s.items()} for s in bl["supports"]]}
    else:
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
                ks, kh = (0.086, 0.086) if support == "cont" else (0.063, 0.063)
                M_sag, M_hog, V = ks * w * span ** 2 + P * span / 5, kh * w * span ** 2 + P * span / 6, 0.6 * w * span + P / 2
                R.step(f"{desc[support].capitalize()} (BS 8110 Table 3.5 style coefficients): w = {w:.2f} kN/m → "
                       f"M+ ≈ {M_sag:.1f}, M− ≈ {M_hog:.1f} kN·m, V ≈ {V:.1f} kN")
            R.inputs.update({"M_sag": round(M_sag, 1), "M_hog": round(M_hog, 1), "V": round(V, 1)})
        elif cant and M_sag and not M_hog:
            M_hog, M_sag = M_sag, 0.0
            R.step("Cantilever: the moment is hogging – main steel goes in the top.")
        M_sag, M_hog, V = float(M_sag or 0), float(M_hog or 0), float(V or 0)
        if cant:
            regions.append({"name": "Cantilever root (hogging)", "face": "top", "M": M_hog, "L": span, "kind": "cant"})
            shear_face = "top"
        else:
            if M_sag:
                regions.append({"name": "Mid-span (sagging)", "face": "bot", "M": M_sag, "L": span, "kind": support})
            if M_hog:
                regions.append({"name": "Support (hogging)", "face": "top", "M": M_hog, "L": None if M_sag else span, "kind": support})
            if not regions:
                regions.append({"name": "Mid-span (sagging)", "face": "bot", "M": 0.0, "L": span, "kind": support})
            shear_face = "top" if (M_hog and support != "ss") else "bot"
    if not span:
        for r in regions:
            r["L"] = None

    Amin_f = (lambda d: 0.0013 * b * h) if code == "BS" else (lambda d: max(0.26 * c["fctm"] / fy, 0.0013) * b * d)
    ctx = {"code": code, "b": b, "h": h, "cover": cover, "link": link, "fc": fc, "fy": fy, "fyd": fyd, "fyv": fyv,
           "bf": (bf if (bf and hf) else None), "regions": regions, "Amin": Amin_f, "budget": _budget}
    if ctx["bf"]:
        d0 = h - cover - link - 12
        Mf = (0.45 if code == "BS" else 0.567) * fc * bf * hf * (d0 - hf / 2) / 1e6
        if M_sag > Mf:
            ctx["bf"] = None
            R.warnings.append("T-beam: neutral axis below the flange – designed conservatively as the rectangular web.")
        else:
            R.step(f"T-beam: Mf = {Mf:.1f} kN·m ≥ M → neutral axis in the flange, sagging designed {bf:g} mm wide")

    R.step(f"{'fcu' if code == 'BS' else 'fck'} = {fc} N/mm², fy = {fy} N/mm², cover {cover:g} mm, links Ø{link}")
    user_fixed = {k: v for k, v in fix.items() if v is not None}
    if user_fixed:
        R.step("Bars fixed by you: " + ", ".join(f"{k.replace('_', ' ')} = {v}" for k, v in user_fixed.items())
               + ("; the design fills in the rest" if auto else ""))

    # ---- bar search ----------------------------------------------------------------------
    if not auto:
        # previous behaviour: lightest single layer per face meeting its own requirement (user values kept)
        (u, top, bot, det), ok, tried = search({**ctx, "strength_only": True}, fix)
    else:
        (u, top, bot, det), ok, tried = search(ctx, fix)
    alt = None
    if not ok and user_fixed and auto:
        (u2, t2, b2, det2), ok2, _ = search(ctx, {k: None for k in fix})
        if ok2:
            alt = (t2, b2)
    R.step(f"Bar search: {tried} arrangement{'s' if tried != 1 else ''} checked → "
           + (f"lightest passing: top {top.label(G)}, bottom {bot.label(G)}" if ok else
              f"none passes; closest: top {top.label(G)}, bottom {bot.label(G)}"))

    # ---- links --------------------------------------------------------------------------
    tens_v = top if shear_face == "top" else bot
    dV = h - tens_v.c
    lk_res = None
    if V:
        lk_res, need, kind, crush, info = _links(ctx, V, dV, tens_v.As, link, auto)
        if lk_res["dia"] != link:
            ctx["link"] = lk_res["dia"]
            top = Arr(top.n1, top.d1, top.n2, top.d2, cover, lk_res["dia"])
            bot = Arr(bot.n1, bot.d1, bot.n2, bot.d2, cover, lk_res["dia"])
            u, det = _evaluate(ctx, top, bot)
            if u > 1.0 and ok:   # the bigger link ate a little depth – search again with it
                (u, top, bot, det), ok, _ = search(ctx, fix)
            dV = h - (top if shear_face == "top" else bot).c
    link_used = lk_res["dia"] if lk_res else link

    # ---- report checks ----------------------------------------------------------------------
    for reg in regions:
        dd = det[reg["name"]]
        tens, comp = (top, bot) if reg["face"] == "top" else (bot, top)
        fl = "top" if reg["face"] == "top" else "bottom"
        if reg["M"] > 0:
            R.step(f"{reg['name']}: M = {reg['M']:.1f} kN·m, d = {dd['d']:.0f} mm, K = {dd['K']:.4f}, z = {dd['z']:.0f} mm → "
                   f"As,req = {dd['As']:.0f} mm² (min {Amin_f(dd['d']):.0f}); {fl} {tens.label(G)} = {tens.As:.0f} mm²"
                   + (f"; compression steel As' = {dd['As2']:.0f} mm² needed, {comp.label(G)} = {comp.As:.0f} mm² provided" if dd['As2'] > 0 else ""))
            R.add(f"Flexure – {reg['name']}", "3.4.4.4" if code == "BS" else "6.1 / UK NA", dd["Areq"], tens.As, "mm²")
            if dd["As2"] > 0:
                R.add(f"Compression steel – {reg['name']}", "3.4.4.4" if code == "BS" else "6.1", dd["As2"], comp.As, "mm²")
        if "ld" in dd:
            inf = dd["ld_info"]
            if code == "BS":
                R.step(f"Deflection, {reg['name']} (L = {reg['L']:g} m): basic L/d {inf['basic']:.1f} × tension MF {inf['MFt']:.2f} "
                       f"(fs = {inf['fs']:.0f}) × compression MF {inf['MFc']:.2f} ({comp.label(G)}) = {dd['ld_allow']:.1f}; actual {dd['ld']:.1f}")
            else:
                R.step(f"Deflection, {reg['name']} (L = {reg['L']:g} m): K = {inf['K']}, ρ = {inf['rho']:.4f}, ρ' = {inf['rho2']:.4f} "
                       f"→ allowable L/d {dd['ld_allow']:.1f}; actual {dd['ld']:.1f}")
            R.add(f"Span/effective depth – {reg['name']}", "3.4.6" if code == "BS" else "7.4.2", dd["ld"], dd["ld_allow"], "–")
    for face, arr in (("top", top), ("bottom", bot)):
        R.add(f"Max steel {face}", "3.12.6.1" if code == "BS" else "9.2.1.1(3)", arr.As, 0.04 * b * h, "mm²")
        n1max = _max_in_layer(b, cover, link_used, arr.d1)
        R.add(f"Bars fit in width – {face} layer 1 ({arr.n1}{G}{arr.d1})", "3.12.11" if code == "BS" else "8.2", arr.n1, n1max, "no.")
        if arr.n2:
            R.add(f"Bars fit in width – {face} layer 2 ({arr.n2}{G}{arr.d2})", "3.12.11" if code == "BS" else "8.2",
                  arr.n2, _max_in_layer(b, cover, link_used, arr.d2), "no.")
    if V and lk_res:
        R.step(f"Shear: V = {V:.1f} kN, d = {dV:.0f} mm, {info} → {kind} links Asv/sv ≥ {need:.3f} mm²/mm")
        if code == "BS":
            R.add("Shear stress v ≤ 0.8√fcu", "3.4.5.2", crush[0], crush[1], "N/mm²")
        else:
            R.add("VEd ≤ VRd,max", "6.2.3(3)", crush[0], crush[1], "kN")
        R.add("Links Asv/sv provided", "3.4.5.3" if code == "BS" else "6.2.3", need, lk_res["prov"], "mm²/mm")

    # ---- depth that would pass -------------------------------------------------------------
    if not R.ok and _depth_search:
        def passes(hh):
            r2 = design(code=code, b=b, h=hh, cover=cover, link=link, grade=grade, fy=fy, fyv=fyv, M_sag=M_sag, M_hog=M_hog,
                        V=V, span=span, support=("cant" if cant else support if not line else "line"), bf=bf, hf=hf,
                        gk=gk if line else 0, qk=qk if line else 0, Pg=Pg if line else 0, Pq=Pq if line else 0,
                        spans=span_list if line else None, oh_left=oh_left if line else 0, oh_right=oh_right if line else 0,
                        auto=True, _depth_search=False, _budget=6000)
            return r2.ok
        h_ok = None
        lo_h, hi_h = h, None
        for f in (1.25, 1.6, 2.2, 3.0):
            hh = math.ceil(h * f / 25) * 25
            if passes(hh):
                hi_h = hh; break
            lo_h = hh
        if hi_h:
            while hi_h - lo_h > 25:
                mid = math.ceil((lo_h + hi_h) / 2 / 25) * 25
                if mid >= hi_h:
                    mid = hi_h - 25
                if passes(mid):
                    hi_h = mid
                else:
                    lo_h = mid
            h_ok = hi_h
        if h_ok:
            R.outputs["h_required_mm"] = h_ok
            R.warnings.append((f"Your fixed bars do not pass and no other arrangement makes a {b:.0f}×{h:.0f} beam pass either"
                               if user_fixed else f"No bar arrangement makes a {b:.0f}×{h:.0f} beam pass")
                              + f" (every practical size, number and 2-layer option was tried). Smallest depth that passes with the auto bars: h = {h_ok} mm"
                              + (" – or use post-tensioning (see below)." if cant or line else "."))
        else:
            R.warnings.append("No bar arrangement passes, even with a much deeper section – widen the beam, add a support or use post-tensioning.")
    if alt:
        t2, b2 = alt
        R.warnings.append(f"Your fixed bar choice cannot pass, but the auto design passes with top {t2.label(G)} and bottom {b2.label(G)} – "
                          "clear the fixed sizes/numbers to use it.")
    if ok and auto and any(r["L"] and r["face"] == "top" and r["kind"] == "cant" for r in regions):
        R.warnings.append("Cantilever: the bottom bars act as compression steel for the span/depth check – they must run the full "
                          "length of the overhang and be properly anchored; do not substitute lighter hangers.")

    # ---- post-tensioning option ----------------------------------------------------------------
    Lc = max([r["L"] for r in regions if r["L"] and r["kind"] == "cant"] or [0])
    Ls = max([r["L"] for r in regions if r["L"] and r["kind"] != "cant"] or [0])
    long_span = Lc >= 3.0 or Ls >= 9.0
    if pt or (not R.ok) or long_span:
        Lpt, sup_pt = (Lc, "cant") if Lc and (Lc * 2.5 >= Ls) else (Ls or span or 0, "cont" if line else support)
        if Lpt:
            wg = ((gk or 0) + 2 * (Pg or 0) / max(Lpt, 0.1)) if (gk or Pg) else b * h * 24e-6
            o = pt_option(code, b, h, Lpt, sup_pt, wg, cover, link_used, fc)
            if o:
                R.outputs["post_tensioning"] = o
                R.step(f"Post-tensioning option (preliminary, load balancing) for the {Lpt:g} m {'overhang' if sup_pt == 'cant' else 'span'}: "
                       f"balance w = {o['w_balanced_kNm']} kN/m with drape e = {o['e_mm']} mm → P = {o['P_req_kN']} kN "
                       f"→ {o['n_strands']} no. {o['strand']}; mean precompression {o['precompression_Nmm2']} N/mm²")
                if not R.ok or pt:
                    R.warnings.append(f"Post-tensioning: about {o['n_strands']} × 15.2 mm strands ({o['P_req_kN']:.0f} kN effective) would balance "
                                      "the permanent load. Final PT design by a PT specialist.")
    if cant or (line and (oh_left or oh_right)):
        R.warnings.append("Overhang: anchor the top bars a full tension anchorage length into the back span / beyond the support, "
                          "and check the back span against uplift when the overhang is fully loaded and the span is not.")

    # ---- outputs ---------------------------------------------------------------------------------
    out = {}
    if any(r["face"] == "bot" for r in regions):
        out["bottom (sagging)"] = {"n": bot.n1, "dia": bot.d1, "As": bot.As, "label": bot.label(G),
                                   "layers": [[bot.n1, bot.d1]] + ([[bot.n2, bot.d2]] if bot.n2 else []),
                                   "As_req": max([det[r["name"]]["As"] for r in regions if r["face"] == "bot"] or [0])}
    if any(r["face"] == "top" for r in regions):
        out["top (hogging)"] = {"n": top.n1, "dia": top.d1, "As": top.As, "label": top.label(G),
                                "layers": [[top.n1, top.d1]] + ([[top.n2, top.d2]] if top.n2 else []),
                                "As_req": max([det[r["name"]]["As"] for r in regions if r["face"] == "top"] or [0])}
    if lk_res:
        lab = f"{G}{lk_res['dia']}@{lk_res['s']} ({lk_res['legs']} legs)"
        out["links"] = {"label": lab, "dia": lk_res["dia"], "s": lk_res["s"], "legs": lk_res["legs"]}
    R.outputs["reinforcement"] = out
    R.outputs["arrangement"] = {
        "T1": f"{top.n1}{G}{top.d1}", "T2": f"{top.n2}{G}{top.d2}" if top.n2 else "",
        "B1": f"{bot.n1}{G}{bot.d1}", "B2": f"{bot.n2}{G}{bot.d2}" if bot.n2 else "",
        "steel_kg_per_m": round((top.As + bot.As) * 7.85e-3, 1)}
    R.outputs["detail"] = {"b": b, "h": h, "cover": cover, "bottom": bot.label(G), "top": top.label(G),
                           "links": out.get("links", {}).get("label", f"{G}8@200"),
                           "top_layers": [[top.n1, top.d1]] + ([[top.n2, top.d2]] if top.n2 else []),
                           "bot_layers": [[bot.n1, bot.d1]] + ([[bot.n2, bot.d2]] if bot.n2 else [])}
    return R

