# RealDigital Blackboard (XC7Z007S-1CLG400C): board clock
set_property -dict { PACKAGE_PIN H16 IOSTANDARD LVCMOS33 } [get_ports { clk_board }]
create_clock -period 10.0 [get_ports { clk_board }]
# LSM9DS1 motion sensor. The board has pull-ups on SCL, SDA and both chip selects. As an I2C
# target the sensor reads SDO_A/G as address bit 0, hence the pull-ups on our two inputs.
set_property -dict { PACKAGE_PIN H20 IOSTANDARD LVCMOS33 DRIVE 4 SLEW SLOW PULLTYPE PULLUP } [get_ports { imu_scl }]
set_property -dict { PACKAGE_PIN J19 IOSTANDARD LVCMOS33 DRIVE 4 SLEW SLOW PULLTYPE PULLUP } [get_ports { imu_sda }]
set_property -dict { PACKAGE_PIN K17 IOSTANDARD LVCMOS33 DRIVE 4 SLEW SLOW PULLTYPE PULLUP } [get_ports { imu_cs_ag }]
set_property -dict { PACKAGE_PIN K16 IOSTANDARD LVCMOS33 DRIVE 4 SLEW SLOW PULLTYPE PULLUP } [get_ports { imu_cs_m }]
set_property -dict { PACKAGE_PIN J20 IOSTANDARD LVCMOS33 PULLTYPE PULLUP } [get_ports { imu_sdo_ag }]
set_property -dict { PACKAGE_PIN L17 IOSTANDARD LVCMOS33 PULLTYPE PULLUP } [get_ports { imu_sdo_m }]
