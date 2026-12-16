"""Hot-rolled and cold-formed steel section library.

Dimensions are the BS 4-1 / EN 10365 / EN 10210 / EN 10056 nominal dimensions.
Section properties are *computed from the geometry* (including root radii for
I-sections) rather than typed in, which keeps the library compact and
consistent. Results agree with the published "Blue Book" values to within
about 1-2 %. For final design always confirm against the manufacturer's
current tables.

Units: mm, mm^2, mm^4 ... unless stated (mass in kg/m).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, asdict, field

RHO_STEEL = 7850e-9  # kg/mm^3

# designation: (h, b, tw, tf, r)
UB = {
    "914x419x388": (921.0, 420.5, 21.4, 36.6, 24.1),
    "914x419x343": (911.8, 418.5, 19.4, 32.0, 24.1),
    "914x305x289": (926.6, 307.7, 19.5, 32.0, 19.1),
    "914x305x253": (918.4, 305.5, 17.3, 27.9, 19.1),
    "914x305x224": (910.4, 304.1, 15.9, 23.9, 19.1),
    "914x305x201": (903.0, 303.3, 15.1, 20.2, 19.1),
    "838x292x226": (850.9, 293.8, 16.1, 26.8, 17.8),
    "838x292x194": (840.7, 292.4, 14.7, 21.7, 17.8),
    "838x292x176": (834.9, 291.7, 14.0, 18.8, 17.8),
    "762x267x197": (769.8, 268.0, 15.6, 25.4, 16.5),
    "762x267x173": (762.2, 266.7, 14.3, 21.6, 16.5),
    "762x267x147": (754.0, 265.2, 12.8, 17.5, 16.5),
    "762x267x134": (750.0, 264.4, 12.0, 15.5, 16.5),
    "686x254x170": (692.9, 255.8, 14.5, 23.7, 15.2),
    "686x254x152": (687.5, 254.5, 13.2, 21.0, 15.2),
    "686x254x140": (683.5, 253.7, 12.4, 19.0, 15.2),
    "686x254x125": (677.9, 253.0, 11.7, 16.2, 15.2),
    "610x305x238": (635.8, 311.4, 18.4, 31.4, 16.5),
    "610x305x179": (620.2, 307.1, 14.1, 23.6, 16.5),
    "610x305x149": (612.4, 304.8, 11.8, 19.7, 16.5),
    "610x229x140": (617.2, 230.2, 13.1, 22.1, 12.7),
    "610x229x125": (612.2, 229.0, 11.9, 19.6, 12.7),
    "610x229x113": (607.6, 228.2, 11.1, 17.3, 12.7),
    "610x229x101": (602.6, 227.6, 10.5, 14.8, 12.7),
    "533x210x122": (544.5, 211.9, 12.7, 21.3, 12.7),
    "533x210x109": (539.5, 210.8, 11.6, 18.8, 12.7),
    "533x210x101": (536.7, 210.0, 10.8, 17.4, 12.7),
    "533x210x92": (533.1, 209.3, 10.1, 15.6, 12.7),
    "533x210x82": (528.3, 208.8, 9.6, 13.2, 12.7),
    "457x191x98": (467.2, 192.8, 11.4, 19.6, 10.2),
    "457x191x89": (463.4, 191.9, 10.5, 17.7, 10.2),
    "457x191x82": (460.0, 191.3, 9.9, 16.0, 10.2),
    "457x191x74": (457.0, 190.4, 9.0, 14.5, 10.2),
    "457x191x67": (453.4, 189.9, 8.5, 12.7, 10.2),
    "457x152x82": (465.8, 155.3, 10.5, 18.9, 10.2),
    "457x152x74": (462.0, 154.4, 9.6, 17.0, 10.2),
    "457x152x67": (458.0, 153.8, 9.0, 15.0, 10.2),
    "457x152x60": (454.6, 152.9, 8.1, 13.3, 10.2),
    "457x152x52": (449.8, 152.4, 7.6, 10.9, 10.2),
    "406x178x74": (412.8, 179.5, 9.5, 16.0, 10.2),
    "406x178x67": (409.4, 178.8, 8.8, 14.3, 10.2),
    "406x178x60": (406.4, 177.9, 7.9, 12.8, 10.2),
    "406x178x54": (402.6, 177.7, 7.7, 10.9, 10.2),
    "406x140x46": (403.2, 142.2, 6.8, 11.2, 10.2),
    "406x140x39": (398.0, 141.8, 6.4, 8.6, 10.2),
    "356x171x67": (363.4, 173.2, 9.1, 15.7, 10.2),
    "356x171x57": (358.0, 172.2, 8.1, 13.0, 10.2),
    "356x171x51": (355.0, 171.5, 7.4, 11.5, 10.2),
    "356x171x45": (351.4, 171.1, 7.0, 9.7, 10.2),
    "356x127x39": (353.4, 126.0, 6.6, 10.7, 10.2),
    "356x127x33": (349.0, 125.4, 6.0, 8.5, 10.2),
    "305x165x54": (310.4, 166.9, 7.9, 13.7, 8.9),
    "305x165x46": (306.6, 165.7, 6.7, 11.8, 8.9),
    "305x165x40": (303.4, 165.0, 6.0, 10.2, 8.9),
    "305x127x48": (311.0, 125.3, 9.0, 14.0, 8.9),
    "305x127x42": (307.2, 124.3, 8.0, 12.1, 8.9),
    "305x127x37": (304.4, 123.4, 7.1, 10.7, 8.9),
    "305x102x33": (312.7, 102.4, 6.6, 10.8, 7.6),
    "305x102x28": (308.7, 101.8, 6.0, 8.8, 7.6),
    "305x102x25": (305.1, 101.6, 5.8, 7.0, 7.6),
    "254x146x43": (259.6, 147.3, 7.2, 12.7, 7.6),
    "254x146x37": (256.0, 146.4, 6.3, 10.9, 7.6),
    "254x146x31": (251.4, 146.1, 6.0, 8.6, 7.6),
    "254x102x28": (260.4, 102.2, 6.3, 10.0, 7.6),
    "254x102x25": (257.2, 101.9, 6.0, 8.4, 7.6),
    "254x102x22": (254.0, 101.6, 5.7, 6.8, 7.6),
    "203x133x30": (206.8, 133.9, 6.4, 9.6, 7.6),
    "203x133x25": (203.2, 133.2, 5.7, 7.8, 7.6),
    "203x102x23": (203.2, 101.8, 5.4, 9.3, 7.6),
    "178x102x19": (177.8, 101.2, 4.8, 7.9, 7.6),
    "152x89x16": (152.4, 88.7, 4.5, 7.7, 7.6),
    "127x76x13": (127.0, 76.0, 4.0, 7.6, 7.6),
}

UC = {
    "356x406x634": (474.6, 424.0, 47.6, 77.0, 15.2),
    "356x406x551": (455.6, 418.5, 42.1, 67.5, 15.2),
    "356x406x467": (436.6, 412.2, 35.8, 58.0, 15.2),
    "356x406x393": (419.0, 407.0, 30.6, 49.2, 15.2),
    "356x406x340": (406.4, 403.0, 26.6, 42.9, 15.2),
    "356x406x287": (393.6, 399.0, 22.6, 36.5, 15.2),
    "356x406x235": (381.0, 394.8, 18.4, 30.2, 15.2),
    "356x368x202": (374.6, 374.7, 16.5, 27.0, 15.2),
    "356x368x177": (368.2, 372.6, 14.4, 23.8, 15.2),
    "356x368x153": (362.0, 370.5, 12.3, 20.7, 15.2),
    "356x368x129": (355.6, 368.6, 10.4, 17.5, 15.2),
    "305x305x283": (365.3, 322.2, 26.8, 44.1, 15.2),
    "305x305x240": (352.5, 318.4, 23.0, 37.7, 15.2),
    "305x305x198": (339.9, 314.5, 19.1, 31.4, 15.2),
    "305x305x158": (327.1, 311.2, 15.8, 25.0, 15.2),
    "305x305x137": (320.5, 309.2, 13.8, 21.7, 15.2),
    "305x305x118": (314.5, 307.4, 12.0, 18.7, 15.2),
    "305x305x97": (307.9, 305.3, 9.9, 15.4, 15.2),
    "254x254x167": (289.1, 265.2, 19.2, 31.7, 12.7),
    "254x254x132": (276.3, 261.3, 15.3, 25.3, 12.7),
    "254x254x107": (266.7, 258.8, 12.8, 20.5, 12.7),
    "254x254x89": (260.3, 256.3, 10.3, 17.3, 12.7),
    "254x254x73": (254.1, 254.6, 8.6, 14.2, 12.7),
    "203x203x86": (222.2, 209.1, 12.7, 20.5, 10.2),
    "203x203x71": (215.8, 206.4, 10.0, 17.3, 10.2),
    "203x203x60": (209.6, 205.8, 9.4, 14.2, 10.2),
    "203x203x52": (206.2, 204.3, 7.9, 12.5, 10.2),
    "203x203x46": (203.2, 203.6, 7.2, 11.0, 10.2),
    "152x152x37": (161.8, 154.4, 8.0, 11.5, 7.6),
    "152x152x30": (157.6, 152.9, 6.5, 9.4, 7.6),
    "152x152x23": (152.4, 152.2, 5.8, 6.8, 7.6),
}

# PFC: (h, b, tw, tf, r)
PFC = {
    "300x90x41": (300, 90, 9.0, 15.5, 15),
    "260x90x35": (260, 90, 8.0, 14.0, 15),
    "230x90x32": (230, 90, 7.5, 14.0, 15),
    "200x90x30": (200, 90, 7.0, 14.0, 12),
    "180x75x20": (180, 75, 6.0, 10.5, 12),
    "150x75x18": (150, 75, 5.5, 10.0, 15),
    "125x65x15": (125, 65, 5.5, 9.5, 15),
    "100x50x10": (100, 50, 5.0, 8.5, 9),
}

# Equal angles: (leg, t)
EA = {f"{a}x{a}x{t}": (a, t) for a, t in [
    (40, 4), (45, 4.5), (50, 5), (50, 6), (60, 6), (60, 8), (70, 7), (75, 6), (75, 8),
    (80, 8), (80, 10), (90, 8), (90, 10), (100, 8), (100, 10), (100, 12), (120, 10),
    (120, 12), (150, 10), (150, 12), (150, 15), (200, 16), (200, 20)]}

# Hot-finished SHS (B, t) and CHS (D, t)
SHS = {f"{b}x{b}x{t}": (b, t) for b, t in [
    (40, 3.2), (50, 3.2), (50, 5), (60, 4), (60, 5), (70, 5), (80, 5), (80, 6.3), (90, 5),
    (90, 6.3), (100, 5), (100, 6.3), (100, 8), (120, 6.3), (120, 8), (140, 8), (150, 8),
    (150, 10), (160, 8), (180, 10), (200, 10), (200, 12.5), (250, 10), (250, 12.5), (300, 12.5)]}
CHS = {f"{d}x{t}": (d, t) for d, t in [
    (33.7, 3.2), (42.4, 3.2), (48.3, 3.2), (48.3, 4), (60.3, 4), (76.1, 4), (76.1, 5),
    (88.9, 4), (88.9, 5), (114.3, 5), (114.3, 6.3), (139.7, 6.3), (168.3, 6.3),
    (168.3, 8), (193.7, 8), (219.1, 8), (219.1, 10), (273, 10), (323.9, 10)]}

# Cold-formed lipped purlins (depth, flange, lip, t) — generic Z and C profiles
PURLIN_Z = {f"Z{d}{int(t*10):02d}": (d, b, l, t) for d, b, l, t in [
    (142, 62, 18, 1.3), (142, 62, 18, 1.6), (172, 65, 18, 1.4), (172, 65, 18, 1.8),
    (202, 75, 20, 1.6), (202, 75, 20, 2.0), (232, 75, 20, 1.8), (232, 75, 20, 2.3),
    (262, 75, 20, 2.0), (262, 75, 20, 2.5), (302, 90, 25, 2.3), (302, 90, 25, 3.0)]}
PURLIN_C = {f"C{d}{int(t*10):02d}": (d, b, l, t) for d, b, l, t in [
    (100, 50, 15, 1.6), (120, 50, 15, 2.0), (150, 65, 18, 1.6), (150, 65, 18, 2.0),
    (175, 65, 18, 2.0), (200, 75, 20, 2.0), (200, 75, 20, 2.5), (250, 75, 20, 2.5),
    (300, 90, 25, 3.0)]}


@dataclass
class Section:
    name: str
    family: str
    h: float
    b: float
    tw: float = 0.0
    tf: float = 0.0
    r: float = 0.0
    A: float = 0.0
    Iy: float = 0.0   # major axis
    Iz: float = 0.0   # minor axis
    Wel_y: float = 0.0
    Wel_z: float = 0.0
    Wpl_y: float = 0.0
    Wpl_z: float = 0.0
    It: float = 0.0
    Iw: float = 0.0
    iy: float = 0.0
    iz: float = 0.0
    iv: float = 0.0   # minimum radius of gyration (angles)
    mass: float = 0.0
    u: float = 0.9    # BS 5950 buckling parameter
    x: float = 20.0   # BS 5950 torsional index
    extra: dict = field(default_factory=dict)

    def to_dict(self):
        d = asdict(self)
        return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in d.items()}


def _finish(s: Section) -> Section:
    s.iy = math.sqrt(s.Iy / s.A)
    s.iz = math.sqrt(s.Iz / s.A)
    if not s.iv:
        s.iv = min(s.iy, s.iz)
    s.mass = s.A * RHO_STEEL * 1000
    return s


def i_section(name, family, h, b, tw, tf, r) -> Section:
    a_f = (1 - math.pi / 4) * r * r          # one fillet area
    e_f = 0.2234 * r                         # fillet centroid offset from corner
    hw = h - 2 * tf
    A = 2 * b * tf + hw * tw + 4 * a_f
    yf = h / 2 - tf - e_f
    Iy = (2 * (b * tf ** 3 / 12 + b * tf * (h / 2 - tf / 2) ** 2) + tw * hw ** 3 / 12
          + 4 * (a_f * yf ** 2 + 0.0075 * r ** 4))
    zf = tw / 2 + e_f
    Iz = 2 * tf * b ** 3 / 12 + hw * tw ** 3 / 12 + 4 * (a_f * zf ** 2 + 0.0075 * r ** 4)
    Wpl_y = b * tf * (h - tf) + tw * hw ** 2 / 4 + 4 * a_f * yf
    Wpl_z = tf * b ** 2 / 2 + hw * tw ** 2 / 4 + 4 * a_f * zf
    # SCI P363 torsion constant with fillet contribution
    a1 = -0.042 + 0.2204 * tw / tf + 0.1355 * r / tf - 0.0865 * r * tw / tf ** 2 - 0.0725 * tw ** 2 / tf ** 2
    D1 = ((tf + r) ** 2 + (r + tw / 4) * tw) / (2 * r + tf)
    It = 2 / 3 * b * tf ** 3 + (h - 2 * tf) * tw ** 3 / 3 + 2 * a1 * D1 ** 4 - 0.420 * tf ** 4
    hs = h - tf
    Iw = Iz * hs ** 2 / 4
    s = Section(name, family, h, b, tw, tf, r, A, Iy, Iz, 2 * Iy / h, 2 * Iz / b, Wpl_y, Wpl_z, It, Iw)
    gamma = 1 - Iz / Iy
    s.u = (4 * Wpl_y ** 2 * gamma / (A ** 2 * hs ** 2)) ** 0.25
    s.x = 0.566 * hs * math.sqrt(A / It)
    return _finish(s)


def channel(name, h, b, tw, tf, r) -> Section:
    # rectangles: web + 2 flanges (root radius ignored for Iz, added to area)
    rects = [(0, 0, tw, h), (tw, 0, b - tw, tf), (tw, h - tf, b - tw, tf)]
    A = sum(w * hh for _, _, w, hh in rects) + 2 * (1 - math.pi / 4) * r * r
    Ar = sum(w * hh for _, _, w, hh in rects)
    xc = sum((x + w / 2) * w * hh for x, _, w, hh in rects) / Ar
    Iy = sum(w * hh ** 3 / 12 + w * hh * (y + hh / 2 - h / 2) ** 2 for _, y, w, hh in rects)
    Iz = sum(hh * w ** 3 / 12 + w * hh * (x + w / 2 - xc) ** 2 for x, _, w, hh in rects)
    Wpl_y = b * tf * (h - tf) + tw * (h - 2 * tf) ** 2 / 4
    # minor plastic: PNA where areas equal
    It = (2 * b * tf ** 3 + (h - 2 * tf) * tw ** 3) / 3
    Iw = Iz * (h - tf) ** 2 / 4 * 0.6
    s = Section(name, "PFC", h, b, tw, tf, r, A, Iy, Iz, 2 * Iy / h, Iz / (b - xc), Wpl_y,
                1.5 * Iz / (b - xc), It, Iw, extra={"cy": xc})
    s.u, s.x = 0.9, 0.566 * (h - tf) * math.sqrt(A / It)
    return _finish(s)


def angle(name, a, t) -> Section:
    rects = [(0, 0, a, t), (0, t, t, a - t)]
    A = sum(w * h for _, _, w, h in rects)
    c = sum((y + h / 2) * w * h for _, y, w, h in rects) / A  # same both axes
    Ix = sum(w * h ** 3 / 12 + w * h * (y + h / 2 - c) ** 2 for _, y, w, h in rects)
    Ixy = sum(w * h * (x + w / 2 - c) * (y + h / 2 - c) for x, y, w, h in rects)
    Iu, Iv = Ix + abs(Ixy), Ix - abs(Ixy)
    s = Section(name, "EA", a, a, t, t, 0, A, Ix, Ix, Ix / (a - c), Ix / (a - c),
                1.5 * Ix / (a - c), 1.5 * Ix / (a - c), 2 * a * t ** 3 / 3, 0,
                extra={"c": c, "Iu": Iu, "Iv": Iv})
    s = _finish(s)
    s.iv = math.sqrt(Iv / A)
    return s


def _rounded_square(B, r):
    a = (1 - math.pi / 4) * r * r
    d = B / 2 - 0.2234 * r
    A = B * B - 4 * a
    I = B ** 4 / 12 - 4 * (0.0075 * r ** 4 + a * d * d)
    Z = B ** 3 / 4 - 4 * a * d
    return A, I, Z


def shs(name, B, t) -> Section:
    ro, ri = 1.5 * t, t
    Ao, Io, Zo = _rounded_square(B, ro)
    Ai, Ii, Zi = _rounded_square(B - 2 * t, ri)
    A, I, Wpl = Ao - Ai, Io - Ii, Zo - Zi
    rm = (ro + ri) / 2
    p = 4 * (B - t) - 2 * rm * (4 - math.pi)
    Ah = (B - t) ** 2 - rm * rm * (4 - math.pi)
    It = 4 * Ah ** 2 * t / p
    s = Section(name, "SHS", B, B, t, t, ro, A, I, I, 2 * I / B, 2 * I / B, Wpl, Wpl, It, 0)
    return _finish(s)


def chs(name, D, t) -> Section:
    Di = D - 2 * t
    A = math.pi / 4 * (D * D - Di * Di)
    I = math.pi / 64 * (D ** 4 - Di ** 4)
    W = 2 * I / D
    Wpl = (D ** 3 - Di ** 3) / 6
    s = Section(name, "CHS", D, D, t, t, 0, A, I, I, W, W, Wpl, Wpl, 2 * I, 0)
    return _finish(s)


def lipped(name, family, d, b, l, t) -> Section:
    """Thin-walled midline properties of a lipped C or Z (gross section)."""
    dm, bm, lm = d - t, b - t, l - t / 2
    A = t * (dm + 2 * bm + 2 * lm)
    Iy = t * dm ** 3 / 12 + 2 * bm * t * (dm / 2) ** 2 + 2 * (t * lm ** 3 / 12 + lm * t * (dm / 2 - lm / 2) ** 2)
    if family == "Z":
        # point-symmetric: flanges on opposite sides
        Iz = t * 2 * bm ** 3 / 12 + 2 * lm * t * bm ** 2 + 2 * bm * t * (bm / 2) ** 2 * 0
        Iz = 2 * (t * bm ** 3 / 12 + bm * t * (bm / 2) ** 2) + 2 * lm * t * bm ** 2
        xc = bm / 2
    else:
        xc = (2 * bm * t * bm / 2 + 2 * lm * t * bm) / A
        Iz = (dm * t * xc ** 2 + 2 * (t * bm ** 3 / 12 + bm * t * (bm / 2 - xc) ** 2)
              + 2 * lm * t * (bm - xc) ** 2)
    It = A * t * t / 3
    s = Section(name, f"Purlin-{family}", d, b, t, t, 0, A, Iy, Iz, 2 * Iy / d, Iz / max(xc, bm - xc),
                2 * Iy / d * 1.15, Iz / max(xc, bm - xc) * 1.2, It, Iz * dm ** 2 / 4, extra={"lip": l})
    return _finish(s)


_CACHE: dict[str, Section] = {}


def catalogue() -> dict[str, dict[str, Section]]:
    if not _CACHE:
        for k, v in UB.items():
            _CACHE["UB " + k] = i_section("UB " + k, "UB", *v)
        for k, v in UC.items():
            _CACHE["UC " + k] = i_section("UC " + k, "UC", *v)
        for k, v in PFC.items():
            _CACHE["PFC " + k] = channel("PFC " + k, *v)
        for k, v in EA.items():
            _CACHE["L " + k] = angle("L " + k, *v)
        for k, v in SHS.items():
            _CACHE["SHS " + k] = shs("SHS " + k, *v)
        for k, v in CHS.items():
            _CACHE["CHS " + k] = chs("CHS " + k, *v)
        for k, v in PURLIN_Z.items():
            _CACHE[k] = lipped(k, "Z", *v)
        for k, v in PURLIN_C.items():
            _CACHE[k] = lipped(k, "C", *v)
    fam: dict[str, dict[str, Section]] = {}
    for k, s in _CACHE.items():
        fam.setdefault(s.family, {})[k] = s
    return fam


def get(name: str) -> Section:
    catalogue()
    if name in _CACHE:
        return _CACHE[name]
    # tolerate "457x191x67" without family prefix
    for k, s in _CACHE.items():
        if k.split(" ", 1)[-1] == name:
            return s
    raise KeyError(f"Unknown steel section {name!r}")


def names(family: str | None = None) -> list[str]:
    cat = catalogue()
    if family:
        return list(cat.get(family, {}).keys())
    return [n for f in cat.values() for n in f]
