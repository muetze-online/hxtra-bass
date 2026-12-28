@ floor_auto_gain.s - Global Setting Auto-Gain on the Helix Floor, for tools/patch_floor_auto_gain.py: the distortions' Mix knob with
@ its auto gain (On) or without (Off, the default: the wet signal as loud as the stock block's), as src/m4/dist_xover.s on the HX
@ Stomp. There the DSP gets the setting once; the Floor has two DSPs, so the M4 sets it in every block: each auto-gain
@ distortion has a hidden parameter, the last of its model (tools/patch_dist.py AG_PARAM; 0.0 Off, its default, 1.0 On),
@ which its mixer reads.
@   ag_model  a block got its model (insert, model change, preset load, copy, undo, a rebuild: all go through MODEL, which
@             loads the model with its defaults): 1.0 while the setting is On
@   ag_set    the setting turned (the unit, HX Edit, the boot reading the saved settings): to every block
@   ag_reset  all Global Settings to their defaults (writes the store past the setter): to every block
@ Each enters through an 8-byte jump over the firmware function's start, which is replayed here, but for two: ag_set goes on to
@ floor_virtual.s, which has the setting (ag_set_else: the build writes it), and with floor_inst_level.s ag_reset comes after that
@ one's il_reset, which knows its caller by lr.
@ The setting is a virtual one, tools/floor_setting_ids.py: the build puts VIRTUAL_GET and AUTO_GAIN_SWITCH_* before this file.
.syntax unified
.thumb
.fpu fpv4-sp-d16

.equ MODEL_REST, 0x2811f2d5         @ (ctx, node, {u8 kind, u32 model, u32 model 2}): a model into a block's node, < 0 on error
.equ RESET_LOCK, 0x281567e1         @ the reset's first call, (mutex)
.equ RESET_MUTEX, 0x284e8098
.equ RESET_STORE, 0x284e80ac
.equ RESET_REST, 0x28150f07         @ (): every main store setting to its default
.equ CTX, 0x28125f99                @ () -> the DSP model's context: [+4] its tables, [+0xc] + 4 the parameter context
.equ LOCK, 0x2811d67d               @ (ctx, 8 bytes): the DSP model's lock, as the stock's locked parameter setter takes it
.equ UNLOCK, 0x2811d751             @ (ctx, the 8 bytes, result)
.equ COUNT, 0x2811672d              @ (parameter context, instance) -> its model's parameters, hidden ones included
.equ PARAM_AT, 0x28116735           @ (parameter context, instance, out 32 bytes, index): name's string at +8, slot at +0x10
.equ SEND, 0x281167bd               @ (parameter context, instance, slot, {u8 type, u32 value}): a parameter to its DSP
.equ NODES, 0x24                    @ the context's tables: the node of each handle
.equ N_NODES, 0x4c
.equ FLOAT, 3

.thumb_func
ag_model:
    push {r0, r1, r4, lr}
    bl ag_model_stock
    mov r4, r0
    cmp r0, #0
    blt ag_model_out
    bl ag_on
    cbz r0, ag_model_out            @ Off: the model's default
    mov r2, r0
    ldr r0, [sp]
    ldr r1, [sp, #4]
    bl ag_send
ag_model_out:
    mov r0, r4
    add sp, #8
    pop {r4, pc}

ag_model_stock:
    push.w {r4-r11, lr}
    mov r5, r1
    sub sp, #0xbc
    ldr r12, =MODEL_REST
    bx r12

.thumb_func
ag_set:
    push {r1, r3, r4, lr}
    bl ag_set_before
    mov r4, r0
    ldr r1, [sp]
    cmp r1, #AUTO_GAIN_SWITCH_ID
    it ne
    cmpne r1, #AUTO_GAIN_SWITCH_CONTAINER   @ its whole record: the boot, a restore over USB
    it eq
    bleq ag_all
    mov r0, r4
    add sp, #8
    pop {r4, pc}

ag_set_before:                      @ (ctx, ID, {u8 type, u32 value}, source): the Global Settings' setter, < 0 on error
    ldr.w pc, ag_set_else

.thumb_func
ag_reset:
    push {r4, lr}
    bl ag_reset_stock
    mov r4, r0
    bl ag_all
    mov r0, r4
    pop {r4, pc}

ag_reset_stock:
    push {r3-r7, lr}
    ldr r0, =RESET_MUTEX
    ldr r4, =RESET_STORE
    ldr r3, =RESET_LOCK
    blx r3
    ldr r3, =RESET_REST
    bx r3

ag_on:                              @ -> r0 1 while the setting is On, 0 Off (also before the boot has filled the store)
    VIRTUAL_GET r0, r3, AUTO_GAIN_SWITCH
    bx lr

ag_all:                             @ the setting to every block, when it is not what they have
    push.w {r4-r8, lr}
    sub sp, #8
    bl ag_on
    mov r6, r0
    adr r8, ag_sent
    ldrb r0, [r8]
    cmp r0, r6
    beq ag_all_out
    ldr r3, =CTX
    blx r3
    mov r7, r0
    cbz r0, ag_all_kept
    ldr r4, [r0, #4]
    cbz r4, ag_all_kept
    adds r4, #NODES
    movs r5, #0                     @ no node yet (the boot): nothing to lock or send
ag_all_any:
    ldr.w r0, [r4, r5, lsl #2]
    cbnz r0, ag_all_lock
    adds r5, #1
    cmp r5, #N_NODES
    bne ag_all_any
ag_all_kept:
    strb r6, [r8]
    b ag_all_out
ag_all_lock:
    mov r0, r7
    mov r1, sp
    ldr r3, =LOCK
    blx r3
    cmp r0, #0
    blt ag_all_out
    strb r6, [r8]
    movs r5, #0
ag_all_node:
    mov r0, r7
    ldr.w r1, [r4, r5, lsl #2]
    mov r2, r6
    bl ag_send
    adds r5, #1
    cmp r5, #N_NODES
    bne ag_all_node
    mov r0, r7
    mov r1, sp
    movs r2, #0
    ldr r3, =UNLOCK
    blx r3
ag_all_out:
    add sp, #8
    pop.w {r4-r8, pc}

ag_send:                            @ (ctx, node or 0, on 0 / 1): to the node's hidden parameter, if its model has one
    push {r4-r6, lr}
    sub sp, #48                     @ the value {type, value} at sp, the parameter at sp + 8
    cbz r1, ag_send_out
    ldrb r3, [r1, #5]
    cmp r3, #1                      @ a block (2 the split, 3 the join, 4 an input, 5 an output)
    bne ag_send_out
    ldrb.w r3, [r1, #0x28]          @ its kind, 0 without a model
    cbz r3, ag_send_out
    ldr r4, [r0, #0xc]
    adds r4, #4
    ldr r5, [r1, #0x34]             @ its (first) model's instance
    cbz r5, ag_send_out
    movs r3, #FLOAT
    str r3, [sp]
    cmp r2, #0
    ite ne
    movne.w r3, #0x3f800000
    moveq r3, #0
    str r3, [sp, #4]
    mov r0, r4
    mov r1, r5
    ldr r3, =COUNT
    blx r3
    subs r3, r0, #1
    blt ag_send_out
    mov r0, r4
    mov r1, r5
    add r2, sp, #8
    ldr r6, =PARAM_AT
    blx r6
    cmp r0, #0
    blt ag_send_out
    ldr r0, [sp, #16]
    ldr r1, ag_name
    cmp r0, r1
    bne ag_send_out
    mov r0, r4
    mov r1, r5
    ldr r2, [sp, #24]
    mov r3, sp
    ldr r6, =SEND
    blx r6
ag_send_out:
    add sp, #48
    pop {r4-r6, pc}

.ltorg
.balign 4
ag_name:                            @ AG_PARAM's Entry 3 string (the build writes it)
    .word 0
ag_sent:                            @ what ag_all last gave every block: 0 Off, 1 On
    .word 0
ag_set_else:                        @ the build: where the setter's jump went before (| 1)
    .word 0
