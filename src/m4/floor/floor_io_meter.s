@ floor_io_meter.s - I/O Meters on the Helix Floor's Home screen (tools/patch_floor_iometer.py; the HX Stomp's src/m4/io_meter.s): the
@ input's peak and one output's, by Meters I/O 1/4", XLR, Digital or USB, as two bars of 32 segments between the title bar and the paths, and I/O Number: their K-weighted
@ momentary loudness (BS.1770, 400 ms) in LUFS, live or the loudest of the last 10 s.
@   io_frame  before the DSP streams' receive callback: DSP 0's frames carry the input's windows, DSP 1's the output's
@             (src/sharc/floor_io_meter.asm); a new one's peak and sum go into its channel's rings. It calls nothing
@   io_tick   before the short message's 100 Hz tick: every REQUEST_US the bars from the windows since; a repaint of the Home view when
@             they, or the number, would draw something else. No setting read, no float
@   io_home   the Home view's paint: the settings, which the GR Meter's paint goes by, and once Off the strip's rows black; the paint
@             before ours, then the loudness, and the strip drawn as a whole. It also sends
@             the output's bus to both DSPs' apps (parameter BUS_SLOT) when the setting changes, 0 for Off, and once more every ASK_US
@             while windows stay away: an app built anew has its default, Off. Each window names its bus, and only the wanted one counts
@ The strip (rows ROW on) is drawn by nothing of the stock's: the title bar ends at row 51, a split's upper row of blocks starts at 66.
@ The input is measured ahead of Instrument Level's gain, so with that feature (io_total) its gain is added here.
@ Position independent. The build puts VIRTUAL_GET (patch_floor_virtual.head), THRESHOLDS, BUSES, BUS_SLOT and the LG.. constants in front.
.syntax unified
.thumb
.fpu fpv4-sp-d16

.equ TAG, 0x4e                      @ word WORD's top byte (floor_io_meter.asm)
.equ WORD, 248                      @ tag, bus and window count, peak, K-weighted sum over both channels and the window, the XOR of the three
.equ MAGIC, 0xf00dface              @ word 0, 0xFACEF00D halfword-swapped, as the M4 sees every frame word
.equ LINK0, 0x2820093c              @ DSP 0's link object, the callback's first argument
.equ HOME_VIEW, 0x2818c21c          @ its word 0 is 1 while the home view is the active screen
.equ REDRAW, 0x2808a061             @ (1, 0): a repaint of the home view's list
.equ CLOCK, 0x28156d11              @ () -> µs
.equ CUR_REF, 0x281043b5            @ (ref) -> ref {setlist, slot} of the current preset
.equ CTX, 0x28125f99                @ () -> the DSP model's context: [0] the apps (floor_inst_level.s)
.equ PARAMS, 0xc                    @ [ctx + PARAMS] + 4: the parameter context (floor_auto_gain.s)
.equ APP_OF, 0x28116711             @ (parameter context, DSP) -> its app, 0 for none
.equ PARAM_SEND, 0x281167bd         @ (parameter context, app, slot, {u8 type, u32 value}): queued for the app's DSP, waits for nothing
.equ INT, 2
.equ APP_INSTANCE, 0xac8
.equ PATH_KIND, 9                   @ in the first app: path 1A's block at its head, 4 an Input, and its source: 1 Multi, 2 Guitar
.equ PATH_SOURCE, 0x2d

.equ REQUEST_US, 45000              @ a look every 5 ticks: 50 ms
.equ STALE_US, 250000               @ no window for this long darkens a bar
.equ ASK_US, 1000000
.equ DECAY_Q8, 154                  @ 30 dB/s: 0.6 of a 2.5 dB segment a look, in 1/256 segments
.equ SEGS, 32
.equ YELLOW_FROM, 25                @ -15 dBFS
.equ NONE, -32768
.equ SLOTS, 100                     @ of 100 ms: 10 s

