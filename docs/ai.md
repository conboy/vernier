# Use of AI

Almost everything here was made by an AI agent: Claude (Anthropic), working in a terminal with Claude Code. It
wrote the Verilog, the firmware, the assembler, the models, the tests, the proofs, the additions to the layout
flow and these documents. It also ran the tools itself, from the solver to the FPGA board on the desk, and
read what they said. A second model was asked for criticism at a few points where a decision was due.

conboy chose this competition and set the goal, provided the FPGA board and asked for the tests on it, picked the
idea of teaching the chip protocols it had never seen, and decides what is published and submitted. The ideas to
choose from, the design, the code, the tests and the documents are the agent's work.

## What stands between the agent's mistakes and the result

An agent that writes a design and also its tests can make the same mistake in both, and it writes convincing
prose about results that are wrong. So most of the effort went into judges that the agent could not influence,
or that would catch it:

| Guard | What it caught |
|---|---|
| **A judge from outside.** sigrok's decoders were written by other people, from specifications and real captures | firmware that was wrong, and scripts that expected the wrong thing |
| **A freeze.** Verilog, manual, assembler and bitstream were fixed in one commit before the first held-out protocol was begun. Every run compares the hashes | nothing had to be changed; without the hashes that would be a claim |
| **Protocols drawn at random**, the last three with the hash of the freeze as seed. The generator and its judge were written in a separate session | six of the twelve programs were wrong at first |
| **A proof against an executable instruction set** | a bug in the design and one in the model, which the random programs had missed |
| **Planted faults** | three holes in the agent's own proofs |
| **Hardware** | a deadlock that the simulation could have shown, but the test did not look there; a limit measured at a single phase of the clock; a host that is not as fast as the simulated one |
| **Other random data, and a host that pauses**, for tests that had passed | a race in one program; a stuff bit that USB wants in one packet of 128 and that was missing; six errors in scripts |
| **A chip from another company** on the same board | nothing: it answered as its data sheet says, and the agent could not have arranged that |
| **A clean machine** | five protocols and two tests that passed only with the versions of the simulators that the agent used |

[verification.md](verification.md#bugs-and-what-found-them) lists every bug with the check that found it. They
are the best evidence that the checks work.

## Things it got wrong

* The first version of the status register had its flags in the wrong bits. For a while, every "no deadline was
  missed" in the tests was checked against a bit that was always 0.
* It gave the UART receiver a limit of 15 clocks per bit, measured on the FPGA. The test had seen a single phase of
  the start edge. The limit is 16.
* It wrote five wrong or missing statements into the manual, and did not find them by reading. Writing firmware
  against the manual did, and in one case only running that firmware with other data.
* It believed the capacitance that the technology file gives for wires, until sign-off disagreed by 2.8 ns.

## How long it took

The commits have the dates. The first revision, with layout, took two days (14 and 15 December 2026). The FPGA
port, the second revision with its proofs and the final layout, and the held-out test took from the 23rd to
the 25th. Of these, the firmware for the 45 held-out protocols took 90 minutes from the freeze to the last one
passing in simulation.

That last number says something about the instruction set, but not everything: the agent that wrote the firmware
had also designed the chip.

## How to check it

Do not take our word for a number. Each one comes from a log or a measurement in [`results/`](../results) or
[`proto/results/`](../proto/results), and the README and each document give the command that makes it again.
The CI repeats the simulations, the proofs and a sample of the planted faults with every push, and puts the
records from the FPGA before sigrok again.
