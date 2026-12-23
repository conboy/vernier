#!/bin/sh
# Bitstream for the board: sh build.sh [seed].  Runs inside the openXC7 nix shell.
set -e
cd "$(dirname "$0")"; mkdir -p build
SEED=${1:-1} PART=xc7z007sclg400-1 CHIPDB=${CHIPDB:?path to the xc7z010 chip database}
[ -n "$NOSYNTH" ] || yosys -q -l build/synth.log synth.ys
python3 place.py build/synth.json build/top.json
O=build/s$SEED
nextpnr-himbaechel --chipdb $CHIPDB --device $PART -o xdc=top.xdc -o fasm=$O.fasm --json build/top.json \
  --freq 60 --timing-allow-fail --seed $SEED --report $O.json --write $O.routed.json > $O.log 2>&1 || { tail -20 $O.log; exit 1; }
grep "Max frequency for clock" $O.log | tail -2
fasm2frames --db-root $PRJXRAY_DB_DIR/zynq7 --part $PART $O.fasm > $O.frames
xc7frames2bit --part_file $PRJXRAY_DB_DIR/zynq7/$PART/part.yaml --part_name $PART --frm_file $O.frames --output_file $O.bit
ls -l $O.bit
