@ floor_tuner.s - Helix Floor: Tuner Activation (Hold or Press) and Lock Tuner Settings (Off or On), for
@ tools/patch_floor_tuner.py; the HX Stomp's src/m4/tuner.s, with the settings in Global Settings instead of a tuner page.
@   tu_tap    in place of the TAP press's call of the tap core: in Press mode the tuner, as the stock hold of TAP opens it
@   tu_turn   over the first instruction of the tuner settings' knob handler: knob turns do nothing while locked
@   tu_press  over the first two of the tuner view's press handler: knob presses (reset to default) do nothing while locked
@   tu_text   the two settings' value texts, before the other value texts (tu_else) and the stock one
.syntax unified
.thumb

.equ ACTIVATE, 125                  @ Tuner Activation: a spare main store ID, stock bool 0..1, default 0 (Hold)
.equ LOCK, 129                      @ Lock Tuner Settings: the same, default 0 (Off)
.equ STORE, 0x284e80ac              @ the main store's records, 40 B each: the value's type at +8 (0 until the boot fills it), the value at +12
.equ PRESS, 1
.equ TAP_CORE, 0x280dd7c9           @ (): a tap of the tempo
.equ TAP_RESET, 0x280dd759          @ (): the tap's count back to none, as the stock hold of TAP does first
.equ LAYER_REQ, 0x28092b55          @ (layer): the stock hold asks for layer 6 ...
.equ VIEW_REQ, 0x28092bad           @ (view): ... and view 7, the tuner (the UI task's table, its show 0x280dea61)
.equ IS_VIEW, 0x28092921            @ (view) -> 1 while it is the active one
.equ TUNER, 7
.equ PRESS_EPILOGUE, 0x280b7a61     @ the footswitch press handler 0x280b7a04's add sp, #0x1c; pop {r4-r7, pc}
.equ REDRAW, 0x2808a061             @ (1, 1): the tuner's handlers end with it whatever they did
.equ TURN_CONT, 0x280de9d5          @ the knob handler after its ldrb.w r3, [r1, #0x3c]
.equ PRESS_CONT, 0x280de935         @ the press handler after its push {r3-r5, lr}; ldr r3, [r0, #4]
.equ TEXT_REST, 0x280941c9          @ (ID, {type, value}, out, size): a setting's value text, after its first 8 bytes
.equ OPEN, 0x3c                     @ the tuner view: shown (u8)
.equ KNOB_PRESS, 0xc                @ the press handler's events 0xc..0x11: a knob pressed (0..5: a knob turned, 6/7: page)

.macro SETTING id                   @ -> r2 the setting, 0 before the boot has filled the store; r3 scratch
    ldr r3, =STORE + 40 * \id
    ldrb r2, [r3, #8]
    cbz r2, 1f
    ldr r2, [r3, #12]
1:
.endm

.thumb_func
.global tu_tap
tu_tap:                             @ bl from the press handler's TAP case (r4 the switch, r5 the controller): r0..r3 free
    SETTING ACTIVATE
    cmp r2, #PRESS
    beq tap_tuner
    ldr r3, =TAP_CORE               @ Hold: the tap, back after the stock bl
    bx r3
tap_tuner:                          @ Press: no tap; the tuner unless it is open, then the press handler's end
    movs r0, #TUNER
    ldr r3, =IS_VIEW
    blx r3
    cbnz r0, tap_out
    ldr r3, =TAP_RESET
    blx r3
    movs r0, #6
    ldr r3, =LAYER_REQ
    blx r3
    movs r0, #TUNER
    ldr r3, =VIEW_REQ
    blx r3
tap_out:                            @ sp is the handler's own (no push since its prologue): its epilogue returns to its caller
    ldr r3, =PRESS_EPILOGUE
    bx r3

.thumb_func
.global tu_turn
tu_turn:                            @ (event, view): b.w over ldrb.w r3, [r1, #0x3c]
    SETTING LOCK
    ldrb.w r3, [r1, #OPEN]
    cbz r2, turn_stock
    cbz r3, turn_closed             @ locked: as the stock for an event it does not take
redraw:
    movs r0, #1
    movs r1, #1
    ldr r3, =REDRAW
    bx r3
turn_closed:
    bx lr
turn_stock:
    ldr r2, =TURN_CONT              @ r3 as the stock's ldrb left it
    bx r2

.thumb_func
.global tu_press
tu_press:                           @ (event, view): b.w over push {r3-r5, lr}; ldr r3, [r0, #4]
    SETTING LOCK
    cbz r2, press_stock
    ldr r3, [r0, #4]
    cmp r3, #1
    bne press_stock
    ldrb.w r3, [r1, #OPEN]
    cbz r3, press_stock
    ldrb r3, [r0, #1]
    subs r3, #KNOB_PRESS
    cmp r3, #5
    bls redraw                      @ a knob press while locked: no reset, the stock's end
press_stock:
    push {r3, r4, r5, lr}
    ldr r3, [r0, #4]
    ldr r12, =PRESS_CONT
    bx r12

.thumb_func
.global tu_text
tu_text:                            @ (ID, {type, value}, out, size) -> 0: the value text
    cmp r0, #ACTIVATE
    beq text_activate
    cmp r0, #LOCK
    beq text_lock
    ldr r12, else_text              @ another feature's value texts, which go on to the stock one
    cmp r12, #0
    it ne
    bxne r12
    push.w {r4-r9, lr}
    vpush {d8}
    ldr r12, =TEXT_REST
    bx r12
text_activate:
    adr r0, names_activate
    b text_pick
text_lock:
    adr r0, names_lock
text_pick:                          @ r0 the two names, 6 bytes each: the first one unless the value is 1
    ldr r1, [r1, #4]
    cmp r1, #1
    bne text_next
    adds r0, #6
text_next:                          @ r0 the text: at most size - 1 characters and a NUL
    subs r3, #1
    blt text_out
    ite eq
    moveq r1, #0
    ldrbne r1, [r0], #1
    strb r1, [r2], #1
    cmp r1, #0
    bne text_next
text_out:
    movs r0, #0
    bx lr

.ltorg
.balign 4
names_activate:                     @ by value, 6 bytes each
    .ascii "Hold\0\0", "Press\0"
names_lock:
    .ascii "Off\0\0\0", "On\0\0\0\0"
.balign 4
.global tu_else
tu_else:
else_text:                          @ 0, or the build writes the value-text function that was there before (Thumb)
    .word 0
.global tu_end
tu_end:
