#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare two GDS files record by record: python3 -I gdscmp.py A.gds B.gds
The dates in a GDS (records BGNLIB and BGNSTR) change with every build, so two equal layouts never have the same hash.
Exit code 0 if nothing but dates differs."""
import struct, sys


def records(path):
    d = open(path, 'rb').read(); i = 0
    while i + 4 <= len(d):
        n, t = struct.unpack('>HH', d[i:i + 4])
        if n < 4: break
        yield t >> 8, d[i + 4:i + n]
        i += n


a, b = records(sys.argv[1]), records(sys.argv[2])
n = diff = dates = 0
while True:
    x, y = next(a, None), next(b, None)
    if x is None and y is None: break
    n += 1
    if x == y: continue
    if x and y and x[0] == y[0] and x[0] in (1, 5): dates += 1
    else: diff += 1
print(f'{n} records: {diff} differ in content, {dates} only in their date')
sys.exit(diff != 0)
