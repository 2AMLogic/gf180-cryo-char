# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.14", "klayout-tools==0.9.2"]
# ///
"""Replay the meander and via-chain bank: regeneration, both DRC decks, LVS, fault controls
and the bus landing window over every pin."""

import argparse
import hashlib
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
from layout.selection import landing  # noqa: E402

KLT = Path(sys.executable).with_name("klt")
BANK = generate.BANK
DENSITY_MIN_PCT = 30.0
RUNSET = Path("libs.tech") / "klayout" / "tech" / "lvs" / "gf180mcu.lvs"
DECK_VARS = {
    "metal_level": "5LM",
    "metal_top": "11K",
    "run_mode": "flat",
    "top_lvl_pins": "true",
}
CATEGORIES = 763


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(args, *, request=None, codes=(0,)):
    proc = subprocess.run(
        [KLT, *args, "--format", "json"],
        cwd=HERE,
        input=json.dumps(request) if request else None,
        capture_output=True,
        text=True,
    )
    if proc.returncode not in codes:
        raise RuntimeError(f"{args}: {proc.stdout[-900:]} {proc.stderr[-900:]}")
    return json.loads(proc.stdout)


def native_options(pdk):
    return [
        "--engine",
        "klayout",
        "--pdk",
        "gf180mcuD",
        "--pdk-root",
        str(pdk.parent),
        "--deck-var",
        "variant=D",
        "--deck-var",
        "decks=all",
        "--deck-var",
        "threads=1",
    ]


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
        ]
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
        ]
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


def lvs(layout, top, reference, report, pdk, match):
    """Run the PDK's own runset through klt; `match` is the required verdict."""
    request = {
        "engine": "klayout-runset",
        "layout": {"file": str(layout), "top": top},
        "reference": {"netlist": str(reference), "top": top, "form": "plain-element"},
        "deck_file": str(pdk / RUNSET),
        "deck_vars": DECK_VARS,
        "options": {"runset_timeout_s": 1800},
    }
    result = run(["lvs", "-", "-o", report], request=request, codes=(0, 3))
    counts = result["counts"]
    if match:
        # Hierarchical layout pins are named "<cell pin>|<net label>".
        pins = {
            (n["layout"].rsplit("|", 1)[-1], n["reference"])
            for n in result["net_correspondence"]
            if n["pin"]
        }
        if (
            result["status"] != "match"
            or any(set(counts[k].values()) != {counts[k]["reference"]} for k in counts)
            or pins != {(p, p) for p in pins_of(Path(reference), top)}
        ):
            raise ValueError(f"{top}: LVS did not match: {counts} {sorted(pins)}")
    elif result["status"] != "mismatch":
        raise ValueError(f"{top}: expected a mismatch, got {result['status']}")
    return {
        **summarise(result),
        "checked_classes": result["coverage"]["checked"],
    }


def curated_lvs(layout, top, reference, report, pins):
    """The curated deck for comparison: it reads no rm4 cards."""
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
    proc = subprocess.run(
        [KLT, "lvs", "-", "--format", "json", "-o", report],
        cwd=HERE,
        input=json.dumps(request),
        capture_output=True,
        text=True,
    )
    result = json.loads(proc.stdout or proc.stderr)
    if "error" in result:
        message = re.sub(r"/\S+", "<path>", result["error"]["message"])
        return {"status": "error", "message": message}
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


def fault_controls(scratch, pdk, reference, structures):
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
    # Open: the Via2 at turn 40 of code 479's chain.
    layout = db.Layout()
    layout.read(str(HERE / f"{BANK}.gds"))
    chain = cells["vdaisy_v2"]
    cell = layout.cell("vdaisy_v2")
    point = db.Point(
        ox + generate.RUN + generate.PAD // 2,
        oy
        + 40 * chain["pitch_nm"]
        + chain["width_nm"]
        + (chain["pitch_nm"] - chain["width_nm"]) // 2,
    )
    vias = cell.shapes(layout.layer(38, 0))
    for shape in list(vias.each()):
        if shape.bbox().contains(point):
            vias.erase(shape)
            break
    else:
        raise ValueError("turn 40 of code 479 has no via")
    via_stream = write(layout, scratch / "bank-open-via.gds")
    # Short: a Metal2 strap joins the F2 and S2 pins of code 471.
    layout = db.Layout()
    layout.read(str(HERE / f"{BANK}.gds"))
    top = layout.top_cell()
    f2, s2 = (rows["471"]["pins"][t] for t in ("F2", "S2"))
    top.shapes(layout.layer(36, 0)).insert(db.Box(f2[2], 1400, s2[0], 1680))
    short_stream = write(layout, scratch / "bank-short.gds")
    return {
        "meander_open": lvs(
            opened_stream,
            BANK,
            reference,
            str(scratch / "lvs-bank-open-meander.json"),
            pdk,
            False,
        ),
        "via_open": lvs(
            via_stream,
            BANK,
            reference,
            str(scratch / "lvs-bank-open-via.json"),
            pdk,
            False,
        ),
        "terminal_short": lvs(
            short_stream,
            BANK,
            reference,
            str(scratch / "lvs-bank-short.json"),
            pdk,
            False,
        ),
    }


def deck_control(scratch, pdk):
    """One top-metal resistor between two via stacks. The pinned runset leaves
    its terminals on isolated nets, which is why the MetalTop cells are cut;
    a match here means the cut can be lifted."""
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell("t")
    d = generate.Drawer(layout, top)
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
    return lvs(
        write(layout, scratch / "deck-control.gds"),
        "t",
        reference,
        str(scratch / "lvs-deck-control.json"),
        pdk,
        False,
    )


def over_pins(path, boxes, keepout=None):
    """Dummy metal over `boxes` (and under `keepout`, when given) and the metal
    density of the stream at `path`."""
    layout = db.Layout()
    layout.read(str(path))
    top = layout.top_cell()
    dummy = landing.dummy_regions(layout, top)
    hits, shares = landing.covered(boxes, dummy)
    view = {
        "pins_with_dummy": hits,
        "pin_coverage_pct": {
            layer: [round(min(v), 2), round(max(v), 2)] for layer, v in shares.items()
        },
        "density_percent": landing.density(layout, top),
        "dummy_um2": {
            layer: round(region.area() / 1e6, 3) for layer, region in dummy.items()
        },
    }
    if keepout is not None:
        view["window_under_dummy_um2"] = {
            layer: round((keepout & region).area() / 1e6, 3)
            for layer, region in dummy.items()
        }
    return view


def landing_evidence(control, committed, structures):
    """The bus landing window at every declared pin: dummy over 27 of 36 pins on the
    untrimmed control, 0 of 36 on the committed bank, and the metal density before and
    after the cut."""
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
    before, after = (over_pins(path, boxes, keepout) for path in (control, committed))
    removed = {
        layer: round(before["dummy_um2"][layer] - after["dummy_um2"][layer], 3)
        for layer in after["dummy_um2"]
    }
    if (
        before["pins_with_dummy"] != 27
        or after["pins_with_dummy"]
        or any(after["window_under_dummy_um2"].values())
    ):
        raise ValueError(f"the landing window is not clear at every pin: {after}")
    low = {
        layer: pct
        for layer, pct in after["density_percent"].items()
        if pct < DENSITY_MIN_PCT
    }
    if low:
        raise ValueError(f"the trim took a metal under its density bound: {low}")
    return {
        "clearance_nm": landing.clearance(track),
        "layers": [list(layer) for layer in landing.DUMMY_METALS],
        "pins": len(boxes),
        "window_um2": round(keepout.area() * 1e-6, 3),
        "removed_um2": removed,
        "untrimmed": before,
        "trimmed": after,
    }


def check(pdk, scratch, control, categories):
    text = (HERE / f"{BANK}.spice").read_text()
    structures = json.loads((HERE / "structures.json").read_text())
    track = landing.tracks()
    cell_extent = db.Box(*structures["cell_extent_nm"])
    results = {"cells": {}, "bank": {}}
    for name in sorted(structures["cells"]):
        reference = scratch / f"{name}.spice"
        reference.write_text(subckt(text, name))
        placed = any(
            row.get("cell") == name and row["status"] == "built"
            for row in structures["codes"].values()
        )
        cell_boxes = [
            db.Box(*structures["cells"][name]["pins"][t]["box_nm"])
            for t in generate.TERMINALS
        ]
        cell_keepout = landing.window(cell_boxes, cell_extent, track)
        cell_before = over_pins(control / f"{name}.gds", cell_boxes, cell_keepout)
        cell_after = over_pins(HERE / f"{name}.gds", cell_boxes, cell_keepout)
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
                placed,
            ),
            "landing": cell_after,
        }
        if not placed:
            results["cells"][name]["curated_lvs"] = curated_lvs(
                HERE / f"{name}.gds",
                name,
                reference,
                str(scratch / f"lvs-{name}-curated.json"),
                generate.TERMINALS,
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
            True,
        ),
        "curated_lvs": curated_lvs(
            HERE / f"{BANK}.gds",
            BANK,
            reference,
            str(scratch / f"lvs-{BANK}-curated.json"),
            pins_of(reference, BANK),
        ),
        "faults": fault_controls(scratch, pdk, reference, structures),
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


def normalise(path, scratch):
    """The bytes of the KLT report at `path` with the two input paths the runset
    engine records verbatim spelled stable. Every other byte is kept, which holds
    only while klt writes the way json.dumps(indent=2) does: a report it wrote any
    other way is refused, not rewritten. A report without those leaves, such as a DRC
    report or the curated deck's scoped objects, is returned as klt wrote it."""
    raw = path.read_bytes()
    report = json.loads(raw)
    leaves = {
        key: spelled(report[key], scratch)
        for key in ("layout", "reference")
        if isinstance(report.get(key), str)
    }
    if not leaves:
        return raw
    if (json.dumps(report, indent=2) + "\n").encode() != raw:
        raise ValueError(
            f"{path.name}: klt wrote it in a form json.dumps(indent=2) does not reproduce, "
            "so respelling its input paths would rewrite other bytes as well"
        )
    return (json.dumps(report | leaves, indent=2) + "\n").encode()


def publish(results, scratch, record):
    """Under --record, copy every KLT report from `scratch` into HERE next to the
    verification record, its input paths normalised; a replay compares the record
    and writes nothing."""
    report = HERE / "verification.json"
    if record:
        for path in sorted(scratch.glob("drc-*.json")) + sorted(scratch.glob("lvs-*.json")):
            (HERE / path.name).write_bytes(normalise(path, scratch))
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
                raise ValueError(f"{produced.name} differs from a fresh regeneration")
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
            "lvs_deck_vars": DECK_VARS,
        }
        publish(results, scratch, args.record)
    print(
        "Reproduced the streams byte for byte, clean DRC on both decks, the bank LVS match, "
        "the fault controls and every pin's landing window clear."
    )


if __name__ == "__main__":
    main()
