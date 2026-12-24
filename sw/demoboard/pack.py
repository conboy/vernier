#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Assembles programs on the PC for vernier_board.py: python3 pack.py > programs.json"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from vernier.asm import assemble

BIT = 60e6 / 115200
WANTED = {"cal": {}, "uart_tx": dict(BIT=BIT), "uart_rx": dict(BIT=BIT, pins={"uio1": "uio0"})}      # name: settings

out = {}
for name, settings in WANTED.items():
    with open(os.path.join(HERE, "../../fw", name + ".vs")) as f:
        p = assemble(f.read(), **settings)
    out[name] = dict(words=p.words, out_map=p.out_map, in_map=p.in_map, bus_map=p.bus_map)
json.dump(out, sys.stdout)
