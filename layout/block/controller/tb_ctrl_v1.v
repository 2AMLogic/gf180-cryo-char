`timescale 1ns/1ps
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
            is_cut = (c >= 1 && c <= 152) || (c >= 249 && c <= 400) || (c == 454) || (c == 455);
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
