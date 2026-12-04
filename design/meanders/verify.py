# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.14", "klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@b78864e82bb0f44e320554c1fc0114e31745fc61"]
# ///
"""Replay the meander and via-chain bank: regeneration, both DRC decks, LVS, fault controls
and the bus landing window over every pin."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import klayout.db as db

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import generate  # noqa: E402
from layout.klt import KLT, native_options, run, sha  # noqa: E402
from layout.selection import landing  # noqa: E402

BANK = generate.BANK
DENSITY_MIN_PCT = 30.0
RUNSET = Path("libs.tech") / "klayout" / "tech" / "lvs" / "gf180mcu.lvs"
DECKS = ("deck", "deck_file")
DECK_ROOT = "$PDK_ROOT"
DECK_VARS = {
    "metal_level": "5LM",
    "metal_top": "11K",
    "run_mode": "flat",
    "top_lvl_pins": "true",
}
CATEGORIES = 763


def drc(stream, pdk, categories, scratch):
    native = run(
        [
            "drc",
            f"{stream}.gds",
            "--deck",
            "gf180mcu",
            "--top",
            stream,
            *native_options(pdk),
            "--expect-rule-categories-file",
            str(categories),
            "-o",
            str(scratch / f"drc-native-{stream}.json"),
        ],
        cwd=HERE
    )
    curated = run(
        [
            "drc",
            f"{stream}.gds",
            "--deck",
            "gf180mcu",
            "--top",
            stream,
            "-o",
            str(scratch / f"drc-curated-{stream}.json"),
        ],
        cwd=HERE
    )
    declared = set(categories.read_text().splitlines())
    if (
        native["status"] != "clean"
        or native["violation_count"] != 0
        or set(native["coverage"]["rules_checked"]) != declared
        or len(declared) != CATEGORIES
    ):
        raise ValueError(f"{stream}: incomplete or failing native DRC")
    if curated["status"] != "clean" or curated["rule_counts"]:
        raise ValueError(f"{stream}: the curated deck reported findings")
    return {
        "native": {
            "status": native["status"],
            "violations": 0,
            "checked_categories": len(declared),
            "deck": native["provenance"]["deck"],
        },
        "curated": {"status": curated["status"], "rules": curated["rule_counts"]},
    }


def pins_of(reference, top):
    header = re.search(rf"^\.subckt\s+{top}\s+([^\n]*)", reference.read_text(), re.M)
    return header.group(1).split()


def summarise(result):
    return {
        "status": result["status"],
        "counts": result.get("counts"),
        "mismatches": result.get("category_counts"),
    }


def require_match(result, pins, top):
    # The hierarchy can prefix the terminal with the cell pin, e.g. F1|F1_468.
    paired = {
        (net["layout"].rsplit("|", 1)[-1], net["reference"])
        for net in result["net_correspondence"] if net["pin"]
    }
    counts = result["counts"]
    if (result["status"] != "match"
            or any(set(row.values()) != {row["reference"]} for row in counts.values())
            or paired != {(pin, pin) for pin in pins}):
        raise ValueError(f"{top}: unexpected LVS result {counts}, {sorted(paired)}")


def native_result(layout, top, reference, report, pdk):
    """Run the PDK LVS runset and return its full result."""
    request = {
        "engine": "klayout-runset",
        "layout": {"file": str(layout), "top": top},
        "reference": {"netlist": str(reference), "top": top, "form": "plain-element"},
        "deck_file": str(pdk / RUNSET),
        "deck_vars": DECK_VARS,
        "options": {"runset_timeout_s": 1800},
    }
    return run(["lvs", "-", "-o", report], request=request, codes=(0, 3), cwd=HERE)


def lvs(layout, top, reference, report, pdk, match):
    result = native_result(layout, top, reference, report, pdk)
    if match:
        require_match(result, pins_of(Path(reference), top), top)
    elif result["status"] != "mismatch":
        raise ValueError(f"{top}: expected a mismatch, got {result['status']}")
    return {
        **summarise(result),
        "checked_classes": result["coverage"]["checked"],
    }


def curated_lvs(layout, top, reference, report, *, match=True):
    """Compare all metal resistor classes on the 11K stack."""
    pins = pins_of(reference, top)
    classes = sorted(
        set(re.findall(r"^R\S+\s+\S+\s+\S+\s+(\S+)", reference.read_text(), re.M))
    )
    request = {
        "layout": {
            "file": str(layout),
            "top": top,
            "deck": "gf180mcu",
            "deck_options": {"metal_top": "11K"},
            "declared_pins": list(pins),
        },
        "reference": {
            "netlist": str(reference),
            "top": top,
            "form": "subckt-call",
            "deck": "gf180mcu",
        },
        "options": {
            "flatten_layout": True,
            "flatten_reference": True,
            "anchor_top_level_pins": True,
            "compare_parameters": {name: ["L", "W"] for name in classes},
        },
    }
    result = run(["lvs", "-", "-o", str(report)], request=request, codes=(0,) if match else (3,), cwd=HERE)
    if match:
        require_match(result, pins, top)
    elif result["status"] != "mismatch" or not result["error_count"]:
        raise ValueError(f"{top}: the fault failed to produce an LVS error")
    return summarise(result)


def subckt(text, name):
    match = re.search(rf"^\.subckt {name}\b.*?^\.ends", text, re.M | re.S)
    if not match:
        raise ValueError(f"No .subckt {name} in the reference")
    return match.group() + "\n"


def write(layout, path):
    options = db.SaveLayoutOptions()
    options.gds2_write_timestamps = False
    layout.write(str(path), options)
    return path


def cut(shapes, box):
    remainder = db.Region(shapes) - db.Region(box)
    shapes.clear()
    shapes.insert(remainder)


def open_turn(scratch, structures, code, turn):
    row = structures["codes"][str(code)]
    chain = structures["cells"][row["cell"]]
    ox, oy = generate.OFFSET
    point = db.Point(
        ox + generate.RUN + generate.PAD // 2,
        oy + turn * chain["pitch_nm"] + (chain["pitch_nm"] + chain["width_nm"]) // 2,
    )
    layout = db.Layout()
    layout.read(str(HERE / f"{BANK}.gds"))
    vias = layout.cell(row["cell"]).shapes(layout.layer(row["layer"], 0))
    matching = [shape for shape in vias.each() if shape.bbox().contains(point)]
    if len(matching) != 1:
        raise ValueError(f"Code {code} has {len(matching)} vias at turn {turn}")
    vias.erase(matching[0])
    return write(layout, scratch / f"bank-open-{code}.gds")


def fault_controls(scratch, reference, structures):
    """Deliberate opens and a short must fail the same LVS that the clean bank passes."""
    rows, cells = structures["codes"], structures["cells"]
    layout = db.Layout()
    layout.read(str(HERE / f"{BANK}.gds"))
    top = layout.top_cell()
    ox, oy = generate.OFFSET
    # Open: 200 nm removed from run 35 of code 466's Metal3 meander. The master is
    # duplicated so the replica at 472 stays intact.
    meander = cells["resmet_m3"]
    y = oy + 35 * meander["pitch_nm"]
    for inst in list(top.each_inst()):
        if (
            inst.cell.name == "resmet_m3"
            and inst.trans.disp.x == rows["466"]["slot"] * generate.SLOT[0]
        ):
            cell = inst.cell.dup()
            cell.name = "resmet_m3_open"
            trans = inst.trans
            top.erase(inst)
            top.insert(db.CellInstArray(cell.cell_index(), trans))
            break
    else:
        raise ValueError("code 466 is not placed")
    middle = ox + generate.RUN // 2
    gap = db.Box(middle - 100, y - 100, middle + 100, y + meander["width_nm"] + 100)
    cut(cell.shapes(layout.layer(42, 0)), gap)
    cut(cell.shapes(layout.layer(*generate.MARKERS[42])), gap)
    opened_stream = write(layout, scratch / "bank-open-meander.gds")
    # Short: a Metal2 strap joins the F2 and S2 pins of code 471.
    layout = db.Layout()
    layout.read(str(HERE / f"{BANK}.gds"))
    top = layout.top_cell()
    f2, s2 = (rows["471"]["pins"][t] for t in ("F2", "S2"))
    top.shapes(layout.layer(36, 0)).insert(db.Box(f2[2], 1400, s2[0], 1680))
    short_stream = write(layout, scratch / "bank-short.gds")
    faults = {
        "meander_open": ("lvs-bank-open-meander.json", opened_stream),
        "via_open": ("lvs-bank-open-via.json", open_turn(scratch, structures, 479, 40)),
        "via4_open": ("lvs-bank-open-via4.json", open_turn(scratch, structures, 481, 40)),
        "terminal_short": ("lvs-bank-short.json", short_stream),
    }
    return {
        name: curated_lvs(stream, BANK, reference, scratch / output, match=False)
        for name, (output, stream) in faults.items()
    }


def deck_control(scratch, pdk):
    """Check the isolated two-terminal top-metal resistor on the pinned runset."""
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell("t")
    d = generate.Pen(layout, top)
    for x0 in (0, 44440):
        for metal in (36, 42, 46, 81):
            d.box(metal, x0, 0, x0 + 440, 440)
        for via in (38, 40, 41):
            d.box(via, x0 + 90, 90, x0 + 350, 350)
    d.box(81, 440, 0, 30000, 440)
    d.box(81, 30000, 0, 44440, 440)
    d.box(generate.MARKERS[81], 1440, 0, 30000, 440)
    d.box(36, -3000, 80, 0, 360)
    d.box(36, 44440, 80, 47440, 360)
    d.label("A", -1500, 220)
    d.label("B", 45940, 220)
    reference = scratch / "deck-control.spice"
    reference.write_text(".subckt t A B\nR1 A B tm11k l=28.56u w=0.44u\n.ends\n")
    result = native_result(write(layout, scratch / "deck-control.gds"), "t", reference,
                           str(scratch / "lvs-deck-control.json"), pdk)
    # This runset reports a graph match despite losing BOTH external pins.
    # Keep the exact symptom visible and never accept it for a specimen.
    expected = {
        "nets": {"layout": 2, "reference": 2, "matched": 2},
        "devices": {"layout": 1, "reference": 1, "matched": 1},
        "pins": {"layout": 0, "reference": 2, "matched": 0},
    }
    if result["status"] != "match" or result["counts"] != expected or any(
        row["pin"] for row in result["net_correspondence"]
    ):
        raise ValueError(f"Isolated native MetalTop control changed: {result['counts']}")
    return {**summarise(result), "checked_classes": result["coverage"]["checked"]}


def landing_evidence(control, committed, structures):
    """Check the measured pin landings before and after trimming dummy metal."""
    declared = {
        f"{t}_{code}": db.Box(*structures["codes"][str(code)]["pins"][t])
        for code in structures["bank"]["placed_codes"]
        for t in generate.TERMINALS
    }
    if declared != landing.lef_pins(HERE / f"{BANK}.lef"):
        raise ValueError("the LEF pin rectangles differ from the generator's pin boxes")
    boxes = list(declared.values())
    track = landing.tracks()
    keepout = landing.window(boxes, db.Box(*structures["bank"]["outline_nm"]), track)
    before, after = (landing.over_pins(path, boxes, keepout) for path in (control, committed))
    return landing.clearance_evidence(before, after, boxes, keepout, track,
                                      dict.fromkeys(landing.METALS, DENSITY_MIN_PCT), expected_hits=24)


def check(pdk, scratch, control, categories):
    text = (HERE / f"{BANK}.spice").read_text()
    structures = json.loads((HERE / "structures.json").read_text())
    track = landing.tracks()
    cell_extent = db.Box(*structures["cell_extent_nm"])
    results = {"cells": {}, "bank": {}}
    for name in sorted(structures["cells"]):
        reference = scratch / f"{name}.spice"
        reference.write_text(subckt(text, name))
        native_matches = name not in {"resmet_m5", "vdaisy_v4"}
        cell_boxes = [
            db.Box(*structures["cells"][name]["pins"][t]["box_nm"])
            for t in generate.TERMINALS
        ]
        cell_keepout = landing.window(cell_boxes, cell_extent, track)
        cell_before = landing.over_pins(control / f"{name}.gds", cell_boxes, cell_keepout)
        cell_after = landing.over_pins(HERE / f"{name}.gds", cell_boxes, cell_keepout)
        low = {
            layer: pct
            for layer, pct in cell_after["density_percent"].items()
            if pct < DENSITY_MIN_PCT
        }
        if (
            cell_before["pins_with_dummy"] != len(cell_boxes)
            or cell_after["pins_with_dummy"]
            or any(cell_after["window_under_dummy_um2"].values())
            or low
        ):
            raise ValueError(
                f"{name}: standalone cell landing window {cell_after['pins_with_dummy']} covered, {low}"
            )
        results["cells"][name] = {
            **drc(name, pdk, categories, scratch),
            "lvs": lvs(
                HERE / f"{name}.gds",
                name,
                reference,
                str(scratch / f"lvs-{name}.json"),
                pdk,
                native_matches,
            ),
            "landing": cell_after,
        }
        if not native_matches:
            results["cells"][name]["curated_lvs"] = curated_lvs(
                HERE / f"{name}.gds",
                name,
                reference,
                str(scratch / f"lvs-{name}-curated.json"),
            )
    reference = HERE / f"{BANK}.spice"
    results["bank"] = {
        **drc(BANK, pdk, categories, scratch),
        "lvs": lvs(
            HERE / f"{BANK}.gds",
            BANK,
            reference,
            str(scratch / f"lvs-{BANK}.json"),
            pdk,
            False,
        ),
        "curated_lvs": curated_lvs(
            HERE / f"{BANK}.gds",
            BANK,
            reference,
            str(scratch / f"lvs-{BANK}-curated.json"),
        ),
        "faults": fault_controls(scratch, reference, structures),
        "landing": landing_evidence(
            control / f"{BANK}.gds", HERE / f"{BANK}.gds", structures
        ),
        "outline_nm": structures["bank"]["outline_nm"],
        "area_mm2": structures["bank"]["area_mm2"],
    }
    results["deck_control"] = deck_control(scratch, pdk)
    return results


def spelled(path, scratch):
    """An input path as the record spells it, so neither the worktree nor the tempdir
    reaches a recorded report: a committed input relative to the repository root, a
    scratch-built one by its bare name. Any other location is refused."""
    path = Path(path)
    if path.is_relative_to(scratch):
        return path.name
    return str(path.relative_to(HERE.parents[1]))


def deck_spelled(value, pdk):
    """A `deck` or `deck_file` leaf as the record spells it. klt names the curated deck
    without a path and writes the PDK's own as the file it ran, under the PDK verify.py
    was given: that file becomes `$PDK_ROOT/<variant>/<path under it>`, klt's token for
    a file under the install root it is passed as `--pdk-root`. Any other path is
    refused: it would name a deck this record cannot pin, by its host location."""
    if not value.startswith("/"):
        return value
    root, file = pdk.resolve(), Path(value).resolve()
    if not file.is_relative_to(root):
        raise ValueError(f"{value}: a deck outside the PDK at {root}")
    return f"{DECK_ROOT}/{root.name}/{file.relative_to(root)}"


def respell(node, pdk):
    """`node` with every `deck` / `deck_file` string leaf under it spelled stable, at any
    depth: a DRC report names its deck at the top level and again under `native_deck`,
    an LVS report at the top level and under `provenance.runset`."""
    if isinstance(node, dict):
        return {
            key: deck_spelled(value, pdk)
            if key in DECKS and isinstance(value, str)
            else respell(value, pdk)
            for key, value in node.items()
        }
    if isinstance(node, list):
        return [respell(item, pdk) for item in node]
    return node


def normalise(path, scratch, pdk):
    """Stabilise runset input and deck paths and omit the native DRC console log.

    Check KLT's serialisation before editing a report to preserve every other byte.
    """
    raw = path.read_bytes()
    report = json.loads(raw)
    recorded = respell(report, pdk)
    for key in ("layout", "reference"):
        if isinstance(report.get(key), str):
            recorded[key] = spelled(report[key], scratch)
    if path.name.startswith("drc-native-"):
        recorded.pop("deck_output", None)
    if recorded == report:
        return raw
    if (json.dumps(report, indent=2) + "\n").encode() != raw:
        raise ValueError(
            f"{path.name}: klt wrote it in a form json.dumps(indent=2) does not reproduce, "
            "so normalising it would rewrite other bytes as well"
        )
    return (json.dumps(recorded, indent=2) + "\n").encode()


def publish(results, scratch, record, pdk):
    """Record the normalised KLT reports and verification summary, or compare the
    summary on replay."""
    report = HERE / "verification.json"
    if record:
        for path in sorted(scratch.glob("drc-*.json")) + sorted(scratch.glob("lvs-*.json")):
            (HERE / path.name).write_bytes(normalise(path, scratch, pdk))
        report.write_text(json.dumps(results, indent=2, sort_keys=True) + "\n")
    elif json.loads(report.read_text()) != results:
        raise ValueError("The physical evidence differs from the recorded results")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdk", type=Path, required=True)
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    pdk = args.pdk.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        builds = []
        for i in range(2):
            builds.append(scratch / f"build{i}")
            builds[-1].mkdir()
            generate.generate(builds[-1])
        for produced in sorted(builds[0].iterdir()):
            fresh = produced.read_bytes()
            if (
                fresh != (builds[1] / produced.name).read_bytes()
                or fresh != (HERE / produced.name).read_bytes()
            ):
                raise ValueError(
                    f"{produced.name} differs from a fresh regeneration or from the committed "
                    "bytes. The committed streams are reproduced byte for byte on Linux only "
                    "(see README, Replay). Earlier streams matched on Linux arm64 and amd64. "
                    "On macOS arm64 their geometry matched but their GDS bytes differed."
                )
        control = scratch / "control"
        control.mkdir()
        generate.generate(control, trim=False)
        categories = scratch / "categories.txt"
        categories.write_text(
            subprocess.check_output(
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
        )
        results = check(pdk, scratch, control, categories)
        results["sha256"] = {
            path.name: sha(path)
            for path in sorted(HERE.iterdir())
            if path.suffix in (".gds", ".lef", ".spice")
            or path.name in ("structures.json", f"{BANK}.socket.json")
        }
        results["pdk"] = {
            "open_pdks": (pdk / "SOURCES").read_text().split()[1],
            "lvs_engine": "klayout-runset",
            "mixed_metal_lvs_deck": "gf180mcu",
            "mixed_metal_lvs_metal_top": "11K",
            "lvs_deck_vars": DECK_VARS,
        }
        publish(results, scratch, args.record, pdk)
    print(
        "Reproduced the streams byte for byte, clean DRC on both decks, the bank LVS match, "
        "the fault controls and every pin's landing window clear."
    )


if __name__ == "__main__":
    main()
