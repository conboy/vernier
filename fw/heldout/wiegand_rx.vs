; Wiegand, 26 bits, the panel's side: pushes the 26 bits of every card.
.pin i0 = uio0                       ; D0
.pin i1 = uio1                       ; D1
next:
    ldi isr, 0
    ldi c, 25
bit:
    either i0 fall / i1 fall -> one stamp
    shl isr
    at +20 loop bit
    jmp done
one:
    shl isr
    or isr, 1
    at +20 loop bit
done:
    push isr
    jmp next
