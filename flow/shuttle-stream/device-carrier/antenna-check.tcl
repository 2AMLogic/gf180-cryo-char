# Run the detailed router's checker on the fixed routes of one carrier DEF.
# CARRIER_INPUT, CARRIER_LEFS, CARRIER_OUTPUT and CARRIER_BOX are set by the caller.
# CARRIER_BOX is "x1 y1 x2 y2" in DEF units of 0.5 nm.
set lib $::env(CARRIER_LEFS)
read_lef $lib/tech.lef
read_lef $lib/cells.lef
foreach path [lsort [glob $lib/gf180mcu_fd_io__*.lef]] {read_lef $path}
read_lef $lib/controller.lef
read_lef $lib/mim.lef
foreach path [lsort [glob $lib/sw_bank_*.lef $lib/dut_*.lef]] {read_lef $path}
read_def $::env(CARRIER_INPUT)
set net [[ord::get_db_block] findNet F1_424]
if {$net eq "NULL" || [$net getWire] eq "NULL"} {error "F1_424 has no wire"}
set_thread_count 4
drt::check_drc -box $::env(CARRIER_BOX) -output_file $::env(CARRIER_OUTPUT)
puts "ANTENNA_REPAIR_CHECKED [file size $::env(CARRIER_OUTPUT)] bytes of findings"
