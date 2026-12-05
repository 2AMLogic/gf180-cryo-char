"""Move the compact carrier's static tie groups together with their supply stacks."""

import re

import klayout.db as db


# Distances in the carrier DEF's half-nanometre units. The north group moves
# 30 complete cell rows. The west group moves 134 sites to the next stripe pair.
MOVES = {
    **{f"pad{n}": (0, 235200) for n in (6, 79, 80, 155, 156, 157, 160)},
    **{f"pad{n}": (-150080, 0) for n in (454, 520, 521)},
}
POINT = re.compile(r"\( (\d+) (\d+) \)")
FOLLOW = "Metal1 1200 + SHAPE FOLLOWPIN "
STACK = ("Via1_HV", "Via2_HV", "Via3_HV")


def move_cells(components, entries):
    count = 0
    for name, (master, x, y, orientation) in components.items():
        m = re.fullmatch(r"(?:tie|tap)_(pad\d+)(?:_\w+)?", name)
        if m and m[1] in MOVES:
            dx, dy = MOVES[m[1]]
            entries[name] = (
                f"{name} {master} + FIXED ( {x + dx} {y + dy} ) {orientation}"
            )
            count += 1
    return count


def supply_wires(wires, rail, components, metal4):
    follows = [s for s in wires if s.startswith(FOLLOW)]
    stacks = {
        tuple(map(int, POINT.search(s).groups()))
        for s in wires
        if s.endswith(" Via3_HV")
    }
    if len(stacks) != 47 or len(follows) != 47:
        raise ValueError(f"Expected 47 static tie groups on {rail}")
    replace = {}
    stubs = []
    for name, (_, x, y, _) in components.items():
        if not name.startswith("tap_pad"):
            continue
        pad = name.removeprefix("tap_")
        dy_rail = y + (7840 if rail == "VDD" else 0)
        rows = []
        for wire in follows:
            (a, ay), (b, by) = [tuple(map(int, xy)) for xy in POINT.findall(wire)]
            if ay == by == dy_rail and min(a, b) <= x + 500 <= max(a, b):
                rows.append((wire, min(a, b), max(a, b)))
        if len(rows) != 1:
            raise ValueError(f"Missing unique {rail} followpin for {pad}")
        wire, left, right = rows[0]
        anchors = [xx for xx, yy in stacks if yy == dy_rail and left <= xx <= right]
        if len(anchors) != 1:
            raise ValueError(f"Missing unique {rail} via stack for {pad}")
        anchor = anchors[0]
        dx, dy = MOVES.get(pad, (0, 0))
        local = [
            wire,
            *(
                f"Metal{i} 0 + SHAPE STRIPE ( {anchor} {dy_rail} ) {via}"
                for i, via in enumerate(STACK, 1)
            ),
        ]
        for member in local:
            if member not in wires or member in replace:
                raise ValueError(
                    f"Invalid or shared {rail} static tie conductor at {pad}"
                )
            replace[member] = POINT.sub(
                lambda m: f"( {int(m[1]) + dx} {int(m[2]) + dy} )", member
            )
        xx, yy = anchor + dx, dy_rail + dy
        landing = db.Region(
            db.Box(xx // 2 - 190, yy // 2 - 190, xx // 2 + 190, yy // 2 + 190)
        )
        if not (landing - metal4).is_empty():
            raise ValueError(f"Moved {pad} misses its {rail} Metal4 stripe")
        # Same single-cut metal minimum-area repair as padframe-power/connect.py.
        stubs.extend(
            (
                f"Metal2 560 + SHAPE STRIPE ( {xx} {yy - 600} ) ( {xx} {yy + 600} )",
                f"Metal3 560 + SHAPE STRIPE ( {xx - 600} {yy} ) ( {xx + 600} {yy} )",
            )
        )
    if len(replace) != 4 * 47 or len(set(stubs)) != 2 * 47:
        raise ValueError(f"Did not account for all 47 {rail} tie supplies")
    return [replace.get(w, w) for w in wires] + stubs
