"""Rebuild the compact core mesh and its routed DEF using OpenROAD."""

import argparse
import json
import os
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tech_lef", type=Path)
    parser.add_argument("cap_lef", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    footprints = json.loads((HERE.parent / "populated-selection.json").read_text())[
        "capacitor_footprints_nm"
    ]
    placements = " ".join(
        f"{name.removeprefix('mim_')} {bounds[0] / 1000:g} {bounds[1] / 1000:g}"
        for name, bounds in sorted(footprints.items())
    )
    paths = {
        "tech_lef": args.tech_lef,
        "cap_lef": args.cap_lef,
        "controller_lef": ROOT / "flow/readout/cryo_char_ctrl.lef",
        "floorplan_v": ROOT / "flow/controller-integration/floorplan.v",
        "out": output,
    }
    # OpenROAD runs the script from the caller's cwd, including through the
    # container wrapper that mounts the checkout and TMPDIR.
    script = output / "build-grid.tcl"
    with script.open("w") as f:
        for name, path in paths.items():
            value = str(path.resolve())
            if any(c in value for c in ("{", "}", "\\", "\n")):
                raise ValueError(f"Unsupported Tcl path {value!r}")
            print(f"set {name} {{{value}}}", file=f)
        print(f"set cap_placements {{{placements}}}", file=f)
        f.write((HERE / "grid.tcl").read_text())
    subprocess.run(
        [os.environ.get("OPENROAD", "openroad"), "-no_init", "-exit", str(script)],
        check=True,
    )


if __name__ == "__main__":
    main()
