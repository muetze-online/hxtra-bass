@ gr_probe.s - a test probe, never in a release: does the HX Stomp's own gain-reduction event reach the M4?
@ HX Edit's editor service gets one more command, CMD. Each call looks at the selected block; when it is a new one, the probe drops
@ its subscriptions and subscribes to the block's stock events GainEvent, GainEventLow, GainEventMid and GainEventHigh (Entry 3
@ strings, the names the Helix Floor's own meter subscribes to), whichever the block has. Each event's callback keeps the last
@ value (a float, dB, as the block's parameter map publishes it: op 0x28 then op 0xf) and a count. The reply is `data`, as bin32.
@ The way to a block's handle and the calls are the Floor's (0x2814e2f0, 0x2814d8f0), at their Stomp pairs (Firmware/GR-Meter Stomp
@ und Floor.md in the workshop). tools/features/gr_probe.py chains gp_register after the editor's registrations at boot.
.syntax unified
.thumb
.include "usb.inc"                  @ CMD
.include "gr_probe.inc"             @ EV_COUNT, the EVENTS macro: the event names' Entry 3 string indices
.equ SERVICE, 6
.equ REGISTER, 0x28e165f1           @ (command, {handler, check, 0}): the editor's command table
.equ NO_PARAMS, 0x28e19205
.equ WRITER, 0x28e157c9
.equ PREFIX_LEN, 0x28e157ed
.equ PREFIX, 0x28e15811
.equ PREFIX_RESET, 0x28e15835
.equ REPLY_HEAD, 0x28e15879
.equ LOCK, 0x28e24c01               @ (stream - 8)
.equ UNLOCK, 0x28e24bb1
.equ CLOCK, 0x28da6459              @ () -> µs
.equ BIN32, 0xc6
.equ SELECTED, 0x28df0281           @ (byte *) -> the selected block's ID; takes its own locks (gr_meter.s)
.equ APP_PTR, 0x28449e78            @ -> the app's model object (Floor 0x2813c554's)
.equ MLOCK, 0x28e07845              @ (0): the model's lock (Floor 0x2813e63c)
.equ MUNLOCK, 0x28e0785d            @ (0) (Floor 0x2813e654)
.equ DESC, 0x28e07329               @ (ID, desc[8]): type 6 for a block, its index (Floor 0x2813dfb8)
.equ NODEIDX, 0x28e06625            @ (app, desc, buf[0x50], &node index) (Floor 0x2813d05c)
.equ NODE, 0x28dfa865               @ (app + 0x43fc, node index, &object): a block object, kind 1 (Floor 0x2811d630)
.equ EVENT, 0x28e00781              @ (app[0x1102], handle, name, rec): the block's event record of that name (Floor 0x28125f08)
.equ SUBSCRIBE, 0x28df3615          @ (-, sub, key, callback, context) (Floor 0x281167e8)
.equ UNSUBSCRIBE, 0x28df3621        @ (-, sub) (Floor 0x281167f4)
.equ OBJ_HANDLE, 0x34               @ the block object's handle among the events' owners (Floor 0x2814e2f0: local_7c + 0x34)
.equ SLOT, 0x80                     @ a subscription's room: key 16, record 0x40, sub 0x20, then 16 spare
.equ D_BYTES, 0xd8                  @ the reply: 0x60, then KN_COUNT x {status, req + 0xc, req + 0x10} from the knob getter
.equ KN_COUNT, 10                   @ parameter indices 0..9 of the selected block's first model
.equ CTX, 0x28e0eb85                @ () -> the UI's model context (the knob drawer 0x28dbf5c4's)
.equ KNOB_GET, 0x28e11339           @ (ctx, ID, req[0x30], out[5], buf, 9): req {-2 first model, index, flag}, the value from req + 0xc

.thumb_func
gp_register:
    push {r4, lr}
    sub sp, #16
    adr.w r0, gp_cmd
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

