#!/bin/sh
# needs SymbiYosys and boolector (oss-cad-suite has both)
cd "$(dirname "$0")" && for m in engine outline fifo; do sby -f $m.sby || exit 1; done
