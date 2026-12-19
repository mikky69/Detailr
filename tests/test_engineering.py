"""Verification against closed-form / textbook results."""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from detailr.analysis.frame import analyse
from detailr.sections import steel
from detailr.design import steel as sd, rc
from detailr import dxf_engine


def _beam(sup, loads):
    return {"dim": 2, "self_weight": False, "nodes": [{"id": 1, "x": 0, "y": 0}, {"id": 2, "x": 6, "y": 0}],
            "sections": [{"id": "S", "type": "steel", "name": "UB 457x191x67"}],
            "members": [{"id": "B", "i": 1, "j": 2, "section": "S"}], "supports": sup,
            "combos": [{"name": "G", "G": 1.0}], **loads}


def test_ss_udl():
    r = analyse(_beam([{"node": 1, "fix": "pinned"}, {"node": 2, "fix": "roller"}],
                      {"member_loads": [{"member": "B", "case": "G", "w": [0, -10, 0]}]}))
    m = r["combos"][0]["members"][0]
    assert abs(max(m["Mmaj"]) - 45) < 1e-6
    EI = 210e6 * steel.get("UB 457x191x67").Iy * 1e-12
    assert abs(min(m["defl"]["v"]) / (-5 * 10 * 6 ** 4 / 384 / EI * 1000) - 1) < 0.01


def test_fixed_point():
    r = analyse(_beam([{"node": 1, "fix": "fixed"}, {"node": 2, "fix": "fixed"}],
                      {"member_loads": [{"member": "B", "case": "G", "kind": "point", "P": [0, -60, 0], "a": 2, "relative": False}]}))
    m = r["combos"][0]["members"][0]
    assert abs(m["Mmaj"][0] + 60 * 2 * 16 / 36) < 1e-3


def test_truss():
    m = {"dim": 2, "self_weight": False, "nodes": [{"id": 1, "x": 0, "y": 0}, {"id": 2, "x": 4, "y": 0}, {"id": 3, "x": 2, "y": 2}],
         "sections": [{"id": "S", "type": "steel", "name": "L 70x70x7"}],
         "members": [{"id": "a", "i": 1, "j": 2, "section": "S", "truss": True}, {"id": "b", "i": 1, "j": 3, "section": "S", "truss": True},
                     {"id": "c", "i": 3, "j": 2, "section": "S", "truss": True}],
         "supports": [{"node": 1, "fix": "pinned"}, {"node": 2, "fix": "roller"}],
         "node_loads": [{"node": 3, "case": "G", "F": [0, -10, 0, 0, 0, 0]}], "combos": [{"name": "G", "G": 1}]}
    N = {x["id"]: x["N"][3] for x in analyse(m)["combos"][0]["members"]}
    assert abs(N["a"] - 5) < 1e-6 and abs(N["b"] + 5 * math.sqrt(2)) < 1e-3


def test_section_props():
    s = steel.get("UB 457x191x67")   # Blue Book: A 85.5, Iy 29400, Wpl 1470, It 37.1
    assert abs(s.A / 100 - 85.5) < 0.5 and abs(s.Iy / 1e4 - 29400) / 29400 < 0.01 and abs(s.Wpl_y / 1e3 - 1470) < 15


def test_bs5950_ltb():
    r = sd.member("BS", "UB 457x191x67", "S275", L=6, My=100)
    mb = [c for c in r.checks if "LTB" in c.name][0].capacity
    assert 150 < mb < 170   # pb ≈ 108 N/mm² at λLT ≈ 111


def test_rc_beam_bs():
    r = rc.beam("BS", 300, 600, grade="C25/30", M_sag=250, V=150, span=6)
    assert r.ok and r.outputs["reinforcement"]["bottom (sagging)"]["As"] >= 1200


def test_bend_radius_fillet():
    pts = dxf_engine.fillet_polyline([[0, 300], [0, 0], [1000, 0]], 50)
    assert len(pts) > 5 and pts[0] == [0, 300]
    assert dxf_engine.shape_length("21", {"A": 310, "B": 5920, "C": 310}, 20) == 6450


def test_point_loads_sfd_bmd():
    """Point load only, and point load + UDL, on a 6 m simply supported beam: hand-calc values."""
    from detailr.analysis import templates
    from detailr.analysis.frame import analyse
    m = templates.make("beam", spans="6", udl_g=0, udl_q=0, point_g=60, point_a=2)
    m["self_weight"] = False; m["combos"] = [{"name": "G", "G": 1.0}]
    mm = analyse(m)["combos"][0]["members"][0]
    assert abs(mm["max"]["Msag"] - 80) < 0.01                    # Pab/L
    assert sorted({round(v, 2) for v in mm["Vy"]}) == [-40.0, 20.0]   # jump of P at a
    m = templates.make("beam", spans="6", udl_g=10, udl_q=0, point_g=60, point_a=2)
    m["self_weight"] = False; m["combos"] = [{"name": "G", "G": 1.0}]
    r = analyse(m)["combos"][0]
    assert [round(x["R"][1], 2) for x in r["reactions"]] == [70.0, 50.0]
    assert abs(r["members"][0]["max"]["Msag"] - 120) < 0.01


def test_beam_line_analysis_hand_values():
    from detailr.design.rc_beam import beam_line
    r = beam_line([6], 0, 0, gk=1 / 1.4, qk=0)
    assert abs(r["segments"][0]["M_sag"] - 4.5) < 1e-6           # wL²/8
    r = beam_line([6, 6], 0, 0, gk=1 / 1.4, qk=0)
    assert abs(r["supports"][1]["M_hog"] - 4.5) < 1e-6           # two equal spans: wL²/8 over the middle support
    r = beam_line([6], 2, 2, gk=1 / 1.4, qk=0)
    assert abs(r["segments"][0]["M_hog"] - 2.0) < 1e-6           # overhang root: wa²/2


def test_auto_design_cantilever_and_overhangs():
    # 5 m cantilever: compression steel and 2 layers make it pass (EC); BS reports the depth that passes
    r = rc.beam("EC", 300, 600, span=5, support="cant", gk=20, qk=10)
    assert r.ok and r.outputs["arrangement"]["T2"]
    r = rc.beam("BS", 300, 600, span=5, support="cant", gk=20, qk=10)
    assert not r.ok and r.outputs["h_required_mm"] and rc.beam("BS", 300, r.outputs["h_required_mm"], span=5, support="cant", gk=20, qk=10).ok
    # continuous beam with overhangs at both ends
    r = rc.beam("BS", 300, 600, support="line", spans="6, 5", oh_left=2, oh_right=2, gk=25, qk=12)
    assert r.ok and "envelope" in r.outputs and len(r.outputs["analysis"]["segments"]) == 4
    # user-fixed layers are respected
    r = rc.beam("BS", 300, 650, span=5, support="cant", gk=20, qk=10, top_dia="25", top_n=4, top2_n=3)
    assert r.outputs["arrangement"]["T1"] == "4Y25" and r.outputs["arrangement"]["T2"] == "3Y25"
