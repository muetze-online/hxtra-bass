@ floor_midi.s - the MIDI block's messages on the Helix Floor (tools/patch_floor_midi.py), the HX Stomp's src/m4/midi_block.s at the
@ Floor's addresses: 20 times a second, from the key task, every block of the current preset whose model is the MIDI block (preset
@ ID MIDI_PID) is looked at: when one turns on or off, or a preset loads with it, it sends what its knobs say on its channel (All:
@ channels 1..16): a CC with On or Off as its value, or a PC of Num on turning on. The messages go out where the Command Center's do.
@   fm_tick    the key task's loop, every 10 ms (its first call but one, the switches' scan)
@   fm_group   every event the presets' functions post (a class's one callback): {1,6} a load that worked, the same preset again too:
@              the next look sends every MIDI block's message again. {1,5} before that load, {1,7} when it failed: the preset is
@              swapped in between, and a look that found the new one's block there sent its message, the look after {1,6} once more,
@              so the looks wait from {1,5} on. {3,0x10} before HX Edit's edit-buffer write rebuilds the
@              preset, {3,0x11} after it, {3,0x12} when it failed: a lookup in between can fail at a block that stays, so the looks wait
@              and keep what they knew, and after the write only a block it changed sends
@   fm_booted  the boot sets those callbacks, after its own preset load, which no event names: the looks send nothing before it (a boot
@              after an update loads other presets to rebuild them), and the first look after it sends the boot's preset
@ Every block position is looked up after a load and once a second (RESCAN); the looks between take only the positions a MIDI
@ block held, so a preset without one costs a byte compare, and a block added is found within a second. A block just placed sends
@ nothing until it turns or a preset loads with it: its default Num 0 with On 127 would be a Bank Select (the HX Stomp's #328).
@ Each enters through an 8-byte jump over a firmware function's first instructions, which are replayed here.
.syntax unified
.thumb

.equ TICKS, 5                       @ 20 looks a second
.equ RESCAN, 20
.equ SLOTS, 40                      @ the block positions: 20 a DSP (1A, 1B, 2A, 2B in tens), in and out blocks among them
.equ KIND_CC, 3
.equ KIND_PC, 5
.equ UNKNOWN, 0xff                  @ a slot's state after a load: the block found there sends
.equ PLACED, 0xfe                   @ no MIDI block at the last look: one found there was just placed, and takes its state silently
.equ WRITING, 5 + 2 * SLOTS         @ fm_data + WRITING: 1 while a load or HX Edit's edit-buffer write rebuilds the preset
.equ SCAN_STATE, 0x28175ad8         @ the switches' scan: its running flag
.equ SCAN_REST, 0x2808b6c9
.equ GROUP_LOCK, 0x281f703c
.equ LOCK, 0x281567e1               @ (mutex): what the event post calls first
.equ GROUP_REST, 0x28105aab
.equ CALLBACKS_REST, 0x281059a9
.equ MODEL, 0x28114a1d              @ () -> the DSP model's context
.equ BLOCK, 0x28148ccd              @ (ctx, position, info[0x34]): < 0 no block; its model's preset ID at info + 1
.equ BYPASSED, 0x2813a7ed           @ (ctx, position, &u8): unwritten for an unknown block
.equ PARAM, 0x2814a835              @ (ctx, position, {-2, index, ..}, &{u8 type, u32 value}, 0, 0): < 0 on error
.equ SEND, 0x28111191               @ (port, message): to the MIDI ports the port's setting names
.equ PORT, 0x281803d0               @ the Command Center + 0x38: its MIDI port

.macro CALL fn
    ldr r12, =\fn
    blx r12
.endm

.global fm_tick, fm_group, fm_booted

.thumb_func
fm_tick:
    push {r4, lr}
    bl fm_look
    pop {r4, lr}
    push.w {r4-r9, lr}
    ldr r3, =SCAN_STATE
    sub sp, #0x14
    ldr r12, =SCAN_REST
    bx r12

.thumb_func
fm_group:                           @ (event)
    ldrh r1, [r0]
    adr.w r3, fm_data
    movw r2, #0x0601
    cmp r1, r2
    bne 1f
    ldrb r2, [r3, #3]
    adds r2, #1
    strb r2, [r3, #3]
    b 4f
1:  subw r2, r1, #0x0501            @ {1,5} -> 0, {1,7} -> 0x200
    cbz r2, 2f
    cmp.w r2, #0x200
    beq 4f
    subs r1, #3                     @ {3,0x10}..{3,0x12} -> 0x1000, 0x1100, 0x1200
    cmp.w r1, #0x1000
    beq 2f
    cmp.w r1, #0x1100
    it ne
    cmpne.w r1, #0x1200
    bne 3f
4:  movs r1, #0
    strb.w r1, [r3, #WRITING]
    b 3f
2:  movs r1, #1
    strb.w r1, [r3, #WRITING]
3:  push {r4, r5, r6, lr}
    mov r4, r0
    ldr r0, =GROUP_LOCK
    CALL LOCK
    ldr r12, =GROUP_REST
    bx r12

.thumb_func
fm_booted:                          @ (the callbacks, 0 takes them away)
    cbz r0, 1f
    adr.w r3, fm_data
    movs r1, #1
    strb r1, [r3, #4]
1:  push {r3, r4, r5, lr}
    ldr r5, =GROUP_LOCK
    mov r4, r0
    mov r0, r5
    ldr r12, =CALLBACKS_REST
    bx r12

.thumb_func
fm_look:                            @ from the key task, 100 times a second
    adr.w r0, fm_data
    ldrb r1, [r0, #4]
    cmp r1, #0
    it eq
    bxeq lr
    ldrb.w r1, [r0, #WRITING]
    cmp r1, #0
    it ne
    bxne lr                         @ no look while the preset is rebuilt
    ldrb r1, [r0]
    adds r1, #1
    cmp r1, #TICKS
    itt lo
    strblo r1, [r0]
    bxlo lr
    movs r1, #0
    strb r1, [r0]
    push {r3-r11, lr}               @ (r3 too: the stack stays 8-byte aligned for the calls)
    sub sp, #0x70                   @ +0 the bypass byte, +4 the value, +0x10 the block info (0x34), +0x50 the message (16)
    adr.w r11, fm_data
    ldrb r0, [r11, #3]              @ the loads, once: one counted after this read makes the next look send again
    ldrb r1, [r11, #2]
    cmp r0, r1
    beq fm_same
    strb r0, [r11, #2]              @ a load: every block's message again
    add.w r2, r11, #5
    movs r3, #UNKNOWN
    movs r1, #SLOTS
1:  strb r3, [r2], #1
    subs r1, #1
    bne 1b
    movs r3, #0
    strb r3, [r11, #1]              @ and every position looked at now
fm_same:
    ldrb r0, [r11, #1]              @ looks left before the next full one
    cbz r0, fm_full
    subs r0, #1
    strb r0, [r11, #1]
    movs r0, #0
    b fm_count
fm_full:
    movs r0, #RESCAN - 1
    strb r0, [r11, #1]
    movs r0, #1
fm_count:
    str r0, [sp, #0x60]             @ 1: every position this look
    movs r4, #0                     @ the block position
fm_slot:
    add.w r6, r11, #5
    add r6, r4                      @ its last state: 0 off, 1 on, UNKNOWN, PLACED; SLOTS on, 1 if a MIDI block was there
    ldr r0, [sp, #0x60]
    cbnz r0, fm_at
    ldrb.w r0, [r6, #SLOTS]
    cmp r0, #0
    beq fm_next                     @ no lookups for a preset without a MIDI block until the next full look
fm_at:
    movs r0, #UNKNOWN
    strb r0, [sp, #0x11]            @ (the lookup clears the info itself, not on every error)
    strb r0, [sp, #0x12]
    CALL MODEL
    mov r1, r4
    add r2, sp, #0x10
    CALL BLOCK
    cmp r0, #0
    blt fm_none
    ldrb r0, [sp, #0x11]
    ldrb r1, [sp, #0x12]
    orr r0, r0, r1, lsl #8
    movw r1, #MIDI_PID
    cmp r0, r1
    bne fm_none
    movs r0, #1
    strb.w r0, [r6, #SLOTS]
    movs r0, #UNKNOWN
    strb r0, [sp]
    CALL MODEL
    mov r1, r4
    mov r2, sp
    CALL BYPASSED
    ldrb r7, [sp]
    cmp r7, #UNKNOWN
    beq fm_next
    eor r7, r7, #1                  @ on: 1
    ldrb r0, [r6]
    cmp r0, r7
    beq fm_next
    cmp r0, #PLACED
    bne fm_turned
    strb r7, [r6]                   @ a block just placed: its default Num 0 with On 127 would be a Bank Select
    b fm_next
fm_turned:
    movs r1, #0
    bl fm_param
    mov r8, r0                      @ Chan
    movs r1, #1
    bl fm_param
    mov r9, r0                      @ Type: 0 CC, 1 PC
    movs r1, #2
    bl fm_param
    mov r10, r0                     @ Num
    cmp r7, #0
    ite ne
    movne r1, #3                    @ On
    moveq r1, #4                    @ Off
    bl fm_param
    and r3, r0, #0x7f               @ the value
    str r3, [sp, #4]
    and r10, r10, #0x7f
    ldrb.w r0, [r11, #WRITING]      @ a preset came in the middle of this look: the look after it sends its block's message
    cmp r0, #0
    bne fm_next
    ldrb.w r0, [r11, #3]
    ldrb.w r1, [r11, #2]
    cmp r0, r1
    bne fm_next
    strb r7, [r6]
    cmp r9, #0
    bne fm_pc
    movs r0, #KIND_CC
    b fm_kind
fm_pc:
    cmp r7, #0
    beq fm_next                     @ PC: nothing when the block turns off
    movs r0, #KIND_PC
fm_kind:
    mov r9, r0
    subs r5, r8, #1                 @ the channel, 0..15; -1: All
    cmp r5, #15
    it gt
    movgt r5, #15
    mov r8, r5
    cmp r5, #0
    itt lt
    movlt r5, #15                   @ All: channels 1..16, one message each
    movlt r8, #0
fm_ch:
    add r1, sp, #0x50
    movs r0, #0
    str r0, [r1]
    str r0, [r1, #4]
    str r0, [r1, #8]
    str r0, [r1, #12]
    strb.w r9, [r1]
    strb.w r8, [r1, #8]
    strb.w r10, [r1, #9]
    ldr r3, [sp, #4]
    strb r3, [r1, #10]
    ldr r0, =PORT
    CALL SEND
    add.w r8, r8, #1
    cmp r8, r5
    ble fm_ch
    b fm_next
fm_none:
    ldrb.w r0, [r11, #WRITING]
    cbnz r0, fm_next                @ a look that began before the write: the lookup may have failed at a block that stays
    movs r0, #PLACED                @ no MIDI block here: one that comes takes its state silently
    strb r0, [r6]
    movs r0, #0
    strb.w r0, [r6, #SLOTS]
fm_next:
    adds r4, #1
    cmp r4, #SLOTS
    blo fm_slot
    add sp, #0x70
    pop {r3-r11, pc}

@ fm_param(-, index), the block position in r4 -> the parameter as a whole number (0 when it cannot be read)
fm_param:
    push {r5, lr}
    sub sp, #0x48                   @ +0, +4 the call's stack arguments; +8 the request (0x30); +0x38 the value {type, u32}
    movs r0, #0
    add r2, sp, #8
    movs r3, #0x40
1:  subs r3, #4
    str r0, [r2, r3]
    bne 1b
    str r0, [sp]
    str r0, [sp, #4]
    mvn r0, #1                      @ -2: a parameter by its index
    str r0, [sp, #8]
    str r1, [sp, #12]
    CALL MODEL
    mov r1, r4
    add r2, sp, #8
    add r3, sp, #0x38
    CALL PARAM
    cmp r0, #0
    blt fm_param_none
    ldrb.w r0, [sp, #0x39]          @ the value, unaligned (0x28143960)
    ldrb.w r1, [sp, #0x3a]
    ldrb.w r2, [sp, #0x3b]
    ldrb.w r3, [sp, #0x3c]
    orr r0, r0, r1, lsl #8
    orr r0, r0, r2, lsl #16
    orr r0, r0, r3, lsl #24
    cmp.w r0, #0x10000
    blo fm_param_done               @ a whole number
    vmov s0, r0                     @ a float, rounded (none here is negative or over 127)
    vcvtr.u32.f32 s0, s0
    vmov r0, s0
    b fm_param_done
fm_param_none:
    movs r0, #0
fm_param_done:
    add sp, #0x48
    pop {r5, pc}

.ltorg
.align 2
fm_data:                            @ +0 the tick count, +1 looks to the next full one, +2 the loads seen, +3 the loads counted,
    .byte 0, 0, 0xff, 0, 0          @ +4 booted, +5 each position's last state, +5 + SLOTS whether a MIDI block was there, WRITING
    .space 2 * SLOTS + 1
