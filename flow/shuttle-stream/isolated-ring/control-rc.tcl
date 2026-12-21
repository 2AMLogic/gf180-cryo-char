# OpenRCX extraction of the decoder stage for the controller-driven Kelvin bench.
# CARRIER_LEFS, CARRIER_INPUT, CARRIER_OUTPUT and PDK_ROOT are set by the caller: the
# staged carrier LEFs, the decoder stage's DEF, the SPEF to write and the pinned PDK.
# The nominal GF180D rules are the receiver bench's (flow/shuttle-stream/README.md).
set lib $::env(CARRIER_LEFS)
read_lef $lib/tech.lef
read_lef $lib/cells.lef
foreach path [lsort [glob $lib/gf180mcu_fd_io__*.lef]] {read_lef $path}
read_lef $lib/controller.lef
read_lef $lib/mim.lef
foreach path [lsort [glob $lib/sw_bank_*.lef $lib/dut_*.lef]] {read_lef $path}
read_def $::env(CARRIER_INPUT)
set block [ord::get_db_block]
puts "RCX_BLOCK [$block getName] nets [llength [$block getNets]] blockages [llength [$block getObstructions]]"
extract_parasitics -ext_model_file $::env(PDK_ROOT)/gf180mcuD/libs.tech/librelane/rules.openrcx.gf180mcuD.nom
write_spef $::env(CARRIER_OUTPUT)
puts "RCX_DONE"
