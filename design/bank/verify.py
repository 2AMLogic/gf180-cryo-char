# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.14", "klayout-tools==0.9.2"]
# ///
"""Replay the oscillator bank: regeneration, transistor LVS, fault controls, both DRC decks
and the bus landing window over every pin."""

import argparse
from collections import Counter
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.request import urlopen

import klayout.db as db

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE.parent / "rings"))
sys.path.insert(0, str(ROOT))
from layout.selection import landing  # noqa: E402


def sibling(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GENERATOR = sibling("bank_generate", HERE / "generate.py")
RING_VERIFY = sibling("ring_verify", HERE.parent / "rings" / "verify.py")
FILL_SHA256, FILL_SOURCE = GENERATOR.FILL_SHA256, GENERATOR.FILL_SOURCE
LABEL, M2, M3, TOP = GENERATOR.LABEL, GENERATOR.M2, GENERATOR.M3, GENERATOR.TOP
inputs, map_rows, specimens, sha = (
    GENERATOR.inputs, GENERATOR.map_rows, GENERATOR.specimens, GENERATOR.sha)
KLT, native_options, run = RING_VERIFY.KLT, RING_VERIFY.native_options, RING_VERIFY.run

VIEWS = ("gds", "spice", "lef", "socket.json", "fill.json", "codes.json")
CATEGORIES = 763
CORE_UM = ((442.40, 442.96), (3489.92, 4676.56))
TRIAL_DBU_UM = 2000
ANALOG_Y_UM = 3000.0
PLACEMENT_UM = (1600.0, 2200.0)
FAULT_CUTS = {"ro_bank_r1": (7130, 373960)}
CUT_REASONS = {487: "freeze cut control, port=3", 999: "freeze cut control, port=7"}


def request(gds, ref, pins):
    return {
        "layout": {
            "file": str(gds), "deck": "gf180mcu", "top": TOP,
            "declared_pins": pins, "deck_options": {"metal_top": "11K"},
        },
        "reference": {
            "netlist": str(ref), "top": TOP, "form": "subckt-call", "deck": "gf180mcu",
            "device_map": {"nfet_05v0": "nfet", "pfet_05v0": "pfet"},
        },
        "options": {
            "flatten_layout": True, "flatten_reference": True, "combine_devices": False,
            "anchor_top_level_pins": True,
            "compare_parameters": {"nfet": ["L", "W"], "pfet": ["L", "W"]},
        },
        "portable_paths": True,
    }


def terminals(spice):
    header = next(l for l in spice.read_text().splitlines() if l.startswith(f".subckt {TOP}"))
    return header.split()[2:]


def lvs(gds, ref):
    """Match the bank against its map-derived netlist; return the matched counts."""
    pins = terminals(ref)
    report = run(["lvs", "-"], request=request(gds, ref, pins))
    if report["status"] != "match":
        raise ValueError(f"{gds.name}: transistor LVS did not match")
    counts = report["counts"]
    for kind in ("nets", "devices", "pins"):
        if len(set(counts[kind].values())) != 1:
            raise ValueError(f"{gds.name}: incomplete {kind} correspondence: {counts}")
    pairs = {(n["layout"].casefold(), n["reference"].casefold())
             for n in report["net_correspondence"] if n["pin"]}
    if pairs != {(pin, pin) for pin in pins}:
        raise ValueError(f"{gds.name}: terminal correspondence differs: {pairs}")
    return counts


def sever_receiver(gds, dest):
    """Cut the receiver route of one specimen; LVS must see the open."""
    layout = db.Layout()
    layout.read(str(gds))
    for name, (x, y) in FAULT_CUTS.items():
        shapes = layout.cell(name).shapes(layout.layer(*M3))
        remainder = db.Region(shapes) - db.Region(db.Box(x - 300, y - 300, x + 300, y + 300))
        if db.Region(shapes).count() == remainder.count():
            raise ValueError("The receiver route was not severed")
        shapes.clear()
        shapes.insert(remainder)
    layout.write(str(dest))
    return dest


def regenerate(pdk, scratch, fill, trim=True):
    """Build the bank into scratch; `trim=False` leaves the fill over the pins, the untrimmed
    control for the landing check."""
    out = scratch / ("regenerated" if trim else "control")
    command = [sys.executable, str(HERE / "generate.py"), "--pdk", str(pdk), "--out", str(out),
               "--fill-script", str(fill)] + ([] if trim else ["--no-trim"])
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
    return out


def compare(regenerated, record):
    """Publish or compare every generated view byte for byte."""
    for view in VIEWS:
        fresh = regenerated / f"{TOP}.{view}"
        published = HERE / f"{TOP}.{view}"
        if record:
            published.write_bytes(fresh.read_bytes())
        elif fresh.read_bytes() != published.read_bytes():
            raise ValueError(f"Regeneration differs for {TOP}.{view}")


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


def landing_evidence(control, committed, pins, track, bounds):
    """The bus landing window at every declared pin pad: dummy over every pad on the untrimmed
    control, none on the committed stream, the LEF declaring the first pad of each net, and the
    metal density before and after the cut."""
    boxes, first = [], {}
    for name, box in pins:
        boxes.append(box)
        first.setdefault(name, box)
    layout = db.Layout()
    layout.read(str(committed))
    outline = layout.top_cell().bbox()
    lef = landing.lef_pins(HERE / f"{TOP}.lef")
    declared = {name: box.moved(-outline.left, -outline.bottom) for name, box in first.items()}
    if declared != lef:
        raise ValueError("The LEF pin rectangles differ from the generator's first pad per net")
    keepout = landing.window(boxes, outline, track)
    before, after = (over_pins(path, boxes, keepout) for path in (control, committed))
    removed = {layer: round(before["dummy_um2"][layer] - after["dummy_um2"][layer], 3)
               for layer in after["dummy_um2"]}
    if (before["pins_with_dummy"] != len(boxes) or after["pins_with_dummy"]
            or any(after["window_under_dummy_um2"].values())):
        raise ValueError(f"The landing window is not clear at every pin: {after}")
    low = {layer: pct for layer, pct in after["density_percent"].items() if pct < bounds[layer]}
    if low:
        raise ValueError(f"The trim took a metal under its density bound: {low}")
    return {"clearance_nm": landing.clearance(track),
            "layers": [list(layer) for layer in landing.DUMMY_METALS], "pins": len(boxes),
            "window_um2": round(keepout.area() * 1e-6, 3), "removed_um2": removed,
            "untrimmed": before, "trimmed": after}


def physical(pdk, categories, scratch, inherited):
    gds, ref = HERE / f"{TOP}.gds", HERE / f"{TOP}.spice"
    pins = terminals(ref)
    counts = lvs(gds, ref)
    expected = {"nets": 1213, "devices": 2400, "pins": 21}
    if {k: counts[k]["matched"] for k in expected} != expected:
        raise ValueError(f"{TOP}: unexpected LVS size: {counts}")
    severed = sever_receiver(gds, scratch / "severed.gds")
    opened = run(["lvs", "-"], request=request(severed, ref, pins), codes=(3,))
    if (opened["status"] != "mismatch"
            or opened["counts"]["nets"]["layout"] != expected["nets"] + 1):
        raise ValueError("The severed receiver escaped LVS")
    ext = run(
        [
            "extract", str(gds), "--deck", "gf180mcu", "--top", TOP, "--pdk", "gf180mcuD",
            "--pdk-root", str(pdk.parent), "--deck-option", "metal_top=11K",
            "--pins", ",".join(pins), "--parasitics", "-o", str(scratch / "bank.pex.spice"),
        ]
    )
    bodies = Counter((d["class"], d["nets"]["b"]) for d in ext["devices"])
    if bodies != {("nfet", "vss"): 1208, ("pfet", "vro"): 1176, ("pfet", "vprog"): 16}:
        raise ValueError(f"{TOP}: unexpected transistor bodies: {bodies}")
    if ext["unbiased_pmos_body_nets"]:
        raise ValueError("A PMOS body did not resolve to a named supply")
    native = run(
        ["drc", str(gds), "--deck", "gf180mcu", "--top", TOP, *native_options(pdk),
         "--expect-rule-categories-file", str(categories)]
    )
    checked = set(native["coverage"]["rules_checked"])
    declared = set(categories.read_text().splitlines())
    if (native["status"] != "clean" or native["violation_count"] != 0
            or checked != declared or len(declared) != CATEGORIES):
        raise ValueError(f"{TOP}: incomplete or failing native DRC")
    curated = run(["drc", str(gds), "--deck", "gf180mcu", "--top", TOP], codes=(3,))
    if curated["rule_counts"] != inherited:
        raise ValueError(f"{TOP}: the curated deck findings differ from the inherited ones")
    layout = db.Layout()
    layout.read(str(gds))
    top = layout.top_cell()
    points = {}
    for shape in top.shapes(layout.layer(*LABEL)).each():
        if shape.is_text():
            points.setdefault(shape.text.string, shape.text.trans.disp)
    if set(points) != set(pins):
        raise ValueError("The bank labels differ from the netlist terminals")
    return {
        "lvs": counts,
        "severed_receiver_lvs": opened["counts"],
        "pex_sha256": sha(scratch / "bank.pex.spice"),
        "body_connections": {f"{kind}_{net}": n for (kind, net), n in sorted(bodies.items())},
        "native": {
            "status": native["status"], "violations": 0, "checked_categories": len(declared),
            "deck": native["provenance"]["deck"],
        },
        "curated": {"status": curated["status"], "rules": curated["rule_counts"]},
        "bbox_nm": str(top.bbox()),
    }


def cut_bank(pdk, out, fill, reasons):
    """Build the bank with each address in reasons cut; return LVS counts, terminals and table."""
    command = [sys.executable, str(HERE / "generate.py"), "--pdk", str(pdk), "--out", str(out),
               "--fill-script", str(fill)]
    for address, reason in sorted(reasons.items()):
        command += ["--cut", f"{address}={reason}"]
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
    pins = terminals(out / f"{TOP}.spice")
    counts = lvs(out / f"{TOP}.gds", out / f"{TOP}.spice")
    return counts, pins, json.loads((out / f"{TOP}.codes.json").read_text())


def cut_control(pdk, scratch, fill):
    """A cut specimen leaves its code reserved and its pins absent; a code cut at both
    addresses is recorded as cut, with the reason for each address."""
    full_pins = set(terminals(HERE / f"{TOP}.spice"))
    result = {}
    for name, reasons, status, expected, absent in (
        ("partial", {487: CUT_REASONS[487]}, "built", {"nets": 1062, "devices": 2100, "pins": 19},
         {"en_487", "ro_clk_487"}),
        ("full_code", CUT_REASONS, "cut", {"nets": 911, "devices": 1800, "pins": 17},
         {"en_487", "ro_clk_487", "en_999", "ro_clk_999"}),
    ):
        counts, pins, table = cut_bank(pdk, scratch / f"cut_{name}", fill, reasons)
        if {k: counts[k]["matched"] for k in expected} != expected:
            raise ValueError(f"{name} cut bank: unexpected LVS size: {counts}")
        if set(pins) != full_pins - absent:
            raise ValueError(f"{name} cut bank: a cut specimen kept a pin or lost a replica's")
        entry = table["487"]
        if (entry["status"] != status or entry["cut"] != sorted(reasons)
                or entry["addresses"] != [487, 999]
                or entry["cut_reasons"] != {str(a): r for a, r in reasons.items()}):
            raise ValueError(f"{name} cut bank: code 487 was not recorded as {status}")
        result[name] = {"cut": sorted(reasons), "status": status,
                        "cut_reasons": entry["cut_reasons"], "lvs": counts, "pins": len(pins)}
    return result


def placement(socket, codes):
    spec = (ROOT / "spec" / "die-plan.md").read_text()
    if f"({CORE_UM[0][0]:.2f}, {CORE_UM[0][1]:.2f}) to (" not in spec:
        raise ValueError("The die-plan core rectangle changed")
    macros = json.loads((ROOT / "flow" / "controller-integration" / "evidence.json").read_text())
    bboxes = {name: [v / TRIAL_DBU_UM for v in box]
              for name, box in macros["macro_bboxes_dbu"].items()}
    north = min(box[1] for name, box in bboxes.items() if name != "cryo_char_ctrl")
    if north < ANALOG_Y_UM + 100:
        raise ValueError("The trial floorplan moved a north-edge specimen below the analog band")
    x0, y0 = socket["outline"]["x0"], socket["outline"]["y0"]
    w, h = socket["outline"]["x1"] - x0, socket["outline"]["y1"] - y0
    ox, oy = PLACEMENT_UM
    box = (ox, oy, ox + w, oy + h)
    inside = (box[0] >= CORE_UM[0][0] and box[1] >= CORE_UM[0][1]
              and box[2] <= CORE_UM[1][0] and box[3] <= CORE_UM[1][1])
    controller_gap = box[1] - bboxes["cryo_char_ctrl"][3]
    if bboxes["cryo_char_ctrl"][0] != ox or controller_gap < 55:
        raise ValueError("The bank no longer sits above the trial controller")
    analog_gap = ANALOG_Y_UM - box[3]
    if not inside or controller_gap < 0 or analog_gap < 0:
        raise ValueError(f"The bank does not fit its placement: {box}")
    rows = json.loads(codes.read_text())
    built = sorted(int(code) for code, entry in rows.items() if entry["status"] == "built")
    ports = {address: slot + 4 * replica for slot, code in enumerate(built)
             for replica, address in enumerate(rows[str(code)]["addresses"])}
    return {
        "origin_um": [ox, oy], "outline_um": [round(v, 3) for v in box],
        "area_mm2": round(w * h / 1e6, 4), "inside_core": True,
        "clearance_to_controller_um": round(controller_gap, 2),
        "analog_band_y_min_um": ANALOG_Y_UM, "clearance_to_analog_band_um": round(analog_gap, 2),
        "trial_north_edge_specimen_y_min_um": north,
        "port_mapping": {str(address): port for address, port in sorted(ports.items())},
    }


def lef_view(socket):
    lef = (HERE / f"{TOP}.lef").read_text()
    macro = re.search(r"MACRO ro_bank\n(.*?)\nEND ro_bank", lef, re.S).group(1)
    size = re.search(r"SIZE ([\d.]+) BY ([\d.]+)", macro)
    outline = socket["outline"]
    extent = [outline["x1"] - outline["x0"], outline["y1"] - outline["y0"]]
    if [float(size[1]), float(size[2])] != extent:
        raise ValueError("The LEF size differs from the socket outline")
    ports = 0
    for pin in socket["pins"]:
        block = re.search(rf"PIN {re.escape(pin['name'])}\n(.*?)END {re.escape(pin['name'])}",
                          macro, re.S)
        if not block:
            raise ValueError(f"The LEF lacks pin {pin['name']}")
        rects = [tuple(float(v) for v in r) for r in
                 re.findall(r"RECT ([-\d.]+) ([-\d.]+) ([-\d.]+) ([-\d.]+)", block.group(1))]
        x, y = pin["x"] - outline["x0"], pin["y"] - outline["y0"]
        inside = any(a <= x <= c and b <= y <= d for a, b, c, d in rects)
        if "LAYER Metal2" not in block.group(1) or not inside:
            raise ValueError(f"LEF port of {pin['name']} misses its label")
        ports += 1
    return {"size_um": [float(size[1]), float(size[2])], "ports_on_metal2": ports}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdk", type=Path, required=True)
    parser.add_argument("--fill-script", type=Path,
                        help="local copy of the pinned GF180D fill generator")
    parser.add_argument("--record", action="store_true",
                        help="replace the bank views and the verification record")
    args = parser.parse_args()
    pdk = args.pdk.resolve()
    rows = map_rows()
    built, dropped = specimens(rows)
    cores, shifter = inputs()
    inherited = Counter(json.loads((HERE.parent / "rings" / "verification.json").read_text())
                        ["12t"]["curated"]["rules"])
    inherited = {rule: 2 * count for rule, count in inherited.items()}
    if set(inherited) != {"nplus.enclosing.comp.1", "pplus.space.ncomp.1"}:
        raise ValueError("The inherited OSU findings changed")
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        fill = scratch / "fill_partitions.py"
        if args.fill_script:
            code = args.fill_script.read_bytes()
        else:
            with urlopen(FILL_SOURCE, timeout=30) as response:
                code = response.read()
        if hashlib.sha256(code).hexdigest() != FILL_SHA256:
            raise ValueError("Unexpected fill generator")
        fill.write_bytes(code)
        regenerated = regenerate(pdk, scratch, fill)
        compare(regenerated, args.record)
        categories = scratch / "categories.txt"
        categories.write_text(subprocess.check_output(
            [KLT, "drc", "--deck", "gf180mcu", *native_options(pdk), "--list-rule-categories"],
            text=True,
        ))
        result = physical(pdk, categories, scratch, inherited)
        result["cut_control"] = cut_control(pdk, scratch, fill)
        _, _, pins = GENERATOR.assemble(db.Layout(), cores, shifter, built, {})
        bounds = {r["name"]: r["bound"]
                  for r in json.loads((HERE / f"{TOP}.fill.json").read_text())["layers"]
                  if r["name"] in landing.METALS}
        result["landing"] = landing_evidence(
            regenerate(pdk, scratch, fill, trim=False) / f"{TOP}.gds", HERE / f"{TOP}.gds",
            pins, landing.tracks(), bounds)
    socket = json.loads((HERE / f"{TOP}.socket.json").read_text())
    result["placement"] = placement(socket, HERE / f"{TOP}.codes.json")
    result["lef"] = lef_view(socket)
    table = json.loads((HERE / f"{TOP}.codes.json").read_text())
    expected = ({str(code): "built" for code, _ in built}
                | {str(code): "dropped" for code in dropped})
    if {k: v["status"] for k, v in table.items()} != expected:
        raise ValueError("The per-code table differs from the structure map")
    result["codes"] = table
    result["inputs_sha256"] = {
        path.name: sha(path) for path in sorted(
            list(HERE.parent.joinpath("ro-isolation").glob("ro_*_read.gds"))
            + [HERE.parent / "ro-crossing" / "efuse_ls.gds"])
    }
    result["views_sha256"] = {view: sha(HERE / f"{TOP}.{view}") for view in VIEWS}
    report = HERE / "verification.json"
    if args.record:
        report.write_text(json.dumps(result, indent=2) + "\n")
    elif json.loads(report.read_text()) != result:
        raise ValueError("The bank evidence differs from the recorded results")
    print("Reproduced the oscillator bank: byte-identical views, LVS, fault controls, DRC and "
          "every pin's landing window clear.")


if __name__ == "__main__":
    main()
