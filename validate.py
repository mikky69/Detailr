"""Flags the data issues we spotted in Prota output before export."""
from collections import defaultdict
from .bars import parse_mark, VALID_DIAS


def validate_marks(marks: list[str]) -> list[str]:
    issues, seen = [], defaultdict(set)
    for t in marks:
        try:
            p = parse_mark(t)
        except ValueError:
            issues.append(f"Cannot parse mark '{t}'")
            continue
        if p["dia"] not in VALID_DIAS:
            issues.append(f"'{t}': Y{p['dia']} is not a standard bar size")
        seen[(p["grade"], p["dia"], p["mark"])].add(p["spacing"])
    for (g, d, m), sp in seen.items():
        if len(sp) > 1:
            issues.append(f"Mark {g}{d}-{m} used with different spacings: {sorted(s for s in sp if s)}")
    return issues
