@ floor_bpm.s - Helix Floor: the tempo on the Home screen, under the preset number, in the font and colour its settings say, and a
@ dot left or right of it that is lit while the TAP footswitch's ring is, red on a tap (tools/patch_floor_bpm.py; the HX Stomp's
@ src/m4/bpm.s). Global Settings > LoXtra > BPM Display: Font Size, Color, Dot Position, virtual settings (patch_floor_virtual).
@   bpm_tick   the beat task's 1 ms sleep, then what the Home screen should show, as two words; a change asks for a repaint
@   bpm_paint  the home view's paint (the boot registers it): the box this frame has of ours wiped black, the paint before (bpm_else:
@              the DSP meter's, else the stock), then the dot and the text, by the firmware's own text function
@ While path 1 is split its top row starts at x 75, y 66, and with a second input an input's icon stands at y 72: the text then
@ takes the largest font from Font Size down that fits in what is left, and the dot is smaller.
.syntax unified
.thumb
.fpu fpv4-sp-d16

.equ STORE, 0x284e80ac              @ the main store: 40 bytes a setting, the value's type at +8 (0 until the boot fills it), the value at +12
.equ SLEEP, 0x28156af1              @ (µs): the beat task's sleep (the thunk to 0x1008971c)
.equ REDRAW, 0x2808a061             @ (a, b): the render task's request; a: the view list 0x28175908, which has the home view
.equ CLOCK, 0x28156d11              @ () -> µs: the beat task's own clock (the thunk to 0x10009bcc)
.equ EXTERNAL, 0x2809305d           @ () -> 1 with an external clock: what the tap function ignores taps by
.equ TEXT, 0x2808c761               @ (frame, text, size, x, y, font, colour 0xRRGGBB, anchor, 0): draws a text; anchor 0: its top left
.equ TEXT_SIZE, 0x2808c4d1          @ ({width, height}, text, size, font)
.equ LAYOUT, 0x280928a5             @ () -> the home view's layout: path 1 split at +0x25, with a second input at +0x27
.equ HOME_VIEW, 0x2818c21c          @ its word 0 is 1 while the home view is the active screen
.equ LED_TAP, 0x281751c0 + 12 * 11  @ LED 11's record (the TAP ring): +1 the mode (2 on), +8 u16 and +10 u8 its colour 0xBBGGRR
.equ BLINKS, 0x281b9b40             @ 1 while the beat task blinks the ring: 0 with Tap Tempo LED Off
.equ TAPPED, 0x281b9f70             @ µs of the last tap
.equ GET_VALUE, 0x28150829          @ (id, out): a Global Setting, its type at out, its value at out + 4
.equ FB0, 0x285a3f50                @ the first framebuffer; there are two
.equ RED, 0x0300ff                  @ the stock ring red, until the ring has a colour
.equ TAP_RED, 0xff0000
.equ UNLIT, 0x404040
.equ RED_US, 100000                 @ a tap's red stays at least this long, then until the ring's next turn
.equ READ_MS, 32                    @ the tempo is read this often
.equ PAIRS, 52                      @ bpm_pairs: the palette's 10 and Rainbow's 42 ring colours with the screen's colour
.equ W, 800                         @ the frame: 800 x 480 RGB555, rows from the top
.equ X0, 4
.equ Y0, 49                         @ under the preset number's digits; the title bar's names go down to y 52, so what is wider starts there
.equ NARROW, 71                     @ what a split leaves from X0 on
.equ DOT_WIDE, 30
.equ DOT_NARROW, 14
.equ DOT_TOP, 3                     @ the dot's highest place below Y0
.equ F_XL, 0                        @ Font Size's values
.equ F_L, 1
.equ F_M, 2
.equ F_S, 3
.equ F_OFF, 4
.equ C_TEMPO, 9                     @ Color Tempo: the ring's colour
.equ D_OFF, 2                       @ Dot Position's: Left, Right, Off

@ what to show, bpm_asked's first word (0: nothing); the second: the ring's colour for Color Tempo
.equ B_FONT, 0                      @ 3 bits: Font Size + 1, 0 Off
.equ B_DOT, 3                       @ 2 bits: Dot Position + 1, 0 Off
.equ B_LIT, 5
.equ B_TAP, 6
.equ B_EXTERNAL, 7
.equ B_COLOR, 8                     @ 4 bits
.equ B_TEMPO, 16                    @ 10 bits: whole BPM, 0 none

@ bpm_state
.equ S_TEMPO, 0
.equ S_COUNT, 4                     @ ms to the next look at the tempo
.equ S_TAP, 8                       @ the last tap seen
.equ S_TURN, 12                     @ µs of our own beat's last turn
.equ S_LIT, 16                      @ the beat: lit
.equ S_RED, 17                      @ tapped
.equ S_TURNED, 18                   @ the beat turned since the tap

.thumb_func
.global bpm_tick
bpm_tick:                           @ (1000): the beat task's sleep, then the Home screen's state; a change asks for a repaint
    push {r4-r8, lr}
    ldr r3, =SLEEP
    blx r3
    adr.w r4, asked
    movs r7, #0                     @ the second word
    ldr r3, =STORE + 40 * 14
    ldrb r5, [r3, #8]
    cbz r5, tick_done               @ the store is not filled yet
    VIRTUAL_GET r5, r3, BPM_FONT
    adds r5, #1
    cmp r5, #F_OFF + 1
    it eq
    moveq r5, #0
    VIRTUAL_GET r2, r3, BPM_DOT
    cmp r2, #D_OFF
    itt ne
    addne r2, #1
    orrne r5, r5, r2, lsl #B_DOT
    cbnz r5, 1f
    str r5, [r4]                    @ both Off: the paint draws nothing
tick_done:
    pop {r4-r8, pc}
1:  VIRTUAL_GET r2, r3, BPM_COLOR
    orr r5, r5, r2, lsl #B_COLOR
    cmp r2, #C_TEMPO
    bne 2f
    ldr r3, =LED_TAP
    ldrh r7, [r3, #8]
    ldrb r3, [r3, #10]
    orr r7, r7, r3, lsl #16
2:  adr.w r6, state
    ldr r0, [r6, #S_COUNT]
    subs r0, #1
    bpl 3f
    bl tempo
    str r0, [r6, #S_TEMPO]
    movs r0, #READ_MS
3:  str r0, [r6, #S_COUNT]
    tst r5, #7 << B_FONT
    beq 4f
    ldr r0, [r6, #S_TEMPO]
    orr r5, r5, r0, lsl #B_TEMPO
    ldr r3, =EXTERNAL
    blx r3
    cbz r0, 4f
    orr r5, r5, #1 << B_EXTERNAL
4:  tst r5, #3 << B_DOT
    beq 5f
    bl beat
    ldrb r0, [r6, #S_LIT]
    ldrb r1, [r6, #S_RED]
    orrs r0, r1
    orr r5, r5, r0, lsl #B_LIT
    orr r5, r5, r1, lsl #B_TAP
5:  ldr r3, =HOME_VIEW
    ldr r3, [r3]
    cmp r3, #1
    bne tick_done                   @ another screen: the paint on the way back draws what was asked, and the next tick the rest
    ldrd r0, r1, [r4]
    cmp r0, r5
    it eq
    cmpeq r1, r7
    beq tick_done
    strd r5, r7, [r4]
    movs r0, #1                     @ the home view's list, as its own refresh asks (0x280d5ef4)
    movs r1, #0
    ldr r3, =REDRAW
    blx r3
    pop {r4-r8, pc}

beat:                               @ r6 the state: S_LIT as the ring, or our own beat while Tap Tempo LED keeps the ring dark; S_RED
    push {r3, r4, r5, lr}
    ldr r3, =CLOCK
    blx r3
    mov r4, r0
    ldrb r5, [r6, #S_LIT]
    ldr r3, =BLINKS
    ldrb r3, [r3]
    cbz r3, beat_own
    str r4, [r6, #S_TURN]
    ldr r3, =LED_TAP
    ldrb r5, [r3, #1]
    subs r5, #2
    clz r5, r5
    lsrs r5, r5, #5                 @ lit: 1 for mode 2
    b beat_have
beat_own:
    ldr r1, [r6, #S_TEMPO]
    cbz r1, beat_have
    ldr r0, =30000000               @ half a beat in µs
    udiv r0, r0, r1
    ldr r2, [r6, #S_TURN]
    subs r1, r4, r2
    cmp r1, r0
    blo beat_have
    eor r5, r5, #1
    add r2, r0
    cmp r1, r0, lsl #1              @ a whole beat late (the first, another tempo): from now on
    it hs
    movhs r2, r4
    str r2, [r6, #S_TURN]
beat_have:
    ldrb r0, [r6, #S_LIT]
    cmp r0, r5
    beq 1f
    strb r5, [r6, #S_LIT]
    movs r0, #1
    strb r0, [r6, #S_TURNED]
1:  ldr r3, =TAPPED
    ldr r3, [r3]
    ldr r0, [r6, #S_TAP]
    cmp r0, r3
    beq 2f
    str r3, [r6, #S_TAP]
    movw r0, #1                     @ S_RED 1, S_TURNED 0
    strh r0, [r6, #S_RED]
2:  ldrb r0, [r6, #S_TURNED]
    cbz r0, 3f
    subs r4, r4, r3
    ldr r0, =RED_US
    cmp r4, r0
    blo 3f
    movs r0, #0
    strb r0, [r6, #S_RED]
3:  pop {r3, r4, r5, pc}

@ bpm_paint's frame: the text's arguments, then
.equ P_TEXT, 20                     @ the text, at most "999 X"
.equ P_SIZE, 28                     @ its width and height
.equ P_BOX, 36                      @ this frame's box in bpm_boxes
.equ P_DOT, 40                      @ the dot's width, 0 none
.equ P_RESULT, 44
.equ P_VIEW, 48
.equ P_ROOM, 52

.thumb_func
.global bpm_paint
bpm_paint:                          @ r0 the frame, r1 the home view: the paint before ours between the wipe and the draw -> its result
    push {r4-r11, lr}
    sub sp, #P_ROOM
    mov r4, r0
    str r1, [sp, #P_VIEW]
    adr.w r5, boxes
    ldr r0, =FB0
    cmp r0, r4
    it ne
    addne r5, #4
    str r5, [sp, #P_BOX]
    ldrh r2, [r5]
    ldrb r3, [r5, #2]
    ldrb r1, [r5, #3]
    cbz r2, 1f
    movs r0, #0
    str r0, [r5]
    mov r10, r0
    movs r0, #X0
    adds r1, #Y0
    bl fill
1:  mov r0, r4
    ldr r1, [sp, #P_VIEW]
    ldr r3, else_paint
    blx r3
    str r0, [sp, #P_RESULT]
    adr.w r5, asked
    ldrd r5, r7, [r5]
    cmp r5, #0
    beq paint_done

    ubfx r0, r5, #B_COLOR, #4       @ r7 the colour 0xRRGGBB
    cmp r0, #C_TEMPO
    bne 2f
    mov r0, r7
    bl rgb
    mov r7, r0
    b 3f
2:  adr.w r1, colours
    ldr.w r7, [r1, r0, lsl #2]
3:  ands r6, r5, #7                 @ r6 Font Size, F_OFF for none; r8 the room, r9 the dot
    ite eq
    moveq r6, #F_OFF
    subne r6, #1
    mov.w r8, #W
    mov.w r9, #DOT_WIDE
    ldr r3, =LAYOUT
    blx r3
    ldrb r1, [r0, #0x25]
    ldrb r2, [r0, #0x27]
    orrs r1, r2
    beq 4f
    mov.w r8, #NARROW
    mov.w r9, #DOT_NARROW
    movs r1, #F_M
    cbz r2, 5f
    movs r1, #F_S
5:  cmp r6, r1
    it lo
    movlo r6, r1
4:  tst r5, #3 << B_DOT
    it eq
    moveq r9, #0
    str r9, [sp, #P_DOT]
    lsrs r0, r5, #B_TEMPO
    bne 6f
    cmp r6, #F_XL                   @ the bold digits have no dash
    it eq
    moveq r6, #F_L
6:  movs r0, #0
    str r0, [sp, #P_SIZE]
    cmp r6, #F_OFF
    beq place

fit:                                @ the text in font r6; too wide: the next smaller
    bl format
    add r0, sp, #P_SIZE
    add r1, sp, #P_TEXT
    movs r2, #8
    bl font_of
    ldr r12, =TEXT_SIZE
    blx r12
    ldr r0, [sp, #P_SIZE]
    ldr r1, [sp, #P_DOT]
    adds r0, r1
    adds r0, #4                     @ a gap at least
    cmp r0, r8
    bls place
    cmp r6, #F_S
    beq place
    adds r6, #1
    b fit

place:                              @ r8 the text's x, r9 the dot's
    ldr r0, [sp, #P_SIZE]
    ldr r1, [sp, #P_DOT]
    movs r2, #0
    cbz r0, 1f
    cbz r1, 1f
    movs r2, #6
    cmp r1, #DOT_WIDE
    it ne
    movne r2, #4
1:  ubfx r3, r5, #B_DOT, #2
    cmp r3, #2
    ite eq
    addeq r9, r0, r2                @ Right
    movne r9, #0
    ite eq
    moveq r8, #0
    addne r8, r1, r2                @ Left, or no dot
    adds r3, r0, r1
    add r3, r2                      @ the box's width
    adr.w r2, tops
    ldrb.w r11, [r2, r6, lsl #1]    @ the text's top below Y0
    add r2, r2, r6, lsl #1
    ldrb r2, [r2, #1]               @ the middle of its digits below Y0
    lsrs r1, r1, #1
    subs r2, r2, r1
    cmp r2, #DOT_TOP
    it lt
    movlt r2, #DOT_TOP
    str r2, [sp, #16]               @ the dot's top below Y0
    ldr r0, [sp, #P_DOT]            @ the box: r2 its top, r0 its bottom
    cmp r0, #0
    ite eq
    moveq r2, r11
    addne r0, r2
    ldr r1, [sp, #P_SIZE]
    cbz r1, 2f
    cmp r2, r11
    it hi
    movhi r2, r11
    ldr r1, [sp, #P_SIZE + 4]
    add r1, r11
    cmp r0, r1
    it lo
    movlo r0, r1
2:  subs r0, r2
    ldr r1, [sp, #P_BOX]
    strh r3, [r1]
    strb r0, [r1, #2]
    strb r2, [r1, #3]

    ldr r0, [sp, #P_DOT]
    cbz r0, 3f
    bl dot
3:  ldr r0, [sp, #P_SIZE]
    cbz r0, paint_done
    bl font_of
    add r12, r11, #Y0
    strd r12, r3, [sp]              @ the stack holds y, font, colour, anchor, 0
    str r7, [sp, #8]
    movs r5, #0
    strd r5, r5, [sp, #12]
    mov r0, r4
    add r1, sp, #P_TEXT
    movs r2, #8
    add r3, r8, #X0
    ldr r12, =TEXT
    blx r12
paint_done:
    ldr r0, [sp, #P_RESULT]
    add sp, #P_ROOM
    pop {r4-r11, pc}

font_of:                            @ r6 a Font Size -> r3 the firmware's font
    adr.w r3, fonts
    ldrb r3, [r3, r6]
    bx lr

format:                             @ r5 what to show, r6 the font -> the caller's P_TEXT: the tempo, "--" without one, " X" with an external clock
    add r3, sp, #P_TEXT
    lsrs r0, r5, #B_TEMPO
    bne 1f
    movs r1, #'-'
    strb r1, [r3], #1
    strb r1, [r3], #1
    b 4f
1:  movs r2, #100
    udiv r1, r0, r2
    cbz r1, 2f
    mls r0, r1, r2, r0
    adds r1, #'0'
    strb r1, [r3], #1
    movs r2, #10
    udiv r1, r0, r2
    b 3f
2:  movs r2, #10
    udiv r1, r0, r2
    cbz r1, 5f
3:  mls r0, r1, r2, r0
    adds r1, #'0'
    strb r1, [r3], #1
5:  adds r0, #'0'
    strb r0, [r3], #1
4:  cmp r6, #F_XL
    beq 6f                          @ digits only
    tst r5, #1 << B_EXTERNAL
    beq 6f
    movs r0, #' '
    strb r0, [r3], #1
    movs r0, #'X'
    strb r0, [r3], #1
6:  movs r0, #0
    strb r0, [r3]
    bx lr

dot:                                @ the dot, r9 its left from X0 on, its top below Y0 at the caller's sp + 16; r5 what to show, r7 the colour
    push {r5-r8, lr}
    ldr r8, [sp, #20 + P_DOT]       @ its width
    ldr r6, [sp, #20 + 16]
    adds r6, #Y0
    mov r0, r7
    tst r5, #1 << B_LIT
    it eq
    ldreq r0, =UNLIT
    tst r5, #1 << B_TAP
    it ne
    movne r0, #TAP_RED
    ubfx r1, r0, #19, #5
    ubfx r2, r0, #11, #5
    ubfx r0, r0, #3, #5
    orr r0, r0, r2, lsl #5
    orr r10, r0, r1, lsl #10
    movs r7, #0
dot_row:                            @ the row's half width: the widest whose corner is in the circle
    lsls r0, r7, #1
    adds r0, #1
    sub r0, r0, r8                  @ in half pixels from the middle
    mul r0, r0, r0
    mul r1, r8, r8
    subs r1, r1, r0
    movs r2, #1                     @ 2n - 1
1:  mul r3, r2, r2
    cmp r3, r1
    bhi 2f
    adds r2, #2
    b 1b
2:  subs r2, #1                     @ the row's width, 2 (n - 1)
    beq 3f
    sub r0, r8, r2
    lsrs r0, r0, #1
    add r0, r9
    adds r0, #X0
    adds r1, r6, r7
    movs r3, #1
    bl fill
3:  adds r7, #1
    cmp r7, r8
    bne dot_row
    pop {r5-r8, pc}

fill:                               @ r0 x, r1 y, r2 width, r3 height, r10 the colour, r4 the frame; keeps r0-r3
    push {r3, r5, r7, lr}
    mov.w r12, #W
    mla r12, r1, r12, r0
    add.w r12, r4, r12, lsl #1
fill_row:
    mov r5, r12
    mov r7, r2
fill_px:
    strh r10, [r5], #2
    subs r7, #1
    bne fill_px
    add.w r12, r12, #(W * 2)
    subs r3, #1
    bne fill_row
    pop {r3, r5, r7, pc}

.global bpm_rgb
bpm_rgb:
rgb:                                @ r0 a ring colour 0xBBGGRR -> r0 the screen's 0xRRGGBB for it
    bic r0, r0, #0xff000000
    cbnz r0, 1f
    ldr r0, =RED
1:  ldr r1, pairs
    movs r2, #PAIRS
2:  ldr r3, [r1], #8
    cmp r3, r0
    beq 3f
    subs r2, #1
    bne 2b
    rev r0, r0                      @ none: the ring's own value
    lsrs r0, r0, #8
    bx lr
3:  ldr r0, [r1, #-4]
    bx lr

.global bpm_tempo
bpm_tempo:
tempo:                              @ -> r0 the tempo as a whole BPM, 1..999, or 0: Global BPM or Preset BPM as Tempo Select says
    push {r4, lr}
    sub sp, #8
    movs r0, #14                    @ Tempo Select: Per Snapshot, Per Preset, Global
    mov r1, sp
    ldr r3, =GET_VALUE
    blx r3
    cmp r0, #0
    blt tempo_none
    ldr r0, [sp, #4]
    cmp r0, #2
    ite eq
    moveq r0, #15                   @ Global BPM
    movne r0, #16                   @ Preset BPM (the snapshot's while Per Snapshot); with an external clock both give its tempo
    mov r1, sp
    ldr r3, =GET_VALUE
    blx r3
    cmp r0, #0
    blt tempo_none
    ldrb r1, [sp]
    cmp r1, #3                      @ a float
    bne tempo_none
    ldr r0, [sp, #4]
    cmp r0, #0
    ble tempo_none
    ubfx r2, r0, #23, #8
    subs r2, #127
    cmp r2, #9
    bhi tempo_none                  @ not 1..1023
    ubfx r1, r0, #0, #23
    orr r1, r1, #0x800000
    movs r3, #10
    mul r1, r1, r3
    rsb r2, r2, #23
    subs r3, r2, #1
    movs r0, #1
    lsls r0, r3
    add r1, r0
    lsrs r1, r2                     @ the tempo in tenths, rounded, as the stock shows it
    adds r1, #5
    movs r3, #10
    udiv r0, r1, r3                 @ then whole
    cmp r0, #1000
    blo tempo_out
tempo_none:
    movs r0, #0
tempo_out:
    add sp, #8
    pop {r4, pc}

.ltorg
.balign 4
.global bpm_else
bpm_else:                           @ the home view's paint before ours (Thumb): the build writes it, the stock one or the meter's
else_paint:
    .word 0x280d6be9
.global bpm_asked
bpm_asked:                          @ what the last repaint was asked for (B_*, the ring's colour)
asked:
    .word 0, 0
.global bpm_state
bpm_state:
state:
    .word 0, 0, 0, 0, 0
.global bpm_boxes
bpm_boxes:                          @ what each framebuffer has of ours from X0 on: u16 width, u8 height, u8 top below Y0
boxes:
    .word 0, 0
colours:                            @ Color: White, Gray, Red, Orange, Yellow, Green, Cyan, Blue, Purple
    .word 0xffffff, 0xb1b1b1, 0xff0000, 0xff7f00, 0xffff00, 0x00ff00, 0x00ffff, 0x0080ff, 0xb000ff
.global bpm_fonts
bpm_fonts:                          @ XL, L, M, S: the firmware's 23 bold and light (50 px), 13 bold (30 px), 10 regular (23 px)
fonts:
    .byte 3, 4, 1, 0
.global bpm_tops
bpm_tops:                           @ by Font Size, Off last: the text's top and its digits' middle below Y0
tops:
    .byte 3, 26, 3, 26, 4, 17, 0, 10, 0, 10
.balign 4
.global bpm_pairs
bpm_pairs:                          @ -> PAIRS times ring colour (0xBBGGRR), screen colour (0xRRGGBB): the build puts them elsewhere (tap_color.py)
pairs:
    .word 0
.global bpm_end
bpm_end:
