; An MCS-48 (8048, 6 MHz crystal) fetching code from an external ROM, both ends of the bus: address, ALE and /PSEN as the
; processor drives them, the bytes as the ROM does. This program runs on both engines, each with half of the data bus.
; Both hold the same code (from byte address 1024 on). Queue the first address and the number of bytes in engine 0.
.def FIRST = 1                       ; 1 in engine 0
.if FIRST
.pin o0 = uio0                       ; D0-3
.pin b1 = uio1
.pin b2 = uio2
.pin b3 = uio3
.pin o1 = uo0                        ; ALE
.pin o2 = uo1                        ; /PSEN
.pin o3 = uo2                        ; A8
.else
.pin o0 = uio4                       ; D4-7
.pin b1 = uio5
.pin b2 = uio6
.pin b3 = uio7
.pin o1 = uo3                        ; A9
.pin o2 = uo4                        ; A10
.pin o3 = uo5                        ; A11
.endif
    ctl w32 lsb x4
    at now o1=0
    at +2 oe1=1 oe2=1 oe3=1
next:
    flag -f0
    pull block
.if FIRST
    push osr peer
.endif
    mov y, osr
    or y, -256                       ; y = low byte - 256: becomes 0 at the end of the page
    ldi c, 7
page:
    shr osr
    at now loop page
    mov isr, osr                     ; page number
    pull block
.if FIRST
    push osr peer
.endif
    mov c, osr
    sub c, 1
    ldi x, 1024
.if FIRST
    sync
    at +60                           ; the other one is waiting by now
    flag +f0
.endif
    wait f0 high stamp
    at +20
byte:                                ; /PSEN has just risen
    at +6 oe0=0
    mov osr, y
.if FIRST
    jeq 1/1 hi8
    at +18 o3=0
    jmp out
hi8:
    at +18 o3=1
out:
    at +20 out                       ; address, prepared while the outputs are off
.else
    shr osr
    shr osr
    shr osr
    shr osr
    jeq 2/2 hi9
    at +18 o1=0
    jmp a10
hi9:
    at +18 o1=1
a10:
    jeq 4/4 hi10
    at +6 o2=0
    jmp a11
hi10:
    at +6 o2=1
a11:
    jeq 8/8 hi11
    at +6 o3=0
    jmp out
hi11:
    at +6 o3=1
out:
    at +8 out
.endif
    at +2 oe0=1                      ; 46
    add y, 1
    jmp !yz same
    sub y, 256
    add isr, 1
same:
.if FIRST
    at +14 o1=1                      ; 60: ALE
    at +24 o1=0
    at +6 oe0=0                      ; 90: the processor lets go
    ld inc
    at +10 o2=0                      ; 100: /PSEN
    at +20 out
.else
    at +44 oe0=0
    ld inc
    shr osr
    shr osr
    shr osr
    shr osr
    at +30 out
.endif
    at +2 oe0=1                      ; 122: the ROM answers
.if FIRST
    at +28 o2=1 loop byte            ; 150: the processor reads
.else
    at +28 loop byte
.endif
    at +6 oe0=0
    jmp next