gp_cmd:                             @ r0 the editor's stream, r1 the request -> r0 the stream's result
    push {r4-r11, lr}
    sub sp, #20
    mov r10, r0
    ldrh r9, [r1, #0xc]             @ the request's seq
    adr.w r4, data
    ldr r0, [r4, #4]
    adds r0, #1
    str r0, [r4, #4]                @ 4: calls
    add r0, sp, #8
    ldr r3, =SELECTED
    blx r3
    ldr r1, [r4, #8]
    cmp r0, r1
    beq gp_reply
    str r0, [r4, #8]                @ 8: the block subscribed for
    bl gp_drop
    bl gp_subscribe
gp_reply:
    bl gp_knobs
    ldr r3, =CLOCK
    blx r3
    str r0, [r4, #28]               @ 28: µs of this reply
    movs r0, #SERVICE
    ldr r3, =WRITER
    blx r3
    mov r5, r0
    movs r0, #SERVICE
    ldr r3, =PREFIX_LEN
    blx r3
    mov r6, r0
    movs r0, #SERVICE
    ldr r3, =PREFIX
    blx r3
    mov r7, r0
    movs r0, #SERVICE
    ldr r3, =PREFIX_RESET
    blx r3
    mov r0, r5
    mov r1, r9
    movs r2, #0
    ldr r3, =REPLY_HEAD
    blx r3
    movs r4, #D_BYTES
    movs r0, #BIN32
    strb r0, [sp]
    movs r0, #0
    strb r0, [sp, #1]
    strb r0, [sp, #2]
    strb r0, [sp, #3]
    strb r4, [sp, #4]
    ldr r0, [r5]
    ldr r3, [r5, #4]
    mov r1, sp
    movs r2, #5
    blx r3
    sub.w r0, r10, #8
    ldr r3, =LOCK
    blx r3
    movs r0, #0
    strh r0, [sp]
    movs r0, #SERVICE
    strh r0, [sp, #2]
    ldr r0, [r6]
    add r0, r4
    str r0, [sp, #4]
    mov r1, sp
    movs r2, #8
    bl gp_write
    mov r1, r7
    ldr r2, [r6]
    bl gp_write
    adr.w r1, data
    movs r2, #D_BYTES
    bl gp_write
    mov r0, r10
    movs r1, #0
    ldr r3, [r10]
    ldr r3, [r3, #0xc]
    blx r3                          @ the message is complete
    mov r4, r0
    sub.w r0, r10, #8
    ldr r3, =UNLOCK
    blx r3
    mov r0, r4
    add sp, #20
    pop {r4-r11, pc}
gp_knobs:                           @ r4 data: each parameter of the selected block through the knob drawer's getter -> data + 0x60
    push {r4-r8, lr}
    sub sp, #0x50                   @ 0 buf, 4 its length, 8 req (0x30), 0x38 out, 0x40 buf
    add.w r8, r4, #0x60
    movs r6, #0
gp_kn_each:
    add r0, sp, #8
    movs r1, #0
    movs r2, #12
gp_kn_zero:
    str r1, [r0], #4
    subs r2, #1
    bne gp_kn_zero
    mvn r0, #1
    str r0, [sp, #8]                @ -2: the first model
    str r6, [sp, #12]               @ the index in it; flag 0 at +8
    ldr r3, =CTX
    blx r3
    ldr r1, [r4, #8]
    add r2, sp, #8
    add r3, sp, #0x38
    add r5, sp, #0x40
    str r5, [sp]
    movs r5, #9
    str r5, [sp, #4]
    ldr r5, =KNOB_GET
    blx r5
    str r0, [r8], #4
    ldr r0, [sp, #0x14]
    str r0, [r8], #4
    ldr r0, [sp, #0x18]
    str r0, [r8], #4
    adds r6, #1
    cmp r6, #KN_COUNT
    blt gp_kn_each
    add sp, #0x50
    pop {r4-r8, pc}

gp_write:                           @ r1 bytes, r2 how many: to the stream, r10
    mov r0, r10
    ldr r3, [r10]
    ldr r3, [r3, #4]
    bx r3

gp_drop:                            @ every subscription off; keeps r4
    push {r4-r6, lr}
    adr.w r6, slots
    ldr r5, [r4, #20]               @ 20: subscriptions held
    movs r0, #0
    str r0, [r4, #20]
gp_drop_next:
    cbz r5, gp_drop_done
    movs r0, #0
    add.w r1, r6, #0x50             @ the sub
    ldr r3, =UNSUBSCRIBE
    blx r3
    add.w r6, r6, #SLOT
    subs r5, #1
    b gp_drop_next
gp_drop_done:
    pop {r4-r6, pc}

gp_subscribe:                       @ r4 data; [r4, #8] the selected ID -> [r4, #12] the step reached or a negative status, [r4, #16] the handle
    push {r4-r11, lr}
    sub sp, #0x6c                   @ [sp] desc, [sp, #8] node index, [sp, #12] object, [sp, #16] the 0x50 buffer
    movs r0, #1
    str r0, [r4, #12]
    ldr r5, =APP_PTR
    ldr r5, [r5]                    @ the app
    cmp r5, #0
    beq gp_sub_out
    movs r0, #0
    ldr r3, =MLOCK
    blx r3
    ldr r0, [r4, #8]
    mov r1, sp
    ldr r3, =DESC
    blx r3
    str r0, [r4, #12]
    cmp r0, #0
    blt gp_sub_unlock
    movs r0, #2
    str r0, [r4, #12]
    ldrb r0, [sp]
    cmp r0, #6
    bne gp_sub_unlock               @ not a block
    mov r0, r5
    mov r1, sp
    add r2, sp, #16
    add r3, sp, #8
    ldr r6, =NODEIDX
    blx r6
    str r0, [r4, #12]
    cmp r0, #0
    blt gp_sub_unlock
    movs r0, #3
    str r0, [r4, #12]
    add.w r0, r5, #0x4300
    adds r0, #0xfc                  @ app + 0x43fc
    ldr r1, [sp, #8]
    add r2, sp, #12
    ldr r3, =NODE
    blx r3
    str r0, [r4, #12]
    cmp r0, #0
    blt gp_sub_unlock
    movs r0, #4
    str r0, [r4, #12]
    ldr r0, [sp, #12]
    ldr r7, [r0, #OBJ_HANDLE]       @ the handle
    str r7, [r4, #16]
    ldr r0, [r0, #0x54]
    str r0, [r4, #24]               @ 24: the block's model, an Entry 3 string index
    add.w r0, r5, #0x4400
    ldr r8, [r0, #8]                @ app[0x1102]
    adr.w r9, events
    adr.w r6, slots
    mov.w r11, #EV_COUNT
gp_sub_each:
    ldrh r2, [r9], #2               @ the event's name
    mov r0, r8
    mov r1, r7
    add.w r3, r6, #0x10             @ the record
    ldr r10, =EVENT
    blx r10
    cmp r0, #0
    blt gp_sub_skip                 @ the block has no such event
    str r7, [r6]                    @ the key: handle, record + 0x10, record + 0xc's byte (Floor 0x2814e2f0, Stomp 0x28e00e18)
    ldr r0, [r6, #0x20]
    str r0, [r6, #4]
    ldrb r0, [r6, #0x1c]
    strb r0, [r6, #8]
    str r4, [sp]                    @ the callback's context, fifth argument
    movs r0, #0
    add.w r1, r6, #0x50
    mov r2, r6
    adr.w r3, gp_event
    orr r3, r3, #1
    ldr r10, =SUBSCRIBE
    blx r10
    str r0, [r6, #0x70]             @ the subscription's status
    ldr r0, [r4, #20]
    adds r0, #1
    str r0, [r4, #20]
    add.w r6, r6, #SLOT
gp_sub_skip:
    subs r11, #1
    bne gp_sub_each
    movs r0, #5
    str r0, [r4, #12]
gp_sub_unlock:
    movs r0, #0
    ldr r3, =MUNLOCK
    blx r3
gp_sub_out:
    add sp, #0x6c
    pop {r4-r11, pc}

.thumb_func
gp_event:                           @ r0 the message: +4 the event's index (1..4), +0xc its value; r1 our data
    ldr r2, [r0, #4]
    cmp r2, #4
    it hi
    movhi r2, #0
    ldr r3, [r0, #0xc]
    add.w r12, r1, r2, lsl #2
    str r3, [r12, #32]              @ 32..48: the last value of events 0..4 (0: an index out of range)
    ldr r3, [r12, #52]
    adds r3, #1
    str r3, [r12, #52]              @ 52..68: their counts
    ldr r3, [r1, #72]
    adds r3, #1
    str r3, [r1, #72]               @ 72: every callback
    str r2, [r1, #76]               @ 76: the last index
    bx lr

.ltorg
.balign 2
events:
    EVENTS
.balign 4
data:                               @ 0 'GRPB', 4 calls, 8 the block subscribed for, 12 step/status, 16 handle, 20 subscriptions,
    .ascii "GRPB"                   @ 24 model, 28 µs, 32 values[5], 52 counts[5], 72 callbacks, 76 last index, 80..95 spare
    .space D_BYTES - 4
.balign 4
slots:
    .space EV_COUNT * SLOT
