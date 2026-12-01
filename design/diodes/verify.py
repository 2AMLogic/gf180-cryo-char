# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.14", "klayout-tools==0.9.2"]
# ///
"""Replay the area-diode generator, then repeat extraction, LVS and both DRC decks."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.request import urlopen

import klayout.db as db

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from generate import (
    BANK,
    CODES,
    FILL_SHA256,
    FILL_SOURCE,
    bank_ports,
    specimens,
    terminals,
)  # noqa: E402

sys.path.insert(0, str(HERE.parents[1]))
from layout.selection import landing  # noqa: E402

KLT = Path(sys.executable).with_name("klt")
# KLT resolves the pinned PDK from this environment, so every report it
# writes names the deck as $PDK_ROOT/... instead of a host path.
PDK_ENV = None
PDK_ROOT = None
RECORD = False
CLASSES = {"diode_nd2ps_06v0": (445, 450), "diode_pd2nw_06v0": (446, 451)}
STREAMS = ("gds", "spice", "fill.json")
LABELS = (34, 36, 42, 46, 81)
JUNCTION = {"area_um2": 1600.0, "perimeter_um": 160.0}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(args, *, request=None, codes=(0,)):
    proc = subprocess.run(
        [KLT, *args, "--format", "json"],
        cwd=HERE,
        env=PDK_ENV,
        input=json.dumps(request) if request else None,
        capture_output=True,
        text=True,
    )
    if proc.returncode not in codes:
        raise RuntimeError(f"{args}: {proc.stdout[-900:]} {proc.stderr[-900:]}")
    return json.loads(proc.stdout)


def native_options():
    return [
        "--engine",
        "klayout",
        "--pdk",
        "gf180mcuD",
        "--deck-var",
        "variant=D",
        "--deck-var",
        "decks=all",
        "--deck-var",
        "threads=1",
    ]


def categories(scratch):
    listed = subprocess.check_output(
        [KLT, "drc", "--deck", "gf180mcu", *native_options(), "--list-rule-categories"],
        text=True,
        env=PDK_ENV,
    )
    path = scratch / "categories.txt"
    path.write_text(listed)
    names = listed.splitlines()
    if len(names) != 763 or len(set(names)) != 763:
        raise ValueError(f"The native deck lists {len(names)} rule categories")
    return path, names


def regenerate(pdk, scratch, fill, cut=(), bank_only=False, trim=True):
    """Run the generator into a scratch directory and return its output and summary;
    `trim=False` leaves the fill over the pins, the untrimmed control for the landing check."""
    out = scratch / (
        "control" if not trim else "cut-" + "-".join(map(str, cut)) if cut else "replay"
    )
    command = [
        "uv",
        "run",
        "--script",
        str(HERE / "generate.py"),
        "--pdk",
        str(pdk),
        "--out",
        str(out),
        "--fill-script",
        str(fill),
    ]
    for code in cut:
        command += ["--cut", str(code)]
    if bank_only:
        command.append("--bank-only")
    if not trim:
        command.append("--no-trim")
    proc = subprocess.run(command, capture_output=True, text=True)
    summary = [
        line for line in proc.stdout.splitlines() if line.startswith("GEOMETRY ")
    ]
    if proc.returncode != 0 or len(summary) != 1:
        raise RuntimeError(f"generate.py failed: {proc.stderr[-1500:]}")
    return out, json.loads(summary[0][len("GEOMETRY ") :])


def compare_streams(replay):
    """Every committed stream must be the generator's output byte for byte."""
    compared = []
    for name in (BANK, *(f"area_diode_{code}" for code in CODES)):
        for extension in STREAMS:
            mine, fresh = HERE / f"{name}.{extension}", replay / f"{name}.{extension}"
            if mine.read_bytes() != fresh.read_bytes():
                raise ValueError(f"{mine.name} differs from a fresh regeneration")
            compared.append(mine.name)
    socket = HERE / f"{BANK}.socket.json"
    if socket.read_bytes() != (replay / socket.name).read_bytes():
        raise ValueError(f"{socket.name} differs from a fresh regeneration")
    return compared + [socket.name]


def over_pins(path, boxes, keepout=None):
    """Dummy metal over `boxes` (and under `keepout`, when given) and the metal density of the
    stream at `path`."""
    layout = db.Layout()
    layout.read(str(path))
    top = layout.top_cell()
    dummy = landing.dummy_regions(layout, top)
    hits, shares = landing.covered(boxes, dummy)
    view = {
        "pins_with_dummy": hits,
        "pin_coverage_pct": {layer: [round(min(v), 2), round(max(v), 2)]
                             for layer, v in shares.items()},
        "density_percent": landing.density(layout, top),
        "dummy_um2": {layer: round(region.area() / 1e6, 3) for layer, region in dummy.items()},
    }
    if keepout is not None:
        view["window_under_dummy_um2"] = {layer: round((keepout & region).area() / 1e6, 3)
                                          for layer, region in dummy.items()}
    return view


def bounds(name):
    """Each layer's density bound, from the stream's fill receipt."""
    receipt = json.loads((HERE / f"{name}.fill.json").read_text())
    return {row["name"]: row["bound"] for row in receipt["layers"]}


def landing_evidence(control, name, pads, track, limits):
    """The bus landing window at every declared pin pad of the stream `name`: dummy over
    every pad on the untrimmed control, none on the committed stream, the window clear of
    dummy, and the metal density before and after the cut against the fill's bounds. The
    bank's pads must also be what its LEF abstract declares."""
    boxes = [db.Box(*at) for at in pads.values()]
    layout = db.Layout()
    layout.read(str(HERE / f"{name}.gds"))
    outline = layout.top_cell().bbox()
    if name == BANK:
        first = {}
        for pin, at in pads.items():
            first.setdefault(pin, db.Box(*at))
        if first != landing.lef_pins(HERE / f"{BANK}.lef"):
            raise ValueError("The LEF pin rectangles differ from the generator's declared pads")
    keepout = landing.window(boxes, outline, track)
    before, after = (over_pins(path, boxes, keepout) for path in (control, HERE / f"{name}.gds"))
    removed = {layer: round(before["dummy_um2"][layer] - after["dummy_um2"][layer], 3)
               for layer in after["dummy_um2"]}
    if (before["pins_with_dummy"] != len(boxes) or after["pins_with_dummy"]
            or any(after["window_under_dummy_um2"].values())):
        raise ValueError(f"{name}: the landing window is not clear at every pin: {after}")
    low = {layer: pct for layer, pct in after["density_percent"].items() if pct < limits[layer]}
    if low:
        raise ValueError(f"{name}: the trim took a metal under its density bound: {low}")
    return {"clearance_nm": landing.clearance(track),
            "layers": [list(layer) for layer in landing.DUMMY_METALS], "pins": len(boxes),
            "window_um2": round(keepout.area() * 1e-6, 3), "removed_um2": removed,
            "untrimmed": before, "trimmed": after}


def device_classes(codes):
    return [
        name
        for name, members in CLASSES.items()
        if any(code in members for code in codes)
    ]


def terminal_of(pin, specs):
    """The bank terminal a DUT pin sits on: pair 1 is the anode, pair 2 the cathode."""
    if "_" not in pin:
        return pin
    code = int(pin.split("_")[1])
    anode, cathode = terminals(code, specs[code]["device"])
    return anode if pin.startswith("F1") else cathode


def lvs(gds, top, reference, pins, classes, codes=(0,)):
    request = {
        "layout": {
            "file": str(gds),
            "deck": "gf180mcu",
            "top": top,
            "deck_options": {"metal_top": "11K"},
            "declared_pins": pins,
            "rename_declared_pins": True,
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
            "combine_devices": False,
            "anchor_top_level_pins": True,
            "compare_parameters": {name: ["A", "P"] for name in classes},
        },
        "portable_paths": True,
    }
    report = run(["lvs", "-"], request=request, codes=codes)
    anchored = {
        (entry["layout"], tuple(entry["reference"].split("|")))
        for entry in report["net_correspondence"]
        if entry["pin"]
    }
    return report, anchored, request


def extract(gds, top, netlist):
    """Extract one stream; the report names the netlist path as given."""
    return run(
        [
            "extract",
            gds,
            "--deck",
            "gf180mcu",
            "--top",
            top,
            "--pdk",
            "gf180mcuD",
            "--deck-option",
            "metal_top=11K",
            "-o",
            netlist,
        ]
    )


def both_decks(gds, top, pdk, categories_file, declared):
    curated = run(["drc", gds, "--deck", "gf180mcu", "--top", top], codes=(0, 3))
    native = run(
        [
            "drc",
            gds,
            "--deck",
            "gf180mcu",
            "--top",
            top,
            *native_options(),
            "--expect-rule-categories-file",
            categories_file,
        ],
        codes=(0, 3),
    )
    if (
        curated["status"] != "clean"
        or curated["violation_count"] != 0
        or curated["rule_counts"]
    ):
        raise ValueError(f"{top}: the curated deck reported {curated['rule_counts']}")
    checked = native["coverage"]["rules_checked"]
    if (
        native["status"] != "clean"
        or native["violation_count"] != 0
        or len(checked) != len(declared)
        or set(checked) != set(declared)
    ):
        raise ValueError(f"{top}: the native deck reported {native['rule_counts']}")
    return {
        "curated": {"status": curated["status"], "rules": curated["rule_counts"]},
        "native": {
            "status": native["status"],
            "violations": 0,
            "checked_categories": len(checked),
            "klt": native["provenance"]["klt_version"],
            "klayout": native["provenance"]["klayout_version"],
            "pdk": native["provenance"]["pdk"]["version"],
            "deck": native["provenance"]["deck"]["content_hash"],
        },
    }, native


def labels(layout, top):
    """Every pin label of a stream, flattened, with its layer and centre."""
    found = {}
    for layer in LABELS:
        index = layout.find_layer(layer, 10)
        if index is None:
            continue
        for item in db.RecursiveShapeIterator(layout, top, index).each():
            shape = item.shape()
            if shape.is_text():
                at = item.trans() * db.Point(shape.text.x, shape.text.y)
                found.setdefault(shape.text.string, set()).add((layer, at.x, at.y))
    return found


def junctions(report, classes):
    """Every extracted diode must carry the map's 40 × 40 um junction."""
    counts = {}
    for device in report["devices"]:
        if device["params"] != JUNCTION or device["class"] not in classes:
            raise ValueError(f"Unexpected extracted junction {device}")
        counts[device["class"]] = counts.get(device["class"], 0) + 1
    if set(counts) != set(classes) or report["status"] != "extracted":
        raise ValueError(f"Unexpected extracted devices {report['device_counts']}")
    return counts


def matched(report, anchored, nets, devices, pins):
    counts = report["counts"]
    if (
        report["status"] != "match"
        or any(
            set(counts[key].values()) != {size}
            for key, size in (("nets", nets), ("devices", devices), ("pins", len(pins)))
        )
        or {name for name, _ in anchored} != set(pins)
    ):
        raise ValueError(
            f"Incomplete LVS: {counts} {sorted(anchored)} "
            f"{[(n['layout'], n['reference'], n['pin']) for n in report['net_correspondence']]} "
            f"{report.get('pin_set_difference')} {report.get('warnings')}"
        )
    return counts


def check_cell(code, summary, pdk, categories_file, declared, scratch):
    name = f"area_diode_{code}"
    gds = HERE / f"{name}.gds"
    classes = device_classes([code])
    pins = sorted(summary["pins"])
    report, anchored, _ = lvs(gds, name, HERE / f"{name}.spice", pins, classes)
    counts = matched(report, anchored, len(pins), 5, pins)
    if anchored != {(pin, (pin,)) for pin in pins}:
        raise ValueError(f"{name}: pin correspondence differs {anchored}")
    drawn = extract(gds, name, scratch / f"{name}.spice")
    if (
        junctions(drawn, classes) != {c: 5 for c in classes}
        or drawn["merged_net_labels"]
    ):
        raise ValueError(f"{name}: extracted {drawn['device_counts']}")
    layout = db.Layout()
    layout.read(str(gds))
    top = layout.top_cell()
    expected = {pin: {(layer, x, y)} for pin, (layer, x, y) in summary["pins"].items()}
    if (
        top.name != name
        or top.bbox() != db.Box(*summary["outline_nm"])
        or labels(layout, top) != expected
    ):
        raise ValueError(f"{name}: outline or pins differ from the generator")
    decks, native = both_decks(gds, name, pdk, categories_file, declared)
    fill = json.loads((HERE / f"{name}.fill.json").read_text())
    if not fill["all_pass"]:
        raise ValueError(f"{name}: density fill misses a bound")
    return {
        "gds_sha256": sha(gds),
        "reference_sha256": sha(HERE / f"{name}.spice"),
        "fill_sha256": sha(HERE / f"{name}.fill.json"),
        "outline_nm": summary["outline_nm"],
        "area_um2": summary["area_um2"],
        "junction": {
            "class": classes[0],
            "count": 5,
            **JUNCTION,
            "total_area_um2": 5 * JUNCTION["area_um2"],
            "total_perimeter_um": 5 * JUNCTION["perimeter_um"],
        },
        "pins": {
            pin: dict(zip(("layer", "x_nm", "y_nm"), at))
            for pin, at in summary["pins"].items()
        },
        "lvs": counts,
        "density": {row["name"]: row["total_pct"] for row in fill["layers"]},
        **decks,
    }, native


def check_bank(summary, specs, pdk, categories_file, declared, scratch):
    bank, gds = summary["bank"], HERE / f"{BANK}.gds"
    ports = bank_ports(specs)
    buses = sorted(set(bank["pins"]) - set(ports))
    report, anchored, request = lvs(gds, BANK, HERE / f"{BANK}.spice", ports, CLASSES)
    counts = matched(report, anchored, 7, 20, ports)
    drawn = extract(gds, BANK, f"{BANK}.extracted.spice")
    if (
        junctions(drawn, CLASSES) != {name: 10 for name in CLASSES}
        or drawn["net_count"] != 7
    ):
        raise ValueError(
            f"{BANK}: extracted {drawn['device_counts']} on {drawn['net_count']} nets"
        )
    # Every DUT pin must sit on its terminal's net.
    expected = {}
    for pin in buses:
        expected.setdefault(terminal_of(pin, specs), []).append(pin)
    nets = {
        terminal: sorted([terminal, *members]) for terminal, members in expected.items()
    }
    if sorted(nets.values()) != sorted(
        sorted(entry["labels"]) for entry in drawn["merged_net_labels"]
    ):
        raise ValueError(
            f"{BANK}: a DUT pin left its terminal: {drawn['merged_net_labels']}"
        )
    layout = db.Layout()
    layout.read(str(gds))
    top = layout.top_cell()
    placed = {
        int(instance.cell.name.rsplit("_", 1)[1]): [
            instance.trans.disp.x,
            instance.trans.disp.y,
        ]
        for instance in top.each_inst()
        if instance.cell.name.startswith("area_diode_")
        and "__" not in instance.cell.name
    }
    expected_labels = {pin: {tuple(at)} for pin, at in bank["pins"].items()}
    for code, (x, y) in bank["placements_nm"].items():
        for pin, (layer, px, py) in summary["cells"][code]["pins"].items():
            expected_labels.setdefault(pin, set()).add((layer, px + x, py + y))
    if (
        top.bbox() != db.Box(*bank["outline_nm"])
        or placed != {int(code): at for code, at in bank["placements_nm"].items()}
        or labels(layout, top) != expected_labels
    ):
        raise ValueError(
            f"{BANK}: outline, placements or pins differ from the generator"
        )
    # The socket descriptor and the LEF abstract are the integrator's view.
    socket = HERE / f"{BANK}.socket.json"
    descriptor = json.loads(socket.read_text())
    if descriptor["outline"] != dict(
        zip(("x0", "y0", "x1", "y1"), (v / 1000 for v in bank["outline_nm"]))
    ) or {p["name"]: (p["layer"], p["x"], p["y"]) for p in descriptor["pins"]} != {
        pin: ([36, 10], x / 1000, y / 1000) for pin, (_, x, y) in bank["pins"].items()
    }:
        raise ValueError(f"{socket.name} differs from the generator's pins")
    checked = run(["socket-check", gds, "--socket", socket, "--top", BANK])
    if checked["status"] != "pass":
        raise ValueError(f"socket check {checked['status']}: {checked['checks']}")
    lef = scratch / f"{BANK}.lef"
    abstract = run(
        [
            "lef-abstract",
            gds,
            "--socket",
            socket,
            "--macro-name",
            BANK,
            "--cell-library",
            "gf180mcu_fd_sc_mcu7t5v0",
            "--pdk",
            "gf180mcuD",
            "--top",
            BANK,
            "--symmetry",
            "X Y",
            "-o",
            lef,
        ]
    )
    if (
        abstract["pin_count"] != len(bank["pins"])
        or abstract["unroutable_pins"]
        or abstract["self_check"]["status"] != "pass"
    ):
        raise ValueError(
            f"the LEF abstract covers {abstract['pin_count']} pins: {abstract['self_check']}"
        )
    committed = HERE / f"{BANK}.lef"
    if RECORD:
        committed.write_bytes(lef.read_bytes())
    if lef.read_bytes() != committed.read_bytes():
        raise ValueError("the committed abstract differs from a fresh one")
    decks, native = both_decks(gds, BANK, pdk, categories_file, declared)
    fill = json.loads((HERE / f"{BANK}.fill.json").read_text())
    if not fill["all_pass"]:
        raise ValueError(f"{BANK}: density fill misses a bound")
    return (
        {
            "gds_sha256": sha(gds),
            "reference_sha256": sha(HERE / f"{BANK}.spice"),
            "extracted_sha256": sha(HERE / f"{BANK}.extracted.spice"),
            "socket_sha256": sha(socket),
            "lef_sha256": sha(HERE / f"{BANK}.lef"),
            "fill_sha256": sha(HERE / f"{BANK}.fill.json"),
            "outline_nm": bank["outline_nm"],
            "area_um2": bank["area_um2"],
            "placements_nm": bank["placements_nm"],
            "junctions": {name: 10 for name in CLASSES},
            "terminals": ports,
            "pin_nets": nets,
            "pins": {
                pin: dict(zip(("layer", "x_nm", "y_nm"), at))
                for pin, at in bank["pins"].items()
            },
            "abstract_pins": abstract["pin_count"],
            "lvs": counts,
            "density": {row["name"]: row["total_pct"] for row in fill["layers"]},
            **decks,
        },
        native,
        drawn,
        report,
        request,
    )


def check_cut(code, specs, pdk, categories_file, declared, scratch, fill):
    """A cut code removes its own placement and leaves the bank clean and matched."""
    replay, summary = regenerate(pdk, scratch, fill, cut=(code,), bank_only=True)
    summary = summary["bank"]
    pins = sorted(summary["pins"])
    ports = bank_ports(specs, cut={code})
    report, anchored, _ = lvs(
        replay / f"{BANK}.gds", BANK, replay / f"{BANK}.spice", ports, CLASSES
    )
    counts = matched(report, anchored, len(ports), 15, ports)
    if set(summary["placements_nm"]) != {str(c) for c in CODES if c != code} or any(
        f"_{code}" in pin for pin in pins
    ):
        raise ValueError(f"{BANK} without {code}: {sorted(pins)}")
    decks, _ = both_decks(replay / f"{BANK}.gds", BANK, pdk, categories_file, declared)
    return {
        "outline_nm": summary["outline_nm"],
        "area_um2": summary["area_um2"],
        "lvs": counts,
        **decks,
    }


def severed_strap(scratch, ports):
    """Cutting one junction's cathode stub must surface as an eighth net."""
    layout = db.Layout()
    layout.read(str(HERE / f"{BANK}.gds"))
    shapes = layout.cell("area_diode_445").shapes(layout.layer(34, 0))
    stubs = sorted(
        (s for s in shapes.each() if s.is_box() and s.box.width() == 2000),
        key=lambda s: s.box.left,
    )
    if len(stubs) != 5:
        raise ValueError(
            f"Expected five plate stubs in area_diode_445, found {len(stubs)}"
        )
    shapes.erase(stubs[2])
    severed = scratch / "severed.gds"
    layout.write(str(severed))
    report, _, _ = lvs(
        severed, BANK, HERE / f"{BANK}.spice", ports, CLASSES, codes=(3,)
    )
    counts = report["counts"]
    if report["status"] != "mismatch" or (
        counts["nets"]["layout"],
        counts["nets"]["reference"],
    ) != (8, 7):
        raise ValueError(f"The severed cathode strap escaped LVS: {counts}")
    return counts


# Neither survives a replay and neither is evidence: the wall clock KLT took, and the
# other PDK roots it searched, which depend on where the host installed the PDK.
VOLATILE = (("timing",), ("provenance", "pdk", "ambiguous_sources"))


def without(payload, path):
    """A copy of a JSON object minus the value at `path`, a tuple of nested keys."""
    if len(path) == 1:
        return {k: v for k, v in payload.items() if k != path[0]}
    return {
        k: without(v, path[1:]) if k == path[0] and isinstance(v, dict) else v
        for k, v in payload.items()
    }


def relative(request):
    """The LVS request as sent, its two streams spelled relative to this directory.
    A stream from anywhere else, such as a scratch directory, is refused."""

    def under_here(section, key):
        return str(Path(request[section][key]).relative_to(HERE))

    return request | {
        "layout": request["layout"] | {"file": under_here("layout", "file")},
        "reference": request["reference"]
        | {"netlist": under_here("reference", "netlist")},
    }


def envelope(payload):
    """Render a KLT envelope: volatile fields dropped, the PDK root spelled $PDK_ROOT."""
    for path in VOLATILE:
        payload = without(payload, path)
    return json.dumps(payload, indent=2).replace(f"{PDK_ROOT}/", "$PDK_ROOT/") + "\n"


def store_envelopes(envelopes, scratch):
    """Write every envelope into scratch, then under --record publish it, otherwise
    compare it with the committed file."""
    stale = []
    for name, text in envelopes.items():
        fresh, committed = scratch / name, HERE / name
        fresh.write_text(text)
        if RECORD:
            committed.write_bytes(fresh.read_bytes())
            continue
        try:
            recorded = envelope(json.loads(committed.read_text()))
        except (OSError, ValueError):
            recorded = None
        if recorded != text:
            stale.append(name)
    if stale:
        raise ValueError(f"Envelopes differ from the recorded results: {stale}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdk", type=Path, required=True)
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    global PDK_ENV, PDK_ROOT, RECORD
    pdk = args.pdk.resolve()
    PDK_ROOT = pdk.parent
    PDK_ENV = {**os.environ, "PDK_ROOT": str(PDK_ROOT)}
    RECORD = args.record
    specs, dropped = specimens()
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        fill = scratch / "fill_partitions.py"
        fill.write_bytes(urlopen(FILL_SOURCE, timeout=30).read())
        if sha(fill) != FILL_SHA256:
            raise ValueError(
                "The GF180 density-fill script differs from the pinned revision"
            )
        categories_file, declared = categories(scratch)
        replay, summary = regenerate(pdk, scratch, fill)
        control, _ = regenerate(pdk, scratch, fill, trim=False)
        compared = compare_streams(replay)
        track = landing.tracks()
        cells = {}
        for code in CODES:
            name = f"area_diode_{code}"
            cells[str(code)], _ = check_cell(
                code,
                summary["cells"][str(code)],
                pdk,
                categories_file,
                declared,
                scratch,
            )
            cells[str(code)]["landing"] = landing_evidence(
                control / f"{name}.gds", name, summary["cells"][str(code)]["pads_nm"],
                track, bounds(name),
            )
        bank, native, drawn, matched_report, request = check_bank(
            summary, specs, pdk, categories_file, declared, scratch
        )
        bank["landing"] = landing_evidence(
            control / f"{BANK}.gds", BANK, summary["bank"]["pads_nm"], track, bounds(BANK)
        )
        cuts = {
            str(code): check_cut(
                code, specs, pdk, categories_file, declared, scratch, fill
            )
            for code in CODES
        }
        severed = severed_strap(scratch, bank["terminals"])
        store_envelopes(
            {
                "lvs.json": envelope(relative(request)),
                "lvs.report.json": envelope(matched_report),
                "extract.report.json": envelope(drawn),
                "drc-native.json": envelope(native),
            },
            scratch,
        )
    results = {
        "codes": {str(code): "built" for code in CODES}
        | {str(code): dropped[code] for code in dropped},
        "regenerated": compared,
        "cells": cells,
        "bank": bank,
        "cut_controls": cuts,
        "severed_cathode_lvs": severed,
    }
    report = HERE / "verification.json"
    if args.record:
        report.write_text(json.dumps(results, indent=2) + "\n")
    elif json.loads(report.read_text()) != results:
        raise ValueError("The physical evidence differs from the recorded results")
    print(
        f"Reproduced {len(compared)} streams, four specimen LVS matches, the bank LVS match,"
        " four cut banks, the severed-strap control, the landing window of every pin and all"
        " DRC results."
    )


if __name__ == "__main__":
    main()
