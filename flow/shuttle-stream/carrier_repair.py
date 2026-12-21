"""The three steps the carrier repair stages share: `read_masks`, `build` and `install`.

A repair stage (`repair_carrier_power.py`, `repair_carrier_antenna.py`,
`isofet_antenna.py`, `isofet_windows.py`, `decoder_antenna.py`) refuses any
parent but its committed one, edits the routed DEF and puts the edited route's
masks into the parent stream. `isofet_antenna.py`, `isofet_windows.py` and
`decoder_antenna.py`
read their parent stream and make their
cuts on it first; `read_masks` then reads the DEF masks. `build` is that
sequence around the stage's own `stream_repair`; `install_stream` is the stream
half of it and hands the stage the saved stream it read back, and `install` is
its mask areas alone. Each stage passes in what it keeps apart: what a layer
may gain and lose, and which layers the saved stream takes from the repaired
DEF."""

import tempfile
from pathlib import Path

import klayout.db as db

from assemble import STACK, on_stream_grid, route_masks, stream
from fixture_routes import check_parent
from layout.carrier import lef_files_in
from layout.gds import write_gds


def read_masks(parent_def, routed, lefs, tech):
    """The DEF masks of the parent and of the repaired DEF, as `(before, after)` in DEF units.

    Call it after the parent stream is read and after the cuts made on that stream. Read the
    stream after the DEF masks instead, and the merged metal comes out as the same polygons in
    another order, so the saved stream has another digest (observed: 5c1945d4… for 890d389d…)
    on identical geometry."""
    libraries = lef_files_in(Path(lefs).resolve())
    before = route_masks(parent_def, Path(tech).resolve(), lefs=libraries)
    after = route_masks(routed, Path(tech).resolve(), lefs=libraries)
    return before, after


def build(parent_def, parent_gds, lefs, tech, out, stream_repair, outputs, record):
    """Refuse another parent, repair it under `out` and move `outputs` out of the scratch directory.

    Returns what the stage's `stream_repair(parent_def, parent_gds, lefs, tech, work)` returns.
    Nothing stays in `out` but `outputs`."""
    check_parent(parent_def, parent_gds, record)
    if parent_def.resolve() == (out / "candidate.def").resolve() or parent_gds.resolve() == (out / "candidate.gds").resolve():
        raise ValueError("Choose an output directory separate from the parent carrier")
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as directory:
        work = Path(directory)
        hashes = stream_repair(parent_def, parent_gds, lefs, tech, work)
        for name in outputs:
            (work / name).replace(out / name)
    return hashes


def install_stream(layout, before, after, gds, changed, rewritten):
    """Replace the parent's route masks on the rewritten layers, save the stream and read it back.

    `before` and `after` are the DEF masks per layer in DEF units. `changed(layer, old, new)` is
    the stage's policy on one layer: the mask area, in nm², that the repair adds to and removes
    from it, as `(added, removed)`, refusing any other change. `rewritten(layer)` says whether
    the saved stream takes that layer from the repaired DEF or keeps the parent's shapes as read.
    Returns the mask area added to and removed from each layer, and the saved stream as read
    back for its check, for the stage's own checks on it: the file is parsed once. The readback
    leaves the saved layer table as the file has it, without a route layer the repair left
    empty, so the stage finds the parent's table when it compares the two."""
    top = layout.top_cell()
    if set(before) != set(after):
        raise ValueError("Repaired DEF changed the foundry layer stack")
    added, removed = {}, {}
    for layer in sorted(after):
        old, new = on_stream_grid(layer, before[layer]), on_stream_grid(layer, after[layer])
        added[layer], removed[layer] = changed(layer, old, new)
        shapes = top.shapes(layout.layer(STACK[layer], 0))
        if not (db.Region(shapes) ^ old).is_empty():
            raise ValueError(f"Parent DEF and GDS disagree on {layer}")
        if rewritten(layer):
            shapes.clear()
            shapes.insert(new.merged() if layer == "Metal4" else new)
    write_gds(layout, gds, cell=top)
    saved = stream(gds)
    saved_top = saved.top_cell()
    for layer in sorted(after):
        index = saved.find_layer(STACK[layer], 0)
        actual = db.Region() if index is None else db.Region(saved_top.shapes(index))
        if not (actual ^ on_stream_grid(layer, after[layer])).is_empty():
            raise ValueError(f"Repaired DEF and saved GDS disagree on {layer}")
    return added, removed, saved


def install(layout, before, after, gds, changed, rewritten):
    """The mask area added to and removed from each layer: `install_stream` without its stream."""
    added, removed, _ = install_stream(layout, before, after, gds, changed, rewritten)
    return added, removed
