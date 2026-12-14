# SPDX-License-Identifier: Apache-2.0
"""Ethernet frames for fw/eth_tx.vs and fw/eth_rx.vs."""
from zlib import crc32


def tx_words(frame):
    """(bit count, memory words) for one frame: destination address to payload; padded, FCS added."""
    frame = frame.ljust(60, b"\0")
    b = b"\x55" * 7 + b"\xd5" + frame + crc32(frame).to_bytes(4, "little")
    n = len(b) * 8
    b += bytes(-len(b) % 4)
    return n, [int.from_bytes(b[i:i + 4], "little") for i in range(0, len(b), 4)]


async def send(v, e, frame, word=40):
    """Load a frame into engine e's memory and start it."""
    n, w = tx_words(frame)
    await v.data(e, word, *w)
    await v.send(e, word * 4 << 8 | len(w), n - 1)


def rx_frame(words):
    """The frame inside the words eth_rx stored, or None if no end gives a good FCS.

    The last word was stored part-full: its bits sit at the top."""
    b = b"".join(w.to_bytes(4, "little") for w in words[:-1])
    for end in range(len(b), max(63, len(b) - 8), -1):
        if crc32(b[:end - 4]) == int.from_bytes(b[end - 4:end], "little"):
            return b[:end - 4]
    return None
