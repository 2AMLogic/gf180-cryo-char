# CARRIER_INPUT, CARRIER_LEFS and CARRIER_OUTPUT are set by the caller.
set lib $::env(CARRIER_LEFS)
set out $::env(CARRIER_OUTPUT)
file mkdir $out
read_lef $lib/tech.lef
read_lef $lib/cells.lef
foreach path [lsort [glob $lib/gf180mcu_fd_io__*.lef]] {read_lef $path}
read_lef $lib/controller.lef
read_lef $lib/mim.lef
foreach path [lsort [glob $lib/sw_bank_*.lef]] {read_lef $path}
foreach path [lsort [glob -nocomplain $lib/dut_*.lef]] {read_lef $path}
read_def $::env(CARRIER_INPUT)
set block [ord::get_db_block]
set nets 0
set sinks 0
set fixed 0
set fixed_terms 0
foreach net [$block getNets] {
    if {[$net isSpecial] && [$net getSigType] eq "SIGNAL"} {
        if {![llength [$net getSWires]]} {error "Missing fixed route on [$net getName]"}
        incr fixed
        incr fixed_terms [llength [$net getITerms]]
    }
    if {![regexp {^(bank|member)_enable} [$net getName]]} {continue}
    set drivers 0
    foreach pin [$net getITerms] {
        if {[[$pin getInst] getName] eq "ctrl"} {incr drivers} else {incr sinks}
    }
    if {$drivers != 1} {error "Incorrect controller source count on [$net getName]"}
    incr nets
}
if {$nets != 90 || $sinks != 822 || $fixed != 17 || $fixed_terms != 217} {
    error "Imported $nets control nets, $sinks bank sinks, $fixed fixed analog nets with $fixed_terms terminals"
}
puts "CONTROL_ENDPOINTS $nets nets $sinks sinks"
puts "FIXED_ANALOG $fixed nets $fixed_terms terminals"
set receiver [expr {[$block findInst ro_mode_inv] ne "NULL"}]
if {$receiver} {
    foreach name {ro_read ro_read_b static_pad802_A static_pad802_CS static_pad802_IE static_pad802_OE static_pad802_PD static_pad802_PU static_pad802_SL} {
        set net [$block findNet $name]
        if {$net eq "NULL" || [$net getWire] eq "NULL"} {error "Missing receiver wiring on $name"}
    }
}
set devices 0
foreach inst [$block getInsts] {
    if {![string match "dut_*" [$inst getName]]} {continue}
    incr devices
    foreach term [$inst getITerms] {
        set pin [[$term getMTerm] getName]
        if {[$term getNet] == "NULL" && !(!$receiver && [$inst getName] == "dut_ro_bank" && $pin in {read read_b})} {
            error "No declared connection for [$inst getName].$pin"
        }
    }
}
if {$devices != 0 && $devices != 11} {error "Partial device population: $devices banks"}
puts "SPECIMEN_BANKS $devices"
set_thread_count 8
set_routing_layers -signal Metal1-Metal5
set_routing_layers -clock Metal2-Metal5
pin_access
global_route -congestion_iterations 60 -congestion_report_file $out/congestion.rpt -allow_congestion
write_guides $out/control.guide
report_wire_length -global_route -summary -file $out/global-length.rpt
if {[info exists ::env(CARRIER_GLOBAL_ONLY)] && $::env(CARRIER_GLOBAL_ONLY)} {
    puts "GLOBAL_ONLY Finished routing guides for the carrier"
    exit 0
}
detailed_route -output_drc $out/detail.drc -drc_report_iter_step 5 -output_guide_coverage $out/coverage.rpt
write_def $out/routed.def
set complete [design_is_routed -verbose]
puts "DETAILED_ROUTED $complete"
report_wire_length -detailed_route -summary -file $out/detail-length.rpt
if {!$complete} {error "Detailed router left open nets"}
if {![file exists $out/detail.drc] || [file size $out/detail.drc]} {error "Detailed router left design-rule findings"}
