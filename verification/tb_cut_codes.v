`timescale 1ns/1ps
// Observes the reserved Run 3 cut codes 454 and 455 (Decision 0004, T3).
// Each transition starts with 453 selected and READY high, then holds the cut
// address. The line printed after every sampling edge is the evidence; the
// final CUT_VIOLATIONS line counts edges where the required all-open state
// (READY, every bank/member/ring enable low, every complement enable high)
// does not hold. The bench never aborts on a violation so a failing netlist
// still yields its full record.
module tb_cut_codes;
    reg clk = 0, rst_n = 1, meas_en = 1, ro_en = 1;
    // Decision 0005 receiver-mode pins. The v1 controller has them; the earlier
    // rtl/ netlist does not, and `.*` ignores declarations that match no port.
    reg ro_read = 0;
    wire ro_read_b;
    reg [9:0] addr = 0;
    reg [7:0] ro_clk = 0;
    wire ready, ro_out;
    wire [63:0] bank_enable, bank_enable_b;
    wire [15:0] member_enable, member_enable_b;
    wire [7:0] ring_enable;
`ifdef CUTS
    localparam [1023:0] cuts = (1024'b1 << 454) | (1024'b1 << 455);
    cryo_char_ctrl #(.CUT_PATHS(cuts)) dut (.*);
`else
    cryo_char_ctrl dut (.*);
`endif

    integer violations = 0, edge_no, i, banks, members, bank_idx, member_idx;
    reg bad;

    task select_tick;
        begin #5; clk = 1; #5; clk = 0; #5; end
    endtask

    task observe(input [9:0] code);
        begin
            banks = 0; members = 0; bank_idx = -1; member_idx = -1;
            for (i = 0; i < 64; i = i + 1) if (bank_enable[i] === 1'b1) begin banks = banks + 1; bank_idx = i; end
            for (i = 0; i < 16; i = i + 1) if (member_enable[i] === 1'b1) begin members = members + 1; member_idx = i; end
            bad = (ready !== 1'b0) || (bank_enable !== 64'b0) || (member_enable !== 16'b0) ||
                  (ring_enable !== 8'b0) || (bank_enable_b !== {64{1'b1}}) ||
                  (member_enable_b !== {16{1'b1}});
            if (bad) violations = violations + 1;
            $display("CUTOBS code=%0d edge=%0d ready=%b banks=%0d bank=%0d members=%0d member=%0d ring=%h bank_b_ok=%b member_b_ok=%b open=%b",
                     code, edge_no, ready, banks, bank_idx, members, member_idx, ring_enable,
                     bank_enable_b === ~bank_enable, member_enable_b === ~member_enable, !bad);
        end
    endtask

    task transition(input [9:0] code);
        begin
            rst_n = 0; #5; rst_n = 1;
            addr = 453;
            select_tick; select_tick; select_tick;
            if (ready !== 1'b1 || bank_enable !== (64'b1 << 28) || member_enable !== (16'b1 << 5)) begin
                $display("CUTSETUP_FAIL code=453 ready=%b", ready);
                violations = violations + 1000;
            end
            addr = code;
            for (edge_no = 1; edge_no <= 4; edge_no = edge_no + 1) begin
                select_tick;
                observe(code);
            end
        end
    endtask

    initial begin
        transition(454);
        transition(455);
        $display("CUT_VIOLATIONS=%0d", violations);
        $finish;
    end
endmodule
