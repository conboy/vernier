# Timing constraints for Vernier.  Same as LibreLane's defaults, except that
# the tapped delay lines are asynchronous on purpose.
create_clock [get_ports clk] -name clk -period $::env(CLOCK_PERIOD)
set ins [list]
foreach p [all_inputs] { if {[get_property $p full_name] ne "clk"} { lappend ins $p } }
set d [expr $::env(CLOCK_PERIOD) * $::env(IO_DELAY_CONSTRAINT) / 100.0]
set_input_delay  $d -clock clk $ins
set_output_delay $d -clock clk [all_outputs]
set_max_fanout $::env(MAX_FANOUT_CONSTRAINT) [current_design]
if { [info exists ::env(MAX_TRANSITION_CONSTRAINT)] } { set_max_transition $::env(MAX_TRANSITION_CONSTRAINT) [current_design] }
if { [info exists ::env(MAX_CAPACITANCE_CONSTRAINT)] } { set_max_capacitance $::env(MAX_CAPACITANCE_CONSTRAINT) [current_design] }
set_driving_cell -lib_cell [lindex [split $::env(SYNTH_DRIVING_CELL) "/"] 0] -pin [lindex [split $::env(SYNTH_DRIVING_CELL) "/"] 1] $ins
if { ![info exists ::env(SYNTH_CLK_DRIVING_CELL)] } { set ::env(SYNTH_CLK_DRIVING_CELL) $::env(SYNTH_DRIVING_CELL) }
set_driving_cell -lib_cell [lindex [split $::env(SYNTH_CLK_DRIVING_CELL) "/"] 0] -pin [lindex [split $::env(SYNTH_CLK_DRIVING_CELL) "/"] 1] [get_ports clk]
set_load [expr $::env(OUTPUT_CAP_LOAD) / 1000.0] [all_outputs]
# Jitter moves both edges of a hold check together, and the 5 % derate below
# already covers on-chip variation: 0.25 ns for setup, 0.10 ns for hold.  With
# 0.25 ns for both, every enable flop fails hold against itself and the flow
# adds 6400 buffers.
set_clock_uncertainty -setup $::env(CLOCK_UNCERTAINTY_CONSTRAINT) [get_clocks clk]
set_clock_uncertainty -hold 0.10 [get_clocks clk]
set_clock_transition $::env(CLOCK_TRANSITION_CONSTRAINT) [get_clocks clk]
set_timing_derate -early [expr 1 - $::env(TIME_DERATING_CONSTRAINT) / 100.0]
set_timing_derate -late  [expr 1 + $::env(TIME_DERATING_CONSTRAINT) / 100.0]
if { [info exists ::env(OPENLANE_SDC_IDEAL_CLOCKS)] && $::env(OPENLANE_SDC_IDEAL_CLOCKS) } {
    unset_propagated_clock [all_clocks]
} else {
    set_propagated_clock [all_clocks]
}
# Every pad input goes into a two-flop synchroniser or a delay line.
set_false_path -from $ins
# A signal inside a delay line is sampled at all phases of the clock; the
# launch side is covered by the guard taps (docs/verification.md).  The input line
# begins at its driver: without it, hold repair puts a buffer in front of the first sampler.
set taps [get_pins -quiet {*u_dly/X *u_in.u_a.u_inv/Y}]
if { [llength $taps] > 0 } { set_false_path -through $taps }
puts "\[INFO\] vernier.sdc: [llength $taps] delay taps excluded from timing"
