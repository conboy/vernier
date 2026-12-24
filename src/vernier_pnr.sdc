# What placement and routing work towards: the sign-off constraints, and sharper edges.
# The cells allow 2.5 ns at the slow corner.  A net repaired to just under that on the estimate
# can miss it by a lot once it is routed (one 1 mm net went from 1.6 to 3.1 ns), so the repair
# steps aim for 1.2 ns.  Sign-off reads vernier.sdc and checks the limits of the library.
source [file join [file dirname $::env(PNR_SDC_FILE)] vernier.sdc]
set_max_transition 1.2 [current_design]
