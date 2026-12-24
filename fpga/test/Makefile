# The FPGA top level in simulation: make
SIM ?= icarus
SRC = $(PWD)/../../src
export PYTHONPATH := $(PWD)/../../sw:$(PWD):$(PYTHONPATH)
COMPILE_ARGS += -DSIM -DSIM_RTL -g2012
VERILOG_SOURCES = $(PWD)/stubs.v $(PWD)/../top.v $(PWD)/../jtag_spi.v $(PWD)/../logic_an.v $(PWD)/../cells_xc7.v \
  $(addprefix $(SRC)/,project.v vn_engine.v vn_lines.v vn_mem.v vn_fifo.v vn_spi.v)
TOPLEVEL = top
COCOTB_TEST_MODULES = test_fpga
include $(shell cocotb-config --makefiles)/Makefile.sim
