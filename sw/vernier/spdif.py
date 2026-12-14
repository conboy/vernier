# SPDX-License-Identifier: Apache-2.0
"""IEC 60958 (S/PDIF) blocks as NRZI cells for fw/spdif_tx.vs: a 0 toggles the line."""
PRE = {"B": "11101000", "M": "11100010", "W": "11100100"}     # line levels after a low cell


def subframe(kind, sample, channel_status=0):
    """64 cells, as 1 = edge, for one 24-bit sample."""
    lv = [0] + [int(c) for c in PRE[kind]]
    edges = [a ^ b for a, b in zip(lv, lv[1:])]
    bits = [sample >> i & 1 for i in range(24)] + [0, 0, channel_status]
    bits.append(sum(bits) & 1)
    for b in bits:
        edges += [1, b]
    return edges


def cells(samples, status=0):
    """samples: (left, right) pairs; one block is 192 of them. Returns queue words."""
    e = []
    for i, (l, r) in enumerate(samples):
        cs = status >> i % 192 & 1
        e += subframe("M" if i % 192 else "B", l, cs) + subframe("W", r, cs)
    e = [1 - x for x in e]                      # NRZI: 0 toggles
    return [sum(b << k for k, b in enumerate(e[i:i + 32])) for i in range(0, len(e), 32)]
