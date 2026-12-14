; Push a timestamp (1/64 clock cycles) for every edge on uio0.
.pin i0 = uio0
    ctl finein
loop:
    wait i0 edge stamp
    push t
    jmp loop
