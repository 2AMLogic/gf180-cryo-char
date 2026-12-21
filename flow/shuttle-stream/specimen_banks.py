"""Build physical routing views of the eleven GF180 specimen-bank masters.

The oscillator mask is the `ro_bank.gds` that `RO_BANK_GDS` names, the output
of `design/ro-isolation/return-trial/bank/generate.py` on the recording
platform, or else the committed archive of that output. Either must carry the
digest `evidence.json` records beside the archive.
"""

import argparse
from collections import defaultdict
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

import klayout.db as db

from assemble import digest, stream
from check_members import match
from layout.gds import write_gds
from layout.selection import landing

ROOT = Path(__file__).resolve().parents[2]
BANKS = (
    "array-banks/array_nthin",
    "array-banks/array_pthin",
    "array-banks/array_nthick",
    "array-banks/array_pthick",
    "array-banks/array_nnative",
    "isolated-fets/isofet_bank",
    "moscap/moscap_bank",
    "diodes/area_diode_bank",
    "resistors/pres_bank",
    "meanders/meander_via_bank",
    "ro-isolation/return-trial/bank/ro_bank",
)
# The oscillator bank is the isolated-return mask recorded for issue 269. Its
# local return sits in P-wells inside deep Nwell and its substrate guards leave
# on `vsub`. The record carries the mask digest and the verified router socket.
RING = BANKS[-1]
# `generate.py` beside the mask rebuilds it as `ro_bank.gds`. Its fill record
# order follows the build host, so the digest in `evidence.json` names the
# mask, and `RO_BANK_GDS` may only supply a stream of that digest.
GENERATED = "RO_BANK_GDS"
ARCHIVE = ROOT / "design" / (RING + ".gds.gz")
EVIDENCE = ARCHIVE.with_name("evidence.json")
METALS = {34: "Metal1", 36: "Metal2", 42: "Metal3", 46: "Metal4", 81: "Metal5"}
CLEARANCE = 2000  # nm between routed metal and dummy fill
# These four contacts sit 18 µm inside the isolated mask, under its dummy metal.
LEADS = ("vprog", "vro", "vss", "vsub")
SPACE = 300  # nm from a lead to Metal2 of another net
# The router keeps a wire one minimum spacing from a blockage. A pin window
# closer than that to its layer's dummy clearance has no legal landing.
WIRE_SPACE = {34: 230, 36: 280, 42: 280, 46: 280, 81: 460}
# A wire keeps half the minimum width and one spacing from every obstruction
# the LEF publishes, and a stacked via its enclosed cut and one spacing.
HALF_WIDTH = {34: 115, 36: 140, 42: 140, 46: 140, 81: 220}
WIRE_INSET = {n: HALF_WIDTH[n] + WIRE_SPACE[n] for n in WIRE_SPACE}
VIA_INSET = 480
# The isolated-FET bank carries all 64 terminals on Metal3 inside its outline,
# and the clearance of its dummy metal closes every routing layer through the
# bank. One horizontal and one vertical routing layer open them.
EXITS = {"dut_isofet_bank": (42, 46)}
ROLE = {"d": 1, "g": 2, "s": 3, "b": 4}
PHYSICAL_LAYERS = (36, 42)
DUT_PIN = re.compile(r"[FS][1-4]_(\d{3})")


def pin_labels(cell):
    labels = defaultdict(set)
    for layer in PHYSICAL_LAYERS:
        for shape in cell.shapes(cell.layout().layer(layer, 10)).each():
            if shape.is_text():
                t = shape.text
                labels[layer, t.x, t.y].add(t.string)
    return labels


def ring_record():
    """The evidence recorded with the oscillator mask."""
    return json.loads(EVIDENCE.read_text())


def mask_path(relative):
    """Locate a bank mask. The oscillator mask is the generator's `ro_bank.gds`
    (`RO_BANK_GDS`), or else the committed archive of it, at the recorded digest."""
    if relative != RING:
        return ROOT / "design" / (relative + ".gds")
    given = os.environ.get(GENERATED, "")
    path = Path(given) if given else ARCHIVE
    data = path.read_bytes()
    found = hashlib.sha256(
        gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data
    ).hexdigest()
    expected = ring_record()["gds_sha256"]
    if found != expected:
        raise ValueError(
            f"{path} is not the recorded oscillator mask: SHA-256 {found}, "
            f"evidence.json holds {expected}. The generator orders the fill "
            "records as its build host does; supply the ro_bank.gds of a build "
            f"on the recording platform, or unset {GENERATED} to read the "
            "committed archive"
        )
    return path


def ring_contacts(labels):
    """Use the 22 router windows verified with the isolated oscillator mask."""
    windows = ring_record()["router_pin_clearance"]["windows_nm"]
    named = defaultdict(list)
    for (layer, x, y), names in labels.items():
        for label in names:
            named[label].append((layer, x, y))
    if set(named) != set(windows) or len(windows) != 22:
        raise ValueError("The oscillator mask labels differ from its router socket")
    pins = []
    for pin, rect in sorted(windows.items()):
        ((layer, x, y),) = named[pin]
        if layer != 36 or not db.Box(*rect).contains(db.Point(x, y)):
            raise ValueError(f"Oscillator label {pin} lies outside its router window")
        pins.append((pin, pin, layer, x, y, db.Box(*rect)))
    return pins


def ring_leads(cell, points, top):
    """Metal2 leads from the four buried contacts straight to the north edge."""
    layout = cell.layout()
    metal = db.Region(cell.begin_shapes_rec(layout.layer(36, 0))).merged()
    leads = {}
    for pin, _, _, _, _, window in points:
        if pin not in LEADS:
            continue
        lead = db.Box(window.left, window.top, window.right, top)
        own = metal.interacting(db.Region(window))
        reach = db.Region(lead).sized(SPACE)
        if own.count() != 1 or not ((metal - own) & reach).is_empty():
            raise ValueError(f"No clear Metal2 lead from oscillator contact {pin}")
        if any(not (db.Region(other) & reach).is_empty() for other in leads.values()):
            raise ValueError(f"Oscillator lead {pin} approaches another lead")
        leads[pin] = lead
    if set(leads) != set(LEADS):
        raise ValueError("Missing an oscillator contact that needs a lead")
    return leads


def clear_leads(cell, leads):
    """Cut the bank's own Metal2 dummy back to 2 µm from the leads."""
    layout = cell.layout()
    fill = [
        inst.cell
        for inst in cell.each_inst()
        if not inst.cell.shapes(layout.layer(36, 4)).is_empty()
    ]
    if len(fill) != 1 or not db.Region(cell.shapes(layout.layer(36, 4))).is_empty():
        raise ValueError("Expected one dummy-metal cell in the oscillator bank")
    keepout = db.Region()
    for lead in leads.values():
        keepout.insert(lead)
    removed = landing.trim(layout, fill[0], keepout.sized(CLEARANCE), ((36, 4),))
    return removed["36/4"]


def crowded_pins(cell, windows):
    """Pin windows within 2 µm plus one wire spacing of on-layer dummy, by layer."""
    layout = cell.layout()
    zones = {}
    for layer, rect in windows:
        fill = db.Region(cell.begin_shapes_rec(layout.layer(layer, 4)))
        zone = db.Region(rect).sized(CLEARANCE + WIRE_SPACE[layer])
        if not (fill & zone).is_empty():
            zones.setdefault(layer, db.Region()).insert(rect)
    return zones


def clear_pins(cell, zones):
    """Cut the bank's dummy back to 2 µm plus one wire spacing from crowded pins."""
    layout = cell.layout()
    removed = {}
    for layer, pins in sorted(zones.items()):
        fill = [
            inst
            for inst in cell.each_inst()
            if not inst.cell.shapes(layout.layer(layer, 4)).is_empty()
        ]
        if (
            len(fill) != 1
            or fill[0].size() != 1
            or fill[0].cplx_trans != db.ICplxTrans()
            or not db.Region(cell.shapes(layout.layer(layer, 4))).is_empty()
        ):
            raise ValueError(f"Expected one dummy-metal cell at the origin of {cell.name}")
        shapes = fill[0].cell.shapes(layout.layer(layer, 4))
        before = db.Region(shapes)
        keepout = pins.sized(CLEARANCE + WIRE_SPACE[layer])
        after = landing.sturdy(before - keepout, layout.dbu)
        shapes.clear()
        shapes.insert(after)
        removed[METALS[layer]] = int((before - after).area())
    return removed


