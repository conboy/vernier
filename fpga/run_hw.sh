#!/bin/sh
# Load a bitstream into the FPGA's volatile memory and run tests on it, with OpenOCD meanwhile:
#   sh run_hw.sh build/s1.bit [test ...]              hw_test.py: every test, or the named ones
#   sh run_hw.sh - measure.py [argument ...]          another script; - if the FPGA is loaded already
# Needs access to the USB cable; without a udev rule, that means sudo (set SUDO= to go without).
cd "$(dirname "$0")"; mkdir -p build; bit=$1; shift
SUDO=${SUDO-sudo -n}
if [ "$bit" != - ]; then
  $SUDO "$(command -v openFPGALoader)" -c ft2232 --index-chain 1 -m "$bit" > build/load.log 2>&1 || { cat build/load.log; exit 1; }
fi
case "$1" in *.py) ;; *) set -- hw_test.py "$@" ;; esac
$SUDO "$(command -v openocd)" -f openocd.cfg > build/openocd.log 2>&1 &
sleep 1.5
python3 "$@"; r=$?
python3 -c "from link import JtagLink; JtagLink().s.sendall(b'shutdown\x1a')" 2>/dev/null
wait; exit $r
