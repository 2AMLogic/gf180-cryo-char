# Trial route: never errors on findings, always writes outputs.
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
set_thread_count $::env(TRIAL_THREADS)
set_routing_layers -signal Metal1-Metal5
set_routing_layers -clock Metal2-Metal5
pin_access
global_route -allow_congestion -congestion_iterations 30 -congestion_report_file $out/congestion.rpt -verbose
if {[info exists ::env(TRIAL_GLOBAL_ONLY)]} {
    write_guides $out/route.guide
    puts "TRIAL_GLOBAL_ONLY done"
    exit
}
detailed_route -output_drc $out/detail.drc -output_guide_coverage $out/coverage.rpt -droute_end_iter $::env(TRIAL_ITERS)
write_def $out/routed.def
set complete [design_is_routed -verbose]
puts "TRIAL_DETAILED_ROUTED $complete"
