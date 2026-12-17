"""Parametric model generators for the interactive modeller."""
from __future__ import annotations

from .frame import example_portal


def portal(span=20, eaves=6, apex=1.5, code="BS", **_):
    m = example_portal(float(span), float(eaves), float(apex), code)
    m["sections"] = [{"id": "COL", "type": "steel", "name": "UB 533x210x92"},
                     {"id": "RAF", "type": "steel", "name": "UB 457x191x67"}]
    for mem in m["members"]:
        mem["L_LT"] = 1.8 if mem["id"].startswith("C") else 1.5   # side rails / purlins restrain
    return m


def truss(span=12.0, height=2.0, panels=6, kind="pratt", code="BS", load_g=1.0, load_q=0.75,
          spacing=4.0, chord="SHS 100x100x5", web="L 80x80x8", **_):
    """Roof truss (Pratt / Howe / Warren / Fink-like pitched). Panel point loads from kN/m² × spacing."""
    n = int(panels)
    dx = span / n
    pitched = kind in ("fink", "pitched", "howe_pitched")
    nodes, members = [], []
    for i in range(n + 1):
        nodes.append({"id": i + 1, "x": i * dx, "y": 0.0})
    top = []
    for i in range(n + 1):
        if pitched:
            y = height * (1 - abs(2 * i / n - 1))
        else:
            y = height
        if pitched and i in (0, n):
            top.append(i + 1)
            continue
        nid = len(nodes) + 1
        nodes.append({"id": nid, "x": i * dx, "y": y})
        top.append(nid)
    mid = 0
    def add(a, b, sec):
        nonlocal mid
        mid += 1
        members.append({"id": f"T{mid}", "i": a, "j": b, "section": sec, "truss": True})
    for i in range(n):
        add(i + 1, i + 2, "CH")             # bottom chord
        add(top[i], top[i + 1], "CH")       # top chord
    vert = range(1, n) if pitched else ([0, n] if kind == "warren" else range(0, n + 1))
    for i in vert:
        if top[i] != i + 1:
            add(i + 1, top[i], "WB")        # verticals
    for i in range(n):
        if kind == "warren":
            if i % 2 == 0:
                add(i + 1, top[i + 1], "WB")
            else:
                add(top[i], i + 2, "WB")
        else:
            left = i < n / 2
            howe = kind.startswith("howe")
            if left == howe:
                add(i + 1, top[i + 1], "WB") if top[i + 1] != i + 2 else None
            else:
                add(top[i], i + 2, "WB") if top[i] != i + 1 else None
    P_g, P_q = load_g * spacing * dx, load_q * spacing * dx
    loads = []
    for k, t in enumerate(top):
        f = 0.5 if k in (0, n) else 1.0
        loads.append({"node": t, "case": "G", "F": [0, -P_g * f, 0, 0, 0, 0]})
        loads.append({"node": t, "case": "Q", "F": [0, -P_q * f, 0, 0, 0, 0]})
    return {"name": f"{kind.title()} truss {span} m", "dim": 2, "code": code, "self_weight": True,
            "nodes": nodes, "members": members,
            "sections": [{"id": "CH", "type": "steel", "name": chord}, {"id": "WB", "type": "steel", "name": web}],
            "supports": [{"node": 1, "fix": "pinned"}, {"node": n + 1, "fix": "roller"}],
            "node_loads": loads, "member_loads": []}


def frame2d(bays=3, storeys=3, bay=6.0, storey=3.5, code="BS", material="rc", udl_g=25.0, udl_q=10.0,
            wind=5.0, **_):
    nodes, members = [], []
    nid = lambda i, j: j * (bays + 1) + i + 1
    for j in range(storeys + 1):
        for i in range(bays + 1):
            nodes.append({"id": nid(i, j), "x": i * bay, "y": j * storey})
    k = 0
    loads = []
    for j in range(storeys):
        for i in range(bays + 1):
            k += 1
            members.append({"id": f"C{k}", "i": nid(i, j), "j": nid(i, j + 1), "section": "COL"})
    for j in range(1, storeys + 1):
        for i in range(bays):
            k += 1
            mid = f"B{k}"
            members.append({"id": mid, "i": nid(i, j), "j": nid(i + 1, j), "section": "BM"})
            loads.append({"member": mid, "case": "G", "w": [0, -udl_g, 0]})
            loads.append({"member": mid, "case": "Q", "w": [0, -udl_q, 0]})
        loads_node = {"node": nid(0, j), "case": "W", "F": [wind * storey, 0, 0, 0, 0, 0]}
        loads.append(loads_node)
    secs = ([{"id": "COL", "type": "rc", "b": 300, "h": 300}, {"id": "BM", "type": "rc", "b": 230, "h": 450}]
            if material == "rc" else
            [{"id": "COL", "type": "steel", "name": "UC 254x254x73"}, {"id": "BM", "type": "steel", "name": "UB 406x178x60"}])
    return {"name": f"{bays}-bay {storeys}-storey frame", "dim": 2, "code": code, "self_weight": True,
            "nodes": nodes, "members": members, "sections": secs,
            "supports": [{"node": nid(i, 0), "fix": "fixed"} for i in range(bays + 1)],
            "member_loads": [l for l in loads if "member" in l], "node_loads": [l for l in loads if "node" in l]}


