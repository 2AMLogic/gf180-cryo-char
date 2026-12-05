"""Replay named-pin LVS and the isolated-return fault on the assembled bank."""

import argparse
import gzip
import hashlib
import json
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from klayout import db

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[3]
sys.path.insert(0, str(HERE.parent))
from probe import probe

from layout.selection import landing


def reference(destination):
    lines = (PROJECT / "design/bank/ro_bank.spice").read_text().splitlines()
    for i, line in enumerate(lines):
        if line.startswith((".subckt ro_7t_read ", ".subckt ro_9t_read ", ".subckt ro_12t_read ",
                            ".subckt efuse_ls ", ".subckt ro_bank ")):
            lines[i] = line + " vsub"
        elif line.startswith(("Xcore_", "Xshift_")):
            head, master = line.rsplit(" ", 1)
            lines[i] = head + " vsub " + master
    destination.write_text("\n".join(lines) + "\n")
    return next(line.split()[2:] for line in lines if line.startswith(".subckt ro_bank "))


def body_connections(klt, gds, pins, folder):
    """Read body nets on the flattened bank while retaining device master provenance."""
    command = [
        klt,
        "extract",
        str(gds),
        "--deck",
        "gf180mcu",
        "--top",
        "ro_bank",
        "--pdk",
        "gf180mcuD",
        "--deck-option",
        "metal_top=11K",
        "--pins",
        ",".join(pins),
        "-o",
        str(folder / "extracted.spice"),
        "--format",
        "json",
    ]
    report = json.loads(subprocess.check_output(command, text=True))
    if report["status"] != "extracted" or report["unbiased_pmos_body_nets"]:
        raise ValueError(
            "The bank has an incomplete extraction or a floating PFET body"
        )
    counts = defaultdict(Counter)
    for device in report["devices"]:
        master = device["instance_path"][0]["cell"]
        counts[master][device["class"] + "_" + device["nets"]["b"]] += 1
    return dict(counts)


def verify(klt, folder):
    expected = json.loads((HERE / "evidence.json").read_text())
    gds = folder / "ro_bank.gds"
    mask = gzip.decompress((HERE / "ro_bank.gds.gz").read_bytes())
    if hashlib.sha256(mask).hexdigest() != expected["gds_sha256"]:
        raise ValueError("Bank mask digest changed")
    gds.write_bytes(mask)
    substrate = probe(gds, "isolated", None, check_domains=True)
    if substrate.pop("well_domains") != expected["well_domains"]:
        raise ValueError("Deep-well bias or device voltage class differs from the bank record")
    if substrate != expected["substrate"]:
        raise ValueError("Isolated bank pickup readback changed")
    if probe(gds, "bypassed", folder / "fault.gds") != expected["removed_wells"]:
        raise ValueError("The well-removal fault did not restore the common substrate")
    clearance = expected["router_pin_clearance"]
    layout = db.Layout()
    layout.read(str(gds))
    top = layout.top_cell()
    boxes = {pin: db.Box(*rect) for pin, rect in clearance["windows_nm"].items()}
    labels = {s.text.string: db.Point(s.text.x, s.text.y)
              for s in top.shapes(layout.layer(36, 10)).each() if s.is_text()}
    drawn = db.Region(top.begin_shapes_rec(layout.layer(36, 0)))
    if boxes.keys() != labels.keys() or len(boxes) != 22:
        raise ValueError("The mask and router socket pin names differ")
    for pin, box in boxes.items():
        if not box.contains(labels[pin]) or not (db.Region(box) - drawn).is_empty():
            raise ValueError(f"Missing Metal2 at the {pin} access window")
    window = landing.window(boxes.values(), top.bbox(), landing.tracks(), layout.dbu)
    view = landing.over_pins(gds, boxes.values(), window)
    if view["pins_with_dummy"] or any(view["window_under_dummy_um2"].values()):
        raise ValueError("Density fill overlaps the router landing clearance")
    if view["density_percent"] != clearance["density_percent"]:
        raise ValueError("Metal density changed after reserving the socket openings")
    ref = folder / "reference.spice"
    pins = reference(ref)
    bodies = body_connections(klt, gds, pins, folder)
    if bodies != expected["body_connections"]:
        raise ValueError(f"Extracted core or level-shifter body assignments changed: {bodies}")
    req = {"layout": {"file": str(gds), "top": "ro_bank", "deck": "gf180mcu",
                      "deck_options": {"metal_top": "11K"}, "declared_pins": pins},
           "reference": {"netlist": str(ref), "top": "ro_bank", "form": "subckt-call",
                         "deck": "gf180mcu", "device_map": {"nfet_05v0": "nfet", "pfet_05v0": "pfet"}},
           "options": {"flatten_layout": True, "flatten_reference": True, "combine_devices": False,
                       "anchor_top_level_pins": True, "compare_parameters": {"nfet": ["L", "W"], "pfet": ["L", "W"]}}}
    run = subprocess.run([klt, "lvs", "-", "--format", "json"], input=json.dumps(req),
                         stdout=subprocess.PIPE, text=True, check=True)
    result = json.loads(run.stdout)
    actual = {"status": result["status"], "counts": result["counts"]}
    if actual != expected["lvs"]:
        raise ValueError(f"Bank LVS differs: {actual}")
    print(json.dumps(actual, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--klt", default="klt")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as scratch:
        verify(args.klt, Path(scratch))
