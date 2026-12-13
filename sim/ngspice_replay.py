"""Shared ngspice version, batch execution, reading parser, and CSV replay helpers."""

import csv
import errno
import math
import os
import re
import shutil
import subprocess
import tempfile
from contextlib import nullcontext
from pathlib import Path

ERROR_RE = re.compile(r"(?im)^\s*(error|fatal)\b")
VALUE_TOKEN = r"([-+\d.eE]+|[-+]?(?i:inf|nan))"


def _absolute_simulator(simulator):
    if os.path.dirname(simulator):
        return Path(simulator).absolute()
    executable = shutil.which(simulator)
    if executable is None:
        raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), simulator)
    return Path(executable).absolute()


def require_ngspice(simulator, allowed_majors):
    """Return the absolute path to the simulator that passed the version check."""
    simulator = _absolute_simulator(simulator)
    allowed = {int(major) for major in allowed_majors}
    version = subprocess.check_output([simulator, "--version"], text=True)
    match = re.search(r"ngspice-(\d+)\b", version)
    if match is None or int(match.group(1)) not in allowed:
        expected = ", ".join(str(major) for major in sorted(allowed))
        raise ValueError(f"Use ngspice major version in ({expected})")
    return simulator


def run_batch(
    simulator, deck_text, *, filename="probe.cir", extra_files=None, pdk=None, cwd=None
):
    simulator = _absolute_simulator(simulator)
    ctx = nullcontext(Path(cwd)) if cwd is not None else tempfile.TemporaryDirectory()
    with ctx as directory:
        work = Path(directory)
        if pdk is not None:
            target = Path(pdk).resolve(strict=True)
            link = work / "pdk"
            try:
                link.symlink_to(target, target_is_directory=True)
            except FileExistsError:
                existing = link.resolve()
                if existing != target:
                    raise ValueError(
                        f"{link} resolves to {existing}, expected {target}"
                    ) from None
        for name, content in (extra_files or {}).items():
            (work / name).write_text(content)
        (work / filename).write_text(deck_text)
        run = subprocess.run(
            [simulator, "-n", "-b", filename],
            cwd=work,
            capture_output=True,
            text=True,
            check=False,
        )
    if run.returncode or ERROR_RE.search(f"{run.stdout}\n{run.stderr}"):
        tail = (run.stderr or run.stdout)[-800:]
        raise RuntimeError(f"ngspice failed (exit {run.returncode}): {tail}")
    return run.stdout


def parse_readings(output, name, *, count=1, raw=False):
    if count < 1:
        raise ValueError("count must be positive")
    found = re.findall(rf"(?m)^{re.escape(name)}\s*=\s*{VALUE_TOKEN}\s*$", output)
    if len(found) != count:
        raise ValueError(f"Expected {count} reading(s) for {name}, got {len(found)}")
    values = [float(item) for item in found]
    if not all(math.isfinite(value) for value in values):
        raise ValueError(f"Non-finite simulator reading for {name}: {found}")
    results = found if raw else values
    return results[0] if count == 1 else results


def write_or_compare_csv(
    rows, *, fieldnames, reference_path, output_path, exact_keys, rel_tol, abs_tol
):
    rows = list(rows)
    columns = list(fieldnames)
    if output_path is not None:
        with Path(output_path).open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        return len(rows)
    with Path(reference_path).open(newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != columns:
            raise ValueError(
                f"CSV columns changed: expected {reader.fieldnames}, got {columns}"
            )
        saved = list(reader)
    if len(saved) != len(rows):
        raise ValueError(f"Grid size changed: expected {len(saved)}, got {len(rows)}")
    exact = set(exact_keys)
    for index, (previous, fresh) in enumerate(zip(saved, rows)):
        for key in columns:
            if key in exact:
                matches = str(fresh[key]) == previous[key]
            else:
                a = float(fresh[key])
                b = float(previous[key])
                matches = (
                    math.isfinite(a)
                    and math.isfinite(b)
                    and math.isclose(a, b, rel_tol=rel_tol, abs_tol=abs_tol)
                )
            if not matches:
                raise ValueError(
                    f"Changed {key} at row {index}: expected {previous[key]!r}, got {fresh[key]!r}"
                )
    return len(rows)


def load_switch_reference(path):
    header = Path(path).read_text().split(".control")[0]
    lines = header.splitlines()
    devices = [line for line in lines if line.startswith(("Xn ", "Xp "))]
    if len(devices) != 2:
        raise ValueError("Expected one NMOS and one PMOS open-switch card")
    base = "\n".join(line for line in lines if line not in devices)
    return header, base, tuple(devices)


def build_switch_deck(
    base,
    devices,
    *,
    corner,
    temp,
    far=None,
    vsense=None,
    mismatch=None,
    branches=None,
):
    netlist = base.replace(".ngspice typical", f".ngspice {corner}").replace(
        ".temp 25", f".temp {temp}"
    )
    if far is not None:
        netlist = netlist.replace("Vfar far 0 3.3", f"Vfar far 0 {far}")
    if vsense is not None:
        netlist = netlist.replace("Vsense measured 0 0", f"Vsense measured 0 {vsense}")
    if mismatch is not None:
        netlist = netlist.replace(
            "sw_stat_global=0", f"sw_stat_global=0 sw_stat_mismatch={mismatch}"
        )
    if branches is None:
        return netlist
    cards = [card.replace(" ", f"{i} ", 1) for i in range(branches) for card in devices]
    return "\n".join([netlist, *cards])
