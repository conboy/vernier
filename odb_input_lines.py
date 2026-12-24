# SPDX-License-Identifier: Apache-2.0
# Places each input delay line as one block, before global placement: two taps per row, row after
# row in a snake, and next to every tap the flip-flop that samples it.
#
# To the placer a delay line is a chain of cells that is excluded from timing.  Any other pull
# stretches it: in our layouts the register behind the "scope" pulled one engine's samplers to
# the middle of the die, neighbouring taps ended up 500 um apart, and the line's integral error
# was 1.0 tap (0.42 ns) where the other engine's was 0.17.  See scripts/line_linearity.py.
import click
from reader import click_odb

FLIP = {"R0": "MY", "MX": "R180"}               # mirrored left to right


@click.command()
@click.option("--line", "lines", multiple=True, type=(str, float, float), help="Instance prefix, x and y (um) of the block's lower left corner")
@click_odb
def place(reader, lines):
    block = reader.block
    dbu = block.getDefUnits()
    inst = {i.getName().replace("\\", ""): i for i in block.getInsts()}
    rows = sorted((r.getBBox().yMin(), r.getBBox().xMin(), r.getBBox().xMax(), r.getOrient(), r.getSite().getWidth()) for r in block.getRows())

    def output(i):
        return next(t for t in i.getITerms() if t.isOutputSignal()).getNet()

    def put(i, x, y, orient):
        i.setOrient(orient)
        i.setLocation(x, y)
        i.setPlacementStatus("FIRM")

    for prefix, x0, y0 in lines:
        cells = [inst[f"{prefix}.u_a.u_inv"]]        # what drives the line, then its taps
        while f"{prefix}.g_t[{len(cells) - 1}].d.u_dly" in inst:
            cells.append(inst[f"{prefix}.g_t[{len(cells) - 1}].d.u_dly"])
        pairs = []
        for c in cells:
            flops = [t.getInst() for t in output(c).getITerms() if t.getMTerm().getName() == "D"]
            assert len(flops) == 1, f"{c.getName()}: {len(flops)} samplers"
            pairs.append((c, flops[0]))
        flop, tap = pairs[1][1].getMaster().getWidth(), cells[1].getMaster().getWidth()
        free = [r for r in rows if r[0] >= y0 * dbu and r[1] <= x0 * dbu and r[2] >= x0 * dbu + 2 * (flop + tap)]
        for n in range(0, len(pairs), 2):
            y, left, _, orient, site = free[n // 2]
            x = left + (round(x0 * dbu) - left) // site * site
            slots = [(x, x + flop + site, FLIP[orient]), (x + flop + site + 2 * tap, x + flop + site + tap, orient)]
            row = pairs[n:n + 2]
            back = n // 2 % 2                          # every other row runs from right to left
            for (c, f), (fx, cx, fo) in zip(row, slots[::-1] if back else slots):
                put(c, cx, y, FLIP[orient] if back else orient)
                put(f, fx, y, fo)                      # its D pin faces the tap
        bottom, top = free[0][0], free[(len(pairs) - 1) // 2][0]
        print(f"[INFO] {prefix}: {len(cells) - 1} taps and {len(pairs)} samplers in x {x / dbu:.2f} to {(x + 2 * (flop + tap) + site) / dbu:.2f}, "
              f"rows at y {bottom / dbu:.2f} to {top / dbu:.2f}")


if __name__ == "__main__":
    place()
