"""Fault controls: open or bridge one oscillator, Kelvin or passive route on a copy of the stream.

Each fault is one Metal2 rectangle, in nanometres, removed from or added to the
top cell. The carrier probe has to refuse every copy this writes. `record` writes
each copy of the joint oscillator and Kelvin stream, with the pad-control open
of the stage before, runs the probe on it and saves what the probe said.
`record-passives` does the same on the passive stream with the faults on its own
routes added, so the stages before it are opened and bridged again under the
passive wires."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import tempfile

import klayout.db as db

from assemble import digest, stream
from layout.selection import route
from open_pad_control import open_route

METAL2 = (36, 0)
KELVIN_MARKER = (110, 12)
# Name: (cut or bridge, box, routes the box must touch).
FAULTS = {
    # 0.8 µm out of the F1_465 trunk, 71 µm north of the specimen bank.
    "open-kelvin": ("cut", (542920, 3349600, 543480, 3350400), 1),
    # F1_465 to S1_465, 21 µm north of the bank and ahead of the specimen.
    "bridge-kelvin": ("bridge", (539280, 3299860, 543200, 3300140), 2),
    # The same two faults on site 481, the last specimen to be connected:
    # 0.8 µm out of the F1_481 trunk, and F1_481 to S1_481 ahead of the specimen.
    "open-kelvin-481": ("cut", (1106280, 3349600, 1106840, 3350400), 1),
    "bridge-kelvin-481": ("bridge", (1106560, 3299860, 1111600, 3300140), 2),
    # The metered supply ring_vro to its return ring_vss, where their routes end
    # 0.54 µm apart at the oscillator bank's two supply contacts.
    "bridge-supplies": ("bridge", (3066860, 4659060, 3067680, 4659340), 2),
}
# Faults on the routes the passive stage adds to the joint stream.
PASSIVE_FAULTS = {
    # 0.8 µm out of the MOSCAP force trunk F1_425, where it runs alone.
    "open-passive": ("cut", (2086840, 4650000, 2087400, 4650800), 1),
    # The precision-resistor sense wire S1_459 to the Kelvin force wire F1_465
    # that the stage before fixed, on the next track.
    "bridge-passive-to-fixed": ("bridge", (469840, 3549860, 470400, 3550140), 2),
    # Two wires of this stage on neighbouring tracks, S2_462 and S1_463.
    "bridge-passives": ("bridge", (467040, 3599860, 467600, 3600140), 2),
}
EVERY_FAULT = FAULTS | PASSIVE_FAULTS
# The open that open_pad_control.py cuts into a route fixed by the stage before.
PAD_CONTROL = "open-pad-control"


def apply_fault(source, output, name):
    kind, box, wires = EVERY_FAULT[name]
    layout = stream(source)
    top = layout.top_cell()
    shapes = top.shapes(layout.layer(*METAL2))
    area = db.Region(db.Box(*box))
    # Shapes read from a cell keep their property set, and shapes with
    # different property sets do not merge. Drop it so a bridge joins its wires.
    metal = db.Region(shapes)
    metal.remove_properties()
    metal = metal.merged()
    everything = db.Region(
        top.begin_shapes_rec_touching(layout.layer(*METAL2), area.bbox())
    ).merged()
    routes = metal.interacting(area)
    touched = routes.count()
    if touched != wires or everything.interacting(area).count() != wires:
        raise ValueError(f"{name} touches {touched} routes instead of {wires}")
    marker = db.Region(top.begin_shapes_rec(layout.layer(*KELVIN_MARKER)))
    if not (marker & area).is_empty():
        raise ValueError(f"{name} lies on a resistor body, which the probe cuts")
    if kind == "cut":
        if (metal & area).area() != 280 * area.bbox().height():
            raise ValueError(f"{name} does not cross exactly one minimum-width route")
        changed = metal - area
    else:
        changed = (metal + area).merged()
        joined = changed.interacting(area)
        if joined.count() != 1 or not (routes - joined).is_empty():
            raise ValueError(f"{name} does not join its two routes")
    shapes.clear()
    shapes.insert(changed)
    options = route.options()
    options.select_cell(top.cell_index())
    layout.write(str(output), options)


def refusal(name, source, definition, lefs, scratch):
    """Write one faulty copy and return its digest and the probe's refusal."""
    from probe_carrier import probe

    copy = Path(scratch) / f"{name}.gds"
    if name == PAD_CONTROL:
        open_route(source, copy)
    else:
        apply_fault(source, copy, name)
    try:
        probe(copy, definition, lefs, preview=True)
    except ValueError as error:
        return name, {"gds_sha256": digest(copy), "probe_refusal": str(error)}
    raise ValueError(f"The probe accepted the {name} fault")


def record(source, definition, lefs, scratch, faults=FAULTS):
    names = [*sorted(faults), PAD_CONTROL]
    with ProcessPoolExecutor(len(names)) as pool:
        jobs = [
            pool.submit(refusal, name, source, definition, lefs, scratch)
            for name in names
        ]
        faults = dict(job.result() for job in jobs)
    return {"source_gds_sha256": digest(source), "faults": faults}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    records = {"record": FAULTS, "record-passives": EVERY_FAULT}
    parser.add_argument("fault", choices=[*sorted(EVERY_FAULT), *records])
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path, help="faulty GDS, or the record to write")
    parser.add_argument("--probe", nargs=2, type=Path, metavar=("DEF", "LEFS"))
    args = parser.parse_args()
    if args.fault not in records:
        apply_fault(args.source, args.output, args.fault)
    elif not args.probe:
        parser.error(f"{args.fault} needs --probe DEF LEFS")
    else:
        with tempfile.TemporaryDirectory() as scratch:
            result = record(args.source, *args.probe, scratch, records[args.fault])
        args.output.write_text(json.dumps(result, indent=2) + "\n")
