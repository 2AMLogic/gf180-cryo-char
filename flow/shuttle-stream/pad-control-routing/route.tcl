set lib $::env(CARRIER_LEFS)
set out $::env(CARRIER_OUTPUT)
read_lef $lib/tech.lef
read_lef $lib/cells.lef
foreach path [lsort [glob $lib/gf180mcu_fd_io__*.lef]] {read_lef $path}
read_lef $lib/controller.lef
read_lef $lib/mim.lef
foreach path [lsort [glob $lib/sw_bank_*.lef $lib/dut_*.lef]] {read_lef $path}
read_def $::env(CARRIER_INPUT)
set_thread_count 4
set_routing_layers -signal Metal1-Metal5
set_routing_layers -clock Metal2-Metal5
pin_access
set global_args {-congestion_iterations 30}
if {[info exists ::env(CARRIER_GLOBAL_ROUTE_ARGS)]} {
    set global_args $::env(CARRIER_GLOBAL_ROUTE_ARGS)
}
global_route {*}$global_args -congestion_report_file $out/congestion.rpt
detailed_route -output_drc $out/detail.drc -output_guide_coverage $out/coverage.rpt
write_def $out/routed.def
set complete [design_is_routed -verbose]
puts "PAD_CONTROLS_DETAILED_ROUTED $complete"
report_wire_length -detailed_route -summary -file $out/length.rpt
if {!$complete || ![file exists $out/detail.drc] || [file size $out/detail.drc]} {error "Open or DRC-failing pad-control route"}
