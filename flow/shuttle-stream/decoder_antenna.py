"""Break the antenna on the twelve `bank_enable` nets of the decoder-routed carrier.

Its parent is the decoder-routed carrier of `decoder_routes.py`, GDS SHA-256
`1af49dc1…` and DEF `fa450719…`, and every command refuses another. The native
antenna deck reports that stream on twelve nets that drive the enable input of a
selector bank: 108 markers in four rules. The deck evaluates a net once at each
metal, against the gates that metal connects: the three thin-oxide rules read the
gates behind the bank's `ben` pin or the thick-oxide gates of the controller
output, and every marker comes from a run the router drew on one layer.

Three repairs, each the smallest that separates a gate from its run:

- Seven nets carry hundreds of micrometres of Metal3 to the gate, and the rule
  reads it with only the layers below Metal4 connected. `JUMPERS` cuts the run
  where the net's route is one wire, 1 µm of Metal3 replaced by two `Via3_HV`
  under a 1.28 × 0.38 µm rectangle of Metal4, as the isolated-FET stages drew
  theirs. The gate then meets the run only from Metal4 up, where the deck already
  passes the net.
- Five nets carry a trunk on Metal5, where the rule reads the whole net, and
  `RUNS` carries most of each trunk on Metal4 between two `Via4_VH`, in the
  stretches between the supply stripes that cross under it every 75 µm, as
  `F2_403` was repaired.
- `bank_enable[60]` also fails at Metal4 on a 2.6 mm vertical run east of the
  specimens. `RUN_MOVE` carries its lower 1.3 mm on Metal3, which the channel
  leaves free beside it, between two `Via3_HV`: the gate reaches that part only
  through Metal4, so no rule reads it at the gate.

`build` refuses another parent, repairs the DEF and puts the repaired route's
masks into the parent stream. `record` assembles the committed record from the
stage's directory, the native metal, via, antenna and dummy metal decks, the
ratio survey of the whole die on both streams and the carrier probe."""

import argparse
import json
from pathlib import Path
import re

import klayout.db as db

import carrier_repair
import fixture_routes
from assemble import STACK, digest, route_masks, stream
from isofet_antenna import jumper, with_nets
from isofet_exits import changes
from isofet_routes import deck_report
from isofet_windows import JUMPER, drop_change
from isofet_windows import detoured as dropped_run
from layout.carrier import lef_files_in
from prepare_carrier import section, write_section

