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

    A line whose first cell is a selection code must carry all seven columns, and a
    code may appear once; both are errors, never a skipped row. `codes` names the rows
    a caller builds: the result then holds exactly those, and a missing code is an
    error.
    """
    rows = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        # Drop at most one boundary pipe at each end: a second one is an empty cell, not padding.
        line = line[1:] if line.startswith("|") else line
        line = line[:-1] if line.endswith("|") else line
        cells = [cell.strip() for cell in line.split("|")]
        if not CODE.fullmatch(cells[0]):
            continue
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
