"""Design every member of an analysed model against its code (post-processor)."""
from __future__ import annotations

from ..design import steel as sd, rc, timber
from ..sections import steel as lib


def _envelope(res, mid):
    env = {"Nmin": 0.0, "Nmax": 0.0, "M": 0.0, "Mmin": 0.0, "Msag": 0.0, "Mhog": 0.0, "V": 0.0, "Vz": 0.0,
           "defl": 0.0, "diag": None, "Mbest": -1}
    for cb in res["combos"]:
        m = next(x for x in cb["members"] if x["id"] == mid)
        mx = m["max"]
        if cb["sls"]:
            env["defl"] = max(env["defl"], mx["defl_rel_mm"])
            env["sls_M"] = max(env.get("sls_M", 0), mx["M"])
            continue
        env["Nmin"] = min(env["Nmin"], mx["Nmin"])
        env["Nmax"] = max(env["Nmax"], mx["N"])
        env["Msag"] = max(env["Msag"], mx["Msag"])
        env["Mhog"] = min(env["Mhog"], mx["Mhog"])
        env["Mmin"] = max(env["Mmin"], mx["Mmin"])
        env["V"] = max(env["V"], mx["V"])
        env["Vz"] = max(env["Vz"], mx["Vz"])
        if mx["M"] > env["Mbest"]:
            env["Mbest"], env["M"], env["diag"] = mx["M"], mx["M"], m["Mmaj"]
    return env


def design_member(info, env, code, grade="S275", restrained=False, k_col=0.85, L_LT=None):
    sec = info["sec"]
    L = info["L"]
    role = info["role"]
    kind = sec.get("type", "steel")
    if kind == "steel":
        if role == "truss":
            N = env["Nmin"] if abs(env["Nmin"]) >= env["Nmax"] else env["Nmax"]
            r = sd.truss_member(code, sec["name"], grade, L, N)
            if env["Nmin"] < 0 and env["Nmax"] > 0:
                r2 = sd.truss_member(code, sec["name"], grade, L, env["Nmax"] if N < 0 else env["Nmin"])
                if r2.util > r.util:
                    r = r2
            return r
        Lk = k_col * L if role == "column" else L
        LLT = 0 if restrained else (L_LT if L_LT is not None else L)
        r1 = sd.member(code, sec["name"], grade, L=L, Ly=Lk, Lz=min(Lk, LLT) if L_LT else Lk, L_LT=LLT,
                       N=env["Nmin"], My=env["M"], Mz=env["Mmin"], Vy=env["V"], M_diagram=env["diag"],
                       defl_mm=env["defl"] if role != "column" else 0, span_for_defl=L,
                       defl_limit=200 if role == "rafter" else 360, title=f"{info['id']} {sec['name']}")
        if env["Nmax"] > 1e-3:
            r2 = sd.member(code, sec["name"], grade, L=L, L_LT=LLT, N=env["Nmax"], My=env["M"],
                           Mz=env["Mmin"], Vy=env["V"], M_diagram=env["diag"], title=f"{info['id']} {sec['name']}")
            if r2.util > r1.util:
                return r2
        return r1
    if kind in ("rc", "concrete"):
        b, h = sec.get("b", 300), sec.get("h", 500)
        if role == "column":
            return rc.column(code, b, h, N=max(-env["Nmin"], 1.0), Mx=env["M"], My=env["Mmin"],
                             lex=k_col * L, ley=k_col * L, title=f"{info['id']} column {b}×{h}")
        return rc.beam(code, b, h, M_sag=max(env["Msag"], 0.0), M_hog=abs(min(env["Mhog"], 0.0)), V=env["V"],
                       span=L, support="cont" if env["Mhog"] < -0.2 * max(env["Msag"], 1e-6) else "ss",
                       title=f"{info['id']} beam {b}×{h}")
    if kind == "timber":
        b, h = sec.get("b", 75), sec.get("h", 225)
        if role == "column":
            return timber.column(code, b, h, sec.get("grade", "C24"), L, max(-env["Nmin"], 0.1), env["M"],
                                 title=f"{info['id']} post")
        w = 8 * env.get("sls_M", env["M"] / 1.45) / L ** 2
        return timber.beam(code, b, h, sec.get("grade", "C24"), L, gk=w / 2, qk=w / 2, title=f"{info['id']} timber")
    return None


def design_model(model, res, grade="S275", restrained_beams=False):
    code = res.get("code") or model.get("code", "BS")
    out = []
    steel_kg = conc_m3 = timber_m3 = 0.0
    for info in res["members_info"]:
        env = _envelope(res, info["id"])
        mem = next((m for m in model["members"] if str(m["id"]) == info["id"]), {})
        r = design_member(info, env, code, mem.get("grade", grade), mem.get("restrained", restrained_beams),
                          L_LT=mem.get("L_LT"))
        sec = info["sec"]
        if sec.get("type", "steel") == "steel":
            steel_kg += lib.get(sec["name"]).mass * info["L"]
        elif sec.get("type") == "timber":
            timber_m3 += sec.get("b", 75) * sec.get("h", 225) * 1e-6 * info["L"]
        else:
            conc_m3 += sec.get("b", 300) * sec.get("h", 500) * 1e-6 * info["L"]
        if r is None:
            out.append({"id": info["id"], "util": 0, "status": "N/A"})
            continue
        d = r.to_dict()
        gov = max(d["checks"], key=lambda c: c["util"]) if d["checks"] else {"name": "-"}
        out.append({"id": info["id"], "role": info["role"], "section": sec.get("name") or f"{sec.get('b')}×{sec.get('h')}",
                    "util": d["util"], "status": d["status"], "governing": gov["name"], "result": d,
                    "envelope": {k: (round(v, 2) if isinstance(v, float) else None) for k, v in env.items() if k != "diag"}})
    return {"members": out, "quantities": {"steel_kg": round(steel_kg, 1), "concrete_m3": round(conc_m3, 2),
                                           "timber_m3": round(timber_m3, 3)}}
