# Use of AI

This project was designed and written with Claude (Anthropic), working as a coding agent in a
terminal: it wrote the RTL, firmware, assembler, host library, models, tests, proofs, flow
configuration and these documents. It ran the simulations, proofs and the hardening flow itself and
read their results. A second, stronger model was consulted as a reviewer at a few decision points
(scope, which claims the evidence supports).

What that means for trusting the results:

* Every number in the documents comes from a run in this repository. They are reproducible with the
  commands in `docs/verification.md`, and CI repeats them on every push.
* The protocol tests do not check the firmware against itself. Each protocol has an independent
  behavioural model in `test/models.py` (a UART, an EEPROM, a JTAG TAP, an SWD target, a CAN node, a
  USB host, an Ethernet receiver, ...). Several bugs were in the models, not the design, and were fixed
  against the specifications.
* The instruction-level model in `sw/vernier/model.py` was written from `docs/isa.md`, not from the
  RTL. Random programs run on both, and every pin action is compared (`test/test_random.py`).
* Formal proofs (`formal/`) cover the properties that simulation samples only sparsely: pins are
  released when an engine stops, the output line's select never moves while an edge is travelling,
  and the queues never lose or duplicate a word.
* Nothing has been run on an FPGA or on silicon. The sub-clock results come from simulations with
  modelled tap delays at three corners, plus static timing of the hardened layout.

Bugs found along the way are listed in `docs/verification.md`, with the check that caught each one.
