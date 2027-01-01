"""Stage the PDK and physical abstracts for carrier routing and GDS readback."""

import argparse
import hashlib
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "flow/shuttle-stream")]
import earlier_selection  # noqa: E402
from layout import stored  # noqa: E402

BANK = "layout/selection/banks/sw_bank_26.lef"
LIB = "gf180mcu_fd_sc_mcu7t5v0"
MIM = "885586bdedc93ed69ae53b7a75a382317edf2ce7d913fc5492858c5f505466a0"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("route_pdk", "mim_lef", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    libraries = args.route_pdk / "libs.ref"
    cell = libraries / LIB
    files = {
        "tech.lef": cell / "techlef" / (LIB + "__nom.tlef"),
        "cells.lef": cell / "lef" / (LIB + ".lef"),
        "controller.lef": ROOT / "flow/readout/cryo_char_ctrl.lef",
        "mim.lef": args.mim_lef,
    }
    for directory, pattern in (
        (libraries / "gf180mcu_fd_io/lef", "gf180mcu_fd_io__*.lef"),
        (ROOT / "layout/selection/banks", "sw_bank_*.lef"),
    ):
        files.update({f.name: f for f in directory.glob(pattern)})
    # The carrier records were made on the earlier selection: with
    # CRYO_EARLIER_SELECTION=1, sw_bank_26 is the abstract of the 187 um bank the
    # saved selection block holds, not the rebuilt one.
    if earlier_selection.enabled():
        files["sw_bank_26.lef"] = earlier_selection.path(BANK)
    # Each abstract is read once, so the bytes checked are the bytes staged. All
    # checks come before anything is written: a refused bank, or a saved block that
    # cannot be read, must not leave abstracts a later step would accept.
    staged = {name: source.read_bytes() for name, source in files.items()}
    if hashlib.sha256(staged["mim.lef"]).hexdigest() != MIM:
        raise ValueError("Expected the four physical Kelvin capacitor abstracts")
    check_bank(staged["sw_bank_26.lef"])
    args.output.mkdir(parents=True, exist_ok=True)
    for name, data in staged.items():
        (args.output / name).write_bytes(data)


def check_bank(lef: bytes):
    """Refuse the bytes of a `sw_bank_26` abstract whose SIZE is not that of the cell in the
    saved selection block: the revision `populated-selection.json` names, which is the
    tracked gzip or, for a stored revision, its hash-checked `klt artifact get`. A
    revision that cannot be verified and fetched stops the staging before it writes."""
    import klayout.db as db

    layout = db.Layout()
    layout.read(str(stored.named("selection").path))
    box = layout.cell("sw_bank_26").bbox()
    size = re.search(r"^\s*SIZE\s+(\S+)\s+BY\s+(\S+)\s*;", lef.decode(), re.M)
    if size is None or (round(float(size[1]) / layout.dbu), round(float(size[2]) / layout.dbu)) != (
        box.width(),
        box.height(),
    ):
        raise ValueError(
            "The sw_bank_26 abstract to stage is not the saved block's bank; "
            f"set {earlier_selection.ENV}=1 to stage the one the carrier records used"
        )


if __name__ == "__main__":
    main()
