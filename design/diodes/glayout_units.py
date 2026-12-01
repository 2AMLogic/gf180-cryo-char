# /// script
# requires-python = ">=3.10,<3.11"
# dependencies = ["glayout @ git+https://github.com/ReaLLMASIC/gLayout.git@97276267411c193037f9844716f376fcb126c3e6"]
# ///
"""Draw the p-substrate tap ring of an area-diode cell in the pinned gLayout runtime."""

import argparse
from pathlib import Path

from glayout.pdk.gf180_mapped.gf180_mapped import gf180_mapped_pdk
from glayout.primitives.guardring import tapring


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="GDS destination")
    parser.add_argument(
        "--enclose",
        type=float,
        nargs=2,
        required=True,
        metavar=("WIDTH_UM", "HEIGHT_UM"),
        help="inner COMP rectangle the ring encloses",
    )
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    ring = tapring(
        gf180_mapped_pdk,
        enclosed_rectangle=tuple(args.enclose),
        sdlayer="p+s/d",
        horizontal_glayer="met2",
        vertical_glayer="met1",
    )
    ring.name = "substrate_tap"
    ring.write_gds(str(args.output))


if __name__ == "__main__":
    main()
