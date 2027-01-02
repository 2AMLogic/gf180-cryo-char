#!/usr/bin/env python3
"""Corner STA of the delivered v2 controller: provenance for cryo_char_block.lib (v2).

Runs the analysis shared with v1, `layout/block/controller_sta.py`, on this
directory's cryo_char_ctrl.asbuilt.v and cryo_char_ctrl.spef, and writes
sta/ctrl_v2_sta.json and raw reports under sta/.
Run: PDK_ROOT=... python3 layout/block/controller_v2/sta_ctrl_v2.py
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))

from layout.block import controller_sta  # noqa: E402


def main() -> None:
    controller_sta.run_sta(HERE, "ctrl_v2_sta.json", export_pdk_root=True)


if __name__ == "__main__":
    main()
