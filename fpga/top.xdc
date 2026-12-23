# RealDigital Blackboard (XC7Z007S-1CLG400C): board clock
set_property -dict { PACKAGE_PIN H16 IOSTANDARD LVCMOS33 } [get_ports { clk_board }]
create_clock -period 10.0 [get_ports { clk_board }]
