#!/usr/bin/env python3
"""Corner STA of the delivered v2 controller: provenance for cryo_char_block.lib (v2).

Reads layout/block/controller_v2/cryo_char_ctrl.asbuilt.v and cryo_char_ctrl.spef,
constrains `clk` with an ideal 20 ns clock and 0 ns input/output delay at the three
control-logic library corners of spec/die-plan.md (3.00 / 3.30 / 3.60 V), and writes
sta/ctrl_v2_sta.json and raw reports under sta/.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PDK_ROOT = Path(os.environ.get("PDK_ROOT", Path.home() / ".ciel"))
LIB_DIR = PDK_ROOT / "gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0"
CORNERS = ("ss_125C_3v00", "tt_025C_3v30", "ff_n40C_3v60")
PERIOD_NS = 20.0
OUT = HERE / "sta"
PORT_GROUPS = {"ADDR": "addr*", "MEAS_EN": "meas_en", "RO_EN": "ro_en", "RST_N": "rst_n"}


def run_corner(corner: str) -> dict:
    lib = LIB_DIR / f"lib/gf180mcu_fd_sc_mcu7t5v0__{corner}.lib"
    report = OUT / f"{corner}.rpt"
    checks = "".join(
        f"report_checks -path_delay {kind} -from [get_ports {{{{{ports}}}}}] -format full\n"
        for ports in PORT_GROUPS.values() for kind in ("max", "min")
    ) + "report_checks -path_delay max -to [get_ports ready] -format full\n"
    with tempfile.TemporaryDirectory() as tmp:
        tcl = Path(tmp) / f"{corner}.tcl"
        tcl.write_text(f"""read_lef {LIB_DIR}/techlef/gf180mcu_fd_sc_mcu7t5v0__nom.tlef
read_lef {LIB_DIR}/lef/gf180mcu_fd_sc_mcu7t5v0.lef
read_liberty {lib}
read_verilog {HERE}/cryo_char_ctrl.asbuilt.v
link_design cryo_char_ctrl
read_spef {HERE}/cryo_char_ctrl.spef
create_clock -name clk -period {PERIOD_NS} [get_ports clk]
set_input_delay 0 -clock clk [get_ports {{addr* meas_en ro_en ro_read rst_n}}]
set_output_delay 0 -clock clk [get_ports ready]
{checks}""")
        out = subprocess.run(["openroad", "-no_init", "-exit", str(tcl)], check=True,
                             env=dict(os.environ, PDK_ROOT=str(PDK_ROOT)),
                             stdout=subprocess.PIPE, text=True).stdout
    report.write_text(out.replace(str(PDK_ROOT), "$PDK_ROOT").replace(str(HERE), "layout/block/controller_v2"))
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
    result["READY"] = {"clk_to_out_ns": round(PERIOD_NS - out_slack[-1], 2)}
    return result


def main() -> None:
    OUT.mkdir(exist_ok=True)
    results = {c: run_corner(c) for c in CORNERS}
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
    (OUT / "ctrl_v2_sta.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
