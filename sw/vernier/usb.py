# SPDX-License-Identifier: Apache-2.0
"""USB packet helpers for fw/usb_device.vs and fw/usb_host.vs."""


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


# ---- the host's side ----------------------------------------------------------------------
PID = {"OUT": 0xE1, "IN": 0x69, "SETUP": 0x2D, "DATA0": 0xC3, "DATA1": 0x4B, "ACK": 0xD2, "NAK": 0x5A, "STALL": 0x1E}
NAME = {v: k for k, v in PID.items()}


def crc5(v):
    c = 0x1F
    for i in range(11):
        c = c >> 1 ^ (0x14 if (c ^ v >> i) & 1 else 0)
    return c ^ 0x1F


def transaction(kind, addr, ep=0, data=None, toggle=0):
    """Memory words of one transaction for fw/usb_host.vs: a token and, with `data`, the data packet."""
    v = addr | ep << 7
    packets = [bytes([0x80, PID[kind]]) + (v | crc5(v) << 11).to_bytes(2, "little")]
    if data is not None:
        packets.append(bytes([0x80, PID["DATA1" if toggle else "DATA0"]]) + bytes(data) + crc16(data).to_bytes(2, "little"))
    out = []
    for i, p in enumerate(packets):
        out.append(8 * len(p) - 1 | (i < len(packets) - 1) << 7)
        p += bytes(-len(p) % 4)
        out += [int.from_bytes(p[i:i + 4], "little") for i in range(0, len(p), 4)]
    return out


def answer(words):
    """What fw/usb_host.vs pushed: (None, "ACK", "NAK", "STALL", "DATA0", "DATA1" or "damaged", payload)."""
    s = words[-1]
    if s >> 16:
        return "damaged", b""
    if not s >> 8:
        return NAME.get(s, None), b""
    n = s >> 8                                      # payload and CRC
    b = b"".join(w.to_bytes(4, "little") for w in words[:n // 4])
    b += (words[n // 4] >> 32 - 8 * (n % 4)).to_bytes(n % 4, "little") if n % 4 else b""
    assert crc16(b[:-2]) == int.from_bytes(b[-2:], "little")
    return {PID["DATA0"] >> 1: "DATA0", PID["DATA1"] >> 1: "DATA1"}[s & 127], b[:-2]
