@ inst_level.s - Instrument Level: a level for each of seven instruments, and a preset's own Guitar Pad level in dB, at the
@ instrument input only (tools/features/inst_level.py). Both go to the app's inputGain.0 (path A) and inputGain.1 (path B), two
@ parameters the stock app has and never sets: their sum, up to +20 dB, while the path's source is the instrument input, 0 dB for
@ every other source (Return, USB). Active Instr. picks the instrument; Instr. Level is one virtual setting whose table entry
@ il_sync points at the picked instrument's field, so the engine's turn, click and text all act on that instrument.
.syntax unified
.thumb
.include "hxtra.inc"
.include "inst_level.inc"           @ the firmware's functions, LEVEL_ENTRY and the IL_FIELDS table
.equ GAIN_NAME, 4192                @ inputGain.0, a float in dB; inputGain.1 is the next
.equ PATHS, 2
.equ INSTRUMENT, 1                  @ a path's source: the instrument input (inputSelect)
.equ FLOAT, 3
.equ LEVEL_ZERO, SETTING_INST_LEVEL_LEVEL_DEFAULT      @ the level's value for 0 dB, in steps of 0.5 dB
.equ TOTAL_MAX, 40                  @ inputGain's own maximum, +20 dB
.equ UNSENT, 0x7fff
.equ PAD_ID, 0x86                   @ the preset's Guitar Pad: 0 Global, 1 Off, 2 On, from here on 3.. -12.0..+12.0 dB without 0
.equ PRESET_LOAD, 8                  @ the setter's source: a preset's load
.equ PAD_FIRST, 3
.equ PAD_HALF, 24                   @ its steps below 0 dB, and above

.thumb_func
il_select:                          @ after 0x28df56c8(ctx, app, path, source), which sends a path's source to the DSP
    cmp r2, #PATHS
    it hs
    bxhs lr
    push {r4, lr}
    adr r4, il_ctx
    strd r0, r1, [r4]
    adr r4, il_source
    strb r3, [r4, r2]
    mov r4, r2
    bl il_sync
    bl il_total
    mov r1, r4
    bl il_send
    pop {r4, pc}

.thumb_func
il_page_before:                     @ before the Global Settings page repaint: Instr. Level reads the picked instrument's field
    b il_sync

.thumb_func
il_page:                            @ after it: a click's reset to the default comes this way
    b il_apply

.thumb_func
il_changed:                         @ after the Global Settings slot repaint (view, ID)
    cmp r1, #SETTING_INST_LEVEL_LEVEL
    beq il_apply
    cmp r1, #SETTING_INST_LEVEL_INSTRUMENT
    it ne
    bxne lr
    push {r4, lr}
    mov r4, r0
    bl il_sync
    mov r0, r4
    movs r1, #SETTING_INST_LEVEL_LEVEL
    ldr r3, =CHANGED
    blx r3                          @ the level's slot shows the new instrument's; it comes back here, which sends
    pop {r4, pc}

.thumb_func
il_stored:                          @ after the main store's write (ID, value): a preset's Guitar Pad, from its load, a knob or HX Edit
    cmp r0, #PAD_ID
    it ne
    bxne lr
    b il_apply

.thumb_func
il_loaded:                          @ after the load of a preset HX Edit sent, which writes the Guitar Pad's record itself: set it
    push {r4, lr}                   @ again as a stored preset's load does, so the pad switches too (the stock leaves it as it was)
    ldr r3, =SETTINGS_CTX
    blx r3
    movs r1, #PAD_ID
    ldr r2, =PAD_VALUE
    movs r3, #PRESET_LOAD
    ldr r4, =SETTER
    blx r4
    pop {r4, pc}

.thumb_func
il_reset:                           @ after the Global Settings reset
    b il_apply

.thumb_func
il_restored:                        @ after HX Edit's Global Settings write, taken or not: its re-apply of the Guitar Pad ran while the
    b il_apply                      @ containers held no level

il_apply:                           @ the gain of both paths again, when it is not what they last got
    push {r4, lr}
    bl il_sync
    bl il_total
    adr r1, il_sent
    ldrsh r1, [r1]
    cmp r0, r1
    beq 1f
    mov r4, r0
    movs r1, #0
    bl il_send
    mov r0, r4
    movs r1, #1
    bl il_send
1:  pop {r4, pc}

