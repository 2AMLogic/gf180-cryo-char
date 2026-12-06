"""Break the antenna on the isolated-FET gates with Metal4 jumpers on the routed carrier.

Its parent is the routed carrier of `isofet_routes.py`, GDS SHA-256 `e55f2c45…`
and DEF `cf2932b0…`, and every command refuses another. The native antenna deck
reports that stream on twelve gate nets of the bank: each route runs hundreds of
micrometres on Metal3 before it first rises to Metal4, and the rule reads the
gate with only the layers below that metal connected. The stage cuts the Metal3
run of eight of them where a table names, within reach of the gate, and carries
the route over each cut on Metal4. The gate then meets the long run only when
Metal4 is drawn, where the deck already passes these nets.

A jumper is two `Via3_HV` cuts 1 µm apart on a horizontal Metal3 wire outside
the bank, with a 1.28 × 0.38 µm rectangle of Metal4 over both, as the antenna
repair before the exits drew one on `F1_424`. The exits leave the bank's Metal4
dummy in place, so no jumper lies inside its outline. Four nets stay above the
limit. `F2_403`, `F2_404` and `F2_411` carry more Metal3 on the gate before
their route leaves the bank than their oxide admits, and `F2_407`, which runs on
Metal1 to Metal3 to its selector and counts that diffusion today, leaves the
bank 73 µm from its gate and loses the diffusion with a jumper. Each needs a
window in that dummy, and `F2_403` a shorter run on Metal5 as well.

`build` refuses another parent, repairs the DEF and puts the repaired route's
masks into the parent stream. `record` assembles the committed record from the
stage's directory, the native metal, via and antenna decks, the ratio survey of
the bank on both streams and the carrier probe."""

import argparse
import json
from pathlib import Path
import re

import klayout.db as db

import carrier_repair
from assemble import digest, route_masks, stream
from isofet_routes import deck_report
from layout.carrier import lef_files_in
from prepare_carrier import section, write_section

HERE = Path(__file__).parent
DEVICE = HERE / "device-carrier"
PARENT = DEVICE / "isofet-routes-carrier.json"
SCHEMA = "gf180-cryo-char.flow/carrier-isofet-antenna/1"
OUTPUTS = ("candidate.def", "candidate.gds")
# The jumpers, in DEF units of 0.5 nm: the net, and on its horizontal Metal3 wire
# the cut from the first to the second x at y. Each lies west of the bank, whose
# outline starts at x = 1370.0 µm, and clear of every other net's Metal4 and Via3.
JUMPERS = {
    "F2_401": (2695920, 6605760, 2697920),
    "F2_405": (2733240, 6660640, 2735240),
    "F2_406": (2731880, 6705440, 2733880),
    "F2_409": (2731880, 6751360, 2733880),
    "F2_410": (2731880, 6778240, 2733880),
    "F2_413": (2731920, 6744640, 2733920),
    "F2_414": (2727920, 6745760, 2729920),
    "F2_415": (2731920, 6746880, 2733920),
}
SPAN = 2000
# What every jumper removes from and adds to a layer, in nm² of mask: the
# 0.62 µm of 0.28 µm wire between the two via landings, two 0.26 µm cuts and
# their 1.28 × 0.38 µm landing on Metal4.
CHANGE = {"Metal3": (0, 173600), "Via3": (135200, 0), "Metal4": (486400, 0)}
DECKS = [f"{kind}{n}" for kind, last in (("metal", 5), ("via", 4)) for n in range(1, last + 1)]
CATEGORIES = 52
ANTENNA = 24
FIXED = 492
BANK = (1370.0, 3310.0, 1491.8, 3400.89)
POINT = re.compile(r"\( (\d+) (\d+)(?: \d+)? \)")


