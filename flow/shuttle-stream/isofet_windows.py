"""Open windows in the isolated-FET bank's Metal4 dummy and finish the repair of its gates.

Its parent is the jumpered carrier of `isofet_antenna.py`, GDS SHA-256 `6bd431aa…`
and DEF `a96a12f6…`, and every command refuses another. That stage left four gate
nets above the antenna limit because no jumper could lie inside the bank: the
exits kept the bank's Metal4 dummy, and dummy metal keeps 2 µm from drawn metal.
Each of the four carries tens of micrometres of Metal3 on its gate before its
route leaves the bank, where its oxide admits a few. This stage draws each
jumper on the first horizontal Metal3 wire of its route inside the bank, and
cuts a window in the dummy around it, 2 µm beyond the bridge.

`F2_403` needs a second repair. Its route runs 788 µm on Metal5 south of the
bank, and at the top metal the rule counts the whole net: the run hangs on the
selector's 2 µm² of diffusion at 455.93, where the limit is 400. The stage
carries 251 µm of that run on Metal4, in four drops between the supply stripes
that cross the channel under it every 75 µm, so 1,082 µm of perimeter remain
where 1,578 did.

`build` refuses another parent, repairs the DEF, cuts the windows and puts the
repaired route's masks into the parent stream. `record` assembles the committed
record from the stage's directory, the native metal, via, antenna and dummy
metal decks, the ratio survey of the bank on both streams and the carrier probe."""

import argparse
import json
from pathlib import Path
import re

import klayout.db as db

import carrier_repair
from assemble import STACK, digest, route_masks, stream
from isofet_antenna import jumper, survey, with_nets
from isofet_exits import changes
from isofet_routes import deck_report
from layout.carrier import lef_files_in
from layout.selection import landing
from prepare_carrier import section, write_section
from specimen_banks import CLEARANCE

HERE = Path(__file__).parent
DEVICE = HERE / "device-carrier"
PARENT = DEVICE / "isofet-antenna.json"
SCHEMA = "gf180-cryo-char.flow/carrier-isofet-windows/1"
OUTPUTS = ("candidate.def", "candidate.gds")
BANK = "dut_isofet_bank"
SOURCE = "isofet_bank"
FILL = SOURCE + "__density_fill"
DUMMY = 46
# The jumpers, in DEF units of 0.5 nm: the net, and on its horizontal Metal3 wire
# the cut from the first to the second x at y. Each lies inside the bank, within
# 5 µm of the gate's terminal, and the bank's Metal4 dummy covers it.
JUMPERS = {
    "F2_403": (2883000, 6686400, 2885000),
    "F2_404": (2929000, 6688640, 2931000),
    "F2_407": (2879000, 6704320, 2881000),
    "F2_411": (2891000, 6765920, 2893000),
}
# What every jumper removes from and adds to a layer, in nm² of mask: the
# 0.62 µm of 0.28 µm wire between the two via landings, two 0.26 µm cuts and
# their 1.28 × 0.38 µm landing on Metal4.
JUMPER = {"Metal3": (0, 173600), "Via3": (135200, 0), "Metal4": (486400, 0)}
# The Metal5 run of `F2_403` south of the bank, in DEF units: its net, west end,
# y and east end. A VDD and a VSS stripe cross the channel under it on Metal4
# every 75 µm, and the metal is free between them. `DROPS` names, in four free
# stretches, the x of the two Via4 the run drops to Metal4 between, 0.5 µm clear
# of the stripes.
RUN = ("F2_403", 1179360, 6604200, 2755200)
DROPS = [(1680720, 1806360), (1830720, 1956360), (1980720, 2106360), (2130720, 2256360)]
# The default widths the tech LEF gives Metal4 and Metal5 and `Via4_VH`: a
# 0.26 µm cut on a 0.28 × 0.38 µm landing on either metal.
WIDTH = {"Metal4": 280, "Metal5": 440}
CUT = 260
LANDING = {"Metal4": (280, 380), "Metal5": (380, 280)}
SPACE = 280
DECKS = [f"{kind}{n}" for kind, last in (("metal", 5), ("via", 4)) for n in range(1, last + 1)]
CATEGORIES = 52
ANTENNA = 24
DUMMY_DECKS = [f"dummy_metal{n}" for n in range(1, 6)]
DUMMY_CATEGORIES = 15
FIXED = 492
BANK_BOX = (1370.0, 3310.0, 1491.8, 3400.89)
# The top cell's route masks the stream takes from the repaired DEF, as GDS layers.
MASKS = {f"{STACK[layer]}/0" for layer in ("Via3", "Metal3", "Via4", "Metal4", "Metal5")}


def bridge(wire):
    """The Metal4 rectangle of one jumper, in nanometres of the stream."""
    x1, y, x2 = wire
    return db.Box(x1 // 2 - 280, y // 2 - 380, x2 // 2 + 280, y // 2 + 380)


def window(wire):
    """The only part of the die a jumper may change, in nanometres."""
    return bridge(wire).enlarged(200, 200)


def keepout(wire):
    """The window a jumper cuts in the bank's dummy Metal4: its bridge and 2 µm around it."""
    return db.Region(bridge(wire)).sized(CLEARANCE)


def box_um(box, dbu):
    return [round(side * dbu, 3) for side in (box.left, box.bottom, box.right, box.top)]


def corridor():
    """The only part of the die the drops may change, in nanometres."""
    _, west, y, east = RUN
    return db.Box(west // 2 - 500, y // 2 - 500, east // 2 + 500, y // 2 + 500)


def drop_lines(run=None, drops=None):
    """The DEF lines that replace the run: Metal5 between the drops and Metal4 within each."""
    run = RUN if run is None else run
    drops = DROPS if drops is None else drops
    _, west, y, east = run
    lines, x = [], west
    for low, high in drops:
        if not x < low < high < east:
            raise ValueError("A drop overlaps another or leaves the run")
        lines += [f"NEW Metal5 ( {x} {y} ) ( {low} * )",
                  f"NEW Metal4 ( {low} {y} ) Via4_VH",
                  f"NEW Metal4 ( {low} {y} ) ( {high} * )",
                  f"NEW Metal4 ( {high} {y} ) Via4_VH"]
        x = high
    lines.append(f"NEW Metal5 ( {x} {y} ) ( {east} * )")
    return lines


def detoured(entry, run=None, drops=None):
    """The net's DEF entry with a stretch of its Metal5 run carried on Metal4.

    The run keeps both of its ends and drops to Metal4 between each pair of Via4
    the table names, as the router itself carries a Metal5 run over a Metal4 stretch."""
    run = RUN if run is None else run
    drops = DROPS if drops is None else drops
    net, west, y, east = run
    line = re.compile(rf"^(\s+)NEW Metal5 \( {west} {y} \) \( {east} \* \)$", re.M)
    found = list(line.finditer(entry))
    if len(found) != 1:
        raise ValueError(f"Missing the Metal5 run of {net} at y = {y / 2000} µm")
    for low, high in drops:
        for x in (low, high):
            if f"Metal4 ( {x} {y} ) Via4_VH" in entry:
                raise ValueError(f"The run of {net} already drops to Metal4 at x = {x / 2000} µm")
    space = found[0].group(1)
    body = ("\n" + space).join(drop_lines(run, drops))
    return entry[:found[0].start()] + space + body + entry[found[0].end():]


def repaired(definition):
    """The carrier DEF with every jumper of the table drawn and the run dropped."""
    nets = section(definition, "NETS")
    for net, wire in JUMPERS.items():
        if net not in nets or "+ FIXED " not in nets[net]:
            raise ValueError(f"No fixed route on {net}")
        nets[net] = jumper(nets[net], wire)
    net = RUN[0]
    if net not in nets or "+ FIXED " not in nets[net]:
        raise ValueError(f"No fixed route on {net}")
    nets[net] = detoured(nets[net])
    return write_section(definition, "NETS", nets)


def drop_change(drops=None):
    """What the drops add to and remove from each layer, in nm² of mask.

    A wire ends half its width beyond its last point, as the DEF draws it. Each
    landing stands 0.05 µm proud of its Metal4 wire on either side, and lies
    within the end of the Metal5 wire it cuts."""
    drops = DROPS if drops is None else drops
    length = sum((high - low) // 2 for low, high in drops)
    return {
        "Metal4": (sum((high - low) // 2 + WIDTH["Metal4"] for low, high in drops) * WIDTH["Metal4"]
                   + 2 * len(drops) * LANDING["Metal4"][0] * (LANDING["Metal4"][1] - WIDTH["Metal4"]), 0),
        "Via4": (2 * len(drops) * CUT**2, 0),
        "Metal5": (0, (length - len(drops) * WIDTH["Metal5"]) * WIDTH["Metal5"]),
    }


def changed(layer, old, new):
    """Mask area the repair adds to and removes from one layer. Refuses any other change.

    Nothing the repair draws on a via layer or on Metal4 may come within one wire
    spacing of the metal that was there, the supply straps included."""
    gain, loss = new - old, old - new
    area = gain.area(), loss.area()
    expected = tuple(a + b for a, b in zip(
        (n * len(JUMPERS) for n in JUMPER.get(layer, (0, 0))), drop_change().get(layer, (0, 0))))
    if area != expected:
        raise ValueError(f"Unexpected change of {layer}: +{area[0]} -{area[1]} nm²")
    inside = db.Region(corridor())
    for wire in JUMPERS.values():
        inside += db.Region(window(wire))
    if not ((gain + loss) - inside).is_empty():
        raise ValueError(f"The repair changed {layer} away from the jumpers and the drops")
    if layer in {"Via3", "Via4", "Metal4"} and not (gain.sized(SPACE, SPACE) & old).is_empty():
        raise ValueError(f"The repair drew {layer} within one wire spacing of the metal that was there")
    return area


def rewritten(layer):
    """Whether the saved stream takes `layer` from the repaired DEF."""
    return layer in {*JUMPER, *drop_change()}


def install(layout, before, after, gds):
    """Replace the parent's route masks on the changed layers, save the stream and read it back."""
    return carrier_repair.install(layout, before, after, gds, changed, rewritten)


def origin(inst):
    """The translation of one plain placement, refusing an array or a turned instance."""
    if inst.is_regular_array() or inst.size() != 1 or inst.trans.rot != 0 or inst.trans.is_mirror():
        raise ValueError(f"Unexpected placement of {inst.cell.name}")
    return inst.trans.disp


def fill_shapes(layout):
    """The bank's dummy Metal4 under the carrier, with the translation from its cell to the stream."""
    (bank,) = [i for i in layout.top_cell().each_inst() if i.cell.name == BANK]
    (source,) = [i for i in bank.cell.each_inst() if i.cell.name == SOURCE]
    fills = {i.cell for i in source.cell.each_inst() if not i.cell.shapes(layout.layer(DUMMY, 4)).is_empty()}
    if len(fills) != 1 or not db.Region(source.cell.shapes(layout.layer(DUMMY, 4))).is_empty():
        raise ValueError(f"The dummy Metal4 of {SOURCE} does not lie in one cell of its own")
    (fill,) = fills
    if fill.parent_cells() != 1:
        raise ValueError(f"{fill.name} is not placed once")
    return fill.shapes(layout.layer(DUMMY, 4)), db.Trans(origin(bank) + origin(source) + origin(
        next(i for i in source.cell.each_inst() if i.cell == fill)))


def cut_windows(layout):
    """Cut the bank's dummy Metal4 back to 2 µm from every bridge.

    Returns the dummy before and after the cut, in its cell's coordinates, and
    the translation from that cell to the stream."""
    shapes, to_fill = fill_shapes(layout)
    before = db.Region(shapes)
    cut = db.Region()
    for wire in JUMPERS.values():
        cut += keepout(wire).transformed(to_fill.inverted())
    after = landing.sturdy(before - cut, layout.dbu)
    for wire in JUMPERS.values():
        if not (after.sized(CLEARANCE) & db.Region(bridge(wire).transformed(to_fill.inverted()))).is_empty():
            raise ValueError(f"Dummy Metal4 remains within {CLEARANCE / 1000} µm of the bridge at "
                             f"{wire[0] / 2000} µm")
    if not ((before - after) - cut).is_empty():
        raise ValueError("The windows removed dummy beyond their keepouts")
    shapes.clear()
    shapes.insert(after)
    return before, after, to_fill


def stream_repair(parent_def, parent_gds, lefs, tech, out):
    routed = out / "candidate.def"
    routed.write_text(repaired(parent_def.read_text()))
    # Read the parent stream before the DEF masks. Read after them, the merged
    # metal comes out in another order and the stream has another digest.
    layout = stream(parent_gds)
    before_fill, after_fill, _ = cut_windows(layout)
    libs = lef_files_in(lefs.resolve())
    before = route_masks(parent_def, tech.resolve(), lefs=libs)
    after = route_masks(routed, tech.resolve(), lefs=libs)
    gds = out / "candidate.gds"
    added, removed = carrier_repair.install(layout, before, after, gds, changed, rewritten)
    # The saved stream differs from its parent in the rewritten route masks of the
    # top and in the bank's dummy Metal4, and in nothing else among its cells.
    expected = sorted({(FILL, f"{DUMMY}/4"), *((layout.top_cell().name, layer) for layer in MASKS)})
    if changes(stream(parent_gds), stream(gds)) != expected:
        raise ValueError(f"The saved stream differs from its parent beyond {expected}")
    return {
        "parent_def_sha256": digest(parent_def), "parent_gds_sha256": digest(parent_gds),
        "def_sha256": digest(routed), "gds_sha256": digest(gds),
        "jumpers": {net: list(wire) for net, wire in JUMPERS.items()},
        "def_units": "0.5 nm", "jumped_nets": sorted(JUMPERS),
        "drops": {"net": RUN[0], "run_um": [v / 2000 for v in RUN[1:4]],
                  "via4_um": [[v / 2000 for v in drop] for drop in DROPS]},
        "windows_um": {net: box_um(keepout(wire).bbox(), layout.dbu) for net, wire in JUMPERS.items()},
        "dummy_removed_nm2": {f"{DUMMY}/4": int((before_fill - after_fill).area())},
        "added_mask_area_nm2": added, "removed_mask_area_nm2": removed,
    }


def build(parent_def, parent_gds, lefs, tech, out, record=PARENT):
    return carrier_repair.build(parent_def, parent_gds, lefs, tech, out, stream_repair, OUTPUTS, record)


def dummy_report(decks, gds):
    """One dummy metal deck's categories and markers."""
    found = deck_report(decks, gds, "DM")
    return {key: found[key] for key in ("gds_sha256", "categories", "markers")}


def record(out, interfaces, decks, antenna, attributed, parent_gds, parent_antenna, dummy, parent_dummy,
           ratios, ratios_parent, klayout, pdk):
    """Assemble the committed record from the stage's directory and the checks on its stream.

    `parent_antenna` is the antenna deck on the parent stream, `attributed` the
    reader's reading of the deck on the repaired stream, `dummy` and
    `parent_dummy` the dummy metal decks on the repaired and the parent stream,
    and `ratios` and `ratios_parent` the ratio surveys of the bank on each."""
    built = json.loads((out / "build.json").read_text())
    gds, definition = out / "candidate.gds", out / "candidate.def"
    if digest(gds) != built["gds_sha256"] or digest(definition) != built["def_sha256"]:
        raise ValueError("The stage directory does not hold the streams of its build record")
    probe = json.loads(Path(interfaces).read_text())
    if probe["gds_sha256"] != built["gds_sha256"]:
        raise ValueError("The probe describes another stream")
    if probe["signal_nets_physically_connected"] != FIXED:
        raise ValueError(
            f"The probe connects {probe['signal_nets_physically_connected']} of the {FIXED} fixed nets"
        )
    metal = deck_report(decks, gds)
    if metal["categories"] != CATEGORIES or metal["markers"]:
        raise ValueError(f"The native metal and via decks report {metal['markers']} on the repaired carrier")
    ant, before = deck_report(antenna, gds, "ANT."), deck_report(parent_antenna, parent_gds, "ANT.")
    if ant["categories"] != ANTENNA or before["categories"] != ANTENNA:
        raise ValueError(f"Expected the {ANTENNA}-rule antenna deck on both streams")
    if before["gds_sha256"] != built["parent_gds_sha256"]:
        raise ValueError("The parent's antenna report was not read on the jumpered carrier")
    kept = json.loads(PARENT.read_text())["native_drc"]["antenna"]["routed"]
    if before["markers"] != kept["markers"]:
        raise ValueError("The parent's antenna deck no longer reports what its record keeps")
    before["nets"] = kept["nets"]
    if ant["markers"]:
        raise ValueError(f"The native antenna deck reports {ant['markers']} on the repaired carrier")
    dummy_now, dummy_before = dummy_report(dummy, gds), dummy_report(parent_dummy, parent_gds)
    if dummy_now["categories"] != DUMMY_CATEGORIES or dummy_before["categories"] != DUMMY_CATEGORIES:
        raise ValueError(f"Expected the {DUMMY_CATEGORIES}-rule dummy metal deck on both streams")
    if dummy_before["gds_sha256"] != built["parent_gds_sha256"]:
        raise ValueError("The parent's dummy metal report was not read on the jumpered carrier")
    if dummy_now["markers"]:
        raise ValueError(f"The native dummy metal deck reports {dummy_now['markers']} on the repaired carrier")
    limit, repaired = survey(ratios, gds)
    parent_limit, parent_rows = survey(ratios_parent, parent_gds)
    if limit != parent_limit:
        raise ValueError("The two ratio surveys use different limits")
    return {
        "schema": SCHEMA,
        **built,
        "native_drc": {
            "version": klayout,
            "pdk": pdk,
            "variant": "D",
            "mode": "deep",
            "decks": [*DECKS, "antenna", *DUMMY_DECKS],
            "metal_and_via": metal,
            "antenna": {"parent": before, "repaired": with_nets(ant, json.loads(Path(attributed).read_text()), gds)},
            "dummy_metal": {"parent": dummy_before, "repaired": dummy_now},
        },
        "ratio_survey": {"limit": limit, "isofet_bank_box_um": list(BANK_BOX),
                         "parent": parent_rows, "repaired": repaired},
        "physical_interfaces": probe,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    make = subs.add_parser("build")
    for name in ("parent_def", "parent_gds", "lefs", "tech", "out"):
        make.add_argument(name, type=Path)
    write = subs.add_parser("record")
    for name in ("out", "interfaces", "decks", "antenna", "attributed", "parent_gds", "parent_antenna",
                 "dummy", "parent_dummy", "ratios", "ratios_parent", "output"):
        write.add_argument(name, type=Path)
    for name in ("--klayout", "--pdk"):
        write.add_argument(name, required=True)
    args = vars(parser.parse_args())
    command = args.pop("command")
    if command == "build":
        result = build(**args)
        (args["out"] / "build.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result, indent=2))
    else:
        output = args.pop("output")
        output.write_text(json.dumps(record(**args), indent=2) + "\n")
