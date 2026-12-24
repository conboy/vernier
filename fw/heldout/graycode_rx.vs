; Reads a four-track Gray encoder every 5 us and keeps count over full turns; the count goes to byte address 1024.
.pin i0 = uio0
.pin i1 = uio1
.pin i2 = uio2
.pin i3 = uio3
    ldi p0, 300
    ctl w8 msb x4
    ldi x, 1024
    ldi y, 0
    ldi c, 0
    sync
look:
    ldi isr, 0
    at +p0 in
    mov osr, isr                     ; b = g ^ g >> 1 ^ g >> 2 ^ g >> 3
    shr osr
    xor isr, osr
    mov osr, isr
    shr osr
    shr osr
    xor isr, osr
    mov osr, y                       ; the step from the last position, -8 to 7
    sub isr, osr
    and isr, 15
    jeq 0/8 up
    sub isr, 16
up:
    mov osr, isr
    add y, osr
    mov isr, y
    st word
    jmp look
