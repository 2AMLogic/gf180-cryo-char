"""Fit the five-macro carrier's Metal2 pad straps to the compact power mesh."""

import re

from layout.pad_straps import PAD_REACH, ring_landing, via_name

POINT = re.compile(r"\( (\d+) (\d+) \)")
STRAP = "Metal2 8000 + SHAPE STRIPE "
STRIPE = re.compile(r"Metal4 10000 \+ SHAPE STRIPE \( (\d+) \d+ \) \( (\d+) \d+ \)")


def stripe_edges(mesh):
    """Project both rails' 5 µm vertical stripes onto the landing axis."""
    edges = set()
    for rail in ("VDD", "VSS"):
        stripes = STRIPE.findall(mesh[rail])
        if not stripes or any(left != right for left, right in stripes):
            raise ValueError(f"Expected vertical Metal4 mesh stripes on {rail}")
        edges.update((int(x) - 5000, int(x) + 5000) for x, _ in stripes)
    return sorted(edges)


def pad_straps(wires, rail, stripes):
    """Keep each 4 µm strap over its pad finger and enclose its ring via stack."""
    routes = []
    remaining = iter(wires)
    count = 0
    for wire in remaining:
        if not wire.startswith(STRAP):
            routes.append(wire)
            continue
        ends = [tuple(map(int, point)) for point in POINT.findall(wire)]
        via2 = next(remaining, "")
        match = POINT.search(via2)
        if not match or len(ends) != 2:
            raise ValueError(f"Missing {rail} pad strap or landing at {wire}")
        x, y = map(int, match.groups())
        if (x, y) not in ends:
            raise ValueError(f"{rail} Via2 misses strap end at {wire}")
        ends.remove((x, y))
        (px, py), = ends
        if (px == x) == (py == y):
            raise ValueError(f"Expected a straight {rail} pad strap at {wire}")
        vertical = px == x
        # Via2 stays a 2x2 array. The whole stack may slide within the existing
        # 4 µm wire, with its entire Via2 pad still covered by that wire.
        landing_x, cuts = ring_landing(x, stripes, 4000 - PAD_REACH) if vertical else (x, 4)
        dx = PAD_REACH * ((x > px) - (x < px))
        dy = PAD_REACH * ((y > py) - (y < py))
        routes.append(f"{STRAP}( {px} {py} ) ( {x + dx} {y + dy} )")
        for level in range(2, 5 if vertical else 4):
            old = via2 if level == 2 else next(remaining, "")
            prefix = f"Metal{level} 0 + SHAPE STRIPE"
            if old != f"{prefix} ( {x} {y} ) {via_name(level, 4)}":
                raise ValueError(f"Unexpected {rail} Via{level} stack at {(x, y)}")
            via = via_name(level, 4 if level == 2 else cuts)
            routes.append(f"{prefix} ( {landing_x} {y} ) {via}")
        count += 1
    if count != {"VDD": 48, "VSS": 60}[rail]:
        raise ValueError(f"Unexpected number of {rail} pad straps: {count}")
    return routes
