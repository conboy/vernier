# SPDX-License-Identifier: Apache-2.0
"""CAN frames as fw/can_tx.vs wants them."""


def frame(ident, data, rtr=0):
    """Start of frame to end of data, unstuffed: ({byte address, bits - 1} is up to the caller) bits - 1, memory words."""
    s = f"0{ident:011b}{rtr}00{len(data):04b}" + "".join(f"{x:08b}" for x in data)
    n = len(s) - 1
    s += "0" * (-len(s) % 32)
    return n, [int(s[i:i + 32], 2) for i in range(0, len(s), 32)]


def crc(ident, data, rtr=0):
    """The CRC a receiver should see, computed bit by bit from the specification."""
    c = 0
    for bit in f"0{ident:011b}{rtr}00{len(data):04b}" + "".join(f"{x:08b}" for x in data):
        c = c << 1 ^ (0x4599 if (c >> 14 & 1) ^ int(bit) else 0)
        c &= 0x7FFF
    return c


def data(words, n):
    """The n data bytes that fw/can_rx.vs pushed (a shorter last word is right-aligned)."""
    out = b"".join(w.to_bytes(4, "big") for w in words[:n // 4])
    return out + ((words[-1] & (1 << 8 * (n % 4)) - 1).to_bytes(n % 4, "big") if n % 4 else b"")