def continuous_beam(spans=(5.0, 6.0, 5.0), code="BS", material="rc", udl_g=20.0, udl_q=12.0,
                    point_g=0.0, point_q=0.0, point_span=1, point_a=0.0, cantilever=0.0, **_):
    if isinstance(spans, str):
        spans = [float(s) for s in spans.split(",") if s.strip()]
    x = 0.0
    nodes = [{"id": 1, "x": 0.0, "y": 0.0}]
    for s in spans:
        x += s
        nodes.append({"id": len(nodes) + 1, "x": x, "y": 0.0})
    members, loads = [], []
    for i in range(len(spans)):
        members.append({"id": f"S{i+1}", "i": i + 1, "j": i + 2, "section": "BM"})
        if udl_g:
            loads.append({"member": f"S{i+1}", "case": "G", "w": [0, -udl_g, 0]})
        if udl_q:
            loads.append({"member": f"S{i+1}", "case": "Q", "w": [0, -udl_q, 0]})
    # optional point load on one span (a = 0 → mid-span)
    k = min(max(int(point_span or 1), 1), len(spans)) - 1
    a = float(point_a or 0) or spans[k] / 2
    a = min(max(a, 0.0), spans[k])
    for case, P in (("G", point_g), ("Q", point_q)):
        if P:
            loads.append({"member": f"S{k+1}", "case": case, "kind": "point", "P": [0, -float(P), 0], "a": a, "relative": False})
    sup = [{"node": 1, "fix": "pinned"}] + [{"node": i + 2, "fix": "roller"} for i in range(len(spans))]
    sec = {"id": "BM", "type": "rc", "b": 300, "h": 600} if material == "rc" else {"id": "BM", "type": "steel", "name": "UB 406x178x60"}
    return {"name": "Continuous beam", "dim": 2, "code": code, "self_weight": True, "nodes": nodes,
            "members": members, "sections": [sec], "supports": sup, "member_loads": loads, "node_loads": []}


def frame3d(bays_x=2, bays_z=2, storeys=2, bay_x=6.0, bay_z=5.0, storey=3.5, code="BS", material="steel",
            udl_g=15.0, udl_q=7.5, wind=3.0, **_):
    nodes, members, loads = [], [], []
    def nid(i, k, j):
        return j * (bays_x + 1) * (bays_z + 1) + k * (bays_x + 1) + i + 1
    for j in range(storeys + 1):
        for k in range(bays_z + 1):
            for i in range(bays_x + 1):
                nodes.append({"id": nid(i, k, j), "x": i * bay_x, "y": j * storey, "z": k * bay_z})
    m = 0
    for j in range(storeys):
        for k in range(bays_z + 1):
            for i in range(bays_x + 1):
                m += 1
                members.append({"id": f"C{m}", "i": nid(i, k, j), "j": nid(i, k, j + 1), "section": "COL"})
    for j in range(1, storeys + 1):
        for k in range(bays_z + 1):
            for i in range(bays_x):
                m += 1
                members.append({"id": f"BX{m}", "i": nid(i, k, j), "j": nid(i + 1, k, j), "section": "BM"})
                loads += [{"member": f"BX{m}", "case": "G", "w": [0, -udl_g, 0]},
                          {"member": f"BX{m}", "case": "Q", "w": [0, -udl_q, 0]}]
        for k in range(bays_z):
            for i in range(bays_x + 1):
                m += 1
                members.append({"id": f"BZ{m}", "i": nid(i, k, j), "j": nid(i, k + 1, j), "section": "SB"})
        for k in range(bays_z + 1):
            loads.append({"node": nid(0, k, j), "case": "W", "F": [wind * storey * bay_z / max(bays_z, 1), 0, 0, 0, 0, 0]})
    secs = ([{"id": "COL", "type": "steel", "name": "UC 203x203x60"}, {"id": "BM", "type": "steel", "name": "UB 406x178x60"},
             {"id": "SB", "type": "steel", "name": "UB 305x165x40"}] if material == "steel" else
            [{"id": "COL", "type": "rc", "b": 300, "h": 300}, {"id": "BM", "type": "rc", "b": 230, "h": 450},
             {"id": "SB", "type": "rc", "b": 230, "h": 400}])
    return {"name": "3D building frame", "dim": 3, "code": code, "self_weight": True, "nodes": nodes,
            "members": members, "sections": secs,
            "supports": [{"node": nid(i, k, 0), "fix": "fixed"} for k in range(bays_z + 1) for i in range(bays_x + 1)],
            "member_loads": [l for l in loads if "member" in l], "node_loads": [l for l in loads if "node" in l]}


TEMPLATES = {"portal": portal, "truss": truss, "frame2d": frame2d, "beam": continuous_beam, "frame3d": frame3d}


def make(template, **params):
    return TEMPLATES[template](**params)
