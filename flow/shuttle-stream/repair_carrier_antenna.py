"""Break the Metal3 antenna on the gate of MOS-capacitor code 424 with a Metal4 jumper.

The carrier's parent is the committed package-power stream, and `build` refuses
another. Net `F1_424` leaves the gate contact of the MOS-capacitor bank on
Metal3, rises 347 µm on Metal2 and then runs 747 µm west on Metal3 before the
route first leaves Metal3 for a higher layer. Until Metal4 exists, that Metal3
hangs on 1.368 µm² of thin gate oxide with no diffusion on the net: ANT.16_i_ANT.4.

The stage ends the Metal2 riser three tracks early and carries the route over
the last 1.68 µm on Metal4. The long Metal3 run then meets the gate only when
Metal4 is drawn. It changes one net, adds no device and moves no placement."""

import argparse
import json
from pathlib import Path
import re
import tempfile
import xml.etree.ElementTree as ET

import klayout.db as db

from assemble import STACK, digest, on_stream_grid, route_masks, stream
from fixture_routes import check_parent
from layout.carrier import lef_files_in
from layout.gds import write_gds
from prepare_carrier import section, write_section

HERE = Path(__file__).parent
PARENT = HERE / "device-carrier/package-power.json"
NET = "F1_424"
# The Metal2 riser beside the bank, in DEF units of 0.5 nm: its track, and the
# height at which it meets the long Metal3 run.
RISER = (6433280, 6819680)
# Three 0.56 µm tracks. The Metal3 wire of another net crosses the riser one
# track below the run, and the landing of the shortened riser lies two tracks
# below that wire.
DROP = 3360
# The 70 × 60 µm around the top of the riser that the detailed router's checker reads.
CHECK_BOX = (6360000, 6760000, 6500000, 6880000)
# The placed MOS-capacitor bank in µm. Every gate on one of its nets lies inside.
BANK = (2900.0, 3050.0, 3206.24, 3401.24)
# What each layer may gain and lose, in nm² of mask: the riser's last 1.68 µm
# and its Via2, the new landing with its minimum-area patch, two Via3 cuts and
# 2.06 µm of Metal4.
CHANGE = {"Metal2": (0, 470400), "Via2": (67600, 67600), "Metal3": (145600, 0),
          "Via3": (135200, 0), "Metal4": (576800, 0)}


def jumper(entry, riser=RISER, drop=DROP):
    """The net's DEF entry with the top of its Metal2 riser moved to Metal4."""
    x, top = riser
    low = top - drop
    wire = re.compile(rf"^(\s+NEW Metal2 \( {x} (\d+) \) \( \* ){top}( \))$", re.M)
    via = f"NEW Metal2 ( {x} {top} ) Via2_VH"
    if f"NEW Metal4 ( {x} {low} ) ( * {top} )" in entry:
        raise ValueError(f"The riser at {x / 2000} µm already ends on a Metal4 jumper")
    found = wire.findall(entry)
    if len(found) != 1 or entry.count(via) != 1 or int(found[0][1]) >= low:
        raise ValueError(f"Missing the Metal2 riser to {x / 2000} µm, {top / 2000} µm")
    entry = wire.sub(rf"\g<1>{low}\g<3>", entry)
    added = [f"NEW Metal2 ( {x} {low} ) Via2_VH",
             f"NEW Metal3 ( {x} {low} ) Via3_HV",
             f"NEW Metal4 ( {x} {low} ) ( * {top} )",
             f"NEW Metal3 ( {x} {top} ) Via3_HV",
             # Via2 and Via3 landings alone are 0.1064 µm² of Metal3: M3.3 asks 0.1444.
             f"NEW Metal3 ( {x} {low} ) RECT ( 0 -280 660 280 )"]
    return entry.replace(via, "\n      ".join(added))


def repaired(definition, net=NET, riser=RISER, drop=DROP):
    nets = section(definition, "NETS")
    if net not in nets or "+ FIXED " not in nets[net]:
        raise ValueError(f"No fixed route on {net}")
    nets[net] = jumper(nets[net], riser, drop)
    return write_section(definition, "NETS", nets)


