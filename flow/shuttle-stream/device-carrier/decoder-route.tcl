# One pass of the decoder stage's route. The flow is the committed routing stages':
# a fresh output directory, the input snapshot, the router's report of the whole
# design and the checksums of a completed run. A pass does not end on a finding:
# the stage reads the report back, fixes the nets that closed and routes the rest
# once more on the state the pass ended on, and refuses a last pass that leaves a
# net open or named in a finding.
set lib $::env(CARRIER_LEFS)
set out $::env(CARRIER_OUTPUT)
file mkdir $out
if {[file exists $out/detail.drc] || [file exists $out/routed.def] || [file exists $out/run.sha256]} {
    error "Use a fresh CARRIER_OUTPUT for each route"
}
set snapshot [open $out/input.def {WRONLY CREAT EXCL}]
fconfigure $snapshot -translation binary
set source [open $::env(CARRIER_INPUT) rb]
fcopy $source $snapshot
close $source
close $snapshot
read_lef $lib/tech.lef
read_lef $lib/cells.lef
foreach path [lsort [glob $lib/gf180mcu_fd_io__*.lef]] {read_lef $path}
read_lef $lib/controller.lef
read_lef $lib/mim.lef
foreach path [lsort [glob $lib/sw_bank_*.lef $lib/dut_*.lef]] {read_lef $path}
set input_hash [lindex [exec sha256sum < $out/input.def] 0]
read_def $out/input.def
set_thread_count $::env(CARRIER_THREADS)
set_routing_layers -signal Metal1-Metal5
set_routing_layers -clock Metal2-Metal5
pin_access
global_route -allow_congestion -congestion_iterations 30 -congestion_report_file $out/congestion.rpt
detailed_route -output_drc $out/detail.drc -output_guide_coverage $out/coverage.rpt
write_def $out/routed.def
set complete [design_is_routed -verbose]
puts "STAGE_DETAILED_ROUTED $complete"
report_wire_length -detailed_route -summary -file $out/length.rpt
if {![file exists $out/detail.drc]} {error "The detailed router wrote no report"}
cd $out
set outputs [exec sha256sum -- routed.def detail.drc]
set checksums [open run.sha256 {WRONLY CREAT EXCL}]
puts $checksums "$input_hash  input.def\n$outputs"
close $checksums
