"""Connect every physical selection-bank power contact to the controller's core mesh."""

import argparse
import csv
import json
from pathlib import Path
import tempfile

import klayout.db as db

from assemble import Masters, digest, stream
from layout import lef
from layout.selection import landing, route


HERE = Path(__file__).resolve().parent
DATA = HERE / "selection-power"
RAILS = ("VDD", "VSS")
LAYERS = (34, 35, 36, 38, 42, 40, 46, 41, 81)
STACK = LAYERS[2:]
VERTICAL = {"Metal2": 36, "Metal3": 42, "Metal4": 46}
WIDTH = 500
CUT = 260
# The carrier's signal routes leave the bank pins on Metal2 and cross the bank
# rows on Metal3. Each bank's own density fill on those two layers closes the
# 4 µm channels between the rows once its 2 µm clearance is reserved, so the
# powered block leaves both layers of every bank open and the die fill, run
# after routing, closes their density.
ROUTING_DUMMY = (36, 42)


def square(x, y, size):
    half = size // 2
    return db.Box(x - half, y - half, x + half, y + half)


def segment(x, y, x2, y2):
    if x != x2 and y != y2:
        raise ValueError("Expected a Manhattan supply route")
    box = db.Box(x, y, x2, y2)
    return box.enlarged(WIDTH // 2)


def connections():
    with (DATA / "connections.csv").open() as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        for key in ("pin_x_nm", "pin_y_nm", "escape_x_nm", "mesh_x_nm", "mesh_y_nm"):
            row[key] = int(row[key])
    return rows


def supply_pin(row):
    return row["bank"], row["rail"], row["pin_x_nm"], row["pin_y_nm"]


def straps(row):
    x, y, escape, mx, my = [
        row[k]
        for k in ("pin_x_nm", "pin_y_nm", "escape_x_nm", "mesh_x_nm", "mesh_y_nm")
    ]
    vertical = VERTICAL[row["vertical_layer"]]
    levels = {number: db.Region() for number in STACK}
    levels[36].insert(segment(x, y, escape, y))
    levels[vertical].insert(segment(escape, y, escape, my))
    for i, number in enumerate(STACK[1:], 1):
        at = y if i <= STACK.index(vertical) else my
        levels[number].insert(square(escape, at, CUT if i % 2 else WIDTH))
    levels[81].insert(segment(escape, my, mx, my))
    return levels


def bank_labels(layout, top):
    labels = []
    for inst in top.each_inst():
        if not inst.cell.name.startswith("sw_bank_"):
            continue
        for shape in inst.cell.shapes(layout.layer(36, 10)).each():
            if shape.is_text():
                point = inst.trans * db.Point(shape.text.x, shape.text.y)
                labels.append((inst.cell.name, shape.text.string, point))
    return labels


def export_mesh(shapes, destination):
    numbers = {"Metal4": 46, "Via4": 41, "Metal5": 81}
    regions = {(r, n): db.Region() for r in RAILS for n in numbers.values()}
    with shapes.open() as source:
        if next(source).split() != ["UNITS", "2000"]:
            raise ValueError("Unexpected core mesh database units")
        for line in source:
            rail, name, *values = line.split()
            if rail == "MACRO":
                continue
            coordinates = list(map(int, values))
            if len(coordinates) != 4 or any(value % 2 for value in coordinates):
                raise ValueError(f"Core mesh shape off the 1 nm stream grid: {line}")
            regions[rail, numbers[name]].insert(db.Box(*(v // 2 for v in coordinates)))
    mesh = db.Layout()
    mesh.dbu = 0.001
    for rail in RAILS:
        cell = mesh.create_cell("core_mesh_" + rail)
        for n in numbers.values():
            if regions[rail, n].is_empty():
                raise ValueError(f"Missing {rail} on {n}/0")
            cell.shapes(mesh.layer(n, 0)).insert(regions[rail, n].merged())
    mesh.write(str(destination), route.options())


def trim_fill(layout, top, wires):
    removed = {}
    for inst in top.each_inst():
        bank = inst.cell.name
        if not bank.startswith("sw_bank_"):
            continue
        fill = layout.cell(bank + "__density_fill")
        if fill is None:
            raise ValueError(f"Missing bank fill for {bank}")
        for number in (36, 42, 46, 81):
            shapes = fill.shapes(layout.layer(number, 4))
            before = db.Region(shapes)
            keepout = (wires[number] & db.Region(inst.bbox().enlarged(2500))).sized(
                2000
            )
            keepout.transform(inst.trans.inverted())
            affected = before.interacting(keepout)
            if affected.is_empty():
                continue
            after = (before - affected) + landing.sturdy(affected - keepout, layout.dbu)
            shapes.clear()
            shapes.insert(after)
            removed.setdefault(bank, {})[str(number)] = int(
                before.area() - after.area()
            )
    return removed


def clear_routing_dummy(layout, top):
    """Remove every bank's Metal2 and Metal3 dummy fill; return the area removed."""
    removed = {}
    for inst in top.each_inst():
        bank = inst.cell.name
        if not bank.startswith("sw_bank_"):
            continue
        fill = layout.cell(bank + "__density_fill")
        if fill is None:
            raise ValueError(f"Missing bank fill for {bank}")
        for number in ROUTING_DUMMY:
            shapes = fill.shapes(layout.layer(number, 4))
            area = int(db.Region(shapes).area())
            if not area:
                raise ValueError(f"{bank} has no dummy fill on {number}/4 to remove")
            shapes.clear()
            removed.setdefault(bank, {})[str(number)] = area
    return removed


def build(selection, controller, mesh_path, out):
    layout, ctrl, mesh = stream(selection), stream(controller), stream(mesh_path)
    top = layout.top_cell()
    if top.name != route.TOP or ctrl.top_cell().name != "cryo_char_ctrl":
        raise ValueError(
            "Expected the populated selection block and its readout controller"
        )
    rows = connections()
    pins = {
        (b, n.upper(), pt.x, pt.y)
        for b, n, pt in bank_labels(layout, top)
        if n.upper() in RAILS
    }
    if len(rows) != len(pins) or pins != set(map(supply_pin, rows)):
        raise ValueError("Supply routes differ from the physical Metal2 bank labels")
    pool = Masters(layout)
    ctrl_at = db.Trans(1600000, 1900000)
    top.insert(db.CellInstArray(pool.copy(ctrl.top_cell()).cell_index(), ctrl_at))
    wires = {n: db.Region() for n in STACK}
    for rail in RAILS:
        master = mesh.cell("core_mesh_" + rail)
        target = db.Region(master.shapes(mesh.layer(81, 0)))
        top.insert(db.CellInstArray(pool.copy(master).cell_index(), db.Trans()))
        cell = layout.create_cell("bank_supply_" + rail)
        regions = {n: db.Region() for n in STACK}
        for row in rows:
            if row["rail"] != rail:
                continue
            end = square(row["mesh_x_nm"], row["mesh_y_nm"], WIDTH)
            if not (db.Region(end) - target).is_empty():
                raise ValueError(f"{supply_pin(row)} misses its Metal5 mesh")
            for n, material in straps(row).items():
                regions[n] += material
        # A strap that reaches an existing Via4 needs only the lower landing.
        # Omit coincident cuts so the mesh owns the original via exactly once.
        existing_cuts = db.Region(master.shapes(mesh.layer(41, 0)))
        # KLayout's spatial search enumerates the same cuts in different orders
        # on Linux and macOS. Serialize them in physical coordinate order.
        remaining = regions[41].not_inside(existing_cuts)
        regions[41] = db.Region()
        for poly in sorted(remaining.each(), key=lambda p: (p.bbox().left, p.bbox().bottom)):
            regions[41].insert(poly)
        for n, material in regions.items():
            merged = material.merged()
            cell.shapes(layout.layer(n, 0)).insert(merged)
            wires[n] += merged
        top.insert(db.CellInstArray(cell.cell_index(), db.Trans()))
    removed = trim_fill(layout, top, wires)
    cleared = clear_routing_dummy(layout, top)
    top.name = "powered_selection"
    options = route.options()
    options.select_cell(top.cell_index())
    layout.write(str(out), options)
    return removed, cleared


def check_power(path, fault=None):
    layout = stream(path)
    top = layout.top_cell()
    if top.name != "powered_selection":
        raise ValueError("Expected a powered selection block")
    if fault == "open":
        row = next(
            r for r in connections() if r["bank"] == "sw_bank_03" and r["rail"] == "VDD"
        )
        shapes = layout.cell("bank_supply_VDD").shapes(layout.layer(38, 0))
        material = db.Region(shapes) - straps(row)[38]
        shapes.clear()
        shapes.insert(material)
    elif fault == "bridge":
        top.shapes(layout.layer(81, 0)).insert(
            db.Box(1200000, 4657000, 1200600, 4662800)
        )
    graph = db.LayoutToNetlist("selection_power", layout.dbu)
    metal = {
        n: db.Region(top.begin_shapes_rec(layout.layer(n, 0))).merged() for n in LAYERS
    }
    for n, layer in metal.items():
        graph.register(layer, str(n))
        graph.connect(layer)
    for below, above in zip(LAYERS, LAYERS[1:]):
        graph.connect(metal[below], metal[above])
    graph.extract_netlist()

    def component(n, point):
        net = graph.probe_net(metal[n], point)
        return net.cluster_id if net is not None else None

    ctrl = next(inst for inst in top.each_inst() if inst.cell.name == "cryo_char_ctrl")
    rail_ids = {}
    ctrl_ports = {}
    abstract = lef.parse_macro(route.ROOT / "flow/readout/cryo_char_ctrl.lef", ctrl.cell.name)["pins"]
    expected = db.Region()
    for rail in RAILS:
        for layer, kind, coords in abstract[rail]:
            if layer != "Metal5" or kind != "RECT":
                raise ValueError(f"Unexpected controller supply layer on {rail}")
            expected.insert(db.Box(*coords))
    markers = db.Region(ctrl.cell.shapes(layout.layer(81, 10)))
    if not (expected ^ markers).is_empty():
        raise ValueError("Controller Metal5 port markers differ from the LEF")
    for rail in RAILS:
        mesh = layout.cell("core_mesh_" + rail)
        seed = (
            next(
                db.Region(mesh.shapes(layout.layer(81, 0)))
                .decompose_trapezoids_to_region()
                .each()
            )
            .bbox()
            .center()
        )
        rail_ids[rail] = component(81, seed)
        ports = [db.Box(*coords).transformed(ctrl.trans).center() for _, _, coords in abstract[rail]]
        ctrl_ports[rail] = len(ports)
        if (
            not ports
            or rail_ids[rail] is None
            or any(component(81, point) != rail_ids[rail] for point in ports)
        ):
            raise ValueError(f"Controller {rail} ports do not reach the core mesh")
    found = 0
    other = 0
    missing, wrong = [], []
    for bank, pin, point in bank_labels(layout, top):
        cluster = component(36, point)
        if pin.upper() in RAILS:
            if cluster == rail_ids[pin.upper()]:
                found += 1
            else:
                missing.append([bank, pin])
        else:
            other += 1
            if cluster is None or cluster in rail_ids.values():
                wrong.append([bank, pin])
    return dict(
        controller_contacts=ctrl_ports,
        connected_supply_contacts=found,
        missing=missing,
        rails_bridged=rail_ids["VDD"] == rail_ids["VSS"],
        signal_contacts=other,
        signal_faults=wrong,
    )


def check_via_cuts(layout, top):
    counts = {}
    for name, layer in (("Via2", 38), ("Via3", 40), ("Via4", 41)):
        cuts = db.Region(top.begin_shapes_rec(layout.layer(layer, 0))).merged()
        bad_size = sum(
            p.bbox().width() != CUT or p.bbox().height() != CUT or p.area() != CUT**2
            for p in cuts.each()
        )
        bad_spacing = cuts.space_check(CUT).size()
        if bad_size or bad_spacing:
            raise ValueError(
                f"{name}: {bad_size} malformed cuts and {bad_spacing} spacing edge pairs"
            )
        counts[name] = cuts.count()
    return counts


def verify(path):
    saved = stream(path)
    top = saved.top_cell()
    for n in (36, 42, 46, 81):
        idx = saved.layer(n, 0)
        supply = db.Region()
        for rail in RAILS:
            for prefix in ("bank_supply_", "core_mesh_"):
                supply += db.Region(saved.cell(prefix + rail).shapes(idx))
        dummy = db.Region(top.begin_shapes_rec(saved.layer(n, 4)))
        hits = dummy & supply.sized(2000)
        if not hits.is_empty():
            raise ValueError(
                f"Power metal on {n}/0 is within 2 µm of dummy fill at {hits.bbox()}"
            )
    for inst in top.each_inst():
        if inst.cell.name.startswith("sw_bank_"):
            for n in ROUTING_DUMMY:
                left = db.Region(inst.cell.begin_shapes_rec(saved.layer(n, 4)))
                if not left.is_empty():
                    raise ValueError(f"{inst.cell.name} keeps dummy fill on {n}/4")
    cuts_checked = check_via_cuts(saved, top)
    positive = check_power(path)
    if (
        positive["missing"]
        or positive["signal_faults"]
        or positive["rails_bridged"]
        or positive["connected_supply_contacts"] != len(connections())
    ):
        raise ValueError(f"Bank supply extraction failed: {positive}")
    opened = check_power(path, "open")
    if opened != dict(
        positive,
        connected_supply_contacts=positive["connected_supply_contacts"] - 1,
        missing=[["sw_bank_03", "vdd"]],
    ):
        raise ValueError(f"Unexpected open-contact result: {opened}")
    bridged = check_power(path, "bridge")
    if bridged != dict(positive, rails_bridged=True):
        raise ValueError(f"Unexpected rail-bridge result: {bridged}")
    return dict(
        cuts_checked=cuts_checked,
        as_built=positive,
        opened_bank_03_vdd=opened,
        bridged_mesh=bridged,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    mesh = commands.add_parser("mesh")
    mesh.add_argument("shapes", type=Path)
    mesh.add_argument("output", type=Path)
    assemble = commands.add_parser("build")
    for key in ("selection", "controller", "mesh", "output", "report"):
        assemble.add_argument(key, type=Path)
    args = parser.parse_args()
    paths = [
        value.resolve() for value in vars(args).values() if isinstance(value, Path)
    ]
    if len(paths) != len(set(paths)):
        parser.error("each input and output must have a different path")
    if args.command == "mesh":
        export_mesh(args.shapes, args.output)
        return
    with tempfile.TemporaryDirectory(dir=args.output.parent) as temp:
        gds = Path(temp) / "powered.gds"
        trimmed, cleared = build(args.selection, args.controller, args.mesh, gds)
        report = {
            "sources": {
                k: digest(getattr(args, k)) for k in ("selection", "controller", "mesh")
            },
            "controller_lef_sha256": digest(
                route.ROOT / "flow/readout/cryo_char_ctrl.lef"
            ),
            "connections_sha256": digest(DATA / "connections.csv"),
            "gds_sha256": digest(gds),
            "trimmed_dummy_nm2": trimmed,
            "cleared_routing_dummy_nm2": cleared,
            **verify(gds),
        }
        gds.replace(args.output)
    args.report.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
