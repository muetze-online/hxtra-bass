@ floor_long_press.s - Helix Floor: Long Press, for tools/patch_floor_long_press.py; the HX Stomp's src/m4/long_press.s,
@ hold_blink.inc and hold_time.inc on the Floor's firmware. A footswitch FS1..FS5, FS7..FS11 with a Hold action set, whose
@ function is Stomp, latching, not in Customize, without a looper and without a Command Center command that acts on the press or
@ has a hold of its own (Tap; Snapshot or Looper on Press/Hold) acts on release when tapped (its press is held back and replayed)
@ and runs the action when held for Hold Time: the tuner, a press of a virtual footswitch FS13..FS17, or one of their functions
@ directly. FS13..FS17 run their Function: as Stomp they toggle the blocks assigned to MIDI CC 20..24 (Bypass Assign > MIDI In,
@ where they read FS13..FS17 under the label FootswIn). MIDI CC 20..24 press them once per message, whatever the value.
@ The build puts lines before this file: ID_HOLD, ID_FUNCTION, ID_TIME, the virtual settings' first IDs.
@ Entries (tools/patch_floor_long_press.py's HOOKS, but the first):
@   lp_event      the footswitch handler's vtable word (r0 the event {-, code, -, -, u32 type}, r1 the controller)
@   lp_hold_tick  the footswitch loop's load of its hold limit into r9, every 10 ms: Hold Time, and the end of a blink
@   lp_midi_cc    the MIDI receive's drive of a CC's assignments (r0 controllers, r1 0x12, r2 the CC, r3 the value / 127.0)
@   lp_presses    the UI task's test of the view for a press from MIDI (r4 its code): our codes are FS13..FS17
@   lp_cc_text    the itoa that puts a CC's digits after "CC" (r0 the CC, r1 the digits, at the buffer + 2)
@   lp_label      Bypass Assign's label of its MIDI In knob (r0 the knob, r1 the text, r5 the MIDI In node or 0)
.syntax unified
.thumb

.equ STOCK, 0x280b7fd9              @ the footswitch handler (event, controller)
.equ PRESS, 1
.equ RELEASE, 2
.equ HOLD, 5
.equ FS_CODE, 0x20                  @ footswitch k is code 0x20 + k (0x2c the toe switch), its touch 0x14 + k
.equ TOUCH_CODE, 0x14
.equ SWITCHES, 12
.equ MODE, 5                        @ the switches without a Hold setting
.equ TAP, 11
.equ PRESSED, 0x6b                  @ the controller: footswitch k pressed at +0x6b + k
.equ TOUCHED, 0x77                  @ ... touched at +0x77 + k (its press clears it)
.equ CUSTOMIZE, 0x8f                @ ... 1 while a footswitch is being customized (its hold and release are stock's)
.equ PRESET_BUSY, 0x97              @ ... the stock Preset Up/Down do nothing while it is set
.equ REFRESH, 0x69                  @ ... set by Preset Up/Down on a switch other than 0 and 6
.equ BANK_UP_HELD, 0x99             @ ... cleared by the stock Bank Up, +0x9a by Bank Down
.equ EXP, 0x41                      @ ... 0, or the pedal EXP 1/EXP 2 that is on, 1 or 2; +0x66 cleared before it is set
.equ EXP_HELD, 0x66
.equ LAYOUT, 0x280928cd             @ () -> the footswitch layout: switch k's function at +4 + 2k
.equ STOMP, 2                       @ the function that toggles blocks and fires Command Center commands
.equ SWITCH_STATE, 0x280928d5       @ () -> the footswitch state; footswitch k's list of blocks at +0x20 * (k + 1)
.equ MOMENTARY, 0x280be1a9          @ (state, k) -> nonzero for a momentary footswitch (its release toggles back)
.equ COMMAND_CENTER, 0x280928bd     @ () -> the Command Center; footswitch k's slot is k + 6
.equ COMMAND_TYPE, 0x280a2b6d       @ (cc, slot) -> the slot's command type
.equ COMMAND_PARAM, 0x280a2c7d      @ (cc, slot, p) -> its parameter p; 1 is Snapshot's and Looper's Behavior
.equ COMMAND_TAP, 9
.equ COMMAND_SNAPSHOT, 15
.equ COMMAND_LOOPER, 16
.equ PRESS_HOLD, 1
.equ WIDGET_LOCK, 0x2808ee39        @ () the lock the stock press walks a footswitch's blocks under
.equ WIDGET_UNLOCK, 0x2808ee45
.equ MEMSET, 0x28155f35             @ (at, byte, n)
.equ TONE, 0x28114a1d               @ () -> the tone
.equ BLOCK_INFO, 0x28148ccd         @ (tone, block, out) -> negative without it; the preset model ID at out + 1
.equ INFO_SIZE, 0x34
.equ IS_LOOPER, 0x280c677d          @ (preset ID) -> 1 for the 1 Switch Looper
.equ IS_SHUFFLING, 0x280c678d       @ ... for the Shuffling Looper
.equ BYPASSED, 0x2813a7ed           @ (tone, block, &bypassed): leaves it for no block
.equ IS_VIEW, 0x2809290d            @ (view) -> 1 while it is the current one
.equ VIEW_REQ, 0x28092b55           @ (view), (panel): the UI task switches to it
.equ PANEL_REQ, 0x28092bad
.equ HOME, 0                        @ views; the panels are the next number
.equ TUNER, 6
.equ GLOBAL_EQ, 7
.equ TUNER_TOGGLE, 0x28092ded       @ () the tuner opened or closed, as MIDI CC 68 does
.equ TAP_RESET, 0x280dd759          @ (): the stock hold of TAP: the tap count reset, then the tuner
.equ SNAPSHOTS, 0x280928c5          @ () -> the snapshot object
.equ SNAPSHOT_GET, 0x280dbbc1       @ (it) -> the current snapshot 0..7
.equ SNAPSHOT_SET, 0x280db1ed       @ (it, n): as Snapshot Up/Down (press handler cases 7, 8)
.equ PRESET_GET, 0x281043d5         @ () -> the current preset 0..127
.equ PRESETS, 0x281043c1            @ () -> the preset object
.equ PRESET_SET, 0x28104485         @ (it, n): as Preset Up/Down (press handler cases 5, 6)
.equ BANK_UP, 0x280b6851            @ (controller): the stock cases 3 and 4
.equ BANK_DOWN, 0x280b6c79
.equ EXP_SET, 0x280b4e45            @ (controller, 1 or 2): the toe switch's
.equ MODE_CASE, 0x280b7b95          @ the press handler's FS Mode case, in its frame: r4 the switch, r5 the controller; acts unpressed
.equ CONTROLLERS, 0x280928ad        @ () -> the parameter controllers; +4 their lock, 64 nodes of 0x48 bytes from +0x14c
.equ LOCK, 0x281567e1
.equ UNLOCK, 0x281569f9
.equ NODES, 0x14c
.equ CONTROL, 0x280a7951            @ (controllers, controller, cc, value): drives the assignments on a CC
.equ MIDI_CC, 0x12                  @ the MIDI CC controller
.equ VIRTUAL_CC, 20                 @ FS13's MIDI CC
.equ VIRTUALS, 5
.equ UI_BUSY, 0x28093019            @ () -> nonzero while a preset loads: the stock drops its footswitch CCs' presses then
.equ CRIT_ENTER, 0x28156b01         @ () -> the state CRIT_EXIT takes back
.equ CRIT_EXIT, 0x28156959
.equ PRESSES, 0x281b8780            @ the presses from MIDI for the UI task: 32 of {code, value}; the index of the next at PRESSES_AT
.equ PRESSES_AT, 0x281b87c1
.equ POST, 0x28092fad               @ (item): the UI task runs it; PRESSES_ITEM reads PRESSES
.equ PRESSES_ITEM, 0x281b8854
.equ PRESSES_NEXT, 0x280c7aed       @ ... where it goes on to the next one
.equ OUR_CODE, 0x30                 @ FS13's code in PRESSES; the stock's end at 0x2c
.equ CONTROLLER, 0x28092845         @ () -> the controller lp_event gets
.equ LISTENERS, 0x28175a08          @ the lock around the footswitch handler
.equ LISTENERS_TAKE, 0x28156759
.equ LISTENERS_GIVE, 0x28156981
.equ GET, 0x28150829                @ (setting, {type, value}): the engine of tools/patch_floor_virtual.py answers it for ours
.equ ITOA, 0x28156971               @ (value, out)
.equ LABEL, 0x280cd805              @ (knob, text): a knob's label
.equ LEDS, 0x281751c0               @ footswitch k's ring, 12 bytes: mode at +1, period in ms at +4
.equ LED_LIT, 2                     @ its modes there
.equ LED_BLINK, 6
.equ LED_MODE_SET, 0x2808a1d9       @ (k, 0 off, 1 lit, 2 blinking)
.equ LED_PERIOD_SET, 0x2808a131     @ (k, ms)
.equ CLOCK, 0x28156d11              @ () -> us
.equ BLINK_PERIOD, 240
.equ B_START, 4                     @ behind hold_us: when the blink began
.equ B_WAS, 8                       @ ... the ring's period before it
.equ B_ON, 12
.equ B_LED, 13
.equ BLINK_US, 600000
.equ HELD, 1                        @ state: the press held back
.equ DONE, 2                        @ state: the action ran, until the release
@ FS13..FS17 Function's values
.equ F_TUNER, 0
.equ F_STOMP, 1
.equ F_EXP, 9
.equ F_GLOBAL_EQ, 10
@ Hold's values: 0 Off, 1 Tuner, 2..6 FS13..FS17, 7..11 Function's 4..8, 12 its Global EQ
.equ H_VIRTUAL, 2
.equ H_DIRECT, 7
.equ H_LAST, 12

.macro CALL fn
    ldr r3, =\fn
    blx r3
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
    bhi touch
    cmp r6, #PRESS                  @ every hold starts with its press, so the loop has Hold Time in time
    it eq
    bleq hold_read
    cmp r7, #SWITCHES
    beq pass                        @ the toe switch
    adr.w r3, state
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
    bl still_stomp
    beq pass                        @ the mode changed while held: only the release goes on, as after a hold
    bl replay
    b pass
press:
    bl action_of
    adr.w r3, state
    cbz r0, press_stock
    movs r0, #HELD
    strb r0, [r3, r7]
    adds r1, r5, r7
    movs r0, #0
    strb.w r0, [r1, #TOUCHED]       @ as the stock press clears it, so the touch's release selects nothing
    b out
press_stock:
    strb r0, [r3, r7]
    b pass
hold:
    ldrb r0, [r3, r7]
    cmp r0, #HELD
    bne pass
    movs r0, #DONE
    strb r0, [r3, r7]
    bl action_of
    cbz r0, hold_lost
    bl run
    cbz r0, out
    bl blink_start
    b out
hold_lost:                          @ no action any more (its command or block changed while held): the held-back press after all
    bl still_stomp
    beq out                         @ in another mode it would be a press of what the footswitch does there: a preset, a bank
    bl replay
    b out
touch:                              @ a touch hold of a footswitch held back or acted on: no "Assign block to FS?"
    adds r7, #FS_CODE - TOUCH_CODE
    cmp r7, #SWITCHES
    bhs pass
    cmp r6, #HOLD
    bne pass
    adr.w r3, state
    ldrb r0, [r3, r7]
    cbnz r0, out
pass:
    mov r0, r4
    mov r1, r5
    CALL STOCK
out:
    add sp, #12
    pop {r4-r7, pc}

still_stomp:                        @ Z set where footswitch r7 is no Stomp footswitch now, or in Customize (r5 the controller): its held-back press is dropped
    push {r3, lr}
    CALL LAYOUT
    add.w r0, r0, r7, lsl #1
    ldrb r0, [r0, #4]
    subs r0, #STOMP
    clz r0, r0
    lsrs r0, r0, #5                 @ 1 for Stomp
    ldrb.w r1, [r5, #CUSTOMIZE]
    cbz r1, 1f
    movs r0, #0
1:  cmp r0, #0
    pop {r3, pc}

replay:                             @ footswitch r7's press through the stock handler (r5 the controller)
    push {lr}
    sub sp, #12
    movs r0, #0
    str r0, [sp]
    add.w r0, r7, #FS_CODE
    strb.w r0, [sp, #1]
    movs r0, #PRESS
    str r0, [sp, #4]
    mov r0, sp
    mov r1, r5
    CALL STOCK
    add sp, #12
    pop {pc}

setting:                            @ r0 a setting's ID -> r0 its value
    push {r4, lr}
    sub sp, #8
    movs r4, #0
    str r4, [sp, #4]
    mov r1, sp
    CALL GET
    ldr r0, [sp, #4]
    add sp, #8
    pop {r4, pc}

action_of:                          @ r7 footswitch 0..11 -> r0 its Hold setting, or 0 where the stock behaviour stays (r5 the controller)
    push {r4, r6, r7, lr}
    cmp r7, #TAP
    beq none
    mov r0, r7
    cmp r7, #MODE
    beq none
    it hi
    subhi r0, #1
    adds r0, #ID_HOLD
    bl setting
    movs r6, r0
    beq none
    ldrb.w r0, [r5, #CUSTOMIZE]
    cbnz r0, none
    CALL LAYOUT
    add.w r0, r0, r7, lsl #1
    ldrb r0, [r0, #4]
    cmp r0, #STOMP
    bne none
    CALL SWITCH_STATE
    mov r1, r7
    CALL MOMENTARY
    cbnz r0, none
    CALL COMMAND_CENTER
    mov r4, r0
    adds r1, r7, #6
    CALL COMMAND_TYPE
    cmp r0, #COMMAND_TAP            @ it taps on the press, as TAP does
    beq none
    cmp r0, #COMMAND_SNAPSHOT
    beq behavior
    cmp r0, #COMMAND_LOOPER
    bne blocks
behavior:                           @ Snapshot or Looper: on Press/Hold its stock hold runs the Release side
    mov r0, r4
    adds r1, r7, #6
    movs r2, #1
    CALL COMMAND_PARAM
    cmp r0, #PRESS_HOLD
    beq none
blocks:
    bl hosts_looper
    cbnz r0, none
    mov r0, r6
    pop {r4, r6, r7, pc}
none:
    movs r0, #0
    pop {r4, r6, r7, pc}

hosts_looper:                       @ r7 footswitch 0..11 -> r0 1 with a looper among its blocks: it latches on the press, and has a hold
    push {r4-r7, lr}
    sub sp, #INFO_SIZE
    movs r4, #0
    CALL WIDGET_LOCK
    CALL SWITCH_STATE
    add.w r6, r0, r7, lsl #5
    adds r6, #0x20
    mov r5, r6
walk:
    ldr r5, [r5]
    cmp r5, r6
    beq walked
    ldrb r0, [r5, #9]
    cmp r0, #1                      @ a block's node
    bne walk
    mov r0, sp
    movs r1, #0
    movs r2, #INFO_SIZE
    CALL MEMSET
    CALL TONE
    ldr r1, [r5, #0xc]
    mov r2, sp
    CALL BLOCK_INFO
    cmp r0, #0
    blt walk
    ldrh.w r0, [sp, #1]
    CALL IS_LOOPER
    cbnz r0, looper
    ldrh.w r0, [sp, #1]
    CALL IS_SHUFFLING
    cmp r0, #0
    beq walk
looper:
    movs r4, #1
walked:
    CALL WIDGET_UNLOCK
    mov r0, r4
    add sp, #INFO_SIZE
    pop {r4-r7, pc}

run:                                @ r0 a Hold value 1..12, for footswitch r7 (r5 the controller) -> r0 1 to blink
    cmp r0, #H_VIRTUAL
    blo run_tuner
    cmp r0, #H_LAST
    it eq
    moveq r0, #F_GLOBAL_EQ + 3
    subs r0, #3
    cmp r0, #H_DIRECT - 3
    bge run_function
    adds r0, #3 - H_VIRTUAL

virtual_press:                      @ r0 virtual footswitch 0..4: its function
    push {r4, lr}
    mov r4, r0
    adds r0, #ID_FUNCTION
    bl setting
    mov r1, r4
    pop.w {r4, lr}

run_function:                       @ r0 a Function value, r1 the virtual footswitch whose CC Stomp and TogglEXP toggle, for footswitch
    cmp r0, #F_GLOBAL_EQ            @ r7 (r5 the controller) -> r0 1 to blink
    bhi run_nothing
    push {r4, lr}
    mov r4, r1
    tbb [pc, r0]
functions:
    .byte (f_tuner - functions) / 2, (f_stomp - functions) / 2, (f_bank_up - functions) / 2, (f_bank_down - functions) / 2
    .byte (f_preset - functions) / 2, (f_preset - functions) / 2, (f_snapshot - functions) / 2, (f_snapshot - functions) / 2
    .byte (f_mode - functions) / 2, (f_exp - functions) / 2, (f_global_eq - functions) / 2, 0
f_tuner:                            @ its screen says the hold landed
    bl run_tuner
    pop {r4, pc}
f_bank_up:
    movs r0, #0
    strb.w r0, [r5, #BANK_UP_HELD]
    mov r0, r5
    CALL BANK_UP
    b f_out
f_bank_down:
    movs r0, #0
    strb.w r0, [r5, #BANK_UP_HELD + 1]
    mov r0, r5
    CALL BANK_DOWN
    b f_out
f_preset:
    subs r0, #4
    bl run_preset
    b f_out
f_snapshot:
    subs r0, #6
    bl run_snapshot
    b f_out
f_mode:
    bl run_mode
    b f_out
f_global_eq:
    bl run_global_eq
    b f_out
f_exp:
    ldrb.w r1, [r5, #EXP]
    cbz r1, f_stomp
    movs r0, #0
    strb.w r0, [r5, #EXP_HELD]
    cmp r1, #1
    ite eq
    moveq r1, #2
    movne r1, #1
    mov r0, r5
    CALL EXP_SET
f_stomp:
    mov r0, r4
    bl toggle_cc
f_out:
    movs r0, #1
    pop {r4, pc}
run_nothing:
    movs r0, #0
    bx lr

run_tuner:                          @ as the stock hold of TAP, unless the tuner is open -> r0 0
    push {r4, lr}
    movs r0, #TUNER
    CALL IS_VIEW
    cbnz r0, run_tuner_out
    CALL TAP_RESET
    movs r0, #TUNER
    bl show
run_tuner_out:
    movs r0, #0
    pop {r4, pc}

run_global_eq:                      @ opened, or closed to the Home screen; not from the tuner, which a view request would not close
    push {r4, lr}
    movs r0, #TUNER
    CALL IS_VIEW
    cbnz r0, run_global_eq_out
    movs r0, #GLOBAL_EQ
    CALL IS_VIEW
    cmp r0, #0
    ite eq
    moveq r0, #GLOBAL_EQ
    movne r0, #HOME
    bl show
run_global_eq_out:
    pop {r4, pc}

show:                               @ r0 a view, its panel the next number
    push {r4, lr}
    mov r4, r0
    CALL VIEW_REQ
    adds r0, r4, #1
    CALL PANEL_REQ
    pop {r4, pc}

run_mode:                           @ the stock's FS Mode case for the MODE switch, which it takes for released
    push {r4, r5, r6, lr}
    ldrb.w r6, [r5, #PRESSED + MODE]
    movs r0, #0
    strb.w r0, [r5, #PRESSED + MODE]
    bl mode_case
    strb.w r6, [r5, #PRESSED + MODE]
    pop {r4, r5, r6, pc}
mode_case:
    push {r4-r7, lr}                @ the press handler's own frame, which its exits pop
    sub sp, #0x1c
    movs r4, #MODE
    movs r6, #MODE * 2
    ldr r3, =MODE_CASE
    bx r3

run_snapshot:                       @ r0 0 up, 1 down: 0..7 round, as the stock cases 7 and 8
    push {r4, lr}
    mov r4, r0
    CALL SNAPSHOTS
    CALL SNAPSHOT_GET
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
    CALL SNAPSHOTS
    mov r1, r4
    CALL SNAPSHOT_SET
    pop {r4, pc}

run_preset:                         @ r0 0 up, 1 down: 0..127 round, as the stock cases 5 and 6
    push {r4, lr}
    ldrb.w r1, [r5, #PRESET_BUSY]
    cbnz r1, preset_out
    mov r4, r0
    CALL PRESET_GET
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
    CALL PRESETS
    mov r1, r4
    CALL PRESET_SET
preset_out:
    pop {r4, pc}

toggle_cc:                          @ r0 virtual footswitch 0..4: its blocks on MIDI CC 20 + r0 go to the opposite of the first one's state
    push {r4-r8, lr}
    sub sp, #8                      @ 0 the bypass the getter writes
    mov r8, r0
    add.w r4, r0, #VIRTUAL_CC
    CALL CONTROLLERS
    mov r5, r0
    adds r0, r5, #4
    CALL LOCK
    mvn r6, #0                      @ the first block on the CC, -1 for none
    add.w r3, r5, #NODES
    movs r2, #64
scan:
    ldrb.w r1, [r3, #0x44]
    cmp r1, #0x40                   @ a free node
    beq scan_next
    ldrb.w r1, [r3, #0x28]
    cmp r1, #2                      @ a bypass assignment
    bne scan_next
    ldrb r1, [r3, #0x10]
    cmp r1, #MIDI_CC
    bne scan_next
    ldr r1, [r3, #0x14]
    cmp r1, r4
    bne scan_next
    ldr r6, [r3, #0x2c]
    b scanned
scan_next:
    adds r3, #0x48
    subs r2, #1
    bne scan
scanned:
    adds r0, r5, #4
    CALL UNLOCK
    movs r7, #0xff
    strb.w r7, [sp]
    adds r0, r6, #1
    beq stateless
    CALL TONE
    mov r1, r6
    mov r2, sp
    CALL BYPASSED
    ldrb.w r7, [sp]
stateless:
    adr.w r3, latched
    cmp r7, #0xff
    bne stated
    ldrb.w r7, [r3, r8]             @ no block to read: the last state sent, flipped
    eor r7, r7, #1
stated:
    strb.w r7, [r3, r8]             @ r7 1: they are bypassed, so turn them on
    mov r0, r5
    movs r1, #MIDI_CC
    mov r2, r4
    movs r3, #0
    cmp r7, #0
    it ne
    movtne r3, #0x3f80              @ 1.0f: on, as the stock MIDI receive sends CC values / 127.0
    ldr.w r12, =CONTROL
    blx r12
    add sp, #8
    pop {r4-r8, pc}

.ltorg

.thumb_func
.global lp_midi_cc
lp_midi_cc:                         @ CC 20..24: a press for the UI task, then the CC's assignments by its value unless Stomp and
    sub.w r12, r2, #VIRTUAL_CC      @ TogglEXP toggle them on the press
    cmp.w r12, #VIRTUALS
    bhs midi_drive
    push {r0-r6, lr}
    mov r4, r12
    CALL UI_BUSY
    cbnz r0, midi_posted
    CALL CRIT_ENTER
    ldr r1, =PRESSES_AT
    ldr r3, =PRESSES
    ldrb r2, [r1]
    add.w r3, r3, r2, lsl #1
    add.w r5, r4, #OUR_CODE
    strb r5, [r3]
    movs r5, #127
    strb r5, [r3, #1]
    adds r2, #1
    cmp r2, #0x1f
    it hi
    movhi r2, #0
    strb r2, [r1]
    CALL CRIT_EXIT
    ldr r0, =PRESSES_ITEM
    CALL POST
midi_posted:
    add.w r0, r4, #ID_FUNCTION
    bl setting
    cmp r0, #F_STOMP
    it ne
    cmpne r0, #F_EXP
    pop {r0-r6, lr}
    it eq
    bxeq lr
midi_drive:
    ldr.w r12, =CONTROL
    bx r12

.thumb_func
.global lp_presses
lp_presses:                         @ r0 the tuner's view, r4 the press's code
    cmp r4, #OUR_CODE
    bhs press_ours
    ldr r3, =IS_VIEW
    bx r3
press_ours:                         @ under the listeners' lock, as the footswitch handler runs; Tuner also closes what it opens
    push {r4-r7}
    subs r4, #OUR_CODE
    ldr r0, =LISTENERS
    CALL LISTENERS_TAKE
    CALL CONTROLLER
    mov r5, r0
    movs r7, #0
    cmp r4, #VIRTUALS
    bhs press_done
    add.w r0, r4, #ID_FUNCTION
    bl setting
    cbz r0, press_tuner
    mov r1, r4
    bl run_function
    b press_done
press_tuner:
    CALL TUNER_TOGGLE
press_done:
    ldr r0, =LISTENERS
    CALL LISTENERS_GIVE
    pop {r4-r7}
    ldr r3, =PRESSES_NEXT
    bx r3

.thumb_func
.global lp_cc_text
lp_cc_text:                         @ CC 20..24 read FS13..FS17
    push {r0, r1, r4, lr}
    CALL ITOA
    pop {r0, r1, r4, lr}
    subs r0, #VIRTUAL_CC
    cmp r0, #VIRTUALS
    bhs cc_text_out
    ldr r2, =0x31005346             @ "FS", and the 1
    strh r2, [r1, #-2]
    lsrs r2, r2, #24
    strb r2, [r1]
    adds r0, #'3'
    strb r0, [r1, #1]
    movs r0, #0
    strb r0, [r1, #2]
cc_text_out:
    bx lr

.thumb_func
.global lp_label
lp_label:                           @ with CC 20..24 "FootswIn"
    cbz r5, label_stock
    ldr r3, [r5, #0x14]
    subs r3, #VIRTUAL_CC
    cmp r3, #VIRTUALS
    it lo
    adrlo r1, footsw_in
label_stock:
    ldr r3, =LABEL
    bx r3

.thumb_func
.global lp_hold_tick
lp_hold_tick:                       @ -> r9 the hold's time in us, less 1; r0-r3, r12, lr are free there
    adr.w r3, hold_us
    ldr.w r9, [r3]
    ldrb r0, [r3, #B_ON]
    cbnz r0, blink_tick
    bx lr

hold_read:                          @ Hold Time noted for lp_hold_tick; keeps r4-r7
    push {r4, lr}
    movs r0, #ID_TIME
    bl setting
    adr.w r1, hold_times
    ldr.w r0, [r1, r0, lsl #2]
    adr.w r1, hold_us
    str r0, [r1]
    pop {r4, pc}

@ The held footswitch's lit ring blinks twice after an action, in the ring's own colour: the footswitches' controller blinks it, with
@ the period it gets. Both ends run in the task of the footswitch loop, which posts the events and ticks every 10 ms.
blink_tick:                         @ (from lp_hold_tick, r9 set)
    push {r4, r5, r6, lr}
    mov r5, r3
    CALL CLOCK
    ldr r1, [r5, #B_START]
    subs r0, r0, r1
    ldr r1, =BLINK_US
    cmp r0, r1
    blo blink_tick_out
    bl blink_end
blink_tick_out:
    pop {r4, r5, r6, pc}

blink_end:                          @ (r5 hold_us) the ring lit and its period back, unless stock code set them since
    push {r4, r6, r7, lr}
    movs r0, #0
    strb r0, [r5, #B_ON]
    ldrb r4, [r5, #B_LED]
    ldr r6, =LEDS
    add.w r7, r4, r4, lsl #1
    add.w r6, r6, r7, lsl #2
    ldrb r0, [r6, #1]
    cmp r0, #LED_BLINK
    bne blink_period
    mov r0, r4
    movs r1, #1
    CALL LED_MODE_SET
blink_period:
    ldr r0, [r6, #4]
    cmp r0, #BLINK_PERIOD
    bne blink_end_out
    mov r0, r4
    ldr r1, [r5, #B_WAS]
    CALL LED_PERIOD_SET
blink_end_out:
    pop {r4, r6, r7, pc}

blink_start:                        @ footswitch r7
    push {r4, r5, r6, lr}
    adr.w r5, hold_us
    ldrb r0, [r5, #B_ON]
    cbz r0, blink_free
    bl blink_end                    @ a blink still on: that ring back first
blink_free:
    ldr r6, =LEDS
    add.w r4, r7, r7, lsl #1
    add.w r6, r6, r4, lsl #2
    ldrb r0, [r6, #1]
    cmp r0, #LED_LIT
    bne blink_start_out
    strb r7, [r5, #B_LED]
    ldr r0, [r6, #4]
    str r0, [r5, #B_WAS]
    mov r0, r7
    movs r1, #BLINK_PERIOD
    CALL LED_PERIOD_SET
    mov r0, r7
    movs r1, #2
    CALL LED_MODE_SET
    CALL CLOCK
    str r0, [r5, #B_START]
    movs r0, #1
    strb r0, [r5, #B_ON]
blink_start_out:
    pop {r4, r5, r6, pc}

.ltorg
.balign 4
footsw_in:
    .asciz "FootswIn"
.balign 4
hold_times:                         @ Hold Time's values 0.4 s .. 1.0 s, less 1 as the stock compare takes it
    .word 399999, 499999, 599999, 699999, 799999, 899999, 999999
.global lp_hold_us
lp_hold_us:
hold_us:                            @ the stock's until the first press
    .word 999999
    .word 0, 0                      @ B_START, B_WAS
    .byte 0, 0                      @ B_ON, B_LED
.balign 4
latched:                            @ per virtual footswitch: 1 when the last value sent turned its blocks on
    .space VIRTUALS
.balign 4
.global lp_state
lp_state:
state:                              @ per footswitch 0..11: 0, HELD or DONE
    .space SWITCHES
.balign 4
.global lp_end
lp_end:
