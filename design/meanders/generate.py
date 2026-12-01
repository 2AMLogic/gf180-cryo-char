# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.14"]
# ///
"""Generate the GF180D metal-meander and via-chain Kelvin cells and their bank.

Rows 464-481 of spec/structure-map.md decide what is built and on which
layer. A meander is one uniform-width serpentine of 40 um runs at the
layer's minimum width and space inside the 40 um transverse window. A via
chain alternates the two named metals run by run and contacts every turn
with one minimum via. Each free run end carries a Kelvin terminal: the
force lead reaches the body through a marked 2 um lead resistor, and the
independent sense contact branches from the landing pad between that lead
resistor and the body. Pins are Metal2 rectangles named after the analog
selection bus interface: F2/S2 leave the bottom end along the lower slot
edge and F1/S1 leave the top end along the upper slot edge.

The bank also carries a `klt.socket/1` descriptor and a LEF abstract. The
LEF pin rectangles are the drawn pin squares and the obstructions are the
drawn routing metal those pins do not claim, so the empty band between the
top pins and the outline stays open on Metal2 and Metal3 for the switch
bank's trunk and Via2 stubs; dummy fill (datatype 4) is not obstructed, as
in the abstracts `klt lef-abstract` writes for the sibling banks.

Every stream carries its own density fill so the die-level density rules
can be evaluated on a cell alone. Standalone cells sit in a fill margin;
the bank fills its whole outline.
"""

import argparse
import json
from pathlib import Path
import sys

import klayout.db as db

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from layout.selection import landing  # noqa: E402
MAP = ROOT / "spec" / "structure-map.md"
BANK = "meander_via_bank"
CODES = range(464, 482)
TERMINALS = ("F1", "S1", "F2", "S2")
STACK = {
    "Metal1": 34,
    "Via1": 35,
    "Metal2": 36,
    "Via2": 38,
    "Metal3": 42,
    "Via3": 40,
    "Metal4": 46,
    "Via4": 41,
    "MetalTop": 81,
}
MEANDERS = {
    "Metal2": ("resmet_m2", 36),
    "Metal3": ("resmet_m3", 42),
    "Metal4": ("resmet_m4", 46),
    "MetalTop": ("resmet_m5", 81),
}
CHAINS = {
    "via1": ("vdaisy_v1", 34, 35, 36),
    "via2": ("vdaisy_v2", 36, 38, 42),
    "via3": ("vdaisy_v3", 42, 40, 46),
    "via4": ("vdaisy_v4", 46, 41, 81),
}
# Cells whose codes are cut from the bank. Their streams are still generated
# and checked; their slots stay reserved so no other code moves.
CUT = {
    "resmet_m5": "LVS bank-level: no single pinned deck can compare a bank "
    "that mixes rm4 with tm11k. The pinned native LVS deck isolates every "
    "top-metal resistor terminal (top_metal_con is a separate region object "
    "from metal5_con and connects only to via4), so this cell cannot be "
    "placed; the curated deck matches this cell alone but cannot read the "
    "rm4 cards the placed codes need. Reinstate when a pinned deck compares "
    "tm11k together with rm4.",
    "vdaisy_v4": "LVS not matched: the pinned native LVS deck isolates every "
    "top-metal resistor terminal (top_metal_con is a separate region object "
    "from metal5_con and connects only to via4); the curated deck cannot "
    "read rm4 cards, which vdaisy_v4 needs. Reinstate when a pinned deck "
    "compares tm11k together with rm4.",
}
# Drawn minima of the 5LM, 11K GF180D stack: width and space in nm.
RULES = {34: (230, 230), 36: (280, 280), 42: (280, 280), 46: (280, 280), 81: (440, 460)}
MARKERS = {34: (110, 11), 36: (110, 12), 42: (110, 13), 46: (110, 14), 81: (110, 15)}
MODELS = {34: "rm1", 36: "rm2", 42: "rm3", 46: "rm4", 81: "tm11k"}
LADDER_UP = (36, 38, 42, 40, 46, 41, 81)
LADDER_DOWN = (36, 35, 34)
RUN = 40000
WINDOW = 40000
VIA = 260
PAD = 440
HALO = (PAD - VIA) // 2
ENC = 70
MARGIN = 40
EXT = 1000
LEAD = 2000
LEAD_METAL = 36
LEAD_WIDTH = 280
SLOT = (56000, 48600)
OFFSET = (7000, 6000)
CELL_MARGIN = 20000
LABEL = (36, 10)
BORDER = (63, 0)
# Dummy fill: poly2 squares each over a comp square, then three metal passes.
COMP, POLY = (22, 4), (30, 4)
POLY_SQUARE, POLY_GAP, COMP_SQUARE = 5000, 2000, 4400
METAL_DUMMY = {34: (34, 4), 36: (36, 4), 42: (42, 4), 46: (46, 4), 81: (81, 4)}
METAL_PASSES = ((8000, 1000), (3000, 1000), (1000, 1000))
METAL_KEEP = 2200
STACK_NAME = {v: k for k, v in STACK.items()}
# LEF layer names against the GDS layer of the drawn metal each obstructs.
LEF_LAYERS = (("Metal1", 34), ("Metal2", 36), ("Metal3", 42), ("Metal4", 46), ("Metal5", 81))


def spice_length(nm):
    return f"{nm // 1000}.{nm % 1000:03d}".rstrip("0").rstrip(".") + "u"


def microns(nm):
    return f"{nm / 1000:.3f}"


class Drawer:
    def __init__(self, layout, cell, offset=(0, 0)):
        self.layout, self.cell, self.offset = layout, cell, offset

    def box(self, layer, x1, y1, x2, y2):
        info = layer if isinstance(layer, tuple) else (layer, 0)
        dx, dy = self.offset
        self.cell.shapes(self.layout.layer(*info)).insert(
            db.Box(x1 + dx, y1 + dy, x2 + dx, y2 + dy)
        )

    def marked(self, metal, x1, y1, x2, y2):
        self.box(metal, x1, y1, x2, y2)
        self.box(MARKERS[metal], x1, y1, x2, y2)

    def label(self, name, x, y):
        dx, dy = self.offset
        self.cell.shapes(self.layout.layer(*LABEL)).insert(
            db.Text(name, db.Trans(x + dx, y + dy))
        )


def map_rows():
    rows = {}
    for line in MAP.read_text().splitlines():
        if not line.startswith("| "):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) == 7 and cells[0].isdigit() and int(cells[0]) in CODES:
            rows[int(cells[0])] = cells
    if set(rows) != set(CODES):
        raise ValueError("The structure map does not carry rows 464-481")
    return rows


def plan():
    """Map every row to a cell or to its drop reason, in selection-code order."""
    built = {}
    for code, row in sorted(map_rows().items()):
        target = row[6]
        if target.startswith("Dropped"):
            built[code] = {
                "code": code,
                "specimen": row[2],
                "status": "dropped",
                "reason": target,
            }
            continue
        kind = target.split(",", 1)[0]
        if kind in MEANDERS:
            name, layer = MEANDERS[kind]
            built[code] = {
                "code": code,
                "specimen": row[2],
                "status": "built",
                "cell": name,
                "layer": layer,
                "source": row[3],
            }
        elif kind in CHAINS:
            name, lower, cut, upper = CHAINS[kind]
            built[code] = {
                "code": code,
                "specimen": row[2],
                "status": "built",
                "cell": name,
                "layer": cut,
                "source": row[3],
                "layers": [lower, upper],
            }
        else:
            raise ValueError(f"Row {code} names an unknown target {kind!r}")
        if built[code]["cell"] in CUT:
            built[code]["status"] = "cut"
            built[code]["reason"] = CUT[built[code]["cell"]]
    return built


def serpentine(d, layer):
    width, space = RULES[layer]
    pitch = width + space
    runs = (WINDOW - width) // pitch + 1
    for k in range(runs):
        y = k * pitch
        d.marked(layer, 0, y, RUN, y + width)
    for k in range(runs - 1):
        y = k * pitch
        x = RUN - width if k % 2 == 0 else 0
        d.marked(layer, x, y, x + width, y + pitch + width)
    return runs, pitch, width


