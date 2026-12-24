#!/bin/sh
# Every proof: sh formal/run.sh   (about a minute; needs SymbiYosys and boolector, oss-cad-suite has both)
#   isa      the engine does what sw/vernier/model.py says, for every instruction, state and input
#   engine   what holds in every cycle since reset, whatever the program
#   outline  the output delay line: the select never moves while an edge is in flight
#   inline   the input delay line: nearest sample, exact stamps
#   fifo     the queues
#   spi      the host port, for any transaction
#   chip     what connects the blocks: registers, memory port, queues, pins
set -e
cd "$(dirname "$0")"
python3 isa2v.py > isa_step.v
for m in isa engine outline inline fifo spi chip; do sby -f $m.sby; done
