@ floor_di_blend.s - DI Blend on the Helix Floor, for tools/patch_floor_diblend.py: the DI Blend knob of each of the four Output
@ blocks (path 1A, 1B, 2A, 2B) sets how loud the unprocessed Input 1A plays under what that block sends on, wherever it sends
@ to. DSP 0 adds it on the buses (src/sharc/floor_di_blend.asm); level and target ride there inside USB Input Trim, one code a
@ block, as the level does on the HX Stomp (src/m4/di_blend.s):
@   2^21 + (o << 19 | select << 15 | n), o the block, select its target, n 0 Off or 100 * (knob + Output Level) dB + 16001
@ and DI Delay's in a second code a block, 2^22 + (o << 19 | D), D = round(48 * t) samples, t the knob in ms (0..20, so D <= 960).
@ After the codes the trim's own value goes out again: at the start the firmware fills its I/O settings (0x28150f48) from the
@ parameter's current value, and a code left there would show, and be stored, as USB In 1/2 Trim (unit, 2026-12-14). That
@ value is the one in those settings, TRIM_SETTING: their setter (0x2814f448) keeps it there once it is sent. Not asked of the DSP:
@ the parameter's getter (0x281167d0) waits for the DSP's answer, and called here it hung the unit at a preset load (2026-12-14).
@ The knobs' records sit right behind Pan's and Level's, DI Blend then DI Delay, before the hidden select's, and a block holds and
@ saves its model's first records (two in the stock firmware, four here). The UI counts them too, but for the Output view's first
@ page, which has a fixed two (patch_floor_diblend.py UI). The DSP's Output map knows no slot 4 or 5, so the knobs never go to the
@ DSP as parameters: they live in the block's node, where the UI, a save and db_refresh read them.
@   db_set     every value for a block (a knob, a snapshot, a controller, a preset): the knobs are taken here, Level is followed
@   db_target  an Output block's target: followed
@   db_init    an Output block's values to its model's defaults, in place of the firmware's (the same calls, but the knobs not
@              sent); every code goes out again after it, as the DSP side may have been rebuilt
@   db_entry   a preset's entry: for path 1A and 2A the firmware applies only the first two values, the knobs are taken here
@ db_set, db_target and db_entry enter through an 8-byte jump over the firmware function's start, which is replayed here.
.syntax unified
.thumb
.fpu fpv4-sp-d16

