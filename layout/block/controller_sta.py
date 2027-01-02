"""Corner STA of a delivered block controller, written once for block v1 and block v2.

``layout/block/controller/sta_ctrl_v1.py`` and
``layout/block/controller_v2/sta_ctrl_v2.py`` each time their own as-built
netlist and extracted SPEF, and differ only in the controller directory, the
summary filename and whether ``PDK_ROOT`` is exported to OpenROAD, so both call
``run_sta`` with those. The port checks, the slack parser and the worst-case
calculation live here. ``verification/test_controller_sta.py`` replays the
committed reports through both scripts without OpenROAD or the PDK.

The clock is an ideal 20 ns with 0 ns input and output delay, at the three
control-logic library points of spec/die-plan.md (3.00 / 3.30 / 3.60 V).
Reported per input group: the worst setup requirement (data arrival + library
setup; for the async-reset input the recovery check) and hold requirement
(library hold - shortest arrival) to any controller flop; and the READY
clock-to-output delay.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CORNERS = ("ss_125C_3v00", "tt_025C_3v30", "ff_n40C_3v60")
PERIOD_NS = 20.0
PORT_GROUPS = {"ADDR": "addr*", "MEAS_EN": "meas_en", "RO_EN": "ro_en", "RST_N": "rst_n"}


def _run_corner(corner: str, controller: Path, pdk_root: Path, env: dict | None) -> dict:
    lib_dir = pdk_root / "gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0"
    lib = lib_dir / f"lib/gf180mcu_fd_sc_mcu7t5v0__{corner}.lib"
    checks = "".join(
        f"report_checks -path_delay {kind} -from [get_ports {{{{{ports}}}}}] -format full\n"
        for ports in PORT_GROUPS.values() for kind in ("max", "min")
    ) + "report_checks -path_delay max -to [get_ports ready] -format full\n"
    with tempfile.TemporaryDirectory() as tmp:
        tcl = Path(tmp) / f"{corner}.tcl"
        tcl.write_text(f"""read_lef {lib_dir}/techlef/gf180mcu_fd_sc_mcu7t5v0__nom.tlef
read_lef {lib_dir}/lef/gf180mcu_fd_sc_mcu7t5v0.lef
read_liberty {lib}
read_verilog {controller}/cryo_char_ctrl.asbuilt.v
link_design cryo_char_ctrl
read_spef {controller}/cryo_char_ctrl.spef
create_clock -name clk -period {PERIOD_NS} [get_ports clk]
set_input_delay 0 -clock clk [get_ports {{addr* meas_en ro_en ro_read rst_n}}]
set_output_delay 0 -clock clk [get_ports ready]
{checks}""")
        out = subprocess.run(["openroad", "-no_init", "-exit", str(tcl)], check=True, env=env,
                             stdout=subprocess.PIPE, text=True).stdout
    (controller / "sta" / f"{corner}.rpt").write_text(
        out.replace(str(pdk_root), "$PDK_ROOT").replace(str(controller), controller.relative_to(ROOT).as_posix()))
    # One section per reported path: (startpoint, max|min, slack). "No paths found."
    # (an input that reaches no timing check) yields no section.
    sections = re.findall(r"Startpoint: (\S+).*?Path Type: (max|min).*?^\s*(-?\d+\.\d+)\s+slack", out, re.M | re.S)
    result = {"library": lib.name}
    for pin, ports in PORT_GROUPS.items():
        name = ports.rstrip("*")
        got = {kind: float(sl) for sp, kind, sl in sections if sp.startswith(name)}
        if "max" in got and "min" in got:
            result[pin] = {"setup_requirement_ns": round(PERIOD_NS - got["max"], 2),
                           "hold_requirement_ns": round(-got["min"], 2)}
        else:
            result[pin] = {"note": "no timing path from this input to a flop"}
    out_slack = [float(sl) for sp, kind, sl in sections if not sp.startswith(tuple(p.rstrip("*") for p in PORT_GROUPS.values()))]
    # clock-to-output, output delay 0: slack = period - arrival
    result["READY"] = {"clk_to_out_ns": round(PERIOD_NS - out_slack[-1], 2)}
    return result


def run_sta(controller: Path, summary_name: str, *, export_pdk_root: bool) -> None:
    """Time ``controller`` at every corner; write ``sta/<corner>.rpt`` and ``sta/<summary_name>``.

    ``controller`` is the controller's directory in this checkout. ``PDK_ROOT``
    defaults to ``~/.ciel``; ``export_pdk_root`` passes the resolved value to
    OpenROAD, which otherwise inherits this process's environment unchanged.
    """
    pdk_root = Path(os.environ.get("PDK_ROOT", Path.home() / ".ciel"))
    env = dict(os.environ, PDK_ROOT=str(pdk_root)) if export_pdk_root else None
    (controller / "sta").mkdir(exist_ok=True)
    results = {c: _run_corner(c, controller, pdk_root, env) for c in CORNERS}
    summary = {
        "method": "OpenSTA via openroad, as-built netlist + klt extract SPEF, ideal clock, addr[*] to flops",
        "corners": results,
        "worst": {
            **{pin: {"setup_requirement_ns": max(r[pin]["setup_requirement_ns"] for r in results.values()),
                     "hold_requirement_ns": max(r[pin]["hold_requirement_ns"] for r in results.values())}
               for pin in PORT_GROUPS if "setup_requirement_ns" in results[CORNERS[0]][pin]},
            "READY": {"clk_to_out_ns": max(r["READY"]["clk_to_out_ns"] for r in results.values())},
        },
    }
    text = json.dumps(summary, indent=2)
    (controller / "sta" / summary_name).write_text(text + "\n")
    print(text)
