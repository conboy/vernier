# RTL:        make
# gate level: GATES=yes make     (needs PDK_ROOT and gate_level_netlist.v, as in CI)
SIM ?= icarus
TOPLEVEL_LANG ?= verilog
SRC_DIR = $(PWD)/../src
PROJECT_SOURCES = project.v vn_engine.v vn_lines.v vn_mem.v vn_fifo.v vn_spi.v
export PYTHONPATH := $(PWD)/../sw:$(PWD):$(PYTHONPATH)
VERILOG_SOURCES += $(PWD)/sram_model/RM_IHPSG13_1P_1024x32_c2_bm_bist.v $(PWD)/sram_model/RM_IHPSG13_1P_core_behavioral_bm_bist.v
COMPILE_ARGS += -DFUNCTIONAL -DSIM -g2012
ifneq ($(GATES),yes)
SIM_BUILD = sim_build/rtl$(CORNER)
COMPILE_ARGS += -DSIM_RTL
# CORNER=slow|fast picks the tap delay; default typical
ifeq ($(CORNER),slow)
COMPILE_ARGS += -DVN_TAP_R=0.63 -DVN_TAP_F=0.66
endif
ifeq ($(CORNER),fast)
COMPILE_ARGS += -DVN_TAP_R=0.30 -DVN_TAP_F=0.31
endif
VERILOG_SOURCES += $(addprefix $(SRC_DIR)/,$(PROJECT_SOURCES))
else
SIM_BUILD = sim_build/gl
COMPILE_ARGS += -DGL_TEST
PDK ?= ihp-sg13cmos5l
PDK_CELL_PREFIX = $(patsubst ihp-%,%,$(PDK))
PDK_LIBS_REF = $(PDK_ROOT)/$(PDK)/libs.ref
VERILOG_SOURCES += $(wildcard $(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_stdcell/verilog/$(PDK_CELL_PREFIX)_udp.v)
VERILOG_SOURCES += $(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_stdcell/verilog/$(PDK_CELL_PREFIX)_stdcell.v
# SDF=path/to/file.sdf: annotate the layout's cell delays (cocotb's CORNER then only names the run).
# scripts/sdf_for_icarus.py prepares the SDF and the netlist (see there for what it leaves out),
# and measures the delay-line cell, which the tests then expect instead of the modelled tap delay.
ifneq ($(SDF),)
SIM_BUILD = sim_build/gl_sdf
SDF_DIR := $(PWD)/$(SIM_BUILD)
$(shell mkdir -p $(SDF_DIR) && python3 $(PWD)/../scripts/sdf_for_icarus.py $(abspath $(SDF)) \
    $(PWD)/gate_level_netlist.v $(SDF_DIR)/cells.sdf $(SDF_DIR)/netlist.v $(SDF_DIR)/tap)
VERILOG_SOURCES += $(SDF_DIR)/netlist.v
COMPILE_ARGS += -gspecify -DSDF_FILE=\"$(SDF_DIR)/cells.sdf\"
export VN_SDF_TAP := $(shell cat $(SDF_DIR)/tap)
else
VERILOG_SOURCES += $(PWD)/gate_level_netlist.v
endif
endif
ifeq ($(DUMP),1)
COMPILE_ARGS += -DDUMP
endif
VERILOG_SOURCES += $(PWD)/tb.v
TOPLEVEL = tb
COCOTB_TEST_MODULES ?= test
include $(shell cocotb-config --makefiles)/Makefile.sim
