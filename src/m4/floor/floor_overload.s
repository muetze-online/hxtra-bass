@ floor_overload.s - Overload Guard's M4 side on the Helix Floor (tools/patch_floor_overload.py; the HX Stomp's src/m4/overload_guard.s):
@ a notice when a SHARC gives audio blocks away (src/sharc/floor_overload_guard.asm), so the player knows the glitches come from
@ a preset past the DSP's time. The Floor has no "DSP Bypass!" alert; the notice is the stock's short message (the one of
@ "Too many assignments!") for 2 s.
@ ov_frame, before the DSP streams' receive callback: a whole frame (the magic in word 0) whose messages stop before word 252 and
@ whose word 252 reads 0x0F5A in its high half carries that DSP's count of blocks given away in its low half (halfwords swapped, as
@ every frame word); the last such count of each DSP is kept. It sends nothing and waits for nothing.
@ ov_tick, before the short message's 100 Hz tick: every OV_WINDOW ticks each count's rise over the window is read, the larger
@ one counts: OV_DROPS or more is an overloaded window. Once the Home screen has been up for OV_SETTLE windows in a row, an
@ overloaded window while armed shows the notice; it is armed at first and again after OV_REARM windows in a row without overload.
@ While another message or a dialog is up, or another screen, it waits, armed, for a later window.
@ The stock counts the message's time down by one a tick, and ticks held up (a preset write) come all at once: so while the notice is
@ up and shown less than 2 s ago, each tick sets the count to the time left by the clock.
@ Position independent, assembled by tools/m4asm.py.
.syntax unified
.thumb

.equ TAG, 0x0f5a                    @ word 252's high half (floor_overload_guard.asm's TAG)
.equ MAGIC, 0xf00dface              @ word 0, 0xFACEF00D halfword-swapped
.equ WORD, 252
.equ LINK0, 0x2820093c              @ DSP 0's link object, the callback's first argument; DSP 1's lies 0x98 on
.equ HOME_VIEW, 0x2818c21c          @ its word 0 is 1 while the home view is the active screen
.equ DIALOG, 0x281b8913             @ byte: a dialog is up
.equ LEFT, 0x281b97dc               @ ticks the short message has left, 0: none
.equ TEXT, 0x281b8b2c               @ its text widget, whose first word points at the string
.equ SHOW, 0x280cd195               @ (text, ms): shows it
.equ CLOCK, 0x28156d11              @ () -> µs

.equ OV_WINDOW, 50                  @ ticks: 0.5 s
.equ OV_DROPS, 5
.equ OV_REARM, 10                   @ windows: 5 s
.equ OV_SETTLE, 6                   @ windows: 3 s
.equ OV_SHOW_MS, 2000

.equ D_COUNT, 0                     @ ov_data: the last count of DSP 0 and of DSP 1, bit 16 set once one came
.equ D_BASE, 8                      @ D_COUNT at the window's start
.equ D_TICKS, 16                    @ ticks into the window
.equ D_QUIET, 20                    @ windows in a row without overload, up to OV_REARM: armed
.equ D_HOME, 24                     @ windows in a row with the Home screen up at their end, up to OV_SETTLE
.equ D_SINCE, 28                    @ the clock when the notice was shown (bit 0 set), 0 once it is not held any more
.equ D_SHOWN, 32                    @ notices shown

.thumb_func
.global ov_frame
ov_frame:                           @ (link, frame)
    ldr.w r2, [r1, #4 * WORD]
    ror.w r2, r2, #16
    lsrs r3, r2, #16
    movw r12, #TAG
    cmp r3, r12
    bne 1f
    ldr r3, [r1, #4]
    lsrs r3, r3, #16                @ word 1's low half: the messages' words, from word 2
    cmp r3, #WORD - 2
    bhi 1f
    ldr r3, [r1]
    ldr r12, =MAGIC
    cmp r3, r12
    bne 1f
    uxth r2, r2
    orr r2, r2, #0x10000
    adr.w r12, ov_data
    ldr r3, =LINK0
    cmp r0, r3
    ite eq
    streq.w r2, [r12, #D_COUNT]
    strne.w r2, [r12, #D_COUNT + 4]
1:  ldr.w pc, ov_next_frame

.thumb_func
.global ov_tick
ov_tick:                            @ the listener's arguments go on to the stock tick
    push {r0, r1, r2, r3, r4, lr}
    bl ov_look
    pop {r0, r1, r2, r3, r4, lr}
    ldr.w pc, ov_next_tick

ov_look:
    push {r4, r5, r6, lr}
    adr.w r4, ov_data
    ldr r5, [r4, #D_SINCE]
    cbz r5, 3f
    ldr r6, =LEFT
    ldr r0, [r6]
    cbz r0, 2f
    ldr r1, =TEXT
    ldr r1, [r1]
    cbz r1, 2f
    ldr r1, [r1]
    ldr.w r2, ov_text
    cmp r1, r2
    bne 2f                          @ another message took its place
    ldr r3, =CLOCK
    blx r3
    bic r5, r5, #1
    subs r0, r0, r5
    ldr r1, =1000 * OV_SHOW_MS
    subs r0, r1, r0
    bls 2f                          @ shown for its time: the stock count ends it
    movw r1, #10000
    udiv r0, r0, r1
    adds r0, #2                     @ the stock takes one off this tick, and hides it at 0
    str r0, [r6]
    b 3f
2:  movs r0, #0
    str r0, [r4, #D_SINCE]
3:  ldr r0, [r4, #D_TICKS]
    adds r0, #1
    cmp r0, #OV_WINDOW
    bhs 4f
    str r0, [r4, #D_TICKS]
    pop {r4, r5, r6, pc}
4:  movs r0, #0
    str r0, [r4, #D_TICKS]
    ldr r0, =HOME_VIEW
    ldr r0, [r0]
    ldr r1, [r4, #D_HOME]
    cmp r0, #1
    ite ne
    movne r1, #0
    addeq r1, #1
    cmp r1, #OV_SETTLE
    it hi
    movhi r1, #OV_SETTLE
    str r1, [r4, #D_HOME]
    ldrd r0, r1, [r4, #D_COUNT]
    ldrd r2, r3, [r4, #D_BASE]
    strd r0, r1, [r4, #D_BASE]
    subs r0, r0, r2
    uxth r0, r0                     @ the rise, modulo 2^16
    tst.w r2, #0x10000
    it eq
    moveq r0, #0                    @ no count at the window's start
    subs r1, r1, r3
    uxth r1, r1
    tst.w r3, #0x10000
    it eq
    moveq r1, #0
    cmp r0, r1
    it lo
    movlo r0, r1
    ldr r1, [r4, #D_QUIET]
    cmp r0, #OV_DROPS
    bhs 5f
    cmp r1, #OV_REARM
    it lo
    addlo r1, #1
    str r1, [r4, #D_QUIET]
    pop {r4, r5, r6, pc}
5:  cmp r1, #OV_REARM
    bhs 6f
    movs r1, #0
    str r1, [r4, #D_QUIET]          @ not armed: the quiet run starts again
    pop {r4, r5, r6, pc}
6:  ldr r0, [r4, #D_HOME]
    cmp r0, #OV_SETTLE
    blo 7f
    ldr r0, =DIALOG
    ldrb r0, [r0]
    cbnz r0, 7f
    ldr r0, =LEFT
    ldr r0, [r0]
    cbnz r0, 7f
    str r0, [r4, #D_QUIET]
    ldr r0, [r4, #D_SHOWN]
    adds r0, #1
    str r0, [r4, #D_SHOWN]
    adr.w r0, ov_text
    movw r1, #OV_SHOW_MS
    ldr r3, =SHOW
    blx r3
    ldr r3, =CLOCK
    blx r3
    orr r0, r0, #1
    str r0, [r4, #D_SINCE]
7:  pop {r4, r5, r6, pc}

.ltorg
.balign 4
ov_next_frame: .word 0              @ tools/patch_floor_overload.py: what the two literals held
ov_next_tick: .word 0
ov_data:
    .word 0, 0, 0, 0, 0, OV_REARM, 0, 0, 0
ov_text:
    .asciz "DSP Overload! Sound may glitch"
.balign 4