def window(wire):
    """The only part of the die a jumper may change, in nanometres."""
    x1, y, x2 = wire
    return (x1 // 2 - 200, y // 2 - 200, x2 // 2 + 200, y // 2 + 200)


def jumper(entry, wire):
    """The net's DEF entry with a Metal4 bridge over the cut `wire` of its Metal3 run."""
    x1, y, x2 = wire
    if f"NEW Metal3 ( {x1} {y} ) Via3_HV" in entry:
        raise ValueError(f"The wire at {x1 / 2000} µm already carries a jumper")
    line = re.compile(rf"^(\s+)((?:NEW|\+ FIXED) Metal3 )\( (\d+) {y} \) \( (\d+) \* \)$", re.M)
    found = list(line.finditer(entry))
    if len(found) != 1:
        raise ValueError(f"Missing the horizontal Metal3 wire at y = {y / 2000} µm")
    space, word, a, b = found[0].groups()
    left, right = int(a), int(b)
    if x1 - 380 < left or x2 + 380 > right:
        raise ValueError(f"The wire does not span the cut at y = {y / 2000} µm with a landing at each end")
    points = [(int(px), int(py)) for px, py in POINT.findall(entry)]
    if any(x1 <= px <= x2 and py == y for px, py in points):
        raise ValueError(f"Another shape of the net lies within the cut at y = {y / 2000} µm")
    bridge = [
        f"{space}{word}( {left} {y} ) ( {x1} * )",
        f"NEW Metal3 ( {x1} {y} ) Via3_HV",
        f"NEW Metal4 ( {x1} {y} ) RECT ( -280 -380 {SPAN + 280} 380 )",
        f"NEW Metal3 ( {x2} {y} ) Via3_HV",
        f"NEW Metal3 ( {x2} {y} ) ( {right} * )",
    ]
    return entry[:found[0].start()] + "\n      ".join(bridge) + entry[found[0].end():]


def repaired(definition):
    """The carrier DEF with every jumper of the table drawn."""
    nets = section(definition, "NETS")
    for net, wire in JUMPERS.items():
        if net not in nets or "+ FIXED " not in nets[net]:
            raise ValueError(f"No fixed route on {net}")
        nets[net] = jumper(nets[net], wire)
    return write_section(definition, "NETS", nets)


def changed(layer, old, new):
    """Mask area the jumpers add to and remove from one layer. Refuses any other change."""
    gain, loss = new - old, old - new
    area = gain.area(), loss.area()
    if area != tuple(n * len(JUMPERS) for n in CHANGE.get(layer, (0, 0))):
        raise ValueError(f"Unexpected change of {layer}: +{area[0]} -{area[1]} nm²")
    outside = db.Region()
    for wire in JUMPERS.values():
        outside += db.Region(db.Box(*window(wire)))
    if not ((gain + loss) - outside).is_empty():
        raise ValueError(f"The repair changed {layer} away from the jumpers")
    return area


def rewritten(layer):
    """Whether the saved stream takes `layer` from the repaired DEF: the jumpers' layers, no other."""
    return layer in CHANGE


def install(layout, before, after, gds):
    """Replace the parent's route masks on the changed layers, save the stream and read it back."""
    return carrier_repair.install(layout, before, after, gds, changed, rewritten)


def stream_repair(parent_def, parent_gds, lefs, tech, out):
    routed = out / "candidate.def"
    routed.write_text(repaired(parent_def.read_text()))
    # Read the parent stream before the DEF masks. Read after them, the merged
    # Metal4 comes out in another order and the stream has another digest.
    layout = stream(parent_gds)
    libs = lef_files_in(lefs.resolve())
    before = route_masks(parent_def, tech.resolve(), lefs=libs)
    after = route_masks(routed, tech.resolve(), lefs=libs)
    gds = out / "candidate.gds"
    added, removed = install(layout, before, after, gds)
    return {"parent_def_sha256": digest(parent_def), "parent_gds_sha256": digest(parent_gds),
            "def_sha256": digest(routed), "gds_sha256": digest(gds),
            "jumpers": {net: list(wire) for net, wire in JUMPERS.items()},
            "def_units": "0.5 nm", "jumped_nets": sorted(JUMPERS),
            "added_mask_area_nm2": added, "removed_mask_area_nm2": removed}


def build(parent_def, parent_gds, lefs, tech, out, record=PARENT):
    return carrier_repair.build(parent_def, parent_gds, lefs, tech, out, stream_repair, OUTPUTS, record)


def with_nets(report, read, gds):
    """One antenna report with the nets under each of its rules, as `read_antenna.py` names them."""
    if read["markers"] != report["markers"] or read["gds_sha256"] != digest(gds):
        raise ValueError("The antenna reader describes another stream or report")
    report["nets"] = {
        rule: sorted({net for m in read["locations"] if m["rule"] == rule for net in m["nets"]})
        for rule in report["markers"]
    }
    return report


def survey(path, gds):
    """The ratio survey of the bank on one stream: the gates in the box under each rule."""
    found = json.loads(Path(path).read_text())
    if found["gds_sha256"] != digest(gds):
        raise ValueError("The ratio survey describes another stream")
    return found["limit"], {rule: entry["gates_in_box"] for rule, entry in found["rules"].items()}


def checked_stage(out, interfaces, decks):
    """The stage's build record, candidate GDS, carrier probe and native metal and via report.

    Refuses a stage directory that holds other streams than its build record, a
    probe of another stream or one that connects fewer than the fixed nets, and a
    metal or via deck with another rule count or a marker."""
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
    return built, gds, probe, metal


def record(out, interfaces, decks, antenna, attributed, parent_gds, parent_antenna, ratios, ratios_parent,
           klayout, pdk):
    """Assemble the committed record from the stage's directory and the checks on its stream.

    `parent_antenna` is the antenna deck on the parent stream, `attributed` the
    reader's reading of the deck on the repaired stream, and `ratios` and
    `ratios_parent` the ratio surveys of the bank on the repaired and the parent
    stream."""
    built, gds, probe, metal = checked_stage(out, interfaces, decks)
    ant, before = deck_report(antenna, gds, "ANT."), deck_report(parent_antenna, parent_gds, "ANT.")
    if ant["categories"] != ANTENNA or before["categories"] != ANTENNA:
        raise ValueError(f"Expected the {ANTENNA}-rule antenna deck on both streams")
    if before["gds_sha256"] != built["parent_gds_sha256"]:
        raise ValueError("The parent's antenna report was not read on the routed carrier")
    routed = json.loads(PARENT.read_text())["native_drc"]["antenna"]["routed"]
    if before["markers"] != routed["markers"]:
        raise ValueError("The parent's antenna deck no longer reports what its record keeps")
    before["nets"] = routed["nets"]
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
            "decks": [*DECKS, "antenna"],
            "metal_and_via": metal,
            "antenna": {"parent": before, "routed": with_nets(ant, json.loads(Path(attributed).read_text()), gds)},
        },
        "ratio_survey": {"limit": limit, "isofet_bank_box_um": list(BANK),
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
                 "ratios", "ratios_parent", "output"):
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
