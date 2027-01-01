@ inst_names_usb.inc - the instruments' names over USB, for src/m4/inst_names.s (HX Stomp) and floor/floor_inst_level.s (Helix Floor):
@ HX Edit's editor service gets one more command, CMD. Its parameter is MessagePack {instrument 0..6: name}, the name's eight
@ characters as one number, the first its highest byte (HX Edit hands a command numbers only); 0 or blanks are the default name.
@ With any other instrument it only reads. The reply is all seven names either way, {0x66: seq, 0x67: 0, 0x68: str 56}, eight
@ characters each and 0s behind a shorter one, so a write shows what the unit took: a blank for each character the unit's own editor
@ lacks, as the HX Stomp's records can hold no other.
@ The file that includes it has nu_put (instrument, eight characters), which takes a name as the unit's own editor does, and
@ nu_get (instrument, out nine bytes), and defines INSTRUMENTS, REGISTER, NO_PARAMS and SEND.
.include "usb.inc"                  @ CMD: the feature's line in tools/usb_commands.py
.equ NU_CHARS, 8 * INSTRUMENTS
.equ NU_STR16, 0xda                 @ HX Edit's MessagePack has no str8 and no bin

nu_register:                        @ after the editor registers its commands at boot: CMD too
    push {r4, lr}
    sub sp, #16
    adr.w r0, nu_cmd
    orr r0, r0, #1
    ldr r1, =NO_PARAMS
    movs r2, #0
    str r0, [sp, #4]
    str r1, [sp, #8]
    str r2, [sp, #12]
    movs r0, #CMD
    add r1, sp, #4
    ldr r3, =REGISTER
    blx r3
    add sp, #16
    pop {r4, pc}

nu_cmd:                             @ r0 the stream, r1 the request {its bytes, their count, the parameter's offset, seq} -> r0
    push {r4-r8, lr}                @ the reply's result, or negative for the dispatcher's error reply
    sub sp, #16                     @ [sp] SEND's stack argument, [sp, #8] the name
    mov r7, r0
    mov r8, r1
    ldrd r4, r5, [r1]
    ldr r0, [r1, #8]
    add r5, r4                      @ r4 the next byte, r5 the end
    add r4, r0
    cmp r4, r5
    bhs nu_bad
    ldrb r0, [r4], #1
    cmp r0, #0x81
    bne nu_bad
    bl nu_number
    mov r6, r0
    cmp r1, #0
    it ne
    movne r6, #INSTRUMENTS
    bl nu_number
    cmp r6, #INSTRUMENTS
    bhs 1f
    rev r1, r1
    rev r0, r0
    strd r1, r0, [sp, #8]
    add r4, sp, #8
    adr.w r5, nu_set
    movs r2, #7
3:  ldrb r0, [r4, r2]
    subs r0, #' '
    cmp r0, #0x60
    bhs 4f
    lsrs r1, r0, #5
    ldr.w r1, [r5, r1, lsl #2]
    and r0, r0, #31
    lsrs r1, r0
    lsls r1, r1, #31
    bne 5f
4:  movs r0, #' '
    strb r0, [r4, r2]
5:  subs r2, #1
    bpl 3b
    mov r0, r6
    add r1, sp, #8
    bl nu_put
1:  movs r4, #0
    adr.w r5, nu_names
2:  mov r0, r4
    add r1, r5, r4, lsl #3
    bl nu_get
    adds r4, #1
    cmp r4, #INSTRUMENTS
    blo 2b
    movs r0, #3 + NU_CHARS
    str r0, [sp]
    mov r0, r7
    ldrh r1, [r8, #0xc]
    movs r2, #0
    subs r3, r5, #3
    ldr r12, =SEND
    blx r12
    b nu_done
nu_bad:
    mvn r0, #2                      @ -3, as the stock commands refuse a parameter
nu_done:
    add sp, #16
    pop {r4-r8, pc}

nu_number:                          @ the next number, of any width: r0 its low and r1 its high half; nu_bad for anything else
    cmp r4, r5
    bhs nu_bad
    ldrb r0, [r4], #1
    movs r1, #0
    cmp r0, #0x80
    blo 2f
    sub r2, r0, #0xcc               @ 0xcc..0xcf unsigned, 0xd0..0xd3 signed: 1, 2, 4, 8 bytes
    cmp r2, #8
    bhs nu_bad
    and r2, r2, #3
    movs r3, #1
    lsls r3, r2
    subs r2, r5, r4
    cmp r2, r3
    blo nu_bad
    movs r0, #0
1:  ldrb r2, [r4], #1
    lsls r1, r1, #8
    orr r1, r1, r0, lsr #24
    orr r0, r2, r0, lsl #8
    subs r3, #1
    bne 1b
2:  bx lr

.ltorg
.balign 4
nu_set:                             @ a bit for each character of the unit's editor, from ' ' on (CHAR_SET in tools/features/inst_level.py)
    .word 0xa7fffbdf, 0x87ffffff, 0x07fffffe
    .byte 0, NU_STR16, 0, NU_CHARS
nu_names:                           @ the reply's, and nu_get's ninth byte of the last
    .space NU_CHARS + 4
