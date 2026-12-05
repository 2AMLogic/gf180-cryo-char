"""Stage the PDK and physical abstracts for carrier routing and GDS readback."""

import argparse
import hashlib
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[3]
LIB = "gf180mcu_fd_sc_mcu7t5v0"
MIM = "885586bdedc93ed69ae53b7a75a382317edf2ce7d913fc5492858c5f505466a0"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("route_pdk", "mim_lef", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    with args.mim_lef.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != MIM:
            raise ValueError("Expected the four physical Kelvin capacitor abstracts")
    args.output.mkdir(parents=True, exist_ok=True)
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
    for name, source in files.items():
        shutil.copyfile(source, args.output / name)


if __name__ == "__main__":
    main()
