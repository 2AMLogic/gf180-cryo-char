module cryo_grid_trial(clk, rst_n, meas_en, ro_en, addr, ro_clk, ready, ro_out, bank_enable, member_enable, ring_enable, F1_452, S1_452, F2_452, S2_452, F1_453, S1_453, F2_453, S2_453, F1_454, S1_454, F2_454, S2_454, F1_455, S1_455, F2_455, S2_455);
input clk;
input rst_n;
input meas_en;
input ro_en;
input [9:0] addr;
input [7:0] ro_clk;
output ready;
output ro_out;
output [63:0] bank_enable;
output [15:0] member_enable;
output [7:0] ring_enable;
inout F1_452, S1_452, F2_452, S2_452, F1_453, S1_453, F2_453, S2_453, F1_454, S1_454, F2_454, S2_454, F1_455, S1_455, F2_455, S2_455;
mim_452_kelvin spec_452 (.F1(F1_452), .S1(S1_452), .F2(F2_452), .S2(S2_452));
mim_453_kelvin spec_453 (.F1(F1_453), .S1(S1_453), .F2(F2_453), .S2(S2_453));
mim_454_kelvin spec_454 (.F1(F1_454), .S1(S1_454), .F2(F2_454), .S2(S2_454));
mim_455_kelvin spec_455 (.F1(F1_455), .S1(S1_455), .F2(F2_455), .S2(S2_455));
cryo_char_ctrl ctrl (.clk(clk), .rst_n(rst_n), .meas_en(meas_en), .ro_en(ro_en), .addr(addr), .ro_clk(ro_clk), .ready(ready), .ro_out(ro_out), .bank_enable(bank_enable), .member_enable(member_enable), .ring_enable(ring_enable));
endmodule
