@ floor_exp_display.s - EXP Display on the Helix Floor's Home screen (tools/patch_floor_exp_display.py; the HX Stomp's src/m4/exp_display.s):
@ the positions of one or two of EXP 1, EXP 2 and EXP 3 as bars at the screen's edges, each with its name and 0..100 beside it.
@   exp_drive     every value a controller drives its assignments with (the pedals, MIDI CC 1-3, the re-drive after a load under
@                 EXP Position Global): EXP 1..3's is kept, and that controller is live
@   exp_restore   a preset's controllers go to their stored values: EXP 1..3 are stale until they move, unless EXP Position is Global
@   exp_snapshot  a snapshot is recalled: the same for those whose EXP Position is Snapsht
@   exp_tick      before the short message's 100 Hz tick: every REQUEST_US a repaint of the Home view when a side would draw something
@                 else. No setting's accessor, no float
@   exp_home      the Home view's paint: what the last paint had of ours goes black, the paint before ours, then the two sides
@ A stale controller's bar is an outline: what it moves is at the stored value, not where the pedal stands.
@ The names and numbers stand between path 1's lower row and path 2's upper row (geometry).
@ Position independent. The build puts VIRTUAL_GET (patch_floor_virtual.head) in front.
.syntax unified
.thumb
.fpu fpv4-sp-d16

.equ DRIVE_REST, 0x280a7959         @ (ctx, controller, 0, float bits), behind its two pushes
.equ RESTORE_REST, 0x280aa841
.equ SNAPSHOT_REST, 0x280db1f5      @ (snapshots, index)
.equ SNAPSHOT_BUSY, 0x19b1          @ not 0: the recall returns at once
.equ HOME_VIEW, 0x2818c21c          @ its word 0 is 1 while the home view is the active screen
.equ REDRAW, 0x2808a061             @ (1, 0): a repaint of the home view's list
.equ CLOCK, 0x28156d11              @ () -> µs
.equ ONE_PATH, 0x28091ead           @ () -> 1 while Home shows a single path
.equ THE_PATH, 0x28091e89           @ () -> which
.equ TEXT, 0x2808c761               @ (frame, text, its size, x, y, font, 0xRRGGBB, anchor, 0 or 1: without its black)
.equ TEXT_SIZE, 0x2808c4d1          @ (out {width, height}, text, its size, font)
.equ STORE_VALUE, 0x284e80ac + 12   @ the main store's records, 40 bytes each
.equ EXP1_POSITION, 66              @ EXP Position of EXP 1, 2, 3: 0 Snapsht, 1 Preset, 2 Global
.equ EXP2_POSITION, 71
.equ EXP3_POSITION, 72
.equ GLOBAL, 2

.equ INPUTS, 0x9e4                  @ in the view: path 1's two input images, the outputs', 0x4c apart, path 2's 0x98 behind them
.equ OUTPUTS, 0xb14
.equ I_Y, 0x10                      @ an image: its picture at 0, its middle's row, whether it shows
.equ I_SHOWN, 0x1d
.equ TALL_FIRST, 0xa6               @ the pictures of an output to path 2: 66 rows high, every other input and output 38
.equ TALL_LAST, 0xb7

.equ REQUEST_US, 45000
.equ W, 800                         @ the frame: 800 x 480 RGB555, rows from the top
.equ BAR_Y, 84
.equ BAR_H, 228
.equ BAR_W, 6
.equ LEFT_X, 0
.equ RIGHT_X, 794
.equ BOX_X, 8                       @ the text's box, from the bar's side: 8..44 and 755..791
.equ BOX_W, 37
.equ BOX_RIGHT, 755
.equ BOX_Y, 183                     @ path 1's lower row ends at 181, path 2's upper row starts at 215
.equ BOX_H, 31
.equ BOX_HIGH, BOX_Y - 90           @ clear of every row while a single path is shown
.equ NAME_W, 30
.equ CELL, 2
.equ NUMBER_Y, 11                   @ the number's row in the box; its digits are rows 2..18 of the text
.equ FONT, 0                        @ 10_regularFont
.equ TRACK, 0x14a5
.equ MARK, 0x294a
.equ GREY, 0x666666

