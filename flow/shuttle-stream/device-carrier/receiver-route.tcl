# Route the nine receiver nets on the full placement.
# CARRIER_INPUT, CARRIER_LEFS and CARRIER_OUTPUT are set by the caller.
set lib $::env(CARRIER_LEFS)
set out $::env(CARRIER_OUTPUT)
file mkdir $out
read_lef $lib/tech.lef
read_lef $lib/cells.lef
foreach path [lsort [glob $lib/gf180mcu_fd_io__*.lef]] {read_lef $path}
read_lef $lib/controller.lef
read_lef $lib/mim.lef
foreach path [lsort [glob $lib/sw_bank_*.lef $lib/dut_*.lef]] {read_lef $path}
read_def $::env(CARRIER_INPUT)
set block [ord::get_db_block]
set open 0
foreach net [$block getNets] {
    if {![$net isSpecial]} {incr open}
}
set blockages [llength [$block getObstructions]]
puts "RECEIVER_INPUT $open nets $blockages blockages"
if {$open != 9} {error "Expected nine receiver nets, found $open"}
set_thread_count 4
set_routing_layers -signal Metal1-Metal5
set_routing_layers -clock Metal2-Metal5
pin_access
global_route -congestion_iterations 30 -congestion_report_file $out/congestion.rpt
detailed_route -output_drc $out/detail.drc -output_guide_coverage $out/coverage.rpt
write_def $out/routed.def
set complete [design_is_routed -verbose]
puts "RO_MODE_DETAILED_ROUTED $complete"
report_wire_length -detailed_route -summary -file $out/length.rpt
if {!$complete || ![file exists $out/detail.drc] || [file size $out/detail.drc]} {
    error "Incomplete or DRC failing RO_READ route"
}
