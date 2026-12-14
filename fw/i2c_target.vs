; I2C target that behaves like a 256-byte EEPROM at address ADDR (24C02 style):
; write = pointer byte then data, read = data from the pointer on.
; The contents are the engine's data memory, words 256-319, which the host can
; read and change while the bus is running.
.def ADDR = 0x50
.pin o0 = uio4 od            ; SDA
.pin i0 = uio4
.pin i1 = uio5               ; SCL
    ctl w8 msb
    at now oe0=1
idle:
    wait i0 fall             ; SDA falls ...
    jmp !i1 idle             ; ... while SCL is high: start
started:
    call get
    jne {ADDR * 2}/0xfe idle
    mov y, isr
    and y, 1
    call ack
    jmp !yz read
    call get                 ; pointer
    mov x, isr
    add x, 1024
    call ack
write:
    call get
    st inc
    call wrap
    call ack
    jmp write

read:
    ld inc
    call wrap
    sync +2
    at +2 out
    ldi c, 6
put:
    wait i1 high
    wait i1 low stamp
    at +12 out loop put
    wait i1 high
    wait i1 low stamp
    at +12 o0=1              ; release for the controller's ack
    wait i1 high stamp
    at +8 in
    wait i1 low
    jmp last idle            ; nack: the controller is done
    jmp read

get:                         ; eight bits into ISR, or leave on start / stop
    ldi isr, 0
    ldi c, 7
getbit:
    either i1 low / i0 edge -> cond
    wait i1 high stamp
    at +4 in loop getbit
    ret
cond:
    jmp i0 idle              ; SDA rose: stop
    jmp started              ; SDA fell: repeated start

ack:
    wait i1 low stamp
    at +12 o0=0
    wait i1 high
    wait i1 low stamp
    at +12 o0=1
    ret
wrap:                        ; keep X inside the 256-byte page
    and x, 255
    add x, 1024
    ret
