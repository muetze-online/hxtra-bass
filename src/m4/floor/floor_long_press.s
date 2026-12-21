@ floor_long_press.s - Helix Floor: Long Press, a second function on a stomp footswitch, for tools/patch_floor_long_press.py; the
@ HX Stomp's src/m4/long_press.s cut down to what the Floor has no switch of its own for. Two bindings (Global Settings > HXtra >
@ Long Press, spare IDs 61 and 62), each Off or a footswitch (FS1..FS5, FS7..FS11) with an action: Tuner, Snapshot Up/Down,
@ Preset Up/Down. A bound footswitch whose function is Stomp (2), latching, not in Customize, and whose Command Center slot is no
@ Snapshot or Looper command on Press/Hold (those have a stock hold) holds its press back: released before the stock hold event
@ (type 5, after 1 s as on the Stomp), the press is replayed through the stock handler, then the release, so its blocks toggle
@ on the release; held, the action runs and the press never reaches the stock code.
@   lp_event  in place of the footswitch handler 0x280b7fd8 in its vtable (r0 the event {-, code, -, -, u32 type}, r1 the
@             controller): codes 0x20..0x2b are footswitches 0..11 (FS1..FS12), 0x14..0x1f their touches
@   lp_text   the two settings' value texts ("Off", "FS5 SnpshtUp"), before the other value texts (lp_else) and the stock one
.syntax unified
.thumb

