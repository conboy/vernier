; SDA 2506 EEPROM (128 bytes, from the first digital television sets), controller, 50 kHz.
; Queue data | address << 8 | program << 15 | erase << 16. A read pushes the byte, the others 0 when they are through.
.def HALF = 600
.def PROGRAM = 20                    ; programming time in half clocks (the real one: milliseconds)
.pin o0 = uio1                       ; D
.pin i0 = uio1
.pin o1 = uio0                       ; CLK
.pin o2 = uio2                       ; CE: high for a command, low while it is carried out
    ldi p0, HALF
    ctl w32 lsb
    at now o1=0 o2=1
    at +2 oe0=1 oe1=1 oe2=1
next:
    pull block sync
    ldi isr, 0
    ldi c, 14
    at +10
bit:                                 ; data, address
    at +p0 o1=0 out
    at +p0 o1=1 loop bit
    jmp !ob read
    at +p0 o1=0 out
    at +p0 o1=1
    at +p0 o1=0 out                  ; D says what to do when CE falls: 1 erase, 0 write
    at +p0 o2=0
    ldi c, PROGRAM
busy:
    at +p0 loop busy
done:
    push isr
    at +p0 o2=1
    jmp next
read:
    at +p0 o1=0 out
    at +p0 o1=1
    at +p0 o1=0
    at +2 oe0=0
    ctl w8 lsb
    ldi c, 7
    at +p0 o2=0
    at +p0
data:                                ; D changes after falling edges
    at +p0/2 o1=1
    at +p0 o1=0
    at +p0/2 in loop data
    at +p0 o2=1
    ctl w32 lsb
    at +p0 oe0=1
    push isr
    jmp next
