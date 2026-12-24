#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""How much would the proofs notice?  mutants.py [--module engine] [--sample N] [--seed S] [-j J] [--log FILE]

Makes one small change at a time to the RTL source (swaps an operator, moves a bit index,
negates or drops a condition, deletes an assignment), and asks the proofs about each.  A
change that no proof objects to is either harmless or shows something nobody checks: the
script lists those.  harmless.txt holds the ones that were looked at, each with the reason why
it cannot matter, or that only a simulation can see it.  What a solver could not decide counts
as not caught, and the source must pass unchanged under the same limits.  Declarations, `for`
headers and resets stay as they are.
With --log, a run that was interrupted goes on where it stopped.
Needs yosys, yosys-smtbmc, boolector and yices (oss-cad-suite has them)."""
import argparse
import concurrent.futures as cf
import hashlib
import os
import random
import re
import resource
import shutil
import subprocess
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "../src")
MEMORY = 1500 << 20                         # bytes for each process
PROPS = "read_verilog -formal -DFORMAL -DVN_PROPS "
#   file, its modules (the first is the top), [(how to read it, other files, induction?, depth)]
CHECKS = {
    "engine": ("vn_engine.v", ["vn_engine"], [
        ("read_verilog -formal -DFORMAL -DVN_ISA vn_engine.v isa_step.v", ["isa_props.vh", "isa_step.v"], False, 3),
        (PROPS + "vn_engine.v", ["engine_props.vh"], True, 8)]),
    "fifo": ("vn_fifo.v", ["vn_fifo"], [(PROPS + "vn_fifo.v", ["fifo_props.vh"], True, 8)]),
    "outline": ("vn_lines.v", ["vn_outline", "vn_mux64"], [(PROPS + "vn_lines.v", ["outline_props.vh", "inline_props.vh"], True, 8)]),
    "inline": ("vn_lines.v", ["vn_inline"], [(PROPS + "vn_lines.v", ["inline_props.vh", "outline_props.vh"], True, 10)]),
    "spi": ("vn_spi.v", ["vn_spi"], [(PROPS + "vn_spi.v", ["spi_props.vh"], True, 8)]),
    "chip": ("project.v", ["tt_um_conboy_vernier"], [
        ("read_verilog -lib vn_engine.v vn_lines.v vn_spi.v; read_verilog -formal -DFORMAL vn_fifo.v vn_mem.v; " + PROPS + "project.v; "
         "hierarchy -top tt_um_conboy_vernier; cutpoint -blackbox",
         ["chip_props.vh", "../src/vn_engine.v", "../src/vn_lines.v", "../src/vn_spi.v", "../src/vn_fifo.v", "../src/vn_mem.v"], True, 6)]),
}


def code_spans(s, name):
    """The source of a module without comments, as (start, end) pairs."""
    a = re.search(rf"^module {name}\b", s, re.M).start()
    a = s.index(");", a) + 2                                # past the port list
    b = min(i for i in (s.find("`ifdef VN_PROPS", a), s.find("endmodule", a)) if i > 0)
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


def mutants(s, names):
    """(position, end, replacement, what)"""
    out = []
    swap = {"&&": "||", "||": "&&", "&": "|", "|": "&", "==": "!=", "!=": "==", "+": "-", "-": "+", "^": "~^", "<<": ">>", ">>": "<<", "~": "", "!": ""}
    for a, b in (span for name in names for span in code_spans(s, name)):
        t = s[a:b]
        for m in re.finditer(r"&&|\|\||==|!=|<<|>>|[&|+^~!-]", t):
            op, i = m[0], a + m.start()
            if s[i:i + 2] == "+:":
                continue
            out.append((i, i + len(op), swap[op], f"{op} -> {swap[op] or 'nothing'}"))
        for m in re.finditer(r"(?<=[ (])<(?= )", t):
            out.append((a + m.start(), a + m.end(), "<=", "< -> <="))
        for m in re.finditer(r"(\d+)'d(\d+)", t):               # a constant is off by one bit
            w, v = int(m[1]), int(m[2])
            out.append((a + m.start(), a + m.end(), f"{w}'d{v ^ 1}", f"{m[0]} -> {w}'d{v ^ 1}"))
        for m in re.finditer(r"(?<=[a-z0-9_])\[(\d+)\]", t):    # the neighbouring bit
            k = int(m[1])
            out.append((a + m.start(), a + m.end(), f"[{k - 1 if k else 1}]", f"[{k}] -> [{k - 1 if k else 1}]"))
        for m in re.finditer(r"\bif \(", t):
            i = a + m.end() - 1
            j = closing(s, i) + 1
            c = s[i:j]
            out += [(i, j, f"(!{c})", "condition negated"), (i, j, "(1'b1)", "condition dropped")]
        for m in re.finditer(r"(?<=[ ;])([a-z_]\w*(?:\[[^\]]*\])?) <= ([^;]*);", t):
            out.append((a + m.start(), a + m.end(), ";", f"no {m[1]} <= ..."))
    no = fixed(s)
    return sorted({x for x in out if not any(a <= x[0] < b for a, b in no)})


def fixed(s):
    """What stays as it is, as (start, end) pairs."""
    no = [m.span() for m in re.finditer(r"^\s*(localparam|integer|genvar|input|output|wire _unused)\b[^\n]*", s, re.M)]
    no += [m.span() for m in re.finditer(r"\b(wire|reg)\s+(signed\s+)?\[[^\]]*\]", s)]        # its width
    no += [m.span(1) for m in re.finditer(r"\b(?:wire|reg)\b[^;=]*?\w\s+(\[\d+:\d+\]);", s)]     # its depth
    no += [(m.start(), closing(s, m.end() - 1) + 1) for m in re.finditer(r"\bfor \(", s)]
    # Reset: every proof starts from a free state or from reset itself
    for m in re.finditer(r"if \(!rst_?n\) (begin\b)?", s):
        if not m[1]:
            no.append((m.start(), s.index(";", m.end())))
            continue
        depth = 0
        for w in re.finditer(r"\b(begin|case|end|endcase)\b", s[m.start(1):]):
            depth += 1 if w[1] in ("begin", "case") else -1
            if depth == 0:
                no.append((m.start(), m.start(1) + w.end()))
                break
    return no


def cap():
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))       # a stalled solver would take all there is


def run(cmd, cwd, limit):
    try:
        return subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=limit, preexec_fn=cap)
    except subprocess.TimeoutExpired:
        return None


def judge(module, text, limit=600):
    """'caught by ...', 'invalid: ...' (yosys rejects the source), 'undecided: ...' or 'NOT CAUGHT'"""
    file, (top, *_), checks = CHECKS[module]
    d = tempfile.mkdtemp(prefix="mut")
    try:
        open(f"{d}/{file}", "w").write(text)
        for read, extra, induction, depth in checks:
            for f in extra:
                shutil.copy(os.path.join(HERE, f), d)
            script = (f"{read}; prep -top {top} -flatten; async2sync; "
                      f"formalff -clk2ff -ff2anyinit; chformal -lower; dffunmap; opt_clean; write_smt2 -wires d.smt2")
            r = run(["yosys", "-q", "-p", script], d, limit)
            if r is None:
                return "undecided: yosys, time"
            if r.returncode:
                m = re.search(r"ERROR: (.*)", r.stdout)
                return f"invalid: {m[1][:100]}" if m else f"undecided: yosys, exit code {r.returncode}"
            for args in ([["-t", str(depth)]] + ([["-i", "-t", str(depth)]] if induction else [])):
                for solver, t in (("boolector", limit / 4), ("yices", limit)):      # what stalls one is easy for the other
                    r = run(["yosys-smtbmc", "-s", solver, "--presat", "--noprogress", *args, "d.smt2"], d, t)
                    if r is not None and "Status:" in r.stdout:            # neither out of time nor out of memory
                        break
                    r = None
                if r is None:
                    return "undecided: solvers, time or memory"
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
    ap.add_argument("--log", help="results so far; finished ones are not repeated")
    a = ap.parse_args()
    file, names, _ = CHECKS[a.module]
    s = open(os.path.join(SRC, file)).read()
    if a.module == "engine":
        open(os.path.join(HERE, "isa_step.v"), "w").write(run([sys.executable, os.path.join(HERE, "isa2v.py")], HERE, 60).stdout)
    todo = mutants(s, names)
    line = lambda i: s.count("\n", 0, i) + 1
    text = lambda i: s[s.rfind("\n", 0, i) + 1:s.index("\n", i)].strip()
    if a.only:
        todo = [m for m in todo if re.search(a.only, text(m[0]))]
    total = len(todo)
    if a.sample:
        todo = sorted(random.Random(a.seed).sample(todo, min(a.sample, total)))
    r = judge(a.module, s)
    assert r == "NOT CAUGHT", f"the unchanged source fails: {r}"
    # harmless.txt: column | change | source line | why
    known = {}
    for l in open(os.path.join(HERE, "harmless.txt")):
        if l.strip() and l[0] != "#":
            col, what, src, why = (x.strip() for x in l.split("|||"))
            known[int(col), what, src] = why
    digest = hashlib.sha256((s + "".join(open(os.path.join(HERE, f)).read() for _, e, _, _ in CHECKS[a.module][2] for f in e)).encode()).hexdigest()[:16]
    done = {}
    if a.log and os.path.exists(a.log):
        head, *rows = open(a.log).read().splitlines() or [""]
        assert head == digest, "the log belongs to another version of the source or of the proofs"
        done = dict(x.split("\t") for x in rows)
        done = {k: r for k, r in done.items() if r.startswith(("caught", "NOT", "invalid"))}
    elif a.log:
        open(a.log, "w").write(digest + "\n")
    lock = threading.Lock()

    def one(m):
        key = f"{line(m[0])}:{m[0] - s.rfind(chr(10), 0, m[0])}: {m[3]}"
        if key not in done:
            r = judge(a.module, s[:m[0]] + m[2] + s[m[1]:])
            if a.log:
                with lock, open(a.log, "a") as f:
                    f.write(f"{key}\t{r}\n")
            return key, r
        return key, done[key]
    n, unused = {}, set(known)
    with cf.ThreadPoolExecutor(a.j) as ex:
        for m, (key, r) in zip(todo, ex.map(one, todo)):
            col, src = m[0] - s.rfind("\n", 0, m[0]), text(m[0])
            unused.discard((col, m[3], src))
            why = known.get((col, m[3], src))
            assert not (why and r.startswith("caught")), f"{key} is in harmless.txt, but the proofs object to it"
            k = "caught" if r.startswith("caught") else "simulation" if why and why.startswith("simulation:") else "harmless" if why else r.split(":")[0]
            n[k] = n.get(k, 0) + 1
            print(f"{file}:{key}: {r}" + (f"    {src}" if k != "caught" else "") + (f"    {'' if k == 'simulation' else 'harmless: '}{why}" if why else ""), flush=True)
    if not a.sample and not a.only:
        for x in sorted(x for x in unused if x[2] in s):
            print("harmless.txt has an entry that matches nothing:", x)
    ok = len(todo) - n.get("invalid", 0) - n.get("harmless", 0)
    print(f"{a.module}: {len(todo)} of {total} changes tried; {n.get('invalid', 0)} are not valid Verilog, {n.get('harmless', 0)} cannot matter; "
          f"of the other {ok}, {n.get('caught', 0)} caught ({100 * n.get('caught', 0) / max(ok, 1):.1f} %), "
          f"{n.get('simulation', 0)} only visible in simulation, {n.get('NOT CAUGHT', 0)} not caught, {n.get('undecided', 0)} undecided")


if __name__ == "__main__":
    main()
