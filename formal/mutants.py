#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""How much would the proofs notice?  mutants.py [--module engine] [--sample N] [--seed S] [-j J]

Makes one small change at a time to the RTL source (swaps an operator, moves a bit index,
negates or drops a condition, deletes an assignment), and asks the proofs about each.  A
change that no proof objects to is either harmless or shows something nobody checks: the
script lists those.  Needs yosys, yosys-smtbmc and boolector (oss-cad-suite has them)."""
import argparse
import concurrent.futures as cf
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "../src")
#        file, top, [(define, extra files, induction?, depth)]
CHECKS = {
    "engine": ("vn_engine.v", "vn_engine", [("VN_ISA", ["isa_props.vh", "isa_step.v"], False, 3), ("VN_PROPS", ["engine_props.vh"], True, 8)]),
    "fifo": ("vn_fifo.v", "vn_fifo", [("VN_PROPS", ["fifo_props.vh"], True, 8)]),
    "outline": ("vn_lines.v", "vn_outline", [("VN_PROPS", ["outline_props.vh"], True, 8)]),
}


def code_spans(s, top):
    """The source of module `top` without comments, as (start, end) pairs."""
    a = re.search(rf"^module {top}\b", s, re.M).start()
    a = s.index(");", a) + 2                                # past the port list
    b = s.index("`ifdef VN_PROPS", a)
    pos, out = a, []
    for m in re.finditer(r"//[^\n]*|/\*.*?\*/|\(\*.*?\*\)", s[a:b], re.S):
        out.append((pos, a + m.start()))
        pos = a + m.end()
    return out + [(pos, b)]


def closing(s, i):
    n = 0
    for j in range(i, len(s)):
        n += (s[j] == "(") - (s[j] == ")")
        if n == 0:
            return j


def mutants(s, top):
    """(position, end, replacement, what)"""
    out = []
    swap = {"&&": "||", "||": "&&", "&": "|", "|": "&", "==": "!=", "!=": "==", "+": "-", "-": "+", "^": "~^", "<<": ">>", ">>": "<<", "~": "", "!": ""}
    for a, b in code_spans(s, top):
        t = s[a:b]
        for m in re.finditer(r"&&|\|\||==|!=|<<|>>|[&|+^~!-]", t):
            op, i = m[0], a + m.start()
            line = s[s.rfind("\n", 0, i) + 1:s.index("\n", i)]
            if re.match(r"\s*(localparam|integer|genvar|input|output)", line) or "+:" in s[i:i + 2]:
                continue
            out.append((i, i + len(op), swap[op], f"{op} -> {swap[op] or 'nothing'}"))
        for m in re.finditer(r"(?<=[ (])<(?= )", t):
            out.append((a + m.start(), a + m.end(), "<=", "< -> <="))
        for m in re.finditer(r"(\d+)'d(\d+)", t):               # a constant is off by one bit
            w, v = int(m[1]), int(m[2])
            out.append((a + m.start(), a + m.end(), f"{w}'d{v ^ 1}", f"{m[0]} -> {w}'d{v ^ 1}"))
        for m in re.finditer(r"(?<=[a-z0-9_])\[(\d+)\]", t):    # the neighbouring bit
            k = int(m[1])
            line = s[s.rfind("\n", 0, a + m.start()) + 1:a + m.start()]
            if re.match(r"\s*(wire|reg)\s*\S*$", line):
                continue
            out.append((a + m.start(), a + m.end(), f"[{k - 1 if k else 1}]", f"[{k}] -> [{k - 1 if k else 1}]"))
        for m in re.finditer(r"\bif \(", t):
            i = a + m.end() - 1
            j = closing(s, i) + 1
            c = s[i:j]
            if "rst_n" in c or re.search(r"\bn == 0", c):
                continue
            out += [(i, j, f"(!{c})", "condition negated"), (i, j, "(1'b1)", "condition dropped")]
        for m in re.finditer(r"(?<=[ ;])([a-z_]\w*(?:\[[^\]]*\])?) <= ([^;]*);", t):
            line = s[s.rfind("\n", 0, a + m.start()) + 1:a + m.start()]
            if "for (" in line and line.count("(") > line.count(")"):
                continue
            out.append((a + m.start(), a + m.end(), ";", f"no {m[1]} <= ..."))
    # a reset value is not looked at: every proof starts from a free state or from reset itself
    k = s.index("if (!rst_n)")
    keep = []
    for x in out:
        ln = s[s.rfind("\n", 0, x[0]) + 1:s.index("\n", x[0])]
        keep += [x] if "rst_n" not in ln and not in_reset(s, x[0]) else []
    return sorted(set(keep))


def in_reset(s, i):
    a = s.rfind("if (!rst_n) begin", 0, i)
    return a >= 0 and s.find("end else begin", a) > i


def run(cmd, cwd, limit):
    try:
        return subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=limit)
    except subprocess.TimeoutExpired:
        return None


def judge(module, text, limit=600):
    """'caught by ...', 'invalid', 'timeout' or 'NOT CAUGHT'"""
    file, top, checks = CHECKS[module]
    d = tempfile.mkdtemp(prefix="mut")
    try:
        open(f"{d}/{file}", "w").write(text)
        for define, extra, induction, depth in checks:
            for f in extra:
                shutil.copy(os.path.join(HERE, f), d)
            more = " ".join(f for f in extra if f.endswith(".v"))
            script = (f"read_verilog -formal -DFORMAL -D{define} {file} {more}; prep -top {top} -flatten; async2sync; "
                      f"formalff -clk2ff -ff2anyinit; chformal -lower; dffunmap; opt_clean; write_smt2 -wires d.smt2")
            r = run(["yosys", "-q", "-p", script], d, limit)
            if r is None or r.returncode:
                return "invalid"
            for args in ([["-t", str(depth)]] + ([["-i", "-t", str(depth)]] if induction else [])):
                r = run(["yosys-smtbmc", "-s", "boolector", "--presat", "--noprogress", *args, "d.smt2"], d, limit)
                if r is None:
                    return "timeout"
                if r.returncode:
                    m = re.search(r"Assert failed in \S+: (\S+)", r.stdout)
                    if not m and "unsat" in r.stdout.lower() and "assum" in r.stdout.lower():
                        return "caught by an assumption"
                    return f"caught by {m[1] if m else '?'}"
        return "NOT CAUGHT"
    finally:
        shutil.rmtree(d)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--module", default="engine", choices=CHECKS)
    ap.add_argument("--sample", type=int, default=0, help="this many, chosen at random; 0: all")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--only", help="regular expression on the source line")
    ap.add_argument("-j", type=int, default=os.cpu_count())
    a = ap.parse_args()
    file, top, _ = CHECKS[a.module]
    s = open(os.path.join(SRC, file)).read()
    if a.module == "engine":
        open(os.path.join(HERE, "isa_step.v"), "w").write(run([sys.executable, os.path.join(HERE, "isa2v.py")], HERE, 60).stdout)
    todo = mutants(s, top)
    line = lambda i: s.count("\n", 0, i) + 1
    text = lambda i: s[s.rfind("\n", 0, i) + 1:s.index("\n", i)].strip()
    if a.only:
        todo = [m for m in todo if re.search(a.only, text(m[0]))]
    total = len(todo)
    if a.sample:
        todo = sorted(random.Random(a.seed).sample(todo, min(a.sample, total)))
    r = judge(a.module, s)
    assert r == "NOT CAUGHT", f"the unchanged source fails: {r}"
    n = {}
    with cf.ThreadPoolExecutor(a.j) as ex:
        res = ex.map(lambda m: judge(a.module, s[:m[0]] + m[2] + s[m[1]:]), todo)
        for m, r in zip(todo, res):
            k = "caught" if r.startswith("caught") else r
            n[k] = n.get(k, 0) + 1
            print(f"{file}:{line(m[0])}:{m[0] - s.rfind(chr(10), 0, m[0])}: {m[3]}: {r}" + (f"    {text(m[0])}" if k != "caught" else ""), flush=True)
    ok = len(todo) - n.get("invalid", 0)
    print(f"{a.module}: {len(todo)} of {total} changes tried, {ok} of them valid, {n.get('caught', 0)} caught ({100 * n.get('caught', 0) / max(ok, 1):.1f} %)")


if __name__ == "__main__":
    main()
