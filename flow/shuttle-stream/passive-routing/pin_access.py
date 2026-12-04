"""Reproduce the final F3_422 access or crop its mask for a native foundry check."""

import argparse
import gzip
from pathlib import Path
import re
import sys

import klayout.db as db

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from assemble import stream
from layout.selection.route import options
from prepare_carrier import section, write_section


def refine(raw, archive):
    expected = ("violation type: Metal Spacing srcs: net:F2_422 net:F3_422 "
                "bbox = (1669.0500, 4659.2000) - (1669.2200, 4659.3400) on Layer Metal2")
    if (raw.parent / "detail.drc").read_text().split() != expected.split():
        raise ValueError("Expected the single measured F2_422/F3_422 router finding")
    text = raw.read_text()
    nets = section(text, "NETS")
    lines = nets["F3_422"].splitlines()
    # Center the target access at x = 1669.60 µm and retain the source-side via.
    changes = {
        "NEW Metal2 ( 3338720 9318400 ) ( 3339200 * 0 )": [],
        "NEW Metal2 ( 3338720 9317280 ) ( * 9318400 )":
            ["NEW Metal2 ( 3339200 9317280 ) ( * 9318900 0 )"],
        "NEW Metal1 ( 3338720 9317280 ) ( * 9322880 )":
            ["NEW Metal1 ( 3339200 9317280 ) ( * 9322880 )",
             "NEW Metal1 ( 3338720 9322880 ) ( 3339200 * )"],
        "NEW Metal1 ( 3338720 9317280 ) Via1_HV":
            ["NEW Metal1 ( 3339200 9317280 ) Via1_HV"],
    }
    original = [line.strip() for line in lines]
    if any(original.count(line) != 1 for line in changes):
        raise ValueError("The router produced a different F3_422 pin access")
    new = []
    for line in lines:
        if line.strip() in changes:
            new.extend("      " + segment for segment in changes[line.strip()])
        else:
            new.append(line)
    nets["F3_422"] = "\n".join(new)
    text = write_section(text, "NETS", nets)
    body = re.search(r"^NETS \d+ ;\n.*?^END NETS$", text, re.M | re.S).group() + "\n"
    with archive.open("wb") as output:
        with gzip.GzipFile(filename="", mode="wb", compresslevel=9, fileobj=output, mtime=0) as packed:
            packed.write(body.encode())


def crop(source, output):
    layout = stream(source)
    top = layout.top_cell()
    clip = db.Layout()
    clip.dbu = layout.dbu
    cut = clip.create_cell("pin_access")
    # The native deck needs every mask within 12 µm of the original DRT finding.
    box = db.Box(1657135, 4647270, 1681135, 4671270)
    for index in layout.layer_indices():
        geometry = db.Region(top.begin_shapes_rec_overlapping(index, box)) & db.Region(box)
        if not geometry.is_empty():
            cut.shapes(clip.layer(layout.get_info(index))).insert(geometry)
    clip.write(str(output), options())


def bridge(source, output):
    """Fault control joining passive F3_422 to the previously fixed F1_480."""
    layout = stream(source)
    layout.top_cell().shapes(layout.layer(36, 0)).insert(db.Box(1770060, 4452090, 1770260, 4452980))
    layout.write(str(output), options())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    operations = {"refine": refine, "crop": crop, "bridge": bridge}
    parser.add_argument("operation", choices=operations)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    operations[args.operation](args.source, args.output)