.equ SET_REST, 0x28120b2f           @ (ctx, handle, model, index, flag, {u8 type, u32 value}*): a value to a block, < 0 on error
.equ TARGET_REST, 0x28118dd5        @ (ctx, app, path 0 / 1, select): an Output block's target
.equ ENTRY_REST, 0x28144f59         @ (model, {u8 kind, u32 path}*, entry): a preset's entry to its block
.equ MODEL_INFO, 0x281245c1         @ (ctx, model's Entry 4 string, out): the Model Info Table's row, the count at out + 0x10
.equ PARAM_AT, 0x28116735           @ (parameter context, instance, out 32 bytes, index): name's string at +8, type +0xc, slot +0x10,
                                    @   default +0x1c
.equ PARAM_FIND, 0x28116769         @ (parameter context, instance, name's string, &slot), < 0 when it has none
.equ SEND, 0x281167bd               @ (parameter context, instance, slot, {u8 type, u32 value}*): a parameter to its DSP
.equ TRIM_SETTING, 0x284e6784        @ the I/O settings' record 3 (ID 0x99, USB In 1/2 Trim), from its {u8 type, float dB}; 0 until set up
.equ LOCK, 0x2811d67d               @ (ctx, 8 bytes): the DSP model's lock, as the stock's locked parameter setter takes it
.equ UNLOCK, 0x2811d751             @ (ctx, the 8 bytes, result)
.equ OUTPUT_MODEL, 3998             @ HD2_AppDSPFlowOutput
.equ MODEL_CTX, 0x505c              @ model + MODEL_CTX: the ctx
.equ PARAM_CTX, 0xc                 @ [ctx + PARAM_CTX] + 4: the parameter context
.equ APP, 0xb424                    @ [ctx] + APP * dsp: a DSP's app
.equ APP_INSTANCE, 0xac8            @ its instance
.equ OUT, 0x2a4                     @ app + OUT + OUT_STRIDE * path: an Output block's node
.equ OUT_STRIDE, 0x150
.equ NODE_KIND, 5                   @ 5: an Output block (its handle at +0)
.equ OUTPUT, 5
.equ NODE_INSTANCE, 0x24
.equ NODE_SELECT, 0x29
.equ NODE_INFO, 0x2c
.equ NODE_COUNT, 0x3c
.equ VALUES, 0x48                   @ value i at VALUES + STRIDE * i: name, +4 type, +8 value, +0xc its parameter (PARAM_AT's out)
.equ STRIDE, 0x2c
.equ LEVEL, 1
.equ KNOB, 2
.equ KNOB_SLOT, 4
.equ DELAY, 3                       @ DI Delay, ms
.equ DELAY_SLOT, 5
.equ LEVEL_VALUE, VALUES + STRIDE * LEVEL + 8
.equ KNOB_TYPE, VALUES + STRIDE * KNOB + 4
.equ KNOB_VALUE, VALUES + STRIDE * KNOB + 8
.equ DELAY_TYPE, VALUES + STRIDE * DELAY + 4
.equ DELAY_VALUE, VALUES + STRIDE * DELAY + 8
.equ DL_MAX, 960                    @ D's top (src/sharc/floor_di_blend.asm)
.equ FLOAT, 3
.equ REC, 8                         @ an entry's value i as {u8 type, u32 value} at REC + 5 * i, unaligned; how many at +6 (shown +7)

.thumb_func
db_set:
    push {r4-r8, lr}                @ the stack arguments now at sp + 24, sp + 28
    mov r4, r0
    mov r5, r1
    mov r6, r2
    mov r7, r3
    ldrb.w r0, [sp, #24]
    cbz r0, db_set_on
    subs r0, r7, #LEVEL
    cmp r0, #DELAY - LEVEL
    bhi db_set_on
    mov r0, r4
    bl db_node
    cbz r0, db_set_on               @ not an Output block
    cmp r7, #LEVEL
    bne db_set_knob
    ldrd r0, r1, [sp, #24]          @ Level: the stock's way, then the code
    push {r0, r1}
    mov r0, r4
    mov r1, r5
    mov r2, r6
    mov r3, r7
    bl db_set_stock
    add sp, #8
    mov r5, r0
    cmp r0, #0
    blt db_set_out
    mov r0, r4
    bl db_refresh
db_set_out:
    mov r0, r5
    pop {r4-r8, pc}
db_set_knob:                        @ DI Blend or DI Delay: noted on the node
    ldr r1, [sp, #28]
    ldrb r2, [r1]
    cmp r2, #FLOAT
    itt ne
    mvnne r0, #2                    @ -3, the stock's answer to a value of another type
    popne {r4-r8, pc}
    ldr r1, [r1, #4]
    movs r2, #STRIDE
    mla r0, r7, r2, r0
    str.w r1, [r0, #VALUES + 8]
    mov r0, r4
    bl db_refresh
    movs r0, #0
    pop {r4-r8, pc}
db_set_on:
    mov r0, r4
    mov r1, r5
    mov r2, r6
    mov r3, r7
    pop.w {r4-r8, lr}
db_set_stock:
    push.w {r4-r8, lr}
    sub sp, #0x28
    strd r2, r3, [sp, #24]
    ldr r12, =SET_REST
    bx r12

.thumb_func
db_target:
    push {r0, r4, r5, lr}
    bl db_target_stock
    mov r4, r0
    ldr r0, [sp]
    bl db_refresh
    mov r0, r4
    add sp, #4
    pop {r4, r5, pc}

db_target_stock:
    push.w {r4-r8, lr}
    sub sp, #0x10
    mov r5, r2
    ldr r12, =TARGET_REST
    bx r12

.thumb_func
db_init:                            @ (ctx, node, send 0 / 1) -> < 0 on error
    push.w {r4-r9, lr}
    sub sp, #4
    mov r4, r0
    mov r5, r1
    mov r6, r2
    movw r1, #OUTPUT_MODEL
    add.w r2, r5, #NODE_INFO
    ldr r3, =MODEL_INFO
    blx r3
    cmp r0, #0
    blt db_init_out
    movs r7, #0
    add.w r8, r5, #VALUES
    ldr.w r9, [r4, #PARAM_CTX]
    add.w r9, r9, #4
db_init_next:
    ldr r1, [r5, #NODE_COUNT]
    cmp r7, r1
    bge db_init_sent
    mov r0, r9
    ldr r1, [r5, #NODE_INSTANCE]
    add.w r2, r8, #0xc
    mov r3, r7
    ldr r12, =PARAM_AT
    blx r12
    cmp r0, #0
    blt db_init_out
    ldr.w r1, [r8, #0xc + 8]
    str.w r1, [r8]
    ldrb.w r1, [r8, #0xc + 0xc]
    strb.w r1, [r8, #4]
    ldr.w r1, [r8, #0xc + 0x1c]
    str.w r1, [r8, #8]
    cbz r6, db_init_step
    ldr.w r2, [r8, #0xc + 0x10]
    cmp r2, #KNOB_SLOT
    beq db_init_step
    cmp r2, #DELAY_SLOT
    beq db_init_step
    mov r0, r9
    ldr r1, [r5, #NODE_INSTANCE]
    add.w r3, r8, #4
    ldr r12, =SEND
    blx r12
    cmp r0, #0
    blt db_init_out
db_init_step:
    adds r7, #1
    add.w r8, r8, #STRIDE
    b db_init_next
db_init_sent:
    cbz r6, db_init_out
    mov r5, r0
    adr r1, db_sent
    movs r2, #0
    movs r3, #0
    strd r2, r3, [r1]
    strd r2, r3, [r1, #8]
    strd r2, r3, [r1, #16]
    strd r2, r3, [r1, #24]
    mov r0, r4
    bl db_refresh
    mov r0, r5
db_init_out:
    add sp, #4
    pop.w {r4-r9, pc}

.thumb_func
db_entry:
    push {r4-r8, lr}
    sub sp, #8
    mov r4, r0
    mov r5, r1
    mov r6, r2
    bl db_entry_stock
    mov r7, r0
    cmp r0, #0
    blt db_entry_out
    ldrb r0, [r5]
    cmp r0, #1
    bne db_entry_out                @ not an Output block
    ldr r5, [r5, #4]
    cmp r5, #3
    bhi db_entry_out
    movw r0, #MODEL_CTX
    add r4, r0
    mov r0, r4
    mov r1, sp
    ldr r3, =LOCK
    blx r3
    cmp r0, #0
    blt db_entry_out
    ldrb r0, [r6]
    cmp r0, #1
    bne db_entry_code               @ not an Output's entry (a Merge): no knobs in it
    mov r0, r4
    mov r1, r5
    bl db_block
    ldrb r1, [r0, #NODE_KIND]
    cmp r1, #OUTPUT
    bne db_entry_code
    mov r8, r0
    movs r1, #KNOB
    bl db_entry_value
    movs r1, #DELAY
    bl db_entry_value
db_entry_code:
    mov r0, r4
    bl db_refresh
    mov r0, r4
    mov r1, sp
    movs r2, #0
    ldr r3, =UNLOCK
    blx r3
db_entry_out:
    mov r0, r7
    add sp, #8
    pop {r4-r8, pc}

db_entry_value:                     @ (r1 i; r6 the entry, r8 the node): value i to the node when the entry has it as a float
    ldrb r0, [r6, #6]
    cmp r0, r1
    bls db_entry_value_out          @ an entry without it (stock: two values; DI Blend alone: three)
    ldrb r0, [r6, #7]
    cmp r0, r1
    bls db_entry_value_out
    add.w r12, r1, r1, lsl #2
    add r12, r6
    ldrb.w r0, [r12, #REC]
    cmp r0, #FLOAT
    bne db_entry_value_out          @ not the knob's type
    ldrb.w r0, [r12, #REC + 1]      @ byte by byte: it sits unaligned
    ldrb.w r2, [r12, #REC + 2]
    orr r0, r0, r2, lsl #8
    ldrb.w r2, [r12, #REC + 3]
    orr r0, r0, r2, lsl #16
    ldrb.w r2, [r12, #REC + 4]
    orr r0, r0, r2, lsl #24
    movs r2, #STRIDE
    mla r2, r1, r2, r8
    str.w r0, [r2, #VALUES + 8]
db_entry_value_out:
    bx lr

db_entry_stock:
    push.w {r4-r11, lr}
    vpush {d8}
    ldr r12, =ENTRY_REST
    bx r12

db_block:                           @ (ctx, o 0..3) -> its Output block's node; r2, r3 free
    ldr r0, [r0]
    lsrs r2, r1, #1
    movw r3, #APP
    mla r0, r2, r3, r0
    and r2, r1, #1
    mov.w r3, #OUT_STRIDE
    mla r0, r2, r3, r0
    add.w r0, r0, #OUT
    bx lr

db_node:                            @ (ctx, handle) -> the Output block's node with it, or 0; keeps r4-r11
    push {r4-r6, lr}
    mov r4, r0
    mov r5, r1
    movs r6, #0
db_node_next:
    mov r0, r4
    mov r1, r6
    bl db_block
    ldrb r1, [r0, #NODE_KIND]
    cmp r1, #OUTPUT
    itt eq
    ldreq r1, [r0]
    cmpeq r1, r5
    beq db_node_out
    adds r6, #1
    cmp r6, #4
    bne db_node_next
    movs r0, #0
db_node_out:
    pop {r4-r6, pc}

db_refresh:                         @ (ctx): each Output block's codes (level 0..3, delay 4..7) to DSP 0 when not the ones sent last,
                                    @   then the trim again
    push.w {r4-r8, lr}
    sub sp, #16                     @ the value {type, value} at sp, the trim's slot at sp + 8
    mov r4, r0
    movs r5, #0
    mov.w r8, #0                    @ the trim not looked up yet
db_refresh_next:
    mov r0, r4
    and r1, r5, #3
    bl db_block
    cmp r5, #4
    bhs db_refresh_delay
    movs r1, #0                     @ n
    movs r2, #0                     @ select
    ldrb r3, [r0, #NODE_KIND]
    cmp r3, #OUTPUT
    bne db_refresh_code             @ no block (yet): Off
    ldrb.w r2, [r0, #NODE_SELECT]
    and r2, r2, #15
    ldr r3, [r0, #NODE_COUNT]
    cmp r3, #KNOB
    bls db_refresh_code
    ldrb.w r3, [r0, #KNOB_TYPE]
    cmp r3, #FLOAT
    bne db_refresh_code
    adr r3, db_floats
    vldr s0, [r0, #KNOB_VALUE]
    vldr s1, [r3]
    vcmp.f32 s0, s1
    vmrs APSR_nzcv, fpscr
    bls db_refresh_code             @ at its bottom: Off
    vldr s1, [r0, #LEVEL_VALUE]
    vadd.f32 s0, s0, s1             @ + Output Level
    vldr s1, [r3, #4]
    vcmp.f32 s0, s1
    vmrs APSR_nzcv, fpscr
    it lt
    vmovlt.f32 s0, s1               @ at least -160 dB
    vldr s1, [r3, #8]
    vcmp.f32 s0, s1
    vmrs APSR_nzcv, fpscr
    it gt
    vmovgt.f32 s0, s1               @ at most +40 dB
    vldr s1, [r3, #12]
    vldr s2, [r3, #16]
    vmla.f32 s2, s0, s1
    vcvt.u32.f32 s2, s2
    vmov r1, s2
db_refresh_code:
    orr r1, r1, r2, lsl #15
    orr r1, r1, r5, lsl #19
    orr r1, r1, #0x200000
    vmov s0, r1
    vcvt.f32.u32 s0, s0
    vmov r7, s0
    b db_refresh_check
db_refresh_delay:
    movs r1, #0                     @ D
    ldrb r3, [r0, #NODE_KIND]
    cmp r3, #OUTPUT
    bne db_refresh_dcode            @ no block (yet): 0
    ldr r3, [r0, #NODE_COUNT]
    cmp r3, #DELAY
    bls db_refresh_dcode
    ldrb.w r3, [r0, #DELAY_TYPE]
    cmp r3, #FLOAT
    bne db_refresh_dcode
    adr r3, db_floats
    vldr s0, [r0, #DELAY_VALUE]
    vldr s1, [r3, #28]
    vcmp.f32 s0, s1
    vmrs APSR_nzcv, fpscr
    it lt
    vmovlt.f32 s0, s1               @ at least 0
    vldr s1, [r3, #32]
    vcmp.f32 s0, s1
    vmrs APSR_nzcv, fpscr
    it gt
    vmovgt.f32 s0, s1               @ at most 20 ms
    vldr s1, [r3, #36]
    vldr s2, [r3, #40]
    vmla.f32 s2, s0, s1             @ 48 * t + 0.5
    vcvt.u32.f32 s2, s2             @ D: toward zero, so rounded (NaN: 0)
    vmov r1, s2
    cmp.w r1, #DL_MAX
    it hi
    movhi.w r1, #DL_MAX
db_refresh_dcode:
    and r2, r5, #3
    orr r1, r1, r2, lsl #19
    orr r1, r1, #0x400000
    vmov s0, r1
    vcvt.f32.u32 s0, s0
    vmov r7, s0
db_refresh_check:
    adr r3, db_sent
    ldr.w r1, [r3, r5, lsl #2]
    cmp r1, r7
    beq db_refresh_step             @ the DSP has it
    ldr r0, [r4]
    movw r1, #APP_INSTANCE
    ldr r6, [r0, r1]
    cmp r6, #0
    beq db_refresh_out
    cmp.w r8, #0
    bne db_refresh_send
    ldr r0, [r4, #PARAM_CTX]
    adds r0, #4
    mov r1, r6
    ldr r2, db_trim
    add r3, sp, #8
    ldr r12, =PARAM_FIND
    blx r12                         @ looked up each time: a rebuilt app may get new ones
    cmp r0, #0
    blt db_refresh_out
    mov.w r8, #1
db_refresh_send:
    movs r0, #FLOAT
    str r0, [sp]
    str r7, [sp, #4]
    ldr r0, [r4, #PARAM_CTX]
    adds r0, #4
    mov r1, r6
    ldr r2, [sp, #8]
    mov r3, sp
    ldr r12, =SEND
    blx r12
    cmp r0, #0
    blt db_refresh_trim
    adr r3, db_sent
    str.w r7, [r3, r5, lsl #2]
db_refresh_step:
    adds r5, #1
    cmp r5, #8
    bne db_refresh_next
db_refresh_trim:
    cmp.w r8, #0
    beq db_refresh_out              @ no code sent
    movs r0, #0                     @ 0 dB without a good one
    str r0, [sp, #4]
    ldr r1, =TRIM_SETTING
    ldrb r0, [r1]
    cmp r0, #FLOAT
    bne db_refresh_trim_send
    vldr s0, [r1, #4]
    adr r3, db_floats
    vldr s1, [r3, #20]
    vcmp.f32 s0, s1
    vmrs APSR_nzcv, fpscr
    blt db_refresh_trim_send        @ below its range, or NaN
    vldr s1, [r3, #24]
    vcmp.f32 s0, s1
    vmrs APSR_nzcv, fpscr
    bgt db_refresh_trim_send        @ above: a code from a build before this
    vstr s0, [sp, #4]
db_refresh_trim_send:
    movs r0, #FLOAT
    str r0, [sp]
    ldr r0, [r4]
    movw r1, #APP_INSTANCE
    ldr r1, [r0, r1]
    ldr r0, [r4, #PARAM_CTX]
    adds r0, #4
    ldr r2, [sp, #8]
    mov r3, sp
    ldr r12, =SEND
    blx r12
db_refresh_out:
    add sp, #16
    pop.w {r4-r8, pc}

.ltorg
.balign 4
db_floats:
    .word 0xC2EF0000                @ -119.5 dB: the knob at or below it is Off
    .word 0xC3200000                @ -160.0
    .word 0x42200000                @ 40.0
    .word 0x42C80000                @ 100.0
    .word 0x467A0600                @ 16001.5: n for 0 dB, and a half to round
    .word 0xC2700000                @ -60.0, 18.0: USB Input Trim's range
    .word 0x41900000
    .word 0x00000000                @ +28: 0.0 ms, DI Delay's bottom
    .word 0x41A00000                @ +32: 20.0 ms, its top (patch_diblend.DELAY_MAX)
    .word 0x42400000                @ +36: 48.0, samples a millisecond
    .word 0x3F000000                @ +40: 0.5, to round
db_trim:                            @ usbInGain0_1's Entry 4 string (the build writes it)
    .word 0
db_sent:                            @ the codes sent last (level 0..3, delay 4..7), 0 none
    .space 32