.equ W, 800                         @ the frame: 800 x 480 RGB555, rows from the top
.equ ROW, 54                        @ the strip: 10 rows, from right of BPM Display's widest box (x 4..159)
.equ ROWS, 10
.equ X0, 168
.equ X1, 796
.equ BAR_ROW, 55
.equ BAR_H, 8
.equ PITCH, 8
.equ SEG_W, 6
.equ IN_X, 172                      @ the input's bar, its number right of it
.equ IN_TEXT, 434
.equ OUT_X, 540                     @ the output's, its number ending left of it
.equ OUT_TEXT_END, 532
.equ CELL, 2                        @ the numbers' glyphs: 3 x 5 cells, as DSP Usage's
.equ ADV, 4 * CELL
.equ GREEN, 0x0340
.equ YELLOW, 0x7b00
.equ RED, 0x7c00
.equ UNLIT, 0x18c6
.equ WHITE, 0x7fff

.equ C_SEQ, 0                       @ a channel: the last window's first word
.equ C_W, 4                         @ windows put in, by io_frame, after its rings
.equ C_R, 8                         @ windows io_tick took
.equ C_HEARD, 12                    @ the clock when it last found one
.equ C_LVL, 16                      @ the bar, 1/256 segments
.equ C_KW, 20                       @ C_W when the loudness was last worked out
.equ C_LASTQ, 24                    @ C_W / 4 (100 ms) the max ring last took it at
.equ C_LIVE, 28                     @ the loudness in tenths of a LU, NONE for nothing
.equ C_PEAK, 32                     @ 8 windows' peaks (float bits)
.equ C_SUM, 64                      @ 16 windows' sums (float bits)
.equ C_SLOT, 128                    @ the max ring's next slot
.equ C_DEAD, 132                    @ io_tick: no window lately
.equ C_BUS, 136                     @ the bus of the last window
.equ C_MAX, 140                     @ SLOTS halfwords
.equ C_SIZE, C_MAX + 2 * SLOTS
.equ D_LAST, 0                      @ io_data: the clock at the last look
.equ D_WANT, 4                      @ the input's bar | the output's << 8 | bit 31
.equ D_DRAWN, 8                     @ D_WANT as last drawn, 0 for nothing
.equ D_MODE, 12                     @ the two settings as the last paint read them
.equ D_NMODE, 16
.equ D_NQ, 20                       @ both channels' windows / 8 (100 ms) at the last paint
.equ D_PRESET, 24                   @ setlist << 16 | slot: a change starts the loudness again
.equ D_LEVEL, 28                    @ Instrument Level on the input, tenths of a dB
.equ D_BUS, 32                      @ the output's bus as last sent, 0 Off
.equ D_ASKED, 36                    @ the clock then
.equ D_CH, 40

