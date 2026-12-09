"""The block's floorplan: which macro sits where, in either scenario.

The placement is a fixed, reviewable plan rather than a search. The macros
stand in bands, south to north:

* the **core band** holds the readout controller, the small MIM specimens and
  the specimen banks. The controller is at the south of its column, so the
  pins it brings to the block (its clock, reset, the select register's wires
  and its two outputs) leave its south edge and run straight to the block's
  south boundary. Every other column stacks a tall bank under a shorter one,
  and the wide meander bank's column stacks the second small MIM, the isolated
  FETs and the six short switch banks above it.
* the **perimeter-MIM band**, in the scenario that keeps specimens 454 and
  455: at 937 by 781 µm neither fits beside the core band's columns, so they
  take a band of their own.
* the **banks band** holds the remaining selection switch banks in rows,
  tallest and widest first, as the selection routing places them: a row shares
  the bus channel above it, and the rows sit a few micrometres apart.

Between the bands lie the channels the decoder routes and the power straps
cross. Above the banks band the north margin holds the bus trunk and the nine
north pins.

``place`` returns every macro's lower-left corner in block coordinates (the
origin is the block's south-west corner, 1 nm database) and the bands it drew,
so the fit study measures the same placement the builder streams.
"""

from __future__ import annotations

from dataclasses import dataclass

from layout.block.macros import CONTROLLER, Macro

SOUTH_MARGIN_NM = 40_000
SIDE_MARGIN_NM = 30_000
NORTH_MARGIN_MIN_NM = 40_000
GAP_NM = 10_000
ROW_GAP_NM = 10_000
CHANNEL_NM = 140_000
MIM_CHANNEL_NM = 80_000
# One entry per column of the core band, west to east; an entry is one macro or
# a row of macros side by side, and the entries of a column stack south to north.
CORE_COLUMNS: tuple[tuple, ...] = (
    ("dut_moscap_bank",),
    ("dut_area_diode_bank",),
    ("dut_ro_bank",),
    (CONTROLLER, "dut_pres_bank"),
    ("dut_array_pthick", "dut_array_nnative"),
    ("dut_array_nthick", "dut_array_nthin"),
    ("mim_452", "dut_array_pthin"),
    (
        "dut_meander_via_bank",
        "mim_453",
        "dut_isofet_bank",
        ("sw_bank_28", "sw_bank_29", "sw_bank_60"),
        ("sw_bank_30", "sw_bank_31", "sw_bank_62"),
    ),
)
PERIMETER_MIMS = ("mim_454", "mim_455")


@dataclass(frozen=True)
class Placement:
    """One scenario's placement: every kept macro's lower-left corner, the
    outline and the bands, south to north."""

    scenario: str
    width_nm: int
    height_nm: int
    macros: dict[str, tuple[int, int]]
    bands: tuple[dict, ...]
    cut: tuple[int, ...]
    kept: tuple[str, ...]


def _entry(entries: tuple, macros: dict[str, Macro], x: int, y: int) -> tuple[dict[str, tuple[int, int]], int, int]:
    """One entry's macros left to right at ``x``, ``y``; their corners, the
    entry's width and its height."""
    placed: dict[str, tuple[int, int]] = {}
    width = height = 0
    if isinstance(entries, str):
        entries = (entries,)
    for name in entries:
        macro = macros[name]
        placed[name] = (x + width, y)
        width += macro.width_nm + GAP_NM
        height = max(height, macro.height_nm)
    return placed, width - GAP_NM, height


def _core_band(macros: dict[str, Macro], x0: int, y0: int) -> tuple[dict, dict, list[dict]]:
    placed: dict[str, tuple[int, int]] = {}
    columns: list[dict] = []
    x = x0
    for column in CORE_COLUMNS:
        width = height = 0
        y = y0
        names = []
        for entries in column:
            found, w, h = _entry(entries, macros, x, y)
            placed.update(found)
            names.extend(found)
            width = max(width, w)
            height += h + GAP_NM
            y += h + GAP_NM
        columns.append({"macros": names, "width_nm": width, "height_nm": height - GAP_NM})
        x += width + GAP_NM
    tallest = max(column["height_nm"] for column in columns)
    return placed, {"width_nm": x - GAP_NM - x0, "height_nm": tallest}, columns


