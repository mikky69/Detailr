"""Bar marks and BS 8666 bend geometry."""
import re
from dataclasses import dataclass

# Matches e.g. 4Y16-1, 2Y16-2-250, Y8-3-175
MARK_RE = re.compile(r"^(?P<n>\d+)?(?P<grade>[YT])(?P<dia>\d{1,2})-(?P<mark>\d+)(?:-(?P<spacing>\d+))?$")
VALID_DIAS = {6, 8, 10, 12, 16, 20, 25, 32, 40}


def parse_mark(text: str) -> dict:
    m = MARK_RE.match(text.strip())
    if not m:
        raise ValueError(f"Unrecognised bar mark: {text!r}")
    d = m.groupdict()
    return {"count": int(d["n"] or 1), "grade": d["grade"], "dia": int(d["dia"]),
            "mark": int(d["mark"]), "spacing": int(d["spacing"]) if d["spacing"] else None}


def min_bend_radius(dia: int) -> float:
    """BS 8666 min mandrel: 4d for d<=16, 7d above. Inner radius = mandrel/2."""
    return (4 * dia if dia <= 16 else 7 * dia) / 2


@dataclass
class StarterBar:
    mark: str          # e.g. "4Y16-1"
    length: float      # cut length L, mm
    vertical: float    # leg up the column, mm
    foot: float        # horizontal leg into footing, mm

    @property
    def dia(self) -> int:
        return parse_mark(self.mark)["dia"]

    @property
    def inner_radius(self) -> float:
        return min_bend_radius(self.dia)

    @property
    def centre_radius(self) -> float:
        return self.inner_radius + self.dia / 2