HERE = Path(__file__).parent
DEVICE = HERE / "device-carrier"
PARENT = DEVICE / "decoder-routes-carrier.json"
SCHEMA = "gf180-cryo-char.flow/carrier-decoder-antenna/1"
OUTPUTS = ("candidate.def", "candidate.gds")
# The jumpers, in DEF units of 0.5 nm: the net, and on its horizontal Metal3 wire
# the cut from the first to the second x at y. Each lies where the route is one
# wire, clear of every other net's Metal4, Via3 and Via4 by one wire spacing and
# of dummy metal by 2 µm.
JUMPERS = {
    "bank_enable[17]": (6200000, 4678240, 6202000),
    "bank_enable_b[60]": (6736000, 8989120, 6738000),
    "bank_enable_b[62]": (6240000, 9130240, 6242000),
    "bank_enable[27]": (3504000, 3787840, 3506000),
    "bank_enable[28]": (3632000, 3767680, 3634000),
    "bank_enable_b[8]": (3548000, 3776640, 3550000),
    "bank_enable[22]": (3398000, 3792320, 3400000),
}
# The drops, in DEF units: for each net its Metal5 trunk (west end, y, east end)
# and the x of the two Via4 each drop hangs between. The trunks run south of the
# controller, where a VDD and a VSS stripe cross under them on Metal4 every
# 75 µm; each drop lies in one free stretch between them.
RUNS = {
    "bank_enable[5]": ((3647840, 3790800, 6694240), [
        (3780440, 3906660), (4080440, 4206660), (4230440, 4356660), (4380440, 4506660),
        (4530440, 4656660), (4680440, 4806660), (4830440, 4956660), (4980440, 5106660),
        (5130440, 5256660), (5280440, 5406660)]),
    "bank_enable_b[23]": ((3638880, 3789000, 6559840), [
        (3780440, 3906660), (3930440, 4056660), (4080440, 4206660), (4230440, 4356660),
        (4380440, 4506660), (4530440, 4656660), (4680440, 4806660), (4830440, 4956660),
        (4980440, 5106660), (5130440, 5256660), (5280440, 5406660), (5430440, 5556660),
        (5580440, 5706660), (5730440, 5856660), (5880440, 6006660), (6030440, 6156660),
        (6180440, 6306660), (6330440, 6456660), (6480440, 6556000)]),
    "bank_enable_b[28]": ((930720, 3787200, 3142720), [
        (1080440, 1206660), (1230440, 1356660), (1380440, 1506660), (1530440, 1656660),
        (1680440, 1806660), (1830440, 1956660), (1980440, 2106660), (2130440, 2256660),
        (2280440, 2406660), (2430440, 2556660)]),
    "bank_enable_b[29]": ((931840, 3812400, 3252480), [
        (1080440, 1206660), (1230440, 1356660), (1380440, 1506660), (1530440, 1656660),
        (1680440, 1806660), (1830440, 1956660), (1980440, 2106660), (2130440, 2256660)]),
    "bank_enable[60]": ((3647840, 3794400, 6798400), [
        (3780440, 3906660), (4080440, 4206660), (4230440, 4356660), (4380440, 4506660),
        (4530440, 4656660), (4680440, 4806660), (4830440, 4956660), (4980440, 5106660),
        (5130440, 5256660), (5280440, 5406660), (5430440, 5556660), (5580440, 5706660),
        (5730440, 5856660), (5880440, 6006660), (6030440, 6156660)]),
}
# The vertical Metal4 run of `bank_enable[60]` in the channel east of `spec_455`:
# its net, x, and y from its south to its north end; the stage keeps the run on
# Metal4 up to the fourth y and from the fifth, and carries the 1.3 mm between
# them on Metal3.
RUN_MOVE = ("bank_enable[60]", 6798400, 3794400, 3796400, 6444000, 8964480)
SPACE = 280
CHANGED = ("Via3", "Metal3", "Via4", "Metal4", "Metal5")
DECKS = [f"{kind}{n}" for kind, last in (("metal", 5), ("via", 4)) for n in range(1, last + 1)]
CATEGORIES = 52
ANTENNA = 24
DUMMY_DECKS = [f"dummy_metal{n}" for n in range(1, 6)]
DUMMY_CATEGORIES = 15
FIXED = 582
MASKS = {f"{STACK[layer]}/0" for layer in CHANGED}


def run_move_change():
    """What the run move adds to and removes from each layer, in nm² of mask.

    A wire ends half its width beyond its last point, as the DEF draws it, and a
    `Via3_HV` lands 0.38 × 0.28 µm on Metal3 and 0.28 × 0.38 µm on Metal4: each
    landing stands 0.05 µm proud of its wire, along the Metal4 and across the Metal3."""
    _, _, _, keep, split, _ = RUN_MOVE
    length = (split - keep) // 2
    return {
        "Metal4": (0, (length - 380) * 280),
        "Via3": (2 * 260**2, 0),
        "Metal3": ((length + 280) * 280 + 2 * 100 * 280, 0),
    }


def totals():
    """What the repair adds to and removes from every layer it touches, in nm² of mask."""
    drops = {"Metal4": (0, 0), "Via4": (0, 0), "Metal5": (0, 0)}
    for _, table in RUNS.values():
        for layer, (gain, loss) in drop_change(table).items():
            drops[layer] = (drops[layer][0] + gain, drops[layer][1] + loss)
    move = run_move_change()
    return {layer: tuple(a + b + c for a, b, c in zip(
        (n * len(JUMPERS) for n in JUMPER.get(layer, (0, 0))), drops.get(layer, (0, 0)), move.get(layer, (0, 0))))
        for layer in CHANGED}


