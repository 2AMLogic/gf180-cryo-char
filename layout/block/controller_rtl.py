"""The block controller's RTL source, written once for block v1 and block v2.

``cryo_char_ctrl`` wraps ``cryo_selector`` with the Decision 0005 receiver-mode
pins and their kept inverter, and divides each of the eight ring clocks by
1024. ``layout/block/controller/build_ctrl_v1.py`` and
``layout/block/controller_v2/build_ctrl_v2.py`` each replay this source before
synthesis and differ only in where it is written and which ``CUT_PATHS``
default it carries, so both call this emitter with their own path and literal.
The emitter needs neither the PDK nor KLayout, and
``verification/test_controller_rtl.py`` holds its output to the committed
sources byte-for-byte.
"""

from __future__ import annotations

from pathlib import Path


def write_controller_rtl(rtl_path: Path, cut_paths: str) -> Path:
    """Write ``cryo_char_ctrl`` to ``rtl_path`` with ``CUT_PATHS`` defaulting to ``cut_paths``.

    ``cut_paths`` is a Verilog literal for the 1024-bit mask, such as
    ``1024'b0`` or ``1024'h...``.
    """
    rtl_path.write_text(f"""`timescale 1ns/1ps
`default_nettype none

module cryo_char_ctrl #(
    parameter [1023:0] CUT_PATHS = {cut_paths}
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
