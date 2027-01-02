@ trim_guard.inc - USB In 1/2 Trim (I/O setting 0x99) never keeps a code word. The I/O store's init copies the app's current usbInGain0_1
@ into the setting's record, and the app's current value is the last one sent on it [verified on unit, 2027-01-02]: after a feature's
@ code word the setting would hold 9985.0 for -15 dB. For a feature whose code word has to stay the last value sent (usb_monitor.s, and
@ phones_block.s in a build without it); one that can sends the trim alone after its word instead (di_blend.s, dist_xover.s).
@ The feature chains trim_guard_save before the init and trim_guard after it (tools/features/usb_monitor.py guard_trim). The including
@ file has IO_STORE, STORE_LOCK, MUTEX_LOCK and MUTEX_UNLOCK (usb_monitor.py guard_inc), TRIM_ID, and trim_saved, 8 bytes of data.
.equ FLOAT, 3                       @ a setting's type: a float
.equ CODE_MIN, 500                  @ above it USB Input Trim carries a code word, as the DSP's control wrappers read it
.equ TRIM_RECORD, IO_STORE + 0x2c * (TRIM_ID - 0x96)

.thumb_func
trim_guard_save:                    @ before the I/O store's init 0x28e20368: USB In 1/2 Trim's {type, value}, for trim_guard
    push {r4, lr}
    ldr r0, =STORE_LOCK
    ldr r3, =MUTEX_LOCK
    blx r3
    ldr r0, =TRIM_RECORD
    ldr r2, [r0, #4]
    ldr r3, [r0, #8]
    adr r1, trim_saved
    stm r1, {r2, r3}
    ldr r0, =STORE_LOCK
    ldr r3, =MUTEX_UNLOCK
    blx r3
    pop {r4, pc}

.thumb_func
trim_guard:                         @ after the I/O store's init 0x28e20368: USB In 1/2 Trim never keeps a code word from it
    push {r4, lr}
    ldr r0, =STORE_LOCK
    ldr r3, =MUTEX_LOCK
    blx r3
    ldr r0, =TRIM_RECORD
    ldrb r1, [r0, #4]
    cmp r1, #FLOAT
    bne 2f
    vldr s0, [r0, #8]
    movw r1, #CODE_MIN
    vmov s1, r1
    vcvt.f32.s32 s1, s1
    vcmp.f32 s0, s1
    vmrs APSR_nzcv, fpscr
    ble 2f                          @ a trim (or a NaN)
    adr r1, trim_saved           @ a code word the init copied from the app's usbInGain0_1
    ldm r1, {r2, r3}
    uxtb r1, r2
    cmp r1, #FLOAT
    bne 3f
    vmov s0, r3
    vcmp.f32 s0, s1
    vmrs APSR_nzcv, fpscr
    it gt
    movgt r3, #0                    @ a code word before the init too: 0 dB
3:  str r2, [r0, #4]
    str r3, [r0, #8]
2:  ldr r0, =STORE_LOCK
    ldr r3, =MUTEX_UNLOCK
    blx r3
    pop {r4, pc}
