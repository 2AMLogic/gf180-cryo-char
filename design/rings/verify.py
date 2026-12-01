# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.14", "klayout-tools==0.9.2"]
# ///
"""Replay transistor LVS, physical feedback faults, extraction, and both DRC decks."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import klayout.db as db
from generate import HERE, LIBRARIES, PUBLIC, inputs

sys.path.insert(0, str(HERE.parents[1]))
from layout.klt import KLT, native_options, run, sha  # noqa: E402


def lvs(family, gds, fault=False):
    name = "ro_" + family
    req = {
        "layout": {
            "file": str(gds),
            "deck": "gf180mcu",
            "top": name,
            "deck_options": {"metal_top": "11K"},
            "declared_pins": PUBLIC,
        },
        "reference": {
            "netlist": str(HERE / (name + ".spice")),
            "top": name,
            "form": "subckt-call",
            "deck": "gf180mcu",
        },
        "options": {
            "flatten_layout": True,
            "flatten_reference": True,
            "combine_devices": False,
            "anchor_top_level_pins": True,
            "compare_parameters": {"nfet": ["L", "W"], "pfet": ["L", "W"]},
        },
        "portable_paths": True,
    }
    if family != "12t":
        # The 5 V library wrappers use the 6 V MOS model cards. The layout
        # deck recognizes their physical N/P classes and compares each W/L.
        req["reference"]["device_map"] = {"nfet_05v0": "nfet", "pfet_05v0": "pfet"}
    report = run(["lvs", "-"], request=req, codes=(3,) if fault else (0,), cwd=HERE)
    counts = report["counts"]
    if fault:
        if report["status"] != "mismatch" or (
            counts["nets"]["layout"],
            counts["nets"]["reference"],
        ) != (150, 149):
            raise ValueError(f"{name}: feedback open escaped LVS: {counts}")
    else:
        for key, expected in (("nets", 149), ("devices", 292), ("pins", 4)):
            if set(counts[key].values()) != {expected}:
                raise ValueError(f"{name}: incomplete transistor LVS: {counts}")
        pairs = {
            (n["layout"].casefold(), n["reference"].casefold())
            for n in report["net_correspondence"]
            if n["pin"]
        }
        if report["status"] != "match" or pairs != {(n, n) for n in PUBLIC}:
            raise ValueError(f"{name}: public pin correspondence differs: {pairs}")
    return counts


def cut_feedback(gds, dest):
    layout = db.Layout()
    layout.read(str(gds))
    shapes = layout.top_cell().shapes(layout.layer(46, 0))
    vertical = max(
        (s.bbox() for s in shapes.each() if s.is_box()), key=lambda box: box.height()
    )
    if vertical.width() != 400 or vertical.height() <= 30000:
        raise ValueError("The long Metal4 feedback track is missing")
    center = vertical.center()
    gap = db.Region(
        db.Box(center.x - 500, center.y - 500, center.x + 500, center.y + 500)
    )
    remainder = db.Region(shapes) - gap
    shapes.clear()
    shapes.insert(remainder)
    layout.write(str(dest))


def library_curated_control(pdk):
    library = LIBRARIES["12t"]
    source = inputs(pdk, "12t")["gds"]
    counts = Counter()
    for name, qty in (("inv_1", 142), ("nand2_1", 1), ("buf_1", 1)):
        r = run(
            ["drc", source, "--deck", "gf180mcu", "--top", library + "__" + name],
            codes=(3,),
            cwd=HERE,
        )
        for rule in ("nplus.enclosing.comp.1", "pplus.space.ncomp.1"):
            counts[rule] += qty * r["rule_counts"][rule]
    return dict(counts)


def canonical_netlist(text):
    """Reduce a klt PEX netlist to its topology and element values.

    Anonymous nets, terminal nodes and instance names are the engine's own counters, so
    each node is resolved by the device terminals it attaches to, as klt's
    `netlist_normalized_sha256` does; the parasitic R and C elements that hash leaves
    out are resolved the same way and compared as a multiset.
    """
    statements = []
    for line in text.splitlines():
        if line.startswith("*") or not line.strip():
            continue
        if line.startswith("+"):
            statements[-1] += " " + line[1:]
        else:
            statements.append(line.strip())
    attachments, devices, elements, other = {}, [], Counter(), []
    for statement in statements:
        if not statement.startswith("X$"):
            continue
        tokens = statement.split()
        nodes, index = tokens[1:5], len(devices)
        for pin, node in enumerate(nodes):
            attachments.setdefault(node, set()).add((index, pin))
            if "__t" in node:
                attachments.setdefault(node.split("__t")[0], set()).add((index, pin))
        devices.append((nodes, tuple(tokens[5:])))

    def canonical(node):
        if "__t" in node:
            return ("pin", tuple(sorted(attachments.get(node, ()))))
        if node.startswith("\\$"):
            return ("net", tuple(sorted(attachments.get(node, ()))))
        return node

    devices = [(tuple(map(canonical, nodes)), body) for nodes, body in devices]
    for statement in statements:
        if statement.startswith("X$"):
            continue
        tokens = statement.split()
        if tokens[0][0] in "RC" and len(tokens) == 4:
            pair = tuple(sorted(map(canonical, tokens[1:3]), key=repr))
            elements[(tokens[0][0], pair, tokens[3])] += 1
        else:
            other.append(statement)
    return {"devices": devices, "elements": elements, "other": other}


def check(family, pdk, categories, scratch, library_control):
    name = "ro_" + family
    stem = HERE / name
    gds = stem.with_suffix(".gds")
    counts = lvs(family, gds)
    opened = scratch / (name + "-open.gds")
    cut_feedback(gds, opened)
    open_counts = lvs(family, opened, fault=True)
    pex = scratch / (name + ".spice")
    ext = run(
        [
            "extract",
            gds,
            "--deck",
            "gf180mcu",
            "--top",
            name,
            "--pdk",
            "gf180mcuD",
            "--pdk-root",
            pdk.parent,
            "--deck-option",
            "metal_top=11K",
            "--pins",
            ",".join(PUBLIC),
            "--parasitics",
            "-o",
            pex,
        ],
        cwd=HERE
    )
    simulated = canonical_netlist(stem.with_suffix(".pex.spice").read_text())
    fresh = canonical_netlist(pex.read_text())
    if fresh != simulated:
        stale = [part for part in fresh if fresh[part] != simulated[part]]
        raise ValueError(
            f"{name}: the simulated netlist differs from fresh extraction: {', '.join(stale)}"
        )
    bodies = Counter((d["class"], d["nets"]["b"]) for d in ext["devices"])
    if bodies != {("nfet", "vss"): 146, ("pfet", "vro"): 146}:
        raise ValueError(f"{name}: unexpected transistor bodies: {bodies}")
    curated = run(
        ["drc", gds, "--deck", "gf180mcu", "--top", name],
        codes=(3,) if family == "12t" else (0,),
        cwd=HERE,
    )
    if curated["rule_counts"] != (library_control if family == "12t" else {}):
        raise ValueError(f"{name}: the curated deck reported additional findings")
    native = run(
        [
            "drc",
            gds,
            "--deck",
            "gf180mcu",
            "--top",
            name,
            *native_options(pdk),
            "--expect-rule-categories-file",
            categories,
        ],
        cwd=HERE
    )
    declared = set(categories.read_text().splitlines())
    if (
        native["status"] != "clean"
        or native["violation_count"] != 0
        or set(native["coverage"]["rules_checked"]) != declared
        or len(declared) != 763
    ):
        raise ValueError(f"{name}: incomplete native DRC")
    layout = db.Layout()
    layout.read(str(gds))
    ports = {}
    for layer in (36, 42):
        for shape in layout.top_cell().shapes(layout.layer(layer, 10)).each():
            if shape.is_text():
                port = shape.text
                ports[port.string] = {"layer": layer, "x_nm": port.x, "y_nm": port.y}
    if set(ports) != set(PUBLIC):
        raise ValueError(f"{name}: incorrect integration ports")
    return {
        "gds_sha256": sha(gds),
        "reference_sha256": sha(stem.with_suffix(".spice")),
        "pex_sha256": sha(stem.with_suffix(".pex.spice")),
        "bounding_box_nm": str(layout.top_cell().bbox()),
        "port_centres": ports,
        "lvs": counts,
        "feedback_open_lvs": open_counts,
        "body_connections": {"nfet_body_vss": 146, "pfet_body_vro": 146},
        "parasitics": {
            k: ext["parasitics"][k]
            for k in (
                "r_count",
                "c_count",
                "cc_count",
                "total_capacitance_ff",
                "total_coupling_capacitance_ff",
            )
        },
        "native": {
            "status": native["status"],
            "violations": 0,
            "checked_categories": len(declared),
            "deck": native["provenance"]["deck"],
        },
        "curated": {"status": curated["status"], "rules": curated["rule_counts"]},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdk", type=Path, required=True)
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    pdk = args.pdk.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        categories = scratch / "categories.txt"
        cats = subprocess.check_output(
            [
                KLT,
                "drc",
                "--deck",
                "gf180mcu",
                *native_options(pdk),
                "--list-rule-categories",
            ],
            text=True,
        )
        categories.write_text(cats)
        control = library_curated_control(pdk)
        results = {f: check(f, pdk, categories, scratch, control) for f in LIBRARIES}
    report = HERE / "verification.json"
    if args.record:
        report.write_text(json.dumps(results, indent=2) + "\n")
    elif json.loads(report.read_text()) != results:
        raise ValueError("The physical evidence differs from the recorded results")
    print(
        "Reproduced three transistor LVS matches, three feedback opens, three PEX views and all DRC results."
    )


if __name__ == "__main__":
    main()
