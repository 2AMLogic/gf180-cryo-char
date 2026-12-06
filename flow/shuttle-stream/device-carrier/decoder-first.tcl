# Trial route with the corridor between the two large MIM specimens closed to
# this stage's global routes. The flow is the committed trial script, sourced
# unchanged below; the adjustment needs the technology and names one layer, so
# the `global_route` that stands in for the committed one until that script
# ends applies it to every signal routing layer first.
# TRIAL_CORRIDOR is the corridor as "x1 y1 x2 y2" in micrometres and
# TRIAL_CORRIDOR_ADJUSTMENT the share of its routing capacity that global
# routing gives up. Without both, this script is the committed trial.
if {[info exists ::env(TRIAL_CORRIDOR)]} {
    rename global_route trial_global_route
    proc global_route {args} {
        set corridor $::env(TRIAL_CORRIDOR)
        set adjustment $::env(TRIAL_CORRIDOR_ADJUSTMENT)
        puts "TRIAL_CORRIDOR_APPLIED $corridor -adjustment $adjustment"
        foreach layer {Metal1 Metal2 Metal3 Metal4 Metal5} {
            set_global_routing_region_adjustment $corridor -layer $layer -adjustment $adjustment
        }
        uplevel 1 [list trial_global_route {*}$args]
    }
}
source [file join [file dirname [info script]] trial-route.tcl]
