; 10BASE-T transmitter: Manchester on TD+/TD-, two instructions per 100 ns bit,
; with a link pulse every 16 ms while idle. The host puts the frame, preamble to
; FCS, into data memory (sw/vernier/eth.py) and queues
;   {byte address[23:8], words[7:0]}, then {bits - 1}
; The words travel from memory to the queue in cycles the loop leaves free.
.def HALF = 3                ; 50 ns at 60 MHz
.pin o0 = uio0               ; TD+
.pin o1 = uio1               ; TD-
    ldi p0, HALF
    ldi p1, 600              ; 10 us
    at now o0=0 o1=0
    at +2 oe0=1 oe1=1
idle:
    ctl w32 lsb
    sync
    ldi c, 1599
poll:
    jmp !txe frame
    at +p1 loop poll
    at +4 o0=1               ; link test pulse, 100 ns
    at +{2 * HALF} o0=0
    jmp idle
frame:
    pull
    mov y, osr
    and y, 255
    mov x, osr
    shr x
    shr x
    shr x
    shr x
    shr x
    shr x
    shr x
    shr x
    pull block
    mov c, osr
    ldi osr, 0
    ctl w32 lsb diff autopull feed
    sync +20
    pull block
    at +0
bit:
    at +p0 outn              ; first half: the complement
    at +p0 out loop bit      ; second half: the bit, so the middle edge carries it
    at +p0 o0=1 o1=0         ; start of idle: positive for 300 ns
    at +{6 * HALF} o0=0 o1=0
    at +60                   ; with the next 60: 2 us of the 9.6 us gap
    at +60
    jmp idle
