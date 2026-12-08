"""The masters the block places: where each comes from, its size and its pins.

Forty-five macros make up the device characterization structures at the
carrier of ``flow/shuttle-stream/device-carrier``: the readout controller, 29
selection switch banks, four MIM specimens and eleven specimen banks. This
module reads each master's committed GDS once and returns its footprint, the
selection codes it serves and its pin names, so the fit study, the block
builder and the tests describe the same macros.

The eleven specimen banks are placed through their routing views
(``flow/shuttle-stream/specimen_banks.py``), which bring each bank's published
contact names to the top of the macro and carry a LEF abstract; the views are
rebuilt from the committed ``design/`` masks into a scratch directory on every
call, as the carrier records do.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

from layout.lef import parse_macro
from layout.records import sha256_file

LAYOUT_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = LAYOUT_DIR.parent
LABEL_LAYERS = (34, 36, 42, 46, 81)

CONTROLLER = "cryo_char_ctrl"
MIM = (452, 453, 454, 455)
SPECIMEN_BANKS = (
    "array-banks/array_nthin",
    "array-banks/array_pthin",
    "array-banks/array_nthick",
    "array-banks/array_pthick",
    "array-banks/array_nnative",
    "isolated-fets/isofet_bank",
    "moscap/moscap_bank",
    "diodes/area_diode_bank",
    "resistors/pres_bank",
    "meanders/meander_via_bank",
    "ro-isolation/return-trial/bank/ro_bank",
)
# The selection codes a pin name carries: `F1_452`, `S2_481`, `en_482`.
_CODED_PIN = re.compile(r"(?:[FS][1-4]|en)_(\d{3})\Z")
# The ring bank's local return leaves on its own contact and is measured
# through selection pair 2; its supplies are the programmer rail and the
# substrate guard, as the carrier straps them (flow/shuttle-stream/README.md,
# "Oscillator return").
SUPPLY_PINS = {
    "VDD": ("VDD", "vdd", "vprog"),
    "VSS": ("VSS", "vss", "vsub"),
}
NOT_A_SUPPLY = {("dut_ro_bank", "vss")}


@dataclass(frozen=True)
class Macro:
    """One placeable master.

    ``width_nm`` and ``height_nm`` are its LEF abstract's ``SIZE``. A master
    placed by its outline's corner (``by_origin`` false) draws exactly that
    outline; a specimen view is placed by its origin, as the carrier places it.
    """

    name: str
    group: str
    width_nm: int
    height_nm: int
    pins: tuple[str, ...]
    codes: tuple[int, ...]
    gds: Path
    lef: Path
    lef_master: str
    gds_sha256: str
    by_origin: bool = False

    @property
    def area_nm2(self) -> int:
        return self.width_nm * self.height_nm

    def supplies(self) -> dict[str, str]:
        """``{pin: rail}`` for every supply pin, by the rails the block names."""
        found = {}
        for pin in self.pins:
            for rail, names in SUPPLY_PINS.items():
                if pin in names and (self.name, pin) not in NOT_A_SUPPLY:
                    found[pin] = rail
        return found


def _labels(layout, cell) -> list[str]:
    return sorted(
        {
            shape.text.string
            for number in LABEL_LAYERS
            for shape in cell.shapes(layout.layer(number, 10)).each()
            if shape.is_text()
        }
    )


def _codes(name: str, pins: tuple[str, ...]) -> tuple[int, ...]:
    if name.startswith("mim_"):
        return (int(name[4:]),)
    found = set()
    for pin in pins:
        match = _CODED_PIN.search(pin)
        if match:
            found.add(int(match[1]))
    return tuple(sorted(found))


def specimen_views(directory: Path) -> tuple[Path, dict]:
    """The eleven routing views and their abstracts, rebuilt under ``directory``."""
    sys.path[:0] = [str(REPO_ROOT), str(REPO_ROOT / "flow/shuttle-stream")]
    import specimen_banks  # noqa: E402  (a flow script, imported by path)

    gds = directory / "device-views.gds"
    if gds.is_file():
        gds.unlink()
    lefs = directory / "lefs"
    records = specimen_banks.write_views(gds, lefs)
    return gds, records


def catalogue(work: Path | None = None) -> dict[str, Macro]:
    """``{name: Macro}`` for all 45 masters, read from the committed streams.

    ``work`` is the scratch directory the specimen views are rebuilt into
    (``layout/_work/block/views`` by default); nothing under it is committed.
    """
    import klayout.db as db

    work = work or LAYOUT_DIR / "_work" / "block" / "views"
    work.mkdir(parents=True, exist_ok=True)
    macros: dict[str, Macro] = {}

    def read(path: Path):
        layout = db.Layout()
        layout.read(str(path))
        return layout

    def add(layout, cell, group, codes, gds, lef, lef_name, by_origin):
        """One master: its pins and drawing from the GDS, its outline from the
        LEF abstract. A master placed by its outline's corner must draw exactly
        that outline; a specimen view is placed by its origin (as the carrier
        places it) and draws inside it."""
        abstract = parse_macro(lef, lef_name)
        width, height = abstract["size_nm"]
        box = cell.bbox()
        if by_origin:
            if box.left < 0 or box.bottom < 0 or box.right > width or box.top > height:
                raise ValueError(f"{cell.name} draws outside its abstract")
        elif (box.width(), box.height()) != (width, height):
            raise ValueError(f"{cell.name} draws {box.width()} by {box.height()} nm; its abstract says {width} by {height}")
        macros[cell.name] = Macro(
            cell.name, group, width, height, tuple(_labels(layout, cell)), codes, gds, lef, lef_name,
            sha256_file(gds), by_origin,
        )

    banks_path = LAYOUT_DIR / "selection/switch_banks.gds"
    banks = read(banks_path)
    for cell in banks.top_cells():
        add(banks, cell, "selection", (), banks_path,
            LAYOUT_DIR / "selection/banks" / f"{cell.name}.lef", cell.name, False)
    kelvin = LAYOUT_DIR / "mim/mim_kelvin.lef"
    for code in MIM:
        path = LAYOUT_DIR / "mim" / f"mim_{code}.gds"
        layout = read(path)
        add(layout, layout.cell(f"mim_{code}"), "mim", (code,), path, kelvin, f"mim_{code}_kelvin", False)
    controller = REPO_ROOT / "flow/readout/cryo_char_ctrl.gds"
    layout = read(controller)
    add(layout, layout.cell(CONTROLLER), "controller", (), controller,
        REPO_ROOT / "flow/readout/cryo_char_ctrl.lef", CONTROLLER, False)

    views, _ = specimen_views(work)
    layout = read(views)
    for name in sorted(SPECIMEN_BANKS):
        cell = layout.cell(f"dut_{Path(name).name}")
        if cell is None:
            raise ValueError(f"the specimen views do not build a dut_{Path(name).name}")
        pins = tuple(_labels(layout, cell))
        add(layout, cell, "specimen", _codes(cell.name, pins), views,
            work / "lefs" / f"{cell.name}.lef", cell.name, True)
    return macros


def groups(macros: dict[str, Macro]) -> dict[str, dict[str, Macro]]:
    """The catalogue by group, each group by name."""
    found: dict[str, dict[str, Macro]] = {}
    for macro in macros.values():
        found.setdefault(macro.group, {})[macro.name] = macro
    return found
