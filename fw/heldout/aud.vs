; AUD, the trace port of SuperH controllers, the chip's side: a clock that never stops (7.5 MHz), a sync line, four data
; lines. The other engine (aud_trace.vs) queues two words per branch: command digit | (digits - 1) << 4, then the address.
.pin o0 = uio0                       ; AUDATA0-3
.pin b1 = uio1
.pin b2 = uio2
.pin b3 = uio3
.pin o1 = uo0                        ; AUDCK
.pin o2 = uo1                        ; /AUDSYNC
    ldi p0, 4
    ctl w32 lsb x4
    ldi osr, 3                       ; idle is 0011
    at now out o1=0
    at +2 oe0=1 oe1=1 oe2=1
idle:
    at +p0 o1=1
    jmp !txe go
    at +p0 o1=0
    jmp idle
go:
    at +p0 o1=0
    pull
    at +p0 o1=1
    at +p0 o1=0 out                  ; command, sync is high
    mov c, osr
    at +p0 o1=1
    pull                             ; address
digit:
    at +p0 o1=0 o2=0 out             ; lowest digit first
    at +p0 o1=1 loop digit
    ldi osr, 3
    at +p0 o1=0 o2=1 out
    jmp idle
