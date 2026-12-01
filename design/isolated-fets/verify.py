# /// script
# requires-python = ">=3.11,<3.12"
# dependencies = ["klayout==0.30.14", "gdsfactory==7.27.2", "klayout-tools==0.9.2"]
# ///
"""Replay the isolated-FET cells and record their DRC, LVS, well connections and drawn W/L."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import klayout.db as db

from generate import (  # noqa: E402
    COMP,
    CONTACT,
    CUT,
    DNWELL,
    HERE,
    LVPWELL,
    METAL1,
    PPLUS,
    TOP,
    fill_layout,
    generate,
    pinned_fill,
    primitive,
    rows,
    stream_options,
)

sys.path.insert(0, str(HERE.parents[1]))
from layout.selection import landing  # noqa: E402

KLT = Path(sys.executable).with_name("klt")
LVS_RUNSET = "libs.tech/klayout/tech/lvs/gf180mcu.lvs"
OPEN_PDKS = "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
RUNSET_VARS = {
    "metal_top": "11K",
    "mim_option": "B",
    "metal_level": "5LM",
    "poly_res": "1k",
    "mim_cap": "2",
    "lvs_sub": "vss",
    "thr": "1",
    "run_mode": "flat",
    "top_lvl_pins": "true",
}
PR_BNDRY = (0, 0)
SOLO_NMOS_BORDER = 7000
SOLO_PMOS_HALF = 20000
SOLO_PMOS_RING = 9000
# The curated deck does not model the butted body tie the pinned FET PCell
# draws, so it flags four rules on every primitive; the native deck models
# butting (PP.3d, NP.3d, DF.11) and is clean. A control on each bare
# primitive shows the same four, so the integration adds none.
INHERENT = (
    "nplus.enclosing.comp.1",
    "nplus.space.pcomp.1",
    "pplus.enclosing.comp.1",
    "pplus.space.ncomp.1",
)
BUS_PAIR = {"d": 1, "g": 2, "s": 3, "b": 4}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_box(text):
    """The box a generator record stored as its KLayout string."""
    return db.Box(*map(int, re.findall(r"-?\d+", text)))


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
        pdk.parent,
        "--deck-var",
        "variant=D",
        "--deck-var",
        "decks=all",
        "--deck-var",
        "threads=1",
    ]


def native_drc(top, pdk, categories, path):
    report = run(
        [
            "drc",
            path,
            "--deck",
            "gf180mcu",
            "--top",
            top,
            *native_options(pdk),
            "--expect-rule-categories-file",
            categories,
        ]
    )
    checked = report["coverage"]["rules_checked"]
    if (
        report["status"] != "clean"
        or report["violation_count"] != 0
        or len(checked) != 763
    ):
        raise ValueError(
            f"{top}: native DRC {report['status']} {report['rule_counts']}"
        )
    return report


def solo_filled(code, cell_gds, isolated, fill_script, scratch):
    """Wrap one bare cell in a solo fill frame so the full native deck can run on it."""
    layout = db.Layout()
    layout.read(str(cell_gds))
    cell = layout.cell(f"isofet_{code}")
    top_name = f"isofet_{code}_solo"
    top = layout.create_cell(top_name)
    top.insert(db.CellInstArray(cell.cell_index(), db.Trans()))
    core = top.bbox()
    if isolated:
        box = core.enlarged(SOLO_NMOS_BORDER, SOLO_NMOS_BORDER)
        top.shapes(layout.layer(*PR_BNDRY)).insert(box)
    else:
        c = core.center()
        x0, y0 = c.x - SOLO_PMOS_HALF, c.y - SOLO_PMOS_HALF
        x1, y1 = c.x + SOLO_PMOS_HALF, c.y + SOLO_PMOS_HALF
        top.shapes(layout.layer(*PR_BNDRY)).insert(db.Box(x0, y0, x1, y1))
        # A P+ substrate ring inside the fill border bounds the FEOL fill annulus
        # under DCF.1d, matching the precision-resistor solo frame construction.
        for layer, half_w in ((COMP, 180), (PPLUS, 340), (METAL1, 190)):
            near = SOLO_PMOS_RING - half_w
            far = SOLO_PMOS_RING + half_w
            outer = db.Box(x0 + near, y0 + near, x1 - near, y1 - near)
            inner = db.Box(x0 + far, y0 + far, x1 - far, y1 - far)
            top.shapes(layout.layer(*layer)).insert(db.Region(outer) - db.Region(inner))
    unfilled = scratch / f"{top_name}.unfilled.gds"
    filled = scratch / f"{top_name}.gds"
    report_path = scratch / f"{top_name}.fill.json"
    layout.write(str(unfilled), stream_options())
    fill_report = fill_layout(unfilled, filled, top_name, fill_script, report_path)
    if not fill_report["all_pass"]:
        raise ValueError(
            f"{top_name}: solo fill failed: "
            f"{[(r['name'], round(r['total_pct'], 2)) for r in fill_report['layers']]}"
        )
    density = {r["name"]: round(r["total_pct"], 2) for r in fill_report["layers"]}
    return filled, top_name, density


def check_drc(
    name, pdk, fets, categories, *, native_path=None, native_top=None, density=None
):
    """Both decks on one stream: full native deck clean, curated at primitive control only."""
    native = native_drc(
        native_top or name, pdk, categories, native_path or f"{name}.gds"
    )
    curated = run(
        ["drc", f"{name}.gds", "--deck", "gf180mcu", "--top", name], codes=(3,)
    )
    if curated["rule_counts"] != {rule: fets for rule in INHERENT}:
        raise ValueError(
            f"{name}: the integration added curated findings: {curated['rule_counts']}"
        )
    record = {
        "native": {
            "status": native["status"],
            "violations": native["violation_count"],
            "decks": "all",
            "checked_categories": len(native["coverage"]["rules_checked"]),
            "deck_content_hash": native["provenance"]["deck"]["content_hash"],
            "klayout": native["provenance"]["klayout_version"],
        },
        "curated": {
            "violations": curated["violation_count"],
            "rules": curated["rule_counts"],
        },
    }
    if density is not None:
        record["density"] = density
    return record, native, curated


def control(pdk, scratch):
    """The bare primitive of each model carries exactly the one curated marker."""
    counts = {}
    for model in ("nfet_03v3", "nfet_06v0", "pfet_03v3", "pfet_06v0"):
        row = next(r for r in rows() if r["model"] == model)
        layout, cell = primitive(row, pdk, scratch)
        cell.name = f"primitive_{model}"
        path = scratch / f"{cell.name}.gds"
        layout.write(str(path), stream_options())
        report = run(
            ["drc", str(path), "--deck", "gf180mcu", "--top", cell.name], codes=(3,)
        )
        if report["rule_counts"] != {rule: 1 for rule in INHERENT}:
            raise ValueError(
                f"{model}: unexpected primitive control {report['rule_counts']}"
            )
        counts[model] = report["rule_counts"]
    return counts


def lvs(pdk, built):
    """The bank against its reference through the PDK's own LVS runset."""
    request = {
        "layout": {"file": f"{TOP}.gds", "top": TOP},
        "reference": {"netlist": f"{TOP}.spice", "top": TOP},
        "engine": "klayout-runset",
        "deck_file": str(pdk / LVS_RUNSET),
        "deck_vars": RUNSET_VARS,
        "portable_paths": True,
    }
    report = run(["lvs", "-"], request=request)
    counts = report["counts"]
    expected = {"devices": len(built), "nets": 4 * len(built), "pins": 4 * len(built)}
    if report["status"] != "match" or any(
        set(counts[key].values()) != {n} for key, n in expected.items()
    ):
        raise ValueError(f"{TOP}: incomplete LVS: {counts} {report['mismatches'][:3]}")
    return report


def runset(pdk, scratch, name, reference):
    """The PDK LVS runset standalone: its database and extracted netlist."""
    lvsdb, netlist = scratch / f"{name}.lvsdb", scratch / f"{name}.cir"
    subprocess.run(
        [
            "klayout",
            "-b",
            "-r",
            pdk / LVS_RUNSET,
            "-rd",
            f"input={HERE / f'{name}.gds'}",
            "-rd",
            f"schematic={reference}",
            "-rd",
            f"topcell={name}",
            *(arg for k, v in RUNSET_VARS.items() for arg in ("-rd", f"{k}={v}")),
            "-rd",
            f"report={lvsdb}",
            "-rd",
            f"target_netlist={netlist}",
        ],
        cwd=scratch,
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    database = db.LayoutVsSchematic()
    database.read(str(lvsdb))
    return database, netlist.read_text()


def layer_index(database, layer):
    return next(
        i
        for i in database.layer_indexes()
        if (database.layer_info(i).layer, database.layer_info(i).datatype) == layer
    )


def boxes(database, net, index):
    region = database.polygons_of_net(net, index, True, db.ICplxTrans())
    return [p.bbox() for p in region.each()]


def extracted(database, netlist, record, placed):
    """Per built code: the transistor's nets and drawn W/L from the extracted
    netlist, and for each isolated NMOS the three nets its wells sit on."""
    transistors = {}
    for match in re.finditer(
        r"^M\S+ (\S+) (\S+) (\S+) (\S+) (\S+) L=([\d.]+)U W=([\d.]+)U", netlist, re.M
    ):
        d, g, s, b, model, length, width = match.groups()
        transistors[int(d.split("_")[0][1:])] = dict(
            model=model, w=float(width), l=float(length), d=d, g=g, s=s, b=b
        )
    top = database.netlist().circuit_by_name(TOP)
    deep, well, contact = (
        layer_index(database, layer) for layer in (DNWELL, LVPWELL, CONTACT)
    )
    on_deep, on_well, guard = {}, {}, []
    for net in top.each_net():
        for shape in boxes(database, net, deep):
            on_deep.setdefault(str(shape), net.name)
        for shape in boxes(database, net, well):
            on_well.setdefault(str(shape), net.name)
        if net.name == "vss":
            guard = boxes(database, net, contact)
    out = {}
    for code, (ox, oy, _, _) in placed.items():
        entry = dict(transistors[code])
        if "dnwell" in record["cells"][code]["wells"]:
            island = parse_box(record["cells"][code]["wells"]["dnwell"])
            island.move(ox, oy)
            around = db.Box(island).enlarged(4500, 4500)
            out[code] = dict(
                entry,
                well_connections={
                    "dnwell": sorted(
                        {n for k, n in on_deep.items() if parse_box(k).inside(island)}
                    ),
                    "lvpwell": sorted(
                        {n for k, n in on_well.items() if parse_box(k).inside(island)}
                    ),
                    "guard_contacts": sum(
                        1 for b in guard if b.inside(around) and not b.inside(island)
                    ),
                },
            )
        else:
            out[code] = entry
    return out


def pins(record, placed, rails):
    """Every bank pin with its label layer, centre and force/sense pair."""
    out = {}
    for code, (ox, oy, _, _) in placed.items():
        for role, (x, y) in record["cells"][code]["pins"].items():
            if role in BUS_PAIR:
                out[f"c{code}_{role}"] = {
                    "layer": "42/10",
                    "x_nm": x + ox,
                    "y_nm": y + oy,
                    "bus_pair": BUS_PAIR[role],
                }
    for name, rail in rails.items():
        out[name] = {"layer": "36/10", "x_nm": rail["pin"][0], "y_nm": rail["pin"][1]}
    return out


def over_pins(path, boxes, keepout):
    """Dummy metal over each pad in `boxes` and under `keepout`, and the metal
    density of the stream at `path`."""
    layout = db.Layout()
    layout.read(str(path))
    top = layout.top_cell()
    dummy = landing.dummy_regions(layout, top)
    hits, shares = landing.covered(list(boxes.values()), dummy)
    return {
        "pins_with_dummy": hits,
        "pin_coverage_pct": {
            layer: {name: round(v, 2) for name, v in zip(boxes, vals)}
            for layer, vals in shares.items()
        },
        "density_percent": landing.density(layout, top),
        "dummy_um2": {layer: round(region.area() / 1e6, 3) for layer, region in dummy.items()},
        "window_under_dummy_um2": {layer: round((keepout & region).area() / 1e6, 3)
                                   for layer, region in dummy.items()},
    }


def landing_evidence(untrimmed, pads, track, limits):
    """The bus landing window at the bank's two declared Metal2 supply pads: each pad
    whole inside its window once clipped to the outline, dummy over every pad on the
    untrimmed control, none on the committed stream, the window clear of dummy, and the
    metal density before and after the cut against the fill's bounds."""
    boxes = {name: db.Box(*at) for name, at in pads.items()}
    stream = HERE / f"{TOP}.gds"
    layout = db.Layout()
    layout.read(str(stream))
    keepout = landing.window(list(boxes.values()), layout.top_cell().bbox(), track, layout.dbu)
    if any((db.Region(box) - keepout).area() for box in boxes.values()):
        raise ValueError(f"{TOP}: the outline clip drops part of a supply pad from its window")
    before, after = (over_pins(path, boxes, keepout) for path in (untrimmed, stream))
    removed = {layer: round(before["dummy_um2"][layer] - after["dummy_um2"][layer], 3)
               for layer in after["dummy_um2"]}
    if (before["pins_with_dummy"] != len(boxes) or after["pins_with_dummy"]
            or any(after["window_under_dummy_um2"].values())):
        raise ValueError(f"{TOP}: the landing window is not clear at every pin: {after}")
    low = {layer: pct for layer, pct in after["density_percent"].items() if pct < limits[layer]}
    if low:
        raise ValueError(f"{TOP}: the trim took a metal under its density bound: {low}")
    return {"clearance_nm": landing.clearance(track),
            "layers": [list(layer) for layer in landing.DUMMY_METALS], "pins": len(boxes),
            "window_um2": round(keepout.area() * 1e-6, 3), "removed_um2": removed,
            "untrimmed": before, "trimmed": after}


def verify(pdk, scratch, fill_script, record, placed, rails, reports, untrimmed):
    """Every check on the regenerated views, `untrimmed` being the `--no-trim` control's
    bank stream; returns the verification record."""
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
    if len(categories.read_text().splitlines()) != 763:
        raise ValueError("Expected 763 GF180D native DRC rule categories")
    built = sorted(record["cells"])
    checks = {}
    for code in built:
        name = f"isofet_{code}"
        isolated = "dnwell" in record["cells"][code]["wells"]
        solo_gds, solo_top, solo_density = solo_filled(
            code, HERE / f"{name}.gds", isolated, fill_script, scratch
        )
        entry, native, curated = check_drc(
            name,
            pdk,
            1,
            categories,
            native_path=solo_gds,
            native_top=solo_top,
            density=solo_density,
        )
        checks[code] = entry
        if reports:
            (reports / f"drc-native-{name}.json").write_text(
                json.dumps(native, indent=1) + "\n"
            )
            (reports / f"drc-curated-{name}.json").write_text(
                json.dumps(curated, indent=1) + "\n"
            )
    bank_density = {
        r["name"]: round(r["total_pct"], 2) for r in record["fill"]["layers"]
    }
    bank, native, curated = check_drc(
        TOP, pdk, len(built), categories, density=bank_density
    )
    if reports:
        for stem, report in (
            ("drc-native-bank", native),
            ("drc-curated-bank", curated),
        ):
            (reports / f"{stem}.json").write_text(json.dumps(report, indent=1) + "\n")
        stale = reports / "drc-native-bank-full-deck.json"
        if stale.exists():
            stale.unlink()
    report = lvs(pdk, built)
    if reports:
        (reports / "lvs-bank.json").write_text(json.dumps(report, indent=1) + "\n")
    database, netlist = runset(pdk, scratch, TOP, HERE / f"{TOP}.spice")
    cells = extracted(database, netlist, record, placed)
    for code, entry in cells.items():
        target = next(r for r in rows() if r["code"] == code)
        if (entry["model"], entry["w"], entry["l"]) != (
            target["model"],
            target["w"],
            target["l"],
        ):
            raise ValueError(
                f"{code}: extracted W/L {entry} differs from the map {target}"
            )
        nets = (f"c{code}_d", f"c{code}_g", f"c{code}_s", f"c{code}_b")
        if (entry["d"], entry["g"], entry["s"], entry["b"]) != nets:
            raise ValueError(f"{code}: extracted terminals {entry}")
        wells = entry.get("well_connections")
        if "dnwell" in record["cells"][code]["wells"] and (
            wells["dnwell"] != ["vdd"]
            or wells["lvpwell"] != [f"c{code}_b"]
            or wells["guard_contacts"] < 50
        ):
            raise ValueError(f"{code}: well connections {wells}")
    outline = parse_box(record["bounding_box_nm"])
    limits = {r["name"]: r["bound"] for r in record["fill"]["layers"]}
    evidence = landing_evidence(untrimmed, record["pads"], landing.tracks(), limits)
    return dict(
        cells={
            str(code): dict(
                status="built",
                model=target["model"],
                target_w_um=target["w"],
                target_l_um=target["l"],
                source_w_um=target["source_w"],
                source_l_um=target["source_l"],
                extracted_w_um=e["w"],
                extracted_l_um=e["l"],
                terminals=dict(d=e["d"], g=e["g"], s=e["s"], b=e["b"]),
                well_connections=e.get("well_connections"),
                pins={k: list(v) for k, v in record["cells"][code]["pins"].items()},
                bounding_box_nm=record["cells"][code]["bounding_box_nm"],
                wells={k: v for k, v in record["cells"][code]["wells"].items()},
                placed_nm=[placed[code][0], placed[code][1]],
                drc=checks[code],
            )
            for code, e in cells.items()
            for target in [next(r for r in rows() if r["code"] == code)]
        },
        bank=dict(
            bounding_box_nm=record["bounding_box_nm"],
            area_um2=outline.width() * outline.height() / 1e6,
            pins=pins(record, placed, rails),
            pads_nm=record["pads"],
            drc=bank,
            lvs=dict(
                status=report["status"],
                counts=report["counts"],
                deck_content_hash=report["provenance"]["deck"]["content_hash"],
            ),
            landing=evidence,
        ),
        controls=control(pdk, scratch),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdk", type=Path, required=True)
    parser.add_argument(
        "--fill-script",
        type=Path,
        help="offline copy of the pinned GF180 density-fill script",
    )
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    pdk = args.pdk.resolve()
    if OPEN_PDKS not in (pdk / "SOURCES").read_text():
        raise ValueError(f"{pdk} is not the pinned open_pdks {OPEN_PDKS}")
    reports = HERE / "reports"
    if args.record:
        reports.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        fill_script = scratch / "fill_partitions.py"
        fill_script.write_bytes(pinned_fill(args.fill_script))
        record = generate(pdk, scratch / "build", scratch / "pcell", fill_script)
        untrimmed = scratch / "untrimmed"
        generate(pdk, untrimmed, scratch / "pcell", fill_script, trim=False)
        names = [
            *(f"isofet_{c}.gds" for c in record["cells"]),
            f"{TOP}.gds",
            f"{TOP}.fill.json",
            f"{TOP}.spice",
        ]
        for name in names:
            fresh = (scratch / "build" / name).read_bytes()
            if args.record:
                (HERE / name).write_bytes(fresh)
            elif (HERE / name).read_bytes() != fresh:
                raise ValueError(f"Regeneration differs for {name}")
        result = dict(
            open_pdks=OPEN_PDKS,
            klt=subprocess.check_output([KLT, "--version"], text=True).strip(),
            sha256={name: sha(HERE / name) for name in names},
            cut={str(k): v for k, v in CUT.items()},
            **verify(
                pdk,
                scratch,
                fill_script,
                record,
                record["placed"],
                record["rails"],
                reports if args.record else None,
                untrimmed / f"{TOP}.gds",
            ),
        )
    report = HERE / "verification.json"
    if args.record:
        report.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    elif json.loads(report.read_text()) != result:
        raise ValueError("The physical evidence differs from the recorded results")
    print(
        f"Verified {len(result['cells'])} isolated-FET cells and the bank: "
        "native and curated DRC, transistor LVS, well connections, drawn W/L "
        "and the supply pads' landing window."
    )


if __name__ == "__main__":
    main()