def window(riser=RISER, drop=DROP):
    """The only part of the die the repair may change, in nanometres."""
    x, top = riser[0] // 2, riser[1] // 2
    return db.Box(x - 400, top - drop // 2 - 400, x + 400, top + 400)


def changed(layer, old, new, inside=None):
    """Mask area the repair adds to and removes from one layer. Refuses any other change."""
    gain, loss = new - old, old - new
    area = gain.area(), loss.area()
    if area != CHANGE.get(layer, (0, 0)):
        raise ValueError(f"Unexpected change of {layer}: +{area[0]} -{area[1]} nm²")
    if not ((gain + loss) - db.Region(inside or window())).is_empty():
        raise ValueError(f"The repair changed {layer} away from the riser")
    return area


def install(layout, before, after, gds):
    """Replace the parent's route masks on the changed layers, save the stream and read it back.

    `before` and `after` are the DEF masks per layer in DEF units. Returns the mask
    area added to and removed from each layer."""
    top = layout.top_cell()
    if set(before) != set(after):
        raise ValueError("Repaired DEF changed the foundry layer stack")
    added, removed = {}, {}
    for layer in sorted(after):
        old, new = on_stream_grid(layer, before[layer]), on_stream_grid(layer, after[layer])
        added[layer], removed[layer] = changed(layer, old, new)
        shapes = top.shapes(layout.layer(STACK[layer], 0))
        if not (db.Region(shapes) ^ old).is_empty():
            raise ValueError(f"Parent DEF and GDS disagree on {layer}")
        if layer in CHANGE:
            shapes.clear()
            shapes.insert(new.merged() if layer == "Metal4" else new)
    write_gds(layout, gds, cell=top)
    saved = stream(gds)
    for layer in sorted(after):
        actual = db.Region(saved.top_cell().shapes(saved.layer(STACK[layer], 0)))
        if not (actual ^ on_stream_grid(layer, after[layer])).is_empty():
            raise ValueError(f"Repaired DEF and saved GDS disagree on {layer}")
    return added, removed


def stream_repair(parent_def, parent_gds, lefs, tech, out):
    routed = out / "candidate.def"
    routed.write_text(repaired(parent_def.read_text()))
    # Read the parent stream before the DEF masks. Read after them, the merged
    # Metal4 comes out as the same 11,793 polygons in another order and the
    # stream has another digest (observed: 5c1945d4… for 890d389d…).
    layout = stream(parent_gds)
    libs = lef_files_in(lefs.resolve())
    before = route_masks(parent_def, tech.resolve(), lefs=libs)
    after = route_masks(routed, tech.resolve(), lefs=libs)
    gds = out / "candidate.gds"
    added, removed = install(layout, before, after, gds)
    return {"parent_def_sha256": digest(parent_def), "parent_gds_sha256": digest(parent_gds),
            "def_sha256": digest(routed), "gds_sha256": digest(gds), "net": NET,
            "added_mask_area_nm2": added, "removed_mask_area_nm2": removed}


def build(parent_def, parent_gds, lefs, tech, out, record=PARENT):
    check_parent(parent_def, parent_gds, record)
    if parent_def.resolve() == (out / "candidate.def").resolve() or parent_gds.resolve() == (out / "candidate.gds").resolve():
        raise ValueError("Choose an output directory separate from the parent carrier")
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as directory:
        work = Path(directory)
        hashes = stream_repair(parent_def, parent_gds, lefs, tech, work)
        for name in ("candidate.def", "candidate.gds"):
            (work / name).replace(out / name)
    return hashes


def native_report(report, gds, prefix=""):
    """Count the markers of one native DRC report and keep what the deck measured on each net."""
    rdb = ET.parse(report)
    rules = [c.findtext("name") for c in rdb.findall("categories/category")]
    if prefix and not all(rule.startswith(prefix) for rule in rules):
        raise ValueError(f"The report holds rules other than {prefix}*")
    counts, measured = {}, {}
    for item in rdb.findall("items/item"):
        rule = item.findtext("category").strip("'")
        counts[rule] = counts.get(rule, 0) + 1
        values = {}
        for value in item.findall("values/value"):
            tagged = re.fullmatch(r"\[#(\w+)\] float: (\S+)", value.text or "")
            if tagged:
                values[tagged[1].lower()] = float(tagged[2])
        if values and values not in measured.setdefault(rule, []):
            measured[rule].append(values)
    result = {"gds_sha256": digest(gds), "categories": len(rules), "markers": counts}
    return {**result, "measured": measured} if measured else result


def router_findings(path):
    """The violations in one report of the detailed router's checker, one line each."""
    text = Path(path).read_text()
    return [" ".join(block.split()) for block in text.split("violation type: ")[1:]]


def record(out, parent_gds, klayout, pdk, image):
    """Assemble the committed record from one replay directory. See the README for its files."""
    def load(name):
        return json.loads((out / name).read_text())

    built, gds = load("build.json"), out / "candidate.gds"
    if digest(gds) != built["gds_sha256"] or digest(parent_gds) != built["parent_gds_sha256"]:
        raise ValueError("The replay directory does not hold the streams of its build record")
    deck = native_report(out / "parent/antenna.lyrdb", parent_gds, "ANT.")
    found = {"parent": {**load("antenna-parent.json"), "measured": deck["measured"]},
             "repaired": load("antenna.json")}
    metal = native_report(out / "metal-via.lyrdb", gds)
    survey = {"parent": load("ratios-parent.json"), "repaired": load("ratios.json")}
    probe, faults = load("interfaces.json"), load("fault-controls.json")
    for name, result in (("parent antenna reader", found["parent"]), ("antenna reader", found["repaired"]),
                         ("metal and via decks", metal), ("ratio survey", survey["repaired"]),
                         ("probe", probe)):
        want = built["parent_gds_sha256"] if name.startswith("parent") else built["gds_sha256"]
        if result["gds_sha256"] != want:
            raise ValueError(f"The {name} result describes another stream")
    if survey["parent"]["gds_sha256"] != built["parent_gds_sha256"] or faults["source_gds_sha256"] != built["gds_sha256"]:
        raise ValueError("The parent ratio survey or the fault controls describe another stream")
    after = native_report(out / "antenna.lyrdb", gds, "ANT.")
    for stage, counted in (("parent", deck), ("repaired", after)):
        if any(counted[key] != found[stage][key] for key in ("markers", "categories")):
            raise ValueError(f"The reader and the deck's report disagree on the {stage} stream")
    # Above Metal1 every gate net of the bank is one net. At Metal1 each finger is its own.
    bank = {stage: {rule: entry["gates_in_box"] for rule, entry in survey[stage]["rules"].items()
                    if not rule.endswith("ANT.2")}
            for stage in survey}
    return {
        "schema": "gf180-cryo-char.flow/carrier-antenna-repair/1",
        **built,
        "jumper": {"riser_def_units": list(RISER), "drop_def_units": DROP,
                   "def_units": "0.5 nm", "window_nm": [window().left, window().bottom,
                                                        window().right, window().top]},
        "native_drc": {"version": klayout, "pdk": pdk, "variant": "D", "mode": "deep",
                       "antenna": found,
                       "metal_and_via": {"decks": [f"{kind}{n}" for kind, last in (("metal", 5), ("via", 4))
                                                   for n in range(1, last + 1)], "repaired": metal}},
        "ratio_survey": {"limit": survey["repaired"]["limit"], "moscap_bank_box_um": list(BANK), "gates_in_moscap_bank": bank,
                         "largest_on_repaired_stream": {
                             rule: entry["largest"][0] for rule, entry in survey["repaired"]["rules"].items()}},
        "router_check": {"image": image, "box_def_units": list(CHECK_BOX),
                         "findings": {name: router_findings(out / f"router/{name}.drc")
                                      for name in ("parent", "repaired", "landing-two-tracks-higher")}},
        "physical_interfaces": probe,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    make = subs.add_parser("build")
    for name in ("parent_def", "parent_gds", "lefs", "tech", "out"):
        make.add_argument(name, type=Path)
    count = subs.add_parser("report")
    for name in ("report", "gds"):
        count.add_argument(name, type=Path)
    count.add_argument("--prefix", default="")
    control = subs.add_parser("landing", help="write the DEF with another landing height, as a control")
    for name in ("parent_def", "output"):
        control.add_argument(name, type=Path)
    control.add_argument("drop", type=int)
    write = subs.add_parser("record")
    for name in ("out", "parent_gds"):
        write.add_argument(name, type=Path)
    for name in ("--klayout", "--pdk", "--image"):
        write.add_argument(name, required=True)
    args = vars(parser.parse_args())
    command = args.pop("command")
    if command == "landing":
        args["output"].write_text(repaired(args["parent_def"].read_text(), drop=args["drop"]))
    else:
        print(json.dumps({"build": build, "report": native_report, "record": record}[command](**args), indent=2))
