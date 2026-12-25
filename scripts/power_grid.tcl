# SPDX-License-Identifier: Apache-2.0
# The supply of the finished layout: is every piece connected, and how much voltage gets lost on the way?
#
#   PDK=.../ihp-sg13cmos5l FINAL=runs/wokwi/final openroad -exit scripts/power_grid.tcl
#
# The flow counts "power grid violations" right after it has drawn the grid, before odb_stripes.py completes the
# stripes, and never looks again. And its report of the voltage drop stops with an error (PSM-0069), because the
# abstract view of the SRAM marks a strip of Metal4 as blocked where the stripes cross into the macro. In the real
# geometry there is nothing in the way (check_sram_power.py). So this reads the layout with an abstract view that has
# only the pins of the SRAM, and no blockages.
#
# Two cases:
#   usual   1.20 V, 25 C, activity as propagated by OpenSTA; the supply reaches every point of the Metal4 stripes
#   harsh   1.32 V, -40 C, every net changes in every second clock; the supply comes in at the two ends of each stripe

set top tt_um_conboy_vernier
set sram RM_IHPSG13_1P_512x32_c2_bm_bist
set refs $::env(PDK)/libs.ref
set final $::env(FINAL)

set f [open $refs/sg13cmos5l_sram/lef/$sram.lef]; set lef [read $f]; close $f
if {![regsub {\n  OBS\n.*?\n  END\n} $lef "\n" lef]} { puts "no blockages found in the LEF file"; exit 1 }
set f [file tempfile pins_only .lef]; puts $f $lef; close $f

read_lef $refs/sg13cmos5l_stdcell/lef/sg13cmos5l_tech.lef
read_lef $refs/sg13cmos5l_stdcell/lef/sg13cmos5l_stdcell.lef
read_lef $pins_only

define_corners usual harsh
read_liberty -corner usual $refs/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_typ_1p20V_25C.lib
read_liberty -corner usual $refs/sg13cmos5l_sram/lib/${sram}_typ_1p20V_25C.lib
read_liberty -corner harsh $refs/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_fast_1p32V_m40C.lib
read_liberty -corner harsh $refs/sg13cmos5l_sram/lib/${sram}_fast_1p32V_m55C.lib
read_def $final/def/$top.def
read_spef $final/spef/nom/$top.nom.spef
read_sdc $final/sdc/$top.sdc

# the two ends of every stripe
proc ends {net volts} {
    set f [file tempfile name .csv]
    foreach pin [[[ord::get_db_block] findBTerm $net] getBPins] {
        foreach box [$pin getBoxes] {
            set x [expr {([$box xMin] + [$box xMax]) / 2000.0}]
            foreach y [list [expr {[$box yMin] / 1000.0 + 1.5}] [expr {[$box yMax] / 1000.0 - 1.5}]] {
                puts $f "$x,$y,2,$volts"
            }
        }
    }
    close $f
    return $name
}

foreach {corner volts} {usual 1.20 harsh 1.32} {
    puts "\n== $corner"
    if {$corner eq "harsh"} { set_power_activity -global -activity 0.5 -duty 0.5 }
    report_power -corner $corner
    foreach {net v} [list VPWR $volts VGND 0] {
        set_pdnsim_net_voltage -net $net -voltage $v -corner $corner
        set args [list -net $net -corner $corner]
        if {$corner eq "harsh"} { lappend args -vsrc [ends $net $v] }
        analyze_power_grid {*}$args
    }
}
