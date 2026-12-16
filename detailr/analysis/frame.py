"""Linear-elastic 2D / 3D frame & truss analysis (direct stiffness method).

Conventions
-----------
* Global axes: X horizontal, **Y vertical (up)**, Z horizontal (out of plane).
  2D models live in the X-Y plane.
* Member local x runs start -> end. Local y is the projection of global Y
  (or global X for vertical members) – so the section's **major axis**
  resists bending in the local x-y plane. ``beta`` rotates the section.
* Units: kN, m, kN·m. Section properties are supplied in mm-units and
  converted internally (E in N/mm² = kN/mm² × 1000 ...).
* Internal forces: N tension +, M_major sagging + (bottom fibre in tension
  for a beam with local y up).

A model is a plain dict (JSON friendly) – see ``example_portal()``.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .. import standards
from ..sections import steel as steel_lib

DOF = 6
G_ACC = 9.81


# ----------------------------------------------------------------------------- sections
def section_props(sec: dict) -> dict:
    """Return A [m2], Imaj, Imin, J [m4], E, G [kN/m2], density [kg/m3]."""
    kind = sec.get("type", "steel")
    if kind == "steel":
        s = steel_lib.get(sec["name"])
        E = sec.get("E", 210000.0) * 1e3  # N/mm2 -> kN/m2
        return {"A": s.A * 1e-6, "Imaj": s.Iy * 1e-12, "Imin": s.Iz * 1e-12,
                "J": max(s.It, 1.0) * 1e-12, "E": E, "G": E / 2.6, "rho": 7850.0,
                "depth": s.h, "width": s.b}
    if kind in ("rc", "concrete", "timber", "rect"):
        b, h = sec.get("b", 300.0), sec.get("h", 500.0)
        if kind == "timber":
            grade = sec.get("grade", "C24")
            E = standards.TIMBER_EN338.get(grade, standards.TIMBER_EN338["C24"])[5] * 1e3
            rho, G = standards.TIMBER_EN338.get(grade, standards.TIMBER_EN338["C24"])[8], E / 16
        else:
            c = standards.concrete(sec.get("grade", "C30/37"))
            E = sec.get("E", c["Ecm"]) * 1e3 * sec.get("stiffness_factor", 1.0)
            rho, G = 2500.0, E / 2.4
        lo, hi = min(b, h), max(b, h)
        beta = 1 / 3 - 0.21 * lo / hi * (1 - (lo / hi) ** 4 / 12)
        return {"A": b * h * 1e-6, "Imaj": b * h ** 3 / 12 * 1e-12, "Imin": h * b ** 3 / 12 * 1e-12,
                "J": beta * hi * lo ** 3 * 1e-12, "E": E, "G": G, "rho": rho, "depth": h, "width": b}
    if kind == "circle":
        d = sec.get("d", 300.0)
        c = standards.concrete(sec.get("grade", "C30/37"))
        E = c["Ecm"] * 1e3
        I = math.pi * d ** 4 / 64 * 1e-12
        return {"A": math.pi * d * d / 4 * 1e-6, "Imaj": I, "Imin": I, "J": 2 * I, "E": E,
                "G": E / 2.4, "rho": 2500.0, "depth": d, "width": d}
    if kind == "custom":
        E = sec.get("E", 210000.0) * 1e3
        return {"A": sec["A"] * 1e-6, "Imaj": sec["Imaj"] * 1e-12, "Imin": sec.get("Imin", sec["Imaj"]) * 1e-12,
                "J": sec.get("J", sec["Imaj"]) * 1e-12, "E": E, "G": sec.get("G", E / 2.6 / 1e3) * 1e3 if "G" in sec else E / 2.6,
                "rho": sec.get("rho", 7850.0), "depth": sec.get("depth", 300), "width": sec.get("width", 150)}
    raise ValueError(f"Unknown section type {kind}")


# ----------------------------------------------------------------------------- geometry
def local_axes(p1, p2, beta_deg=0.0):
    x = np.asarray(p2, float) - np.asarray(p1, float)
    L = float(np.linalg.norm(x))
    if L < 1e-9:
        raise ValueError("Zero-length member")
    x /= L
    aux = np.array([0.0, 1.0, 0.0])
    if abs(x @ aux) > 0.999:
        aux = np.array([-1.0, 0.0, 0.0]) if x[1] > 0 else np.array([1.0, 0.0, 0.0])
    y = aux - (aux @ x) * x
    y /= np.linalg.norm(y)
    z = np.cross(x, y)
    if beta_deg:
        b = math.radians(beta_deg)
        y, z = math.cos(b) * y + math.sin(b) * z, -math.sin(b) * y + math.cos(b) * z
    return L, np.vstack([x, y, z])


def k_local(L, A, E, G, J, Imaj, Imin):
    k = np.zeros((12, 12))
    EA, GJ = E * A / L, G * J / L
    k[0, 0] = k[6, 6] = EA; k[0, 6] = k[6, 0] = -EA
    k[3, 3] = k[9, 9] = GJ; k[3, 9] = k[9, 3] = -GJ
    # bending in local x-y (v, theta_z) uses Imaj
    a, b, c, d = 12 * E * Imaj / L ** 3, 6 * E * Imaj / L ** 2, 4 * E * Imaj / L, 2 * E * Imaj / L
    for (i, j, v) in [(1, 1, a), (1, 5, b), (1, 7, -a), (1, 11, b), (5, 5, c), (5, 7, -b), (5, 11, d),
                      (7, 7, a), (7, 11, -b), (11, 11, c)]:
        k[i, j] = k[j, i] = v
    # bending in local x-z (w, theta_y) uses Imin
    a, b, c, d = 12 * E * Imin / L ** 3, 6 * E * Imin / L ** 2, 4 * E * Imin / L, 2 * E * Imin / L
    for (i, j, v) in [(2, 2, a), (2, 4, -b), (2, 8, -a), (2, 10, -b), (4, 4, c), (4, 8, b), (4, 10, d),
                      (8, 8, a), (8, 10, b), (10, 10, c)]:
        k[i, j] = k[j, i] = v
    return k


def transform(R):
    T = np.zeros((12, 12))
    for i in range(4):
        T[3 * i:3 * i + 3, 3 * i:3 * i + 3] = R
    return T


def fixed_end_forces(L, loads_local):
    """loads_local: list of dicts {kind:'udl'|'point', q:[qx,qy,qz], a?} in local axes (kN/m or kN)."""
    f = np.zeros(12)
    for ld in loads_local:
        qx, qy, qz = ld["q"]
        if ld["kind"] == "udl":
            f[0] += -qx * L / 2; f[6] += -qx * L / 2
            f[1] += -qy * L / 2; f[7] += -qy * L / 2
            f[5] += -qy * L * L / 12; f[11] += qy * L * L / 12
            f[2] += -qz * L / 2; f[8] += -qz * L / 2
            f[4] += qz * L * L / 12; f[10] += -qz * L * L / 12
        elif ld["kind"] == "point":
            a = min(max(ld["a"], 0.0), L); b = L - a
            f[0] += -qx * b / L; f[6] += -qx * a / L
            f[1] += -qy * b * b * (3 * a + b) / L ** 3; f[7] += -qy * a * a * (a + 3 * b) / L ** 3
            f[5] += -qy * a * b * b / L ** 2; f[11] += qy * a * a * b / L ** 2
            f[2] += -qz * b * b * (3 * a + b) / L ** 3; f[8] += -qz * a * a * (a + 3 * b) / L ** 3
            f[4] += qz * a * b * b / L ** 2; f[10] += -qz * a * a * b / L ** 2
    return f


def condense(k, f, released):
    """Static condensation of released local DOFs (moment/torsion releases)."""
    if not released:
        return k, f
    r = sorted(released)
    a = [i for i in range(12) if i not in r]
    Krr = k[np.ix_(r, r)]
    Krr_inv = np.linalg.pinv(Krr)
    Kar = k[np.ix_(a, r)]
    kc = np.zeros_like(k)
    fc = np.zeros_like(f)
    kc[np.ix_(a, a)] = k[np.ix_(a, a)] - Kar @ Krr_inv @ k[np.ix_(r, a)]
    fc[a] = f[a] - Kar @ Krr_inv @ f[r]
    return kc, fc


RELEASE_DOFS = {"start": {"pin": [4, 5], "truss": [4, 5, 3]}, "end": {"pin": [10, 11], "truss": [10, 11]}}


# ----------------------------------------------------------------------------- model
@dataclass
class _Member:
    id: str
    i: int
    j: int
    L: float
    R: np.ndarray
    props: dict
    released: list
    data: dict


class FrameModel:
    def __init__(self, model: dict):
        self.m = model
        self.dim = model.get("dim", 3)
        self.code = standards.code(model.get("code", "BS"))
        self.nodes = model["nodes"]
        self.node_index = {str(n["id"]): k for k, n in enumerate(self.nodes)}
        self.coords = np.array([[float(n["x"]), float(n["y"]), float(n.get("z", 0.0))] for n in self.nodes])
        self.sections = {str(s["id"]): s for s in model.get("sections", [])}
        self.members: list[_Member] = []
        self.warnings: list[str] = []
        for mem in model["members"]:
            i, j = self.node_index[str(mem["i"])], self.node_index[str(mem["j"])]
            sec = self.sections.get(str(mem.get("section")), None) or mem.get("sec") or {"type": "steel", "name": "UB 305x165x40"}
            props = section_props(sec)
            L, R = local_axes(self.coords[i], self.coords[j], mem.get("beta", 0.0))
            rel = []
            if mem.get("truss") or mem.get("type") == "truss":
                rel = RELEASE_DOFS["start"]["truss"] + RELEASE_DOFS["end"]["truss"]
            else:
                if mem.get("release_start"):
                    rel += RELEASE_DOFS["start"]["pin"]
                if mem.get("release_end"):
                    rel += RELEASE_DOFS["end"]["pin"]
            self.members.append(_Member(str(mem["id"]), i, j, L, R, props, rel, {**mem, "sec": sec}))
        self.ndof = DOF * len(self.nodes)

    # -------------------------------------------------------------- loads
    def member_loads_local(self, mem: _Member, case: str):
        out = []
        for ld in self.m.get("member_loads", []):
            if str(ld["member"]) != mem.id or ld.get("case", "G") != case:
                continue
            vec = np.array(ld.get("w", [0, 0, 0]) if ld.get("kind", "udl") == "udl" else ld.get("P", [0, 0, 0]), float)
            if ld.get("axes", "global") == "global":
                if ld.get("projected") and ld.get("kind", "udl") == "udl":
                    # load per horizontal projected length
                    dx = mem.R[0]
                    vec = vec * math.sqrt(dx[0] ** 2 + dx[2] ** 2)
                loc = mem.R @ vec
            else:
                loc = vec
            if ld.get("kind", "udl") == "udl":
                out.append({"kind": "udl", "q": loc.tolist()})
            else:
                a = ld.get("a", 0.5)
                a = a * mem.L if ld.get("relative", True) and a <= 1.0 else a
                out.append({"kind": "point", "q": loc.tolist(), "a": a})
        if case == "G" and self.m.get("self_weight", True):
            w = mem.props["rho"] * mem.props["A"] * G_ACC / 1000.0  # kN/m
            out.append({"kind": "udl", "q": (mem.R @ np.array([0, -w, 0])).tolist(), "sw": True})
        return out

    def cases(self):
        cs = {"G"}
        for ld in self.m.get("member_loads", []) + self.m.get("node_loads", []):
            cs.add(ld.get("case", "G"))
        return sorted(cs)

    # -------------------------------------------------------------- solve one case
    def solve_case(self, case: str):
        K = np.zeros((self.ndof, self.ndof))
        F = np.zeros(self.ndof)
        elem = []
        for mem in self.members:
            p = mem.props
            kl = k_local(mem.L, p["A"], p["E"], p["G"], p["J"], p["Imaj"], p["Imin"])
            loads = self.member_loads_local(mem, case)
            fef = fixed_end_forces(mem.L, loads)
            kl, fef = condense(kl, fef, mem.released)
            T = transform(mem.R)
            kg = T.T @ kl @ T
            dofs = list(range(6 * mem.i, 6 * mem.i + 6)) + list(range(6 * mem.j, 6 * mem.j + 6))
            K[np.ix_(dofs, dofs)] += kg
            F[dofs] -= T.T @ fef
            elem.append((mem, kl, fef, T, dofs, loads))
        for nl in self.m.get("node_loads", []):
            if nl.get("case", "G") != case:
                continue
            n = self.node_index[str(nl["node"])]
            vals = nl.get("F", [0, 0, 0, 0, 0, 0]) + [0] * 6
            F[6 * n:6 * n + 6] += np.array(vals[:6], float)
        fixed = np.zeros(self.ndof, bool)
        for s in self.m.get("supports", []):
            n = self.node_index[str(s["node"])]
            fl = s.get("fix", [1, 1, 1, 1, 1, 1])
            if isinstance(fl, str):
                fl = {"fixed": [1] * 6, "pinned": [1, 1, 1, 0, 0, 0], "roller": [0, 1, 0, 0, 0, 0],
                      "rollerx": [0, 1, 1, 0, 0, 0]}.get(fl, [1] * 6)
            for k in range(6):
                if fl[k]:
                    fixed[6 * n + k] = True
        if self.dim == 2:
            for n in range(len(self.nodes)):
                fixed[6 * n + 2] = fixed[6 * n + 3] = fixed[6 * n + 4] = True
        # auto-restrain DOFs with no stiffness (pure truss joints, released ends)
        diag = np.abs(np.diag(K))
        scale = diag.max() if diag.size else 1.0
        auto = (~fixed) & (diag < 1e-9 * scale)
        if auto.any() and case == "G":
            self.warnings.append(f"{int(auto.sum())} unstiffened rotational/torsional DOF(s) were auto-restrained "
                                 "(typical for truss joints).")
        fixed |= auto
        free = ~fixed
        U = np.zeros(self.ndof)
        Kff = K[np.ix_(free, free)]
        try:
            U[free] = np.linalg.solve(Kff, F[free])
        except np.linalg.LinAlgError:
            raise ValueError("Structure is a mechanism (singular stiffness). Check supports and releases.")
        if not np.all(np.isfinite(U)) or np.abs(U).max() > 1e3:
            raise ValueError("Structure is unstable or a mechanism – check supports/releases.")
        Rxn = K @ U - F
        Rxn[free] = 0.0
        # member end forces
        mem_end = {}
        for mem, kl, fef, T, dofs, loads in elem:
            ul = T @ U[dofs]
            if mem.released:
                # recover released dof displacements are irrelevant: end forces from condensed k
                pass
            fl = kl @ ul + fef
            mem_end[mem.id] = (fl, ul, loads)
        return U, Rxn, mem_end

    # -------------------------------------------------------------- internal force diagrams
    def diagram(self, mem: _Member, fl, ul, loads, n=21):
        L = mem.L
        xs = set(np.linspace(0, L, n).tolist())
        for ld in loads:
            if ld["kind"] == "point":
                xs.update([max(ld["a"] - 1e-6, 0), min(ld["a"] + 1e-6, L)])
        xs = np.array(sorted(xs))
        N, Vy, Vz, T, Mz, My = [], [], [], [], [], []
        for x in xs:
            fx, fy, fz = fl[0], fl[1], fl[2]
            for ld in loads:
                qx, qy, qz = ld["q"]
                if ld["kind"] == "udl":
                    fx += qx * x; fy += qy * x; fz += qz * x
                elif ld["a"] <= x:
                    fx += qx; fy += qy; fz += qz
            N.append(-fx); Vy.append(-fy); Vz.append(-fz); T.append(-fl[3])
            Mz.append(-(fl[5] - x * fl[1] + self._mz_loads(loads, x)))
            My.append(-(fl[4] + x * fl[2] + self._my_loads(loads, x)))
        N, Vy, Vz, T, Mz, My = map(np.array, (N, Vy, Vz, T, Mz, My))
        # deflections from double integration of curvature with end displacement BCs
        p = mem.props
        v = self._deflect(xs, Mz / (p["E"] * p["Imaj"]), ul[1], ul[7])
        w = self._deflect(xs, -My / (p["E"] * p["Imin"]), ul[2], ul[8])
        u = ul[0] + (ul[6] - ul[0]) * xs / L
        return {"x": xs, "N": N, "Vy": Vy, "Vz": Vz, "T": T, "Mmaj": Mz, "Mmin": My, "u": u, "v": v, "w": w}

    @staticmethod
    def _mz_loads(loads, x):
        s = 0.0
        for ld in loads:
            qy = ld["q"][1]
            if ld["kind"] == "udl":
                s += -qy * x * x / 2           # sum (xi-x) qy dxi over [0,x] = -qy x^2/2
            elif ld["a"] <= x:
                s += (ld["a"] - x) * qy
        return s

    @staticmethod
    def _my_loads(loads, x):
        s = 0.0
        for ld in loads:
            qz = ld["q"][2]
            if ld["kind"] == "udl":
                s += qz * x * x / 2            # -sum (xi-x) qz = +qz x^2/2
            elif ld["a"] <= x:
                s += -(ld["a"] - x) * qz
        return s

    @staticmethod
    def _deflect(xs, kappa, v0, vL):
        # cumulative trapezoid twice
        th = np.concatenate([[0], np.cumsum((kappa[1:] + kappa[:-1]) / 2 * np.diff(xs))])
        vv = np.concatenate([[0], np.cumsum((th[1:] + th[:-1]) / 2 * np.diff(xs))])
        L = xs[-1]
        return v0 + (vL - v0) * xs / L + vv - vv[-1] * xs / L

    # -------------------------------------------------------------- full run
    def run(self, combos=None, stations=21):
        cases = self.cases()
        res_cases = {c: self.solve_case(c) for c in cases}
        combos = combos or self.m.get("combos") or standards.LOAD_COMBOS[self.code]
        out = {"cases": cases, "combos": [], "warnings": self.warnings, "dim": self.dim, "code": self.code}
        for cb in combos:
            U = np.zeros(self.ndof); Rx = np.zeros(self.ndof)
            mems = {}
            for c in cases:
                f = cb.get(c, 0.0)
                if not f:
                    continue
                Uc, Rc, me = res_cases[c]
                U += f * Uc; Rx += f * Rc
                for mid, (fl, ul, loads) in me.items():
                    if mid not in mems:
                        mems[mid] = [np.zeros(12), np.zeros(12), []]
                    mems[mid][0] += f * fl
                    mems[mid][1] += f * ul
                    mems[mid][2] += [{**ld, "q": [f * q for q in ld["q"]]} for ld in loads]
            mres = []
            for mem in self.members:
                if mem.id not in mems:
                    fl, ul, lds = np.zeros(12), np.zeros(12), []
                else:
                    fl, ul, lds = mems[mem.id]
                d = self.diagram(mem, fl, ul, lds, stations)
                mres.append({
                    "id": mem.id, "L": mem.L,
                    "end_forces": np.round(fl, 4).tolist(),
                    "x": d["x"].round(4).tolist(),
                    **{k: d[k].round(4).tolist() for k in ("N", "Vy", "Vz", "T", "Mmaj", "Mmin")},
                    "defl": {k: (d[k] * 1000).round(3).tolist() for k in ("u", "v", "w")},  # mm
                    "max": {
                        "N": float(d["N"].max()), "Nmin": float(d["N"].min()),
                        "V": float(np.abs(d["Vy"]).max()), "Vz": float(np.abs(d["Vz"]).max()),
                        "M": float(np.abs(d["Mmaj"]).max()), "Mmin": float(np.abs(d["Mmin"]).max()),
                        "Msag": float(d["Mmaj"].max()), "Mhog": float(d["Mmaj"].min()),
                        "T": float(np.abs(d["T"]).max()),
                        "defl_mm": float(np.abs(np.sqrt(d["v"] ** 2 + d["w"] ** 2)
                                                - 0).max() * 1000),
                        "defl_rel_mm": float(np.abs(d["v"] - (d["v"][0] + (d["v"][-1] - d["v"][0]) * d["x"] / mem.L)).max() * 1000),
                    },
                })
            nd = []
            for k, n in enumerate(self.nodes):
                nd.append({"id": n["id"], "disp": (U[6 * k:6 * k + 3] * 1000).round(4).tolist(),
                           "rot": U[6 * k + 3:6 * k + 6].round(6).tolist()})
            rx = []
            for s in self.m.get("supports", []):
                k = self.node_index[str(s["node"])]
                rx.append({"node": s["node"], "R": Rx[6 * k:6 * k + 6].round(3).tolist()})
            out["combos"].append({"name": cb["name"], "sls": bool(cb.get("sls")), "nodes": nd,
                                  "reactions": rx, "members": mres,
                                  "max_disp_mm": float(np.abs(U.reshape(-1, 6)[:, :3]).max() * 1000) if len(U) else 0})
        out["members_info"] = [{"id": m.id, "L": m.L, "i": self.nodes[m.i]["id"], "j": self.nodes[m.j]["id"],
                                "axes": m.R.round(5).tolist(), "sec": m.data["sec"],
                                "role": member_role(m), "props": {k: v for k, v in m.props.items()}}
                               for m in self.members]
        return out


def member_role(m: _Member) -> str:
    if m.data.get("role"):
        return m.data["role"]
    if m.data.get("truss") or m.data.get("type") == "truss":
        return "truss"
    if abs(m.R[0][1]) > 0.97:
        return "column"
    if abs(m.R[0][1]) > 0.2:
        return "rafter"
    return "beam"


def analyse(model: dict) -> dict:
    return FrameModel(model).run()


# ----------------------------------------------------------------------------- templates
def example_portal(span=20.0, eaves=6.0, apex=1.5, code="BS"):
    return {
        "name": "Portal frame", "dim": 2, "code": code, "self_weight": True,
        "nodes": [{"id": 1, "x": 0, "y": 0}, {"id": 2, "x": 0, "y": eaves},
                  {"id": 3, "x": span / 2, "y": eaves + apex}, {"id": 4, "x": span, "y": eaves},
                  {"id": 5, "x": span, "y": 0}],
        "sections": [{"id": "COL", "type": "steel", "name": "UB 457x191x67"},
                     {"id": "RAF", "type": "steel", "name": "UB 406x178x54"}],
        "members": [{"id": "C1", "i": 1, "j": 2, "section": "COL", "material": "steel"},
                    {"id": "R1", "i": 2, "j": 3, "section": "RAF", "material": "steel"},
                    {"id": "R2", "i": 3, "j": 4, "section": "RAF", "material": "steel"},
                    {"id": "C2", "i": 4, "j": 5, "section": "COL", "material": "steel"}],
        "supports": [{"node": 1, "fix": "pinned"}, {"node": 5, "fix": "pinned"}],
        "member_loads": [
            {"member": "R1", "case": "G", "w": [0, -3.0, 0], "projected": True},
            {"member": "R2", "case": "G", "w": [0, -3.0, 0], "projected": True},
            {"member": "R1", "case": "Q", "w": [0, -3.6, 0], "projected": True},
            {"member": "R2", "case": "Q", "w": [0, -3.6, 0], "projected": True},
            {"member": "C1", "case": "W", "w": [4.0, 0, 0]},
            {"member": "C2", "case": "W", "w": [2.5, 0, 0]},
        ],
    }
