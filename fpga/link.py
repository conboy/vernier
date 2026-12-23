# SPDX-License-Identifier: Apache-2.0
"""Vernier's host link over a JTAG cable, through OpenOCD's Tcl port and fpga/jtag_spi.v."""
import socket


def frame(header, payload_bits, n):
    """A scan as an integer whose bit 0 travels first: 1, 16-bit header and payload MSB first, 4 spare."""
    v = 1 << 16 | header
    s = f"{v:017b}" + (f"{payload_bits:0{n}b}" if n else "") + "0000"
    return len(s), int(s[::-1], 2)


class JtagLink:
    def __init__(self, port=6666, tap="zynq.pl"):
        self.s, self.tap = socket.create_connection(("127.0.0.1", port)), tap
        self.scans = 0

    def cmd(self, c):
        self.s.sendall(c.encode() + b"\x1a")
        r = b""
        while not r.endswith(b"\x1a"):
            d = self.s.recv(65536)
            if not d:
                raise ConnectionError("OpenOCD closed the connection")
            r += d
        return r[:-1].decode().strip()

    def scan(self, header, payload=0, n=0):
        """Returns the n bits that came back, as an integer (first bit = MSB)."""
        total, v = frame(header, payload, n)
        r = self.cmd(f"drscan {self.tap} {total} 0x{v:x}")
        self.scans += 1
        try:
            x = int(r, 16)
        except ValueError:
            raise RuntimeError(f"OpenOCD: {r!r}")
        # the bypassed ARM DAP costs one clock, which OpenOCD removes from the
        # front of TDO but which has already moved our bits by one
        bits = f"{x:0{total}b}"[::-1]
        return int(bits[self.skew + 17:self.skew + 17 + n], 2) if n else 0
    skew = 1                                    # see scan()

    def connect(self):
        self.cmd(f"irscan {self.tap} 0x02")

    def control(self, c):
        self.scan(0x8000 | c)

    def status(self):
        """(magic ok, PLL locked, chip clock count)"""
        self.scan(0xFFFF, 0, 0)
        w = self.scan(0xFFFF, 0, 64)
        return w >> 56 == 0xA5, bool(w >> 48 & 1), w & (1 << 40) - 1

    async def xfer(self, data):
        n = 8 * len(data)
        if n >= 1 << 15:
            raise ValueError("transfer too long")
        return self.scan(n, int.from_bytes(data, "big"), n).to_bytes(len(data), "big")
