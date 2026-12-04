"""Connect measured specimen bias contacts to their own surviving carrier stripes."""

from collections import defaultdict
import re
import klayout.db as db
from prepare_carrier import section, rectangle
from selection_power import segment, square

LAYERS = (36, 38, 42, 40, 46, 41, 81)
METALS = (36, 42, 46, 81)
SWITCH_GROUNDS = {"F1_445", "F1_450"}
STRIPE = re.compile(
    r"Metal([45]) 10000 \+ SHAPE STRIPE \( (\d+) (\d+) \) \( (\d+) (\d+) \)"
)
CLEAR = 650
RADIUS = 310000


def grid_stripes(entries):
    rails = defaultdict(list)
    for rail in ("VSS", "VDD"):
        for m in STRIPE.finditer(entries[rail]):
            x, y, xx, yy = (int(z) // 2 for z in m.groups()[1:])
            layer = 46 if m[1] == "4" else 81
            if (layer == 46 and x == xx) or (layer == 81 and y == yy):
                rails[rail].append((layer, x, y, xx, yy))
    return rails


def accesses(top, records, boxes):
    by_name = {i.cell.name: i for i in top.each_inst()}
    result = []
    for name in sorted(records):
        for pin, p in records[name]["pins"].items():
            if pin not in ("VDD", "VSS", "vprog"):
                continue
            x, y = p["center_nm"]
            b = boxes[name]
            result.append(
                (
                    name,
                    pin,
                    "VDD" if pin == "vprog" else pin,
                    p["layer"],
                    x + b.left,
                    y + b.bottom,
                    b,
                )
            )
    for pin in sorted(SWITCH_GROUNDS):
        bank = f"sw_bank_{int(pin[-3:]) // 16:02d}"
        inst = by_name[bank]
        for sh in inst.cell.shapes(top.layout().layer(36, 10)).each():
            if sh.is_text() and sh.text.string == pin:
                p = inst.trans * db.Point(sh.text.x, sh.text.y)
                result.append((bank, pin, "VSS", 36, p.x, p.y, inst.bbox()))
    if len(result) != 11:
        raise ValueError(f"Expected eleven supply connections, found {len(result)}")
    return result


def taps(stripes, x, y, box):
    for layer, a, b, aa, bb in stripes:
        vertical = layer == 46
        here = y if vertical else x
        perpendicular = x if vertical else y
        fixed = a if vertical else b
        if abs(fixed - perpendicular) > RADIUS:
            continue
        lo, hi = sorted((b, bb) if vertical else (a, aa))
        lo += 3000
        hi -= 3000
        if lo > hi or here < lo - RADIUS or here > hi + RADIUS:
            continue
        edges = (box.bottom, box.top) if vertical else (box.left, box.right)
        lanes = {
            max(lo, min(hi, here + off))
            for off in (
                0,
                1500,
                -1500,
                3500,
                -3500,
                7000,
                -7000,
                12000,
                -12000,
                25000,
                -25000,
                50000,
                -50000,
            )
        }
        lanes.update(
            max(lo, min(hi, edge + off))
            for edge in edges
            for off in (-14000, -9000, -4500, -2500, 2500, 4500, 9000, 14000)
        )
        for k in lanes:
            tx, ty = (fixed, k) if vertical else (k, fixed)
            if max(abs(tx - x), abs(ty - y)) <= RADIUS:
                yield (abs(tx - x) + abs(ty - y), layer, tx, ty)


def route_one(top, rail, stripes, launch, x, y, box, additions):
    layout = top.layout()
    window = db.Box(
        x - RADIUS - 4000, y - RADIUS - 4000, x + RADIUS + 4000, y + RADIUS + 4000
    )
    roi = db.Region(window)
    drawn = {}
    dummy = {}
    for n in LAYERS:
        reg = db.Region(top.begin_shapes_rec_touching(layout.layer(n, 0), window)) & roi
        for _, b in additions[n]:
            if b.overlaps(window):
                reg.insert(b)
        drawn[n] = reg.merged()
        if n in METALS:
            dummy[n] = (
                (
                    db.Region(top.begin_shapes_rec_touching(layout.layer(n, 4), window))
                    & roi
                )
                .sized(2000)
                .merged()
            )
    start = drawn[launch].interacting(db.Region(square(x, y, 2)))
    if start.count() != 1:
        raise ValueError(f"Missing or ambiguous bias contact at {x},{y} on {launch}")
    bad = {}
    for n in LAYERS:
        reg = drawn[n] - start if n == launch else drawn[n]
        bad[n] = reg.sized(300 if n in (36, 42) else CLEAR)
        if n in METALS:
            bad[n] = (bad[n] | dummy[n]).merged()
    for cost, dest, tx, ty in sorted(set(taps(stripes, x, y, box))):
        pad = square(tx, ty, 500)
        if not (db.Region(pad) - drawn[dest]).is_empty():
            continue
        if not (db.Region(pad) & dummy[dest]).is_empty():
            continue
        for cx, cy in ((x, ty), (tx, y)):
            shapes = defaultdict(list)
            shapes[launch].extend((segment(x, y, cx, cy), segment(cx, cy, tx, ty)))
            for n in LAYERS[LAYERS.index(launch) + 1 : LAYERS.index(dest) + 1]:
                shapes[n].append(square(tx, ty, 500 if n in METALS else 260))
            if any(
                not (db.Region(b) & bad[n]).is_empty()
                for n, bs in shapes.items()
                if n != dest
                for b in bs
            ):
                continue
            return shapes, dict(
                layer=launch,
                tap_layer=dest,
                start_nm=[x, y],
                bend_nm=[cx, cy],
                tap_nm=[tx, ty],
                length_nm=cost,
            )
    raise ValueError(f"No legal {rail} access from {x},{y} on {launch}")


def connect(top, definition, records, boxes):
    special = section(definition, "SPECIALNETS")
    grids = grid_stripes(special)
    additions = defaultdict(list)
    reports = []
    for name, pin, rail, layer, x, y, box in accesses(top, records, boxes):
        shapes, details = route_one(top, rail, grids[rail], layer, x, y, box, additions)
        reports.append(dict(instance=name, pin=pin, rail=rail, **details))
        for n, bs in shapes.items():
            for b in bs:
                additions[n].append((rail, b))
                special[rail] += "\n      " + rectangle(n, b)
    return special, reports, additions