def drop_dummy(cell, layers):
    """Remove the dummy metal of `layers` from inside a bank; return the area per metal."""
    layout = cell.layout()
    removed = {}
    for n in layers:
        fill = [
            inst
            for inst in cell.each_inst()
            if not inst.cell.shapes(layout.layer(n, 4)).is_empty()
        ]
        if (
            len(fill) != 1
            or fill[0].size() != 1
            or fill[0].cplx_trans != db.ICplxTrans()
            or not db.Region(cell.shapes(layout.layer(n, 4))).is_empty()
        ):
            raise ValueError(f"Expected one dummy-metal cell at the origin of {cell.name}")
        shapes = fill[0].cell.shapes(layout.layer(n, 4))
        before = db.Region(shapes)
        after = landing.sturdy(before - db.Region(cell.bbox()), layout.dbu)
        shapes.clear()
        shapes.insert(after)
        removed[METALS[n]] = int((before - after).area())
    return removed


def sealed_pins(cell, data):
    """Pins whose wire cannot leave the macro through the free space its LEF publishes.

    A wire keeps `WIRE_INSET` from every obstruction on its layer and a via
    `VIA_INSET`. The pin's own drawn metal is its net's. The wire is out once
    its centre lies one dummy clearance beyond the outline; a pin moves on its
    own layer and through legal vias."""
    layout = cell.layout()
    frame = db.Region(db.Box(0, 0, data["width_nm"], data["height_nm"]))
    far = frame.sized(CLEARANCE + max(WIRE_INSET.values()) + 2 * VIA_INSET)
    order = sorted(METALS)
    drawn, dummy, free, usable, out = {}, {}, {}, {}, {}
    for n in order:
        drawn[n] = db.Region(cell.begin_shapes_rec(layout.layer(n, 0))).merged()
        dummy[n] = fill_clearance(cell, n)
        free[n] = far - (drawn[n] | dummy[n])
        usable[n] = free[n].sized(-WIRE_INSET[n]).merged()
        out[n] = far - frame.sized(CLEARANCE + WIRE_INSET[n])

    def leaves(pieces, via, start):
        """Whether the piece of `start` in layer n connects beyond the outline."""
        n, window = start
        escaped = {
            (m, i)
            for m in order
            for i, piece in enumerate(pieces[m])
            if not (piece & out[m]).is_empty()
        }
        stack = list(escaped)
        while stack:
            m, i = stack.pop()
            piece = pieces[m][i]
            at = order.index(m)
            for other in order[max(0, at - 1) : at + 2]:
                if other == m:
                    continue
                spots = piece & via[tuple(sorted((m, other)))]
                box = spots.bbox() if not spots.is_empty() else None
                for j, target in enumerate(pieces[other]):
                    if (other, j) in escaped or box is None:
                        continue
                    if target.bbox().touches(box) and not (target & spots).is_empty():
                        escaped.add((other, j))
                        stack.append((other, j))
        box = window.bbox()
        return any(
            (n, i) in escaped
            for i, piece in enumerate(pieces[n])
            if piece.bbox().touches(box) and not (piece & window).is_empty()
        )

    def stackable(a, b):
        return (free[a] & free[b]).sized(-VIA_INSET).merged()

    pairs = list(zip(order, order[1:]))
    via = {pair: stackable(*pair) for pair in pairs}
    pieces = {m: [db.Region(q) for q in usable[m].each()] for m in order}
    sealed = []
    for pin, p in sorted(data["pins"].items()):
        n = p["layer"]
        window = db.Region(db.Box(*p["rect_nm"]))
        if "lead_nm" in p:
            window.insert(db.Box(*p["lead_nm"]))
        # The pin's own metal is routable; every other pin's window stays closed.
        (own,) = [
            db.Region(q)
            for q in drawn[n].each()
            if not (db.Region(q) & window).is_empty()
        ]
        free[n] = far - ((drawn[n] - own) | dummy[n])
        usable[n] = (free[n].sized(-WIRE_INSET[n]) | own).merged()
        mine, near = {m: pieces[m] for m in order}, dict(via)
        mine[n] = [db.Region(q) for q in usable[n].each()]
        for pair in pairs:
            if n in pair:
                near[pair] = stackable(*pair)
        if not leaves(mine, near, (n, window)):
            sealed.append(pin)
    return sealed


def contacts(path, cell, labels, ring=False):
    if ring:
        return ring_contacts(labels)
    if path.stem == "isofet_bank":
        # The two bias rails sit on the bank. Each of the sixteen child cells
        # carries its own drain, gate, source and body labels on Metal3.
        pins = []
        for (layer, x, y), names in labels.items():
            for label in names:
                if label in {"vdd", "vss"}:
                    pins.append((label.upper(), label, layer, x, y))
        for inst in cell.each_inst():
            if not re.fullmatch(r"isofet_\d{3}", inst.cell.name):
                continue
            for (layer, x, y), names in pin_labels(inst.cell).items():
                for label in names:
                    m = re.fullmatch(r"c(\d{3})_([dgsb])", label)
                    if m:
                        p = inst.trans * db.Point(x, y)
                        pins.append((f"F{ROLE[m[2]]}_{m[1]}", label, layer, p.x, p.y))
        if len(pins) != 66:
            raise ValueError(
                f"Expected 64 isolated transistor terminals and two rails, found {len(pins)}"
            )
        return pins

    pins = []
    socket = json.loads(path.with_suffix(".socket.json").read_text())
    for pin in socket["pins"]:
        layer, purpose = pin["layer"]
        x, y = (round(pin[k] * 1000) for k in ("x", "y"))
        names = labels.get((layer, x, y), set())
        if purpose != 10 or len(names) != 1:
            raise ValueError(
                f"{cell.name}.{pin['name']} lacks one physical label at {(layer, x, y)}"
            )
        name = pin["name"]
        if m := re.fullmatch(r"d(\d{3})_([01])_([FS][12])", name):
            name = f"{m[3]}_{int(m[1]) + 512 * int(m[2]):03d}"
        if name.lower() in ("vdd", "vss") and cell.name != "ro_bank":
            name = name.upper()
        pins.append((name, next(iter(names)), layer, x, y))
    return pins


def build_views(exits=False, layers=None, masks=None):
    """Serialize the eleven specimen masters into one layout. Returns the layout,
    the source stream every view was cut from, and each view's pin record.

    With `exits`, the banks named in `EXITS` give up the dummy metal of the
    layers their terminals leave on, and a view that still seals a pin is refused.
    `layers` stands in for those layers, for a measurement of another pair.
    `masks` locates each bank's mask (`mask_path` of this module by default, the
    kept masters under `CRYO_EARLIER_SELECTION=1`); a replay of a committed
    trial's record reads the masters that trial consumed."""
    if masks is None:
        import earlier_selection

        masks = earlier_selection.mask_path if earlier_selection.enabled() else mask_path
    opened_layers = (
        {bank: tuple(layers) for bank in EXITS} if layers is not None else EXITS
    )
    layout = db.Layout()
    layout.dbu = 0.001
    load = db.LoadLayoutOptions()
    load.cell_conflict_resolution = (
        db.LoadLayoutOptions.CellConflictResolution.SkipNewCell
    )
    chosen = {}
    record = {}
    for relative in BANKS:
        path = masks(relative)
        src = stream(path)
        cell = src.top_cell()
        bounds = cell.bbox()
        name = "dut_" + cell.name
        if cell.name != path.name.split(".")[0]:
            raise ValueError(f"{path} has unexpected top {cell.name}")
        # The isolated oscillator bank keeps the origin of the socket it
        # replaces, so its 21 earlier contacts stay where the carrier expects.
        origin = db.Point(0, 0) if relative == RING else bounds.p1
        frame = db.Box(origin, bounds.p2)
        if not bounds.inside(frame):
            raise ValueError(f"{path} extends below or left of its placement origin")
        # Reading the original stream retains collinear vertices on the
        # transistor guard rings. Verify every reused child after serialization.
        layout.read(str(path), load)
        points = contacts(path, cell, pin_labels(cell), relative == RING)
        leads, removed = {}, 0
        if relative == RING:
            # Apply one cut to the placed copy and to the comparison source, so
            # the readback below still compares every other mask of the bank.
            leads = ring_leads(cell, points, frame.top)
            removed = clear_leads(layout.cell(cell.name), leads)
            if not removed or clear_leads(cell, leads) != removed:
                raise ValueError("Oscillator dummy metal was not cut as expected")
            # Serialize the cut source once, as the placed copy will be.
            with tempfile.TemporaryDirectory() as scratch:
                write_gds(src, Path(scratch) / "cut.gds")
                src = stream(Path(scratch) / "cut.gds")
            cell = src.top_cell()
        wrap = layout.create_cell(name)
        shift = db.Trans(-origin.x, -origin.y)
        wrap.insert(db.CellInstArray(layout.cell(cell.name).cell_index(), shift))
        opened = {}
        if exits and name in opened_layers:
            opened = drop_dummy(layout.cell(cell.name), opened_layers[name])
            if not all(opened.values()) or drop_dummy(cell, opened_layers[name]) != opened:
                raise ValueError(
                    f"The dummy metal of {name} was not dropped as expected"
                )
            with tempfile.TemporaryDirectory() as scratch:
                write_gds(src, Path(scratch) / "cut.gds")
                src = stream(Path(scratch) / "cut.gds")
                cell = src.top_cell()
        pin_data = {}
        windows = []
        drawn = {
            n: db.Region(cell.begin_shapes_rec(src.layer(n, 0))).merged()
            for n in PHYSICAL_LAYERS
        }
        for pin, physical, layer, x, y, *window in points:
            if pin in pin_data:
                raise ValueError(f"Duplicate {name}.{pin}")
            # Each LEF window is wholly inside conductor from the original GDS.
            # Limit the area to the contact, including for pads on long rails.
            # The oscillator mask supplies its own verified router windows.
            for half in (0,) if window else (500, 400, 300, 250, 200, 150, 140):
                rect = window[0] if window else db.Box(x - half, y - half, x + half, y + half)
                if (db.Region(rect) - drawn[layer]).is_empty():
                    break
                if window:
                    raise ValueError(f"Recorded window of {name}.{pin} lacks metal")
            else:
                near = drawn[layer] & db.Region(
                    db.Box(x - 500, y - 500, x + 500, y + 500)
                )
                boxes = [
                    part.bbox()
                    for poly in near.each()
                    for part in poly.decompose_trapezoids()
                    if part.bbox().area() == part.area()
                    and part.bbox().contains(db.Point(x, y))
                    and min(part.bbox().width(), part.bbox().height()) >= 280
                ]
                if not boxes:
                    raise ValueError(f"No 0.28 µm access at {name}.{pin} on {layer}/0")
                rect = max(boxes, key=lambda b: b.area())
            windows.append((layer, rect))
            q = shift * db.Point(x, y)
            bb = shift * rect
            wrap.shapes(layout.layer(layer, 10)).insert(db.Text(pin, q.x, q.y))
            pin_data[pin] = dict(
                source_label=physical,
                layer=layer,
                center_nm=[q.x, q.y],
                rect_nm=[bb.left, bb.bottom, bb.right, bb.top],
            )
            if pin in leads:
                lead = shift * leads[pin]
                wrap.shapes(layout.layer(layer, 0)).insert(lead)
                pin_data[pin]["lead_nm"] = [lead.left, lead.bottom, lead.right, lead.top]
        # The oscillator mask's windows are the ones recorded and checked with it.
        zones = {} if relative == RING else crowded_pins(cell, windows)
        cleared = {}
        if zones:
            # As for the oscillator leads: one cut on the placed copy and on
            # the comparison source, serialized once.
            cleared = clear_pins(layout.cell(cell.name), zones)
            if not all(cleared.values()) or clear_pins(cell, zones) != cleared:
                raise ValueError(f"Dummy metal at the pins of {name} was not cut as expected")
            with tempfile.TemporaryDirectory() as scratch:
                write_gds(src, Path(scratch) / "cut.gds")
                src = stream(Path(scratch) / "cut.gds")
        chosen[name] = src
        # A supplied generator stream is the committed mask by digest; the
        # record names the mask.
        source = ARCHIVE if relative == RING else path
        record[name] = dict(
            source=source.relative_to(ROOT).as_posix(),
            source_sha256=digest(source),
            width_nm=frame.width(),
            height_nm=frame.height(),
            drawn_nm=[
                bounds.left - origin.x,
                bounds.bottom - origin.y,
                frame.width(),
                frame.height(),
            ],
            pins=pin_data,
        )
        if leads:
            record[name]["dummy_metal2_removed_nm2"] = removed
        if cleared:
            record[name]["dummy_removed_at_pins_nm2"] = cleared
        if opened:
            record[name]["dummy_dropped_for_exits_nm2"] = opened
            sealed = sealed_pins(layout.cell(name), record[name])
            if sealed:
                raise ValueError(
                    f"{name} still seals {len(sealed)} pins, among them {sealed[:4]}"
                )
    return layout, chosen, record


def check_placed(saved, name, original, data):
    """One serialized view must hold exactly its source mask, its leads and its contacts."""
    source = original.top_cell()
    c = saved.cell(name)
    insts = list(c.each_inst())
    leads = db.Region(c.shapes(saved.layer(36, 0)))
    expected = db.Region()
    for p in data["pins"].values():
        if "lead_nm" in p:
            expected.insert(db.Box(*p["lead_nm"]))
    if (
        len(insts) != 1
        or insts[0].cell.name != source.name
        or c.bbox() != db.Box(*data["drawn_nm"])
        or not (leads ^ expected).is_empty()
    ):
        raise ValueError(f"Unexpected serialized hierarchy in {name}")
    match(insts[0].cell, source)
    actual = pin_labels(c)
    for pin, p in data["pins"].items():
        if actual[p["layer"], *p["center_nm"]] != {pin}:
            raise ValueError(f"{name}.{pin} lost its serialized contact label")


def write_views(destination, directory, exits=False, layers=None, masks=None):
    layout, chosen, record = build_views(exits, layers, masks)
    write_gds(layout, destination)
    saved = stream(destination)
    for name, original in chosen.items():
        check_placed(saved, name, original, record[name])
    directory.mkdir(parents=True, exist_ok=True)
    for name, data in record.items():
        data["exterior_keepouts_nm"] = write_lef(
            saved.cell(name), data, directory / (name + ".lef")
        )
    return record


def um(n):
    return f"{n / 1000:.3f}"


def rectangle(box):
    return " ".join(um(n) for n in (box.left, box.bottom, box.right, box.top))


def fill_clearance(cell, number):
    """Dummy metal on one routing layer with the spacing a route must keep."""
    fill = db.Region(cell.begin_shapes_rec(cell.layout().layer(number, 4)))
    return fill.merged().sized(CLEARANCE)


def write_lef(cell, data, path):
    """Publish real pin windows and keep other metal and its dummy fill out of route access.

    A LEF obstruction ends at the macro outline. Return the fill clearance
    beyond it by layer, for the die-level blockages of the placed macro."""
    layers = METALS
    width, height = data["width_nm"], data["height_nm"]
    frame = db.Region(db.Box(0, 0, width, height))
    exterior = {}
    name = cell.name
    lines = [
        "VERSION 5.8 ;",
        'BUSBITCHARS "[]" ;',
        'DIVIDERCHAR "/" ;',
        f"MACRO {name}",
        "  CLASS BLOCK ;",
        "  ORIGIN 0 0 ;",
        f"  SIZE {um(width)} BY {um(height)} ;",
        "  SYMMETRY X Y ;",
    ]
    openings = {n: db.Region() for n in layers}
    for pin, p in sorted(data["pins"].items()):
        n = p["layer"]
        rects = [db.Box(*p[key]) for key in ("rect_nm", "lead_nm") if key in p]
        # The oscillator cores' vro and local vss are measured through the
        # selector. At the carrier boundary both are routed analog signals.
        use = {
            "VDD": "POWER",
            "VSS": "GROUND",
            "vprog": "POWER",
            "vsub": "GROUND",
        }.get(pin, "SIGNAL")
        direction = (
            "OUTPUT"
            if pin.startswith("ro_clk_")
            else (
                "INPUT"
                if pin.startswith("en_") or pin in ("read", "read_b")
                else "INOUT"
            )
        )
        lines.extend(
            [
                f"  PIN {pin}",
                f"    DIRECTION {direction} ;",
                f"    USE {use} ;",
                "    PORT",
                f"      LAYER {layers[n]} ;",
                *(f"      RECT {rectangle(rect)} ;" for rect in rects),
                "    END",
                f"  END {pin}",
            ]
        )
        for rect in rects:
            openings[n].insert(rect)
    lines.append("  OBS")
    l = cell.layout()
    for n, lname in layers.items():
        drawn = db.Region(cell.begin_shapes_rec(l.layer(n, 0))).merged()
        dummy = fill_clearance(cell, n)
        # A pin obstructed by on-layer dummy fill has no legal route landing.
        if not (dummy & openings[n]).is_empty():
            raise ValueError(
                f"{name} has dummy fill within 2 µm of {lname} pin windows"
            )
        # Nor has one that a wire cannot leave with its spacing to the clearance.
        if name != "dut_ro_bank" and not (
            dummy.sized(WIRE_SPACE[n]) & openings[n]
        ).is_empty():
            raise ValueError(
                f"{name} has dummy clearance within a wire spacing of {lname} pin windows"
            )
        obs = ((drawn - openings[n]) | dummy) & frame
        outside = []
        for part in (dummy - frame).decompose_trapezoids_to_region().each():
            box = part.bbox()
            if part.area() != box.area():
                raise ValueError(f"{name} has diagonal dummy clearance on {lname}")
            outside.append([box.left, box.bottom, box.right, box.top])
        if outside:
            exterior[lname] = sorted(outside)
        if obs.is_empty():
            continue
        lines.append(f"    LAYER {lname} ;")
        for poly in obs.merged().each():
            # Decompose holes without replacing a concave metal polygon by its bounding box.
            for part in poly.decompose_trapezoids():
                box = part.bbox()
                if part.area() == box.area():
                    lines.append(f"    RECT {rectangle(box)} ;")
                else:
                    coords = " ".join(f"{um(p.x)} {um(p.y)}" for p in part.each_point())
                    lines.append(f"    POLYGON {coords} ;")
    lines.extend(["  END", f"END {name}", "END LIBRARY"])
    path.write_text("\n".join(lines) + "\n")
    return exterior


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("gds", type=Path)
    p.add_argument("lef_dir", type=Path)
    p.add_argument("contacts", type=Path)
    p.add_argument("--exits", action="store_true")
    p.add_argument(
        "--exit-layers",
        type=int,
        nargs="+",
        choices=sorted(METALS),
        help="other exit layers to measure, in place of EXITS; needs --exits",
    )
    args = p.parse_args()
    if args.exit_layers is not None and not args.exits:
        p.error("--exit-layers needs --exits")
    records = write_views(args.gds, args.lef_dir, args.exits, args.exit_layers)
    args.contacts.write_text(json.dumps(records, indent=2, sort_keys=True) + "\n")
