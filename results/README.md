# Logs and measurements

What the numbers in the documents come from. The Verilog is the same in all of these runs: it has not changed since
the freeze, and [`proto/frozen.sha256`](../proto/frozen.sha256) has its hashes. Paths of the machine that ran them are
taken out, nothing else.

| File | What | How to repeat it |
|---|---|---|
| [`../proto/results/`](../proto/results) | the held-out test: `sim.json`, `board.json`, and all records of the pads (`records/*.vcd.gz`) | `python3 proto/run.py --json F --keep DIR`, with `--board BITSTREAM` for the FPGA; `python3 proto/replay.py` puts the records before sigrok again |
| [`protocols/other_data.txt`](protocols/other_data.txt) | all 56 protocols in simulation a hundred times more, with other random data; in ten of the runs the host pauses | `python3 proto/run.py --seed other-N`, with `--lazy 400` for the pauses |
| [`../fpga/blind/log.txt`](../fpga/blind/log.txt) | every run of the random protocols, failures included | [`fpga/README.md`](../fpga/README.md) |
| [`rtl/regression.txt`](rtl/regression.txt) | all tests on the RTL; those below the clock at three corners; 200 random programs | `cd test && make COCOTB_TEST_MODULES=...`, see [`test.yaml`](../.github/workflows/test.yaml) |
| [`formal/proofs.txt`](formal/proofs.txt) | the 18 runs of the proofs, with their cover statements | `sh formal/run.sh` |
| [`formal/faults.txt`](formal/faults.txt) | each of the 1,379 planted faults, and the property that caught it | `python3 formal/mutants.py --module NAME` |
| [`gates/functional.txt`](gates/functional.txt) | the tests on the final netlist, without delays | `make GATES=yes`, with the netlist as `test/gate_level_netlist.v` |
| `gates/timing_*.txt` | tests below the clock on the final netlist, with the delays of the layout at three corners | `make GATES=yes SDF=... CORNER=...` |
| [`layout/precheck.md`](layout/precheck.md) | Tiny Tapeout's precheck | Tiny Tapeout's `tt_tool.py`, or the `gds` action |
| [`layout/metrics.json`](layout/metrics.json), [`timing.txt`](layout/timing.txt) | everything LibreLane counts; static timing at three corners | the same |
| `layout/linearity_*` | delay of every tap of the four lines, from static timing | [`scripts/line_linearity.py`](../scripts/line_linearity.py) |
| [`layout/sram_power.txt`](layout/sram_power.txt), [`power_grid.txt`](layout/power_grid.txt) | supply of the memories in the GDS; the whole grid, and the voltage that it loses | [`scripts/check_sram_power.py`](../scripts/check_sram_power.py), [`power_grid.tcl`](../scripts/power_grid.tcl) |
| [`layout/repeat.txt`](layout/repeat.txt) | three builds of the layout, compared record by record | [`scripts/gdscmp.py`](../scripts/gdscmp.py) |
| [`layout/wire_model.txt`](layout/wire_model.txt), [`area_by_block.txt`](layout/area_by_block.txt) | capacitance of the wires; cells of each block | [`scripts/wire_model.py`](../scripts/wire_model.py); Yosys |
| [`fpga/hw_test.txt`](fpga/hw_test.txt), [`lockstep.txt`](fpga/lockstep.txt), [`measure.txt`](fpga/measure.txt) | the FPGA board: all tests, 20,000 random programs, the measurements in the figures (points in [`measure.json`](fpga/measure.json)) | [`fpga/README.md`](../fpga/README.md) |

## Three entries in the layout's metrics that look bad

* `design__power_grid_violation__count` is **12,699**. The flow counts them right after it has drawn the supply grid,
  before the step that completes it over the memories, and never again. In the finished layout there is no
  unconnected shape ([`power_grid.txt`](layout/power_grid.txt)).
* `magic__illegal_overlap__count` is **45**. Supply stripes cross a strip of Metal4 which the memory's abstract view
  marks as blocked. In the real geometry nothing is there to collide with: the design-rule check of the GDS is clean,
  and [`check_sram_power.py`](../scripts/check_sram_power.py) finds no piece of Metal4 that joins two nets. OpenROAD
  takes the same places for shorts and refuses to report the voltage drop, so
  [`power_grid.tcl`](../scripts/power_grid.tcl) gives it a view of the memory without blockages.
* `design__max_fanout_violation__count` is **2**. Fanout is a rule of thumb; slew and load, which it stands for, have
  no violation.
