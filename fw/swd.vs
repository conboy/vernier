; SWD host. Per transfer queue the request byte, and for a write also the data
; word and its parity bit. Pushes the acknowledge (1 = OK, 2 = WAIT, 4 = FAULT)
; in bits 7:5, and after an OK read also data and parity (bit 31).
; Request bit 8 set: send the next word's 32 bits as they are (line reset, JTAG-to-SWD).
.def HALF = 6                ; 5 MHz SWCLK at 60 MHz
.pin o0 = uio4               ; SWDIO
.pin o1 = uio5               ; SWCLK
.pin i0 = uio4
    ctl w32 lsb
    ldi p0, HALF
    at now o1=0
    at +2 oe0=1 oe1=1
next:
    pull block sync
    mov x, osr
    and x, 256
    jmp !xz raw
    mov y, osr
    and y, 4                 ; RnW
    ldi c, 7
    sync +4
req:
    at +p0 o1=0 out
    at +p0 o1=1 loop req
    at +p0 o1=0
    at +2 oe0=0              ; turnaround
    at +p0-2 o1=1
    ctl w8 lsb
    ldi isr, 0
    ldi c, 2
    at +p0+4 o1=0            ; the clock may rest high while the engine gets ready
    jmp ackhi
ack:
    at +p0 o1=0
ackhi:
    at +p0 o1=1 in loop ack
    push isr
    jne 0x20/0xe0 fail
    ctl w32 lsb
    jmp yz write
    ldi c, 31
    at +p0+6 o1=0
    jmp readhi
read:
    at +p0 o1=0
readhi:
    at +p0 o1=1 in loop read
    push isr
    at +p0 o1=0
    at +p0 o1=1 in           ; parity
    push isr
fail:
    ctl w32 lsb
    at +p0+2 o1=0              ; turnaround back to the host
    at +p0 o1=1
    at +p0 o1=0 o0=0
    at +2 oe0=1
idle:                        ; eight idle clocks complete a write
    ldi c, 7
idle2:
    at +p0 o1=1
    at +p0 o1=0 loop idle2
    jmp next
write:
    at +p0+4 o1=0
    at +p0 o1=1
    pull block sync
    at +2 o1=0
    at +2 out                ; first data bit, then drive
    at +2 oe0=1
    at +p0-2 o1=1
    ldi c, 30
wbit:
    at +p0 o1=0 out
    at +p0 o1=1 loop wbit
    pull block sync
    at +p0 o1=0 out          ; parity
    at +p0 o1=1
    at +p0 o1=0 o0=0
    jmp idle
raw:
    pull block sync
    ldi c, 31
    sync +4
rbit:
    at +p0 o1=0 out
    at +p0 o1=1 loop rbit
    at +p0 o1=0
    jmp next
