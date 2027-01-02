@ floor_gr.s - Helix Floor: the GR Meter on the Home screen (tools/patch_floor_gr.py; the HX Stomp's src/m4/gr.s): ten lights for
@ each compressor whose Mtr Size is on, two at most (a 3-Band Comp: a stack of three thin bars, one a band), 1 2 3 4 6 8 10 14 19
@ 25 dB, green to red, on the line between the signal flow and the block panel (y 350), which it covers while it shows, or at the
@ edge Mtr Position names. Further bars at the same Position stack up from the line or away from the edge. Global Settings > Displays:
@ GR Meter Size Small draws 24 segments of 1 dB instead of the lights, Number none of them, only the reduction, in tenths of a dB;
@ GR Meter dB adds it to the bars in whole dB. A compressor has one number, its largest band's, at the end its bars fill toward; at Left
@ and Right in the free rows between the paths' blocks, two one above the other; at Top under the title bar's snapshot icon in either
@ Direction, two side by side, but at the bars' end while I/O Meters shows its strip there. While EXP Display shows a pedal, Right is
@ left of it.
@   gr_tick    the beat task's 1 ms sleep, then frame: the bars from the events' last values, a repaint request on a change
@   gr_panel   the block panel's paint, then sync and the lights
@   gr_home    the Home view's paint, then the same (a preset load repaints both; whichever comes last draws over the stock)
@ The frame, the bars, the knobs and the subscriptions are the Stomp's code: patch_floor_gr.py's BLOCKS line for line, but for its
@ CHANGES. The patch puts gr.inc's macros and the Floor's addresses (GR_...) before this text.
@ Of its own: the drawing, and gr_unlink: a block has one list for all its events' subscribers, the stock panel's meter among them,
@ and the stock unsubscribe of the list's first node drops every node behind it.
@ The screen is 800 x 480 RGB555, rows from the top. The render task paints into the buffer not shown, shows it and copies it to the
@ other one, so what a paint draws stays until something draws over it. So the pixels under each lit light are kept (SAVE), as the
@ Stomp keeps its bars', and come back when it goes out. At Middle the line's rows are black under the lights; once no bar is left
@ there the line's two rect widgets are marked and the panel painted again. Above the line the signal flow comes first: its lower
@ blocks' icons and costs stay visible, with a gap in the light around them that ends two rows above and below them. A number is the firmware's text on a dark box: the box
@ keeps what it covered and what it drew (NUM_SAVE), is off again before the lights change, and gives back only what is still its
@ own. Breathing Line marks its pixels in the rows above the line with bit 15: there they count as black, as its next paint clears
@ them. Elsewhere bit 15 says nothing: the stock draws its names in 0xffff.
@ Integer maths only, as in gr.s.
.syntax unified
.thumb
.equ MAXC, 2                        @ compressors metered: the first two in path order
.equ NSLOT, 6
.equ SLOT, 0x78                     @ an event's room: key 16, record 0x40, subscription 0x20, its last value
.equ S_REC, 0x10
.equ S_SUB, 0x50
.equ S_VAL, 0x70
.equ S_AGE, 0x74                    @ frames since its last event
.equ STALE, 384                     @ a slot silent that long has sync subscribe afresh, silent twice as long it reads 0 dB (0.5 to 0.7 s:
                                    @ 570 to 760 frames/s; its events come every 100 ms, 306 ms apart at most [verified on unit, 2026-12-20])
.equ ENT, 32                        @ a compressor's room in abo: ID, handle, model, first GR knob, first slot, events, knobs
.equ A_NC, 0                        @ abo: compressors subscribed to
.equ A_NS, 4                        @ slots subscribed
.equ A_TAB, 8                       @ MAXC compressors of ENT bytes
.equ EVS, A_TAB + MAXC * ENT        @ then NSLOT slots
.equ NBAR, 6                        @ bars at once: one for each event, two 3-Band Comps' worth
.equ BAR, 32                        @ a bar's record in btab: layout, its compressor's ID, its offset on Home and within the
                                    @ compressor, the layout and offset drawn into the framebuffer, the layout this paint draws,
                                    @ and (HX Stomp) which compressor it is, 0 or 1: whose number it counts toward
.equ HOME_VIEW, 0x2818c21c          @ its word 0 is 1 while the home view is the active screen
.equ TRACK, 0x281b8914              @ the line: a rect widget of 1 px (+0x18 its node), and its thumb of 2 px, the panel's page
.equ THUMB, 0x281b8930
.equ DIRTY, 0x2808ee29              @ (node): marks a widget's node for its next draw
.equ WLOCK, 0x2808ee39              @ the widget lock, never taken with the DSP model's
.equ WUNLOCK, 0x2808ee45
.equ OBJ_LOCK, 0x100891e9           @ (*handle): the lock of a block's list of subscribers, and its unlock
.equ OBJ_UNLOCK, 0x1008929d
.equ W, 800                         @ the frame
.equ H, 480
.equ PITCH, 72                      @ a light's place: 68 px wide, 2 px in; 80 px beside the last one are the number's, shown or not
.equ LIGHT_W, 68
.equ STACK, 0x80                    @ the layout's bit for a bar of a stack
.equ STACK_DROP, 0                  @ a stack at Middle is as low as a single bar: the stock meter's scale is right below
.equ LINE_Y, 350                    @ the line's two rows
.equ BL_ROWS, 8                     @ Breathing Line's rows above it at its largest Size (floor_breathing_line.s: 2 (SIZES - 1))
.equ BL_AT, (LINE_Y - BL_ROWS) * W * 2              @ the first one's bytes from the frame's start
.equ BL_BYTES, BL_ROWS * W * 2
.equ BOTTOM, 354                    @ the lowest bar's last row: from 355 on is the stock meter's scale. Two stacks at XL reach up to row 308
.equ BOTTOM_S, 352                  @ ... of a single bar at Mtr Size S: centred on the line
.equ SIDE_Y, 68                     @ Left's and Right's lights, between Top's bars and Middle's: no two Positions share a pixel
.equ SIDE_PITCH, 24
.equ SIDE_H, 22
.equ SAVE, 0x29d00000               @ the pixels under the lights: SDRAM no stock code uses (its memory test's pattern is still there
.equ SAVE_LIGHT, LIGHT_W * 20 * 2   @ on a running unit); a light's room at XL, ten lights a bar, NBAR bars
.equ SAVE_SEG, 26 * 20 * 2          @ ... and a segment's, 24 a bar
.equ NUM_W, 74                      @ a number's box: "-88.8dB" is 70 px in the firmware's 10_regular,
.equ NUM_WD, 59                     @ Show dB's "-63dB" 55 px,
.equ NUM_H, 19                      @ its ink rows 1..17 of the box
.equ NUM_ROOM, NUM_W * NUM_H * 2
.equ NUM_SAVE, SAVE + NBAR * 10 * SAVE_LIGHT        @ behind the lights': each box's pixels under it, then the ones drawn
.equ NUM_DARK, 0x20                 @ its black, a green no eye sees, and its white: a stock paint under it reads as a change
.equ NUM_WHITE, 0xfffff0
.equ NUM_GAP, 187                   @ the upper one's row at Left and Right with neither path split (gr_gap)
.equ NUM_UNDER, 49                  @ Top's number's row: under the snapshot icon (rows 13..44), above Right's lights (SIDE_Y)
.equ EXP_EDGE, 752                  @ Right's edge beside the EXP display, whose texts start at column 755 (floor_exp_display.s: BOX_X)
.equ INPUTS, HOME_VIEW + 0x9e4      @ path 1's first input image, path 2's 0x98 behind it, its middle's row at +0x10: a path's row, or its
.equ IN_STEP, 0x98                  @ upper one while it is split
.equ IN_Y, 0x10
.equ SPLIT, 72                      @ from a split path's upper row to its lower one
.equ ONE_PATH, 0x28091ead           @ () -> 1 while Home shows a single path
.equ THE_PATH, 0x28091e89           @ () -> which
.equ TEXT, 0x2808c761               @ (frame, text, size, x, y, font, colour 0xRRGGBB, anchor 0: its top left, 1: the dots alone)
.equ TEXT_SIZE, 0x2808c4d1          @ ({width, height}, text, size, font)
.equ STORE, 0x284e80ac              @ the settings' records, 40 B each: the value's type at +8 (0 until the boot fills the store),
.equ SEG_SIZE, STORE + 40 * 132     @ the value at +12: Segment Size Large, Small, Number
.equ SHOW_DB, STORE + 40 * 119      @ Show dB Off, On
.equ B_COMP, 28                     @ a bar's record (BAR): which compressor it is, 0 or 1,
.equ B_DRAWN, 16                    @ ... the layout whose lights are drawn, 0 for none, and its first row (Left, Right: column)
.equ B_ROW, 20

.thumb_func
.global gr_tick
gr_tick:                            @ (1000)
    push {r4, lr}
    ldr r3, gr_else
    blx r3
    bl frame
    pop {r4, pc}

.thumb_func
.global gr_panel
gr_panel:                           @ (frame, frame)
    push {r4, lr}
    mov r4, r0
    ldr r3, gr_else + 4
    blx r3
    mov r0, r4
    bl gr_draw
    pop {r4, pc}

.thumb_func
.global gr_home
gr_home:                            @ (frame, view)
    push {r4, lr}
    mov r4, r0
    ldr r3, gr_else + 8
    blx r3
    mov r0, r4
    bl gr_draw
    pop {r4, pc}

.balign 4
gr_else:                            @ what was at the three places (Thumb): the build writes them, here the stock ones
    .word 0x28156af1, 0x280cc765, 0x280d6be9

.thumb_func
frame:                              @ each frame of the DSP stream (the clock): every bar's layout, bar 0's into data + 40
    push {r0-r7, lr}
    sub sp, #20
    adr.w r4, data
    ldr r0, [r4, #12]
    cmp r0, #0
    beq leave                       @ until a paint has run, the UI may not be up
    ldr r0, [r4, #28]
    adds r0, #1
    str r0, [r4, #28]
    bl bars                         @ -> r1 bar 0's layout, 0 for none, r2 its reduction; r0 nonzero when any bar changed
    str r0, [sp, #0]
    lsls r2, r2, #16
    str r2, [r4, #0]                @ bar 0's reduction, Q16
    mov r5, r1
    cmp r5, #0
    beq stock
    ldr r0, [r4, #20]
    cbnz r0, wasshown
    ldr r0, [r4, #28]               @ just shown: the stock layout runs again 64 frames on, in the paint
    adds r0, #64
    str r0, [r4, #36]
wasshown:
    movs r0, #1
    str r0, [r4, #20]               @ ours are shown
    b post

stock:
    movs r0, #0
    str r0, [r4, #20]               @ ours are hidden
    movs r5, #0                     @ the layout: the stock divider
post:
    ldr r0, [sp, #0]
    cbnz r0, postnew                @ another bar changed: the framebuffer's meters repaint too
    ldr r0, [r4, #40]
    cmp r0, r5
    beq repaint
postnew:
    str r5, [r4, #40]
    movs r0, #1
    str r0, [r4, #16]
    b repaint

barword:                            @ r3 a compressor's knobs (0x6B, Position, Direction, Thickness), r2 its reduction in 1/256
    push {r4-r7, lr}                @ octaves, r0 its events -> r0 its bar's layout: lights lit, Position, Direction, Thickness, bit 31;
    mov r4, r0                      @ 0 for none
    lsrs r0, r3, #24
    cmp r0, #0x6b
    bne bwnone
    uxtb r5, r3                     @ Thickness
    cmp r5, #4
    it hi
    movhi r5, #4
    cmp r5, #0
    beq bwnone
.if !GR_XL
    cmp r4, #1
    bls bwsingle
    movs r4, #STACK
    adds r5, #3                     @ a stack's bars: 3, 5, 6, 7 px
    cmp r5, #4
    it eq
    moveq r5, #3
    b bwthick
bwsingle:
    movs r4, #0
.endif
    add.w r5, r5, r5, lsl #2        @ Mtr Size Off, S, M, L, XL: 0, 5, 10, 15, 20 px
bwthick:
    ubfx r6, r3, #16, #8            @ Position
    cmp r6, #4
    it hi
    movhi r6, #4
.if GR_XL
    ubfx r7, r3, #8, #8             @ Direction
.else
    ands r7, r3, #0xff00            @ Direction, one bit: the layout's bits 17..23 are the Edit view's Segments
    it ne
    movne r7, #1
.endif
    adr.w r1, lights
    movs r0, #0                     @ the lights lit
bwlight:
    ldrh.w r12, [r1, r0, lsl #1]
    cmp r2, r12
    blo bwlit
    adds r0, #1
    cmp r0, #10
    bne bwlight
bwlit:                              @ the paint lays the lights out (layout): a setter on this thread could race it and lose its mark
    orr.w r0, r0, r6, lsl #8
    orr.w r0, r0, r7, lsl #16
    orr.w r0, r0, r5, lsl #24
    orr r0, r0, #0x80000000
.if !GR_XL
    adr.w r1, data
    ldr r1, [r1, #52]               @ GR Meter's settings as a paint last read them: bit 0 Small, bit 1 Show dB, bit 2 Number
    tst r1, #4
    bne bwnumber
    orrs r0, r4                     @ of a stack
    cbz r1, bwdone
    tst r1, #1
    it ne
    orrne r0, r0, #0x20000
    tst r1, #2
    it ne
    orrne r0, r0, #0x10
    movw r1, #1541                  @ the reduction in whole dB, rounded, 6.0206 / 256 in Q16
    mul r1, r2, r1
    add.w r1, r1, #0x8000
    lsrs r1, r1, #16
    orr.w r0, r0, r1, lsl #18
    b bwdone
bwnumber:                           @ the number alone (bit 5) in tenths (bit 6), which take the lights' bits 0..3; at its Position, where
    bic r0, r0, #15                 @ its bars' end would be, so the EXP bars give way as for a meter there; Small's bit: no widgets
    orr r0, r0, #0x20000
    orr r0, r0, #0x70
    orrs r0, r4                     @ of a stack: gr_draw's lowest row
    movw r1, #15413                 @ the reduction in tenths of a dB, rounded, 60.206 / 256 in Q16
    mul r1, r2, r1
    add.w r1, r1, #0x8000
    lsrs r1, r1, #16
    movs r3, #10
    udiv r2, r1, r3
    mls r1, r2, r3, r1
    orrs r0, r1
    orr.w r0, r0, r2, lsl #18
.endif
    b bwdone
bwnone:
    movs r0, #0
bwdone:
    pop {r4-r7, pc}


repaint:
.if !GR_XL
    ldr r0, [r4, #24]               @ a view opened a moment ago (claim): one repaint more
    cbz r0, noagain
    ldr r1, [r4, #28]
    subs r1, r1, r0
    bmi noagain
    movs r0, #0
    str r0, [r4, #24]
    movs r0, #1
    str r0, [r4, #16]
noagain:
.endif
    ldr r0, [r4, #16]               @ the setters only mark the canvas: ask the UI to repaint, at most every 16 frames
    cbz r0, leave
.if !GR_XL
    ldr r0, [r4, #64]               @ held while Footswitch View's screen shows (footswitch_view.py HOLDS): the repaint waits
    cbnz r0, leave
.endif
    ldr r0, [r4, #28]
    lsls r0, r0, #GR_REPAINT_SHIFT
    bne leave
.if GR_XL
    movs r0, #1
.else
    movs r0, #0
.endif
    str r0, [r4, #16]
    movs r1, #1
    ldr r3, =GR_REDRAW              @ XL marks both independent paint lists
    blx r3
leave:
    add sp, #20
    pop {r0-r7, pc}

gr_draw:                            @ r0 the frame, after a paint of the panel or the Home view
    push {r4-r11, lr}
    sub sp, #52                     @ [sp] each bar's layout, 0 for none, [sp, #24] its first row (Left, Right: column), [sp, #48] the
    mov r11, r0                     @ last row of Middle's lowest
    ldr r0, =HOME_VIEW
    ldr r0, [r0]
    cmp r0, #1
    beq gr_up
    movs r5, #0                     @ another screen has painted over the lights, the numbers and the line
    movs r4, #0
gr_gone:
    mov r0, r5
    bl barat
    str r4, [r0, #B_DRAWN]
    adds r5, #1
    cmp r5, #NBAR
    bne gr_gone
    adr.w r0, gr_covered
    str r4, [r0]
    adr.w r0, gr_box
    str r4, [r0]
    str r4, [r0, #8]
    b gr_drawn

gr_up:
    bl sync
    bl gr_settings
    movs r5, #0                     @ the bar
    adr.w r0, gr_top
    str r5, [r0]
    movs r6, #0                     @ bars at Middle so far
    movs r7, #0                     @ nonzero once one is to draw there
gr_place:
    mov r0, r5
    bl barat
    ldr r4, [r0, #0]                @ its layout
    ldr r2, [r0, #8]                @ its offset, 2 px between two bars
    movs r3, #0
    cbz r4, gr_placed
    ubfx r1, r4, #24, #7            @ its thickness
    ubfx r0, r4, #8, #8
    cbz r0, gr_middle
    adds r3, r2, r1                 @ Top, Left, Bottom, Right: away from the edge
    cmp r0, #3
    blo gr_near
    ite eq
    moveq.w r0, #H
    blne gr_edge
    subs r3, r0, r3
    b gr_placed
gr_near:
    mov r3, r2
    b gr_placed
gr_middle:
    movs r7, #1
    cbnz r6, gr_above
    ldr r0, =0x7f000080
    ands r0, r4
    cmp.w r0, #5 << 24              @ thickness 5 of a single bar: Mtr Size S
    ite eq
    movweq r3, #BOTTOM_S
    movwne r3, #BOTTOM
    str r3, [sp, #48]
gr_above:
    ldr r3, [sp, #48]
    subs r3, r3, r2
    adds r3, r3, r6                 @ 1 px between two bars here: two 3-Band Comps at XL fit under the signal flow's row
    subs r3, r3, r1
    adds r3, #1                     @ its first row
    adds r6, #1
    tst r4, #0x10000
    beq gr_placed
    adr.w r0, gr_top                @ in Reverse its lights start at the right end, under the EXP display's texts; the next bar is higher
    str r3, [r0]
gr_placed:
    str.w r4, [sp, r5, lsl #2]
    add r0, sp, #24
    str.w r3, [r0, r5, lsl #2]
    adds r5, #1
    cmp r5, #NBAR
    bne gr_place

    movs r0, #1                     @ the numbers off first, the last drawn first: what the lights keep is never theirs
    movs r1, #0
    bl gr_boxpass
    movs r0, #0
    movs r1, #0
    bl gr_boxpass

    movs r5, #0                     @ the lights that go: what was under them back, before any is drawn where an older one was
gr_off:
    mov r0, r5
    bl gr_bar
    ldr r4, [r8, #B_DRAWN]
    cbz r4, gr_off_next
    ldr r1, [r8, #B_ROW]
    ldr.w r2, [sp, r5, lsl #2]      @ its lights to draw stay, where the bar is the same in the same place
    tst r2, #0x20
    it ne
    movne r2, #0                    @ Number: no lights
    add r3, sp, #24
    ldr.w r3, [r3, r5, lsl #2]
    cmp r1, r3
    it ne
    movne r2, #0
    eor.w r3, r2, r4
    ldr r0, =0x7f03ff00             @ thickness, Small, Reverse, Position
    tst r3, r0
    it ne
    movne r2, #0
    cbnz r2, gr_off_stays
    str r2, [r8, #B_DRAWN]          @ none stays: all of it is drawn anew below
gr_off_stays:
    mov r0, r4
    movs r3, #0
    bl gr_lights
gr_off_next:
    adds r5, #1
    cmp r5, #NBAR
    bne gr_off

    adr.w r8, gr_covered
    ldr r0, [r8]
    str r7, [r8]
    cbz r7, gr_bare
    movs r0, #0                     @ the line's rows black: this paint may have drawn it
    movw r1, #LINE_Y
    mov.w r2, #W
    movs r3, #2
    mov.w r12, #0
    bl gr_fill
    b gr_on
gr_bare:
    cbz r0, gr_on                   @ it did not cover the line
    bl gr_line
    adr.w r0, data                  @ one more paint draws it: the marked rects, or Breathing Line
    movs r1, #1
    str r1, [r0, #16]
gr_on:
    movs r5, #0
gr_on_bar:
    mov r0, r5
    bl gr_bar
    ldr.w r0, [sp, r5, lsl #2]
    tst r0, #0x20
    it ne
    movne r0, #0
    add r1, sp, #24
    ldr.w r1, [r1, r5, lsl #2]
    ldr r2, [r8, #B_DRAWN]
    str r0, [r8, #B_DRAWN]
    str r1, [r8, #B_ROW]
    cbz r0, gr_on_next
    movs r3, #1
    bl gr_lights
gr_on_next:
    adds r5, #1
    cmp r5, #NBAR
    bne gr_on_bar
    mov r8, sp
    bl gr_numbers
gr_drawn:
    add sp, #52
    pop {r4-r11, pc}

gr_bar:                             @ r0 a bar -> r8 its record in btab, r10 its room in SAVE
    movw r10, #10 * SAVE_LIGHT
    mul r10, r0, r10
    ldr r8, =SAVE
    add r10, r8
    push {lr}
    bl barat
    mov r8, r0
    pop {pc}

gr_lights:                          @ r0 a bar's layout, r1 its first row or column, r2 the same bar with other lights lit, 0 for none,
    push {r4-r9, lr}                @ r3 0: what was under its lit lights back, but for those lit in r2 too; r3 1: its lit lights drawn,
    sub sp, #12                     @ r2 what is drawn of it now. r10 its room in SAVE, r11 the frame
    mov r4, r0
    mov r5, r1
    mov r8, r3
    str r2, [sp, #4]
    movs r7, #0                     @ the light, or the segment, from the lowest reduction up
gr_light_at:
    ldr r0, [sp, #4]
    mov r1, r7
    bl gr_light
    mov r9, r0
    mov r0, r4
    mov r1, r7
    bl gr_light
    cmp r0, #0
    beq gr_light_next               @ not lit: what is under it shows
    str r0, [sp]
    cmp.w r8, #0
    bne gr_light_do
    cmp.w r9, #0
    bne gr_light_next
gr_light_do:
    ubfx r0, r4, #8, #8             @ r2 the row of gr_shape: across or down, lights or segments
    movs r2, #0
    cbz r0, gr_light_shape
    tst r0, #1
    it eq
    moveq r2, #16
gr_light_shape:
    tst r4, #0x20000
    it ne
    addne r2, #8
    adr.w r3, gr_shape
    add r3, r2
    ldrh r0, [r3]
    muls r0, r7, r0
    ldrh r6, [r3, #4]
    add r0, r6
    ldrh.w lr, [r3, #2]             @ its length along the bar
    tst r4, #0x10000
    beq gr_light_along
    ldrh r6, [r3, #6]               @ Reverse: from the other end
    sub.w r6, r6, lr
    subs r0, r6, r0
gr_light_along:
    ubfx r12, r4, #24, #7           @ its thickness
    cmp r2, #16
    bhs gr_light_down
    mov r1, r5
    mov r2, lr
    mov r3, r12
    b gr_light_rect
gr_light_down:
    mov r1, r0
    mov r0, r5
    mov r2, r12
    mov r3, lr
gr_light_rect:                      @ x r0, y r1, w r2, h r3
    mov.w r12, #W
    mla r0, r1, r12, r0
    add.w r0, r11, r0, lsl #1
    tst r4, #0x20000
    ite eq
    movweq r12, #SAVE_LIGHT
    movwne r12, #SAVE_SEG
    mla r1, r7, r12, r10
    ldr.w r12, [sp]
    bl gr_pixels
gr_light_next:
    adds r7, #1
    tst r4, #0x20000
    ite eq
    moveq r0, #10
    movne r0, #24
    cmp r7, r0
    bne gr_light_at
    add sp, #12
    pop {r4-r9, pc}

gr_pixels:                          @ r0 a light's first pixel in the frame, r1 in SAVE, r2 w, r3 h, r12 its colour, r4 its layout;
    push {r0-r7, r9, lr}            @ r8 0 to put back what was under it, 1 to draw it; r9 nonzero when it is drawn already
    ubfx r7, r4, #8, #8
    rsb.w r6, r2, #W
    lsls r6, r6, #1                 @ from a row's end to the next one's start
gr_px_row:
    sub.w lr, r0, r11               @ lr Breathing Line's mark in its rows above the line, else 0
    ldr r5, =BL_AT
    sub.w lr, lr, r5
    cmp.w lr, #BL_BYTES
    ite lo
    movwlo lr, #0x8000
    movwhs lr, #0
    mov r5, r2
gr_px:
    ldrh r4, [r0]
    tst.w r4, lr
    it ne
    movne r4, #0                    @ Breathing Line's: black
    cmp.w r8, #0
    bne gr_px_keep
    cmp r4, r12                     @ back only what is still ours: a stock paint may have drawn here since
    bne gr_px_next
    ldrh r4, [r1]
    b gr_px_put
gr_px_keep:
    cmp.w r9, #0
    beq gr_px_save                  @ newly lit: save every pixel it covers
    cmp r4, r12
    beq gr_px_next                  @ else only those a stock paint drew since
gr_px_save:
    strh r4, [r1]
    cbz r7, gr_px_next              @ Middle: drawn below
    mov r4, r12
gr_px_put:
    strh r4, [r0]
gr_px_next:
    adds r0, #2
    adds r1, #2
    subs r5, #1
    bne gr_px
    add r0, r6
    subs r3, #1
    bne gr_px_row
    cmp.w r8, #0
    beq gr_px_done
    cbnz r7, gr_px_done
    ldm sp, {r0-r3}
    push {r8, r10}
    bl gr_rows                      @ Middle's lights go behind what the signal flow has there, the costs under its lower blocks and
    movs r4, #0                     @ their icons: a column with a pixel that is not black under it, and two on either side, stay as
    movs r5, #0                     @ they are, but only from two rows above the light's first such pixel to two below its last.
gr_col:                             @ r4 the column looked at, r5 how many more to leave; drawn two columns behind
    cmp r4, r2
    bhs gr_col_seen
    add.w r6, r1, r4, lsl #1
    mov r7, r3
    mov.w r9, #0
gr_col_look:
    ldrh lr, [r6]
    add.w r6, r6, r2, lsl #1
    orr.w r9, r9, lr
    subs r7, #1
    bne gr_col_look
    cmp.w r9, #0
    it ne
    movne r5, #5
gr_col_seen:
    subs r7, r4, #2
    bmi gr_col_next
    add.w r6, r1, r7, lsl #1
    add.w r9, r0, r7, lsl #1
    mov r7, r3
gr_col_draw:
    sub.w lr, r7, r8
    cmp lr, r10
    ite ls
    movls lr, r5
    movhi lr, #0
    cmp.w lr, #0
    ite ne
    ldrhne.w lr, [r6]
    moveq lr, r12
    strh lr, [r9]
    add.w r6, r6, r2, lsl #1
    add.w r9, r9, #W * 2
    subs r7, #1
    bne gr_col_draw
gr_col_next:
    cbz r5, gr_col_on
    subs r5, #1
gr_col_on:
    adds r4, #1
    subs r7, r4, r2
    cmp r7, #2
    bne gr_col
    pop {r8, r10}
gr_px_done:
    pop {r0-r7, r9, pc}

gr_rows:                            @ r1 a light in SAVE, r2 w (even), r3 h -> r8 the rows left from its last one that is not all black,
    push {lr}                       @ less 2, r10 how many more from its first one, plus 2; changes r4-r7
    mov.w r8, #0
    mov.w r10, #0
    mov r6, r1
    mov r7, r3
gr_rows_row:
    movs r4, #0
    mov r5, r2
gr_rows_px:
    ldr lr, [r6], #4
    orr.w r4, r4, lr
    subs r5, #2
    bne gr_rows_px
    cbz r4, gr_rows_next
    mov r8, r7
    cmp.w r10, #0
    it eq
    moveq r10, r7
gr_rows_next:
    subs r7, #1
    bne gr_rows_row
    sub.w r10, r10, r8
    add.w r10, r10, #4
    sub.w r8, r8, #2
    pop {pc}

gr_light:                           @ r0 a layout, 0 for none, r1 a light 0..9 or a segment 0..23 -> r0 its colour (RGB555), 0 unlit;
    tst r0, #0x20000                @ keeps r4..
    bne gr_seg
    and r0, r0, #15
    cmp r1, r0
    bhs gr_unlit
    adr.w r2, colours
    ldr.w r2, [r2, r1, lsl #2]
    ubfx r0, r2, #3, #5
    ubfx r1, r2, #11, #5
    orr.w r0, r0, r1, lsl #5
    ubfx r1, r2, #19, #5
    orr.w r0, r0, r1, lsl #10
    bx lr
gr_seg:
    ubfx r0, r0, #18, #6            @ the reduction in dB
    cmp r1, r0
    bhs gr_unlit
    adr.w r2, segcolours            @ the Stomp's screen has blue on top: BGR565
    ldrh.w r2, [r2, r1, lsl #1]
    lsrs r0, r2, #11
    ubfx r1, r2, #6, #5
    orr.w r0, r0, r1, lsl #5
    and r1, r2, #31
    orr.w r0, r0, r1, lsl #10
    bx lr
gr_unlit:
    movs r0, #0
    bx lr

gr_settings:                        @ GR Meter's settings into data + 52 for the frame: bit 0 Segment Size Small, bit 1 Show dB On, bit 2
    push {r4, lr}                   @ Segment Size Number
    ldr r0, =SEG_SIZE
    movs r1, #2
    bl gr_setting
    mul r4, r0, r0
    ldr r0, =SHOW_DB
    movs r1, #1
    bl gr_setting
    orr.w r0, r4, r0, lsl #1
    adr.w r1, data
    str r0, [r1, #52]
    pop {r4, pc}
gr_setting:                         @ r0 a record, r1 its last value -> r0 its value, 0, its default, past that and until the boot fills it
    ldrb r2, [r0, #8]
    ldr r0, [r0, #12]
    cmp r2, #0
    it eq
    moveq r0, #0
    cmp r0, r1
    it hi
    movhi r0, #0
    bx lr

gr_numbers:                         @ r8 gr_draw's bars, r11 the frame: each compressor's number, the largest reduction of its bars
    push {r4-r10, lr}               @ at [sp + 16 c]: its layout with that, 0 for none, x, y, its box's width
    sub sp, #32
    movs r9, #0
gr_num_comp:
    movs r4, #0                     @ its first bar's layout
    movs r6, #0                     @ its largest reduction: whole dB << 4 | tenths
    movs r5, #0
gr_num_bar:
    ldr.w r10, [r8, r5, lsl #2]
    cmp.w r10, #0
    beq gr_num_next
    mov r0, r5
    bl barat
    ldr r0, [r0, #B_COMP]
    cmp r0, r9
    bne gr_num_next
    cmp r4, #0
    it eq
    moveq r4, r10
    ubfx r0, r10, #18, #6
    lsls r0, r0, #4
    tst.w r10, #0x40
    itt ne
    andne r1, r10, #15
    orrne r0, r1
    cmp r0, r6
    it hi
    movhi r6, r0
gr_num_next:
    adds r5, #1
    cmp r5, #NBAR
    bne gr_num_bar
    add.w r12, sp, r9, lsl #4
    tst r4, #0x10                   @ Show dB Off, or no bar
    it eq
    moveq r4, #0
    str.w r4, [r12]
    beq gr_num_placed
    lsrs r0, r6, #4
    bfi r4, r0, #18, #6
    tst r4, #0x40
    itte ne
    bfine r4, r6, #0, #4
    movne r7, #NUM_W
    moveq r7, #NUM_WD
    str.w r4, [r12]
    str.w r7, [r12, #12]

    bl gr_edge                      @ r2 the first and r3 the last row, or column, + 1 of its bars; at Left and Right of all there, so
    mov r2, r0                      @ that a number lies beyond both compressors' bars. There Number, which has none, is at the edge
    movs r3, #0
    ubfx r0, r4, #8, #8
    cmp r0, #4
    it ne
    movwne r2, #W
    movs r5, #0
    tst r4, #0x40
    beq gr_num_span
    cbz r0, gr_num_span
    tst r0, #1
    beq gr_num_side
gr_num_span:
    ldr.w r10, [r8, r5, lsl #2]
    cmp.w r10, #0
    beq gr_num_span_next
    eor.w r0, r10, r4
    tst r0, #0xff00
    bne gr_num_span_next
    ubfx r0, r4, #8, #8
    cbz r0, gr_num_own
    tst r0, #1
    beq gr_num_in
gr_num_own:
    mov r0, r5
    bl barat
    ldr r0, [r0, #B_COMP]
    cmp r0, r9
    bne gr_num_span_next
gr_num_in:
    add.w r0, r8, r5, lsl #2
    ldr r0, [r0, #24]
    cmp r0, r2
    it lo
    movlo r2, r0
    ubfx r1, r10, #24, #7
    add r0, r1
    cmp r0, r3
    it hi
    movhi r3, r0
gr_num_span_next:
    adds r5, #1
    cmp r5, #NBAR
    bne gr_num_span
    ubfx r0, r4, #8, #8
    cbz r0, gr_num_across
    tst r0, #1
    bne gr_num_across
gr_num_side:
    cmp r0, #2
    itee eq
    addeq r1, r3, #1                @ Left: right of them, a column clear
    subne r1, r2, #1                @ Right: left of them
    subne r1, r1, r7
    mov r10, r1
    bl gr_gap                       @ between the paths' blocks: both rows' middle, two part below
    add.w r2, r0, #NUM_H / 2
    mov r1, r10
    b gr_num_at
gr_num_across:
    cmp r0, #1
    bne gr_num_end
    bl gr_strip
    cbnz r1, gr_num_end
    bic r4, r4, #0x10000            @ Top: at the right in Reverse too, below its bars (two stacks at XL end at row 51)
    add.w r12, sp, r9, lsl #4
    str.w r4, [r12]
    movs r2, #NUM_UNDER
    cmp r3, r2
    it hi
    movhi r2, r3
    movw r1, #W - 1
    subs r1, r1, r7
    b gr_num_at
gr_num_end:                         @ its middle on its bars' middle row, right of their end, in Reverse left
    adds r2, r2, r3
    subs r2, #1
    asrs r2, r2, #1
    subs r2, #NUM_H / 2
    movw r1, #W - 1
    subs r1, r1, r7
    tst r4, #0x10000
    it ne
    movne r1, #1
    bl gr_num_last
    cmp r2, r0
    it gt
    movgt r2, r0
    cmp r2, #0
    it lt
    movlt r2, #0
gr_num_at:
    add.w r12, sp, r9, lsl #4
    strd r1, r2, [r12, #4]
gr_num_placed:
    add.w r9, r9, #1
    cmp.w r9, #MAXC
    bne gr_num_comp

    ldr r4, [sp]                    @ two at one Position and end
    ldr r5, [sp, #16]
    cmp r4, #0
    it ne
    cmpne r5, #0
    beq gr_num_draw
    eor.w r0, r4, r5
    tst r0, #0xff00
    bne gr_num_draw
    ubfx r2, r4, #8, #8
    cbz r2, gr_num_ends
    tst r2, #1
    bne gr_num_ends
    ldr r1, [sp, #8]                @ Left, Right: the first above the second, whatever their Directions
    subs r1, #NUM_H / 2
    str r1, [sp, #8]
    adds r1, #NUM_H
    str r1, [sp, #24]
    b gr_num_draw
gr_num_ends:
    cmp r2, #1
    bne gr_num_same
    bl gr_strip
    cbnz r1, gr_num_same
    ldrd r1, r2, [sp, #4]           @ Top: the first left of the second, both in the lower one's row
    ldr r3, [sp, #12]
    subs r1, r1, r3
    subs r1, #1
    ldr r3, [sp, #24]
    cmp r2, r3
    it lo
    movlo r2, r3
    strd r1, r2, [sp, #4]
    str r2, [sp, #24]
    b gr_num_draw
gr_num_same:
    tst r0, #0x10000
    bne gr_num_draw
    mov r0, r2
gr_num_apart:                       @ else half each off the rows they share, then both back into their Position's room: r5 the upper one's,
    mov r5, sp                      @ r6 the lower one's; the second compressor's bars are above the first's but at Top
    add r6, sp, #16
    cmp r0, #1
    itt ne
    movne r6, r5
    addne r5, sp, #16
    ldr r2, [r5, #8]
    ldr r3, [r6, #8]
    subs r1, r3, r2
    rsbs r1, r1, #NUM_H
    ble gr_num_draw
    subs r2, r2, r1, lsr #1
    it mi
    movmi r2, #0
    bl gr_num_last
    subs r0, #NUM_H
    cmp r2, r0
    it gt
    movgt r2, r0
    str r2, [r5, #8]
    adds r2, #NUM_H
    str r2, [r6, #8]
gr_num_draw:
    movs r5, #0
gr_num_do:
    add.w r12, sp, r5, lsl #4
    ldm.w r12, {r1-r4}
    cbz r1, gr_num_done
    mov r0, r5
    bl gr_number
gr_num_done:
    adds r5, #1
    cmp r5, #MAXC
    bne gr_num_do
    add sp, #32
    pop {r4-r10, pc}

gr_strip:                           @ -> r1 nonzero while I/O Meters shows its strip, rows 54..63; keeps the others
    adr.w r1, gr_io
    ldr r1, [r1]
    cbz r1, gr_strip_none           @ not in this firmware
    ldr r1, [r1]
gr_strip_none:
    bx lr

gr_num_last:                        @ r4 a layout across -> r0 the last row a number's box may start at
    movw r0, #H - NUM_H
    tst r4, #0xff00
    it eq
    movweq r0, #BOTTOM + 1 - NUM_H  @ Middle: above the stock meter's scale
    bx lr

gr_edge:                            @ -> r0 the column behind Right's bars: the screen's edge, or EXP Display's; keeps r1..r3
    push {r1, r2}
    movw r0, #W
    adr.w r1, gr_exp
    ldr r1, [r1]
    cbz r1, gr_edge_done            @ not in this firmware
    ldrd r1, r2, [r1]
    orrs r1, r2
    it ne
    movwne r0, #EXP_EDGE
gr_edge_done:
    pop {r1, r2}
    bx lr

gr_gap:                             @ -> r0 the first of the 2 * NUM_H rows for the numbers at Left and Right: clear of the blocks and what
    push {r4, r5, lr}               @ they cost, but with both paths split, where 9 rows are free: halfway between path 1's and path 2's
    ldr r4, =INPUTS
    ldr r3, =ONE_PATH
    blx r3
    cbnz r0, gr_gap_one
    ldr r0, [r4, #IN_Y]             @ path 1's lower row
    cmp r0, #126
    it lo
    addlo r0, #SPLIT
    ldr.w r1, [r4, #IN_STEP + IN_Y] @ path 2's upper one
    sub.w r2, r1, r0
    cmp r2, #44 + 24 + 2 * NUM_H    @ a block is 24 rows up and down, what it costs ends 44 below its row's middle
    it ge
    addge r0, #44 - 24
    add r0, r1
    asrs r0, r0, #1
    subs r0, #NUM_H
    b gr_gap_there
gr_gap_one:
    ldr r3, =THE_PATH
    blx r3
    movs r1, #IN_STEP
    mla r4, r0, r1, r4
    ldr r0, [r4, #IN_Y]             @ above the only path's (upper) row
    subs r0, #24 + 2 + 2 * NUM_H
gr_gap_there:
    sub.w r1, r0, #SIDE_Y           @ no row a layout has: as with neither split
    cmp r1, #10 * SIDE_PITCH - 2 * NUM_H
    it hi
    movhi r0, #NUM_GAP
    pop {r4, r5, pc}

gr_number:                          @ r0 a compressor, r1 its layout with the number, r2 x, r3 y, r4 its box's width, r11 the frame: the
    push {r4-r8, lr}                @ number on the screen: "-18.1dB" (Number) or "-24dB" (Show dB)
    sub sp, #40                     @ [sp] TEXT's arguments, [sp, #20] the text's size, [sp, #28] the text
    mov r7, r0
    mov r5, r1
    mov r6, r2
    mov r8, r3
    adr.w r0, gr_box
    add.w r0, r0, r7, lsl #3
    movw r1, #W
    mla r1, r3, r1, r2
    strd r1, r4, [r0]
    mov r0, r7
    movs r1, #1
    bl gr_boxpass
    movs r0, #0
    strd r0, r0, [sp, #28]
    add r1, sp, #28
    ubfx r2, r5, #18, #6            @ whole dB
    ands r3, r5, #0x40
    it ne
    andne r3, r5, #15               @ tenths
    orrs.w r0, r2, r3
    beq gr_num_units                @ 0 dB has no sign
    movs r0, #'-'
    strb r0, [r1], #1
    movs r3, #10
    udiv r0, r2, r3
    cbz r0, gr_num_units
    mls r2, r0, r3, r2
    adds r0, #'0'
    strb r0, [r1], #1
gr_num_units:
    adds r2, #'0'
    strb r2, [r1], #1
    tst r5, #0x40
    beq gr_num_unit
    movs r0, #'.'
    strb r0, [r1], #1
    and r0, r5, #15
    adds r0, #'0'
    strb r0, [r1], #1
gr_num_unit:
    movs r0, #'d'
    strb r0, [r1], #1
    movs r0, #'B'
    strb r0, [r1]
    ubfx r0, r5, #8, #8             @ its text toward the bars' end: at the box's left at Left and in Reverse across, else at its right
    cmp r0, #2
    beq gr_num_left
    cmp r0, #4
    beq gr_num_right
    tst r5, #0x10000
    bne gr_num_left
gr_num_right:
    add r0, sp, #20
    add r1, sp, #28
    movs r2, #8
    movs r3, #0
    ldr r12, =TEXT_SIZE
    blx r12
    ldr r0, [sp, #20]
    adds r6, r6, r4
    subs r6, r6, r0
    subs r6, #4
gr_num_left:
    adds r3, r6, #2
    movs r0, #0                     @ font 0, its anchor the top left
    movs r1, #1
    ldr r2, =NUM_WHITE
    strd r8, r0, [sp]
    strd r2, r0, [sp, #8]
    str r1, [sp, #16]
    mov r0, r11
    add r1, sp, #28
    movs r2, #8
    ldr r12, =TEXT
    blx r12
    mov r0, r7
    movs r1, #2
    bl gr_boxpass
    add sp, #40
    pop {r4-r8, pc}

gr_boxpass:                         @ r0 a compressor's box, r11 the frame, r1 the pass: 0 off the screen, what it covered back where its
    push {r4-r10, lr}               @ own pixels are; 1 keep what the screen has there and blank it; 2 keep what was drawn into it
    mov r4, r1
    adr.w r5, gr_box
    add.w r5, r5, r0, lsl #3
    ldrd r6, r9, [r5]               @ where it is (y * W + x), 0 off the screen, and its width
    cbz r6, gr_box_done
    movw r2, #2 * NUM_ROOM
    ldr r3, =NUM_SAVE
    mla r2, r0, r2, r3              @ what it covers
    addw r3, r2, #NUM_ROOM          @ what it drew
    add.w r6, r11, r6, lsl #1
    movs r7, #NUM_H
gr_box_row:
    sub.w r8, r6, r11               @ Breathing Line's mark in its rows above the line, else 0
    ldr r0, =BL_AT
    sub.w r8, r8, r0
    cmp.w r8, #BL_BYTES
    ite lo
    movwlo r8, #0x8000
    movwhs r8, #0
    mov r0, r9
gr_box_px:
    ldrh r1, [r6]
    cmp r4, #1
    beq gr_box_take
    bhi gr_box_keep
    ldrh.w r12, [r3]
    cmp r1, r12
    itt eq
    ldrheq r1, [r2]
    strheq r1, [r6]
    b gr_box_next
gr_box_take:
    tst.w r1, r8
    it ne
    movne r1, #0
    strh r1, [r2]
    movs r1, #NUM_DARK
    strh r1, [r6]
    b gr_box_next
gr_box_keep:
    bic.w r1, r1, r8                @ no mark in ours: Breathing Line would clear them
    strh r1, [r6]
    strh r1, [r3]
gr_box_next:
    adds r6, #2
    adds r2, #2
    adds r3, #2
    subs r0, #1
    bne gr_box_px
    rsb.w r0, r9, #W
    add.w r6, r6, r0, lsl #1
    subs r7, #1
    bne gr_box_row
    cbnz r4, gr_box_done
    str r4, [r5]
gr_box_done:
    pop {r4-r10, pc}

gr_fill:                            @ r0 x, r1 y, r2 w, r3 h, r12 the colour; r11 the frame
    push {r4, r5, lr}
    mov.w r4, #W
    mla r0, r1, r4, r0
    add.w r0, r11, r0, lsl #1
    subs r4, r4, r2
    lsls r4, r4, #1                 @ from a row's end to the next one's start
gr_fill_row:
    mov r5, r2
gr_fill_px:
    strh r12, [r0], #2
    subs r5, #1
    bne gr_fill_px
    add r0, r4
    subs r3, #1
    bne gr_fill_row
    pop {r4, r5, pc}

gr_line:                            @ the line's two rects marked for their next draw, as their setters mark them
    push {r4, lr}
    ldr r3, =WLOCK
    blx r3
    ldr r0, =TRACK
    ldr r0, [r0, #0x18]
    ldr r3, =DIRTY
    blx r3
    ldr r0, =THUMB
    ldr r0, [r0, #0x18]
    ldr r3, =DIRTY
    blx r3
    ldr r3, =WUNLOCK
    blx r3
    pop {r4, pc}

gr_unlink:                          @ r1 a subscription: off its block's list, wherever it is in it, or not in it at all (the
    push {r4-r6, lr}                @ stock meter's end empties the list). Its own next stays: the dispatcher walks the list without
    mov r5, r1                      @ the lock and may be at it
    ldr r0, [r5]                    @ its key (the slot), which starts with the block's handle: the object the list is in
    cbz r0, gr_unlinked
    ldr r4, [r0]
    cbz r4, gr_unlinked
    ldr r0, [r4]
    ldr r3, =OBJ_LOCK
    blx r3
    add.w r1, r4, #0x18             @ where the pointer to a node is: the list's head, then each node + 0xc
gr_unlink_at:
    ldr r2, [r1]
    cbz r2, gr_unlink_done
    cmp r2, r5
    beq gr_unlink_found
    add.w r1, r2, #0xc
    b gr_unlink_at
gr_unlink_found:
    ldr r2, [r5, #0xc]
    str r2, [r1]
gr_unlink_done:
    ldr r0, [r4]
    ldr r3, =OBJ_UNLOCK
    blx r3
gr_unlinked:
    pop {r4-r6, pc}

.ltorg
.balign 4
gr_io:                              @ right before gr_top: where I/O Meters has its setting as this paint read it, 0 without it
    .word 0                         @ (tools/patch_floor_iometer.py)
gr_top:                             @ right before gr_exp: the first row of the bars at Middle in Reverse, lit or not, 0 for none; the lower
    .word 0                         @ text of EXP Display keeps clear of it, so it stays where it is while they come and go
gr_exp:                             @ right before gr_covered: where EXP Display has its two settings as last painted, 0 without it
    .word 0                         @ (tools/patch_floor_exp_display.py)
gr_covered:                         @ nonzero while lights or a number at Middle cover the line
    .word 0
gr_box:                             @ each compressor's number: where its box is (y * W + x), 0 off the screen, and its width
    .space MAXC * 8
lights:                             @ a compressor pedal's GR lights, 1 2 3 4 6 8 10 14 19 25 dB, in 1/256 octaves
    .hword 43, 85, 128, 170, 255, 340, 425, 595, 808, 1063
colours:                            @ lights 1..10
    .word 0x00ff00, 0x66ff00, 0xb3ff00, 0xffff00, 0xffd000, 0xffa500, 0xff7f00, 0xff5500, 0xff2a00, 0xff0000
segcolours:                         @ Segments 1..24 dB, green to red, in the screen's 5-6-5
    .hword 0x26e3, 0x26e5, 0x26e7, 0x26e9, 0x26ec, 0x26ee, 0xef2, 0xef4, 0xef6, 0xef8, 0xefb, 0xefd, 0x67f, 0x5bf, 0x4ff, 0x45f
    .hword 0x39f, 0x2df, 0x21f, 0x1bf, 0x15f, 0x11f, 0xbf, 0x5f
gr_shape:                           @ along a bar: from one light to the next, its length, the first one, both ends' sum
    .hword PITCH, LIGHT_W, 2, W                                 @ across, lights
    .hword 30, 26, 2, W                                         @ ... segments
    .hword SIDE_PITCH, SIDE_H, SIDE_Y, 2 * SIDE_Y + 10 * SIDE_PITCH - 2     @ down, lights
    .hword 10, 8, SIDE_Y, 2 * SIDE_Y + 10 * SIDE_PITCH - 2      @ ... segments
comps:                              @ the compressor models' names, from gr.inc
    COMP_NAMES
knobat:                             @ the index of each one's first GR knob (Mtr Position), from gr.inc
    COMP_KNOBS
.balign 2
events:                             @ the events' names, from gr.inc
    EVENTS
.balign 4
data:                               @ 0 shown reduction (Q16), 4 a slot gone silent (bars -> sync), 12 a paint has run, 16 repaint,
    .space 68                       @ 20 a meter shows, 24 unused here, 28 frames, 36 unused here, 40 bar 0's layout, 52 GR Meter's settings
                                    @ (gr_settings), 64 a hold (never set here)
farbase:
abo_at:                             @ -> r0 abo
    adr.w r0, abo
    bx lr

barat:                              @ r0 a bar -> r0 its record in btab; keeps r2, r3
    ldr r1, =btab - farbase
    add.w r0, r1, r0, lsl #5
    adr.w r1, farbase
    add r0, r1
    bx lr

bars:                               @ from the frame: a bar for each event of each compressor whose Mtr Size is on, NBAR at most,
    push {r4-r11, lr}               @ into btab -> r1 bar 0's layout, 0 for none; r0 nonzero when a bar's layout or place changed
    sub sp, #28                     @ [sp, #0..#16] the room taken at each Position so far, [sp, #20] changed, [sp, #24] bar 0's
    movs r0, #0                     @ reduction
    movs r1, #0
bclear:
    str r0, [sp, r1]
    adds r1, #4
    cmp r1, #28
    bne bclear
    bl abo_at
    mov r9, r0
    movs r0, #0
    bl barat
    mov r10, r0
    movs r11, #0                    @ bars laid
    movs r7, #0                     @ the compressor
bcomp:
    ldr r0, [r9, #A_NC]
    cmp r7, r0
    bhs brest
    add.w r4, r9, #A_TAB
    add.w r4, r4, r7, lsl #5
    ldr r6, [r4, #16]               @ its first slot
    ldr r8, [r4, #20]               @ its events
    movs r5, #0                     @ the room its bars before took: the offset within it
.if !GR_XL
    cmp r8, #1
    bls bev
    ldr r0, [r4, #24]               @ a stack at Middle starts lower, on Home while no other bar is there
    uxtb r1, r0
    cbz r1, bev
    ubfx r1, r0, #16, #8
    cbnz r1, bev
    subs r5, #STACK_DROP
    ldr r0, [sp, #0]
    cbnz r0, bev
    str r5, [sp, #0]
.endif
bev:
    cmp r8, #0
    beq bnextc
    cmp r11, #NBAR
    beq brest
    ldr r1, [r6, #S_AGE]
    adds r1, #1
    str r1, [r6, #S_AGE]
    ldr r0, [r6, #S_VAL]
    cmp.w r1, #2 * STALE
    bhs bquiet                      @ silent after the new subscription too: 0 dB, and from the start again
    cmp.w r1, #STALE
    bne bread                       @ the last value stays until the new subscription's first event
    ldr r2, =data - farbase         @ the first silent frame: ask for a paint, whose sync subscribes afresh
    adr.w r3, farbase
    add r2, r3
    movs r3, #1
    str r3, [r2, #4]
    str r3, [r2, #16]
    b bread
bquiet:
    movs r0, #0
    str r0, [r6, #S_VAL]
    str r0, [r6, #S_AGE]
bread:
    bl fdb
    mov r2, r0
    cmp r11, #0
    it eq
    streq r0, [sp, #24]
    ldr r3, [r4, #24]
    ldr r0, [r4, #20]
    bl barword
    cmp r0, #0
    beq bnextc                      @ Mtr Size Off, or its knobs not read yet
    ubfx r1, r0, #8, #8             @ Position
    ubfx r2, r0, #24, #7
    adds r2, #2                     @ a bar's room: its thickness and a 2 px gap
    mov r12, sp
    add.w r12, r12, r1, lsl #2
    ldr r3, [r12]                   @ the room taken at its Position: its offset on Home
    adds r1, r3, r2
    str r1, [r12]
    ldr r1, [r10, #0]
    cmp r1, r0
    bne bchange
    ldr r1, [r10, #4]
    ldr r12, [r4]
    cmp r1, r12
    bne bchange
    ldr r1, [r10, #8]
    cmp r1, r3
    bne bchange
    ldr r1, [r10, #12]
    cmp r1, r5
    beq bsame
bchange:
    str r0, [sp, #20]
bsame:
    str r0, [r10, #0]
    ldr r1, [r4]
    str r1, [r10, #4]
.if !GR_XL
    str r7, [r10, #28]              @ its compressor, 0 or 1: its number's
.endif
    str r3, [r10, #8]
    str r5, [r10, #12]
    add r5, r2
    adds r10, #BAR
    adds r11, #1
    adds r6, #SLOT
    subs r8, #1
    b bev
bnextc:
    adds r7, #1
    b bcomp
brest:                              @ the bars left over: none
    cmp r11, #NBAR
    beq bsdone
    ldr r0, [r10, #0]
    cbz r0, bnone
    str r0, [sp, #20]
bnone:
    movs r0, #0
    str r0, [r10, #0]
    adds r10, #BAR
    adds r11, #1
    b brest
bsdone:
    movs r0, #0
    bl barat
    ldr r1, [r0, #0]
    ldr r2, [sp, #24]
    cmp r1, #0
    it eq
    moveq r2, #0
    ldr r0, [sp, #20]
    add sp, #28
    pop {r4-r11, pc}

fdb:                                @ r0 a float, dB -> r0 its magnitude in 1/256 octaves (x 256 / 6.0206), 0..1500; keeps r2
    ubfx r1, r0, #23, #8            @ the biased exponent E: |r0| = m 2^(E - 150), m the 24-bit mantissa
    cmp r1, #100
    blo fzero
    cmp r1, #134
    bhs fmax                        @ 128 dB and more
    ubfx r0, r0, #0, #23
    orr r0, r0, #0x800000
    movw r3, #10885                 @ 256 / 6.0206 in Q8
    umull r0, r3, r0, r3
    rsb r1, r1, #158                @ m x 10885 >> (158 - E), a shift of 25 and more
    cmp r1, #32
    bhs fhigh
    lsrs r0, r0, r1
    rsb r1, r1, #32
    lsl r3, r3, r1
    orrs r0, r0, r3
    b fclip
fhigh:
    subs r1, #32
    lsr r0, r3, r1
fclip:
    movw r1, #1500
    cmp r0, r1
    it hi
    movhi r0, r1
    bx lr
fmax:
    movw r0, #1500
    bx lr
fzero:
    movs r0, #0
    bx lr

fstep:                              @ r0 a float, 0..1, r1 a list's last step -> r0 the step, round(r0 x r1)
    ubfx r3, r0, #23, #8
    cmp r3, #100
    blo fszero
    cmp r3, #127
    bhi fstop                       @ 2 and more (never: the getter's value is 0..1)
    ubfx r0, r0, #0, #23
    orr r0, r0, #0x800000
    lsls r1, r1, #1
    mul r0, r0, r1
    rsb r3, r3, #150
    lsrs r0, r0, r3                 @ twice the step, then rounded
    adds r0, #1
    lsrs r0, r0, #1
    bx lr
fstop:
    mov r0, r1
    bx lr
fszero:
    movs r0, #0
    bx lr

knob:                               @ r0 a block ID, r1 a parameter index -> r0 its value (a float, 0..1), or -1
    push {r4-r6, lr}                @ the Edit view's knob drawer's getter: it takes the model's lock itself, so never under ours
    sub sp, #0x50                   @ [sp, #8] the request (0x30), [sp, #0x38] its out, [sp, #0x40] its text
    mov r4, r0
    mov r5, r1
    add r0, sp, #8
    movs r1, #0
    movs r2, #12
kzero:
    str r1, [r0], #4
    subs r2, #1
    bne kzero
    mvn r0, #1
    str r0, [sp, #8]                @ -2: the block's first model
    str r5, [sp, #12]               @ the parameter's index in it; flag 0 at +8
    ldr r3, =GR_CTX
    blx r3
    mov r1, r4
    add r2, sp, #8
    add r3, sp, #0x38
    add r6, sp, #0x40
    str r6, [sp]
    movs r6, #9
    str r6, [sp, #4]
    ldr r6, =GR_KNOB_GET
    blx r6
    cmp r0, #0
    ite ge
    ldrge r0, [sp, #0x18]           @ the request + 0x10: the knob's position
    mvnlt r0, #0
    add sp, #0x50
    pop {r4-r6, pc}

live:                               @ r0 the DSP model, r1 a handle, under its lock -> r0 1 when a block of the preset has it
    push {r4, lr}
    movs r4, #0
lnext:
    movs r2, #0x54
    mla r3, r4, r2, r0
    ldr r3, [r3, #0x14]
    cmp r3, #0x4b
    bhi lskip
    add.w r2, r0, #0x5000
    ldr r2, [r2, #0x60]
    add.w r2, r2, r3, lsl #2
    ldr r2, [r2, #0x24]
    cbz r2, lskip
    ldrb r3, [r2, #5]
    cmp r3, #1
    bne lskip
    ldr r3, [r2, #0x34]
    cmp r3, r1
    beq lyes
lskip:
    adds r4, #1
    cmp r4, #32
    bne lnext
    movs r0, #0
    pop {r4, pc}
lyes:
    movs r0, #1
    pop {r4, pc}

drop:                               @ r9 abo, r0 the DSP model (0 for none): every subscription off. The unsubscribe walks the
    push {r4-r8, lr}                @ block's own subscriber list, so only a block still in the preset gets one; a block gone
    mov r8, r0                      @ from it took its list with it
    ldr r5, [r9, #A_NS]
    movs r0, #0
    str r0, [r9, #A_NC]
    str r0, [r9, #A_NS]
    add.w r6, r9, #EVS
    cbz r5, ddone
    cmp r8, #0
    beq ddone
    movs r0, #0
    ldr r3, =GR_DSP_LOCK
    blx r3
dnext:
    cbz r5, dunlock
    mov r0, r8
    ldr r1, [r6]                    @ the slot's key: its block's handle
    bl live
    cbz r0, dskip
    movs r0, #0
    add.w r1, r6, #S_SUB
    bl gr_unlink
dskip:
    adds r6, #SLOT
    subs r5, #1
    b dnext
dunlock:
    movs r0, #0
    ldr r3, =GR_DSP_UNLOCK
    blx r3
ddone:
    pop {r4-r8, pc}

.thumb_func
event:                              @ r0 the message: +0xc the event's value, a float in dB; r1 its slot
    ldr r2, [r0, #0xc]
    str r2, [r1, #S_VAL]
    movs r2, #0
    str r2, [r1, #S_AGE]
    bx lr

sync:                               @ from a paint, under no lock of ours: the preset's compressors, their events and knobs
    push {r4-r11, lr}
    sub sp, #0x60                   @ [sp] the subscribe's fifth argument, [sp, #8] the scan: MAXC x {ID, handle, model, first knob};
    ldr r10, =data - farbase        @ data, comps, knobat and events are past adr's reach from here
    adr.w r0, farbase
    add r10, r0
    movs r0, #1
    str r0, [r10, #12]              @ a paint has run: the frame may lay out
    bl abo_at
    mov r9, r0
    movs r6, #0                     @ compressors found
    ldr r5, =GR_DSP_PTR
    ldr r5, [r5]
    cmp r5, #0
    beq scanned
    movs r0, #0
    ldr r3, =GR_DSP_LOCK
    blx r3
    movs r4, #0                     @ the block record
scan:
    movs r2, #0x54
    mla r0, r4, r2, r5
    ldr r0, [r0, #0x14]             @ the block's handle among the preset's nodes, as selected reads it
    cmp r0, #0x4b
    bhi snext
    add.w r1, r5, #0x5000
    ldr r1, [r1, #0x60]
    add.w r1, r1, r0, lsl #2
    ldr r1, [r1, #0x24]
    cbz r1, snext
    ldrb r2, [r1, #5]
    cmp r2, #1
    bne snext                       @ kind 1: a block object
    ldr r2, [r1, #0x54]             @ its model
    ldr r3, =comps - farbase
    adr.w r0, farbase
    add r3, r0
    movs r7, #0
scomp:
    ldrh r0, [r3, r7, lsl #1]
    cmp r0, r2
    beq sfound
    adds r7, #1
    cmp r7, #COMP_COUNT
    bne scomp
    b snext
sfound:
    add.w r3, sp, #8
    add.w r3, r3, r6, lsl #4
    and r0, r4, #15                 @ record 16 p + k is ID 20 p + k + 1 on path p's first row, + 3 on its second
    cmp r0, #8
    ite lo
    addlo r0, #1
    addhs r0, #3
    lsr.w r12, r4, #4
    add.w r12, r12, r12, lsl #2
    add.w r0, r0, r12, lsl #2
    str r0, [r3]
    ldr r0, [r1, #0x34]             @ the block's handle among the events' owners
    str r0, [r3, #4]
    str r2, [r3, #8]
    ldr r0, =knobat - farbase
    adr.w r12, farbase
    add r0, r12
    ldrb r0, [r0, r7]
    str r0, [r3, #12]
    adds r6, #1
    cmp r6, #MAXC
    beq sunlock
snext:
    adds r4, #1
    cmp r4, #32
    bne scan
sunlock:
    movs r0, #0
    ldr r3, =GR_DSP_UNLOCK
    blx r3
scanned:
    ldr r0, [r10, #4]               @ a slot silent for a second (bars): subscribe afresh
    cbz r0, quiet
    movs r0, #0
    str r0, [r10, #4]
    b resub
quiet:
    ldr r0, [r9, #A_NC]             @ the same compressors as subscribed to: keep their subscriptions
    cmp r0, r6
    bne resub
    movs r7, #0
same:
    cmp r7, r6
    beq keyck
    add.w r0, sp, #8
    add.w r0, r0, r7, lsl #4
    add.w r1, r9, #A_TAB
    add.w r1, r1, r7, lsl #5
    ldr r2, [r0]
    ldr r3, [r1]
    cmp r2, r3
    bne resub
    ldr r2, [r0, #4]
    ldr r3, [r1, #4]
    cmp r2, r3
    bne resub
    ldr r2, [r0, #8]
    ldr r3, [r1, #8]
    cmp r2, r3
    bne resub
    adds r7, #1
    b same
keyck:                              @ the same ID, handle and model are no proof that its events are: a preset or an edit buffer
    cmp r6, #0
    beq knobs                       @ loaded over USB rebuilds the block, whose events are new records. Each slot's key (handle,
    movs r0, #0                     @ record + 0x10, record + 0xc's byte) against the record the block gives now
    ldr r3, =GR_DSP_LOCK
    blx r3
    add.w r0, r5, #0x5000
    ldr r8, [r0, #0x68]
    movs r7, #0
kkcomp:
    add.w r4, r9, #A_TAB
    add.w r4, r4, r7, lsl #5
    ldr r11, [r4, #16]              @ its first slot
    movs r0, #0
    str r0, [sp, #0x40]             @ the events found again
    ldr r10, =events - farbase
    adr.w r0, farbase
    add r10, r0
    movs r0, #EV_COUNT
    str r0, [sp, #0x44]
kkev:
    ldr r1, [sp, #0x40]
    ldr r0, [r4, #20]
    cmp r1, r0
    bhs kkdone                      @ every subscribed event checked
    movs r2, #SLOT
    mla r3, r1, r2, r11
    add.w r3, r3, #S_REC
    ldrh r2, [r10], #2
    mov r0, r8
    ldr r1, [r4, #4]
    ldr r12, =GR_EVENT
    blx r12
    cmp r0, #0
    blt kkskip
    ldr r1, [sp, #0x40]
    movs r2, #SLOT
    mla r2, r1, r2, r11
    ldr r0, [r2, #0x20]
    ldr r3, [r2, #4]
    cmp r0, r3
    bne kkbad
    ldrb r0, [r2, #0x1c]
    ldrb r3, [r2, #8]
    cmp r0, r3
    bne kkbad
    adds r1, #1
    str r1, [sp, #0x40]
kkskip:
    ldr r0, [sp, #0x44]
    subs r0, #1
    str r0, [sp, #0x44]
    bne kkev
kkdone:
    ldr r1, [sp, #0x40]
    ldr r0, [r4, #20]
    cmp r1, r0
    blo kkbad                       @ an event the block no longer has
    adds r7, #1
    cmp r7, r6
    bne kkcomp
    movs r0, #0
    ldr r3, =GR_DSP_UNLOCK
    blx r3
    b knobs
kkbad:
    movs r0, #0
    ldr r3, =GR_DSP_UNLOCK
    blx r3
resub:
    mov r0, r5
    bl drop
    cmp r6, #0
    beq knobs
    movs r0, #0
    ldr r3, =GR_DSP_LOCK
    blx r3
    add.w r0, r5, #0x5000
    ldr r8, [r0, #0x68]             @ the events' owner table
    add.w r11, r9, #EVS
    movs r7, #0                     @ the compressor
subcomp:
    add.w r0, sp, #8
    add.w r0, r0, r7, lsl #4
    add.w r4, r9, #A_TAB
    add.w r4, r4, r7, lsl #5
    ldr r1, [r0]
    str r1, [r4]
    ldr r1, [r0, #4]
    str r1, [r4, #4]
    ldr r1, [r0, #8]
    str r1, [r4, #8]
    ldr r1, [r0, #12]
    str r1, [r4, #12]
    str r11, [r4, #16]
    movs r0, #0
    str r0, [r4, #20]
    str r0, [r4, #24]
    ldr r10, =events - farbase
    adr.w r0, farbase
    add r10, r0
    movs r5, #EV_COUNT
subev:
    ldr r0, [r9, #A_NS]
    cmp r0, #NSLOT
    beq subdone
    ldrh r2, [r10], #2              @ the event's name
    mov r0, r8
    ldr r1, [r4, #4]
    add.w r3, r11, #S_REC
    ldr r12, =GR_EVENT
    blx r12
    cmp r0, #0
    blt subskip                     @ the block has no such event
    ldr r0, [r4, #4]                @ the key: handle, record + 0x10, record + 0xc's byte (Floor 0x2814e2f0)
    ldr r1, [r11]
    str r0, [r11]
    subs r1, r1, r0                 @ 0: the event this slot had before, whose last value stays until the next one comes
    ldr r0, [r11, #0x20]
    ldr r2, [r11, #4]
    str r0, [r11, #4]
    subs r2, r2, r0
    orrs r1, r2
    ldrb r0, [r11, #0x1c]
    ldrb r2, [r11, #8]
    strb r0, [r11, #8]
    subs r2, r2, r0
    orrs r1, r2
    beq subkept
    movs r0, #0
    str r0, [r11, #S_VAL]
    str r0, [r11, #S_AGE]
subkept:
    str r11, [sp]                   @ the callback's context, fifth argument: its slot
    add.w r1, r11, #S_SUB
    mov r2, r11
    adr.w r3, event
    orr r3, r3, #1
    ldr r12, =GR_SUBSCRIBE
    blx r12
    ldr r0, [r4, #20]
    adds r0, #1
    str r0, [r4, #20]
    ldr r0, [r9, #A_NS]
    adds r0, #1
    str r0, [r9, #A_NS]
    add.w r11, r11, #SLOT
subskip:
    subs r5, #1
    bne subev
subdone:
    adds r7, #1
    str r7, [r9, #A_NC]
    cmp r7, r6
    bne subcomp
    movs r0, #0
    ldr r3, =GR_DSP_UNLOCK
    blx r3
knobs:                              @ each compressor's knobs, through the getter: 0x6B, Position, Direction, Thickness
    movs r7, #0
kcomp:
    ldr r0, [r9, #A_NC]
    cmp r7, r0
    bhs sdone
    add.w r4, r9, #A_TAB
    add.w r4, r4, r7, lsl #5
    movs r5, #0x6b
    movs r8, #0
kone:
    ldr r0, [r4]
    ldr r1, [r4, #12]
    add r1, r8
    bl knob
    cmn r0, #1
    beq kbad
    cmp r8, #1
    ite eq
    moveq r1, #1                    @ Direction: Normal, Reverse
    movne r1, #4                    @ Position, Thickness: five steps
    bl fstep
    orr.w r5, r0, r5, lsl #8
    adds r8, #1
    cmp r8, #3
    bne kone
    b kset
kbad:
    movs r5, #0
kset:
    str r5, [r4, #24]
    adds r7, #1
    b kcomp
sdone:
    add sp, #0x60
    pop {r4-r11, pc}
.ltorg
.balign 4
abo:                                @ the compressors subscribed to (sync), then their events' subscriptions at EVS
    .space EVS + NSLOT * SLOT
btab:                               @ the bars (bars), BAR bytes each
    .space NBAR * BAR
