@ floor_bpm.s - Helix Floor: the tempo as a whole BPM on the Home screen, under the preset number, and a dot left of it that is
@ lit while the TAP footswitch's ring is, in the ring's colour (tools/patch_floor_bpm.py; the HX Stomp's src/m4/bpm.s, its
@ Home half). Global Settings > Displays > Home Screen BPM: Off, Small, Large. The digits take the ring's colour too: Tap LED
@ Color's, the stock red without it, the external clock's blue. Drawn straight into the frame, as the DSP meter draws its labels.
@   bpm_tick   the beat task's 1 ms sleep, then a look at what the Home screen should show: the setting, the TAP ring (LED 11's
@              record: on or off, its colour) and the beat's period; a change asks for a repaint of the home view
@   bpm_paint  the home view's paint (the boot registers it): the paint before (bpm_else: the DSP meter's, else the stock), then
@              the box wiped black, the dot if lit and the digits; the tempo read here, as the stock code picks it
@   bpm_text   the setting's value text, before the other value texts (bpm_else_text) and the stock one
.syntax unified
.thumb
.fpu fpv4-sp-d16

.equ ID, 130                        @ the setting: a spare ID of the main store, stock limits int 0..9 (the patch: 0..2, default 1)
.equ ID_VALUE, 0x284e80ac + 40 * ID @ its record: the value's type at +8 (0 until the boot fills the store), the value at +12
.equ COUNT, 3                       @ Off, Small, Large
.equ SLEEP, 0x28156af1              @ (µs): the beat task's sleep (the thunk to 0x1008971c)
.equ REDRAW, 0x2808a061             @ (a, b): the render task's request; a: the view list 0x28175908, which has the home view
.equ HOME_VIEW, 0x2818c21c          @ its word 0 is 1 while the home view is the active screen
.equ LED_TAP, 0x281751c0 + 12 * 11  @ LED 11's record (the TAP ring): +1 the mode (2 on), +8 u16 and +10 u8 its colour 0xBBGGRR
.equ PERIOD, 0x281b9b3c             @ the beat's period in ms (0x280dd6a8 sets it at a tempo change)
.equ GET_VALUE, 0x28150829          @ (id, out): a Global Setting, its type at out, its value at out + 4
.equ TEXT_REST, 0x280941c9          @ (ID, {type, value}, out, size): a setting's value text, after its first 8 bytes
.equ RED, 0x0300ff                  @ the stock ring red, until the ring has a colour
.equ PAIRS, 52                      @ bpm_pairs: the palette's 10 and Rainbow's 42 ring colours with the screen's colour
.equ W, 800                         @ the frame: 800 x 480 RGB555, rows from the top
.equ X0, 4                          @ the box: left under the preset number, clear of the paths (a split's top row starts at x 75)
.equ Y0, 58                         @ below the title bar (y 52); its bottom 7 cells down, above a split's top row (y 66)

.thumb_func
.global bpm_tick
bpm_tick:                           @ (1000): the beat task's sleep, then the Home screen's state; a change asks for a repaint
    push {r4, r5, r6, lr}
    ldr r3, =SLEEP
    blx r3
    adr.w r4, asked
    bl bpm_size
    cbnz r0, 1f
    strb r0, [r4]                   @ Off: the paint draws nothing
    pop {r4, r5, r6, pc}
1:  ldr r3, =HOME_VIEW
    ldr r3, [r3]
    cmp r3, #1
    bne bpm_ticked                  @ another screen: the paint on the way back draws what was asked, and the next tick the rest
    ldr r3, =LED_TAP
    ldrb r1, [r3, #1]
    subs r1, #2
    clz r1, r1
    lsrs r1, r1, #5                 @ lit: 1 for mode 2
    ldrh r2, [r3, #8]
    ldrb r3, [r3, #10]
    orr r2, r2, r3, lsl #16         @ the ring's colour, lit or not
    ldr r3, =PERIOD
    ldr r3, [r3]                    @ a new tempo changes it: the digits then change too
    ldrb r5, [r4]
    cmp r5, r0
    bne bpm_changed
    ldrb r5, [r4, #1]
    cmp r5, r1
    bne bpm_changed
    ldr r5, [r4, #4]
    cmp r5, r2
    bne bpm_changed
    ldr r5, [r4, #8]
    cmp r5, r3
    beq bpm_ticked
bpm_changed:
    strb r0, [r4]
    strb r1, [r4, #1]
    str r2, [r4, #4]
    str r3, [r4, #8]
    movs r0, #1                     @ the home view's list, as its own refresh asks (0x280d5ef4)
    movs r1, #0
    ldr r3, =REDRAW
    blx r3
bpm_ticked:
    pop {r4, r5, r6, pc}

bpm_size:                           @ -> r0 0 Off, 1 Small, 2 Large: Off before the boot fills the store, Small past the limits
    ldr r3, =ID_VALUE
    ldrb r0, [r3, #8]
    cbz r0, 1f
    ldr r0, [r3, #12]
    cmp r0, #COUNT
    it hs
    movhs r0, #1
1:  bx lr

.thumb_func
.global bpm_paint
bpm_paint:                          @ r0 the frame, r1 the home view: the paint before ours, then the box -> its result
    push {r4-r11, lr}
    sub sp, #4
    mov r4, r0
    ldr r3, else_paint
    blx r3
    mov r11, r0
    adr.w r5, asked
    ldrb r0, [r5]
    cmp r0, #0
    beq bpm_painted
    adr.w r1, bpm_cells
    ldrb r6, [r1, r0]               @ a cell's size in px
    ldr r0, [r5, #4]
    bl bpm_rgb
    mov r7, r0
    mov.w r10, #0                   @ the box black: the digits and the dot of the last paint gone
    movs r0, #X0
    movs r1, #Y0
    movs r2, #23                    @ the dot 4 cells, 2 cells, three digits of 6 cells but the last gap
    mul r2, r2, r6
    movs r3, #7
    mul r3, r3, r6
    bl fill
    mov r10, r7
    ldrb r0, [r5, #1]
    cbz r0, bpm_nodot
    bl bpm_dot
bpm_nodot:
    add r9, r6, r6, lsl #1
    lsl r9, r9, #1
    add r9, r9, #X0                 @ the digits from 6 cells on
    bl bpm_tempo
    movs r8, r0
    beq bpm_dashes
    movs r7, #0                     @ 1 once a digit is drawn: the tens' 0 then too
    cmp r8, #100
    blo bpm_tens
    movs r1, #100
    udiv r0, r8, r1
    mls r8, r0, r1, r8
    bl bpm_glyph
    movs r7, #1
bpm_tens:
    cmp r8, #10
    bhs 1f
    cbz r7, bpm_ones
1:  movs r1, #10
    udiv r0, r8, r1
    mls r8, r0, r1, r8
    bl bpm_glyph
bpm_ones:
    mov r0, r8
    bl bpm_glyph
    b bpm_painted
bpm_dashes:                         @ no tempo: --
    movs r0, #10
    bl bpm_glyph
    movs r0, #10
    bl bpm_glyph
bpm_painted:
    mov r0, r11
    add sp, #4
    pop {r4-r11, pc}

bpm_glyph:                          @ r0 a glyph at x r9 (then r9 past it and a cell's gap), cells of r6 px, r10 the colour
    push {r5, r7, r8, lr}
    adr.w r1, font
    movs r2, #7
    mla r5, r0, r2, r1
    movs r7, #0                     @ the row, from the top
glyph_row:
    ldrb r8, [r5, r7]
    lsl r8, r8, #27                 @ the leftmost of its 5 cells in bit 31
    mov r0, r9
glyph_cell:
    lsls r8, r8, #1
    bcc glyph_off
    mul r1, r7, r6
    adds r1, #Y0
    mov r2, r6
    mov r3, r6
    bl fill
glyph_off:
    add r0, r6
    cmp r8, #0
    bne glyph_cell
    adds r7, #1
    cmp r7, #7
    bne glyph_row
    add.w r9, r9, r6, lsl #2
    add.w r9, r9, r6, lsl #1
    pop {r5, r7, r8, pc}

bpm_dot:                            @ a disc 4 cells wide at the box's left, centred on the digits' 7 cells; r6, r10 as above
    push {r5, r7, r8, lr}
    adr.w r5, bpm_discs
    subs r0, r6, #2
    add.w r5, r5, r0, lsl #3        @ cells of 2 px: the first 8 rows, of 3 px: the 12 after them
    lsls r7, r6, #2
    add r1, r6, r6, lsl #1
    lsrs r1, r1, #1
    adds r1, #Y0
    movs r3, #1
disc_row:
    ldrb r2, [r5], #1               @ the row's width
    rsb r0, r2, r6, lsl #2
    lsrs r0, r0, #1
    adds r0, #X0
    bl fill
    adds r1, #1
    subs r7, #1
    bne disc_row
    pop {r5, r7, r8, pc}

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

bpm_rgb:                            @ r0 a ring colour 0xBBGGRR -> r0 the screen's RGB555 for it
    bic r0, r0, #0xff000000
    cbnz r0, 1f
    ldr r0, =RED
1:  adr.w r1, pairs
    movs r2, #PAIRS
2:  ldr r3, [r1], #8
    cmp r3, r0
    beq 3f
    subs r2, #1
    bne 2b
    ubfx r1, r0, #3, #5             @ none: the ring's own value, its channels as the screen's
    ubfx r2, r0, #11, #5
    ubfx r3, r0, #19, #5
    lsls r0, r1, #10
    orr r0, r0, r2, lsl #5
    orrs r0, r3
    bx lr
3:  ldr r0, [r1, #-4]
    bx lr

bpm_tempo:                          @ -> r0 the tempo as a whole BPM, 1..999, or 0: Global BPM or Preset BPM as Tempo Select says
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

.thumb_func
.global bpm_text
bpm_text:                           @ (ID, {type, value}, out, size) -> 0: the value text
    cmp r0, #ID
    beq bpm_text_ours
    ldr r12, else_text              @ another feature's value texts, which go on to the stock one
    cmp r12, #0
    it ne
    bxne r12
    push.w {r4-r9, lr}
    vpush {d8}
    ldr r12, =TEXT_REST
    bx r12
bpm_text_ours:
    ldr r1, [r1, #4]
    cmp r1, #COUNT
    it hs
    movhs r1, #1
    adr.w r0, bpm_names
bpm_text_find:                      @ past r1 names
    cmp r1, #0
    beq bpm_text_next
1:  ldrb r12, [r0], #1
    cmp r12, #0
    bne 1b
    subs r1, #1
    b bpm_text_find
bpm_text_next:                      @ r0 the text: at most size - 1 characters and a NUL
    subs r3, #1
    blt bpm_text_out
    ite eq
    moveq r1, #0
    ldrbne r1, [r0], #1
    strb r1, [r2], #1
    cmp r1, #0
    bne bpm_text_next
bpm_text_out:
    movs r0, #0
    bx lr

.ltorg
.balign 4
.global bpm_else
bpm_else:                           @ the home view's paint before ours (Thumb): the build writes it, the stock one or the meter's
else_paint:
    .word 0x280d6be9
.global bpm_else_text
bpm_else_text:                      @ 0, or the build writes the value-text function that was there before (Thumb)
else_text:
    .word 0
.global bpm_asked
bpm_asked:                          @ what the last repaint was asked for: the size, lit, -, -; the ring's colour; the period
asked:
    .word 0, 0, 0
bpm_names:
    .asciz "Off", "Small", "Large"
.balign 4
bpm_cells:                          @ a cell's px by size: Small 2, Large 3
    .byte 0, 2, 3
.balign 4
bpm_discs:                          @ the dot's rows, their widths: 8 px across (cells of 2), then 12 px across (cells of 3)
    .byte 4, 6, 8, 8, 8, 8, 6, 4
    .byte 4, 8, 10, 10, 12, 12, 12, 12, 10, 10, 8, 4
.balign 4
.global bpm_font
bpm_font:                           @ 5 x 7 glyphs, a byte a row from the top, bit 4 the left cell: 0..9, '-'
font:
    .byte 0x0e, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0e
    .byte 0x04, 0x0c, 0x04, 0x04, 0x04, 0x04, 0x0e
    .byte 0x0e, 0x11, 0x01, 0x02, 0x04, 0x08, 0x1f
    .byte 0x1f, 0x02, 0x04, 0x02, 0x01, 0x11, 0x0e
    .byte 0x02, 0x06, 0x0a, 0x12, 0x1f, 0x02, 0x02
    .byte 0x1f, 0x10, 0x1e, 0x01, 0x01, 0x11, 0x0e
    .byte 0x06, 0x08, 0x10, 0x1e, 0x11, 0x11, 0x0e
    .byte 0x1f, 0x01, 0x02, 0x04, 0x08, 0x08, 0x08
    .byte 0x0e, 0x11, 0x11, 0x0e, 0x11, 0x11, 0x0e
    .byte 0x0e, 0x11, 0x11, 0x0f, 0x01, 0x02, 0x0c
    .byte 0x00, 0x00, 0x00, 0x1f, 0x00, 0x00, 0x00
.balign 4
.global bpm_pairs
bpm_pairs:                          @ ring colour (0xBBGGRR), screen colour (RGB555): the build writes them (tap_color.py)
pairs:
    .space 8 * PAIRS
.global bpm_end
bpm_end:
