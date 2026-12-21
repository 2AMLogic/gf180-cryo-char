"""Identify the GF180D model release used for a qualification measurement.

sim/pdk.json is the one description of the install's model files: the harness
composes decks from it, so the digest check names exactly those files.
"""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).with_name("readout")))
sys.path.insert(0, str(Path(__file__).parents[1]))
from ring_clock import check_pins, pins  # noqa: E402
from sim.harness.pdk import (  # noqa: E402
    CONFIG_FILENAME,
    Pdk,
    PdkConfigError,
    PdkNotFound,
    SIM_DIR,
    find_pdk,
)
from sim.harness.strict_json import no_duplicate_keys  # noqa: E402

PAD_FILE = "libs.ref/gf180mcu_fd_io/spice/gf180mcu_fd_io.spice"
CONFIG = json.loads((SIM_DIR / CONFIG_FILENAME).read_text(), object_pairs_hook=no_duplicate_keys)
PDK_NAME = CONFIG["name"]
DESIGN_FILE = CONFIG["design_include"]
MODEL_LIB = CONFIG["model_lib"]
LIBRARY_FILES = (MODEL_LIB, str(Path(MODEL_LIB).with_suffix(".spice")))


def harness_pdk(path=None):
    """Return the GF180D install as the harness sees it.

    ``path`` names a variant directory; without it the harness's own resolution
    order applies (sim/harness/pdk.py). Local configuration can select the
    install location. The deck must use the files named by sim/pdk.json so
    check_inputs verifies the same inputs.
    """
    if path is None:
        pdk = find_pdk(SIM_DIR)
        for key, selected, pinned in (
            ("model_lib", pdk.model_lib_rel, MODEL_LIB),
            ("design_include", pdk.design_include_rel, DESIGN_FILE),
        ):
            if selected != pinned:
                raise PdkConfigError(
                    f"GF180D qualification requires {key}={pinned!r} "
                    f"from sim/{CONFIG_FILENAME}. Discovery selected {selected!r}"
                )
        return pdk
    path = Path(path).resolve()
    pdk = Pdk(name=PDK_NAME, path=path, variant=path.name, source="--pdk",
              model_lib_rel=MODEL_LIB, design_include_rel=DESIGN_FILE)
    if not pdk.model_lib.is_file():
        raise PdkNotFound(
            f"{path} does not look like a {PDK_NAME} variant directory "
            f"(expected {pdk.model_lib})."
        )
    return pdk


def check_inputs(pdk, *, include_pad):
    release = (pdk / "SOURCES").read_text().strip()
    releases = pins("releases")
    if release not in releases:
        raise ValueError(f"Unrecognized GF180D release: {release}")
    open_pdks = pins("open_pdks")
    selected = {DESIGN_FILE: open_pdks[DESIGN_FILE]}
    selected.update({name: releases[release] for name in LIBRARY_FILES})
    if include_pad:
        selected[PAD_FILE] = pins("pad")[PAD_FILE]
    check_pins(pdk, selected)
