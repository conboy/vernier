; Raises f1 while no edge has been seen on uio2 for 2.5 bit times.
.def HALF = 3
.pin i0 = uio2
quiet:
    flag +f1
    sync
    wait i0 edge stamp
    wait i0 edge stamp else +{5 * HALF} quiet   ; a lone link pulse does not count
    wait i0 edge stamp else +{5 * HALF} quiet
    wait i0 edge stamp else +{5 * HALF} quiet
    flag -f1
busy:
    wait i0 edge stamp else +{5 * HALF} quiet
    jmp busy