.equ D_VAL, 0                       @ exp_data: each controller's value (float bits | bit 31), 0 for none yet
.equ D_STALE, 12                    @ ... and a byte: stored values rule until it moves
.equ D_LAST, 16                     @ the clock at the last look
.equ D_SIDE, 20                     @ left, right: 0 or its controller, as the last paint read it
.equ D_DRAWN, 28                    @ ... what it drew (state)
.equ D_BOX, 36                      @ ... its text box's first row, 0 for nothing drawn
.equ S_NUMBER, 0                    @ state: 0..100, the bar's lit rows from bit 8, stale, valid
.equ S_ROWS, 8
.equ S_STALE, 30
.equ S_VALID, 31

.thumb_func
.global exp_drive
exp_drive:                          @ (ctx, controller, 0, float bits)
    push {r4-r11, lr}
    vpush {d8-d10}
    subs r4, r1, #1
    cmp r4, #2
    bhi 1f
    adr.w r5, exp_data
    adds r6, r5, r4
    movs r7, #0
    strb r7, [r6, #D_STALE]
    orr r7, r3, #0x80000000
    str.w r7, [r5, r4, lsl #2]
1:  ldr.w pc, drive_rest

.thumb_func
.global exp_restore
exp_restore:
    push {r4-r11, lr}
    vpush {d8}
    adr.w r4, exp_data
    movs r5, #1
    strb r5, [r4, #D_STALE]
    strb r5, [r4, #D_STALE + 1]
    strb r5, [r4, #D_STALE + 2]
    ldr.w pc, restore_rest

.thumb_func
.global exp_snapshot
exp_snapshot:                       @ (snapshots, index)
    push {r4-r11, lr}
    vpush {d8}
    movw r4, #SNAPSHOT_BUSY
    ldrb r4, [r0, r4]
    cbnz r4, 3f
    adr.w r4, exp_data
    adr.w r5, positions
    movs r6, #0
1:  ldr.w r7, [r5, r6, lsl #2]
    ldr r7, [r7]
    cbnz r7, 2f
    adds r7, r4, r6
    mov.w r8, #1
    strb.w r8, [r7, #D_STALE]
2:  adds r6, #1
    cmp r6, #3
    bne 1b
3:  ldr.w pc, snapshot_rest

.thumb_func
.global exp_tick
exp_tick:                           @ the listener's arguments go on to the tick before ours
    push {r0-r7, lr}
    sub sp, #4
    adr.w r4, exp_data
    ldrd r0, r1, [r4, #D_SIDE]
    orrs r0, r1
    beq 9f                          @ both Off
    ldr r3, =CLOCK
    blx r3
    ldr r1, [r4, #D_LAST]
    subs r1, r0, r1
    ldr r2, =REQUEST_US
    cmp r1, r2
    blo 9f
    str r0, [r4, #D_LAST]
    ldr r0, =HOME_VIEW
    ldr r0, [r0]
    cmp r0, #1
    bne 9f
    movs r5, #0
1:  add.w r6, r4, r5, lsl #2
    ldr r0, [r6, #D_SIDE]
    bl state
    ldr r1, [r6, #D_DRAWN]
    cmp r0, r1
    bne 2f
    adds r5, #1
    cmp r5, #2
    bne 1b
    b 9f
2:  movs r0, #1
    movs r1, #0
    ldr r3, =REDRAW
    blx r3
9:  add sp, #4
    pop {r0-r7, lr}
    ldr.w pc, exp_next_tick

state:                              @ r0 a side's controller, 0 Off, r4 exp_data -> r0 what it draws, 0 for Off; keeps r4-r7
    cbz r0, 9f
    subs r0, #1
    ldr.w r1, [r4, r0, lsl #2]
    cbz r1, 8f                      @ no value yet: no pedal, or not its turn (EXP 2 on the built-in pedal)
    adds r2, r4, r0
    ldrb r2, [r2, #D_STALE]
    adr.w r3, positions
    ldr.w r3, [r3, r0, lsl #2]
    ldr r3, [r3]
    cmp r3, #GLOBAL
    it eq
    moveq r2, #0
    ubfx r0, r1, #23, #8            @ the float, 0..1, in 1/65536
    ubfx r1, r1, #0, #23
    orr r1, r1, #0x800000
    rsbs r0, r0, #134
    cmp r0, #7
    itt le
    movle r1, #0x10000              @ 1 or more
    ble 1f
    cmp r0, #31
    it hi
    movhi r0, #31
    lsrs r1, r0
1:  movs r0, #100
    mul r3, r1, r0
    add.w r3, r3, #0x8000
    lsrs r3, r3, #16
    movs r0, #BAR_H
    muls r0, r1, r0
    add.w r0, r0, #0x8000
    lsrs r0, r0, #16
    orr r0, r3, r0, lsl #S_ROWS
    cmp r2, #0
    it ne
    orrne r0, r0, #1 << S_STALE
    orr r0, r0, #1 << S_VALID
    bx lr
8:  movs r0, #255                   @ not 0, not valid
9:  bx lr

@ exp_home's frame: the text's arguments, then
.equ P_TEXT, 20
.equ P_SIZE, 28
.equ P_RESULT, 36
.equ P_BOXES, 40                    @ this paint's text boxes: the first row, bit 31 without the name
.equ P_ROOM, 52

.thumb_func
.global exp_home
exp_home:                           @ (frame, view) -> the result of the paint before ours
    push {r4-r11, lr}
    sub sp, #P_ROOM
    mov r11, r0
    mov r8, r1
    adr.w r4, exp_data
    VIRTUAL_GET r0, r1, EXP_DISPLAY_LEFT
    str r0, [r4, #D_SIDE]
    VIRTUAL_GET r0, r1, EXP_DISPLAY_RIGHT
    str r0, [r4, #D_SIDE + 4]
    movs r7, #0
1:  add.w r5, r4, r7, lsl #2
    ldr r1, [r5, #D_BOX]
    cbz r1, 2f
    movs r0, #0
    str r0, [r5, #D_BOX]
    str r0, [r5, #D_DRAWN]
    mov r10, r0
    bl box
    bl fill
    ldr r0, [r5, #D_SIDE]
    cbnz r0, 2f
    bl bar_x                        @ Off now: the bar goes too
    movs r1, #BAR_Y
    movs r2, #BAR_W
    movs r3, #BAR_H
    bl fill
2:  ldr r0, [r5, #D_SIDE]
    cbz r0, 3f
    bl geometry
    add r1, sp, #P_BOXES
    str.w r0, [r1, r7, lsl #2]
3:  adds r7, #1
    cmp r7, #2
    bne 1b
    mov r0, r11
    mov r1, r8
    ldr.w r3, exp_next_home
    blx r3
    str r0, [sp, #P_RESULT]
    movs r7, #0
4:  add.w r5, r4, r7, lsl #2
    ldr r0, [r5, #D_SIDE]
    cbz r0, 5f
    bl side
5:  adds r7, #1
    cmp r7, #2
    bne 4b
    ldr r0, [sp, #P_RESULT]
    add sp, #P_ROOM
    pop {r4-r11, pc}

box:                                @ r1 a text box's first row, r7 the side -> fill's arguments
    movs r0, #BOX_X
    cmp r7, #0
    it ne
    movwne r0, #BOX_RIGHT
    movs r2, #BOX_W
    movs r3, #BOX_H
    bx lr

bar_x:                              @ r7 the side -> r0 its bar's column
    movs r0, #LEFT_X
    cmp r7, #0
    it ne
    movwne r0, #RIGHT_X
    bx lr

geometry:                           @ r7 the side, r8 the view -> r0 its text box's first row; bit 31: an output stands where the name goes
    push {r4, r5, r6, r9, r10, lr}
    movs r4, #BOX_Y
    movw r5, #INPUTS
    cmp r7, #0
    it ne
    movwne r5, #OUTPUTS
    add r5, r8
    movs r6, #4                     @ both paths' images
    ldr r3, =ONE_PATH
    blx r3
    cbz r0, 1f
    ldr r3, =THE_PATH
    blx r3
    movs r1, #0x98
    mla r5, r0, r1, r5
    movs r6, #2                     @ the shown path's
1:  ldrb r0, [r5, #I_SHOWN]
    cbz r0, 4f
    ldr r1, [r5, #I_Y]
    ldr r0, [r5]
    subs r0, #TALL_FIRST
    cmp r0, #TALL_LAST - TALL_FIRST
    ite ls
    movls r2, #33                   @ half its height
    movhi r2, #19
    add.w r3, r1, r2                @ the row behind it
    cmp r3, #BOX_Y
    bls 4f
    subs r2, r1, r2
    cmp r2, #BOX_Y + BOX_H
    bhs 4f
    cmp r3, #BOX_Y + NUMBER_Y + 2   @ it ends above the digits: only the name goes
    bls 3f
    movs r4, #BOX_HIGH
    b 5f
3:  orr r4, r4, #0x80000000
4:  adds r5, #0x4c
    subs r6, #1
    bne 1b
5:  mov r0, r4
    pop {r4, r5, r6, r9, r10, pc}

side:                               @ r0 its controller, r4 exp_data, r5 the side's words, r7 the side, r11 the frame; the caller's P_..
    push {r5, r6, r8, r9, lr}
    mov r9, r0
    bl state
    str r0, [r5, #D_DRAWN]
    mov r6, r0
    add r1, sp, #20 + P_BOXES
    ldr.w r8, [r1, r7, lsl #2]
    bic r0, r8, #0x80000000
    str r0, [r5, #D_BOX]

    movw r10, #TRACK
    bl bar_x
    movs r1, #BAR_Y
    movs r2, #BAR_W
    movs r3, #BAR_H
    bl fill
    movw r10, #MARK
    movs r1, #BAR_Y + BAR_H / 2
    movs r3, #1
    bl fill
    adr.w r1, colours - 2
    ldrh.w r10, [r1, r9, lsl #1]
    cmp r6, #0
    bpl 3f                          @ no value
    ubfx r3, r6, #S_ROWS, #8
    cbz r3, 3f
    rsb r1, r3, #BAR_Y + BAR_H
    bl fill
    tst r6, #1 << S_STALE
    beq 3f
    subs r3, #2
    ble 3f
    adds r0, #1                     @ stale: only its outline
    adds r1, #1
    movs r2, #BAR_W - 2
    movw r10, #TRACK
    bl fill
    adr.w r1, colours - 2
    ldrh.w r10, [r1, r9, lsl #1]

3:  cmp.w r8, #0
    blt 5f
    movs r0, #BOX_X + (BOX_W - NAME_W) / 2
    cmp r7, #0
    it ne
    movwne r0, #BOX_RIGHT + (BOX_W - NAME_W) / 2 + 1
    adr.w r12, name
    ldrh.w r1, [r12]
    bl glyph
    ldrh.w r1, [r12, #2]
    bl glyph
    ldrh.w r1, [r12, #4]
    bl glyph
    add.w r1, r12, r9, lsl #1
    ldrh r1, [r1, #4]
    bl glyph

5:  add r3, sp, #20 + P_TEXT        @ the number, "--" without a value
    ldr r8, [r5, #D_BOX]
    mvn r9, #0xff000000             @ white
    cmp r6, #0
    blt 6f
    movw r9, #GREY & 0xffff
    movt r9, #GREY >> 16
    movs r0, #'-'
    strb r0, [r3], #1
    strb r0, [r3], #1
    b 9f
6:  uxtb r0, r6
    movs r2, #10
    udiv r1, r0, r2                 @ the tens, 0..10
    mls r0, r1, r2, r0
    cbz r1, 8f
    cmp r1, #10
    bne 7f
    movs r1, #'1'
    strb r1, [r3], #1
    movs r1, #0
7:  adds r1, #'0'
    strb r1, [r3], #1
8:  adds r0, #'0'
    strb r0, [r3], #1
9:  movs r0, #0
    strb r0, [r3]
    add r0, sp, #20 + P_SIZE
    add r1, sp, #20 + P_TEXT
    movs r2, #8
    movs r3, #FONT
    ldr.w r12, =TEXT_SIZE
    blx r12
    ldr r0, [sp, #20 + P_SIZE]
    lsrs r0, r0, #1
    movs r3, #BOX_X + BOX_W / 2
    cmp r7, #0
    it ne
    movwne r3, #BOX_RIGHT + BOX_W / 2
    subs r3, r3, r0
    add.w r0, r8, #NUMBER_Y
    movs r1, #FONT
    sub sp, #20
    strd r0, r1, [sp]
    movs r1, #0
    strd r9, r1, [sp, #8]
    movs r1, #1                     @ only the digits' own dots: their cells reach into path 2's upper row
    str r1, [sp, #16]
    mov r0, r11
    add r1, sp, #40 + P_TEXT
    movs r2, #8
    ldr.w r12, =TEXT
    blx r12
    add sp, #20
    pop {r5, r6, r8, r9, pc}

glyph:                              @ r0 its left column, then the next one's, r1 its 15 cells, r8 the row, r10 the colour; keeps r12
    push {r4-r7, r12, lr}
    lsls r5, r1, #17                @ from bit 31 on, row by row
    mov r1, r8
    movs r6, #5
    mov r4, r0
1:  movs r7, #3
    mov r0, r4
2:  lsls r5, r5, #1
    bcc 3f
    movs r2, #CELL
    movs r3, #CELL
    bl fill
3:  adds r0, #CELL
    subs r7, #1
    bne 2b
    adds r1, #CELL
    subs r6, #1
    bne 1b
    adds r0, #CELL
    pop {r4-r7, r12, pc}

fill:                               @ r0 x, r1 y, r2 width, r3 height, r10 the colour, r11 the frame; keeps r0-r3
    push {r3, r5, r7, lr}
    mov.w r12, #W
    mla r12, r1, r12, r0
    add.w r12, r11, r12, lsl #1
1:  mov r5, r12
    mov r7, r2
2:  strh r10, [r5], #2
    subs r7, #1
    bne 2b
    add.w r12, r12, #2 * W
    subs r3, #1
    bne 1b
    pop {r3, r5, r7, pc}

.ltorg
.balign 4
exp_next_tick: .word 0              @ tools/patch_floor_exp_display.py: what the two literals held
exp_next_home: .word 0
drive_rest: .word DRIVE_REST
restore_rest: .word RESTORE_REST
snapshot_rest: .word SNAPSHOT_REST
positions:                          @ where the store has each one's EXP Position
    .word STORE_VALUE + 40 * EXP1_POSITION, STORE_VALUE + 40 * EXP2_POSITION, STORE_VALUE + 40 * EXP3_POSITION
name:                               @ 3 x 5 cells, bit 14 the top left one: E X P 1 2 3
    .hword 0x79e7, 0x5aad, 0x7be4, 0x2c97, 0x73e7, 0x73cf
colours:                            @ EXP 1 red, EXP 2 green, as the pedal's lights; EXP 3 cyan
    .hword 0x7c00, 0x23e8, 0x035e
.balign 4
exp_data:
    .space 44
.global exp_end
exp_end:
