"""Place the eleven existing specimen banks and prepare the full carrier routing input."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

import klayout.db as db

from assemble import digest, stream, route_masks, on_stream_grid, STACK
from check_members import match
from layout.gds import write_gds
from layout.selection import bus_interface, route
from selection_power import bank_labels
from prepare_carrier import section, write_section, terminals
from specimen_banks import DUT_PIN, METALS, pin_labels
from specimen_supply import connect

RING = "dut_ro_bank"
DIODE = "dut_area_diode_bank"
CLEARANCE = 6000  # nm from macro boundaries to the nearest carrier stripe
GRID = 10000  # placement search grid in nm
PARENT = Path(__file__).resolve().parent / "selection-carrier/preparation.json"
BLOCKAGES = re.compile(r"^BLOCKAGES (\d+) ;\n(.*?)^END BLOCKAGES$", re.M | re.S)
KEEPOUT = re.compile(
    r"- LAYER (Metal\d)\s+RECT \( (-?\d+) (-?\d+) \) \( (-?\d+) (-?\d+) \) ;"
)


def source_points(base):
    top = base.top_cell()
    targets = {}
    for name, pin, point in bank_labels(base, top):
        if DUT_PIN.fullmatch(pin):
            targets[pin] = point
    ctrl = next(i for i in top.each_inst() if i.cell.name == "cryo_char_ctrl")
    for (layer, x, y), names in pin_labels(ctrl.cell).items():
        for pin in names:
            if re.fullmatch(r"(?:ring_enable|ro_clk)\[\d\]", pin):
                targets[pin] = ctrl.trans * db.Point(x, y)
    return targets


def ring_ports():
    codes = json.loads((route.ROOT / "design/bank/ro_bank.codes.json").read_text())
    addresses = sorted(
        a for v in codes.values() if v["status"] == "built" for a in v["addresses"]
    )
    return {
        f"{kind}_{a}": f"{port}[{i}]"
        for i, a in enumerate(addresses)
        for kind, port in (("en", "ring_enable"), ("ro_clk", "ro_clk"))
    }


def pins_to_route(masters, targets, interface=None):
    """Make the electrical connections the source masters actually expose."""
    out = defaultdict(list)
    rings = ring_ports()
    if interface is None:
        import earlier_selection

        interface = earlier_selection.interface() if earlier_selection.enabled() else bus_interface.load()
    ring_addresses = {int(pin.split("_")[-1]) for pin in rings}
    expected = {
        p
        for entry in interface["codes"].values()
        if entry.get("status") == "built"
        for pins in entry["pins"].values()
        for p in pins
    }
    found = set()
    for name, master in masters.items():
        for pin in master["pins"]:
            if pin in ("VDD", "VSS"):
                out[pin].append((name, pin))
            elif name == RING:
                if pin in rings:
                    out[rings[pin]].extend([("ctrl", rings[pin]), (name, pin)])
                elif pin == "vsub":
                    # The substrate guards stay on package ground. The local
                    # return below reaches the package only through pair 2.
                    out["VSS"].append((name, pin))
                elif pin == "vprog":
                    out["VDD"].append((name, pin))
                elif pin in ("vro", "vss"):
                    pair = 1 if pin == "vro" else 2
                    group = f"ring_{pin}"
                    out[group].append((name, pin))
                    for a in sorted(ring_addresses):
                        terminal = f"F{pair}_{a:03d}"
                        out[group].append((f"sw_bank_{a // 16:02d}", terminal))
                        found.add(terminal)
                elif pin not in ("read", "read_b"):
                    raise ValueError(f"Unknown ring port {pin}")
            else:
                m = DUT_PIN.fullmatch(pin)
                if not m or pin in found or pin not in targets or pin not in expected:
                    raise ValueError(
                        f"Unknown, absent or duplicate specimen contact {name}.{pin}"
                    )
                # These two diode anodes are physically part of the bank substrate rail.
                net = "VSS" if name == DIODE and pin in ("F1_445", "F1_450") else pin
                out[net].extend([(f"sw_bank_{int(m[1]) // 16:02d}", pin), (name, pin)])
                found.add(pin)
    fixed = {f"F{pair}_{code}" for code in range(452, 456) for pair in (1, 2)}
    missing = expected - found - fixed
    if missing or not (found | fixed) <= expected or found - set(targets):
        raise ValueError(
            f"Unexpected differences between placed specimens and selector: {sorted(missing)}"
        )
    return out, sorted(missing)


def choose_positions(base, masters, targets):
    obstacles = [
        i.bbox().enlarged(12000)
        for i in base.top_cell().each_inst()
        if i.cell.name != "sealring"
    ]
    # Device-bank contacts face the selection block to the north. All placements
    # must remain inside the existing controller-to-selection bounding rectangle.
    x0, y0, x1, y1 = 490000, 1900000, 3376800, 3419800
    # The fixed Metal1–3 routes must remain transferable without rerouting.
    wires = db.Region()
    for n in (34, 35, 36, 38, 42, 40):
        wires += db.Region(base.top_cell().shapes(base.layer(n, 0)))
    wires = wires.sized(CLEARANCE).merged()
    ring = ring_ports()
    ranked = sorted(masters, key=lambda n: (n != RING, -len(masters[n]["pins"]), n))
    placed = {}
    for name in ranked:
        m = masters[name]
        w, h = m["width_nm"], m["height_nm"]
        pairs = [
            (p["center_nm"], targets[ring.get(pin, pin)])
            for pin, p in m["pins"].items()
            if ring.get(pin, pin) in targets
        ]
        if not pairs:
            raise ValueError(f"No physical target for {name}")
        xs = [
            (sum(abs(x + pt[0] - dest.x) for pt, dest in pairs), x)
            for x in range(x0, x1 - w + 1, GRID)
        ]
        ys = [
            (sum(abs(y + pt[1] - dest.y) for pt, dest in pairs), y)
            for y in range(y0, y1 - h + 1, GRID)
        ]
        candidates = sorted((dx + dy, -y, x) for dx, x in xs for dy, y in ys)
        for cost, neg_y, x in candidates:
            y = -neg_y
            b = db.Box(x, y, x + w, y + h)
            if any(o.overlaps(b) for o in obstacles):
                continue
            if not wires.interacting(db.Region(b)).is_empty():
                continue
            placed[name] = b
            obstacles.append(b.enlarged(12000))
            break
        else:
            raise ValueError(f"No legal placement for {name}")
    return placed


STRIPE = re.compile(
    r"(Metal[45]) 10000 \+ SHAPE STRIPE \( (\d+) (\d+) \) \( (\d+) (\d+) \)"
)
VIA = re.compile(r"Metal4 0 \+ SHAPE STRIPE \( (\d+) (\d+) \) (via4_5_10000_10000_\S+)")


def cut_mesh(entry, halos):
    """Clip only ordinary core grid stripes and their Via4 arrays around hard macros."""
    lines = entry.splitlines()
    replacements = []
    removed = 0
    for line in lines[1:]:
        original = line.strip()
        body = re.sub(r"^(?:NEW|\+ ROUTED) ", "", original)
        if m := VIA.fullmatch(body):
            x, y = map(int, m.group(1, 2))
            if any(
                db.Box(x - 5000, y - 5000, x + 5000, y + 5000).overlaps(h)
                for h in halos
            ):
                removed += 1
                continue
        if m := STRIPE.fullmatch(body):
            x, y, xx, yy = map(int, m.group(2, 3, 4, 5))
            vertical = x == xx
            if not vertical and y != yy:
                raise ValueError(f"Non-Manhattan stripe {body}")
            a, b = sorted((y, yy) if vertical else (x, xx))
            pivot = x if vertical else y
            spans = [(a, b)]
            for halo in halos:
                lo, hi = (
                    (halo.left, halo.right) if vertical else (halo.bottom, halo.top)
                )
                if pivot + 5000 <= lo or pivot - 5000 >= hi:
                    continue
                lo, hi = (
                    (halo.bottom, halo.top) if vertical else (halo.left, halo.right)
                )
                spans = [
                    part
                    for i, j in spans
                    for part in ((i, min(j, lo)), (max(i, hi), j))
                    if part[1] > part[0]
                ]
            if spans != [(a, b)]:
                removed += 1
                for i, j in spans:
                    coords = (x, i, x, j) if vertical else (i, y, j, y)
                    replacements.append(
                        f"NEW {m[1]} 10000 + SHAPE STRIPE ( {coords[0]} {coords[1]} ) ( {coords[2]} {coords[3]} )"
                    )
                continue
        replacements.append(original)
    if not replacements[0].startswith("+ ROUTED"):
        replacements[0] = replacements[0].replace("NEW ", "+ ROUTED ", 1)
    return "\n      ".join([lines[0], *replacements]), removed


def blockages(definition):
    """Blocked routing area of a DEF by metal, in its half-nanometre units."""
    block = BLOCKAGES.search(definition)
    if not block:
        raise ValueError("Missing DEF section BLOCKAGES")
    rects = KEEPOUT.findall(block[2])
    if len(rects) != int(block[1]) or len(rects) != block[2].count("- LAYER"):
        raise ValueError("Unsupported DEF routing blockage")
    blocked = defaultdict(db.Region)
    for metal, *box in rects:
        blocked[metal].insert(db.Box(*map(int, box)))
    return len(rects), blocked


def specimen_keepouts(masters, positions):
    """Place each bank's dummy-metal clearance that lies beyond its LEF outline."""
    rows = []
    for name in sorted(positions):
        origin = positions[name].p1
        for metal, rects in sorted(masters[name]["exterior_keepouts_nm"].items()):
            for rect in rects:
                box = db.Box(*rect).moved(origin.x, origin.y)
                rows.append(
                    f"- LAYER {metal}\n  RECT ( {2 * box.left} {2 * box.bottom} )"
                    f" ( {2 * box.right} {2 * box.top} ) ;"
                )
    return rows


def add_keepouts(definition, rows):
    """Keep every inherited blockage and append the new ones."""
    block = BLOCKAGES.search(definition)
    if not block:
        raise ValueError("The parent routing blockages must be preserved")
    count = int(block[1]) + len(rows)
    body = block[2] + "".join(row + "\n" for row in rows)
    return definition.replace(
        block[0], f"BLOCKAGES {count} ;\n{body}END BLOCKAGES", 1
    )


def drop_keepouts(definition, rows):
    """Remove blockages this placement appended, as a rebuild without them carries it."""
    block = BLOCKAGES.search(definition)
    if not block:
        raise ValueError("The parent routing blockages must be preserved")
    body = block[2]
    for row in rows:
        if body.count(row + "\n") != 1:
            raise ValueError(f"Expected the appended blockage {row!r} exactly once")
        body = body.replace(row + "\n", "", 1)
    return definition.replace(
        block[0],
        f"BLOCKAGES {int(block[1]) - len(rows)} ;\n{body}END BLOCKAGES",
        1,
    )


def exits_placement(definition, name, views, opened, origin):
    """The placement DEF as a rebuild with this bank's `--exits` view carries it.

    `views` and `opened` are the bank's committed and exit pin records and
    `origin` its placement origin in nanometres. The rebuild appends the keepouts
    of every layer but those whose dummy the exits drop. Returns the DEF and,
    by dropped layer, the number of keepouts it does not carry."""
    keep = {
        metal: rects
        for metal, rects in views["exterior_keepouts_nm"].items()
        if metal in opened["dummy_dropped_for_exits_nm2"]
    }
    x, y = origin
    masters = {name: {"exterior_keepouts_nm": keep}}
    rows = specimen_keepouts(masters, {name: db.Box(x, y, x, y)})
    return drop_keepouts(definition, rows), {
        metal: len(rects) for metal, rects in keep.items()
    }


def build(parent, physical, views, records, lefs, tech, output, gds, report):
    if digest(parent) != json.loads(PARENT.read_text())["carrier_input_def_sha256"]:
        raise ValueError("Expected the committed selection-carrier routing input")
    text = parent.read_text()
    base = stream(physical)
    root = base.top_cell()
    if root.name != "chip_top" or root.bbox() != db.Box(0, 0, 3932000, 5122000):
        raise ValueError("Expected the full shuttle carrier")
    data = json.loads(records.read_text())
    targets = source_points(base)
    nets, missing = pins_to_route(data, targets)
    positions = choose_positions(base, data, targets)
    parts = section(text, "COMPONENTS")
    signals = section(text, "NETS")
    special = section(text, "SPECIALNETS")
    for n, b in positions.items():
        parts[n] = f"{n} {n} + FIXED ( {2 * b.left} {2 * b.bottom} ) N"
    halos = [
        db.Box(
            *(
                2 * x
                for x in (
                    b.left - CLEARANCE,
                    b.bottom - CLEARANCE,
                    b.right + CLEARANCE,
                    b.top + CLEARANCE,
                )
            )
        )
        for b in positions.values()
    ]
    cuts = {}
    for rail in ("VDD", "VSS"):
        special[rail], cuts[rail] = cut_mesh(special[rail], halos)
        special[rail] = special[rail].replace(
            " + USE ", " " + terminals(nets.pop(rail)) + " + USE ", 1
        )
    for n, pins in nets.items():
        if n in signals or n in special:
            raise ValueError(f"Existing signal needs reconciliation: {n}")
        signals[n] = f"{n} {terminals(pins)} + USE SIGNAL"
    for key, entries in (
        ("COMPONENTS", parts),
        ("SPECIALNETS", special),
        ("NETS", signals),
    ):
        text = write_section(text, key, entries)
    inherited, _ = blockages(text)
    added = specimen_keepouts(data, positions)
    text = add_keepouts(text, added)
    total, keepouts = blockages(text)
    if total != inherited + len(added):
        raise ValueError("Lost a routing blockage")
    output.write_text(text)
    load = db.LoadLayoutOptions()
    load.cell_conflict_resolution = (
        db.LoadLayoutOptions.CellConflictResolution.SkipNewCell
    )
    base.read(str(views), load)
    for n, b in positions.items():
        root.insert(
            db.CellInstArray(base.cell(n).cell_index(), db.Trans(b.left, b.bottom))
        )
    paths = [
        lefs / "tech.lef",
        *sorted(p for p in lefs.glob("*.lef") if p.name != "tech.lef"),
    ]
    metal = route_masks(output, tech, lefs=paths)
    exclude = db.Region()
    for b in positions.values():
        exclude.insert(b.enlarged(2000))
    for lname, reg in metal.items():
        n = STACK[lname]
        geometries = on_stream_grid(lname, reg)
        if not (geometries & exclude).is_empty():
            raise ValueError(
                f"Fixed carrier {lname} crosses a new specimen bank: {(geometries & exclude).bbox()}"
            )
        old = root.shapes(base.layer(n, 0))
        old.clear()
        old.insert(geometries)
    special, bias_routes, additions = connect(root, text, data, positions)
    for n, lname in METALS.items():
        for rail, box in additions[n]:
            wire = db.Region(box).transformed(db.ICplxTrans(2))
            if not (wire & keepouts[lname]).is_empty():
                raise ValueError(f"A {rail} bias route enters {lname} fill clearance")
    output.write_text(write_section(text, "SPECIALNETS", special))
    for lname, reg in route_masks(output, tech, lefs=paths).items():
        n = STACK[lname]
        existing = root.shapes(base.layer(n, 0))
        expected = db.Region(existing)
        for _, box in additions[n]:
            expected.insert(box)
        masks = on_stream_grid(lname, reg)
        if not (expected ^ masks).is_empty():
            raise ValueError(f"Bias routes differ from the DEF readback on {lname}")
        existing.clear()
        existing.insert(masks)
    write_gds(base, gds, cell=root)
    saved = stream(gds)
    src = stream(views)
    st = saved.top_cell()
    if st.bbox() != db.Box(0, 0, 3932000, 5122000):
        raise ValueError("Slot boundary changed on serialization")
    for n, b in positions.items():
        (inst,) = [i for i in st.each_inst() if i.cell.name == n]
        drawn = db.Box(*data[n]["drawn_nm"]).moved(b.left, b.bottom)
        if inst.trans != db.Trans(b.left, b.bottom) or inst.bbox() != drawn:
            raise ValueError(f"Saved placement differs for {n}")
        match(inst.cell, src.cell(n))
    actual = {i.cell.name for i in st.each_inst()}
    old = stream(physical)
    before = Counter((i.cell.name, i.trans.to_s()) for i in old.top_cell().each_inst())
    after = Counter(
        (i.cell.name, i.trans.to_s())
        for i in st.each_inst()
        if i.cell.name not in positions
    )
    if before != after:
        raise ValueError("Original carrier placements changed")
    for master in {name for name, _ in before}:
        match(saved.cell(master), old.cell(master))
    core = {
        n
        for n in actual
        if n.startswith(("sw_bank_", "mim_", "dut_")) or n == "cryo_char_ctrl"
    }
    if len(core) != 45:
        raise ValueError(f"Saved {len(core)} core macros")
    # A specimen bank occupies its placed LEF outline. Other macros occupy their masks.
    occupied = db.Region()
    for inst in st.each_inst():
        if inst.cell.name in core:
            occupied.insert(positions.get(inst.cell.name, inst.bbox()))
    occupied = occupied.merged()
    enclosure = occupied.bbox()
    result = dict(
        gds_sha256=digest(gds),
        def_sha256=digest(output),
        parent_gds_sha256=digest(physical),
        parent_def_sha256=digest(parent),
        specimen_views_sha256=digest(views),
        core_macros=len(core),
        specimen_footprint_nm2=sum(int(b.area()) for b in positions.values()),
        core_footprint_nm2=occupied.area(),
        core_enclosure_nm=[enclosure.width(), enclosure.height()],
        core_open_percent=round(100 - 100 * occupied.area() / enclosure.area(), 2),
        signal_nets=len(signals),
        added_signal_nets=len(nets),
        cut_mesh_wires_and_vias=cuts,
        inherited_dummy_keepouts=inherited,
        specimen_dummy_keepouts=len(added),
        bias_routes=bias_routes,
        unpopulated_selector_contacts=missing,
        unassigned_ring_mode_pins=["read", "read_b"],
        placements_nm={
            n: [b.left, b.bottom, b.right, b.top] for n, b in positions.items()
        },
    )
    report.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in (
        "parent_def",
        "parent_gds",
        "device_views",
        "contacts",
        "lefs",
        "tech",
        "output_def",
        "output_gds",
        "report",
    ):
        p.add_argument(n, type=Path)
    a = p.parse_args()
    build(
        a.parent_def,
        a.parent_gds,
        a.device_views,
        a.contacts,
        a.lefs,
        a.tech,
        a.output_def,
        a.output_gds,
        a.report,
    )
