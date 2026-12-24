; IEEE-488 (GPIB, HP-IB): controller and talker, with the listener that the three-wire handshake needs. The program runs on
; both engines: engine 0 has DIO1-4, DAV, EOI and ATN, engine 1 has DIO5-8, REN and the listener's NRFD and NDAC.
; Both hold the message (from byte address 1024 on): first the commands, sent under ATN, then the data, whose last byte goes
; with EOI. Queue the number of commands and the number of data bytes in engine 0.
.def FIRST = 1                       ; 1 in engine 0
.def US = 60
.if FIRST
.pin o0 = uio0 od                    ; DIO1-4
.pin b1 = uio1
.pin b2 = uio2
.pin b3 = uio3
.pin o1 = uo0                        ; DAV
.pin o2 = uo1                        ; EOI
.pin o3 = uo2                        ; ATN
.pin i0 = ui3                        ; NRFD
.pin i1 = ui4                        ; NDAC
.else
.pin o0 = uio4 od                    ; DIO5-8
.pin b1 = uio5
.pin b2 = uio6
.pin b3 = uio7
.pin o1 = uo3                        ; NRFD
.pin o2 = uo4                        ; NDAC
.pin o3 = uo5                        ; REN
.pin i0 = ui0                        ; DAV
.endif
    ctl w32 lsb x4 inv               ; a 1 pulls the line down
    ldi osr, 0
.if FIRST
    ldi p0, 2*US
    at now out
.else
    at now out o1=0 o2=0 o3=0
.endif
    at +2 oe0=1 oe1=1 oe2=1 oe3=1
next:
    ldi osr, 0
    at now out
    ldi x, 1024
    pull block
.if FIRST
    push osr peer
.endif
    mov y, osr
    add y, x
    pull block
.if FIRST
    push osr peer
    mov isr, osr
    at now o3=0                      ; ATN
commands:
    call send
    jmp !xy commands
    at now o3=1
    add y, isr
    jmp xy next                      ; commands only
    sub y, 1
data:
    jmp xy last
    call send
    jmp data
last:
    at now o2=0                      ; EOI
    call send
    at now o2=1
    jmp next
send:
    ld inc
    wait i0 high                     ; NRFD: everybody is ready
    sync
    at +10 out
    at +p0 o1=0                      ; DAV
    wait i1 high                     ; NDAC: everybody has it
    sync
    at +10 o1=1
    ret
.else
    add y, osr
byte:
    ld inc
    shr osr
    shr osr
    shr osr
    shr osr
    sync
    at +10 out                       ; the upper half is there before anybody is ready
    at +10 o1=1
    wait i0 low stamp                ; DAV
    at +30 o1=0
    at +60 o2=1                      ; accepted
    wait i0 high stamp
    at +30 o2=0
    jmp !xy byte
    jmp next
.endif
