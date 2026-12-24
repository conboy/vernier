; Microwire, controller for 93C66 EEPROMs (256 words of 16 bits), 1 MHz.
; Queue op << 30 | address << 22 | data. op = 2 reads and pushes the word; 1 writes, 3 erases, and both push 1 when
; the chip is ready again; 0 is for the rest (write enable: address 0xC0, write disable: address 0).
.def HALF = 30
.pin o0 = uio2                       ; SI
.pin o1 = uio1                       ; SK
.pin o2 = uio0                       ; CS
.pin i0 = uio3                       ; SO
    ldi p0, HALF
    at now o0=0 o1=0 o2=0
    at +2 oe0=1 oe1=1 oe2=1
next:
    pull block
    mov isr, osr
    ctl w32 msb
    ldi c, 9
    sync
    at +p0 o0=1 o2=1                 ; selected, with the start bit
    at +p0 o1=1
head:                                ; operation, address
    at +p0 o1=0 out
    at +p0 o1=1 loop head
    mov osr, isr
    jmp ob readerase
    shl osr
    jmp ob write
    at +p0 o1=0 o0=0
    at +p0 o2=0
    at +p0
    jmp next
write:
    mov osr, isr
    ctl w16 msb
    ldi c, 15
data:
    at +p0 o1=0 out
    at +p0 o1=1 loop data
busy:
    at +p0 o1=0 o0=0
    at +p0 o2=0
    at +p0 o2=1
    at +p0
    wait i0 high                     ; SO: low while the chip programs
    ldi isr, 1
    jmp done
readerase:
    shl osr
    jmp ob busy
    ldi isr, 0
    ldi c, 15
    at +p0 o1=0 o0=0
read:
    at +p0 o1=1
    at +p0 o1=0 in loop read         ; SO changes after rising edges
done:
    push isr
    sync
    at +p0 o2=0
    at +p0
    jmp next
