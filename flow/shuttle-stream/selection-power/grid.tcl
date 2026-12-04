# Regenerate the core PG mesh for the physical compact selection placements.
# The wrapper supplies paths, cap_placements (micrometres), and the output directory.
read_lef $tech_lef
read_lef $cap_lef
read_lef $controller_lef
read_verilog $floorplan_v
link_design cryo_grid_trial
initialize_floorplan -site GF018hv5v_mcu_sc7 -die_area {0 0 3932 5122} -core_area {442.4 442.96 3489.92 4676.56}
make_tracks
foreach {code x y} $cap_placements {
    place_macro -macro_name spec_$code -location [list $x $y] -orientation R0 -exact
}
place_macro -macro_name ctrl -location {1600 1900} -orientation R0 -exact
set block [ord::get_db_block]
foreach {name kind} {VDD POWER VSS GROUND} {
    set net [odb::dbNet_create $block $name]
    $net setSigType $kind
    $net setSpecial
}
add_global_connection -net VDD -pin_pattern {^VDD$} -power
add_global_connection -net VSS -pin_pattern {^VSS$} -ground
global_connect
set_voltage_domain -name CORE -power VDD -ground VSS
define_pdn_grid -name core_grid -voltage_domains CORE -starts_with POWER
add_pdn_ring -grid core_grid -layers {Metal4 Metal5} -widths {25 25} -spacings {1.7 1.7} -core_offsets {6 6}
# These two values move only the vertical VDD stripes 0.1 µm east,
# clearing capacitor 455's fill while preserving the VSS fill windows in the banks.
add_pdn_stripe -grid core_grid -layer Metal4 -width 5 -pitch 75 -spacing 0.90 -offset 13.92 -starts_with POWER -extend_to_core_ring
add_pdn_stripe -grid core_grid -layer Metal5 -width 5 -pitch 75 -spacing 1 -offset 14.15 -starts_with POWER -extend_to_core_ring
add_pdn_connect -grid core_grid -layers {Metal4 Metal5}
define_pdn_grid -macro -name ctrl_grid -instances {ctrl} -voltage_domains CORE -grid_over_pg_pins -halo {0 0 0 0}
add_pdn_connect -grid ctrl_grid -layers {Metal4 Metal5}
pdngen
foreach rail {VDD VSS} { check_power_grid -net $rail -dont_require_terminals }
write_def [file join $out core.def]
set f [open [file join $out core-shapes.txt] w]
puts $f "UNITS [$block getDbUnitsPerMicron]"
proc rectangle {f net shape x y} {
    set layer [[$shape getTechLayer] getName]
    puts $f "$net $layer [expr {[$shape xMin] + $x}] [expr {[$shape yMin] + $y}] [expr {[$shape xMax] + $x}] [expr {[$shape yMax] + $y}]"
}
foreach rail {VDD VSS} {
    foreach wire [[$block findNet $rail] getSWires] {
        foreach shape [$wire getWires] {
            if {[$shape isVia]} {
                lassign [$shape getViaXY] x y
                foreach box [[$shape getBlockVia] getBoxes] { rectangle $f $rail $box $x $y }
            } else {
                rectangle $f $rail $shape 0 0
            }
        }
    }
}
close $f