.thumb_func
.global io_frame
io_frame:                           @ (link, frame)
    push {r4, r5, r6, lr}
    ldr r3, [r1]
    ldr r2, =MAGIC
    cmp r3, r2
    bne 9f
    ldr r3, [r1, #4]
    lsrs r3, r3, #16                @ word 1's low half: the messages' words, from word 2
    cmp r3, #WORD - 2
    bhi 9f
    add.w r12, r1, #4 * WORD
    ldm.w r12, {r2, r3, r4, r5}
    eors r5, r2
    eors r5, r3
    eors r5, r4
    bne 9f                          @ not the DSP's words
    ror.w r2, r2, #16
    lsrs r5, r2, #24
    cmp r5, #TAG
    bne 9f
    adr.w r6, io_data + 40         @ D_CH
    ldr r5, =LINK0
    cmp r0, r5
    it ne
    addne.w r6, r6, #C_SIZE
    ldr r5, [r6, #C_SEQ]
    cmp r2, r5
    beq 9f                          @ frames repeat a window's words until the next
    ubfx r12, r2, #16, #8
    ldr.w r5, io_data + 32          @ D_BUS
    cmp r5, r12
    bne 9f                          @ not the output wanted
    str r2, [r6, #C_SEQ]
    ldr.w r5, [r6, #C_BUS]
    str.w r12, [r6, #C_BUS]
    cmp r5, r12
    bne 9f                          @ its first window began on the one before
    ror.w r3, r3, #16
    ror.w r4, r4, #16
    ldr r5, [r6, #C_W]
    and r2, r5, #7
    add.w r2, r6, r2, lsl #2
    str r3, [r2, #C_PEAK]
    and r2, r5, #15
    add.w r2, r6, r2, lsl #2
    str r4, [r2, #C_SUM]
    adds r5, #1
    str r5, [r6, #C_W]
9:  pop {r4, r5, r6, lr}
    ldr.w pc, io_next_frame

.thumb_func
.global io_tick
io_tick:                            @ the listener's arguments go on to the tick before ours
    push {r0, r1, r2, r3, r4, lr}
    bl look
    pop {r0, r1, r2, r3, r4, lr}
    ldr.w pc, io_next_tick

look:
    push {r4, r5, r6, r7, r8, lr}
    adr.w r4, io_data
    ldr r0, [r4, #D_MODE]
    cbz r0, 9f                      @ Off: the paint takes the bars away
    ldr r3, =CLOCK
    blx r3
    mov r8, r0
    ldr r1, [r4, #D_LAST]
    subs r1, r0, r1
    ldr r2, =REQUEST_US
    cmp r1, r2
    blo 9f
    str r0, [r4, #D_LAST]
    add.w r5, r4, #D_CH
    adr.w r6, in_thresholds
    bl bar
    mov r7, r0
    add.w r5, r5, #C_SIZE
    adr.w r6, thresholds
    bl bar
    orr.w r7, r7, r0, lsl #8
    orr r7, r7, #0x80000000
    str r7, [r4, #D_WANT]
    ldr r0, =HOME_VIEW
    ldr r0, [r0]
    cmp r0, #1
    bne 9f
    ldr r0, [r4, #D_DRAWN]
    cmp r0, r7
    bne 8f
    bl silent
    bne 8f                          @ the paint asks the DSPs again
    ldr r0, [r4, #D_NMODE]
    cbz r0, 9f
    bl tenths
    ldr r1, [r4, #D_NQ]
    cmp r0, r1
    beq 9f
8:  movs r0, #1
    movs r1, #0
    ldr r3, =REDRAW
    blx r3
9:  pop {r4, r5, r6, r7, r8, pc}

silent:                             @ r4 io_data, r8 the clock -> NE when a channel has had no window lately and ASK_US are over
    ldr.w r0, [r4, #D_CH + C_DEAD]
    ldr.w r1, [r4, #D_CH + C_SIZE + C_DEAD]
    orrs r0, r1
    beq 1f
    ldr r0, [r4, #D_ASKED]
    sub.w r0, r8, r0
    ldr r1, =ASK_US
    cmp r0, r1
    ite lo
    movlo r0, #0
    movhs r0, #1
    cmp r0, #0
1:  bx lr

tenths:                             @ r4 io_data -> r0 both channels' windows / 8: it moves on every 100 ms
    ldr r0, [r4, #D_CH + C_W]
    ldr.w r1, [r4, #D_CH + C_SIZE + C_W]
    add r0, r1
    lsrs r0, r0, #3
    bx lr

bar:                                @ r5 a channel, r6 its thresholds, r8 the clock -> r0 its bar, 0..SEGS
    push {r7, lr}
    movs r7, #0                     @ the loudest window's peak
    ldr r0, [r5, #C_R]
    ldr r1, [r5, #C_W]
    subs r2, r1, r0
    beq 3f
    cmp r2, #8
    it hi
    subhi.w r0, r1, #8
    str r1, [r5, #C_R]
    str.w r8, [r5, #C_HEARD]
    movs r2, #0
    str.w r2, [r5, #C_DEAD]
1:  and r2, r0, #7
    add.w r2, r5, r2, lsl #2
    ldr r2, [r2, #C_PEAK]
    cmp r2, r7
    it hi
    movhi r7, r2                    @ |x| float bits order as the magnitudes do
    adds r0, #1
    cmp r0, r1
    bne 1b
    b 4f
3:  ldr r0, [r5, #C_HEARD]
    sub.w r0, r8, r0
    ldr r2, =STALE_US
    cmp r0, r2
    blo 4f
    movs r0, #1                     @ dark until the next window
    str.w r0, [r5, #C_DEAD]
4:  ldr.w r0, [r5, #C_DEAD]
    cmp r0, #0
    itt ne
    movne r0, #0
    bne 7f
    movs r1, #SEGS
    cmp.w r7, #0x3f800000           @ the converter's own full scale shows red at any level: lowered, the thresholds
    bhs 6f                          @ below the top one lie above 1.0 too
    movs r1, #0
5:  ldr.w r2, [r6, r1, lsl #2]
    cmp r7, r2
    blo 6f
    adds r1, #1
    cmp r1, #SEGS
    bne 5b
6:  ldr r0, [r5, #C_LVL]
    subs r0, #DECAY_Q8
    it mi
    movmi r0, #0
    cmp.w r0, r1, lsl #8
    it lo
    lsllo.w r0, r1, #8              @ it rises at once, falls at DECAY_Q8 a look
7:  str r0, [r5, #C_LVL]
    adds r0, #255
    lsrs r0, r0, #8
    pop {r7, pc}

.thumb_func
.global io_home
io_home:                            @ (frame, view) -> the result of the paint before ours
    push {r4-r11, lr}
    sub sp, #12
    mov r11, r0
    str r1, [sp, #8]
    adr.w r4, io_data
    VIRTUAL_GET r0, r1, IO_METER_SHOW
    VIRTUAL_GET r2, r1, IO_METER_NUMBER
    str r0, [r4, #D_MODE]
    str r2, [r4, #D_NMODE]
    cbnz r0, 1f
    ldr r1, [r4, #D_DRAWN]
    cbz r1, 1f
    str r0, [r4, #D_DRAWN]
    bl wipe                         @ ahead of the paint before ours: the GR Meter's number at Top goes into these rows then
1:  mov r0, r11
    ldr r1, [sp, #8]
    ldr.w r3, io_next_home
    blx r3
    str r0, [sp, #8]
    ldr r0, [r4, #D_MODE]
    bl choose
    ldr r0, [r4, #D_MODE]
    cmp r0, #0
    beq 9f
    bl level
    bl wipe
    ldr r7, [r4, #D_WANT]
    str r7, [r4, #D_DRAWN]
    uxtb r5, r7
    movs r0, #IN_X
    bl segments
    ubfx r5, r7, #8, #8
    movw r0, #OUT_X
    bl segments
    ldr r0, [r4, #D_NMODE]
    cbz r0, 9f
    bl numbers
9:  ldr r0, [sp, #8]
    add sp, #12
    pop {r4-r11, pc}

choose:                             @ r4 io_data, r0 the setting: its bus to both DSPs, if they have another or are silent
    push {r5, r6, r7, r8, lr}
    sub sp, #12
    adr.w r1, buses
    ldrb r5, [r1, r0]
    ldr r0, [r4, #D_BUS]
    orrs r0, r5
    beq 9f                          @ Off, and the DSPs know
    ldr r3, =CLOCK
    blx r3
    mov r8, r0
    ldr r0, [r4, #D_BUS]
    cmp r0, r5
    bne 1f
    cbz r5, 9f
    bl silent
    beq 9f
    b 2f
1:  str r5, [r4, #D_BUS]
    mov.w r0, #-1
    str r0, [r4, #D_PRESET]         @ the loudness starts again, as in another preset
2:  str.w r8, [r4, #D_ASKED]
    movs r0, #0                     @ a new app's first window began before it lost the bus: it does not count either
    str.w r0, [r4, #D_CH + C_BUS]
    str.w r0, [r4, #D_CH + C_SIZE + C_BUS]
    ldr r3, =CTX
    blx r3
    cbz r0, 9f
    ldr r6, [r0, #PARAMS]
    cbz r6, 9f                      @ no apps yet: silent asks again
    adds r6, #4
    movs r0, #INT
    strd r0, r5, [sp]
    movs r7, #1
3:  mov r0, r6
    mov r1, r7
    ldr r3, =APP_OF
    blx r3
    cbz r0, 4f
    mov r1, r0
    mov r0, r6
    movs r2, #BUS_SLOT
    mov r3, sp
    ldr.w r12, =PARAM_SEND
    blx r12
4:  subs r7, #1
    bpl 3b
9:  add sp, #12
    pop {r5, r6, r7, r8, pc}

wipe:                               @ r11 the frame: the strip black
    push {lr}
    movs r0, #X0
    movs r1, #ROW
    movw r2, #X1 - X0
    movs r3, #ROWS
    mov.w r10, #0
    bl fill
    pop {pc}

segments:                           @ r0 a bar's left column, r5 its lit segments, r11 the frame
    push {r6, lr}
    movs r6, #0
1:  movw r10, #UNLIT
    cmp r6, r5
    bhs 2f
    movw r10, #GREEN
    cmp r6, #YELLOW_FROM
    it hs
    movwhs r10, #YELLOW
    cmp r6, #SEGS - 1
    it eq
    movweq r10, #RED
2:  movs r1, #BAR_ROW
    movs r2, #SEG_W
    movs r3, #BAR_H
    bl fill
    adds r0, #PITCH
    adds r6, #1
    cmp r6, #SEGS
    bne 1b
    pop {r6, pc}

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

level:                              @ r4 io_data: D_LEVEL and in_thresholds for Instrument Level's gain on path 1A
    push {r5, lr}
    ldr.w r5, io_total
    cbz r5, 9f                      @ not built
    ldr r3, =CTX
    blx r3
    movs r1, #0                     @ steps of 0.5 dB
    cbz r0, 1f
    ldr r0, [r0]
    cbz r0, 1f                      @ no apps yet
    movw r2, #APP_INSTANCE
    ldr r2, [r0, r2]
    cbz r2, 1f
    ldrb r2, [r0, #PATH_KIND]
    cmp r2, #4
    bne 1f
    ldrb.w r2, [r0, #PATH_SOURCE]
    subs r2, #1
    cmp r2, #1
    bhi 1f
    blx r5
    mov r1, r0
1:  add.w r0, r1, r1, lsl #2
    str r0, [r4, #D_LEVEL]
    vmov.f32 s0, #1.0               @ what a threshold becomes ahead of the gain: 10^(-steps / 40)
    cmp r1, #0
    ite ge
    vldrge s1, step_down
    vldrlt s1, step_up
    it lt
    rsblt r1, r1, #0
    cbz r1, 3f
2:  vmul.f32 s0, s0, s1
    subs r1, #1
    bne 2b
3:  adr.w r0, thresholds
    adr.w r1, in_thresholds
    movs r2, #SEGS
4:  vldr s2, [r0]
    vmul.f32 s2, s2, s0
    adds r0, #4
    vstr s2, [r1]
    adds r1, #4
    subs r2, #1
    bne 4b
9:  pop {r5, pc}

numbers:                            @ r4 io_data, r11 the frame
    push {r5, r6, r7, r8, lr}
    sub sp, #20                     @ a ref, then a text of up to 8 characters
    bl tenths
    str r0, [r4, #D_NQ]
    mov r0, sp
    ldr r3, =CUR_REF
    blx r3
    ldrd r0, r1, [sp]
    orr.w r0, r1, r0, lsl #16
    ldr r1, [r4, #D_PRESET]
    str r0, [r4, #D_PRESET]
    subs.w r8, r0, r1               @ not 0: another preset
    movs r7, #0
    add.w r5, r4, #D_CH
1:  ldr.w r0, [r5, #C_DEAD]
    orrs.w r0, r0, r8
    it ne
    blne clear
    bl loudness
    ldr r1, [r4, #D_NMODE]
    cmp r1, #2
    bne 3f
    add.w r1, r5, #C_MAX            @ Max 10s: the loudest slot
    movs r2, #SLOTS
2:  ldrsh r3, [r1], #2
    cmp r3, r0
    it gt
    movgt r0, r3
    subs r2, #1
    bne 2b
3:  add r1, sp, #8
    bl text                         @ -> r0 its characters
    mov r6, r0
    movw r9, #IN_TEXT
    cbz r7, 4f
    movw r9, #OUT_TEXT_END + CELL
    sub.w r9, r9, r0, lsl #3
4:  movw r10, #WHITE
    add r2, sp, #8
5:  ldrb r0, [r2], #1
    bl glyph
    subs r6, #1
    bne 5b
    add.w r5, r5, #C_SIZE
    adds r7, #1
    cmp r7, #2
    bne 1b
    add sp, #20
    pop {r5, r6, r7, r8, pc}

clear:                              @ r5 a channel: its windows and max slots to nothing; the current 100 ms is taken next
    ldr r0, [r5, #C_W]
    mvns r1, r0
    str r1, [r5, #C_KW]
    lsrs r0, r0, #2
    subs r0, #1
    str r0, [r5, #C_LASTQ]
    movs r0, #0
    str.w r0, [r5, #C_SLOT]
    add.w r1, r5, #C_SUM
    movs r2, #16
1:  str r0, [r1], #4
    subs r2, #1
    bne 1b
    add.w r1, r5, #C_MAX
    movw r0, #0x8000
    movs r2, #SLOTS
2:  strh r0, [r1], #2
    subs r2, #1
    bne 2b
    bx lr

loudness:                           @ r5 a channel, r7 its number, r4 io_data -> r0 its loudness now, and into the max ring each 100 ms
    push {r6, lr}
    ldr r6, [r5, #C_W]
    ldr r0, [r5, #C_KW]
    cmp r0, r6
    beq 5f
    str r6, [r5, #C_KW]
    bl momentary
    cbnz r7, 1f
    cmn.w r0, #32768
    beq 1f                          @ silence stays silence
    ldr r1, [r4, #D_LEVEL]
    add r0, r1
1:  movw r1, #999
    cmp r0, r1
    it gt
    movgt r0, r1
    cmn.w r0, #700
    itt lt
    movwlt r0, #0x8000              @ below -70 LUFS: --.-
    sxthlt r0, r0
    str r0, [r5, #C_LIVE]
    lsrs r1, r6, #2
    ldr r2, [r5, #C_LASTQ]
    str r1, [r5, #C_LASTQ]
    subs r2, r1, r2                 @ 100 ms steps since the ring last took it: each takes the loudness now
    beq 5f
    cmp r2, #SLOTS
    it hi
    movhi r2, #SLOTS
    ldr.w r1, [r5, #C_SLOT]
    add.w r3, r5, #C_MAX
3:  strh.w r0, [r3, r1, lsl #1]
    adds r1, #1
    cmp r1, #SLOTS
    it eq
    moveq r1, #0
    subs r2, #1
    bne 3b
    str.w r1, [r5, #C_SLOT]
5:  ldr r0, [r5, #C_LIVE]
    pop {r6, pc}

momentary:                          @ r5 a channel -> r0 its last 16 windows' (400 ms) loudness in tenths of a LU, or NONE
    add.w r1, r5, #C_SUM
    movs r2, #0
    vmov s0, r2
    movs r2, #16
1:  vldr s1, [r1]
    vadd.f32 s0, s0, s1
    adds r1, #4
    subs r2, #1
    bne 1b
    vmov r0, s0
    cmp r0, #0
    ble 9f                          @ silence (or no sum yet)
    lsrs r1, r0, #23
    cmp r1, #255
    beq 9f
    subs r1, #127                   @ log2 of the sum: the exponent, and log2 of the mantissa by a cubic (within 0.004 dB)
    bfc r0, #23, #9
    orr r0, r0, #0x3f800000
    vmov s1, r0
    vmov.f32 s2, #1.0
    vsub.f32 s1, s1, s2
    adr.w r2, lg
    vldr s2, [r2, #12]
    vldr s3, [r2, #8]
    vmla.f32 s3, s2, s1
    vldr s2, [r2, #4]
    vmla.f32 s2, s3, s1
    vldr s3, [r2]
    vmla.f32 s3, s2, s1
    vmov s2, r1
    vcvt.f32.s32 s2, s2
    vadd.f32 s3, s3, s2
    vldr s2, [r2, #16]
    vldr s0, [r2, #20]
    vmla.f32 s0, s3, s2
    vcvtr.s32.f32 s0, s0
    vmov r0, s0
    bx lr
9:  movw r0, #0x8000
    sxth r0, r0
    bx lr

text:                               @ r0 tenths or NONE, r1 out -> r0 its characters: digits 0..9, 10 '-', 11 '.'; "-14.2", "3.0" or "--.-"
    push {r1, lr}
    cmn.w r0, #32768
    bne 1f
    ldr r0, =0x0a0b0a0a
    str r0, [r1]
    movs r0, #4
    pop {r1, pc}
1:  cmp r0, #0
    bge 2f
    movs r2, #10
    strb r2, [r1], #1
    rsbs r0, r0, #0
2:  movs r2, #10
    udiv r3, r0, r2
    mls r0, r3, r2, r0              @ r0 the tenths digit, r3 whole LU
    cmp r3, #10
    blo 3f
    udiv r12, r3, r2
    mls r3, r12, r2, r3
    strb r12, [r1], #1
3:  strb r3, [r1], #1
    movs r2, #11
    strb r2, [r1], #1
    strb r0, [r1], #1
    pop {r2, lr}
    subs r0, r1, r2
    bx lr

glyph:                              @ r0 a glyph at x r9 (then r9 past it and a cell's gap), r10 the colour, r11 the frame; keeps r2, r6
    push {r2, r5, r6, lr}
    adr.w r1, font
    ldrh.w r5, [r1, r0, lsl #1]
    lsls r5, r5, #17                @ its 15 cells from bit 31 on, row by row
    movs r6, #ROW
1:  mov r0, r9
2:  lsls r5, r5, #1
    bcc 3f
    mov r1, r6
    movs r2, #CELL
    movs r3, #CELL
    bl fill
3:  adds r0, #CELL
    sub.w r1, r0, r9
    cmp r1, #3 * CELL
    bne 2b
    adds r6, #CELL
    cmp r6, #ROW + ROWS
    bne 1b
    add.w r9, r9, #ADV
    pop {r2, r5, r6, pc}

.ltorg
.balign 4
io_next_frame: .word 0              @ tools/patch_floor_iometer.py: what the three literals held
io_next_tick: .word 0
io_next_home: .word 0
io_total: .word 0                   @ Instrument Level's `total` (Thumb), 0 without the feature
step_down: .word STEP_DOWN          @ 0.5 dB
step_up: .word STEP_UP
buses:                              @ the setting's values' buses
    BUSES
thresholds:                         @ segment k from 2.5 (k - 31) dBFS: the float bits of its linear peak
    THRESHOLDS
in_thresholds:                      @ the same for the input, ahead of Instrument Level
    THRESHOLDS
lg:                                 @ log2(1 + t) ~ LG0 + LG1 t + LG2 t^2 + LG3 t^3; 100 log10(2), tenths of a LU an octave;
    .word LG0, LG1, LG2, LG3, TENTHS, OFFSET    @ the shelf's b0, 400 ms at 48 kHz and BS.1770's offset
font:                               @ 0..9 '-' '.'
    .hword 0x7b6f, 0x2c97, 0x73e7, 0x73cf, 0x5bc9, 0x79cf, 0x79ef, 0x7249, 0x7bef, 0x7bcf, 0x01c0, 0x0002
.balign 4
io_data:
    .space D_CH + 2 * C_SIZE
.global io_end
io_end:
