"""Remove the subminimum Metal5 grid fragments the carrier's mesh clipping left.

Its parent is the repaired carrier of `decoder_antenna.py`, GDS SHA-256
`e729bf65…` and DEF `5942c437…`, and every command refuses another.
`place_specimens.cut_mesh` clips the Metal5 power grid around the placement's
macro halos and keeps every positive-length remainder; between two neighbouring
halos 80 DEF units apart it left six stripes 0.04 × 5 µm, three on VDD and three
on VSS. MetalTop asks 0.44 µm in MT.1 and 0.5625 µm² in MT.4, and the native
deck reports one marker of each on every fragment and nothing else.

`build` finds every fragment in the DEF and in the stream and takes it out of
both only where it is electrically isolated: one rectangle at the top level on
the DEF stripe's rail, with no Via4, no other drawn or dummy Metal5 and no label
touching it through any cell. It reads the DEF masks of the parent and of the
repaired DEF, requires every layer but Metal5 unchanged and Metal5 shorter by
exactly the fragments, checks the parent's stream against its own DEF and the
saved stream against the repaired DEF on every layer, and requires the two
streams to differ in the top's Metal5 and nowhere else. `record` assembles the
committed record from the stage's directory, the native MetalTop deck on the
parent and on the repaired stream, the metal and via decks and the carrier
probe.

`clean_mesh` is the hook for the placement's next re-placement. It is not
called from `place_specimens.py` here: on the committed chain that would change
the placement's output and invalidate every parent record after it."""

from collections import Counter
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

import klayout.db as db

import carrier_repair
from assemble import STACK, digest, on_stream_grid, stream
from carrier_record import command_line
from isofet_exits import changes
from isofet_routes import deck_report
from layout.gds import write_gds
from layout.selection import landing
from prepare_carrier import section, write_section

HERE = Path(__file__).parent
DEVICE = HERE / "device-carrier"
PARENT = DEVICE / "decoder-antenna.json"
SCHEMA = "gf180-cryo-char.flow/carrier-mesh-islands/1"
OUTPUTS = ("candidate.def", "candidate.gds")
RAILS = ("VDD", "VSS")
METAL, DUMMY, VIA4, LABEL = (81, 0), (81, 4), (41, 0), (81, 10)
CHANGED = [("chip_top", "81/0")]
# A grid stripe of the DEF, in its units of 0.5 nm: its 5 µm width and its two ends.
M5_STRIPE = re.compile(r"(?:NEW|\+ ROUTED) Metal5 10000 \+ SHAPE STRIPE \( (\d+) (\d+) \) \( (\d+) (\d+) \)")
MIN_WIDTH_NM = round(1000 * landing.METALTOP_MIN_WIDTH_UM)
RULES = ("MT.1", "MT.2a", "MT.2b", "MT.4")
ISLAND_RULES = ("MT.1", "MT.4")
DECKS = [f"{kind}{n}" for kind, last in (("metal", 5), ("via", 4)) for n in range(1, last + 1)]
CATEGORIES = 52
POINT = re.compile(r"(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)")


def island_box(line):
    """The box, in stream nanometres, of a DEF Metal5 stripe under MetalTop's width, else None.

    A grid stripe is 5 µm across, so one shorter than MT.1's 0.44 µm is under that
    rule, and under 0.1125 µm under MT.4's area as well."""
    match = M5_STRIPE.fullmatch(line.strip())
    if match is None:
        return None
    x, y, xx, yy = map(int, match.groups())
    if (x == xx) == (y == yy):
        return None
    if y == yy:
        if abs(xx - x) >= 2 * MIN_WIDTH_NM:
            return None
        left, right = min(x, xx) // 2, max(x, xx) // 2
        box = (left, y // 2 - 2500, right, y // 2 + 2500)
    else:
        if abs(yy - y) >= 2 * MIN_WIDTH_NM:
            return None
        bottom, top = min(y, yy) // 2, max(y, yy) // 2
        box = (x // 2 - 2500, bottom, x // 2 + 2500, top)
    if any(value % 2 for value in (x, y, xx, yy)):
        raise ValueError("Subminimum stripe falls off the 1 nm GDS grid")
    return db.Box(*box)


def metal_fragment(top, box):
    """The one top-level Metal5 rectangle at a DEF stripe's place. Refuses any other count."""
    shapes = top.shapes(top.layout().layer(METAL))
    direct = [s for s in shapes.each_touching(box) if s.polygon is not None and
              s.polygon.is_box() and s.bbox() == box]
    if len(direct) != 1:
        raise ValueError(f"DEF fragment has no unique matching GDS rectangle at {box}")
    return direct[0]


def remove_floating(top, box, rail):
    """Take one subminimum Metal5 rectangle out of the top cell, refusing one that is not isolated.

    The rectangle must be the stream's own, at the DEF stripe's place and on its rail, and nothing
    may touch it through any cell: no Via4, no dummy or drawn Metal5 but itself, no label."""
    layout = top.layout()
    metal = layout.layer(METAL)
    fragment = metal_fragment(top, box)
    if fragment.property(1) not in (None, rail):
        raise ValueError(f"DEF and saved Metal5 assign different supply rails at {box}")
    island = db.Region(box)
    for mask in (VIA4, DUMMY):
        nearby = db.Region(top.begin_shapes_rec_touching(layout.layer(*mask), box))
        if not nearby.interacting(island).is_empty():
            raise ValueError(f"Subminimum Metal5 touches {mask} at {box}")
    if not top.begin_shapes_rec_touching(layout.layer(*LABEL), box).at_end():
        raise ValueError(f"Subminimum Metal5 carries a label at {box}")
    nearby = top.begin_shapes_rec_touching(metal, box)
    while not nearby.at_end():
        shape = nearby.shape()
        if (nearby.cell() != top or shape != fragment) and shape.polygon is not None:
            mask = db.Region(shape.polygon.transformed(nearby.trans()))
            if not mask.interacting(island).is_empty():
                raise ValueError(f"Subminimum Metal5 touches other drawn metal at {box}")
        nearby.next()
    fragment.delete()


def clean_mesh(top, definition):
    """Take every subminimum Metal5 stripe out of the DEF and of the stream's top cell.

    Returns the DEF without the stripes' lines and the rectangles taken out of the
    stream by supply rail, their boxes in stream nanometres. A rail whose first wire
    was a stripe keeps its next wire as that first one. Refuses a DEF whose
    SPECIALNETS section the writer would rewrite beyond the stripes."""
    rails = section(definition, "SPECIALNETS")
    if write_section(definition, "SPECIALNETS", rails) != definition:
        raise ValueError("The DEF's SPECIALNETS section does not survive its own rewrite")
    removed = {}
    for rail in RAILS:
        keep, needs_start = [], False
        for line in rails.get(rail, "").splitlines():
            box = island_box(line)
            if box is None:
                if needs_start and line.lstrip().startswith("NEW "):
                    line = line.replace("NEW ", "+ ROUTED ", 1)
                    needs_start = False
                keep.append(line)
            else:
                needs_start = needs_start or line.lstrip().startswith("+ ROUTED ")
                remove_floating(top, box, rail)
                removed.setdefault(rail, []).append([box.left, box.bottom, box.right, box.top])
        if rail in rails:
            rails[rail] = "\n".join(keep)
    return (write_section(definition, "SPECIALNETS", rails) if removed else definition), removed


def stream_repair(parent_def, parent_gds, lefs, tech, work):
    """Take the fragments out of the parent pair, save the stream under `work` and read it back."""
    routed = work / "candidate.def"
    layout = stream(parent_gds)
    text, removed = clean_mesh(layout.top_cell(), parent_def.read_text())
    routed.write_text(text)
    before, after = carrier_repair.read_masks(parent_def, routed, lefs, tech)
    lost = db.Region()
    for boxes in removed.values():
        for coords in boxes:
            lost += db.Box(*coords)
    lost = lost.transformed(db.ICplxTrans(2, 0, False, 0, 0))
    old_metal, new_metal = before["Metal5"].merged(), after["Metal5"].merged()
    gone, grown = old_metal - new_metal, new_metal - old_metal
    if not grown.is_empty() or not (gone ^ lost).is_empty():
        raise ValueError("The repaired DEF's Metal5 differs from its parent beyond the fragments")
    for layer in sorted(before):
        if layer != "Metal5" and not (before[layer] ^ after[layer]).is_empty():
            raise ValueError(f"The repaired DEF changed {layer}")
    parent = stream(parent_gds)
    for layer in sorted(before):
        old = on_stream_grid(layer, before[layer])
        if not (db.Region(parent.top_cell().shapes(parent.layer(STACK[layer], 0))) ^ old).is_empty():
            raise ValueError(f"Parent DEF and GDS disagree on {layer}")
    gds = work / "candidate.gds"
    write_gds(layout, gds, cell=layout.top_cell())
    saved = stream(gds)
    if changes(parent, saved) != CHANGED:
        raise ValueError(f"The saved stream differs from its parent beyond {CHANGED}")
    for layer in sorted(after):
        new = on_stream_grid(layer, after[layer])
        if not (db.Region(saved.top_cell().shapes(saved.layer(STACK[layer], 0))) ^ new).is_empty():
            raise ValueError(f"Repaired DEF and saved GDS disagree on {layer}")
    return {
        "parent_def_sha256": digest(parent_def), "parent_gds_sha256": digest(parent_gds),
        "def_sha256": digest(routed), "gds_sha256": digest(gds),
        "def_units": "0.5 nm", "removed_boxes_nm": removed,
        "removed_area_nm2": {rail: sum(db.Box(*box).area() for box in boxes) for rail, boxes in removed.items()},
    }


def build(parent_def, parent_gds, lefs, tech, out, record=PARENT):
    return carrier_repair.build(parent_def, parent_gds, lefs, tech, out, stream_repair, OUTPUTS, record)


def metaltop(report, gds):
    """The native MetalTop deck on one stream: its rules and every marker with the box it lies on.

    A marker's value is a polygon or an edge pair in micrometres; the record keeps the
    box around its points in stream nanometres. The deck prints an item's values in
    no fixed order from one run to the next, so the items are sorted."""
    rdb = ET.parse(report)
    rules = [category.findtext("name") for category in rdb.findall("categories/category")]
    if sorted(rules) != sorted(RULES):
        raise ValueError(f"Expected the MetalTop deck's rules {sorted(RULES)}, read {sorted(rules)}")
    items = []
    for item in rdb.findall("items/item"):
        points = [tuple(round(1000 * float(value)) for value in point)
                  for value in item.findall("values/value") for point in POINT.findall(value.text or "")]
        if not points:
            raise ValueError(f"A MetalTop marker of {item.findtext('category')} lies nowhere")
        xs, ys = zip(*points)
        items.append({"rule": item.findtext("category").strip("'"),
                      "box_nm": [min(xs), min(ys), max(xs), max(ys)]})
    items.sort(key=lambda item: (item["rule"], item["box_nm"]))
    return {"gds_sha256": digest(gds), "categories": len(rules),
            "markers": dict(sorted(Counter(item["rule"] for item in items).items())), "items": items}


def attributed(found, removed):
    """Require every MT.1 and MT.4 marker of the parent's deck to lie on a fragment the stage
    removed, and every fragment to carry one marker of each."""
    islands = [box for boxes in removed.values() for box in boxes]
    on = set()
    for item in found["items"]:
        if item["rule"] in ISLAND_RULES:
            left, bottom, right, top = item["box_nm"]
            under = [n for n, (l, b, r, t) in enumerate(islands)
                     if l <= left and b <= bottom and right <= r and top <= t]
            if not under:
                raise ValueError(f"The parent's {item['rule']} marker at {item['box_nm']} lies on no removed fragment")
            on.add((under[0], item["rule"]))
    if any((n, rule) not in on for n in range(len(islands)) for rule in ISLAND_RULES):
        raise ValueError("A removed fragment carries no MT.1 or MT.4 marker on the parent")


def kept_interfaces(path, gds):
    """The carrier probe of the repaired stream, refusing one that changed any count of its parent's."""
    probe = json.loads(Path(path).read_text())
    if probe["gds_sha256"] != gds:
        raise ValueError("The probe describes another stream")
    parent = json.loads(PARENT.read_text())["physical_interfaces"]
    for key in sorted(set(probe) | set(parent)):
        if key != "gds_sha256" and probe.get(key) != parent.get(key):
            raise ValueError(f"The probe's {key} differs from the parent carrier's")
    return probe


def record(out, parent_gds, interfaces, decks, parent_decks, metal, klayout, pdk):
    """Assemble the committed record from the stage's directory and the checks on its stream.

    `decks` is the native MetalTop deck on the repaired stream and `parent_decks` the same
    deck on the parent stream; `metal` is the metal and via decks on the repaired stream
    and `interfaces` its carrier probe."""
    built = json.loads((out / "build.json").read_text())
    gds, definition = out / "candidate.gds", out / "candidate.def"
    if digest(gds) != built["gds_sha256"] or digest(definition) != built["def_sha256"]:
        raise ValueError("The stage directory does not hold the streams of its build record")
    probe = kept_interfaces(interfaces, built["gds_sha256"])
    routes = deck_report(metal, gds)
    if routes["categories"] != CATEGORIES or routes["markers"]:
        raise ValueError(f"The native metal and via decks report {routes['markers']} on the repaired carrier")
    now, before = metaltop(decks, gds), metaltop(parent_decks, parent_gds)
    if before["gds_sha256"] != built["parent_gds_sha256"]:
        raise ValueError("The parent's MetalTop report was not read on the decoder-antenna carrier")
    attributed(before, built["removed_boxes_nm"])
    if (any(item["rule"] in ISLAND_RULES for item in now["items"])
            or any(item not in before["items"] for item in now["items"])):
        raise ValueError(f"The native MetalTop deck reports {now['markers']} on the repaired carrier")
    return {
        "schema": SCHEMA,
        **built,
        "native_drc": {
            "version": klayout,
            "pdk": pdk,
            "variant": "D",
            "mode": "deep",
            "decks": ["metaltop", *DECKS],
            "metaltop": {"parent": before, "repaired": now},
            "metal_and_via": routes,
        },
        "physical_interfaces": probe,
    }


if __name__ == "__main__":
    command_line(build, record, ("out", "parent_gds", "interfaces", "decks", "parent_decks", "metal"), __doc__)
