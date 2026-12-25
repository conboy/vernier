# SPDX-License-Identifier: Apache-2.0
"""Waveforms of the pads as VCD files, and sigrok to read them back.

sigrok (sigrok.org) brings protocol decoders for about a hundred protocols, written by
other people from the specifications and from real captures.  A decoder that finds the
right data in what the chip did on its pads is a judge that knows nothing about Vernier.

VN_SIGROK is the command to use, "sigrok-cli" by default; {dir} in it stands for the
directory of the VCD file (for a container: docker run --rm -v {dir}:{dir} IMAGE sigrok-cli)."""
import os
import shlex
import shutil
import subprocess

PADS = [f"uio{i}" for i in range(8)] + [f"uo{i}" for i in range(6)] + ["ui0", "ui1"]


def write_vcd(path, events, names=PADS, unit="1 ns"):
    """events: [(time in units, levels as an integer, bit k = names[k])], times ascending."""
    ident = [chr(33 + i) for i in range(len(names))]
    with open(path, "w") as f:
        f.write(f"$timescale {unit} $end\n$scope module pads $end\n")
        f.writelines(f"$var wire 1 {c} {n} $end\n" for c, n in zip(ident, names))
        f.write("$upscope $end\n$enddefinitions $end\n")
        last = None
        for t, v in events:
            d = (1 << len(names)) - 1 if last is None else v ^ last
            if d:
                f.write(f"#{t}\n" + "".join(f"{v >> i & 1}{c}\n" for i, c in enumerate(ident) if d >> i & 1))
            last = v
        f.write(f"#{t}\n")


def command():
    return shlex.split(os.environ.get("VN_SIGROK", "sigrok-cli"))


def available():
    return shutil.which(command()[0]) is not None


def cli(*args, folder="/tmp", check=False):
    """Run sigrok-cli.  It has a Python of its own inside, which must not get the settings of ours: the Python of
    OSS CAD Suite, for one, sets PYTHONHOME, and with that every decoder fails."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    return subprocess.run([c.replace("{dir}", folder) for c in command()] + list(args), check=check, capture_output=True,
                          text=True, timeout=300, env=env)


def sigrok(path, *stack, show=None, samples=False, session=False):
    """Annotations from a stack of decoders: sigrok("a.vcd", "uart:rx=uio0:baudrate=9600", show="uart=rx-data").

    Returns a list of (annotation source, text), or (first sample, last sample, source, text) with `samples`.
    With `session` the file is first turned into one of sigrok's own, from which it knows the sample rate
    before it starts; a few decoders want that."""
    path = os.path.abspath(path)
    folder = os.path.dirname(path)
    args = ["-I", "vcd", "-i", path]
    if session:
        cli(*args, "-o", path + ".sr", folder=folder, check=True)
        args = ["-i", path + ".sr"]
    args += ["-P", ",".join(stack)]
    if show:
        args += ["-A", show]
    if samples:
        args.append("--protocol-decoder-samplenum")
    r = cli(*args, folder=folder)
    if r.returncode or "rror" in r.stderr:
        raise RuntimeError(f"{' '.join(r.args)}\n{r.stderr}")
    out = []
    for l in r.stdout.splitlines():
        if samples:
            span, _, l = l.partition(" ")
        src, _, text = l.partition(": ")
        out.append((*map(int, span.split("-")), src, text) if samples else (src, text))
    return out
