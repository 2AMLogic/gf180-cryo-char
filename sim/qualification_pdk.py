"""Identify the GF180D model release used for a T4 leakage measurement."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).with_name("readout")))
from ring_clock import check_pins, pins  # noqa: E402

PAD_FILE = "libs.ref/gf180mcu_fd_io/spice/gf180mcu_fd_io.spice"
DESIGN_FILE = "libs.tech/ngspice/design.ngspice"
LIBRARY_FILES = ("libs.tech/ngspice/sm141064.ngspice", "libs.tech/ngspice/sm141064.spice")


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
