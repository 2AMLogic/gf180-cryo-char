"""Clear the dummy metal of every fill master around the carrier's drawn wiring, at every placement.

Its parent is the carrier that ships, the stream `mim_exits.py` delivers, GDS SHA-256 `bea4d28c…`
(the head of the committed chain: no other record takes it as its parent), and `build` refuses another.
The 1,185 dummy-to-drawn spacing findings of issue #288 were counted
on a carrier that no longer exists: the stages since cut the windows their routes needed and
replayed the dummy metal deck clean on each. `build` measures the stream it is given rather
than trusting that: it finds every cell that holds dummy metal, every placement of it below
the top (arrays and turned instances included) and, through `landing.trim_shared`, cuts each
master once by the union of the clearances its placements need. The saved stream is read back
against its parent: nothing may differ but the dummy the record names, no database unit,
instance placement (array spacing and multiplicity included), label (its transform too) or
other layer. A trim that removes nothing saves the parent's own bytes, so a clean carrier keeps
its digest. `record` runs the native dummy metal decks itself, on a digest-verified copy of the parent and
of the saved stream, and keeps the five-layer census of each against the digest of the copy
its report was made from: a report is never taken from another run.

The decks are the foundry's (`gf180mcu.drc`, variant D) and the record keeps them apart from
the wafer.space precheck, which this stage does not run: that status belongs to the shared die.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
from shutil import copyfile
import subprocess
import tempfile
import xml.etree.ElementTree as ET

import klayout.db as db

from assemble import digest, stream
from carrier_record import DUMMY_CATEGORIES
from isofet_exits import changes
from layout.gds import write_gds
from layout.selection import landing

HERE = Path(__file__).parent
DEVICE = HERE / "device-carrier"
PARENT = DEVICE / "mim-exits-carrier.json"
SCHEMA = "gf180-cryo-char.flow/carrier-trim-dummy/1"
OUTPUT = "candidate.gds"
BUILD = "build.json"
DUMMY_DECKS = [f"dummy_metal{n}" for n in range(1, 6)]
SPACING = "DM{n}.3"


def fill_cells(layout):
    """Every cell of the stream that holds dummy metal, by name."""
    layers = {index for _, (_, dummy) in landing.METALS.items()
              if (index := layout.find_layer(*dummy)) is not None}
    return sorted((cell.name for cell in layout.each_cell()
                   if any(not cell.shapes(index).is_empty() for index in layers)))


def trim(layout):
    """Cut every fill master of the loaded stream in place; what each lost, by cell and layer.

    Returns the cells that hold dummy metal, the placements found by name, how many of
    them turn or mirror their cell, and the area lost by cell and layer."""
    top = layout.top_cell()
    cells = [layout.cell(name) for name in fill_cells(layout)]
    found = landing.placements(layout, cells, top)
    if top.cell_index() in {cell.cell_index() for cell in cells}:
        found[top.cell_index()] = [db.Trans()]  # dummy the top owns sits at the identity transform
    changed = {}
    for index in sorted(found):
        lost = landing.trim_shared(layout, layout.cell(index), found[index], top)
        if lost:
            changed[layout.cell(index).name] = lost
    placements = Counter({layout.cell(index).name: len(found[index]) for index in found})
    turned = sum(1 for transforms in found.values() for t in transforms if t.rot or t.is_mirror())
    return {"fill_masters": [cell.name for cell in cells], "placements": dict(sorted(placements.items())),
            "turned_or_mirrored_placements": turned, "changed_fill_cells": changed}


def placed(cell):
    """Each instance of `cell` with its whole placement: transform, array vectors and counts."""
    return [(i.cell.name, i.cplx_trans.to_s(), i.a.to_s(), i.b.to_s(), i.na, i.nb, i.prop_id)
            for i in cell.each_inst()]


def labelled(cell, layout):
    """Each label of `cell` with its whole transform, size, font and alignment, by layer."""
    return {str(layout.get_info(index)): sorted(
        (t.string, t.trans.to_s(), t.size, t.font, t.halign, t.valign)
        for t in (s.text for s in cell.shapes(index).each() if s.is_text()))
        for index in layout.layer_indexes()}


def readback(parent, saved, changed):
    """Prove that the saved stream differs from its parent by the recorded dummy removals alone.

    Refuses another database unit, cell, layer table, instance placement (a moved, turned or
    resized array too), label or label transform, a shape difference outside the recorded cells
    and dummy layers, and a changed layer whose dummy grew or lost another area."""
    if parent.dbu != saved.dbu:
        raise ValueError(f"The saved stream's database unit {saved.dbu} is not its parent's {parent.dbu}")
    recorded = sorted((cell, layer) for cell, layers in changed.items() for layer in layers)
    if changes(parent, saved) != recorded:
        raise ValueError(f"The saved stream differs from its parent beyond {recorded}")
    for one in parent.each_cell():
        two = saved.cell(one.name)
        if placed(one) != placed(two):
            raise ValueError(f"The saved stream changed an instance placement of {one.name}")
        if labelled(one, parent) != labelled(two, saved):
            raise ValueError(f"The saved stream changed a label of {one.name}")
    for cell, layers in changed.items():
        for layer, removed in layers.items():
            before = db.Region(parent.cell(cell).shapes(parent.layer(*map(int, layer.split("/")))))
            after = db.Region(saved.cell(cell).shapes(saved.layer(*map(int, layer.split("/")))))
            if not (after - before).is_empty() or (before - after).area() != removed:
                raise ValueError(f"Dummy metal changed on readback at {cell} {layer}")


def build(parent_gds, out, record=PARENT):
    """Refuse another parent than the committed one, trim every fill master and save the stream.

    A trim that removes nothing saves the parent's own bytes, so a clean stream keeps
    its digest rather than taking another for the serialization alone; one that removes
    anything writes the stream and reads it back against its parent."""
    expected = json.loads(Path(record).read_text())
    parent_gds, out = Path(parent_gds), Path(out)
    if digest(parent_gds) != expected["gds_sha256"]:
        raise ValueError("Stale parent GDS: not the committed parent stage")
    if parent_gds.resolve() == (out / OUTPUT).resolve():
        raise ValueError("Choose an output directory separate from the parent carrier")
    out.mkdir(parents=True, exist_ok=True)
    layout = stream(parent_gds)
    result = trim(layout)
    removed = Counter()
    for layers in result["changed_fill_cells"].values():
        removed.update(layers)
    with tempfile.TemporaryDirectory(dir=out) as work:
        gds = Path(work) / OUTPUT
        if result["changed_fill_cells"]:
            write_gds(layout, gds, cell=layout.top_cell())
            readback(stream(parent_gds), stream(gds), result["changed_fill_cells"])
        else:
            copyfile(parent_gds, gds)
        result = {
            "schema": SCHEMA, "parent_gds_sha256": digest(parent_gds), "gds_sha256": digest(gds),
            "trimmed": bool(result["changed_fill_cells"]),
            "clearance_um": landing.DUMMY_SPACE_UM,
            "dummy_layers": {metal: landing.name(dummy) for metal, (_, dummy) in landing.METALS.items()},
            **result,
            "dummy_removed_nm2": dict(sorted(removed.items())),
        }
        gds.replace(out / OUTPUT)
    return result


def census(report, gds):
    """One native dummy metal deck's categories, markers and the markers of each rule per metal."""
    root = ET.parse(report).getroot()
    rules = [c.findtext("name") for c in root.findall("categories/category")]
    counts = Counter(item.findtext("category").strip("'") for item in root.findall("items/item"))
    if set(counts) - set(rules):
        raise ValueError("The report holds a marker outside its categories")
    per_layer = {f"Metal{n}": {rule: counts[rule] for rule in rules if rule.startswith(f"DM{n}.")}
                 for n in range(1, 6)}
    if len(rules) != DUMMY_CATEGORIES or any(len(rules_of) != 3 for rules_of in per_layer.values()):
        raise ValueError(f"Expected the {DUMMY_CATEGORIES}-rule dummy metal deck")
    return {"gds_sha256": digest(gds), "categories": len(rules), "markers": dict(sorted(counts.items())),
            "per_layer": per_layer,
            "dummy_to_drawn_spacing": {metal: rules_of[SPACING.format(n=n)]
                                       for n, (metal, rules_of) in enumerate(per_layer.items(), 1)}}


