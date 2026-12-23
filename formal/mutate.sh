#!/bin/sh
# Mutation check of the proofs: plant a known bug in a copy of the RTL and
# require the proof to FAIL.  A proof that still passed would be vacuous.
# Needs SymbiYosys and boolector, like run.sh.
set -u
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
bad=0
mutate() {    # name  sby-file  rtl-file  python-replacement
    rm -rf "$work"/*; mkdir -p "$work/src" "$work/formal"
    cp "$here"/../src/*.v "$work/src/"; cp "$here"/*.sby "$here"/*.vh "$work/formal/"
    python3 - "$work/src/$3" "$4" <<'P'
import sys
p, spec = sys.argv[1], sys.argv[2]
old, new = spec.split("|||")
s = open(p).read()
assert s.count(old) == 1, f"mutation does not apply: {old!r}"
open(p, "w").write(s.replace(old, new))
P
    if (cd "$work/formal" && sby -f "$2" prove >/dev/null 2>&1); then
        echo "NOT CAUGHT  $1"; bad=1
    else
        echo "caught      $1"
    fi
}
mutate "stopped engine keeps driving" engine.sby vn_engine.v "        o_oe  <= 4'd0;
        o_lvl <= 4'hf;|||        o_lvl <= 4'hf;"
mutate "fires a cycle early" engine.sby vn_engine.v "wire        due_now = ~dn[17];|||wire        due_now = ~dn[17] | (&dn);"
mutate "late action not flagged" engine.sby vn_engine.v "if (late && !c_track) st_late <= 1'b1;|||if (late && !c_track && c[0]) st_late <= 1'b1;"
mutate "programs fetch past 256 words" engine.sby vn_engine.v "mem_addr = {1'b0, npc};|||mem_addr = {c[0], npc};"
mutate "early fetch skipped one cycle too soon" engine.sby vn_engine.v "(delta_f[7:6] == 2'b11)|||delta_f[7]"
mutate "starved instruction keeps the memory port" engine.sby vn_engine.v "(~far_q & ~starved)|||~far_q"
mutate "select moves without a launch" outline.sby vn_lines.v "        tap    <= prod[13:8];
      end|||        tap    <= prod[13:8];
      end else if (frac[0]) tap <= prod[13:8];"
exit $bad
