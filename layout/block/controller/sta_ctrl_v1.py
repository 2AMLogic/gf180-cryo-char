#!/usr/bin/env python3
"""Corner STA of the delivered v1 controller: provenance for the ADDR setup/hold in cryo_char_block.lib.

Runs the analysis shared with v2, `layout/block/controller_sta.py`, on this
directory's as-built netlist and its extracted SPEF.
Writes sta/ctrl_v1_sta.json and the raw reports under sta/.

Not modelled: the clock-tree insertion delay between the CLK pin and the flops
(ideal clock). Run: PDK_ROOT=... python3 layout/block/controller/sta_ctrl_v1.py
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))

from layout.block import controller_sta  # noqa: E402


def main() -> None:
    controller_sta.run_sta(HERE, "ctrl_v1_sta.json", export_pdk_root=False)


if __name__ == "__main__":
    main()