def native(deck):
    """The native dummy metal decks of the foundry's `gf180mcu.drc` (variant D, deep mode) as a runner
    of `(gds, report)`: it refuses a report that is not there when the deck is done."""
    def run(gds, report):
        subprocess.run(["klayout", "-b", "-r", str(deck), "-rd", f"input={gds}", "-rd", f"report={report}",
                        "-rd", "variant=D", "-rd", "run_mode=deep", "-rd", "threads=2",
                        "-rd", f"decks={','.join(DUMMY_DECKS)}"], check=True)
        if not Path(report).is_file():
            raise ValueError("The native deck wrote no report")
    return run


def deck_census(run, gds, expected, work, name):
    """Run the deck on a copy of `gds` that still has the digest `expected` and read its census.

    The report is made here, beside the copy it describes, and is never one given in."""
    copy, report = Path(work) / f"{name}.gds", Path(work) / f"{name}.lyrdb"
    copyfile(gds, copy)
    if digest(copy) != expected:
        raise ValueError("The stage directory does not hold the streams of its build record")
    run(copy, report)
    if digest(copy) != expected:
        raise ValueError(f"The native deck changed the stream it read ({name})")
    return census(report, copy)


def record(out, parent_gds, run, klayout, pdk):
    """Assemble the committed record from the stage's directory and the dummy metal decks on both streams.

    `run` is the runner of the native dummy metal deck, `(gds, report)`. It is run here on a
    digest-verified copy of the parent and of the saved stream, so each census belongs to the stream
    its digest names. Refuses a stage directory that holds other streams than its build record, a
    deck of another rule count, and a marker on the saved stream."""
    out = Path(out)
    built = json.loads((out / BUILD).read_text())
    gds = out / OUTPUT
    if digest(gds) != built["gds_sha256"] or digest(parent_gds) != built["parent_gds_sha256"]:
        raise ValueError("The stage directory does not hold the streams of its build record")
    with tempfile.TemporaryDirectory() as work:
        before = deck_census(run, parent_gds, built["parent_gds_sha256"], work, "parent")
        after = deck_census(run, gds, built["gds_sha256"], work, "trimmed")
    if after["markers"]:
        raise ValueError(f"The native dummy metal deck reports {after['markers']} on the trimmed carrier")
    return {
        **built,
        "foundry_deck": {
            "klayout": klayout, "pdk": pdk, "deck": "gf180mcu.drc", "variant": "D", "mode": "deep",
            "decks": DUMMY_DECKS, "parent": before, "trimmed": after,
        },
        "wafer_space_precheck": {"status": "not run",
                                 "kept_by": "the shared die of gf180-ws-run3, apart from this record"},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    make = subs.add_parser("build")
    for name in ("parent_gds", "out"):
        make.add_argument(name, type=Path)
    make.add_argument("--record", type=Path, default=PARENT)
    write = subs.add_parser("record")
    for name in ("out", "parent_gds", "output"):
        write.add_argument(name, type=Path)
    write.add_argument("--deck", type=Path, required=True, help="the PDK's gf180mcu.drc")
    for name in ("--klayout", "--pdk"):
        write.add_argument(name, required=True)
    args = vars(parser.parse_args())
    command = args.pop("command")
    if command == "build":
        result = build(**args)
        (args["out"] / BUILD).write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result, indent=2))
    else:
        output, deck = args.pop("output"), args.pop("deck")
        output.write_text(json.dumps(record(run=native(deck), **args), indent=2) + "\n")
