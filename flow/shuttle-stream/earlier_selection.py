"""The selection-path outputs the committed carrier trials consumed, as kept copies.

`selection-carrier`, `device-carrier` and their routing stages were placed and
routed before #191 rebuilt the selection path. They stay records of that earlier
selection until #90 regenerates them, so a replay of a saved record reads the
copies in `earlier-selection/` through this module, never the current tree.
`earlier-selection/inputs.json` names each copy by the digest the trials'
records already cite.
"""

import gzip
import hashlib
import json
import os
from pathlib import Path

from layout.selection import bus_interface
from specimen_banks import mask_path as current_mask

ENV = "CRYO_EARLIER_SELECTION"
KEPT = Path(__file__).resolve().parent / "earlier-selection"
FILES = json.loads((KEPT / "inputs.json").read_text())["files"]


def enabled():
    """Whether this process replays a saved carrier record: `CRYO_EARLIER_SELECTION=1`.
    One switch for every entry point that reads a selection-path output (LEF
    staging, view cutting, placement, probing, fault controls), so the drivers the
    records digest need no flag of their own."""
    return os.environ.get(ENV) == "1"


def path(name):
    """The kept copy of the selection-path output `name`, in the tree, its content
    carrying the digest `inputs.json` records. A gzip copy stays compressed: KLayout
    reads it, and a digest of the file decompresses it first."""
    kept = KEPT / FILES[name]["file"]
    data = kept.read_bytes()
    if kept.suffix == ".gz":
        data = gzip.decompress(data)
    if hashlib.sha256(data).hexdigest() != FILES[name]["sha256"]:
        raise ValueError(f"{name} is not the file the committed carrier trials consumed")
    return kept


def interface():
    """The bus interface the committed carrier trials were probed against."""
    return bus_interface.load(path("layout/selection/bus-interface.json"))


def mask_path(relative):
    """The mask of specimen bank `relative` as the device-carrier trial consumed it,
    with the socket the view builder reads beside it."""
    name = f"design/{relative}.gds"
    return path(name) if name in FILES else current_mask(relative)
