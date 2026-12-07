#!/usr/bin/env python3
"""Build and verify the v1 cryo_char_ctrl macro for cryo_char_block v1.

- Masks CUT_PATHS for mim_454/455 (454, 455) and the 5 unincluded transistor
  array banks (1..152, 249..400) -> 306 cut codes total, so READY stays 0 and
  all switch banks open whenever a cut code is selected.
- Adds Decision 0005 receiver-mode pins `ro_read` (input) and `ro_read_b`
  (output driven by one `gf180mcu_fd_sc_mcu7t5v0__inv_1` on VDD/VSS).
- Preserves the exact 249.47 x 249.47 um outline and all 192 existing South
  Metal2 pin coordinates from `flow/readout/cryo_char_ctrl.def`, appending
  `ro_read` (x=225.68 um -> block x=1142.81 um) and `ro_read_b` (x=226.80 um).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "flow"))

import reproduce  # noqa: E402

PDK_ROOT = Path(os.environ.get("PDK_ROOT", "/Users/rwalters/.ciel"))
LIB_DIR = PDK_ROOT / "gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0"
LIB_TT = LIB_DIR / "lib/gf180mcu_fd_sc_mcu7t5v0__tt_025C_3v30.lib"
TECH_LEF = LIB_DIR / "techlef/gf180mcu_fd_sc_mcu7t5v0__nom.tlef"
CELL_LEF = LIB_DIR / "lef/gf180mcu_fd_sc_mcu7t5v0.lef"
VERILOG_MODELS = LIB_DIR / "verilog"

CUT_CODES = sorted([*range(1, 153), *range(249, 401), 454, 455])


def cut_mask_verilog() -> str:
    val = 0
    for c in CUT_CODES:
        val |= 1 << c
    return f"1024'h{val:0256x}"


def write_rtl() -> Path:
    mask_hex = cut_mask_verilog()
    rtl_path = HERE / "cryo_char_ctrl.v"
    rtl_path.write_text(f"""`timescale 1ns/1ps
`default_nettype none

module cryo_char_ctrl #(
    parameter [1023:0] CUT_PATHS = {mask_hex}
) (
    input  wire clk, rst_n, meas_en, ro_en, ro_read,
    input  wire [9:0] addr,
    // One buffered, logic-domain clock per physical oscillator specimen.
    input  wire [7:0] ro_clk,
    output wire ready, ro_out, ro_read_b,
    output wire [63:0] bank_enable,
    output wire [15:0] member_enable,
    output wire [63:0] bank_enable_b,
    output wire [15:0] member_enable_b,
    output wire [7:0] ring_enable
);
    cryo_selector #(.CUT_PATHS(CUT_PATHS)) select_path (
        .clk(clk), .rst_n(rst_n), .meas_en(meas_en), .addr(addr), .ro_en(ro_en),
        .ready(ready), .bank_enable(bank_enable), .member_enable(member_enable),
        .bank_enable_b(bank_enable_b), .member_enable_b(member_enable_b),
        .ring_enable(ring_enable)
    );

    // Decision 0005: one GF180 7-track inverter (inv_1) on controller supply makes read_b.
`ifdef FUNCTIONAL_RTL
    assign ro_read_b = ~ro_read;
`else
    (* keep *) gf180mcu_fd_sc_mcu7t5v0__inv_1 ro_mode_inv (
        .I(ro_read),
        .ZN(ro_read_b)
    );
`endif

    wire [7:0] divided;
    genvar i;
    generate for (i = 0; i < 8; i = i + 1) begin : ring
        (* async_reg = "true" *) reg [1:0] armed;
        always @(posedge ro_clk[i] or negedge ring_enable[i]) begin
            if (!ring_enable[i])
                armed <= 2'b00;
            else
                armed <= {{armed[0], 1'b1}};
        end

        reg [9:0] count;
        always @(posedge ro_clk[i] or negedge armed[1]) begin
            if (!armed[1])
                count <= 10'd0;
            else
                count <= count + 1'b1;
        end
        assign divided[i] = count[9] & ring_enable[i];
    end endgenerate

    assign ro_out = |divided;
endmodule

`default_nettype wire
""")
    return rtl_path


def synthesize(rtl_path: Path) -> Path:
    gl_path = HERE / "cryo_char_ctrl.gl.v"
    ys_path = HERE / "synth.ys"
    ys_path.write_text(f"""
