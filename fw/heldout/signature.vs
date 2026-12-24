; A circuit under test: shifts words from byte address 1024 on through its DATA pin, with the START, STOP and CLOCK
; signals that a signature analyser wants. Queue the number of words.
.def HALF = 60
.pin o0 = uio3                       ; DATA
.pin o1 = uio2                       ; CLOCK
.pin o2 = uio0                       ; START
.pin o3 = uio1                       ; STOP
    ldi p0, HALF
    at now o0=0 o1=0 o2=0 o3=0
    at +2 oe0=1 oe1=1 oe2=1 oe3=1
    ctl w32 lsb
next:
    pull block
    mov y, osr
    ldi x, 1024
    sync
    at +p0 o1=1
    at +p0 o1=0
word:
    ld word inc
    sub y, 1
    ldi c, 31
bit:
    at +p0 o1=1 o2=1 out
    at +p0 o1=0 loop bit
    jmp !yz word
    at +p0 o1=1 o3=1
    at +p0 o1=0
    at +p0 o1=1 o2=0 o3=0
    at +p0 o1=0
    jmp next
