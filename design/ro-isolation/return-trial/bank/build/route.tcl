read_lef /work/lef/tech.lef
foreach path [lsort [glob /work/lef/isolated_*.lef]] {read_lef $path}
read_def /work/bank.def
set_thread_count 4
set_routing_layers -signal Metal1-Metal5
set_routing_layers -clock Metal2-Metal5
pin_access
global_route -allow_congestion -congestion_iterations 20 -congestion_report_file /work/congestion.rpt
detailed_route -output_drc /work/detail.drc -output_guide_coverage /work/coverage.rpt
write_def /work/routed.def
puts "DETAILED_ROUTED [design_is_routed -verbose]"
