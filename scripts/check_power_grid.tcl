# SPDX-License-Identifier: Apache-2.0
# Is every piece of the supply nets of the finished layout connected?   ODB=final.odb openroad -exit check_power_grid.tcl
#
# The flow counts "power grid violations" right after it has drawn the grid, before odb_stripes.py completes the
# stripes, and never looks again. This looks at the end. What is left are "shorted shapes" (PSM-0043) on Metal4 where
# stripes land on the SRAM macros: false, see check_sram_power.py. An unconnected shape would be a PSM-0038 or -0039.
read_db $::env(ODB)
foreach net {VPWR VGND} {
    puts "== $net"
    if {[catch {check_power_grid -net $net -dont_require_terminals} e]} { puts "not clean: $e" }
}
