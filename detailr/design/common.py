"""Shared result container for every design check, so the UI and the PDF calc
sheets can render any element the same way."""
from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass
class Check:
    name: str
    clause: str
    demand: float
    capacity: float
    unit: str = ""
    note: str = ""
    lower_is_better: bool = True  # demand must be <= capacity

    @property
    def util(self) -> float:
        if self.lower_is_better:
            return self.demand / self.capacity if self.capacity else (0.0 if not self.demand else math.inf)
        return self.capacity / self.demand if self.demand else 0.0

    @property
    def ok(self) -> bool:
        return self.util <= 1.0 + 1e-9

    def to_dict(self):
        u = self.util
        return {"name": self.name, "clause": self.clause, "demand": round(self.demand, 3),
                "capacity": round(self.capacity, 3), "unit": self.unit, "note": self.note,
                "util": round(u, 3) if math.isfinite(u) else 99.0, "ok": self.ok}


@dataclass
class DesignResult:
    element: str
    code: str
    title: str
    inputs: dict = field(default_factory=dict)
    checks: list[Check] = field(default_factory=list)
    steps: list[str] = field(default_factory=list)
    outputs: dict = field(default_factory=dict)   # e.g. reinforcement provided
    warnings: list[str] = field(default_factory=list)

    def add(self, *a, **k) -> Check:
        c = Check(*a, **k)
        self.checks.append(c)
        return c

    def step(self, s: str):
        self.steps.append(s)

    @property
    def util(self) -> float:
        us = [c.util for c in self.checks]
        return max(us) if us else 0.0

    @property
    def ok(self) -> bool:
        return all(c.ok for c in self.checks)

    def to_dict(self):
        u = self.util
        return {"element": self.element, "code": self.code, "title": self.title, "inputs": self.inputs,
                "checks": [c.to_dict() for c in self.checks], "steps": self.steps,
                "outputs": self.outputs, "warnings": self.warnings,
                "util": round(u, 3) if math.isfinite(u) else 99.0, "ok": self.ok,
                "status": "PASS" if self.ok else "FAIL"}


def perry(lam, py, E, alpha, lam0):
    """Perry-Robertson strut / LTB formula (BS 5950 Annex C / B)."""
    if lam <= 0:
        return py
    pE = math.pi ** 2 * E / lam ** 2
    eta = max(alpha * (lam - lam0) / 1000.0, 0.0)
    phi = (py + (eta + 1) * pE) / 2
    return pE * py / (phi + math.sqrt(max(phi * phi - pE * py, 0.0)))


def chi_ec(lam_bar, alpha, lam0=0.2, beta=1.0):
    """EN 1993-1-1 6.3.1.2 / 6.3.2.3 reduction factor."""
    if lam_bar <= lam0:
        return 1.0
    phi = 0.5 * (1 + alpha * (lam_bar - lam0) + beta * lam_bar ** 2)
    chi = 1 / (phi + math.sqrt(max(phi * phi - beta * lam_bar ** 2, 0.0)))
    lim = 1.0 if beta == 1.0 else min(1.0, 1 / lam_bar ** 2)
    return min(chi, lim)


def moment_factor_from_diagram(M: list[float]) -> dict:
    """Equivalent uniform moment factors from a moment diagram along a segment.

    Returns BS 5950 mLT (Table 18 general formula), EC3 C1 (via the
    Kirby-Nethercot / AISC Cb approximation) and Cm (0.6+0.4ψ style)."""
    if not M:
        return {"mLT": 1.0, "C1": 1.0, "Cm": 1.0}
    n = len(M)
    absM = [abs(m) for m in M]
    Mmax = max(absM) or 1e-9

    def at(f):
        idx = f * (n - 1)
        lo = int(math.floor(idx)); hi = min(lo + 1, n - 1)
        t = idx - lo
        return M[lo] * (1 - t) + M[hi] * t

    M2, M3, M4 = at(0.25), at(0.5), at(0.75)
    M1, M5 = M[0], M[-1]
    lin = abs(M3 - (M1 + M5) / 2) < 0.02 * Mmax
    if lin:
        big, small = (M1, M5) if abs(M1) >= abs(M5) else (M5, M1)
        beta = small / big if big else 1.0
        mLT = max(0.6 + 0.4 * beta, 0.44)
    else:
        mLT = 0.2 + (0.15 * abs(M2) + 0.5 * abs(M3) + 0.15 * abs(M4)) / Mmax
        mLT = max(mLT, 0.44)
    mLT = min(mLT, 1.0)
    Cb = 12.5 * Mmax / (2.5 * Mmax + 3 * abs(M2) + 4 * abs(M3) + 3 * abs(M4))
    C1 = min(max(Cb, 1.0), 2.7)
    big = M1 if abs(M1) >= abs(M5) else M5
    small = M5 if big is M1 else M1
    psi = small / big if big else 1.0
    Cm = max(0.6 + 0.4 * psi, 0.4) if lin else 0.95
    return {"mLT": round(mLT, 3), "C1": round(C1, 3), "Cm": round(Cm, 3)}