il_sync:                            @ Instr. Level's table entry (its container and first bit) at the picked instrument's field
    push {r3, lr}
    movs r0, #SETTING_INST_LEVEL_INSTRUMENT
    movs r1, #SETTING_INST_LEVEL_INSTRUMENT_MAX
    movs r2, #SETTING_INST_LEVEL_INSTRUMENT_DEFAULT
    bl hxtra_setting_get
    adr r1, il_fields
    ldrh r0, [r1, r0, lsl #1]
    ldr r1, =LEVEL_ENTRY
    strh r0, [r1, #2]               @ both at once: another thread never sees half of it
    pop {r3, pc}

il_total:                           @ -> r0 the picked instrument's level and the preset's, in steps of 0.5 dB
    push {r4, lr}
    movs r0, #SETTING_INST_LEVEL_LEVEL
    movs r1, #SETTING_INST_LEVEL_LEVEL_MAX
    movs r2, #SETTING_INST_LEVEL_LEVEL_DEFAULT
    bl hxtra_setting_get
    sub r4, r0, #LEVEL_ZERO
    movs r0, #PAD_ID
    movs r1, #PAD_FIRST + 2 * PAD_HALF - 1
    movs r2, #0
    bl hxtra_setting_get
    subs r0, #PAD_FIRST
    bmi 1f                          @ Global, Off or On: the pad itself, no level
    subs r0, #PAD_HALF
    it pl
    addpl r0, #1                    @ no 0 dB among them
    add r4, r0
1:  cmp r4, #TOTAL_MAX
    it gt
    movgt r4, #TOTAL_MAX
    mov r0, r4
    pop {r4, pc}

il_send:                            @ (steps, path): its inputGain, 0 dB unless the path takes the instrument input
    push {r4-r7, lr}
    sub sp, #12                     @ {type, value} at sp, the handle at sp + 8
    mov r4, r0
    mov r5, r1
    adr r6, il_ctx
    ldrd r0, r1, [r6]
    cmp r0, #0
    beq 3f                          @ no app yet: il_select sends when it has one
    adr r2, il_source
    ldrb r2, [r2, r5]
    mov r7, r4
    cmp r2, #INSTRUMENT
    it ne
    movne r7, #0
.if IO_LEVEL
    cbnz r5, 5f                     @ the I/O Meters' input is path A's
    ldr r12, =IO_LEVEL              @ io_meter.s's gain (float bits) and tenths of a dB: it reads the input before inputGain
    add r3, r7, r7, lsl #2
    str r3, [r12, #4]
    vmov.f32 s0, #1.0
    cmp r7, #0
    ite ge
    ldrge r3, =STEP_UP
    ldrlt r3, =STEP_DOWN
    vmov s1, r3
    it lt
    neglt r3, r7
    it ge
    movge r3, r7
    cbz r3, 7f
6:  vmul.f32 s0, s0, s1             @ 0.5 dB a step
    subs r3, #1
    bne 6b
7:  vstr s0, [r12]
5:
.endif
    ldr r6, [r0, #0xc]
    adds r6, #4                     @ the parameter context, as 0x28df56c8 takes it
    ldr.w r1, [r1, #0xac8]          @ the app's instance
    mov r0, r6
    movw r2, #GAIN_NAME
    add r2, r5
    add r3, sp, #8
    mov r5, r1
    ldr r12, =PARAM_FIND
    blx r12                         @ looked up each time: a rebuilt app gets new handles
    cmp r0, #0
    blt 2f
    vmov s0, r7
    vcvt.f32.s32 s0, s0
    vmov.f32 s1, #0.5
    vmul.f32 s0, s0, s1
    movs r3, #FLOAT
    str r3, [sp]
    vstr s0, [sp, #4]
    mov r0, r6
    mov r1, r5
    ldr r2, [sp, #8]
    mov r3, sp
    ldr r12, =PARAM_SEND
    blx r12
    cmp r0, #0
    bge 1f
2:  movw r4, #UNSENT                @ not taken: the next il_apply tries again
1:  adr r1, il_sent
    strh r4, [r1]
3:  add sp, #12
    pop {r4-r7, pc}

HXTRA_SETTING_GET
.ltorg
.balign 4
il_ctx:                             @ the last send's context and app
    .word 0, 0
il_source:                          @ each path's source
    .byte 0, 0
il_sent:                            @ the total the paths last got
    .hword UNSENT
il_fields:                          @ each instrument's container and first bit
    IL_FIELDS