def _bank_rows(banks: list[Macro], x0: int, y0: int, limit: int) -> tuple[dict, int, list[dict]]:
    """The switch banks in rows, tallest and widest first, each as wide as ``limit`` allows."""
    ordered = sorted(banks, key=lambda m: (-m.height_nm, -m.width_nm, m.name))
    rows: list[list[Macro]] = []
    widths: list[int] = []
    for macro in ordered:
        if rows and widths[-1] + GAP_NM + macro.width_nm <= limit:
            rows[-1].append(macro)
            widths[-1] += GAP_NM + macro.width_nm
        else:
            rows.append([macro])
            widths.append(macro.width_nm)
    placed: dict[str, tuple[int, int]] = {}
    rows_described: list[dict] = []
    y = y0
    for row in rows:
        found, width, height = _entry(tuple(m.name for m in row), {m.name: m for m in row}, x0, y)
        placed.update(found)
        rows_described.append({"macros": list(found), "width_nm": width, "height_nm": height})
        y += height + ROW_GAP_NM
    return placed, y - ROW_GAP_NM, rows_described


def place(scenario: str, macros: dict[str, Macro], contract: dict) -> Placement:
    """Place the macros a scenario keeps inside its outline.

    ``scenario`` is a key of the contract's ``scenarios``. A scenario whose
    outline is fixed (``outline_um`` set) must fit it; one whose outline is
    ``null`` is as tall as its placement needs, rounded up to 10 µm.
    """
    scenarios = contract["scenarios"]
    if scenario not in scenarios:
        raise ValueError(f"the contract has no scenario {scenario!r}")
    spec = scenarios[scenario]
    cut = tuple(spec["cut"])
    for code in cut:
        if sum(1 for m in macros.values() if m.group == "mim" and code in m.codes) != 1:
            raise ValueError(f"no MIM master serves cut code {code}")
    dropped = {m.name for m in macros.values() if m.group == "mim" and set(m.codes) & set(cut)}
    kept = tuple(sorted(set(macros) - dropped))
    fixed = spec.get("outline_um")
    region = contract["region"]
    width = (fixed or region)["width_um"] * 1000
    x0, y0 = SIDE_MARGIN_NM, SOUTH_MARGIN_NM
    limit = width - 2 * SIDE_MARGIN_NM

    placed, core, columns = _core_band(macros, x0, y0)
    bands = [dict(core, name="core", bottom_nm=y0, columns=columns)]
    y = y0 + core["height_nm"] + CHANNEL_NM
    perimeter = [name for name in PERIMETER_MIMS if name in kept]
    if perimeter:
        found, used, height = _entry(tuple(perimeter), macros, x0, y)
        placed.update(found)
        bands.append({"name": "perimeter-mim", "bottom_nm": y, "width_nm": used, "height_nm": height})
        y += height + MIM_CHANNEL_NM
    banks = [macros[name] for name in kept if macros[name].group == "selection" and name not in placed]
    found, top, rows = _bank_rows(banks, x0, y, limit)
    placed.update(found)
    bands.append({"name": "banks", "bottom_nm": y, "height_nm": top - y, "rows": rows})
    if set(placed) != set(kept):
        raise ValueError(f"the plan places no {sorted(set(kept) - set(placed))}")

    needed = top + NORTH_MARGIN_MIN_NM
    if fixed:
        height = fixed["height_um"] * 1000
        if needed > height:
            raise ValueError(
                f"the {scenario} placement needs {needed / 1000:.1f} µm of height; the outline is {height / 1000:.1f} µm"
            )
    else:
        height = -(-needed // 10_000) * 10_000
    return Placement(scenario, width, height, placed, tuple(bands), cut, kept)