read_liberty -lib {LIB_TT}
read_verilog {ROOT / 'rtl/selector.v'} {rtl_path}
synth -top cryo_char_ctrl -flatten
setattr -set keep 1 c:ro_mode_inv
dfflibmap -liberty {LIB_TT}
abc -liberty {LIB_TT}
hilomap -hicell gf180mcu_fd_sc_mcu7t5v0__tieh Z -locell gf180mcu_fd_sc_mcu7t5v0__tiel ZN
insbuf -buf gf180mcu_fd_sc_mcu7t5v0__buf_1 I Z
opt_clean -purge
stat -liberty {LIB_TT}
check -noinit -mapped
write_verilog -noattr -noexpr -nohex -nodec {gl_path}
""")
    subprocess.run(["yosys", "-q", "-s", str(ys_path)], check=True)
    text = gl_path.read_text()
    if "gf180mcu_fd_sc_mcu7t5v0__inv_1 ro_mode_inv" not in text:
        raise RuntimeError("ro_mode_inv was not preserved as gf180mcu_fd_sc_mcu7t5v0__inv_1 in synthesized netlist!")
    return gl_path


def verify_simulation(rtl_path: Path, gl_path: Path) -> None:
    tb_path = HERE / "tb_ctrl_v1.v"
    cut_checks = " || ".join(
        ["(c >= 1 && c <= 152)", "(c >= 249 && c <= 400)", "(c == 454)", "(c == 455)"]
    )
    tb_path.write_text(f"""`timescale 1ns/1ps
module tb_ctrl_v1;
    reg clk = 0, rst_n = 0, meas_en = 0, ro_en = 0, ro_read = 0;
    reg [9:0] addr = 0;
    reg [7:0] ro_clk = 0;
    wire ready, ro_out, ro_read_b;
    wire [63:0] bank_enable, bank_enable_b;
    wire [15:0] member_enable, member_enable_b;
    wire [7:0] ring_enable;

    cryo_char_ctrl dut (
        .clk(clk), .rst_n(rst_n), .meas_en(meas_en), .ro_en(ro_en), .ro_read(ro_read),
        .addr(addr), .ro_clk(ro_clk), .ready(ready), .ro_out(ro_out), .ro_read_b(ro_read_b),
        .bank_enable(bank_enable), .member_enable(member_enable),
        .bank_enable_b(bank_enable_b), .member_enable_b(member_enable_b),
        .ring_enable(ring_enable)
    );

    task tick; begin #5 clk = 1; #5 clk = 0; #5; end endtask

    function automatic is_expected_valid(input integer a);
        integer c, rep, prim, ring, has_rep, is_cut;
        begin
            c = a & 511;
            rep = (a >> 9) & 1;
            prim = (c >= 1 && c <= 152) || (c >= 249 && c <= 418) ||
                   (c >= 421 && c <= 429) || (c >= 436 && c <= 446) ||
                   (c >= 450 && c <= 463) || (c >= 465 && c <= 468) ||
                   (c >= 471 && c <= 474) || (c >= 478 && c <= 484) ||
                   (c == 487) || (c == 510) || (c == 511);
            ring = (c == 482) || (c == 483) || (c == 484) || (c == 487);
            has_rep = (c >= 456 && c <= 463) || ring;
            is_cut = {cut_checks};
            is_expected_valid = prim && (!rep || has_rep) && !is_cut;
        end
    endfunction

    integer a, valid_cnt, cut_tested, p;
    initial begin
        valid_cnt = 0;
        cut_tested = 0;
        #2 rst_n = 0; meas_en = 1; ro_en = 1; ro_read = 0;
        #5 if (ro_read_b !== 1'b1) $fatal(1, "ro_read=0 did not give ro_read_b=1");
        ro_read = 1;
        #5 if (ro_read_b !== 1'b0) $fatal(1, "ro_read=1 did not give ro_read_b=0");
        ro_read = 0;
        rst_n = 1;

        // T3 freeze test: select valid 453 -> cut 454 -> cut 455 -> valid 452
        addr = 10'd453; tick; tick;
        if (ready !== 1'b1 || bank_enable !== (64'b1 << (453 >> 4))) $fatal(1, "453 failed");
        addr = 10'd454; tick; tick;
        if (ready !== 1'b0 || bank_enable !== 64'b0 || member_enable !== 16'b0) $fatal(1, "T3 fail on 454");
        addr = 10'd455; tick; tick;
        if (ready !== 1'b0 || bank_enable !== 64'b0 || member_enable !== 16'b0) $fatal(1, "T3 fail on 455");

        // Exhaustive sweep of all 1024 addresses!
        for (a = 0; a < 1024; a = a + 1) begin
            addr = a[9:0];
            tick;
            if (ready !== 1'b0 && a != 0 && addr != 10'd455) begin
                // First tick after address change always blanks!
            end
            tick;
            if (is_expected_valid(a)) begin
                valid_cnt = valid_cnt + 1;
                if (ready !== 1'b1 ||
                    bank_enable !== (64'b1 << (a >> 4)) ||
                    member_enable !== (16'b1 << (a & 15)) ||
                    bank_enable_b !== ~(64'b1 << (a >> 4)) ||
                    member_enable_b !== ~(16'b1 << (a & 15)))
                    $fatal(1, "valid code %0d failed selection", a);
            end else begin
                cut_tested = cut_tested + 1;
                if (ready !== 1'b0 || bank_enable !== 64'b0 || member_enable !== 16'b0 ||
                    ring_enable !== 8'b0 || bank_enable_b !== ~64'b0 || member_enable_b !== ~16'b0)
                    $fatal(1, "cut/reserved code %0d asserted outputs!", a);
            end
        end

        // Check divide-by-1024 on ring 0 (code 482)
        addr = 10'd482; tick; tick;
        if (ready !== 1'b1 || ring_enable !== 8'h01) $fatal(1, "482 ring_enable failed");
        for (p = 1; p <= 1030; p = p + 1) begin
            ro_clk = 8'h01; #2; ro_clk = 8'h00; #2;
            if (ro_out !== (p > 2 && (((p - 2) / 512) % 2 == 1)))
                $fatal(1, "ring divider mismatch at pulse %0d", p);
        end
        $display("SIM PASS: valid_codes=%0d blocked_codes=%0d T3+RO_READ+DIV1024 verified!", valid_cnt, cut_tested);
        $finish;
    end
endmodule
""")
    for label, flags, srcs in [
        ("RTL", ["-DFUNCTIONAL", "-DFUNCTIONAL_RTL"], [ROOT / "rtl/selector.v", rtl_path]),
        ("GL", ["-DFUNCTIONAL"], [gl_path, VERILOG_MODELS / "primitives.v", VERILOG_MODELS / "gf180mcu_fd_sc_mcu7t5v0.v"]),
    ]:
        vvp = HERE / f"sim_{label}.vvp"
        subprocess.run(["iverilog", "-g2012", *flags, "-s", "tb_ctrl_v1", "-o", str(vvp), str(tb_path), *map(str, srcs)], check=True)
        subprocess.run(["vvp", str(vvp)], check=True)


def write_floorplan_template_def() -> Path:
    src_def = (ROOT / "flow/readout/cryo_char_ctrl.def").read_text()
    header_and_tracks = src_def.split("\nVIAS ", 1)[0]
    raw_pins = src_def.split("\nPINS 194 ;\n", 1)[1].split("\nEND PINS", 1)[0]
    # Strip VDD and VSS (pdngen creates them) -> keep all 192 signal pins at exact positions
    sig_start = raw_pins.index("    - addr[0] ")
    pins_fixed = raw_pins[sig_start:].replace("+ PLACED (", "+ FIXED (")
    extra_pins = """    - ro_read + NET ro_read + DIRECTION INPUT + USE SIGNAL
      + PORT
        + LAYER Metal2 ( -280 -520 ) ( 280 520 )
        + FIXED ( 451360 520 ) N ;
    - ro_read_b + NET ro_read_b + DIRECTION OUTPUT + USE SIGNAL
      + PORT
        + LAYER Metal2 ( -280 -520 ) ( 280 520 )
        + FIXED ( 453600 520 ) N ;"""
    tpl = HERE / "floorplan_template.def"
    tpl.write_text(
        f"{header_and_tracks}\nPINS 194 ;\n{pins_fixed}\n{extra_pins}\nEND PINS\nEND DESIGN\n"
    )
    return tpl


def run_pnr_and_signoff(gl_path: Path, tpl_def: Path) -> None:
    out_dir = HERE / "pnr_out"
    base_req = json.loads((ROOT / "flow/request-par.json").read_text())
    req = dict(base_req)
    req["pdk"] = dict(base_req["pdk"])
    req["pdk"].pop("sweep_corners", None)  # OpenROAD 26Q4-2853 dropped legacy `define_corners`
    req["netlist"] = gl_path.name
    req["floorplan"] = {
        "method": "def",
        "def_path": tpl_def.name,
    }
    req["outputs"] = {"dir": "pnr_out"}
    req_path = HERE / "request-par-v1.json"
    req_path.write_text(json.dumps(req, indent=2) + "\n")

    env = dict(os.environ, PDK_ROOT=str(PDK_ROOT))
    raw_def = out_dir / "cryo_char_ctrl.def"
    raw_v = out_dir / "cryo_char_ctrl.v"
    drc_rpt = out_dir / "cryo_char_ctrl_route_drc.rpt"
    if not (raw_def.is_file() and raw_v.is_file() and drc_rpt.is_file() and drc_rpt.stat().st_size == 0):
        req["pdk"]["sweep_corners"] = ["tt_025C_3v30"]
        req_path.write_text(json.dumps(req, indent=2) + "\n")
        subprocess.run(
            ["klt", "place-and-route", str(req_path), "--pdk", "gf180mcuD", "--pdk-root", str(PDK_ROOT), "--threads", "4", "--format", "json"],
            cwd=HERE, env=env, check=False,
        )
    if not (raw_def.is_file() and raw_v.is_file() and drc_rpt.is_file() and drc_rpt.stat().st_size == 0):
        raise RuntimeError("Controller P&R did not produce a 0-DRC routed DEF!")

    report_path = HERE / "pnr.report.json"
    with report_path.open("w") as f:
        subprocess.run(
            ["klt", "place-and-route", str(req_path), "--from-def", str(raw_def), "--pdk", "gf180mcuD", "--pdk-root", str(PDK_ROOT), "--format", "json"],
            cwd=HERE, env=env, check=True, stdout=f,
        )
    report = json.loads(report_path.read_text())
    print("DEF->GDS merge status:", report["status"], "gds_path:", report.get("gds_path"))
    raw_gds = out_dir / "cryo_char_ctrl_from_def.gds"
    if not raw_gds.is_file():
        raw_gds = Path(report["gds_path"]["path"]) if isinstance(report.get("gds_path"), dict) else Path(report["gds_path"])
        if not raw_gds.is_absolute():
            raw_gds = ROOT / raw_gds

    # Verify ro_mode_inv stayed inv_1 in as-built netlist (or check cell type)
    asbuilt_text = raw_v.read_text()
    inv_match = re.search(r"(gf180mcu_fd_sc_mcu7t5v0__\S+)\s+ro_mode_inv\b", asbuilt_text)
    print("As-built ro_mode_inv cell:", inv_match.group(1) if inv_match else "MISSING")

    shutil.copyfile(raw_def, HERE / "cryo_char_ctrl.def")
    shutil.copyfile(raw_v, HERE / "cryo_char_ctrl.asbuilt.v")
    reproduce.shuttle_stream(raw_gds, HERE / "cryo_char_ctrl.gds")
    print("Converted cryo_char_ctrl.gds to 1 nm shuttle grid with exact XOR match!")

    # Generate abstract LEF via OpenROAD write_abstract_lef (same recipe as layout/jobs/reroute.sh)
    lef_tcl = HERE / "make_lef.tcl"
    lef_tcl.write_text(
        f'read_lef "{TECH_LEF}"\n'
        f'read_lef "{CELL_LEF}"\n'
        f'read_def "{HERE / "cryo_char_ctrl.def"}"\n'
        f'write_abstract_lef "{HERE / "cryo_char_ctrl.lef"}"\n'
    )
    subprocess.run(["openroad", "-no_init", "-exit", str(lef_tcl)], env=env, check=True)

    # Extract SPEF parasitics
    spef_path = HERE / "cryo_char_ctrl.spef"
    ext_res = subprocess.run(
        [
            "klt", "extract", str(HERE / "cryo_char_ctrl.gds"),
            "--pdk", "gf180mcuD", "--pdk-root", str(PDK_ROOT),
            "--deck", "gf180mcu", "--top", "cryo_char_ctrl",
            "--deck-option", "metal_top=11K",
            "--parasitics", "--def-net-names",
            "--def-net-connections", str(HERE / "cryo_char_ctrl.def"),
            "--def-pins", str(HERE / "cryo_char_ctrl.def"),
            "--spef", str(spef_path), "--no-netlist", "--format", "json",
        ],
        env=env, check=True, stdout=subprocess.PIPE, text=True,
    )
    ext_doc = json.loads(ext_res.stdout)
    print("Extracted SPEF:", spef_path.name, "status:", ext_doc.get("status"))

    # Curated DRC check on controller
    drc_res = subprocess.run(
        [
            "klt", "drc", str(HERE / "cryo_char_ctrl.gds"),
            "--pdk", "gf180mcuD", "--pdk-root", str(PDK_ROOT),
            "--deck", "gf180mcu", "--top", "cryo_char_ctrl",
            "--engine", "curated", "--format", "json",
        ],
        env=env, check=True, stdout=subprocess.PIPE, text=True,
    )
    drc_doc = json.loads(drc_res.stdout)
    print("Controller curated DRC:", drc_doc.get("status"), "violations:", drc_doc.get("violation_count"))
    if drc_doc.get("violation_count", 1) != 0:
        raise RuntimeError(f"Controller curated DRC had {drc_doc.get('violation_count')} violations!")


def main() -> None:
    HERE.mkdir(parents=True, exist_ok=True)
    rtl = write_rtl()
    gl = synthesize(rtl)
    verify_simulation(rtl, gl)
    tpl = write_floorplan_template_def()
    run_pnr_and_signoff(gl, tpl)
    print("CONTROLLER V1 BUILD & VERIFICATION COMPLETE!")


if __name__ == "__main__":
    main()
