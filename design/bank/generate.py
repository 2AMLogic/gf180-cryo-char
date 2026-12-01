# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.14", "klayout-tools==0.9.2"]
# ///
"""Assemble the ring specimens and their level shifters into one placeable bank."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.request import urlopen

import klayout.db as db

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from layout.selection import landing as bus_landing  # noqa: E402

ISOLATION = HERE.parent / "ro-isolation"
CROSSING = HERE.parent / "ro-crossing"
MAP = HERE.parent.parent / "spec" / "structure-map.md"

KLT = Path(sys.executable).with_name("klt")
LIBRARIES = {
    "7t": "gf180mcu_fd_sc_mcu7t5v0",
    "9t": "gf180mcu_fd_sc_mcu9t5v0",
    "12t": "gf180mcu_osu_sc_gp12t3v3",
}
FAMILIES = {library: family for family, library in LIBRARIES.items()}
FILL_SOURCE = "https://raw.githubusercontent.com/2AMLogic/gf180-efuse-otp/5ff12fe481ca9c52c653896f298aea3241184c51/layout/fill_partitions.py"
FILL_SHA256 = "945cf0d3ebac6e2342eb029c3e293320e28dea642fa928d18b65f8c1916c8c17"
REPLICA = 512
TOP = "ro_bank"
GROUPS = ("ro_bank_r1", "ro_bank_r2")
CORE_X = 19250
SHIFTER_X = 3700
SIGNAL_X0, SIGNAL_PITCH = -15000, 1200
READ_X, READ_B_X, VSS_X, VPROG_X = -24600, -25800, -27000, 70910
PIN_Y, PIN_BOTTOM, NORTH, GROUP_GAP, STRAP_Y0 = -2500, -3000, 6000, 4000, 394700
SWITCH_Y = 140000
M1, V1, M2, V2, M3, V3, M4 = (34, 0), (35, 0), (36, 0), (38, 0), (42, 0), (40, 0), (46, 0)
WIDTH, VIA, RAIL = 400, 260, 600
LABEL = (36, 10)
VIA_FOR = {M1: V1, M2: V2, M3: V3}
SUPPLIES = ("vss", "vro", "vprog", "read", "read_b")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def map_rows():
    rows = {}
    for line in MAP.read_text().splitlines():
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) == 7 and cells[0].isdigit() and 482 <= int(cells[0]) <= 493:
            rows[int(cells[0])] = cells[6]
    if sorted(rows) != list(range(482, 494)):
        raise ValueError("The oscillator rows of the structure map changed")
    return rows


def specimens(rows):
    """Map order of the built library entries, and the dropped codes with the map reason."""
    built, dropped = [], {}
    for code, column in sorted(rows.items()):
        if column.startswith("Dropped"):
            dropped[code] = column
        else:
            built.append((code, FAMILIES[column.split("__")[0]]))
    return built, dropped


def labels(layout, cell, layers=(34, 36, 42)):
    found = {}
    for layer in layers:
        for shape in cell.shapes(layout.layer(layer, 10)).each():
            if shape.is_text():
                found[shape.text.string] = db.Point(shape.text.trans.disp)
    return found


def inputs():
    """Read the committed cores and shifter after checking their recorded digests."""
    record = json.loads((ISOLATION / "verification.json").read_text())
    manifest = json.loads((CROSSING / "measurements.manifest.json").read_text())["sha256"]
    paths = {ISOLATION / f"ro_{f}_read.{e}": record[f][k + "_sha256"]
             for f in LIBRARIES for e, k in (("gds", "gds"), ("spice", "schematic"))}
    paths.update({CROSSING / f"efuse_ls.{e}": manifest[f"design/ro-crossing/efuse_ls.{e}"]
                  for e in ("gds", "spice")})
    for path, digest in paths.items():
        if sha(path) != digest:
            raise ValueError(f"{path.name} differs from its recorded digest")
    cores = {}
    for family in LIBRARIES:
        layout = db.Layout()
        layout.read(str(ISOLATION / f"ro_{family}_read.gds"))
        top = layout.top_cell()
        pin = labels(layout, top)
        stub = [s.bbox() for s in top.shapes(layout.layer(*M2)).each()
                if not s.is_text() and s.bbox().contains(pin["vro"])]
        if len(stub) != 1:
            raise ValueError(f"ro_{family}_read: the vro supply stub is not unique")
        cores[family] = (layout, top, pin, stub[0])
    shift = db.Layout()
    shift.read(str(CROSSING / "efuse_ls.gds"))
    return cores, (shift, shift.top_cell(), labels(shift, shift.top_cell()))


def signature(layout, cell):
    shapes = sorted(
        (layout.get_info(i).layer, layout.get_info(i).datatype, str(s))
        for i in layout.layer_indexes()
        for s in cell.shapes(i).each()
        if not s.is_text()
    )
    return shapes, sorted((i.cell.name, str(i.trans)) for i in cell.each_inst())


def merge(target, source, cell, skip):
    """Copy a cell subtree by name without labels or fill; identical same-named cells are shared."""
    existing = target.cell(cell.name)
    if existing is not None:
        if signature(target, existing) != signature(source, cell):
            raise ValueError(f"{cell.name} differs between the source streams")
        return existing
    copy = target.create_cell(cell.name)
    for index in source.layer_indexes():
        info = source.get_info(index)
        shapes = copy.shapes(target.layer(info.layer, info.datatype))
        for shape in cell.shapes(index).each():
            if not shape.is_text():
                shapes.insert(shape)
    for inst in cell.each_inst():
        if inst.cell.name not in skip:
            child = merge(target, source, inst.cell, skip)
            copy.insert(db.CellInstArray(child.cell_index(), inst.trans))
    return copy


def pad(cell, layout, layer, point, width):
    box(cell, layout, layer, point, point, width)


def box(cell, layout, layer, a, b, width):
    if a.x != b.x and a.y != b.y:
        raise ValueError("Route must be Manhattan")
    half = width // 2
    cell.shapes(layout.layer(*layer)).insert(
        db.Box(
            min(a.x, b.x) - (half if a.x == b.x else 0),
            min(a.y, b.y) - (half if a.y == b.y else 0),
            max(a.x, b.x) + (half if a.x == b.x else 0),
            max(a.y, b.y) + (half if a.y == b.y else 0),
        )
    )


def landing(cell, layout, point, metals):
    """Connect consecutive metals at a point with a via between each pair."""
    for a, b in zip(metals, metals[1:]):
        box(cell, layout, VIA_FOR[a], point, point, VIA)
    for metal in metals:
        box(cell, layout, metal, point, point, WIDTH)


def text(cell, layout, point, name):
    cell.shapes(layout.layer(*LABEL)).insert(db.Text(name, db.Trans(point)))


def signal_x(index):
    return SIGNAL_X0 - SIGNAL_PITCH * index


def place(layout, name, members, cores, shifter):
    """Instantiate and route one placement group. Returns its pin labels, rail columns, top
    and the Metal2 pad each label sits on."""
    _, shift_cell, shift_labels = shifter
    group = layout.create_cell(name)
    pads, columns, placed, bottom, pins = {}, {}, [], 0, []
    for slot, (code, family) in enumerate(members):
        _, core, labels, stub = cores[family]
        base = db.Point(CORE_X, bottom - core.bbox().bottom)
        bottom = base.y + core.bbox().top
        if code is None:
            continue
        placed.append({"code": code, "family": family, "base": base.y, "top": bottom,
                       "left": stub.left + CORE_X, "right": stub.right + CORE_X,
                       "stub": (base.y + stub.bottom, base.y + stub.top)})
        pin = {key: base + point for key, point in labels.items()}
        out_y = pin["rx"].y
        landing(group, layout, db.Point(350, base.y), (M2, M3))
        box(group, layout, M3, db.Point(350, base.y), db.Point(VSS_X, base.y), WIDTH)
        landing(group, layout, db.Point(VSS_X, base.y), (M2, M3))
        group.insert(db.CellInstArray(layout.cell(core.name).cell_index(), db.Trans(base)))
        mirror = db.Trans(db.Trans.M90, SHIFTER_X, out_y - 3190)
        group.insert(db.CellInstArray(layout.cell(shift_cell.name).cell_index(), mirror))
        sp = {key: mirror * point for key, point in shift_labels.items()}

        landing(group, layout, pin["rx"], (M2, M3))
        pad(group, layout, M3, sp["in"], WIDTH)
        box(group, layout, M3, sp["in"], pin["rx"], WIDTH)
        landing(group, layout, sp["vdd33"], (M2, M3))
        box(group, layout, M3, sp["vdd33"], db.Point(pin["vro"].x, sp["vdd33"].y), WIDTH)
        landing(group, layout, db.Point(pin["vro"].x, sp["vdd33"].y), (M2, M3))
        box(group, layout, M2, db.Point(SHIFTER_X - 1100, out_y - 4690),
            db.Point(pin["rx"].x - 5800, out_y - 4690), WIDTH)
        box(group, layout, M2, db.Point(pin["rx"].x - 5800, out_y - 4690),
            db.Point(pin["rx"].x - 5800, out_y - 1070), WIDTH)

        landing(group, layout, sp["vprog"], (M2, M3))
        turn = db.Point(-3800, sp["vprog"].y)
        box(group, layout, M3, sp["vprog"], turn, WIDTH)
        box(group, layout, M3, turn, db.Point(turn.x, out_y + 16000), WIDTH)
        box(group, layout, M3, db.Point(turn.x, out_y + 16000),
            db.Point(VPROG_X, out_y + 16000), WIDTH)
        landing(group, layout, db.Point(VPROG_X, out_y + 16000), (M2, M3))

        for key, column, level in (("read", READ_X, 18000), ("read_b", READ_B_X, 17000)):
            gate = db.Point(pin[key].x + 460, pin[key].y)
            group.shapes(layout.layer(*M1)).insert(
                db.Box(pin[key].x + 170, pin[key].y - 210, pin[key].x + 710, pin[key].y + 210)
            )
            landing(group, layout, gate, (M1, M2))
            box(group, layout, M2, gate, db.Point(gate.x, out_y + level), WIDTH)
            landing(group, layout, db.Point(gate.x, out_y + level), (M2, M3))
            box(group, layout, M3, db.Point(gate.x, out_y + level),
                db.Point(column, out_y + level), WIDTH)
            landing(group, layout, db.Point(column, out_y + level), (M2, M3))

        for key, net, index in (("en", f"en_{code}", 2 * slot + 1),
                                ("out", f"ro_clk_{code}", 2 * slot)):
            start = pin[key] if key == "en" else sp["out"]
            if key == "out":
                landing(group, layout, start, (M2, M3))
            x = signal_x(index)
            junction, end = db.Point(x, start.y), db.Point(x, PIN_Y)
            box(group, layout, M3, start, junction, WIDTH)
            landing(group, layout, junction, (M3, M4))
            if start.y > SWITCH_Y:
                box(group, layout, M4, junction, db.Point(x, SWITCH_Y), WIDTH)
                landing(group, layout, db.Point(x, SWITCH_Y), (M2, M3, M4))
                box(group, layout, M2, db.Point(x, SWITCH_Y), end, WIDTH)
            else:
                box(group, layout, M4, junction, end, WIDTH)
                landing(group, layout, end, (M2, M3, M4))
            pad_box = db.Box(x - WIDTH // 2, PIN_BOTTOM, x + WIDTH // 2, PIN_BOTTOM + 1000)
            group.shapes(layout.layer(*M2)).insert(pad_box)
            pins.append((net, pad_box))
            pads[net] = db.Point(x, PIN_BOTTOM + 200)

    top = bottom + NORTH
    if placed:
        first, last = placed[0], placed[-1]
        vro_x = (last["left"] + last["right"]) // 2
        for net, column, edge in (("read", READ_X, PIN_BOTTOM), ("read_b", READ_B_X, PIN_BOTTOM),
                                  ("vss", VSS_X, top - 1000), ("vro", vro_x, top - 1000),
                                  ("vprog", VPROG_X, top - 1000)):
            pad_box = db.Box(column - 450, edge, column + 450, edge + 1000)
            group.shapes(layout.layer(*M2)).insert(pad_box)
            pins.append((net, pad_box))
            columns[net] = column
            pads[net] = db.Point(column + 400, edge + (200 if edge == PIN_BOTTOM else 500))
        box(group, layout, M2, db.Point(VSS_X, first["base"]), db.Point(VSS_X, top), RAIL)
        for previous, current in zip(placed, placed[1:]):
            group.shapes(layout.layer(*M2)).insert(
                db.Box(min(previous["left"], current["left"]), previous["stub"][1] - 200,
                       max(previous["right"], current["right"]), current["stub"][0] + 200)
            )
        group.shapes(layout.layer(*M2)).insert(
            db.Box(last["left"], last["stub"][1] - 200, last["right"], top)
        )
        for column in (READ_X, READ_B_X):
            box(group, layout, M2, db.Point(column, PIN_BOTTOM), db.Point(column, top), RAIL)
        start = first["base"] + cores[first["family"]][2]["rx"].y + 16000
        box(group, layout, M2, db.Point(VPROG_X, start), db.Point(VPROG_X, top), RAIL)
    return pads, columns, top, pins


def assemble(layout, cores, shifter, built, cut):
    """Build the unfilled bank; returns its terminal names, the per-group member tables and
    every declared pin pad with its net, in top-cell coordinates."""
    check_groups(built, cut)
    top = layout.create_cell(TOP)
    members = {name: [(None if code + REPLICA * replica in cut else code + REPLICA * replica, family)
                      for code, family in built]
               for replica, name in enumerate(GROUPS)}
    placed = {family for table in members.values() for code, family in table if code is not None}
    skip = {f"ro_{family}_read__density_fill" for family in LIBRARIES}
    for family in LIBRARIES:
        if family in placed:
            merge(layout, cores[family][0], cores[family][1], skip)
    merge(layout, shifter[0], shifter[1], set())
    pads, columns, pins = [], [], []
    for name in GROUPS:
        group_pads, group_columns, _, group_pins = place(layout, name, members[name], cores, shifter)
        pads.append(group_pads)
        columns.append(group_columns)
        pins.append(group_pins)
    width = VPROG_X + RAIL // 2 - (VSS_X - RAIL // 2)
    offsets = (0, width + GROUP_GAP)
    for name, offset in zip(GROUPS, offsets):
        top.insert(db.CellInstArray(layout.cell(name).cell_index(), db.Trans(offset, 0)))
    names = []
    for group_pads, offset in zip(pads, offsets):
        for net, point in group_pads.items():
            text(top, layout, db.Point(point.x + offset, point.y), net)
            if net not in names:
                names.append(net)
    for net, y in zip(SUPPLIES, range(STRAP_Y0, STRAP_Y0 + 1000 * len(SUPPLIES), 1000)):
        for group_columns, offset in zip(columns, offsets):
            landing(top, layout, db.Point(group_columns[net] + offset, y), (M2, M3, M4))
        box(top, layout, M4, db.Point(columns[0][net], y),
            db.Point(columns[1][net] + offsets[1], y), WIDTH)
    pins = [(net, box.moved(offset, 0))
            for group_pins, offset in zip(pins, offsets) for net, box in group_pins]
    return names, members, pins


def reference(dest, names, members, rows):
    lines = []
    for family in LIBRARIES:
        lines += (ISOLATION / f"ro_{family}_read.spice").read_text().splitlines()
    lines += (CROSSING / "efuse_ls.spice").read_text().splitlines()
    lines.append(f".subckt {TOP} {' '.join(names)}")
    for name in GROUPS:
        for code, family in members[name]:
            if code is not None:
                lines.append(
                    f"Xcore_{code} en_{code} rx_{code} read read_b vro vss ro_{family}_read")
                lines.append(f"Xshift_{code} rx_{code} ro_clk_{code} vro vprog vss efuse_ls")
    lines.append(".ends")
    lines.append("")
    for code, column in sorted(rows.items()):
        lines.append(f"* {code}: {column}")
    (dest / f"{TOP}.spice").write_text("\n".join(lines) + "\n")


def socket(dest, names, bbox, points):
    pins = []
    for name in names:
        use = "GROUND" if name == "vss" else "POWER" if name in ("vro", "vprog") else "SIGNAL"
        direction = ("INOUT" if use != "SIGNAL" else
                     "OUTPUT" if name.startswith("ro_clk") else "INPUT")
        pins.append({"name": name, "layer": list(LABEL), "x": points[name].x / 1000,
                     "y": points[name].y / 1000, "direction": direction, "use": use})
    (dest / f"{TOP}.socket.json").write_text(json.dumps({
        "schema": "klt.socket/1", "name": TOP,
        "outline": {"x0": bbox.left / 1000, "y0": bbox.bottom / 1000,
                    "x1": bbox.right / 1000, "y1": bbox.top / 1000},
        "pins": pins,
    }, indent=2) + "\n")


def parse_cut(values, built):
    """Turn --cut <address>=<reason> values into {address: reason}; the first = separates them."""
    addresses = {code + replica * REPLICA for code, _ in built for replica in (0, 1)}
    cut = {}
    for value in values:
        text, separator, reason = value.partition("=")
        if not separator:
            raise ValueError(f"--cut {value!r} lacks a reason: use --cut <address>=<reason>")
        try:
            address = int(text.strip())
        except ValueError:
            raise ValueError(f"--cut {value!r} names a non-integer address") from None
        if address not in addresses:
            raise ValueError("--cut names an address that is not a built specimen: "
                             f"{address}")
        if address in cut:
            raise ValueError(f"--cut names address {address} twice")
        if not reason.strip():
            raise ValueError(f"--cut names address {address} with a blank reason")
        cut[address] = reason.strip()
    return cut


def check_groups(built, cut):
    """Refuse a cut set that empties a placement group: the straps need both groups' rails."""
    for replica, name in enumerate(GROUPS):
        group = {code + REPLICA * replica for code, _ in built}
        if group <= cut.keys():
            raise ValueError(f"--cut empties placement group {name}: keep one of {sorted(group)}")


def codes(dest, rows, built, cut):
    table = {}
    for code, family in built:
        addresses = [code, code + REPLICA]
        cut_addresses = [a for a in addresses if a in cut]
        entry = {"status": "cut" if len(cut_addresses) == len(addresses) else "built",
                 "family": family, "addresses": addresses, "cut": cut_addresses}
        if cut_addresses:
            entry["cut_reasons"] = {str(a): cut[a] for a in cut_addresses}
        table[str(code)] = entry
    for code, column in sorted(rows.items()):
        if code not in dict(built):
            table[str(code)] = {"status": "dropped", "reason": column}
    (dest / f"{TOP}.codes.json").write_text(json.dumps(table, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdk", type=Path, required=True, help="pinned gf180mcuD directory")
    parser.add_argument("--out", type=Path, default=HERE)
    parser.add_argument("--fill-script", type=Path,
                        help="offline copy of the pinned GF180 density-fill script")
    parser.add_argument("--cut", action="append", default=[], metavar="ADDRESS=REASON",
                        help="built specimen to leave unbuilt, with the reason recorded under "
                             "its code; its pins are omitted")
    parser.add_argument("--no-trim", action="store_true",
                        help="leave the density fill over the pins: the untrimmed control for "
                             "the landing-window check")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    rows = map_rows()
    built, _ = specimens(rows)
    cut = parse_cut(args.cut, built)
    check_groups(built, cut)
    cores, shifter = inputs()
    layout = db.Layout()
    layout.dbu = 0.001
    names, members, pins = assemble(layout, cores, shifter, built, cut)
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        if args.fill_script:
            code = args.fill_script.read_bytes()
        else:
            with urlopen(FILL_SOURCE, timeout=30) as response:
                code = response.read()
        if hashlib.sha256(code).hexdigest() != FILL_SHA256:
            raise ValueError("The GF180 density-fill script differs from the pinned revision")
        fill_script = scratch / "fill_partitions.py"
        fill_script.write_bytes(code)
        options = db.SaveLayoutOptions()
        options.gds2_write_timestamps = False
        unfilled, filled = scratch / "unfilled.gds", scratch / "filled.gds"
        layout.write(str(unfilled), options)
        subprocess.run(
            [sys.executable, str(fill_script), "--input", str(unfilled), "--output", str(filled),
             "--top", TOP, "--report", str(args.out / f"{TOP}.fill.json")],
            check=True, stdout=subprocess.DEVNULL,
        )
        layout = db.Layout()
        layout.read(str(filled))
        layout.cell("density_fill").name = f"{TOP}__density_fill"
        top = layout.top_cell()
        if not args.no_trim:
            bus_landing.trim(layout, layout.cell(f"{TOP}__density_fill"),
                             bus_landing.window([box for _, box in pins], top.bbox(),
                                                bus_landing.tracks(), layout.dbu))
        stream = args.out / f"{TOP}.gds"
        layout.write(str(stream), options)
        points = {}
        for shape in top.shapes(layout.layer(*LABEL)).each():
            if shape.is_text():
                points.setdefault(shape.text.string, shape.text.trans.disp)
        if set(points) != set(names):
            raise ValueError("The bank labels differ from the netlist terminals")
        socket(args.out, names, top.bbox(), points)
        subprocess.run(
            [KLT, "lef-abstract", str(stream), "--socket", str(args.out / f"{TOP}.socket.json"),
             "--macro-name", TOP, "--cell-library", LIBRARIES["7t"], "--top", TOP,
             "--pdk", "gf180mcuD", "--pdk-root", str(args.pdk.parent.resolve()),
             "--obs-mode", "coarse", "-o", str(args.out / f"{TOP}.lef")],
            check=True, stdout=subprocess.DEVNULL,
        )
    reference(args.out, names, members, rows)
    codes(args.out, rows, built, cut)
    print(f"Assembled {TOP}: {len(names)} pins, outline {top.bbox()}")


if __name__ == "__main__":
    main()
