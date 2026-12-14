# SPDX-License-Identifier: Apache-2.0
"""USB packet helpers for fw/usb_device.vs."""


def crc16(data):
    c = 0xFFFF
    for b in data:
        c ^= b
        for _ in range(8):
            c = c >> 1 ^ (0xA001 if c & 1 else 0)
    return c ^ 0xFFFF


def in_packet(payload, toggle):
    """Words to queue for one IN transaction: bit count, then the packet."""
    b = bytes([0x80, 0x4B if toggle else 0xC3]) + payload + crc16(payload).to_bytes(2, "little")
    n = len(b) * 8
    b += bytes(-len(b) % 4)
    return [n - 1] + [int.from_bytes(b[i:i + 4], "little") for i in range(0, len(b), 4)]


async def patch_address(v, e, prog, addr):
    """The device address is an operand in the running program."""
    w = prog.words[prog.labels["myaddr"]] & ~(255 << 19) | (addr & 127) << 19
    await v.data(e, prog.labels["myaddr"], w)


async def queue_in(v, e, payload, toggle):
    """Queue an IN packet of up to 8 bytes and release it."""
    assert len(payload) <= 8, "a full queue: bMaxPacketSize0 must be 8"
    await v.send(e, *in_packet(payload, toggle))
    await v.set_flags(1)
