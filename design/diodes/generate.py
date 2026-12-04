# /// script
# requires-python = ">=3.11,<3.12"
# dependencies = ["klayout==0.30.14", "gdsfactory==7.27.2"]
# ///
"""Build the GF180D area-diode specimens and their bank from the structure-map rows."""

import argparse
from contextlib import chdir
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.request import urlopen

import klayout.db as db

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from layout.records import sha256_file as digest  # noqa: E402
from layout.selection import landing  # noqa: E402
from spec.structure_map import MAP, read_map  # noqa: E402

PINS = HERE / "pdk-pins.json"
PCELLS = "libs.tech/klayout/tech/pymacros"
# The foundry junction PCell runs on gdsfactory 7.27 in this interpreter; the
# p-substrate ring comes from the gLayout runtime of glayout_units.py.
GLAYOUT = HERE / "glayout_units.py"
FILL_SOURCE = "https://raw.githubusercontent.com/2AMLogic/gf180-efuse-otp/5ff12fe481ca9c52c653896f298aea3241184c51/layout/fill_partitions.py"
FILL_SHA256 = "945cf0d3ebac6e2342eb029c3e293320e28dea642fa928d18b65f8c1916c8c17"
BANK = "area_diode_bank"
CODES = (445, 446, 450, 451)
METAL1, VIA1, METAL2 = (34, 0), (35, 0), (36, 0)
# Foundry PCell geometry in nm with the junction COMP origin at (0,0): the
# plate Metal1 ends 175 nm inside the COMP edge, the side tap Metal1 is
# 370 nm wide ending 480 nm left of the origin, and the 5/6 V Dualgate
# marker is the outermost junction layer at 1080 nm left, 240 nm around
# the plate and 240 nm past its far corner. The pd2nw Nwell is the widest
# well: 1120 nm left, 600 nm around the plate and 600 nm past that corner.
TAP_CENTRE, TAP_LEFT = -665, -850
PLATE_EDGE = 39825
JUNCTION_FAR = 40600
# FEOL density fill keeps 1.3 um from the junction wells and markers and
# 3.5 um from the ring's COMP, so the free band inside the ring is 22 um
# wide for two 6 um lattice rows at 8 um pitch whatever the lattice phase.
JUNCTION_GAP = 4000
PITCH = JUNCTION_FAR + 1080 + JUNCTION_GAP
STRAP = 2000
STRAP_ABOVE, TAP_BELOW = 1800, 1000
PAD, VIA, TAP_VIAS, TAP_PITCH = 1000, 260, 4, 600
CLEAR = 3000
BAND_ABOVE, BAND_BELOW = 22000, 22000
FEOL_HALO, COMP_HALO = 1300, 3500
EDGE = 2000
RAIL = 1000
BANK_GAP = 10000
BANK_RIGHT = 5000
WORDS = {"five": 5}
ROWS = range(445, 452)
ROW = re.compile(r"AreaDiodes!B\d+")
MODULE = re.compile(r"AreaDiode\d+")
TARGET = re.compile(
    r"^(diode_(?:nd2ps|pd2nw)_06v0), (five) parallel ([\d.]+) × ([\d.]+) junctions,"
    r" area array$"
)


def specimens(cut=()):
    """Split the seven area-diode rows of the map into built and dropped codes.

    Cuts are CLI-only: `--cut` omits a built code from the bank and its map
    row stays built, so a row marked `Cut` is refused.
    """
    built, dropped = {}, {}
    everything = read_map(MAP)
    present = sorted(code for code, row in everything.items() if row.worksheet == "AreaDiodes")
    if present != list(ROWS):
        raise ValueError(f"The area-diode rows changed: {present}")
    for code, row in ((code, everything[code]) for code in ROWS):
        if not ROW.fullmatch(row.cell) or not MODULE.fullmatch(row.module):
            raise ValueError(f"Map row {code} is not an area-diode row: {row.cell}")
        for field in ("device", "geometry", "terminals"):
            if not getattr(row, field):
                raise ValueError(f"Map row {code} has no source {field}")
        target = row.target
        geometry = TARGET.match(target)
        if geometry:
            device, count, width, length = geometry.groups()
            built[code] = dict(
                workbook=row.cell.split("!")[1],
                specimen=row.module,
                device=device,
                parallel=WORDS[count],
                width=float(width),
                length=float(length),
                terminals=row.terminals,
            )
        elif target.startswith("Dropped"):
            dropped[code] = target
        elif target.startswith("Cut"):
            raise ValueError(
                f"Map row {code} is cut in the map: cuts are CLI-only, so keep the row"
                f" built and pass --cut {code}"
            )
        else:
            raise ValueError(f"Map row {code} is neither built nor dropped: {target}")
    if set(built) != set(CODES) or set(dropped) != {447, 448, 449}:
        raise ValueError(
            f"The area-diode rows changed: {sorted(built)} {sorted(dropped)}"
        )
    for spec in built.values():
        if (spec["parallel"], spec["width"], spec["length"]) != (5, 40.0, 40.0):
            raise ValueError(f"Unexpected junction geometry {spec}")
        if spec["terminals"] != "1=C1 2=A1":
            raise ValueError(f"Unexpected source terminals {spec}")
    for code in cut:
        if code not in built:
            raise ValueError(f"Code {code} is not a built area diode")
    if set(cut) == set(built):
        raise ValueError(f"--cut removes every area diode: keep one of {sorted(built)}")
    return built, dropped


def terminals(code, device):
    """Anode and cathode nets of one specimen; the nd2ps anode is the p-substrate."""
    if device == "diode_nd2ps_06v0":
        return "VSS", f"C{code}"
    return f"A{code}", f"C{code}"


def ports(code, device):
    anode, cathode = terminals(code, device)
    return [anode, cathode] if anode == "VSS" else [anode, cathode, "VSS"]


def subckt(code, spec):
    anode, cathode = terminals(code, spec["device"])
    area = spec["width"] * spec["length"]
    perimeter = 2 * (spec["width"] + spec["length"])
    lines = [
        f"* Area diode {code} ({spec['workbook']}): {spec['device']},"
        f" {spec['parallel']} parallel {spec['width']:g} × {spec['length']:g} junctions;"
        f" source terminals {spec['terminals']}.",
        f".subckt area_diode_{code} {' '.join(ports(code, spec['device']))}",
    ]
    lines += [
        f"D{i} {anode} {cathode} {spec['device']} A={area:g}P P={perimeter:g}U"
        for i in range(1, spec["parallel"] + 1)
    ]
    return lines + [f".ends area_diode_{code}"]


def bank_ports(specs, cut=()):
    """The bank's terminals: VSS, then every non-substrate terminal of each kept code."""
    return ["VSS"] + [
        pin
        for code in CODES
        if code not in cut
        for pin in ports(code, specs[code]["device"])
        if pin != "VSS"
    ]


def references(specs, cut):
    """SPICE for every specimen and for the bank, all from the same map rows."""
    cells = {code: subckt(code, spec) for code, spec in specs.items()}
    kept = [code for code in CODES if code not in cut]
    pins = bank_ports(specs, cut)
    bank = [f".subckt {BANK} {' '.join(pins)}"]
    bank += [
        f"X{code} {' '.join(ports(code, specs[code]['device']))} area_diode_{code}"
        for code in kept
    ]
    bank.append(f".ends {BANK}")
    return cells, [line for code in CODES for line in cells[code]] + bank


def junctions(pdk, scratch, layout):
    """Leaf cells holding the flattened foundry junctions, keyed by model.

    The shapes are copied while the PCell layout is alive: a db.Shape is a
    handle into that layout, not an owned object.
    """
    from gdsfactory.config import CONF

    for name, expected in json.loads(PINS.read_text()).items():
        if digest(pdk / PCELLS / "cells" / name) != expected:
            raise ValueError(f"{name} differs from the pinned open_pdks diode PCell")
    sys.path.insert(0, str(pdk / PCELLS))
    from cells.diode import diode_nd2ps, diode_pd2nw

    CONF.on_layer_missmatch = "warn"
    foundry = db.Layout()
    foundry.dbu = 0.001
    result = {}
    with chdir(scratch):
        for model, declaration in (
            ("diode_nd2ps_06v0", diode_nd2ps),
            ("diode_pd2nw_06v0", diode_pd2nw),
        ):
            device = declaration()
            handles = device.get_parameters()
            names = [handle.name for handle in handles]
            requested = dict(
                wa=40.0, la=40.0, cw=0.36, volt="5/6V", deepnwell=False, pcmpgr=False
            )
            values = [requested.get(handle.name, handle.default) for handle in handles]
            coerced = device.coerce_parameters(foundry, values)
            drawn = {k: coerced[names.index(k)] for k in requested}
            if drawn != requested or coerced[names.index("area")] != 1600.0:
                raise ValueError(
                    f"The foundry PCell changed the mapped junction: {drawn}"
                )
            pcell = foundry.register_pcell(model, device)
            variant = foundry.cell(foundry.add_pcell_variant(pcell, coerced))
            leaf = layout.create_cell(f"junction_{model}")
            for index in foundry.layer_indexes():
                target = leaf.shapes(layout.layer(foundry.get_info(index)))
                for shape in variant.shapes(index).each():
                    target.insert(shape)
            result[model] = leaf.cell_index()
    return result


def tap_ring(layout, pdk, scratch, enclosed):
    """The gLayout p+ tap ring around one specimen, copied onto the 1 nm grid.

    Returns the cell index, how far its metal grows beyond the enclosed COMP
    rectangle on each axis, and the y extents of its two Metal2 bars.
    """
    unit = scratch / "substrate_tap.gds"
    subprocess.run(
        [
            "uv",
            "run",
            "--script",
            str(GLAYOUT),
            str(unit),
            "--enclose",
            *(f"{side / 1000:g}" for side in enclosed),
        ],
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, "PDK_ROOT": str(pdk.parent)},
    )
    seed = db.Layout()
    seed.read(str(unit))
    if seed.dbu != 0.005 or [cell.name for cell in seed.top_cells()] != [
        "substrate_tap"
    ]:
        raise ValueError("Unexpected gLayout tap-ring stream")
    bounds = seed.top_cell().bbox()
    grow = (
        round(-bounds.left * seed.dbu * 1000 - enclosed[0] / 2),
        round(-bounds.bottom * seed.dbu * 1000 - enclosed[1] / 2),
    )
    cell = layout.create_cell("substrate_tap")
    cell.copy_tree(seed.top_cell())
    bars = db.Region(cell.begin_shapes_rec(layout.layer(*METAL2)))
    reach = enclosed[0] // 2
    high, low = bars.bbox().top, bars.bbox().bottom
    spans = []
    for edge in (high, low):
        bar = bars.interacting(
            db.Region(db.Box(-reach, edge - 1000, reach, edge + 1000))
        ).bbox()
        spans += [bar.bottom, bar.top]
    return cell.cell_index(), grow, tuple(spans)


def box(layout, cell, layer, x0, y0, x1, y1):
    cell.shapes(layout.layer(*layer)).insert(db.Box(x0, y0, x1, y1))


def label(layout, cell, layer, x, y, text):
    cell.shapes(layout.layer(layer[0], 10)).insert(db.Text(text, db.Trans(x, y)))


def enclosed(parallel):
    """The COMP rectangle the tap ring encloses, in the junction frame.

    The first junction origin is (0,0); the frame is shifted to anchor the
    cell outline at (0,0) once everything is drawn.
    """
    far = (parallel - 1) * PITCH + JUNCTION_FAR
    return (
        -1120 - CLEAR,
        -240 - FEOL_HALO - BAND_BELOW - COMP_HALO,
        far + CLEAR,
        40240 + FEOL_HALO + BAND_ABOVE + COMP_HALO,
    )


def build_cell(layout, code, spec, junction, ring):
    """One specimen: the parallel junctions, their straps, the tap ring and its pins."""
    substrate_anode = spec["device"] == "diode_nd2ps_06v0"
    cell = layout.create_cell(f"area_diode_{code}")
    ring_cell, grow, (high0, high1, low0, low1) = ring
    xs = [i * PITCH for i in range(spec["parallel"])]
    area = enclosed(spec["parallel"])
    centre = ((area[0] + area[2]) // 2, (area[1] + area[3]) // 2)
    cell.insert(db.CellInstArray(ring_cell, db.Trans(*centre)))
    for x in xs:
        cell.insert(db.CellInstArray(junction, db.Trans(x, 0)))
    # Plate strap on Metal1 above the row, stubbed into every plate.
    strap_low = PLATE_EDGE + STRAP_ABOVE
    box(
        layout,
        cell,
        METAL1,
        xs[0] + 19000,
        strap_low,
        xs[-1] + 25000,
        strap_low + STRAP,
    )
    for x in xs:
        box(layout, cell, METAL1, x + 19000, 39000, x + 21000, strap_low + STRAP)
    # Tap strap on Metal2 below the row, via1 down onto every side tap.
    tap_high = -TAP_BELOW
    for x in xs:
        column = 20000 + TAP_PITCH * (TAP_VIAS - 1) + VIA + 500
        box(layout, cell, METAL2, x + TAP_LEFT - 115, tap_high - STRAP, x - 365, column)
        for i in range(TAP_VIAS):
            y = 20000 + TAP_PITCH * i
            box(
                layout,
                cell,
                VIA1,
                x + TAP_CENTRE - VIA // 2,
                y,
                x + TAP_CENTRE + VIA // 2,
                y + VIA,
            )
    if substrate_anode:
        # The anode is the substrate: the ties merge with the ring's lower bar.
        box(
            layout,
            cell,
            METAL2,
            xs[0] + TAP_LEFT - 115,
            centre[1] + low0 + 200,
            xs[-1] + 25000,
            tap_high,
        )
    else:
        box(
            layout,
            cell,
            METAL2,
            xs[0] + TAP_LEFT - 115,
            tap_high - STRAP,
            xs[-1] + 25000,
            tap_high,
        )
    # Exits leave on Metal2: the ring's side bars are Metal1 only, so the
    # lines cross them without a via and land as Metal2 pins on the right
    # edge, the pin layer of the selection bus interface.
    plate_y = strap_low + STRAP // 2
    tap_y = tap_high - STRAP // 2
    anode, cathode = terminals(code, spec["device"])
    exits, pads = [], {}
    for y, net in (
        (plate_y, cathode if substrate_anode else anode),
        (tap_y, None if substrate_anode else cathode),
    ):
        if net is None:
            continue
        box(
            layout,
            cell,
            METAL2,
            xs[-1] + 22500,
            y - PAD // 2,
            xs[-1] + 23500,
            y + PAD // 2,
        )
        if y == plate_y:
            box(
                layout,
                cell,
                VIA1,
                xs[-1] + 23000 - VIA // 2,
                y - VIA // 2,
                xs[-1] + 23000 + VIA // 2,
                y + VIA // 2,
            )
        box(
            layout,
            cell,
            METAL2,
            xs[-1] + 22500,
            y - 500,
            area[2] + grow[0] + EDGE,
            y + 500,
        )
        label(layout, cell, METAL2, area[2] + grow[0] + EDGE - 500, y, net)
        exits.append((y, net))
        pads[net] = db.Box(xs[-1] + 22500, y - 500, area[2] + grow[0] + EDGE, y + 500)
    # VSS rail along the left edge, joined to the ring's two Metal2 bars.
    height = area[3] - area[1] + 2 * (grow[1] + EDGE)
    box(
        layout,
        cell,
        METAL2,
        area[0] - grow[0] - EDGE,
        area[1] - grow[1] - EDGE,
        area[0] - grow[0] - EDGE + RAIL,
        area[3] + grow[1] + EDGE,
    )
    pads["VSS"] = db.Box(
        area[0] - grow[0] - EDGE,
        area[1] - grow[1] - EDGE,
        area[0] - grow[0] - EDGE + RAIL,
        area[3] + grow[1] + EDGE,
    )
    for low, high in ((low0, low1), (high0, high1)):
        box(
            layout,
            cell,
            METAL2,
            area[0] - grow[0] - EDGE,
            centre[1] + low,
            area[0] + 1000,
            centre[1] + high,
        )
    label(
        layout,
        cell,
        METAL2,
        area[0] - grow[0] - EDGE + RAIL // 2,
        (area[1] + area[3]) // 2,
        "VSS",
    )
    # Anchor the outline at (0,0).
    shift = (-area[0] + grow[0] + EDGE, -area[1] + grow[1] + EDGE)
    cell.transform(db.Trans(*shift))
    size = (area[2] - area[0] + 2 * (grow[0] + EDGE), height)
    exits = [(y + shift[1], net) for y, net in exits]
    pads = {net: box.moved(*shift) for net, box in pads.items()}
    return cell, size, exits, pads


def build_bank(layout, cells, specs, cut, size, exits):
    """Stack the kept specimens and name each terminal's contact by selection code.

    The selection bus interface gives the diode class a shared sense contact,
    so every specimen exposes one DUT pin per terminal: `F1_<code>` for the
    anode and `F2_<code>` for the cathode, all on Metal2.
    """
    bank = layout.create_cell(BANK)
    width = size[0] + BANK_RIGHT
    kept = [code for code in CODES if code not in cut]
    height = len(kept) * size[1] + (len(kept) - 1) * BANK_GAP
    box(layout, bank, METAL2, 0, 0, RAIL, height)
    # The declared pad of every pin is the top-level Metal2 box under its label: the
    # rail for the pins that sit on it, the exit line for the rest.
    rail = db.Box(0, 0, RAIL, height)
    placements, pins, pads = {}, {"VSS": (RAIL // 2, height - 2000)}, {"VSS": rail}
    label(layout, bank, METAL2, RAIL // 2, height - 2000, "VSS")
    for row, code in enumerate(kept):
        y = row * (size[1] + BANK_GAP)
        placements[code] = (0, y)
        bank.insert(db.CellInstArray(cells[code].cell_index(), db.Trans(0, y)))
        anode, _ = terminals(code, specs[code]["device"])
        for local, net in exits[code]:
            py = y + local
            box(layout, bank, METAL2, size[0], py - 500, width, py + 500)
            name = f"F{1 if net == anode else 2}_{code}"
            label(layout, bank, METAL2, width - 500, py, name)
            pins[name] = (width - 500, py)
            pads[name] = db.Box(size[0], py - 500, width, py + 500)
        if anode == "VSS":
            # The anode of a substrate-junction specimen is the VSS rail.
            py = y + size[1] // 2 + 2500
            label(layout, bank, METAL2, RAIL // 2, py, f"F1_{code}")
            pins[f"F1_{code}"] = (RAIL // 2, py)
            pads[f"F1_{code}"] = rail
    return bank, (width, height), placements, pins, pads


def socket(bounds, pins):
    """The placeable macro's contract for `klt socket-check` and `klt lef-abstract`."""
    return {
        "schema": "klt.socket/1",
        "name": BANK,
        "outline": dict(
            zip(
                ("x0", "y0", "x1", "y1"),
                (v / 1000 for v in (0, 0, *bounds)),
                strict=True,
            )
        ),
        "pins": [
            {"name": name, "layer": [METAL2[0], 10], "x": x / 1000, "y": y / 1000}
            for name, (x, y) in pins.items()
        ],
    }


def fill(stream, top, dest, report, script, scratch, pads, trim=True):
    """Run the pinned fill script, then cut the landing window of `pads` out of its dummy
    metal; `trim` off leaves the fill over the pins, the untrimmed control."""
    filled = scratch / "filled.gds"
    subprocess.run(
        [
            sys.executable,
            str(script),
            "--input",
            str(stream),
            "--output",
            str(filled),
            "--top",
            top,
            "--report",
            str(report),
        ],
        check=True,
    )
    layout = db.Layout()
    layout.read(str(filled))
    layout.cell("density_fill").name = f"{top}__density_fill"
    if trim:
        landing.trim(
            layout,
            layout.cell(f"{top}__density_fill"),
            landing.window(list(pads.values()), layout.cell(top).bbox(),
                           landing.tracks(), layout.dbu),
        )
    layout.write(str(dest), options())


def options():
    chosen = db.SaveLayoutOptions()
    chosen.gds2_write_timestamps = False
    return chosen


def generate(pdk, out, cut, fill_script, cells_too=True, trim=True):
    specs, dropped = specimens(cut)
    cell_refs, bank_ref = references(specs, cut)
    summary = {"cells": {}, "bank": {}, "dropped": dropped}
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        layout = db.Layout()
        layout.dbu = 0.001
        leaves = junctions(pdk, scratch, layout)
        area = enclosed(specs[CODES[0]]["parallel"])
        ring = tap_ring(layout, pdk, scratch, (area[2] - area[0], area[3] - area[1]))
        if ring[1] != (520, 520):
            raise ValueError(
                f"The gLayout ring grows to {ring[1]} beyond its enclosed rectangle"
            )
        cells, size, exits, pads = {}, None, {}, {}
        for code in CODES:
            cells[code], size, exits[code], pads[code] = build_cell(
                layout, code, specs[code], leaves[specs[code]["device"]], ring
            )
            summary["cells"][code] = {
                "outline_nm": [0, 0, size[0], size[1]],
                "area_um2": size[0] * size[1] / 1e6,
                "pins": {net: [36, size[0] - 500, y] for y, net in exits[code]}
                | {"VSS": [36, RAIL // 2, size[1] // 2]},
                "pads_nm": {
                    net: [box.left, box.bottom, box.right, box.top]
                    for net, box in pads[code].items()
                },
            }
        bank, bounds, placements, pins, bank_pads = build_bank(
            layout, cells, specs, cut, size, exits
        )
        summary["bank"] = {
            "outline_nm": [0, 0, bounds[0], bounds[1]],
            "area_um2": bounds[0] * bounds[1] / 1e6,
            "placements_nm": {code: list(at) for code, at in placements.items()},
            "pins": {name: [36, x, y] for name, (x, y) in pins.items()},
            "pads_nm": {
                name: [box.left, box.bottom, box.right, box.top]
                for name, box in bank_pads.items()
            },
        }
        for code in CODES if cells_too else ():
            single = db.Layout()
            single.dbu = 0.001
            single.create_cell(f"area_diode_{code}").copy_tree(cells[code])
            stream(
                scratch, out, f"area_diode_{code}", single, fill_script, pads[code], trim
            )
            (out / f"area_diode_{code}.spice").write_text(
                "\n".join(cell_refs[code]) + "\n"
            )
        stream(scratch, out, BANK, layout, fill_script, bank_pads, trim)
        (out / f"{BANK}.spice").write_text("\n".join(bank_ref) + "\n")
        if not cut:
            (out / f"{BANK}.socket.json").write_text(
                json.dumps(socket(bounds, pins), indent=2) + "\n"
            )
    return summary


def stream(scratch, out, name, layout, script, pads, trim=True):
    raw = scratch / f"{name}-raw.gds"
    layout.write(str(raw), options())
    fill(
        raw,
        name,
        out / f"{name}.gds",
        out / f"{name}.fill.json",
        script,
        scratch,
        pads,
        trim,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pdk", type=Path, required=True, help="pinned gf180mcuD directory"
    )
    parser.add_argument("--out", type=Path, default=HERE)
    parser.add_argument(
        "--cut",
        type=int,
        action="append",
        default=[],
        help="omit a built code from the bank",
    )
    parser.add_argument(
        "--bank-only",
        action="store_true",
        help="skip the four standalone specimen streams",
    )
    parser.add_argument(
        "--no-trim",
        action="store_true",
        help="leave the density fill over the pins: the untrimmed control for the landing check",
    )
    parser.add_argument(
        "--fill-script",
        type=Path,
        help="offline copy of the pinned GF180 density-fill script",
    )
    args = parser.parse_args()
    pdk = args.pdk.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        if args.fill_script:
            code = args.fill_script.read_bytes()
        else:
            with urlopen(FILL_SOURCE, timeout=30) as response:
                code = response.read()
        if hashlib.sha256(code).hexdigest() != FILL_SHA256:
            raise ValueError(
                "The GF180 density-fill script differs from the pinned revision"
            )
        fill_script = scratch / "fill_partitions.py"
        fill_script.write_bytes(code)
        summary = generate(
            pdk,
            args.out,
            tuple(sorted(args.cut)),
            fill_script,
            not args.bank_only,
            not args.no_trim,
        )
    print("GEOMETRY " + json.dumps(summary))


if __name__ == "__main__":
    main()
