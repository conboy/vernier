; JTAG controller. Two words per command, 1 to 32 clocks:
;   1: {TMS[8], n-1[7:0]}     TMS holds one level for the whole command
;   2: TDI bits, LSB first
; Pushes the TDO bits, left-aligned (the last one is bit 31). TCK may pause
; between commands, so a walk through the TAP is a list of short commands.
.def HALF = 3                ; 10 MHz TCK at 60 MHz
.pin o0 = uio0               ; TDI
.pin o1 = uio1               ; TCK
.pin o2 = uio2               ; TMS
.pin i0 = uio3               ; TDO
    ctl w32 lsb
    ldi p0, HALF
    at now o1=0
    at +2 oe0=1 oe1=1 oe2=1
next:
    pull block
    mov c, osr
    and c, 255
    mov x, osr
    and x, 256
    ldi isr, 0
    pull block sync
    jmp xz low
    at +5 o2=1
    jmp bit
low:
    at +5 o2=0
bit:
    at +p0+2 out             ; first TDI bit; TDI and TMS change while TCK is low
more:
    at +p0 o1=1
    at +p0 o1=0 out in loop more  ; TDO as it was just before this edge
    push isr
    jmp next
