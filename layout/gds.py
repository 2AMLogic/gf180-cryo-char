"""Deterministic GDSII stream options and writer shared across layout generators,
verifiers and flow scripts (issue #217).

Strips GDSII timestamps so committed streams stay byte-reproducible, while keeping
``layout/klt.py`` free of ``klayout.db``.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from klayout import db


def save_options(
    *, dbu: float | None = None, cell: db.Cell | int | None = None
) -> db.SaveLayoutOptions:
    """Return ``SaveLayoutOptions`` with GDSII timestamps disabled, optional ``dbu``
    override, and optional single-cell selection (by ``db.Cell`` or cell index)."""
    options = db.SaveLayoutOptions()
    options.gds2_write_timestamps = False
    if dbu is not None:
        options.dbu = dbu
    if cell is not None:
        options.select_cell(cell.cell_index() if isinstance(cell, db.Cell) else cell)
    return options


def write_gds(
    layout: db.Layout,
    path: Path | str,
    *,
    dbu: float | None = None,
    cell: db.Cell | int | None = None,
) -> Path:
    """Write ``layout`` to ``path`` deterministically and return ``Path(path)``."""
    dest = Path(path)
    layout.write(str(dest), save_options(dbu=dbu, cell=cell))
    return dest


def write_gds_digest(layout: db.Layout, path: Path | str) -> str:
    """Write ``layout`` to ``path`` as :func:`write_gds` does and return the sha256 of
    the bytes serialized from it. The digest is the in-memory layout's, not the
    file's, so a file replaced afterwards does not match it."""
    data = layout.write_bytes(save_options())
    Path(path).write_bytes(data)
    return hashlib.sha256(data).hexdigest()