def via_chain(d, lower, cut, upper):
    width = max(RULES[lower][0], RULES[upper][0])
    space = max(RULES[lower][1], RULES[upper][1])
    # Each turn via sits in the gap between two runs. The pads reach VIA/2 +
    # ENC beyond the via centre, so same-layer pads two turns apart keep
    # `space` plus MARGIN when 1.5 * pitch >= space + width / 2 + VIA / 2 + ENC.
    reach = space + width // 2 + VIA // 2 + ENC + MARGIN
    pitch = (reach + 29) // 30 * 20
    runs = (WINDOW - width) // pitch + 1
    layers = (lower, upper)
    for k in range(runs):
        y = k * pitch
        d.marked(layers[k % 2], 0, y, RUN, y + width)
    for k in range(runs - 1):
        mid = k * pitch + width + (pitch - width) // 2
        x = RUN if k % 2 == 0 else -PAD
        d.box(layers[k % 2], x, k * pitch, x + PAD, mid + VIA // 2 + ENC)
        d.box(
            layers[1 - k % 2],
            x,
            mid - VIA // 2 - ENC,
            x + PAD,
            (k + 1) * pitch + width,
        )
        d.box(cut, x + HALO, mid - VIA // 2, x + HALO + VIA, mid + VIA // 2)
    return runs, pitch, width


def terminal(d, body, width, centre, side, edge, force, sense):
    """Draw one Kelvin terminal at a free run end; return pin boxes and vias."""
    end = RUN if side > 0 else 0
    near, far = end + side * EXT, end + side * (EXT + PAD)
    lo, hi = sorted((near, far))
    d.box(
        body, min(end, near), centre - width // 2, max(end, near), centre + width // 2
    )
    ladder = LADDER_DOWN if body == 34 else LADDER_UP[: LADDER_UP.index(body) + 1]
    for metal in ladder[0::2]:
        d.box(metal, lo, centre - PAD // 2, hi, centre + PAD // 2)
    middle = (near + far) // 2
    for via in ladder[1::2]:
        d.box(
            via,
            middle - VIA // 2,
            centre - VIA // 2,
            middle + VIA // 2,
            centre + VIA // 2,
        )
    lead_lo, lead_hi = sorted((far, far + side * LEAD))
    d.marked(
        LEAD_METAL, lead_lo, centre - LEAD_WIDTH // 2, lead_hi, centre + LEAD_WIDTH // 2
    )
    # The sense bar is flush with the pad's far edge so the force lead, pad and
    # bar merge without a notch.
    if edge == "bottom":
        outer = centre - PAD // 2
        tap = (far, -4500, far + LEAD_WIDTH, outer)
        pins = {force: (-6580, -5000, -5580, -4000), sense: (-1680, -5000, -680, -4000)}
        d.box(
            LEAD_METAL,
            -6220,
            centre - LEAD_WIDTH // 2,
            lead_hi,
            centre + LEAD_WIDTH // 2,
        )
        d.box(LEAD_METAL, -6220, -4500, -5940, centre + LEAD_WIDTH // 2)
    elif edge == "top" and side < 0:
        outer = centre + PAD // 2
        tap = (far, outer, far + LEAD_WIDTH, 41500)
        pins = {force: (-6580, 41000, -5580, 42000), sense: (-1680, 41000, -680, 42000)}
        d.box(
            LEAD_METAL,
            -6220,
            centre - LEAD_WIDTH // 2,
            lead_hi,
            centre + LEAD_WIDTH // 2,
        )
        d.box(LEAD_METAL, -6220, centre - LEAD_WIDTH // 2, -5940, 41500)
    else:
        outer = centre + PAD // 2
        tap = (far - LEAD_WIDTH, outer, far, 41500)
        pins = {
            force: (46000, 41000, 47000, 42000),
            sense: (40800, 41000, 41800, 42000),
        }
        d.box(
            LEAD_METAL,
            lead_lo,
            centre - LEAD_WIDTH // 2,
            46640,
            centre + LEAD_WIDTH // 2,
        )
        d.box(LEAD_METAL, 46360, centre - LEAD_WIDTH // 2, 46640, 41500)
    d.box(LEAD_METAL, *tap)
    dx, dy = d.offset
    for name, (x1, y1, x2, y2) in pins.items():
        d.box(LEAD_METAL, x1, y1, x2, y2)
        d.label(name, (x1 + x2) // 2, (y1 + y2) // 2)
    moved = {
        name: [x1 + dx, y1 + dy, x2 + dx, y2 + dy]
        for name, (x1, y1, x2, y2) in pins.items()
    }
    return moved, len(ladder) // 2


def build_cell(layout, name, key, kind):
    cell = layout.create_cell(name)
    d = Drawer(layout, cell, OFFSET)
    if kind == "meander":
        layer = MEANDERS[key][1]
        runs, pitch, width = serpentine(d, layer)
        bottom = top = layer
        length = RUN * runs + (runs - 1) * RULES[layer][1]
        body = [
            f"Rbody S1 S2 {MODELS[layer]} l={spice_length(length)} w={spice_length(width)}"
        ]
        space, cut = RULES[layer][1], None
    else:
        _, lower, cut, upper = CHAINS[key]
        runs, pitch, width = via_chain(d, lower, cut, upper)
        bottom = lower
        top = lower if runs % 2 else upper
        length = runs * RUN
        body = []
        for k in reversed(range(runs)):
            a = "S1" if k == runs - 1 else f"v{k}"
            b = "S2" if k == 0 else f"v{k - 1}"
            model = MODELS[lower if k % 2 == 0 else upper]
            body.append(
                f"R{k} {a} {b} {model} l={spice_length(RUN)} w={spice_length(width)}"
            )
        space = max(RULES[lower][1], RULES[upper][1])
    pins, vias = terminal(d, bottom, width, width // 2, -1, "bottom", "F2", "S2")
    top_pins, top_vias = terminal(
        d,
        top,
        width,
        (runs - 1) * pitch + width // 2,
        1 if runs % 2 else -1,
        "top",
        "F1",
        "S1",
    )
    pins.update(top_pins)
    lead = f"rm2 l={spice_length(LEAD)} w={spice_length(LEAD_WIDTH)}"
    lines = [
        f".subckt {name} {' '.join(TERMINALS)}",
        f"Rlead1 F1 S1 {lead}",
        *body,
        f"Rlead2 S2 F2 {lead}",
        ".ends",
    ]
    info = {
        "name": name,
        "kind": kind,
        "runs": runs,
        "turns": runs - 1,
        "turn_vias": runs - 1 if cut else 0,
        "terminal_vias": vias + top_vias,
        "width_nm": width,
        "space_nm": space,
        "pitch_nm": pitch,
        "run_nm": RUN,
        "window_extent_nm": (runs - 1) * pitch + width,
        "length_nm": length,
        "squares": length / width,
        "resistors": len(body) + 2,
        "models": sorted({line.split()[3] for line in body} | {"rm2"}),
        "pins": {t: {"layer": "36/0", "box_nm": pins[t]} for t in TERMINALS},
    }
    return cell, info, lines


def lattice(extent, blocker, size, keep):
    """Squares of `size` on a size + keep pitch, anchored at the free area's
    lower-left corner, kept `keep` from the blocker and inside the extent."""
    free = db.Region(extent) - blocker
    box = free.bbox()
    out = db.Region()
    if box.empty():
        return out
    step = size + keep
    y = box.bottom
    while y + size <= box.top:
        x = box.left
        while x + size <= box.right:
            out.insert(db.Box(x, y, x + size, y + size))
            x += step
        y += step
    return out.inside(free)


def density_fill(layout, top, extent):
    """Fill `extent` with dummy COMP under dummy poly2 and with three dummy
    metal passes per layer, 2.2 um from drawn metal and 1 um from each other."""
    fill = layout.create_cell("density_fill")
    comp = db.Region()
    poly = db.Region()
    y = extent.bottom
    while y + POLY_SQUARE <= extent.top:
        x = extent.left
        while x + POLY_SQUARE <= extent.right:
            poly.insert(db.Box(x, y, x + POLY_SQUARE, y + POLY_SQUARE))
            inset = (POLY_SQUARE - COMP_SQUARE) // 2
            comp.insert(
                db.Box(
                    x + inset,
                    y + inset,
                    x + POLY_SQUARE - inset,
                    y + POLY_SQUARE - inset,
                )
            )
            x += POLY_SQUARE + POLY_GAP
        y += POLY_SQUARE + POLY_GAP
    for layer, region in ((COMP, comp), (POLY, poly)):
        fill.shapes(layout.layer(*layer)).insert(region)
    densities = {"COMP": comp.area(), "Poly2": poly.area()}
    for metal, layer in METAL_DUMMY.items():
        index = layout.layer(metal, 0)
        drawn = db.Region(layout.begin_shapes(top, index)).merged()
        blocker = drawn.sized(METAL_KEEP)
        placed = db.Region()
        for size, keep in METAL_PASSES:
            squares = lattice(extent, blocker, size, keep)
            placed += squares
            blocker += squares.sized(keep)
        fill.shapes(layout.layer(*layer)).insert(placed)
        densities[STACK_NAME[metal]] = drawn.area() + placed.area()
    top.insert(db.CellInstArray(fill.cell_index(), db.Trans()))
    area = extent.area()
    return {
        "extent_nm": [extent.left, extent.bottom, extent.right, extent.top],
        "density_percent": {k: round(100 * v / area, 4) for k, v in densities.items()},
    }


def write(layout, path):
    options = db.SaveLayoutOptions()
    options.gds2_write_timestamps = False
    layout.write(str(path), options)


def generate(out, *, trim=True):
    rows = plan()
    order = [code for code, row in rows.items() if row["status"] in ("built", "cut")]
    placed = [code for code in order if rows[code]["status"] == "built"]
    keys = {
        **{v[0]: (k, "meander") for k, v in MEANDERS.items()},
        **{v[0]: (k, "chain") for k, v in CHAINS.items()},
    }
    tracks = landing.tracks()
    cells, infos, receipts = {}, {}, {}
    x1, y1 = -CELL_MARGIN, -CELL_MARGIN
    extent = (x1, y1, SLOT[0] + CELL_MARGIN, SLOT[1] + CELL_MARGIN)
    for name, (key, kind) in keys.items():
        layout = db.Layout()
        layout.dbu = 0.001
        cell, info, lines = build_cell(layout, name, key, kind)
        Drawer(layout, cell).box(BORDER, *extent)
        receipts[name] = density_fill(layout, cell, db.Box(*extent))
        fill = layout.cell("density_fill")
        fill.name = f"{name}__density_fill"
        if trim:
            landing.trim(
                layout,
                fill,
                landing.window(
                    [db.Box(*p["box_nm"]) for p in info["pins"].values()],
                    db.Box(*extent),
                    tracks,
                    layout.dbu,
                ),
            )
        write(layout, out / f"{name}.gds")
        info["fill"] = receipts[name]
        infos[name] = info
        cells[name] = lines
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell(BANK)
    slots = order.index(placed[-1]) + 1
    size = (SLOT[0] * slots, SLOT[1])
    Drawer(layout, top).box(BORDER, 0, 0, *size)
    placements = {}
    for index, code in enumerate(order[:slots]):
        row = rows[code]
        row["slot"] = index
        if row["status"] != "built":
            continue
        row["placement"] = [index * SLOT[0], 0]
        cell, info, _ = build_cell(layout, row["cell"], *keys[row["cell"]])
        top.insert(db.CellInstArray(cell.cell_index(), db.Trans(index * SLOT[0], 0)))
        placements[code] = {}
        for terminal, pin in info["pins"].items():
            a, b, c, d = pin["box_nm"]
            Drawer(layout, top).label(
                f"{terminal}_{code}", index * SLOT[0] + (a + c) // 2, (b + d) // 2
            )
            placements[code][terminal] = [
                a + index * SLOT[0],
                b,
                c + index * SLOT[0],
                d,
            ]
        row["pins"] = {t: placements[code][t] for t in TERMINALS}
    receipts[BANK] = density_fill(layout, top, db.Box(0, 0, *size))
    fill = layout.cell("density_fill")
    fill.name = f"{BANK}__density_fill"
    if trim:
        landing.trim(
            layout,
            fill,
            landing.window(
                [db.Box(*placements[code][t]) for code in placed for t in TERMINALS],
                db.Box(0, 0, *size),
                tracks,
                layout.dbu,
            ),
        )
    write(layout, out / f"{BANK}.gds")
    pins = [f"{t}_{code}" for code in placed for t in TERMINALS]
    text = [
        "* GF180D metal meanders and via chains with Kelvin terminals.",
        "* Generated by design/meanders/generate.py from spec/structure-map.md rows 464-481.",
    ]
    for lines in cells.values():
        text += ["", *lines]
    text += ["", f".subckt {BANK} {' '.join(pins)}"]
    text += [
        f"X{code} {' '.join(f'{t}_{code}' for t in TERMINALS)} {rows[code]['cell']}"
        for code in placed
    ]
    text += [".ends", ""]
    (out / f"{BANK}.spice").write_text("\n".join(text))
    (out / f"{BANK}.lef").write_text(lef(layout, top, placed, placements, size))
    (out / f"{BANK}.socket.json").write_text(
        json.dumps(socket(placed, placements, size), indent=2) + "\n"
    )
    metadata = {
        "schema_version": 1,
        "generator": "design/meanders/generate.py",
        "structure_map": "spec/structure-map.md",
        "stack": {
            "metal_level": "5LM",
            "metal_top": "11K",
            "layers": {str(v): k for k, v in STACK.items()},
        },
        "rules_nm": {str(k): {"width": v[0], "space": v[1]} for k, v in RULES.items()},
        "bank": {
            "name": BANK,
            "outline_nm": [0, 0, *size],
            "area_mm2": size[0] * size[1] / 1e12,
            "slot_nm": list(SLOT),
            "slots": slots,
            "placed_codes": placed,
            "reserved_codes": [code for code in order[:slots] if code not in placed],
            "origin": [0, 0],
            "pin_layer": "36/0",
            "pin_naming": "{bus}_{code:03d} after the analog selection bus interface of issue #90",
            "fill": receipts[BANK],
        },
        "cell_extent_nm": list(extent),
        "cells": infos,
        "codes": {str(code): rows[code] for code in sorted(rows)},
    }
    (out / "structures.json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n"
    )
    return metadata


def socket(placed, placements, size):
    """The placeable macro's contract for `klt socket-check`: one pin per
    Kelvin terminal of every placed code, named after the selection bus
    interface and placed at the centre of its Metal2 square on the label
    layer the stream carries the name on."""
    return {
        "schema": "klt.socket/1",
        "name": BANK,
        "outline": dict(
            zip(("x0", "y0", "x1", "y1"), (v / 1000 for v in (0, 0, *size)), strict=True)
        ),
        "pins": [
            {
                "name": f"{terminal}_{code}",
                "layer": list(LABEL),
                "x": (a + c) / 2000,
                "y": (b + d) / 2000,
            }
            for code in placed
            for terminal in TERMINALS
            for a, b, c, d in (placements[code][terminal],)
        ],
    }


def rect(box):
    return (
        f"RECT {microns(box.left)} {microns(box.bottom)}"
        f" {microns(box.right)} {microns(box.top)} ;"
    )


def entries(region):
    """LEF statements for a region: a RECT per rectangle, a POLYGON per other
    contour, and the rectangles a shape with holes decomposes into, since a
    LEF POLYGON is one contour."""
    for shape in region.each():
        box = shape.bbox()
        if shape.holes():
            yield from entries(db.Region(shape).decompose_trapezoids())
        elif shape.area() == box.area():
            yield rect(box)
        else:
            points = " ".join(
                microns(v) for p in shape.each_point_hull() for v in (p.x, p.y)
            )
            yield f"POLYGON {points} ;"


def obstacles(layout, top, pins):
    """LEF OBS statements per routing layer: the drawn metal the pins do not
    claim. Dummy fill (datatype 4) is not drawn metal and is left out, as in
    the abstracts `klt lef-abstract` writes for the sibling banks, so the
    empty band above the top pins stays open on Metal2 and Metal3 for the
    switch bank's trunk and Via2 stubs."""
    lines = []
    for name, gds in LEF_LAYERS:
        drawn = db.Region(layout.begin_shapes(top, layout.layer(gds, 0))).merged()
        shapes = list(entries(drawn - pins))
        if shapes:
            lines += ["    LAYER " + name + " ;", *("      " + s for s in shapes)]
    return lines


def lef(layout, top, placed, placements, size):
    lines = [
        "VERSION 5.8 ;",
        "UNITS",
        "    DATABASE MICRONS 1000 ;",
        "END UNITS",
        "",
        f"MACRO {BANK}",
        f"  FOREIGN {BANK} 0 0 ;",
        "  ORIGIN 0 0 ;",
        "  CLASS BLOCK ;",
        "  SYMMETRY X Y ;",
        f"  SIZE {microns(size[0])} BY {microns(size[1])} ;",
    ]
    pins = []
    for code in placed:
        for terminal in TERMINALS:
            x1, y1, x2, y2 = placements[code][terminal]
            pins.append(db.Box(x1, y1, x2, y2))
            lines += [
                f"  PIN {terminal}_{code}",
                "    DIRECTION INOUT ;",
                "    USE SIGNAL ;",
                "    PORT",
                "      LAYER Metal2 ;",
                f"        {rect(db.Box(x1, y1, x2, y2))}",
                "    END",
                f"  END {terminal}_{code}",
            ]
    lines += ["  OBS", *obstacles(layout, top, db.Region(pins))]
    lines += ["  END", f"END {BANK}", "END LIBRARY", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    generate(args.out)


if __name__ == "__main__":
    main()
