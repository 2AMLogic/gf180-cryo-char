"""Shared GF180D shuttle-carrier contracts and KLayout LEF/DEF / LayoutDiff helpers.

Constants at module scope stay pure Python so stdlib-only commands (such as
``python3 -m layout.netlist emit`` and ``request``) import this module without
requiring ``klayout`` to be installed. KLayout helpers import ``klayout.db``
lazily on call.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

STACK: dict[str, int] = {
    "Metal1": 34,
    "Via1": 35,
    "Metal2": 36,
    "Via2": 38,
    "Metal3": 42,
    "Via3": 40,
    "Metal4": 46,
    "Via4": 41,
    "Metal5": 81,
    "Via5": 82,
    "MetalTop": 53,
}
ROUTED_LAYERS: frozenset[int] = frozenset(STACK.values())
# Callers that stream shapes out of a carrier must iterate ``sorted(FRAME_LAYERS)``
# so GDS layer order stays deterministic ((0, 0) before (81, 10)).
FRAME_LAYERS: frozenset[tuple[int, int]] = frozenset({(0, 0), (81, 10)})
MARKS: frozenset[str] = frozenset(
    {
        "sealring",
        "gf180mcu_ws_ip__shuttle_id",
        "gf180mcu_ws_ip__project_id",
        "gf180mcu_ws_ip__marker",
        "gf180mcu_ws_ip__logo",
        "gf180mcu_ws_ip__qrcode_id",
    }
)
# Mapping from KLayout simple-transform mnemonic to DEF orientation.
ORIENT: dict[str, str] = {
    "r0": "N",
    "r90": "W",
    "r180": "S",
    "r270": "E",
    "m0": "FS",
    "m45": "FW",
    "m90": "FN",
    "m135": "FE",
}
# Foundry shuttle pairing between I/O supply rails and core supply rails.
SUPPLY_PAIRS: dict[str, str] = {"DVDD": "VDD", "DVSS": "VSS"}


def carrier_lef_files(harness: Path) -> list[Path]:
    """Return the carrier harness LEF stack with ``tech.lef`` first."""
    root = Path(harness)
    return [
        root / name for name in ("tech.lef", "ctrl.lef", "mim.lef", "ties.lef")
    ] + sorted(root.glob("gf180mcu_fd_io__*.lef"))


def lef_files_in(lef_dir: Path) -> list[Path]:
    """Return every ``*.lef`` in ``lef_dir``, placing ``tech.lef`` first when present."""
    root = Path(lef_dir)
    tech = root / "tech.lef"
    rest = [p for p in sorted(root.glob("*.lef")) if p.name != "tech.lef"]
    return ([tech] if tech.is_file() else []) + rest


def cells_match(a, b) -> bool:
    """Compare two KLayout cells after equalising their layouts' layer tables.

    ``LayoutDiff`` treats a missing layer declaration as a difference even when
    both cells are empty on that layer.
    """
    import klayout.db as db

    la, lb = a.layout(), b.layout()
    for info in la.layer_infos():
        lb.layer(info)
    for info in lb.layer_infos():
        la.layer(info)
    return bool(db.LayoutDiff().compare(a, b, 0, 0))


def read_def_layout(
    def_path: Path,
    technology: Path,
    lef_files: Sequence[Path] | None = None,
    *,
    lef_dir: Path | None = None,
    dbu: float = 0.0005,
):
    """Read a DEF file through KLayout's LEF/DEF reader at the expected DBU."""
    import klayout.db as db

    if (lef_files is None) == (lef_dir is None):
        raise ValueError("Pass exactly one of lef_files or lef_dir")
    resolved = lef_files_in(lef_dir) if lef_dir is not None else list(lef_files)
    tech = db.Technology()
    tech.load(str(technology))
    options = tech.load_layout_options
    config = options.lefdef_config
    config.dbu = dbu
    # Read the explicit library list once, including when the DEF shares its directory.
    config.read_lef_with_def = False
    # KLayout resolves relative library names against the DEF directory.
    config.lef_files = [str(Path(p).resolve()) for p in resolved]
    options.lefdef_config = config
    layout = db.Layout()
    layout.read(str(def_path), options)
    if layout.dbu != dbu:
        raise ValueError(f"Unexpected DEF scale in {def_path}: {layout.dbu} != {dbu}")
    return layout