.equ STOCK, 0x280b7fd9              @ the footswitch handler (event, controller)
.equ STORE, 0x284e80ac              @ the main store's records, 40 B each: the value's type at +8 (0 until the boot fills it), value at +12
.equ ID1, 61                        @ the bindings: spare main store IDs, range and default from patch_floor_menu's table
.equ ID2, 62
.equ BINDINGS, 50                   @ values 1..50: (value - 1) / 5 the footswitch (FS1..FS5, FS7..FS11), (value - 1) % 5 the action
.equ ACTIONS, 5
.equ PRESS, 1
.equ RELEASE, 2
.equ HOLD, 5
.equ FS_CODE, 0x20                  @ footswitch k is code 0x20 + k, its touch 0x14 + k
.equ TOUCH_CODE, 0x14
.equ SWITCHES, 12
.equ TOUCHED, 0x77                  @ the controller: footswitch k touched at +0x77 + k (its press clears it)
.equ PRESET_BUSY, 0x97              @ the controller: the stock Preset Up/Down do nothing while it is set
.equ REFRESH, 0x69                  @ the controller: set by Preset Up/Down on a switch other than 0 and 6
.equ CUSTOMIZE, 0x8f                @ the controller: 1 while a footswitch is being customized (its hold and release are stock's)
.equ LAYOUT, 0x280928cd             @ () -> the footswitch layout: switch k's function at +4 + 2k
.equ STOMP, 2                       @ the function that toggles blocks and fires Command Center commands
.equ SWITCH_STATE, 0x280928d5       @ () -> the footswitch state
.equ MOMENTARY, 0x280be1a9          @ (state, k) -> nonzero for a momentary footswitch (its release toggles back)
.equ COMMAND_CENTER, 0x280928bd     @ () -> the Command Center; footswitch k's slot is k + 6
.equ COMMAND_TYPE, 0x280a2b6d       @ (cc, slot) -> the slot's command type
.equ COMMAND_PARAM, 0x280a2c7d      @ (cc, slot, p) -> its parameter p; 1 is Snapshot's and Looper's Behavior
.equ COMMAND_SNAPSHOT, 15
.equ COMMAND_LOOPER, 16
.equ PRESS_HOLD, 1
.equ IS_VIEW, 0x28092921            @ (view) -> 1 while it is the active one
.equ TUNER, 7
.equ TAP_RESET, 0x280dd759          @ (): the stock hold of TAP: the tap count reset, layer 6, view 7 (the tuner)
.equ LAYER_REQ, 0x28092b55
.equ VIEW_REQ, 0x28092bad
.equ SNAPSHOTS, 0x280928c5          @ () -> the snapshot object
.equ SNAPSHOT_GET, 0x280dbbc1       @ (it) -> the current snapshot 0..7
.equ SNAPSHOT_SET, 0x280db1ed       @ (it, n): as Snapshot Up/Down (press handler cases 7, 8)
.equ PRESET_GET, 0x281043d5         @ () -> the current preset 0..127
.equ PRESETS, 0x281043c1            @ () -> the preset object
.equ PRESET_SET, 0x28104485         @ (it, n): as Preset Up/Down (press handler cases 5, 6)
.equ TEXT_REST, 0x280941c9          @ (ID, {type, value}, out, size): a setting's value text, after its first 8 bytes
.equ HELD, 1                        @ state: the press held back
.equ DONE, 2                        @ state: the action ran, until the release

.macro SETTING id                   @ -> r0 the setting, 0 before the boot has filled the store; r3 scratch
    ldr r3, =STORE + 40 * \id
    ldrb r0, [r3, #8]
    cbz r0, 1f
    ldr r0, [r3, #12]
1:
.endm

.thumb_func
.global lp_event
lp_event:                           @ r0 the event, r1 the controller
    push {r4-r7, lr}
    sub sp, #12
    mov r4, r0
    mov r5, r1
    ldr r6, [r4, #4]                @ the type
    ldrb r0, [r4, #1]
    subs r7, r0, #FS_CODE           @ r7 the footswitch
    cmp r7, #SWITCHES
    bhs touch
    adr r3, state
    cmp r6, #PRESS
    beq press
    cmp r6, #HOLD
    beq hold
    cmp r6, #RELEASE
    bne pass
    ldrb r0, [r3, r7]               @ the release: a held-back press first
    movs r1, #0
    strb r1, [r3, r7]
    cmp r0, #HELD
    bne pass
    bl replay
    b pass
press:
    mov r0, r7
    bl action_of
    adr r3, state
    cmp r0, #0
    blt press_stock
    movs r0, #HELD
    strb r0, [r3, r7]
    adds r1, r5, r7
    movs r0, #0
    strb r0, [r1, #TOUCHED]         @ as the stock press clears it, so the touch's release selects nothing
    b out
press_stock:
    movs r0, #0
    strb r0, [r3, r7]
    b pass
hold:
    ldrb r0, [r3, r7]
    cmp r0, #HELD
    bne pass
    movs r0, #DONE
    strb r0, [r3, r7]
    mov r0, r7
    bl action_of
    cmp r0, #0
    blt hold_lost
    bl run
    b out
hold_lost:                          @ no action any more (the mode changed while held): the held-back press after all
    bl replay
    b out
touch:                              @ a touch hold of a footswitch held back or acted on: no "Assign block to FS?"
    adds r7, #FS_CODE - TOUCH_CODE
    cmp r7, #SWITCHES
    bhs pass
    cmp r6, #HOLD
    bne pass
    adr r3, state
    ldrb r0, [r3, r7]
    cbnz r0, out
pass:
    mov r0, r4
    mov r1, r5
    ldr r3, =STOCK
    blx r3
out:
    add sp, #12
    pop {r4-r7, pc}

replay:                             @ footswitch r7's press through the stock handler (r5 the controller); uses the caller's stack
    push {lr}
    sub sp, #12
    movs r0, #0
    str r0, [sp]
    add.w r0, r7, #FS_CODE
    strb r0, [sp, #1]
    movs r0, #PRESS
    str r0, [sp, #4]
    mov r0, sp
    mov r1, r5
    ldr r3, =STOCK
    blx r3
    add sp, #12
    pop {pc}

action_of:                          @ r0 footswitch 0..11 -> r0 its action 0..4, or -1 where the stock behaviour stays (r5 the controller)
    push {r4, r6, r7, lr}
    mov r7, r0
    SETTING ID1
    bl decode
    cmp r1, r7
    beq found
    SETTING ID2
    bl decode
    cmp r1, r7
    bne none
found:
    mov r6, r0                      @ the action
    ldrb.w r0, [r5, #CUSTOMIZE]
    cbnz r0, none
    ldr r3, =LAYOUT
    blx r3
    add.w r0, r0, r7, lsl #1
    ldrb r0, [r0, #4]
    cmp r0, #STOMP
    bne none
    ldr r3, =SWITCH_STATE
    blx r3
    mov r1, r7
    ldr r3, =MOMENTARY
    blx r3
    cbnz r0, none
    ldr r3, =COMMAND_CENTER
    blx r3
    mov r4, r0
    adds r1, r7, #6
    ldr r3, =COMMAND_TYPE
    blx r3
    cmp r0, #COMMAND_SNAPSHOT
    beq behavior
    cmp r0, #COMMAND_LOOPER
    bne act
behavior:                           @ Snapshot or Looper: on Press/Hold its stock hold runs the Release side
    mov r0, r4
    adds r1, r7, #6
    movs r2, #1
    ldr r3, =COMMAND_PARAM
    blx r3
    cmp r0, #PRESS_HOLD
    beq none
act:
    mov r0, r6
    pop {r4, r6, r7, pc}
none:
    mov.w r0, #-1
    pop {r4, r6, r7, pc}

decode:                             @ r0 a binding's value -> r0 its action, r1 its footswitch 0..11, or r1 -1 (Off); uses r2
    subs r0, #1
    cmp r0, #BINDINGS
    bhs decode_off
    movs r2, #ACTIONS
    udiv r1, r0, r2
    mls r0, r1, r2, r0
    cmp r1, #5                      @ FS7..FS11 after FS1..FS5: past MODE (switch 5)
    it hs
    addhs r1, #1
    bx lr
decode_off:
    mov.w r1, #-1
    bx lr

run:                                @ r0 action 0..4 for footswitch r7 (r5 the controller)
    push {r4, lr}
    cbz r0, run_tuner
    subs r0, #1
    cmp r0, #2
    blo run_snapshot
    subs r0, #2
    b run_preset
run_tuner:                          @ as the stock hold of TAP, unless the tuner is open
    movs r0, #TUNER
    ldr r3, =IS_VIEW
    blx r3
    cbnz r0, run_out
    ldr r3, =TAP_RESET
    blx r3
    movs r0, #6
    ldr r3, =LAYER_REQ
    blx r3
    movs r0, #TUNER
    ldr r3, =VIEW_REQ
    blx r3
run_out:
    pop {r4, pc}
run_snapshot:                       @ r0 0 up, 1 down: 0..7 round, as the stock cases 7 and 8
    mov r4, r0
    ldr r3, =SNAPSHOTS
    blx r3
    ldr r3, =SNAPSHOT_GET
    blx r3
    cbnz r4, snapshot_down
    adds r4, r0, #1
    cmp r4, #7
    it hi
    movhi r4, #0
    b snapshot_set
snapshot_down:
    subs r4, r0, #1
    it lo
    movlo r4, #7
snapshot_set:
    ldr r3, =SNAPSHOTS
    blx r3
    mov r1, r4
    ldr r3, =SNAPSHOT_SET
    blx r3
    pop {r4, pc}
run_preset:                         @ r0 0 up, 1 down: 0..127 round, as the stock cases 5 and 6
    ldrb.w r1, [r5, #PRESET_BUSY]
    cmp r1, #0
    bne run_out
    mov r4, r0
    ldr r3, =PRESET_GET
    blx r3
    cbnz r4, preset_down
    adds r4, r0, #1
    cmp r4, #127
    it hi
    movhi r4, #0
    b preset_set
preset_down:
    subs r4, r0, #1
    it lo
    movlo r4, #127
preset_set:
    cbz r7, preset_go               @ switches 0 and 6 (the Up/Down pair's places) leave it, as the stock
    cmp r7, #6
    beq preset_go
    movs r0, #1
    strb.w r0, [r5, #REFRESH]
preset_go:
    ldr r3, =PRESETS
    blx r3
    mov r1, r4
    ldr r3, =PRESET_SET
    blx r3
    pop {r4, pc}

.thumb_func
.global lp_text
lp_text:                            @ (ID, {type, value}, out, size) -> 0: the value text
    cmp r0, #ID1
    beq text_ours
    cmp r0, #ID2
    beq text_ours
    ldr r12, else_text              @ another feature's value texts, which go on to the stock one
    cmp r12, #0
    it ne
    bxne r12
    push.w {r4-r9, lr}
    vpush {d8}
    ldr r12, =TEXT_REST
    bx r12
text_ours:                          @ "Off", or "FS" the number, a space, the action
    push {r4, r5, lr}
    mov r4, r2                      @ out
    subs r5, r3, #1                 @ characters left for text
    blt text_done
    ldr r0, [r1, #4]
    bl decode
    cmp r1, #0
    bge text_binding
    adr r0, name_off
    bl put
    b text_end
text_binding:
    mov r2, r0                      @ the action
    adr r0, name_fs
    push {r1, r2}
    bl put
    pop {r1, r2}
    adds r1, #1                     @ the footswitch's number 1..11
    cmp r1, #10
    blo text_digit
    movs r0, #'1'
    bl put_char
    subs r1, #10
text_digit:
    add.w r0, r1, #'0'
    push {r2}
    bl put_char
    movs r0, #' '
    bl put_char
    pop {r2}
    adr r0, names
    add.w r2, r2, r2, lsl #1
    add.w r0, r0, r2, lsl #2        @ 12 bytes a name
    bl put
text_end:
    movs r0, #0
    strb r0, [r4]
text_done:
    movs r0, #0
    pop {r4, r5, pc}

put:                                @ the string at r0 to r4 while r5 > 0; uses r3
    ldrb r3, [r0], #1
    cbz r3, put_out
    cbz r5, put_out
    strb r3, [r4], #1
    subs r5, #1
    b put
put_out:
    bx lr

put_char:                           @ r0 a character to r4 while r5 > 0
    cbz r5, 1f
    strb r0, [r4], #1
    subs r5, #1
1:  bx lr

.ltorg
.balign 4
name_off:
    .asciz "Off"
name_fs:
    .asciz "FS"
.balign 4
names:                              @ by action, 12 bytes each, as the stock's Stomp footswitch lists name them
    .ascii "Tuner\0\0\0\0\0\0\0", "SnpshtUp\0\0\0\0", "SnpshtDn\0\0\0\0", "PresetUp\0\0\0\0", "PresetDn\0\0\0\0"
state:                              @ per footswitch 0..11: 0, HELD or DONE
    .space SWITCHES
.balign 4
.global lp_else
lp_else:
else_text:                          @ 0, or the build writes the value-text function that was there before (Thumb)
    .word 0
.global lp_end
lp_end:
