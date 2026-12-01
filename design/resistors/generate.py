# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.14"]
# ///
"""Build the GF180D precision-resistor bank from the eight map rows, two replicas each."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.request import urlopen

import klayout.db as db

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from layout.selection import landing  # noqa: E402

MAP = HERE.parents[1] / "spec" / "structure-map.md"
CODES = range(456, 464)
REPLICAS = (0, 1)
TOP = "pres_bank"
FILL_SOURCE = "https://raw.githubusercontent.com/2AMLogic/gf180-efuse-otp/5ff12fe481ca9c52c653896f298aea3241184c51/layout/fill_partitions.py"
FILL_SHA256 = "945cf0d3ebac6e2342eb029c3e293320e28dea642fa928d18b65f8c1916c8c17"
POLY2, PPLUS, CONTACT, METAL1, VIA1, METAL2 = (30, 0), (31, 0), (33, 0), (34, 0), (35, 0), (36, 0)
SAB, RESISTOR, RES_MK, COMP = (49, 0), (62, 0), (110, 5), (22, 0)
LABEL = 10
# Kelvin head after the PDK PCell's construction: the salicided poly end
# carries an inner sense island and an outer force island, each with its own
# contact row and Metal1; both leave on Metal2 past the body edge.
HEAD = 1350
SENSE_Y, FORCE_Y = 460, 1150
ISLAND = 400
PIN_X = 500
SENSE_X = 700
STUB = 2000
SIDE = 1200
BAND = 30000
MARGIN = 30000
RING = 16000
LIBRARY = "gf180mcu_fd_sc_mcu7t5v0"


def rows():
    """Read codes 456-463 from the map's target column: device and drawn W x L."""
    found = {}
    for line in MAP.read_text().splitlines():
        if not re.match(r"^\| (45[6-9]|46[0-3]) \|", line):
            continue
        code, cell, module, _, _, terminals, target = (
            s.strip() for s in line.strip("|").split("|")
        )
        device, geometry = target.split(", ", 1)
        width, length = (float(x) for x in re.match(r"([\d.]+) × ([\d.]+)", geometry).groups())
        found[int(code)] = {
            "device": device,
            "w_um": width,
            "l_um": length,
            "module": module,
            "terminals": terminals,
        }
    if set(found) != set(CODES):
        raise ValueError("The map does not carry the eight precision-resistor rows")
    return found


def pin(code, replica, role):
    return f"d{code}_{replica}_{role}"


TERMINALS = [pin(c, r, role) for r in REPLICAS for c in CODES for role in ("F1", "S1", "F2", "S2")]
# The pinned deck joins both contacts of one end into one terminal, so LVS names
# each end by its force pin and carries the sense pin only as a label.
FORCED = [pin(c, r, role) for r in REPLICAS for c in CODES for role in ("F1", "F2")]


def pinned_fill(path):
    """The shared GF180 density-fill script, verified against its pinned digest."""
    code = path.read_bytes() if path else urlopen(FILL_SOURCE, timeout=30).read()
    if hashlib.sha256(code).hexdigest() != FILL_SHA256:
        raise ValueError("The GF180 density-fill script differs from the pinned revision")
    return code


def resistor(layout, code, row):
    """Draw one four-terminal resistor with its body along y and end 1 on top."""
    length, width = round(row["l_um"] * 1000), round(row["w_um"] * 1000)
    half = width // 2
    high = row["device"] == "ppolyf_u_1k"
    sab_end = 100 if high else 0
    # The PCell's 0.28 um width-direction overlap, widened to meet SB.13's 2 um².
    sab_side = max(280, math.ceil((2_100_000 / (length + 2 * sab_end) - width) / 40) * 20)
    cell = layout.create_cell(f"pres_{code}")

    def box(layer, x0, y0, x1, y1):
        cell.shapes(layout.layer(*layer)).insert(db.Box(x0, y0, x1, y1))

    box(RES_MK, -half, 0, half, length)
    box(SAB, -half - sab_side, -sab_end, half + sab_side, length + sab_end)
    box(POLY2, -half, -HEAD, half, length + HEAD)
    if high:
        box(PPLUS, -half - 180, length, half + 180, length + HEAD + 180)
        box(PPLUS, -half - 180, -HEAD - 180, half + 180, 0)
        box(RESISTOR, -half - 400, -HEAD - 400, half + 400, length + HEAD + 400)
    else:
        box(PPLUS, -half - 300, -HEAD - 300, half + 300, length + HEAD + 300)
    span = (half - 180) // 500
    columns = [k * 500 for k in range(-span, span + 1)]
    sense_x, force_x = half + PIN_X, -half - PIN_X
    for base, sign in ((length, 1), (0, -1)):

        def ybox(layer, x0, x1, near, far, base=base, sign=sign):
            y0, y1 = sorted((base + sign * near, base + sign * far))
            box(layer, x0, y0, x1, y1)

        for centre in (SENSE_Y, FORCE_Y):
            ybox(METAL1, -half, half, centre - ISLAND // 2, centre + ISLAND // 2)
            for x in columns:
                ybox(CONTACT, x - 110, x + 110, centre - 110, centre + 110)
            ybox(VIA1, -130, 130, centre - 130, centre + 130)
        ybox(METAL2, -ISLAND // 2, sense_x + ISLAND // 2, SENSE_Y - ISLAND // 2, SENSE_Y + ISLAND // 2)
        ybox(METAL2, sense_x - ISLAND // 2, sense_x + ISLAND // 2, SENSE_Y - ISLAND // 2, STUB)
        ybox(METAL2, force_x - ISLAND // 2, ISLAND // 2, FORCE_Y - ISLAND // 2, FORCE_Y + ISLAND // 2)
        ybox(METAL2, force_x - ISLAND // 2, force_x + ISLAND // 2, FORCE_Y - ISLAND // 2, STUB)
    return cell


def ring(top, layout, width, height):
    """P+ substrate ring inside the fill border, tied to vss at both side edges."""

    def frame(layer, near, far):
        outer = db.Box(near, near, width - near, height - near)
        inner = db.Box(far, far, width - far, height - far)
        top.shapes(layout.layer(*layer)).insert(db.Region(outer) - db.Region(inner))

    frame(COMP, RING - 180, RING + 180)
    frame(PPLUS, RING - 340, RING + 340)
    frame(METAL1, RING - 190, RING + 190)
    contact = top.shapes(layout.layer(*CONTACT))
    for x in range(RING, width - RING + 1, 500):
        for y in (RING, height - RING):
            contact.insert(db.Box(x - 110, y - 110, x + 110, y + 110))
    for y in range(RING + 500, height - RING, 500):
        for x in (RING, width - RING):
            contact.insert(db.Box(x - 110, y - 110, x + 110, y + 110))
    # A Metal1 tab from the ring to each side edge carries the vss pin's via.
    y = height // 2
    metal1, via1, metal2 = (top.shapes(layout.layer(*l)) for l in (METAL1, VIA1, METAL2))
    labels = top.shapes(layout.layer(METAL2[0], LABEL))
    metal1.insert(db.Box(0, y - 190, RING - 190, y + 190))
    metal1.insert(db.Box(width - RING + 190, y - 190, width, y + 190))
    pads = []
    for pad in (db.Box(0, y - 300, 600, y + 300), db.Box(width - 600, y - 300, width, y + 300)):
        via = pad.center().x
        metal2.insert(pad)
        via1.insert(db.Box(via - 130, y - 130, via + 130, y + 130))
        labels.insert(db.Text("vss", db.Trans(via, y)))
        pads.append(["vss", via, y, pad.left, pad.bottom, pad.right, pad.top])
    return pads


def bank(layout, table, codes):
    """One row of sixteen cells: replica 0 then replica 1, codes ascending.

    Force columns run straight to the macro edge; each sense column jogs
    beside its force column in the fill band so the pair blocks one band
    of density fill instead of two.
    """
    top = layout.create_cell(TOP)
    longest = max(row["l_um"] for row in table.values())
    height = round(longest * 1000) + 2 * (STUB + BAND)
    height += -(height - 2 * RING) % 500
    centre = height // 2
    x = MARGIN
    pins, placements, boxes = [], {}, []
    metal = top.shapes(layout.layer(*METAL2))
    labels = top.shapes(layout.layer(METAL2[0], LABEL))
    for replica in REPLICAS:
        for code in codes:
            row = table[code]
            length, half = round(row["l_um"] * 1000), round(row["w_um"] * 1000) // 2
            cx = x + half + SIDE
            dy = centre - length // 2
            top.insert(db.CellInstArray(layout.cell(f"pres_{code}").cell_index(), db.Trans(cx, dy)))
            placements[f"{code}_{replica}"] = [cx, dy]
            for upper in (True, False):
                stub = dy + length + STUB if upper else dy - STUB
                sign = 1 if upper else -1
                far = height if upper else 0
                force_x = cx - half - PIN_X
                sense_x = force_x + SENSE_X
                force = db.Box(force_x - ISLAND // 2, min(stub, far), force_x + ISLAND // 2, max(stub, far))
                sense = db.Box(sense_x - ISLAND // 2, min(stub, far), sense_x + ISLAND // 2, max(stub, far))
                for column in (force, sense):
                    metal.insert(column)
                metal.insert(db.Box(sense_x - ISLAND // 2, min(stub, stub + sign * ISLAND),
                                    cx + half + PIN_X + ISLAND // 2, max(stub, stub + sign * ISLAND)))
                for role, gx, column in (("F1" if upper else "F2", force_x, force), ("S1" if upper else "S2", sense_x, sense)):
                    labels.insert(db.Text(pin(code, replica, role), db.Trans(gx, far - sign * 300)))
                    pins.append([pin(code, replica, role), gx, far - sign * 300])
                    boxes.append([pin(code, replica, role), column.left, column.bottom, column.right, column.top])
            x += 2 * (half + SIDE)
    width = x + MARGIN
    width += -(width - 2 * RING) % 500
    pads = ring(top, layout, width, height)
    return top, {"outline_nm": [0, 0, width, height], "pins_nm": pins + [pad[:3] for pad in pads],
                 "pin_boxes_nm": boxes + [pad[:1] + pad[3:] for pad in pads], "placements_nm": placements}


def reference(table, dest):
    lines = [
        "* GF180D precision-resistor bank: codes 456-463, replica 0 and 1 (ADDR[9]).",
        "* The pinned deck joins every contact on one poly end into one terminal, so each",
        "* sense terminal rides its force net here; the Kelvin probe in verify.py proves the four wires.",
        ".subckt " + TOP + " " + " ".join(FORCED + ["vss"]),
    ]
    for replica in REPLICAS:
        for code in CODES:
            row = table[code]
            lines.append(
                f"X{code}_{replica} {pin(code, replica, 'F1')} {pin(code, replica, 'F2')} vss "
                f"{row['device']} r_length={row['l_um']:g}u r_width={row['w_um']:g}u"
            )
    lines.append(".ends " + TOP)
    dest.write_text("\n".join(lines) + "\n")


def options():
    save = db.SaveLayoutOptions()
    save.gds2_write_timestamps = False
    return save


def generate(dest, fill_script, scratch, codes=CODES, trim=True):
    """Write the filled bank; a code subset gives a solo macro for cell checks
    and `trim=False` the untrimmed control for the landing check."""
    table = rows()
    layout = db.Layout()
    layout.dbu = 0.001
    for code in codes:
        resistor(layout, code, table[code])
    _, interface = bank(layout, table, codes)
    unfilled, filled = scratch / "unfilled.gds", scratch / "filled.gds"
    layout.write(str(unfilled), options())
    subprocess.run(
        [sys.executable, str(fill_script), "--input", str(unfilled), "--output", str(filled),
         "--top", TOP, "--report", str(dest / "pres_bank.fill.json")],
        check=True, stdout=subprocess.DEVNULL,
    )
    layout = db.Layout()
    layout.read(str(filled))
    fill = layout.cell("density_fill")
    fill.name = TOP + "__density_fill"
    if trim:
        landing.trim(layout, fill, landing.window(
            [db.Box(x0, y0, x1, y1) for _, x0, y0, x1, y1 in interface["pin_boxes_nm"]],
            db.Box(*interface["outline_nm"]), landing.tracks(), layout.dbu))
    layout.write(str(dest / "pres_bank.gds"), options())
    if codes == CODES:
        reference(table, dest / "pres_bank.spice")
        (dest / "pres_bank.socket.json").write_text(json.dumps(socket(interface), indent=2) + "\n")
    return interface


def socket(interface):
    """The placeable macro's contract for `klt socket-check` and `klt lef-abstract`.

    klt 0.9.2 writes one LEF PIN block per entry, so the second vss pad stays
    out of the descriptor; it carries the same label in the stream.
    """
    pins = {}
    for name, x, y in interface["pins_nm"]:
        pins.setdefault(name, [x, y])
    return {
        "schema": "klt.socket/1",
        "name": TOP,
        "outline": dict(zip(("x0", "y0", "x1", "y1"), (v / 1000 for v in interface["outline_nm"]), strict=True)),
        "pins": [
            {"name": name, "layer": [METAL2[0], LABEL], "x": x / 1000, "y": y / 1000}
            for name, (x, y) in pins.items()
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdk", type=Path, required=True, help="pinned gf180mcuD directory")
    parser.add_argument("--out", type=Path, default=HERE)
    parser.add_argument("--fill-script", type=Path, help="offline copy of the pinned GF180 density-fill script")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        fill_script = scratch / "fill_partitions.py"
        fill_script.write_bytes(pinned_fill(args.fill_script))
        generate(args.out, fill_script, scratch)


if __name__ == "__main__":
    main()