def window(wire):
    """The only part of the die a jumper may change, in nanometres."""
    x1, y, x2 = wire
    return (x1 // 2 - 280, y // 2 - 380, x2 // 2 + 280, y // 2 + 380)


def corridor(run):
    """The only part of the die a net's drops may change, in nanometres."""
    west, y, east = run
    return (west // 2 - 1000, y // 2 - 500, east // 2 + 1000, y // 2 + 500)


def moved(entry):
    """The net's DEF entry with the lower part of its vertical Metal4 run carried on Metal3."""
    net, x, south, keep, split, north = RUN_MOVE
    line = re.compile(rf"^(\s+)NEW Metal4 \( {x} {south} \) \( \* {north} \)$", re.M)
    found = list(line.finditer(entry))
    if len(found) != 1:
        raise ValueError(f"Missing the Metal4 run of {net} at x = {x / 2000} µm")
    for y in (keep, split):
        if f"Metal3 ( {x} {y} )" in entry:
            raise ValueError(f"The run of {net} already drops to Metal3 at y = {y / 2000} µm")
    space = found[0].group(1)
    lines = [
        f"NEW Metal4 ( {x} {south} ) ( * {keep} )",
        f"NEW Metal3 ( {x} {keep} ) Via3_HV",
        f"NEW Metal3 ( {x} {keep} ) ( * {split} )",
        f"NEW Metal3 ( {x} {split} ) Via3_HV",
        f"NEW Metal4 ( {x} {split} ) ( * {north} )",
    ]
    return entry[:found[0].start()] + space + ("\n" + space).join(lines) + entry[found[0].end():]


def repaired(definition):
    """The carrier DEF with every jumper, every drop and the run move drawn."""
    nets = section(definition, "NETS")
    for net, wire in JUMPERS.items():
        if net not in nets or "+ FIXED " not in nets[net]:
            raise ValueError(f"No fixed route on {net}")
        nets[net] = jumper(nets[net], wire)
    for net, (run, drops) in RUNS.items():
        if net not in nets or "+ FIXED " not in nets[net]:
            raise ValueError(f"No fixed route on {net}")
        nets[net] = dropped_run(nets[net], (net, *run), drops)
    net = RUN_MOVE[0]
    if net not in nets or "+ FIXED " not in nets[net]:
        raise ValueError(f"No fixed route on {net}")
    nets[net] = moved(nets[net])
    return write_section(definition, "NETS", nets)


def changed(layer, old, new):
    """Mask area the repair adds to and removes from one layer. Refuses any other change.

    Nothing the repair draws on a via layer or on Metal3 or Metal4 may come within
    one wire spacing of the metal that was there, the nets' own included."""
    gain, loss = new - old, old - new
    area = gain.area(), loss.area()
    if area != totals().get(layer, (0, 0)):
        raise ValueError(f"Unexpected change of {layer}: +{area[0]} -{area[1]} nm²")
    inside = db.Region()
    for wire in JUMPERS.values():
        inside += db.Region(db.Box(*window(wire)))
    for run, _ in RUNS.values():
        inside += db.Region(db.Box(*corridor(run)))
    _, x, south, _, _, north = RUN_MOVE
    inside += db.Region(db.Box(x // 2 - 1000, south // 2 - 1000, x // 2 + 1000, north // 2 + 1000))
    if not ((gain + loss) - inside).is_empty():
        raise ValueError(f"The repair changed {layer} away from the jumpers, the drops and the run move")
    if layer in {"Via3", "Metal3", "Via4", "Metal4"} and not (gain.sized(SPACE, SPACE) & old).is_empty():
        raise ValueError(f"The repair drew {layer} within one wire spacing of the metal that was there")
    return area


def rewritten(layer):
    """Whether the saved stream takes `layer` from the repaired DEF."""
    return layer in CHANGED


def install(layout, before, after, gds):
    """Replace the parent's route masks on the changed layers, save the stream and read it back."""
    return carrier_repair.install(layout, before, after, gds, changed, rewritten)


def stream_repair(parent_def, parent_gds, lefs, tech, out):
    routed = out / "candidate.def"
    routed.write_text(repaired(parent_def.read_text()))
    # Read the parent stream before the DEF masks. Read after them, the merged
    # metal comes out in another order and the stream has another digest.
    layout = stream(parent_gds)
    libs = lef_files_in(lefs.resolve())
    before = route_masks(parent_def, tech.resolve(), lefs=libs)
    after = route_masks(routed, tech.resolve(), lefs=libs)
    gds = out / "candidate.gds"
    added, removed = install(layout, before, after, gds)
    parent = stream(parent_gds)
    saved = stream(gds)
    # The saved stream differs from its parent in the top's route masks and in nothing else.
    expected_cells = sorted({(parent.top_cell().name, layer) for layer in MASKS})
    if changes(parent, saved) != expected_cells:
        raise ValueError(f"The saved stream differs from its parent beyond {expected_cells}")
    count, overlap = fixture_routes.blocked_overlap(
        fixture_routes.top_metal(parent), fixture_routes.top_metal(saved), parent_def.read_text())
    if any(overlap.values()):
        raise ValueError(f"The repair drew metal inside a routing blockage: {overlap}")
    return {
        "parent_def_sha256": digest(parent_def), "parent_gds_sha256": digest(parent_gds),
        "def_sha256": digest(routed), "gds_sha256": digest(gds),
        "jumpers": {net: list(wire) for net, wire in JUMPERS.items()},
        "def_units": "0.5 nm", "jumped_nets": sorted(JUMPERS),
        "drops": {net: {"run_um": [v / 2000 for v in run], "via4_um": [[v / 2000 for v in drop] for drop in drops]}
                  for net, (run, drops) in RUNS.items()},
        "run_move": {"net": RUN_MOVE[0], "x_um": RUN_MOVE[1] / 2000,
                     "metal4_kept_to_um": RUN_MOVE[3] / 2000, "metal3_from_um": RUN_MOVE[3] / 2000,
                     "metal3_to_um": RUN_MOVE[4] / 2000, "metal4_resumed_um": RUN_MOVE[4] / 2000},
        "added_mask_area_nm2": added, "removed_mask_area_nm2": removed,
        "blockages": count, "added_metal_inside_blockages": overlap,
    }


def build(parent_def, parent_gds, lefs, tech, out, record=PARENT):
    return carrier_repair.build(parent_def, parent_gds, lefs, tech, out, stream_repair, OUTPUTS, record)


def dummy_report(decks, gds):
    """One dummy metal deck's categories and markers."""
    found = deck_report(decks, gds, "DM")
    return {key: found[key] for key in ("gds_sha256", "categories", "markers")}


def survey(path, gds, worst):
    """The whole-die ratio survey of one stream: the largest ratios under each rule."""
    found = json.loads(Path(path).read_text())
    if found["gds_sha256"] != digest(gds) or found["limit"] != 400:
        raise ValueError("The ratio survey describes another stream or limit")
    rows = {rule: entry["largest"][:worst] for rule, entry in found["rules"].items()}
    if len(rows) != 10:
        raise ValueError("Expected the ten metal perimeter rules of the ratio survey")
    if any(len(entry) != worst for entry in rows.values()):
        raise ValueError(f"The survey keeps {worst} ratios under each of its ten rules")
    return found["limit"], rows


def record(out, interfaces, decks, antenna, attributed, parent_gds, parent_antenna, dummy, parent_dummy,
            ratios, ratios_parent, klayout, pdk, worst=12):
    """Assemble the committed record from the stage's directory and the checks on its stream.

    `parent_antenna` and `parent_dummy` are the antenna and dummy metal decks on
    the parent stream, `attributed` the reader's reading of the antenna deck on
    the repaired stream, and `ratios` and `ratios_parent` the whole-die ratio
    surveys (`antenna_ratios.py --worst`) of the repaired and the parent stream."""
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
        raise ValueError("The parent's antenna report was not read on the decoder-routed carrier")
    parent_drc = json.loads(PARENT.read_text())["native_drc"]
    kept = parent_drc["antenna"]["routed"]
    if before["markers"] != kept["markers"]:
        raise ValueError("The parent's antenna deck no longer reports what its record keeps")
    before["nets"] = kept["nets"]
    if ant["markers"]:
        raise ValueError(f"The native antenna deck reports {ant['markers']} on the repaired carrier")
    read = json.loads(Path(attributed).read_text())
    if read["markers"] != ant["markers"] or read["gds_sha256"] != built["gds_sha256"]:
        raise ValueError("The antenna reader describes another stream or report")
    dummy_now, dummy_before = dummy_report(dummy, gds), dummy_report(parent_dummy, parent_gds)
    if dummy_now["categories"] != DUMMY_CATEGORIES or dummy_before["categories"] != DUMMY_CATEGORIES:
        raise ValueError(f"Expected the {DUMMY_CATEGORIES}-rule dummy metal deck on both streams")
    if dummy_before["gds_sha256"] != built["parent_gds_sha256"]:
        raise ValueError("The parent's dummy metal report was not read on the decoder-routed carrier")
    if dummy_before["markers"] != parent_drc["dummy_metal"]["routed"]["markers"]:
        raise ValueError("The parent's dummy metal deck no longer reports what its record keeps")
    if dummy_now["markers"]:
        raise ValueError(f"The native dummy metal deck reports {dummy_now['markers']} on the repaired carrier")
    limit, repaired = survey(ratios, gds, worst)
    parent_limit, parent_rows = survey(ratios_parent, parent_gds, worst)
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
            "antenna": {"parent": before, "repaired": with_nets(ant, read, gds)},
            "dummy_metal": {"parent": dummy_before, "repaired": dummy_now},
        },
        "ratio_survey": {"limit": limit, "largest_per_rule": worst, "parent": parent_rows, "repaired": repaired},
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
