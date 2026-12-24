; Z80 bus cycles at 1.774 MHz (a TRS-80): opcode fetch with refresh, memory and I/O reads and writes. What the memory and
; the I/O devices would answer comes from this chip as well. The program runs on both engines, each with half of the bus.
; Both hold the same list (from byte address 1024 on), two bytes per bus cycle: its kind (0 fetch, 1 memory read, 2 memory
; write, 3 I/O read, 4 I/O write) and the data. Queue the number of bus cycles in engine 0.
.def FIRST = 1                       ; 1 in engine 0
.def CLOCK = 60e6/1.774e6
.if FIRST
.pin o0 = uio0                       ; D0-3
.pin b1 = uio1
.pin b2 = uio2
.pin b3 = uio3
.pin o1 = uo0                        ; /M1
.pin o2 = uo1                        ; /RD
.pin o3 = uo2                        ; /WR
.else
.pin o0 = uio4                       ; D4-7
.pin b1 = uio5
.pin b2 = uio6
.pin b3 = uio7
.pin o1 = uo3                        ; /MREQ
.pin o2 = uo4                        ; /IORQ
.pin o3 = uo5                        ; /RFSH
.endif
    ldi p0, CLOCK
    ldi p1, CLOCK/2
    ctl w32 lsb x4
    at now
    at +2 oe1=1 oe2=1 oe3=1
next:
    flag -f0
    pull block
.if FIRST
    push osr peer
.endif
    shl osr
    mov x, osr
    add x, 1024
    ldi isr, 255
    st                               ; marks the end of the list
    ldi x, 1024
.if FIRST
    sync
    at +60                           ; the other one is waiting by now
    flag +f0
.endif
    wait f0 high stamp
    at +20
cycle:                               ; T is half a clock before the next bus cycle, plus 4
    ld inc
    mov isr, osr
    ld inc
.if FIRST
    at +p1-4 out                     ; 0: data levels; the outputs are off
    at +2
.else
    at +p1-4 o3=1 out
    at +2 out                        ; the upper half
.endif
    jeq 0/255 fetch
    jeq 1/255 memrd
    jeq 2/255 memwr
    jeq 3/255 iord
    jeq 4/255 iowr
    jmp next
.if FIRST
fetch:
    at +4 o1=0
    at +p1-4 o2=0                    ; T1 1/2
    at +p1 oe0=1                     ; T2: the memory answers
    at +p0 o2=1                      ; T3
    at +2 o1=1
    at +2 oe0=0
    at +p0-4                         ; T4
    at +p1+2
    jmp cycle
memrd:
    at +p1 o2=0                      ; T1 1/2
    at +p1 oe0=1                     ; T2
    at +p0
    at +p1 o2=1                      ; T3 1/2
    at +2 oe0=0
    jmp cycle
memwr:
    at +p1 oe0=1                     ; T1 1/2
    at +p0 o3=0                      ; T2 1/2
    at +p0 o3=1                      ; T3 1/2
    at +2 oe0=0
    jmp cycle
iowr:
    at +p1 oe0=1                     ; T1 1/2
    at +p1 o3=0                      ; T2
    at +p0
    at +p0
    at +p1 o3=1                      ; T3 1/2, one wait state before it
    at +2 oe0=0
    jmp cycle
.else
fetch:
    at +p1 o1=0
    at +p1 oe0=1
    at +p0 o1=1 o3=0                 ; T3: refresh
    at +4 oe0=0
    at +p1-4 o1=0
    at +p0 o1=1
    at +2
    jmp cycle
memrd:
    at +p1 o1=0
    at +p1 oe0=1
    at +p0
    at +p1 o1=1
    at +2 oe0=0
    jmp cycle
memwr:
    at +p1-2 oe0=1
    at +2 o1=0
    at +p0
    at +p0 o1=1
    at +2 oe0=0
    jmp cycle
iowr:
    at +p1 oe0=1
    at +p1 o2=0
    at +p0
    at +p0
    at +p1 o2=1
    at +2 oe0=0
    jmp cycle
.endif
iord:                                ; o2 is /RD here and /IORQ there
    at +p0 o2=0                      ; T2
    at +p1 oe0=1
    at +p0
    at +p0 o2=1                      ; T3 1/2
    at +2 oe0=0
    jmp cycle
