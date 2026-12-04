"""Replay named-pin LVS and the isolated-return fault on the assembled bank."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[3]
sys.path.insert(0, str(HERE.parent))
from probe import probe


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


def verify(klt, folder):
    expected = json.loads((HERE / "evidence.json").read_text())
    gds = folder / "ro_bank.gds"
    mask = gzip.decompress((HERE / "ro_bank.gds.gz").read_bytes())
    if hashlib.sha256(mask).hexdigest() != expected["gds_sha256"]:
        raise ValueError("Bank mask digest changed")
    gds.write_bytes(mask)
    if probe(gds, "isolated", None) != expected["substrate"]:
        raise ValueError("Isolated bank pickup readback changed")
    if probe(gds, "bypassed", folder / "fault.gds") != expected["removed_wells"]:
        raise ValueError("The well-removal fault did not restore the common substrate")
    ref = folder / "reference.spice"
    pins = reference(ref)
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
