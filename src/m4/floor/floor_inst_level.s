@ floor_inst_level.s - Instrument Level on the Helix Floor, for tools/patch_floor_inst_level.py: a level for each of seven
@ instruments, and a preset's own Guitar Pad level in dB, at the instrument input only (the HX Stomp's src/m4/inst_level.s).
@ Both go to inputGain.0 (path A) and inputGain.1 (path B) of the two DSPs' apps, parameters the stock has and never sets: their
@ sum, up to +20 dB, while the path's source is Guitar or Multi, 0 dB for every other source.
@   il_select  an app got a path's source (preset load, a new app, the Input block's knob): the path's gain
@   il_set     the setting turned (the unit, HX Edit, the boot reading the saved settings, a preset's Guitar Pad): every path
@   il_reset   all Global Settings to their defaults (writes the store past the setter): every path
@   il_turn    a knob on one of the two settings; il_click: its press, back to the default
@   il_paint   their slot in Global Settings: the text and the ring
@   il_text    their value texts, and the Guitar Pad's past On
@ The seven levels share two spare IDs, so their records hold packed values and every reader of a value is one of these:
@   ACTIVE  bits 0..2 the picked instrument, then the levels of instruments 5..7, 6 bits each
@   LEVEL   the levels of instruments 1..4, 6 bits each
@ a level in steps of 0.5 dB, two's complement: all zero is instrument 1 and 0 dB everywhere. The records hold this XOR the
@ stock's default of their ID (100 and 1), which every unit has in its saved settings before it first runs this.
@ Each enters through an 8-byte jump over the firmware function's start, which is replayed here, or goes on to the feature that
@ had the place before (il_set_else, il_reset_else, il_text_else: the build writes them).
.syntax unified
.thumb
.fpu fpv4-sp-d16

.equ ACTIVE, 63
.equ LEVEL, 120
.equ PAD, 0x86                      @ the preset's Guitar Pad: 0 Global, 1 Off, 2 On, from here on 3.. -12.0..+12.0 dB without 0
.equ PAD_FIRST, 3
.equ PAD_HALF, 24
.equ ACTIVE_VALUE, 0x284e80ac + 40 * ACTIVE + 12    @ the main store's records, the value at +12
.equ LEVEL_VALUE, 0x284e80ac + 40 * LEVEL + 12
.equ PAD_VALUE, 0x284e80ac + 40 * PAD + 12
.equ ACTIVE_STOCK, 100              @ the two IDs' stock defaults
.equ LEVEL_STOCK, 1
.equ INSTRUMENTS, 7
.equ IN_LEVEL, 4                    @ the instruments in LEVEL
.equ LEVEL_BITS, 6
.equ LEVEL_TOP, 30                  @ 15 dB
.equ TOTAL_MAX, 40                  @ inputGain's own maximum, +20 dB
.equ GAIN_MULTI, 1                  @ a path's source: Multi (Guitar, Aux, Variax) and Guitar
.equ GAIN_GUITAR, 2
.equ SELECT_REST, 0x28118c91        @ (ctx, app, path, source): a path's source to the app
.equ SET_REST, 0x2814f451           @ (ctx, ID, {u8 type, u32 value}, source): the Global Settings' setter, < 0 on error
.equ RESET_LOCK, 0x281567e1         @ the reset's first call, (mutex)
.equ RESET_MUTEX, 0x284e8098
.equ RESET_STORE, 0x284e80ac
.equ RESET_REST, 0x28150f07
.equ TURN_REST, 0x28150cb9          @ (ID, clicks, source) -> 1 changed
.equ CLICK_REST, 0x28150939         @ (ctx, ID, source): a setting to its default
.equ PAINT_REST, 0x280c2dad         @ (knob panel, slot)
.equ TEXT_REST, 0x280941c9          @ (ID, {type, value}, out, size)
.equ SETTER, 0x2814f449             @ whoever has the setter's start: il_set
.equ CTX, 0x28125f99                @ () -> the DSP model's context: [0] the apps, [+0xc] + 4 the parameter context
.equ STEP, 0x28122a49               @ (ctx, limits, {type, value}, clicks, out, 0, source): a knob's next value
.equ SLOT_ID, 0x280c2cd9            @ (knob panel, slot) -> ID
.equ SLOT_TEXT, 0x280cde31          @ (slot, text)
.equ SLOT_RING, 0x280cd8c5          @ (slot, 0.0..1.0 in r1)
.equ PARAM_FIND, 0x28116769         @ (parameter context, instance, name, &handle), < 0 none
.equ PARAM_SEND, 0x281167bd         @ (parameter context, instance, handle, {u8 type, u32 value})
.equ APPS, 2
.equ APP_SIZE, 0xb424
.equ APP_INSTANCE, 0xac8            @ in an app: its instance, 0 while there is none
.equ PATHS, 2                       @ in an app: per path 0x150 bytes, +9 its kind, +0x2d its source
.equ PATH_SIZE, 0x150
.equ PATH_KIND, 9
.equ PATH_SOURCE, 0x2d
.equ KIND_INPUT, 4
.equ INT, 2
.equ FLOAT, 3
.equ UI, 1                          @ the setter's and the click's source: this unit's own knobs
.equ SLOTS, 6

.macro PLAIN value, id               @ a record's value <-> the packed one
    cmp \id, #LEVEL
    ite eq
    eoreq \value, \value, #LEVEL_STOCK
    eorne \value, \value, #ACTIVE_STOCK
.endm

.thumb_func
il_select:
    push {r0-r4, lr}
    bl select_stock
    mov r4, r0
    ldr r2, [sp, #8]
    cmp r2, #PATHS
    bhs 1f
    bl total
    mov r3, r0
    ldrd r0, r1, [sp]
    ldr r2, [sp, #8]
    bl send
1:  mov r0, r4                      @ a gain that did not go out is not the caller's error
    add sp, #16
    pop {r4, pc}

select_stock:
    push.w {r4-r8, lr}
    sub sp, #16
    mov r6, r2
    ldr r12, =SELECT_REST
    bx r12

.thumb_func
il_set:
    push {r1, r4, r5, lr}
    bl set_before
    mov r4, r0
    ldr r1, [sp]
    cmp r1, #PAD
    it ne
    cmpne r1, #ACTIVE
    it ne
    cmpne r1, #LEVEL
    it eq
    bleq apply
    mov r0, r4
    add sp, #4
    pop {r4, r5, pc}

set_before:
    ldr r12, il_set_else
    cmp.w r12, #0
    it ne
    bxne r12
    push.w {r4-r11, lr}
    mov r5, r1
    sub sp, #0x34
    ldr r12, =SET_REST
    bx r12

.thumb_func
il_reset:
    push {r4, lr}
    bl reset_before
    mov r4, r0
    bl apply
    mov r0, r4
    pop {r4, pc}

reset_before:
    ldr r12, il_reset_else
    cmp.w r12, #0
    it ne
    bxne r12
    push {r3-r7, lr}
    ldr r0, =RESET_MUTEX
    ldr r4, =RESET_STORE
    ldr r3, =RESET_LOCK
    blx r3
    ldr r3, =RESET_REST
    bx r3

apply:                              @ the gain to every path of both apps
    push.w {r4-r8, lr}
    ldr r3, =CTX
    blx r3
    mov r4, r0
    cbz r0, 3f
    ldr r5, [r0]
    cbz r5, 3f                      @ no apps yet (the boot)
    bl total
    mov r7, r0
    movs r8, #APPS
1:  movs r6, #0
2:  mov r0, r4
    mov r1, r5
    mov r2, r6
    mov r3, r7
    bl send
    adds r6, #1
    cmp r6, #PATHS
    bne 2b
    movw r3, #APP_SIZE
    add r5, r3
    subs.w r8, r8, #1
    bne 1b
3:  pop.w {r4-r8, pc}

send:                               @ (ctx, app, path, steps): the path's inputGain, 0 dB unless it takes the instrument input
    push {r4-r7, lr}
    sub sp, #12                     @ {type, value} at sp, the handle at sp + 8
    movw r5, #APP_INSTANCE
    ldr r5, [r1, r5]
    cbz r5, 3f                      @ no app: il_select comes with it
    ldr r4, [r0, #0xc]
    cbz r4, 3f
    adds r4, #4
    mov.w r7, #PATH_SIZE
    mla r7, r7, r2, r1
    ldrb r6, [r7, #PATH_KIND]
    cmp r6, #KIND_INPUT
    bne 3f                          @ the path has no Input block yet
    ldrb.w r7, [r7, #PATH_SOURCE]
    cmp r7, #GAIN_MULTI
    it ne
    cmpne r7, #GAIN_GUITAR
    it ne
    movne r3, #0
    vmov s0, r3
    vcvt.f32.s32 s0, s0
    vmov.f32 s1, #0.5
    vmul.f32 s0, s0, s1
    movs r3, #FLOAT
    str r3, [sp]
    vstr s0, [sp, #4]
    adr r3, il_names
    ldr.w r2, [r3, r2, lsl #2]
    mov r0, r4
    mov r1, r5
    add r3, sp, #8
    ldr r12, =PARAM_FIND
    blx r12
    cmp r0, #0
    blt 3f
    mov r0, r4
    mov r1, r5
    ldr r2, [sp, #8]
    mov r3, sp
    ldr r12, =PARAM_SEND
    blx r12
3:  add sp, #12
    pop {r4-r7, pc}

active:                             @ -> r0 the picked instrument, 0..6
    ldr r0, =ACTIVE_VALUE
    ldr r0, [r0]
    eor r0, r0, #ACTIVE_STOCK
    and r0, r0, #7
    cmp r0, #INSTRUMENTS
    it eq
    moveq r0, #0
    bx lr

field:                              @ (instrument) -> r1 its level's ID, r2 the record's value's address, r3 its first bit
    cmp r0, #IN_LEVEL
    ittte lo
    movlo r1, #LEVEL
    ldrlo r2, =LEVEL_VALUE
    movlo r3, #0
    subhs r0, #IN_LEVEL
    ittt hs
    movhs r1, #ACTIVE
    ldrhs r2, =ACTIVE_VALUE
    movhs r3, #3
    add r0, r0, r0, lsl #1          @ x LEVEL_BITS
    add r3, r3, r0, lsl #1
    bx lr

level:                              @ -> r0 the picked instrument's level, steps
    push {r3, lr}
    bl active
    bl field
    ldr r0, [r2]
    PLAIN r0, r1
    lsrs r0, r3
    sbfx r0, r0, #0, #LEVEL_BITS
    cmp r0, #LEVEL_TOP
    it gt
    movgt r0, #LEVEL_TOP
    cmn r0, #LEVEL_TOP
    it lt
    mvnlt r0, #LEVEL_TOP - 1
    pop {r3, pc}

pad_level:                          @ (Guitar Pad's value) -> r0 its level, steps; 0 for Global, Off and On
    subs r0, #PAD_FIRST
    bmi 1f
    cmp r0, #2 * PAD_HALF
    bhs 1f
    subs r0, #PAD_HALF
    it pl
    addpl r0, #1                    @ no 0 dB among them
    bx lr
1:  movs r0, #0
    bx lr

total:                              @ -> r0 the picked instrument's level and the preset's, steps
    push {r4, lr}
    bl level
    mov r4, r0
    ldr r0, =PAD_VALUE
    ldr r0, [r0]
    bl pad_level
    add r0, r4
    cmp r0, #TOTAL_MAX
    it gt
    movgt r0, #TOTAL_MAX
    pop {r4, pc}

put:                                @ (ID, its new value: the instrument, or the picked one's level): the record through the setter
    push {r4, r5, lr}
    sub sp, #12
    mov r4, r1
    cmp r0, #ACTIVE
    bne 1f
    ldr r5, =ACTIVE_VALUE
    ldr r5, [r5]
    PLAIN r5, r0
    bfi r5, r4, #0, #3
    movs r4, #ACTIVE
    b 2f
1:  bl active
    bl field
    ldr r5, [r2]
    PLAIN r5, r1
    movs r0, #(1 << LEVEL_BITS) - 1
    and r4, r0
    lsls r0, r3
    bics r5, r0
    lsls r4, r3
    orrs r5, r4
    mov r4, r1
2:  PLAIN r5, r4
    movs r0, #INT
    strd r0, r5, [sp]
    ldr r3, =CTX
    blx r3
    mov r1, r4
    mov r2, sp
    movs r3, #UI
    ldr r4, =SETTER
    blx r4
    add sp, #12
    pop {r4, r5, pc}

value:                              @ (ID) -> r0 the value it shows, r1 its lowest, r2 its highest
    push {r3, lr}
    cmp r0, #ACTIVE
    bne 1f
    bl active
    movs r1, #0
    movs r2, #INSTRUMENTS - 1
    pop {r3, pc}
1:  bl level
    mvn r1, #LEVEL_TOP - 1
    movs r2, #LEVEL_TOP
    pop {r3, pc}

.thumb_func
il_turn:                            @ (ID, clicks, source) -> 1 when it changed something
    cmp r0, #ACTIVE
    it ne
    cmpne r0, #LEVEL
    beq 1f
    push.w {r4-r8, lr}
    sub sp, #0x58
    mov r6, r1
    add r1, sp, #0x30
    ldr r12, =TURN_REST
    bx r12
1:  push {r4-r7, lr}
    sub sp, #76                     @ STEP's stack arguments at sp, the value at 16, the new one at 24, the limits at 32
    mov r4, r0
    mov r5, r1
    mov r6, r2
    bl value
    mov r7, r0
    movs r3, #INT
    strd r3, r0, [sp, #16]
    strb.w r3, [sp, #32 + 8]
    strd r3, r1, [sp, #32 + 0x10]
    strd r3, r2, [sp, #32 + 0x18]
    ldr r3, =CTX
    blx r3
    add r1, sp, #24
    movs r2, #0
    strd r1, r2, [sp]
    str r6, [sp, #8]
    add r1, sp, #32
    add r2, sp, #16
    mov r3, r5
    ldr r12, =STEP
    blx r12
    cmp r0, #0
    blt 2f
    ldr r1, [sp, #28]
    cmp r1, r7
    beq 2f
    mov r0, r4
    bl put
    movs r0, #1
    b 3f
2:  movs r0, #0
3:  add sp, #76
    pop {r4-r7, pc}

.thumb_func
il_click:                           @ (ctx, ID, source)
    cmp r1, #ACTIVE
    it ne
    cmpne r1, #LEVEL
    beq 1f
    push {r4, lr}
    cmp r1, #0x88
    sub sp, #8
    mov r3, r2
    ldr r12, =CLICK_REST
    bx r12
1:  mov r0, r1                      @ only its own field: the record holds other instruments' levels
    movs r1, #0
    b put

.thumb_func
il_paint:
paint:                              @ (knob panel, slot)
    push {r4-r6, lr}
    mov r4, r0
    mov r5, r1
    ldr r3, =SLOT_ID
    blx r3
    mov r6, r0
    cmp r0, #ACTIVE
    it ne
    cmpne r0, #LEVEL
    beq 1f
    mov r0, r4
    mov r1, r5
    pop.w {r4-r6, lr}
    push {r4, r5, lr}
    movs r2, #0x20
    sub sp, #0x4c
    mov r4, r0
    ldr r12, =PAINT_REST
    bx r12
1:  sub sp, #16
    mov r1, sp
    bl text
    mov r0, r5
    mov r1, sp
    ldr r3, =SLOT_TEXT
    blx r3
    mov r0, r6
    bl value
    subs r0, r1                     @ the ring: (value - lowest) / (highest - lowest)
    subs r2, r1
    vmov s0, r0
    vmov s1, r2
    vcvt.f32.s32 s0, s0
    vcvt.f32.s32 s1, s1
    vdiv.f32 s0, s0, s1
    vmov r1, s0
    mov r0, r5
    ldr r3, =SLOT_RING
    blx r3
    add sp, #16
    cmp r6, #ACTIVE
    bne 2f
    adds r5, #1                     @ another instrument, another level: the next slot, when it shows it
    cmp r5, #SLOTS
    bhs 2f
    mov r0, r4
    mov r1, r5
    ldr r3, =SLOT_ID
    blx r3
    cmp r0, #LEVEL
    bne 2f
    mov r0, r4
    mov r1, r5
    pop.w {r4-r6, lr}
    b paint
2:  pop {r4-r6, pc}

.thumb_func
il_text:                            @ (ID, {type, value}, out, size) -> 0
    cmp r0, #ACTIVE
    it ne
    cmpne r0, #LEVEL
    beq 1f
    cmp r0, #PAD
    bne 3f
    ldr r12, [r1, #4]
    cmp.w r12, #PAD_FIRST
    bhs 1f
3:  ldr r12, il_text_else
    cmp.w r12, #0
    it ne
    bxne r12
    push.w {r4-r9, lr}
    vpush {d8}
    ldr r12, =TEXT_REST
    bx r12
1:  push {r4, r5, lr}
    sub sp, #20
    mov r4, r2
    mov r5, r3
    cmp r0, #PAD
    bne 4f
    ldr r0, [r1, #4]
    bl pad_level
    mov r1, sp
    bl db
    b 5f
4:  mov r1, sp
    bl text
5:  mov r0, sp                      @ at most size - 1 characters and a NUL
6:  subs r5, #1
    blt 7f
    ite eq
    moveq r1, #0
    ldrbne r1, [r0], #1
    strb r1, [r4], #1
    cmp r1, #0
    bne 6b
7:  movs r0, #0
    add sp, #20
    pop {r4, r5, pc}

text:                               @ (ID, out 16 bytes): what it shows
    push {r4, lr}
    mov r4, r1
    cmp r0, #ACTIVE
    beq 1f
    bl level
    mov r1, r4
    pop.w {r4, lr}
    b db
1:  bl active
    adds r0, #'1'
    ldr r1, =0x74736e49             @ "Inst"
    str r1, [r4]
    movs r1, #' '
    strb r1, [r4, #4]
    strh r0, [r4, #5]
    pop {r4, pc}

db:                                 @ (steps, out): "0.0dB", "+6.5dB", "-12.0dB"
    push {r4, lr}
    cbz r0, 2f
    movs r2, #'+'
    cmp r0, #0
    itt lt
    movlt r2, #'-'
    rsblt r0, r0, #0
    strb r2, [r1], #1
2:  lsrs r2, r0, #1                 @ whole dB
    cmp r2, #10
    blo 3f
    movs r3, #10
    udiv r4, r2, r3
    mls r2, r4, r3, r2
    adds r4, #'0'
    strb r4, [r1], #1
3:  adds r2, #'0'
    strb r2, [r1]
    movs r2, #'.'
    strb r2, [r1, #1]
    lsls r0, r0, #31
    ite mi
    movmi r2, #'5'
    movpl r2, #'0'
    strb r2, [r1, #2]
    movw r2, #0x4264                @ "dB"
    strh r2, [r1, #3]
    movs r2, #0
    strb r2, [r1, #5]
    pop {r4, pc}

.ltorg
.balign 4
il_names:                           @ the Entry 3 strings of inputGain.0 and .1 (the build writes them)
    .word 0, 0
il_set_else:                        @ 0, or the build writes the function that had the place before (Thumb)
    .word 0
il_reset_else:
    .word 0
il_text_else:
    .word 0
