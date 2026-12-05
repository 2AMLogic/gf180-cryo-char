"""The one foundry PCell path every structure family draws its devices through (issue #209).

The pinned open_pdks ``pymacros`` PCells are ``db.PCellDeclarationHelper`` classes whose
production runs gdsfactory in the calling process: the import prints to stdout and writes
its temporary stream into the working directory, so a caller runs a PCell under its own
``chdir``. `check_pins` holds the PCell sources to the digests a family pins, `load_cells`
bootstraps the import once per interpreter, `instantiate` adds one variant and refuses a
requested parameter the PCell lacks or silently clamps, and `copy_shapes` moves a variant's
shapes into an owned flat cell so no PCell dependency enters the stream.

Tests: `verification/test_pcell.py`, and the byte-for-byte replays of `design/array-banks`,
`design/diodes`, `design/isolated-fets` and `design/moscap`.
"""

import importlib
import json
import os
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
import sys

from layout.records import sha256_file

PCELLS = "libs.tech/klayout/tech/pymacros"


def check_pins(pdk, pins):
    """Fail unless every source ``pins`` names under ``pymacros/cells`` is the pinned
    open_pdks revision; ``pins`` is a ``{filename: sha256}`` record."""
    base = pdk / PCELLS / "cells"
    for name, digest in json.loads(Path(pins).read_text()).items():
        if sha256_file(base / name) != digest:
            raise ValueError(f"{name} differs from the pinned open_pdks PCell")


def load_cells(pdk, module, *, quiet=False):
    """Import ``cells.<module>`` of the PDK's ``pymacros``, with ``pymacros`` on ``sys.path``
    once and gdsfactory's port-layer mismatch a warning, and return the module.

    ``quiet`` discards what the import prints on stdout. A different PDK root
    requires a fresh interpreter once the ``cells`` package has been imported.
    """
    library = (pdk / PCELLS).resolve()
    added = str(library) not in sys.path
    if added:
        sys.path.insert(0, str(library))
    from gdsfactory.config import CONF

    CONF.on_layer_missmatch = "warn"
    with ExitStack() as stack:
        if quiet:
            sink = stack.enter_context(open(os.devnull, "w"))
            stack.enter_context(redirect_stdout(sink))
        # Python resolves children through the cached parent's package directory.
        package = importlib.import_module("cells")
        origin = getattr(package, "__file__", None)
        expected = (library / "cells").resolve()
        if not origin or Path(origin).parent.resolve() != expected:
            if added:
                sys.path.remove(str(library))
            raise ImportError(f"Expected PDK cells package at {expected}, found {origin}")
        return importlib.import_module(f"cells.{module}")


def instantiate(layout, name, device, requested, *, label=""):
    """Add one variant of ``device``, registered as ``name``, to ``layout``; return its cell
    and every parameter as the PCell settled it, by name.

    Every parameter ``requested`` names must be one the PCell declares, and the PCell,
    which clamps its geometry, must return each unchanged: anything else raises
    ``ValueError`` naming ``label``, the map code the variant is for.
    """
    where = f"{label}: " if label else ""
    pcell_id = layout.register_pcell(name, device)
    declaration = device.get_parameters()
    names = [parameter.name for parameter in declaration]
    unknown = sorted(set(requested) - set(names))
    if unknown:
        raise ValueError(f"{where}the foundry PCell takes no parameter {unknown}")
    values = [
        requested.get(name, parameter.default)
        for name, parameter in zip(names, declaration)
    ]
    coerced = device.coerce_parameters(layout, values)
    changed = {
        k: (v, coerced[names.index(k)])
        for k, v in requested.items()
        if coerced[names.index(k)] != v
    }
    if changed:
        raise ValueError(f"{where}the foundry PCell changes the mapped geometry: {changed}")
    return (
        layout.cell(layout.add_pcell_variant(pcell_id, coerced)),
        dict(zip(names, coerced)),
    )


def copy_shapes(source, cell, dest_layout, dest_cell):
    """Copy every shape on every layer of ``cell`` in ``source`` into ``dest_cell`` of
    ``dest_layout``, layer for layer."""
    for index in source.layer_indexes():
        shapes = dest_cell.shapes(dest_layout.layer(source.get_info(index)))
        for shape in cell.shapes(index).each():
            shapes.insert(shape)
