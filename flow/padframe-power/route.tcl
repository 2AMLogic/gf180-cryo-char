cd [file dirname [file normalize [info script]]]
foreach lef [concat {tech.lef mim.lef ctrl.lef} [lsort [glob gf180mcu_fd_io__*.lef]] ties.lef] {
    read_lef $lef
}
read_def trial.def
set_thread_count 2
set_routing_layers -signal Metal2-Metal4
global_route -allow_congestion -guide_file route.guide

# Keep the generated guides for the rest of the die. The two measured antenna
# nets cross a short Metal4 jog near the controller, breaking their long Metal3
# spans before those spans can charge the gates during Metal3 fabrication.
proc guides_by_net {path} {
    set file [open $path r]
    set guides {}
    while {[gets $file net] >= 0} {
        if {[gets $file] ne "("} { error "Malformed guide for $net in $path" }
        set rows {}
        while {[gets $file line] >= 0 && $line ne ")"} {
            lappend rows $line
        }
        if {$line ne ")"} { error "Unterminated guide for $net in $path" }
        dict set guides $net $rows
    }
    close $file
    return $guides
}
set guides [guides_by_net route.guide]
dict for {net rows} [guides_by_net antenna.guide] {
    if {![dict exists $guides $net]} { error "Antenna repair net $net is missing" }
    dict set guides $net $rows
}
set out [open repaired.guide w]
dict for {net rows} $guides {
    puts $out "$net\n(\n[join $rows \n]\n)"
}
close $out
read_guides repaired.guide
detailed_route -output_drc drc.txt -output_maze maze.log -droute_end_iter 12
write_def routed.def
report_wire_length -detailed_route -net *
