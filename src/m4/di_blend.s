@ di_blend.s - DI Blend: the DI Blend knob on path A's Output block (slot 4, tools/patch_diblend.py) sets how loud the unprocessed
@ input plays under the processed sound on the Main bus. The DSP adds it (src/sharc/di_blend.asm); the level rides there inside
@ USB Input Trim as CODE_0DB + 100 * dB (CODE_OFF: Off), dB = the knob plus Output Level, so the DI follows Output Level.
@ Every parameter value the M4 sends to one node goes through SET_PARAM (a knob turn, a snapshot, a controller, a preset's load,
@ which sends each parameter of the block in turn). db_set owns its start: for path A's Output node it notes Level (index 1)
@ and the knob (index 3), then sends the code when it changed. Both go to the stock function first and its result goes back:
@ the Output node (blob 1's map 58) has 3 parameters, so the knob's send fails there (-3, nothing sent). The UI needs that
@ failure: with a result of 0 it waits for the node to confirm a value that never comes, and the knob does not turn (unit,
@ 2026-12-04). A failed Level is not noted; the knob is noted whatever the stock function says.
.syntax unified
.thumb
.equ PARAM_FIND, 0x28df35a1         @ (ctx, instance, name's Entry 3 string, &handle): an app parameter's handle, < 0 when it has none
.equ PARAM_SEND, 0x28df35e9         @ (ctx, instance, handle, &{u8 type, u32 value}): an app parameter to the DSP
.equ GET_VALUE, 0x28e1f845          @ (ID, &{type, value}): a Global Setting, < 0 when it has none
.equ TRIM_NAME, 4209                @ usbInGain0_1, USB Input Trim: a float the DSP's Level gains [99] and [105] take as it comes
.equ TRIM_ID, 3                     @ its Global Setting
.equ OUT_A, 0x2a4                   @ [ctx] + 0x150 * path + OUT_A: the path's Output node handle (dsp 0, path A; 0x28dfd34c)
.equ APP_INSTANCE, 0xac8            @ [app + APP_INSTANCE]: the app's instance, as usb_monitor.s reads it
.equ PARAM_CTX, 0xc                 @ [ctx + PARAM_CTX] + 4: the parameter context, as SET_PARAM takes it (0x28dfbcb0)
.equ LEVEL_INDEX, 1                 @ the Output node's Level (map 58: Pan 0, Level 1, select 2)
.equ KNOB_INDEX, 3                  @ the DI Blend knob (slot 4)

.thumb_func
db_set:                             @ owns SET_PARAM(ctx, node, r2, index, [sp] flag, [sp + 4] &{u8 type, u32 value}); r12 its stock
    push {r4-r8, lr}                @ the stack arguments now at sp + 24, sp + 28
    mov r4, r0
    mov r5, r1
    mov r6, r2
    mov r7, r3
    mov r8, r12
    ldr r0, [r4]
    ldr.w r0, [r0, #OUT_A]
    cmp r0, r5
    bne db_stock                    @ not path A's Output node
    cmp r7, #KNOB_INDEX
    beq db_call
    cmp r7, #LEVEL_INDEX
    bne db_stock
db_call:
    ldr r0, [sp, #24]               @ Level or the knob: the stock send first
    ldr r1, [sp, #28]
    sub sp, #8
    str r0, [sp]
    str r1, [sp, #4]
    mov r0, r4
    mov r1, r5
    mov r2, r6
    mov r3, r7
    blx r8
    add sp, #8
    mov r6, r0                      @ the stock result goes back
    cmp r7, #KNOB_INDEX
    beq db_knob
    cmp r0, #0
    blt db_done                     @ Level failed: nothing to note
    movs r7, #4                     @ db_state + 4: Level
    b db_note
db_knob:
    movs r7, #8                     @ db_state + 8: the knob, whatever the stock result (-3: the node has no fourth)
db_note:
    ldr r1, [sp, #28]
    ldr r1, [r1, #4]
    adr r2, db_state
    str r1, [r2, r7]
    mov r0, r4
    bl db_send
    mov r0, r6
db_done:
    pop {r4-r8, pc}
db_stock:
    mov r0, r4
    mov r1, r5
    mov r2, r6
    mov r3, r7
    mov r12, r8
    pop {r4-r8, lr}
    bx r12

db_send:                            @ (ctx): the code for the noted Level and knob to the DSP inside USB Input Trim, if it changed
    push {r4-r7, lr}
    sub sp, #20                     @ the value {type, value} at sp, the handle at sp + 8, the trim {type, value} at sp + 12
    adr r3, db_state
    vldr s0, [r3, #8]               @ the knob, dB
    vldr s1, [r3, #12]
    vldr s2, [r3, #32]              @ CODE_OFF
    vcmp.f32 s0, s1
    vmrs APSR_nzcv, fpscr
    bls db_send_code                @ at its bottom: Off
    vldr s1, [r3, #4]
    vadd.f32 s0, s0, s1             @ + Output Level
    vldr s1, [r3, #16]
    vcmp.f32 s0, s1
    vmrs APSR_nzcv, fpscr
    it lt
    vmovlt.f32 s0, s1               @ at least DB_MIN
    vldr s1, [r3, #20]
    vcmp.f32 s0, s1
    vmrs APSR_nzcv, fpscr
    it gt
    vmovgt.f32 s0, s1               @ at most DB_MAX
    vldr s1, [r3, #24]
    vldr s2, [r3, #28]
    vmla.f32 s2, s0, s1             @ CODE_0DB + CODE_STEP * dB
db_send_code:
    vmov r7, s2
    ldr r1, [r3]
    cmp r7, r1
    beq db_send_done                @ the DSP has it
    ldr r4, [r0, #PARAM_CTX]
    adds r4, #4
    ldr r5, [r0]
    ldr.w r5, [r5, #APP_INSTANCE]
    mov r0, r4
    mov r1, r5
    movw r2, #TRIM_NAME
    add r3, sp, #8
    ldr r6, =PARAM_FIND
    blx r6                          @ looked up each time: a rebuilt app gets new handles
    cmp r0, #0
    blt db_send_done
    movs r0, #TRIM_ID
    add r1, sp, #12
    ldr r6, =GET_VALUE
    blx r6
    cmp r0, #0
    it lt
    movlt r0, #0
    it ge
    ldrge r0, [sp, #12]
    strb r0, [sp]                   @ the trim's own type (0 with no trim stored, as usb_monitor.s sends it)
    str r7, [sp, #4]
    mov r0, r4
    mov r1, r5
    ldr r2, [sp, #8]
    mov r3, sp
    ldr r6, =PARAM_SEND
    blx r6
    cmp r0, #0
    blt db_send_done
    adr r3, db_state
    str r7, [r3]                    @ sent
db_send_done:
    add sp, #20
    pop {r4-r7, pc}

.ltorg
.balign 4
db_state:
    .word 0                         @ +0: the code last sent (0: none yet)
    .word 0x00000000                @ +4: path A's Output Level, dB (0.0)
    .word 0xC2F00000                @ +8: the DI Blend knob, dB (-120.0: Off)
    .word 0xC2EF0000                @ +12: -119.5: the knob at or below it is Off
    .word 0xC3960000                @ +16: DB_MIN, -300.0
    .word 0x42200000                @ +20: DB_MAX, 40.0
    .word 0x42C80000                @ +24: CODE_STEP, 100.0
    .word 0x47FDE800                @ +28: CODE_0DB, 130000.0
    .word 0x47C35000                @ +32: CODE_OFF, 100000.0
