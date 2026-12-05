set library $::env(CARRIER_LEFS)
set output $::env(CARRIER_OUTPUT)
foreach name {tech cells controller mim} { read_lef $library/$name.lef }
foreach path [lsort [glob $library/sw_bank_*.lef $library/dut_*.lef]] { read_lef $path }
read_def $output/input.def
set_thread_count 1
set_routing_layers -signal Metal1-Metal5
set_routing_layers -clock Metal2-Metal5
global_route -verbose -allow_congestion -congestion_iterations 10 -congestion_report_file $output/congestion.rpt
write_guides $output/global.guide
report_wire_length -global_route -summary
