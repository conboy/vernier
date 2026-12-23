#!/bin/sh
# Load a bitstream into the FPGA's volatile memory and run hw_test.py: sh run_hw.sh build/s1.bit [test ...]
# Needs access to the USB cable; without a udev rule, that means sudo (set SUDO= to go without).
cd "$(dirname "$0")"; bit=$1; shift
SUDO=${SUDO-sudo -n}
if [ "$bit" != - ]; then
  $SUDO "$(command -v openFPGALoader)" -c ft2232 --index-chain 1 -m "$bit" > build/load.log 2>&1 || { cat build/load.log; exit 1; }
fi
$SUDO "$(command -v openocd)" -f openocd.cfg > build/openocd.log 2>&1 &
sleep 1.5
python3 hw_test.py "$@"; r=$?
python3 -c "from link import JtagLink; JtagLink().s.sendall(b'shutdown\x1a')" 2>/dev/null
wait; exit $r
