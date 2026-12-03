# /// script
# requires-python = ">=3.11,<3.12"
# dependencies = ["klayout==0.30.14", "gdsfactory==7.27.2"]
# ///
"""Build the sixteen isolated GF180D transistors and their bank from the structure map."""

import argparse
from contextlib import chdir, redirect_stdout
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.request import urlopen

import klayout.db as db
from gdsfactory.config import CONF

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from layout.selection import landing as bus_landing  # noqa: E402

MAP = ROOT / "spec/structure-map.md"
PINS = HERE / "pcell-pins.json"
TOP = "isofet_bank"
FILL_SOURCE = "https://raw.githubusercontent.com/2AMLogic/gf180-efuse-otp/5ff12fe481ca9c52c653896f298aea3241184c51/layout/fill_partitions.py"
FILL_SHA256 = "945cf0d3ebac6e2342eb029c3e293320e28dea642fa928d18b65f8c1916c8c17"
# Codes removed from the build, each with the reason the README records.
# Every other mapped code is built.
CUT = {}
NMOS_OUTLINE = (-8600, -8600, 11200, 10000)
# Left, right and top pin edges; PMOS bottom follows the foundry PCell outline.
PMOS_OUTLINE = (-2400, 5400, 5200)
CHANNEL = 3000
PERIMETER = 15000
RAIL = 600
WIRE, PAD, VIA, LANDING = 400, 600, 260, 340
COMP, DNWELL, NWELL, LVPWELL, PPLUS, NPLUS, CONTACT = (
    (n, 0) for n in (22, 12, 21, 204, 31, 32, 33)
)
METAL1, VIA1, METAL2, VIA2, METAL3 = ((n, 0) for n in (34, 35, 36, 38, 42))
LABEL2, LABEL3 = (36, 10), (42, 10)
PCELL = dict(
    ld=0.52,
    nf=1,
    grw=0.38,
    bulk="Bulk Tie",
    con_bet_fin=True,
    sd_con_col=1,
    gate_con_pos="top",
)
TERMINALS = ("d", "g", "s", "b")


def rows():
    """The sixteen isolated-transistor rows of the structure map."""
    out = []
    for line in MAP.read_text().splitlines():
        if "| ISOFETs!" not in line:
            continue
        code, _, _, _, geometry, terminals, target = (
            entry.strip() for entry in line.strip("|").split("|")
        )
        model, width, length = re.match(r"(\w+), ([\d.]+) × ([\d.]+)", target).groups()
        source = re.match(r"W=([\d.]+) L=([\d.]+)", geometry).groups()
        pins = dict(re.findall(r"(\d+)=([A-Z])\d", terminals))
        if sorted(pins.values()) != sorted("BDGSX"):
            raise ValueError(
                f"Unexpected isolated-FET terminals at {code}: {terminals}"
            )
        out.append(
            dict(
                code=int(code),
                model=model,
                w=float(width),
                l=float(length),
                source_w=float(source[0]),
                source_l=float(source[1]),
            )
        )
    if [r["code"] for r in out] != list(range(401, 417)):
        raise ValueError("Unexpected isolated-FET map")
    return out


def pinned_fill(path):
    """The shared GF180 density-fill script, verified against its pinned digest."""
    code = path.read_bytes() if path else urlopen(FILL_SOURCE, timeout=30).read()
    if hashlib.sha256(code).hexdigest() != FILL_SHA256:
        raise ValueError(
            "The GF180 density-fill script differs from the pinned revision"
        )
    return code


def check_pins(pdk):
    """Fail unless the FET PCell sources are the pinned open_pdks revision."""
    base = pdk / "libs.tech/klayout/tech/pymacros/cells"
    for name, digest in json.loads(PINS.read_text()).items():
        if hashlib.sha256((base / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"{name} differs from the pinned open_pdks FET PCell")


def snap(value):
    return int(round(value / 20.0)) * 20


class Pen:
    """Shapes drawn into one cell of one layout on the primitive's 10 nm grid."""

    def __init__(self, layout, cell):
        self.layout, self.cell = layout, cell

    def box(self, layer, x0, y0, x1, y1):
        box = db.Box(x0, y0, x1, y1)
        self.cell.shapes(self.layout.layer(*layer)).insert(box)
        return box

    def square(self, layer, x, y, size):
        half = size // 2
        self.box(layer, x - half, y - half, x + half, y + half)

    def wire(self, layer, start, end, width=WIRE):
        (x0, y0), (x1, y1) = start, end
        if (x0 != x1) and (y0 != y1):
            raise ValueError("A route must be Manhattan")
        half = width // 2
        self.box(
            layer,
            min(x0, x1) - half,
            min(y0, y1) - half,
            max(x0, x1) + half,
            max(y0, y1) + half,
        )

    def pad(self, layer, x, y):
        return self.box(layer, x - PAD // 2, y - PAD // 2, x + PAD // 2, y + PAD // 2)

    def label(self, layer, x, y, text):
        self.cell.shapes(self.layout.layer(*layer)).insert(
            db.Text(text, db.Trans(x, y))
        )

    def pin(self, point, name, base=METAL2):
        """A named pad on every metal from `base` to Metal3, labelled on Metal3."""
        x, y = point
        stack = [(METAL2, VIA2)]
        if base == METAL1:
            stack.insert(0, (METAL1, VIA1))
        elif base != METAL2:
            raise ValueError("A pin starts on Metal1 or Metal2")
        for lower, via in stack:
            self.pad(lower, x, y)
            self.square(via, x, y, VIA)
        self.pad(METAL3, x, y)
        self.label(LABEL3, x, y, name)

    def power(self, point, name):
        """A Metal2 pad named on Metal2, as the ring macros label their supplies."""
        box = self.pad(METAL2, *point)
        self.label(LABEL2, *point, name)
        return box


def primitive(row, pdk, scratch):
    """Run the pinned FET PCell for one map row into a layout of its own."""
    isolated = row["model"].startswith("nfet")
    library = str(pdk / "libs.tech/klayout/tech/pymacros")
    if library not in sys.path:
        sys.path.insert(0, library)
    with chdir(scratch):
        with open(os.devnull, "w") as sink, redirect_stdout(sink):
            from cells.fet import nfet, pfet

        CONF.on_layer_missmatch = "warn"
        logging.disable(logging.CRITICAL)
        source = db.Layout()
        source.dbu = 0.001
        device = (nfet if isolated else pfet)()
        pcell = source.register_pcell("fet", device)
        declaration = device.get_parameters()
        names = [parameter.name for parameter in declaration]
        requested = dict(
            w_gate=row["w"],
            l_gate=row["l"],
            volt="3.3V" if row["model"].endswith("03v3") else "6V",
            deepnwell=isolated,
            pcmpgr=isolated,
            **PCELL,
        )
        values = [requested.get(p.name, p.default) for p in declaration]
        coerced = device.coerce_parameters(source, values)
        if any(coerced[names.index(k)] != v for k, v in requested.items()):
            raise ValueError(
                f"The foundry PCell changes the mapped geometry at {row['code']}"
            )
        cell = source.cell(source.add_pcell_variant(pcell, coerced))
    layout = db.Layout()
    layout.dbu = 0.001
    flat = layout.create_cell(f"primitive_{row['code']}")
    copy_shapes(source, cell, layout, flat)
    return layout, flat


def copy_shapes(source, cell, layout, target):
    for index in source.layer_indexes():
        shapes = target.shapes(layout.layer(source.get_info(index)))
        for shape in cell.shapes(index).each():
            shapes.insert(shape)


def bbox(layout, cell, layer):
    return db.Region(cell.shapes(layout.layer(*layer))).merged().bbox()


def terminals(layout, cell):
    """The primitive's four contacted Metal1 pads, by role."""
    boxes = sorted(
        (s.box for s in cell.shapes(layout.layer(*METAL1)).each() if s.is_box()),
        key=lambda box: box.center().y,
    )
    gate = boxes[-1]
    source, drain, body = sorted(boxes[:-1], key=lambda box: box.center().x)
    return {
        "g": gate.center(),
        "s": source.center(),
        "d": drain.center(),
        "b": body.center(),
    }


def landing(pen, pad, metal):
    """A via from a primitive Metal1 pad with a minimal Metal2 landing."""
    pen.square(VIA1, pad.x, pad.y, VIA)
    pen.square(metal, pad.x, pad.y, LANDING)


def straight(pen, pad, side, along, name, base, metal, offset=0):
    """Source, body or gate: a via, then one straight wire to its edge.

    The gate's pad is shifted left so its right edge stays flush with the
    wire and clear of the drain strip rising beside it.
    """
    if metal != METAL1:
        landing(pen, pad, metal)
    if side == "top":
        point = (pad.x + LANDING // 2 - PAD // 2, along - PAD // 2)
        pen.wire(metal, (pad.x, pad.y), (pad.x, point[1]), LANDING)
    else:
        point = (along + PAD // 2 if side == "left" else along - PAD // 2, pad.y)
        pen.wire(metal, (pad.x + offset, pad.y), point, LANDING)
    pen.pin(point, name, base)
    return point


def drain(pen, pad, top, name, base, metal):
    """The drain climbs out between the gate jumper and the body jumper.

    Its pad sits below the gate landing and beside the body tie, so a wide
    landing under the via feeds one strip 0.09 um right of it that rises to
    the top edge; both steps overlap by more than the Metal2 spacing.
    """
    x, y = pad.x, pad.y
    if metal != METAL1:
        landing(pen, pad, metal)
    pen.box(metal, x - 170, y - 170, x + 220, y + 170)
    pen.box(metal, x - 80, y - 110, x + 250, top - PAD // 2)
    point = (x + 430, top - PAD // 2)
    pen.pin(point, name, base)
    return point


def nmos(layout, row, source, cell):
    """An isolated NMOS: the PCell, its DNWELL pickup, the VSS tap and six pins."""
    code = row["code"]
    target = layout.create_cell(f"isofet_{code}")
    copy_shapes(source, cell, layout, target)
    pen = Pen(layout, target)
    well = bbox(source, cell, LVPWELL)
    deep = bbox(source, cell, DNWELL)
    ring = next(
        s.polygon.bbox()
        for s in cell.shapes(source.layer(*METAL1)).each()
        if not s.is_box()
    )
    left, bottom, right, top = NMOS_OUTLINE
    # DNWELL pickup: a contacted N+ strip in the lower band of the deep well,
    # clear of the LVPWELL and enclosed by the DNWELL.
    y0 = snap(deep.bottom + 970)
    cx, cy = snap(well.center().x), snap(y0 + 210)
    count = int((well.width() / 2 - 180) / 255) + 1
    count -= count % 2
    pen.box(COMP, well.left, y0, well.right, y0 + 420)
    pen.box(NPLUS, well.left - 160, y0 - 160, well.right + 160, y0 + 580)
    for k in range(count):
        pen.square(CONTACT, cx + (2 * k - count + 1) * 255, cy, 220)
    pen.box(METAL1, well.left, y0, well.right, y0 + 420)
    pen.square(VIA1, cx, cy, VIA)
    pen.square(METAL2, cx, cy, LANDING)
    pen.wire(METAL2, (cx, cy), (cx, bottom + PAD // 2), LANDING)
    vdd = (cx, bottom + PAD // 2)
    pen.power(vdd, "vdd")
    pads = terminals(source, cell)
    pins = {
        "s": straight(pen, pads["s"], "left", left, f"c{code}_s", METAL2, METAL2, -100),
        "b": straight(
            pen, pads["b"], "right", right, f"c{code}_b", METAL2, METAL2, 100
        ),
        "g": straight(pen, pads["g"], "top", top, f"c{code}_g", METAL2, METAL2),
        "d": drain(pen, pads["d"], top, f"c{code}_d", METAL2, METAL2),
    }
    # The P+ guard ring is the primitive's own; tap it at its upper-right corner.
    x, y = snap(ring.right - 200), snap(ring.top - 200)
    pen.square(VIA1, x, y, VIA)
    pen.square(METAL2, x, y, LANDING)
    pen.wire(METAL2, (x, y), (x, top - PAD // 2), LANDING)
    pins["vss"] = (x, top - PAD // 2)
    pen.power(pins["vss"], "vss")
    pins["vdd"] = vdd
    return target, pins, dict(lvpwell=well, dnwell=deep, guard=ring, pickup=(cx, cy))


def pmos(layout, row, source, cell):
    """A PMOS in its own contacted N-well: the PCell and four pins."""
    code = row["code"]
    target = layout.create_cell(f"isofet_{code}")
    copy_shapes(source, cell, layout, target)
    pen = Pen(layout, target)
    left, right, top = PMOS_OUTLINE
    pads = terminals(source, cell)
    pins = {
        "s": straight(pen, pads["s"], "left", left, f"c{code}_s", METAL1, METAL1),
        "b": straight(
            pen, pads["b"], "right", right, f"c{code}_b", METAL1, METAL1, 100
        ),
        "g": straight(pen, pads["g"], "top", top, f"c{code}_g", METAL1, METAL1),
        "d": drain(pen, pads["d"], top, f"c{code}_d", METAL1, METAL1),
    }
    return target, pins, dict(nwell=bbox(source, cell, NWELL))


def bank(layout, built):
    """Place the built cells in four rows of four and strap the two supplies."""
    top = layout.create_cell(TOP)
    pen = Pen(layout, top)
    width = NMOS_OUTLINE[2] - NMOS_OUTLINE[0]
    pitch = width + CHANNEL
    span = 4 * width + 5 * CHANNEL
    placed = {}
    y = CHANNEL
    for group in range(4):
        height = 0
        for column in range(4):
            code = 401 + 4 * group + column
            if code not in built:
                continue
            cell = layout.cell(f"isofet_{code}")
            box = cell.bbox()
            # Anchor the cell's bounding-box corner, not its origin, on the grid.
            origin = (
                CHANNEL + column * pitch + (width - box.width()) // 2 - box.left,
                y - box.bottom,
            )
            top.insert(db.CellInstArray(cell.cell_index(), db.Trans(*origin)))
            placed[code] = (*origin, y, y + box.height())
            height = max(height, box.height())
        y += height + CHANNEL
    # Supplies: VDD on the left trunk and below each NMOS row, VSS on the
    # right trunk and above each NMOS row, so no two supply rails cross.
    trunk = {"vdd": CHANNEL // 2, "vss": span - CHANNEL // 2}
    reach = {
        "vdd": (trunk["vdd"], trunk["vss"] - RAIL // 2 - 600),
        "vss": (trunk["vdd"] + RAIL // 2 + 600, trunk["vss"]),
    }
    step = {"vdd": -1, "vss": 1}
    rails, pads = {}, {}
    for name in ("vdd", "vss"):
        points = [
            (ox + built[code][name][0], high if step[name] > 0 else low)
            for code, (ox, _, low, high) in placed.items()
            if name in built[code]
        ]
        if not points:
            continue
        centres = sorted({edge + step[name] * CHANNEL // 2 for _, edge in points})
        for centre in centres:
            pen.wire(METAL2, (reach[name][0], centre), (reach[name][1], centre), RAIL)
        for x, edge in points:
            pen.wire(METAL2, (x, edge), (x, edge + step[name] * CHANNEL // 2))
        pen.wire(METAL2, (trunk[name], centres[0]), (trunk[name], centres[-1]), RAIL)
        rails[name] = dict(
            centres=centres,
            pin=(trunk[name], centres[0] if name == "vdd" else centres[-1]),
        )
    # Extend the two supply trunks to opposite corners of a 15 um perimeter
    # so the standalone bank accommodates local GF180 density fill.
    core = top.bbox()
    corners = {
        "vdd": (
            core.left - PERIMETER + RAIL // 2,
            core.bottom - PERIMETER + RAIL // 2,
        ),
        "vss": (
            core.right + PERIMETER - RAIL // 2,
            core.top + PERIMETER - RAIL // 2,
        ),
    }
    for name, end in corners.items():
        if name not in rails:
            continue
        start = rails[name]["pin"]
        elbow = (end[0], start[1])
        pen.wire(METAL2, start, elbow, RAIL)
        pen.wire(METAL2, elbow, end, RAIL)
        pads[name] = pen.power(end, name)
        rails[name]["pin"] = end
    return top, placed, rails, pads


def reference(built_rows, dest):
    """The bank netlist: one transistor per built map row, one pin per terminal.

    The two supplies carry no transistor terminal, so the runset's own
    compare cannot hold them; the extraction record shows their nets.
    """
    pins = [f"c{r['code']}_{t}" for r in built_rows for t in TERMINALS]
    lines = [
        "* Isolated-FET bank reference, generated from structure map rows 401-416.",
        "* vdd: DNWELL pickup of every built NMOS. vss: its P+ guard ring.",
        "* Both are labelled on Metal2 and verified by extraction, not by this netlist.",
        ".subckt isofet_bank " + " ".join(pins),
    ]
    for r in built_rows:
        lines.append(
            f"M{r['code']} c{r['code']}_d c{r['code']}_g c{r['code']}_s c{r['code']}_b "
            f"{r['model']} L={r['l']:g}U W={r['w']:g}U"
        )
    lines.append(".ends")
    dest.write_text("\n".join(lines) + "\n")


def stream_options():
    options = db.SaveLayoutOptions()
    options.dbu = 0.001
    options.gds2_write_timestamps = False
    return options


def isolated_cell(layout, name):
    """One flat cell of the bank in a layout of its own."""
    single = db.Layout()
    single.dbu = 0.001
    copy_shapes(layout, layout.cell(name), single, single.create_cell(name))
    return single


def fill_layout(unfilled, filled, top_name, fill_script, report, pads=None, trim=True):
    """Run the pinned GF180 density-fill script, scope its fill cell to `top_name` and
    cut the landing window of `pads` out of its dummy metal; `trim` off leaves the fill
    over the pins, the untrimmed control."""
    subprocess.run(
        [
            sys.executable,
            str(fill_script),
            "--input",
            str(unfilled),
            "--output",
            str(filled),
            "--top",
            top_name,
            "--report",
            str(report),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    layout = db.Layout()
    layout.read(str(filled))
    layout.cell("density_fill").name = f"{top_name}__density_fill"
    if trim and pads:
        bus_landing.trim(
            layout,
            layout.cell(f"{top_name}__density_fill"),
            bus_landing.window(
                list(pads.values()),
                layout.cell(top_name).bbox(),
                bus_landing.tracks(),
                layout.dbu,
            ),
        )
    layout.write(str(filled), stream_options())
    return json.loads(report.read_text())


def generate(pdk, out, scratch, fill_script, trim=True):
    """Write every cell, the filled bank, its fill report and the reference;
    `trim=False` leaves the fill over the supply pads, the untrimmed control."""
    check_pins(pdk)
    scratch.mkdir(parents=True, exist_ok=True)
    layout = db.Layout()
    layout.dbu = 0.001
    built, record = {}, {}
    for row in rows():
        if row["code"] in CUT:
            continue
        source, cell = primitive(row, pdk, scratch)
        make = nmos if row["model"].startswith("nfet") else pmos
        target, pins, wells = make(layout, row, source, cell)
        built[row["code"]] = pins
        record[row["code"]] = dict(
            pins={k: list(v) for k, v in pins.items()},
            bounding_box_nm=str(target.bbox()),
            wells={k: str(v) for k, v in wells.items()},
        )
    top, placed, rails, pads = bank(layout, built)
    out.mkdir(parents=True, exist_ok=True)
    options = stream_options()
    for code in built:
        isolated_cell(layout, f"isofet_{code}").write(
            str(out / f"isofet_{code}.gds"), options
        )
    unfilled = scratch / f"{TOP}.unfilled.gds"
    filled = out / f"{TOP}.gds"
    layout.write(str(unfilled), options)
    fill_report = fill_layout(
        unfilled, filled, TOP, fill_script, out / f"{TOP}.fill.json", pads, trim
    )
    if not fill_report["all_pass"]:
        raise ValueError(f"{TOP}: density fill did not pass all layers")
    reference([r for r in rows() if r["code"] in built], out / f"{TOP}.spice")
    return dict(
        cells=record,
        placed=placed,
        rails=rails,
        pads={name: [b.left, b.bottom, b.right, b.top] for name, b in pads.items()},
        bounding_box_nm=str(top.bbox()),
        fill=fill_report,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pdk", type=Path, required=True, help="pinned gf180mcuD directory"
    )
    parser.add_argument("--out", type=Path, default=HERE)
    parser.add_argument(
        "--fill-script",
        type=Path,
        help="offline copy of the pinned GF180 density-fill script",
    )
    parser.add_argument(
        "--no-trim",
        action="store_true",
        help="leave the density fill over the supply pads: the untrimmed control for the landing check",
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        fill_script = scratch / "fill_partitions.py"
        fill_script.write_bytes(pinned_fill(args.fill_script))
        generate(
            args.pdk.resolve(), args.out, scratch / "pcell", fill_script, not args.no_trim
        )


if __name__ == "__main__":
    main()
