"""The one reader of the seven-column table in spec/structure-map.md.

Every generator and check that builds from the map reads it through `read_map`, so a
row the map malformed or repeated fails here the same way for every consumer instead
of only for the ones that happened to validate.
"""

from pathlib import Path
import re
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
MAP = HERE / "structure-map.md"
CODE = re.compile(r"\d+")


class Row(NamedTuple):
    """One table row: the selection code, then the six stripped cells that follow it."""

    code: int
    cell: str
    module: str
    device: str
    geometry: str
    terminals: str
    target: str

    @property
    def worksheet(self):
        """The workbook sheet the row's cell names: `FETModules` for `FETModules!B3`."""
        return self.cell.split("!")[0]


def read_map(path=MAP, *, codes=None):
    """Return `{code: Row}` for the map's table rows in file order.

    A selection code must be in the first of seven columns and may appear only once.
    Empty cells before a code are an error. If `codes` is supplied, return only the
    requested rows and raise an error if any are missing.
    """
    rows = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        # Drop at most one boundary pipe at each end: a second one is an empty cell, not padding.
        line = line[1:] if line.startswith("|") else line
        line = line[:-1] if line.endswith("|") else line
        cells = [cell.strip() for cell in line.split("|")]
        first_value = next((cell for cell in cells if cell), "")
        if not CODE.fullmatch(first_value):
            continue
        if not cells[0]:
            raise ValueError(f"{path}: code {first_value} must be in the first cell")
        if len(cells) != 7:
            raise ValueError(f"{path}: code {cells[0]} does not carry seven cells")
        code = int(cells[0])
        if code in rows:
            raise ValueError(f"code {code} appears twice in the structure map")
        rows[code] = Row(code, *cells[1:])
    if codes is None:
        return rows
    wanted = set(codes)
    missing = wanted - rows.keys()
    if missing:
        raise ValueError(f"{path} does not carry selection codes {sorted(missing)}")
    return {code: row for code, row in rows.items() if code in wanted}
