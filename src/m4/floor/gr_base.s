@ gr_base.s - src/m4/gr.s as it was on 2026-12-20, the state floor_gr.s was made from (tools/patch_floor_gr.py). Not assembled: only
@ compared with floor_gr.s. The Stomp's later work (a number per compressor, Segment Size Number, 3-Band stacks) is not on the Floor yet.
@
@ gr.s - a ten-light gain-reduction meter on the Home divider or along an edge of the screen, for the compressors in gr.inc.
@ Set by the compressor block's GR knobs (tools/patch_comp.py): Mtr Size (Off, S, M, L, XL; Off turns it off), GR Position (Middle,
@ Top, Left, Bottom, Right) and GR Direction (Normal is left to right or top to bottom, Reverse the other way). Middle, Top and Bottom
@ are 30 px lights at a 32 px pitch, Middle on the divider line in place of its four segments; Left and Right are 21 px lights at a
@ 24 px pitch, clear of the divider, which then stays stock.
@ In every build (no switch, no DSP code). The lights show each compressor's own gain reduction, as the stock firmware publishes it
@ to the UI ten times a second: the block's GainEvent, or a 3-Band Comp's GainEventLow, Mid and High, the events the Helix Floor's
@ own meter subscribes to. A paint (sync) finds the preset's compressors (MAXC), subscribes to their events and reads their knobs
@ through the UI's own knob getter; a load that rebuilds a block gives it new event records, so sync checks each slot's key against
@ the record the block gives now, and a slot silent for STALE frames reads 0 dB and has the next paint subscribe afresh. The
@ unsubscribe walks the block's own list, so it goes only to blocks still in the preset (live). Each event of each compressor whose
@ Mtr Size is on is a bar (NBAR), side by side at its Position on Home; the Edit view shows the selected compressor's bars.
@ 1 2 3 4 6 8 10 14 19 25 dB.
@ Handlers on shared hooks (tools/features/gr.py): frame before the DSP stream's receive callback (the frame clock), construct after
@ the Home view's constructor, erase before and draw after its paint function, and edit_top and edit_params after the Edit view's two
@ paints, which draw the same lights straight into the framebuffer while the selected block is a compressor the meter measures.
@ Global Settings > GR Meter (HX Stomp only: an XL build assembles the lights alone): Segment Size Small draws 24 segments of 1 dB
@ instead of the lights, on Home and in the Edit view, straight into the framebuffer after each paint; Show dB adds a -NNdb readout,
@ for each bar no later bar at its Position comes close enough to cover (bars).
@ On Home the widgets draw only Large at Middle; every other meter goes into the framebuffer, which gives back what it covered.
@ Position independent, assembled by tools/m4asm.py at build time.
@ Integer maths only: the thread has no FPU context of its own, and the events' floats are taken apart by hand.
.syntax unified
.thumb
.include "gr.inc"
.include "gr_profile.inc"
.include "hxtra.inc"
.equ EPREV_SPACE, 200               @ 2 bytes for each of Segments' 24 + 75 slots, kept a multiple of 4
.equ MAXC, 3                        @ compressors subscribed to at once
.equ NSLOT, 8                       @ their events: a GainEvent each, a 3-Band Comp's three
.equ SLOT, 0x78                     @ an event's room: key 16, record 0x40, subscription 0x20, its last value
.equ S_REC, 0x10
.equ S_SUB, 0x50
.equ S_VAL, 0x70
.equ S_AGE, 0x74                    @ frames since its last event
.equ STALE, 1024                    @ a slot silent that long reads 0 dB and has sync subscribe afresh (about 1 s: [hypothesis] ~1 kHz frames)
.equ ENT, 32                        @ a compressor's room in abo: ID, handle, model, first GR knob, first slot, events, knobs
.equ A_NC, 0                        @ abo: compressors subscribed to
.equ A_NS, 4                        @ slots subscribed
.equ A_TAB, 8                       @ MAXC compressors of ENT bytes
.equ EVS, A_TAB + MAXC * ENT        @ then NSLOT slots
.equ NBAR, 6                        @ bars at once: one for each event, two 3-Band Comps' worth
.equ BAR, 32                        @ a bar's record in btab: layout, its compressor's ID, its offset on Home and within the
                                    @ compressor, the layout and offset drawn into the framebuffer, whether its readout fits
.if GR_XL
.equ ESAVE, 10 * 1200
.else
.equ ESAVE, 10 * 1200 + 75 * 8      @ the pixels under a bar's lights, then under its readout
.endif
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
    push {r4-r7, lr}                @ octaves -> r0 its bar's layout: lights lit, Position, Direction, Thickness, bit 31; 0 for none
    lsrs r0, r3, #24
    cmp r0, #0x6b
    bne bwnone
    uxtb r5, r3                     @ Thickness
    cmp r5, #4
    it hi
    movhi r5, #4
    add.w r5, r5, r5, lsl #2        @ Mtr Size Off, S, M, L, XL: 0, 5, 10, 15, 20 px
    cmp r5, #0
    beq bwnone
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
    ldr r1, [r1, #52]               @ GR Meter's settings as a paint last read them: bit 0 Small, bit 1 Show dB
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
.endif
    b bwdone
bwnone:
    movs r0, #0
bwdone:
    pop {r4-r7, pc}


stockdiv:                           @ the stock divider: four 80 px segments, the selected one white and 2 px, the others grey and 1 px; leaves r7 want
    push {r4-r6, lr}
    adr.w r0, data
    ldr r5, [r0, #44]               @ the selected segment, as layout read it
    adr.w r7, want
    movs r0, #0x77
    str r0, [r7, #8]
    movs r0, #80
    str r0, [r7, #12]
    movs r6, #0
segment:
    cmp r6, r5
    ite eq
    moveq r0, #2
    movne r0, #1
    str r0, [r7, #16]
    cmp r6, r5
    ite eq
    mvneq r0, #0xff000000
    ldrne r0, =0x666666
    str r0, [r7, #0]
    movs r0, #80
    mul r0, r6, r0
    str r0, [r7, #4]
    mov r0, r6
    bl widget
    bl apply
    adds r6, #1
    cmp r6, #4
    bne segment
    pop {r4-r6, pc}

repaint:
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

layout:                             @ from the paint, under the widget lock: the lights as the frame last set data + 40
    push {r4-r7, lr}
    sub sp, #20
    adr.w r4, data
.if !GR_XL
    movs r0, #0                     @ a Home paint lets Footswitch View's hold go; it sets it again after each paint under its screen
    str r0, [r4, #64]
    bl settings
.endif
    movs r0, #0x15                  @ the setting the stock layout selects a divider segment by, read before the lock
    mov r1, sp
    ldr r3, =0x28e1f845
    blx r3
    ldr r0, [sp, #4]
    str r0, [r4, #44]
    ldr r3, =0x28e24971             @ the widget lock, as the stock paint takes it
    blx r3
    ldr r5, [r4, #40]
.if !GR_XL
    tst r5, #0x20000                @ Small, or Large off Middle: the widgets stay stock and home_fb draws into the framebuffer, which
    bne hstock                      @ keeps what an unlit light covers; a widget's erase blacks it out and nothing draws it again
    tst r5, #0xff00
    beq hwidgets
hstock:
    movs r5, #0
hwidgets:
.endif
    cmp r5, #0
    bne shown
    bl stockdiv
    movs r0, #0
    movs r1, #46
    bl park
    b laid
shown:
    ubfx r0, r5, #8, #8
    str r0, [sp, #12]               @ Position
.if GR_XL
    ubfx r0, r5, #16, #8
.else
    ubfx r0, r5, #16, #1
.endif
    str r0, [sp, #16]               @ Direction
    ubfx r0, r5, #24, #7
    str r0, [sp, #8]                @ Thickness
.if GR_XL
    uxtb r5, r5                     @ the lights lit
.else
    and r5, r5, #15                 @ the lights lit
.endif
    adr.w r7, want                  @ slot j counts left to right or top to bottom; it shows light j, or 9 - j in Reverse
    ldr r0, [sp, #12]
    cbz r0, midwide
    bl stockdiv                     @ Middle uses the divider's own segments
    b slots0
midwide:
    bl widget
    ldr r0, [r0, #0xc]
    subs r0, #30
    it ne
    movne r0, #1
    str r0, [sp, #0]                @ not 30 wide: a stock layout ran; its erases or a mode change's clear black out our lights
slots0:
    movs r6, #0
slot:
    ldr r2, [sp, #16]
    mov r0, r6
    cbz r2, forward
    rsb.w r0, r6, #9
forward:
    movs r1, #0
    cmp r0, r5
    bhs dark
    adr.w r3, colours
    ldr.w r1, [r3, r0, lsl #2]
dark:
    str r1, [r7, #0]
    ldr r0, [sp, #12]
    ldr r1, [sp, #8]
    cbz r0, middle
    subs r0, #1                     @ the edge: Top, Left, Bottom, Right
    lsls r2, r0, #31
    bne upright
    lsls r2, r6, #5
    str r2, [r7, #4]
    movs r2, #30
    str r2, [r7, #12]
    str r1, [r7, #16]
    cmp r0, #0
    ite eq
    moveq r2, #240                  @ y counts up from the screen's bottom edge [verified on unit]
    movne r2, r1
    str r2, [r7, #8]
    b place
upright:                            @ slots 4 and 5 leave rows 117..119 to the divider
    movs r2, #24
    mul r2, r6, r2
    rsb.w r2, r2, #237
    str r2, [r7, #8]
    str r1, [r7, #12]
    movs r2, #21
    str r2, [r7, #16]
    cmp r0, #1
    ite eq
    moveq r2, #0
    rsbne.w r2, r1, #320
    str r2, [r7, #4]
place:                              @ each position has its own widgets: a move would erase the box spanning both places
    movs r2, #10
    mla r0, r0, r2, r6
    bl own
    b fit
middle:                             @ centred on the stock divider line; slots 0..3 are its segments, 4..9 our widgets 40..45
    lsls r2, r6, #5
    str r2, [r7, #4]
    movs r2, #30
    str r2, [r7, #12]
    str r1, [r7, #16]
    adds r2, r1, #1
    lsrs r2, r2, #1
    adds r2, #0x76
    str r2, [r7, #8]
    mov r0, r6
    cmp r0, #4
    bhs midown
    bl widget
    b fit
midown:
    adds r0, #36
    bl own
fit:
    bl apply
    adds r6, #1
    cmp r6, #10
    bne slot
    ldr r0, [sp, #12]
    cmp r0, #0
    bne edgepark
    ldr r1, [sp, #0]
    cbz r1, midpark                 @ marked after the slots: a setter on a dirty node adds the node's old damage
    adr.w r1, widgets
    addw r1, r1, #40 * 0x1c
    adr.w r2, nodes
    addw r2, r2, #40 * 0x28
    movs r3, #6
midmark:
    ldr r5, [r1]
    cbz r5, midnext                 @ only the lit: a dark one drawn again would black out the labels' lowest rows at XL
    movs r5, #1
    strb r5, [r2, #0x24]
midnext:
    adds r1, #0x1c
    adds r2, #0x28
    subs r3, #1
    bne midmark
midpark:
    movs r1, #40
    bl park
    b laid
edgepark:
    subs r0, #1
    movs r1, #10
    muls r1, r0
    movs r0, #0
    bl park
    ldr r0, [sp, #12]
    subs r0, #1
    movs r1, #10
    mla r0, r0, r1, r1
    movs r1, #46
    bl park
    b laid
laid:
    ldr r3, =0x28e24ae9             @ the widget unlock
    blx r3
    add sp, #20
    pop {r4-r7, pc}

apply:                              @ r0 a widget: colour, place and size as `want` says, calling a setter only for a change
    push {r4-r6, lr}
    mov r5, r0
    adr.w r6, want
    adr.w r4, data
    ldr r1, [r6, #0]
    ldr r2, [r5, #0]
    cmp r1, r2
    beq coloured
    mov r0, r5
    ldr r3, =0x28e24b99             @ setColor
    blx r3
    movs r0, #1
    str r0, [r4, #16]
coloured:
    ldr r1, [r6, #4]
    ldr r2, [r6, #8]
    ldr r3, [r5, #4]
    cmp r1, r3
    bne move
    ldr r3, [r5, #8]
    cmp r2, r3
    beq placed
move:                               @ placed before it is sized: a first erase then covers only the divider row
    mov r0, r5
    ldr r3, =0x28e24af1             @ setPos
    blx r3
    movs r0, #1
    str r0, [r4, #16]
placed:
    ldr r1, [r6, #12]
    ldr r2, [r6, #16]
    ldr r3, [r5, #0xc]
    cmp r1, r3
    bne size
    ldr r3, [r5, #0x10]
    cmp r2, r3
    beq sized
size:
    mov r0, r5
    ldr r3, =0x28e24b29             @ setSize
    blx r3
    movs r0, #1
    str r0, [r4, #16]
sized:
    pop {r4-r6, pc}

widget:                             @ r0 a divider segment, 0..3 -> r0 its widget
    movs r2, #0x1c
    mul r0, r0, r2
    ldr r2, =0x2812a594             @ the Home view's four divider segments
    add r0, r2
    bx lr
own:                                @ r0 an index -> our widget; keeps r1, r3
    movs r2, #0x1c
    mul r0, r0, r2
    adr.w r2, widgets
    add r0, r2
    bx lr

park:                               @ our widgets r0 .. r1 - 1 shrink to nothing where they are, so their erase covers only where they were
    push {r4-r6, lr}
    mov r4, r0
    mov r5, r1
    adr.w r6, want
parkone:
    cmp r4, r5
    beq parked
    mov r0, r4
    bl own
    ldr r1, [r0, #4]
    str r1, [r6, #4]
    ldr r1, [r0, #8]
    str r1, [r6, #8]
    movs r1, #0
    str r1, [r6, #0]
    str r1, [r6, #12]
    str r1, [r6, #16]
    bl apply
    adds r4, #1
    b parkone
parked:
    pop {r4-r6, pc}

.thumb_func
construct:                          @ our 46 widgets, hidden until the meter shows
    push {r4-r7, lr}
    adr.w r5, widgets
    adr.w r6, nodes
    movs r7, #46
make:
    mov r0, r5
    mov r1, r6
    ldr r3, =0x28e24989             @ init(widget, node)
    blx r3
    mov r0, r5
    movs r1, #6
    ldr r3, =0x28e24a19             @ the layer the stock segments use
    blx r3
    adds r5, #0x1c
    adds r6, #0x28
    subs r7, #1
    bne make
    pop {r4-r7, pc}

.thumb_func
erase:                              @ r0 the framebuffer, r1 the Home view: like the stock paint, every erase before any draw
    push {r3-r7, lr}
    mov r4, r0
    mov r5, r1
    adr.w r0, data                  @ the meter's first draw leaves the footswitch labels blank until a relayout [verified on unit]
    ldr r1, [r0, #36]
    cbz r1, laidout
    ldr r2, [r0, #28]
    cmp r2, r1
    blo laidout
    movs r1, #0
    str r1, [r0, #36]
    mov r0, r5
    ldr r3, =0x28dc87cd             @ the Home view's divider and footswitch label layout, as the stock code calls it: (home, 0)
    blx r3
laidout:
    bl layout
    add.w r0, r5, #0x538
    ldrb r7, [r0, #0x15]            @ ours are shown while the stock divider is and the meter is on
    adr.w r0, data
    ldr r0, [r0, #20]
    cmp r0, #0
    it eq
    moveq r7, #0
.if !GR_XL
    adr.w r0, data
    str r7, [r0, #60]               @ for home_fb: the framebuffer meter shows when the widgets would
.endif
    adr.w r6, widgets
    ldrb r0, [r6, #0x15]
    cmp r0, r7
    beq synced
hide:
    mov r0, r6
    mov r1, r7
    ldr r3, =0x28e24b01             @ setVisible
    blx r3
    adds r6, #0x1c
    adr.w r0, nodes                 @ the end of our widgets
    cmp r6, r0
    bne hide
synced:
    ldr r3, =0x28e24b41             @ erase(context, context, widget): the old place
    bl each
    pop {r3-r7, pc}

.thumb_func
draw:                               @ r0 the framebuffer
    push {r4, lr}
    mov r4, r0
    bl sync
    ldr r3, =0x28e24b59             @ draw(context, context, widget): in its colour
    bl each
.if !GR_XL
    mov r0, r4
    bl home_fb
.endif
    pop {r4, pc}

each:                               @ r3 a function (context, context, widget) for our 46 widgets, r4 the context
    push {r5-r7, lr}
    mov r7, r3
    ldr r3, =0x28e24971             @ the widget lock, as the stock paint takes it
    blx r3
    adr.w r6, widgets
    movs r5, #46
each6:
    mov r0, r4
    mov r1, r4
    mov r2, r6
    blx r7
    adds r6, #0x1c
    subs r5, #1
    bne each6
    ldr r3, =0x28e24ae9
    blx r3
    pop {r5-r7, pc}

.if !GR_XL
edit_params:                        @ r0 the framebuffer, r1 the view, after the generic paint of list A's views
    ldr r2, =0x28128270             @ the Edit view's bottom half
    cmp r1, r2
    beq edit
    bx lr
.thumb_func
edit_top:                           @ r0 the framebuffer, r1 the Edit view's top half, after its stock paint
edit:                               @ list B paints after list A into the same buffer, so whichever ran last leaves the lights on top
    push {r4-r6, r10, r11, lr}      @ the selected block's bars, each at its place within the block
    sub sp, #8
    mov r11, r0
    bl sync
    adr.w r10, data
    movs r0, #0                     @ an Edit paint: Footswitch View's screen is not up, so its hold goes too
    str r0, [r10, #64]
    bl settings
    movs r0, #1
    bl claim
    movs r6, #0                     @ the selected ID, 0 while the lists paint another view
    bl showing
    cbz r0, eall
    add r0, sp, #4
    ldr r3, =GR_SELECTED            @ takes its own lock
    blx r3
    mov r6, r0
eall:
    movs r5, #0
ebar:
    mov r0, r5
    bl barat
    ldr r4, [r0, #0]                @ its layout
    ldr r1, [r0, #4]                @ its compressor's ID
    ldr r2, [r0, #12]               @ its offset within the compressor
    ldr r3, [r0, #24]
    tst r3, #2
    it eq
    biceq r4, r4, #0x10             @ no readout where it does not fit (bars)
    cmp r1, r6
    it ne
    movne r4, #0
    mov r1, r4
    mov r0, r5
    bl barput
    adds r5, #1
    cmp r5, #NBAR
    bne ebar
    add sp, #8
    pop {r4-r6, r10, r11, pc}

.thumb_func
home_fb:                            @ r0 the framebuffer, after the Home paint: Small, Large off Middle and Show dB's readout, as edit;
    push {r4-r6, r10, r11, lr}      @ bars 1.. always here, each at its offset beside the bars before it at its Position
    mov r11, r0
    adr.w r10, data
    movs r0, #2
    bl claim
    movs r5, #0
hbar:
    mov r0, r5
    bl barat
    ldr r4, [r0, #0]
    ldr r2, [r0, #8]                @ its offset on Home
    ldr r3, [r0, #24]
    tst r3, #1
    it eq
    biceq r4, r4, #0x10             @ no readout where it does not fit (bars)
    ldr r0, [r10, #60]
    cbz r0, hnone                   @ the stock divider is hidden or the meter off: as the widgets
    cbnz r5, hput
    tst r4, #0x20000
    bne hput                        @ Small: the segments, and the readout with Show dB
    tst r4, #0xff00
    bne hput                        @ Large at an edge: the lights, and the readout with Show dB
    tst r4, #0x10
    beq hnone
    orr r4, r4, #0x20               @ Large at Middle with Show dB: the widgets take the divider's place, so the readout alone
    b hput
hnone:
    movs r4, #0
hput:
    mov r1, r4
    mov r0, r5
    bl barput
    adds r5, #1
    cmp r5, #NBAR
    bne hbar
    pop {r4-r6, r10, r11, pc}

barput:                             @ r0 a bar, r1 its layout to draw, 0 for none, r2 its offset; r11 the framebuffer: a change of
    push {r4-r8, lr}                @ rectangles or offset takes the old ones off first, then the lights draw where their colour changed
    mov r6, r0
    mov r4, r1
    mov r7, r2
    bl barat
    mov r8, r0
    ldr r5, [r8, #16]               @ the layout drawn, 0 for none
    cbz r5, bdraw
    ldr r0, [r8, #20]
    cmp r0, r7
    bne berase
    eor.w r0, r4, r5
    ldr r1, =0x7f03ff30             @ Position, Direction, Small, Show dB, readout alone and Thickness: the rectangles
    tst r0, r1
    beq bdraw
berase:
    mov r0, r5
    movs r1, #0
    mov r2, r6
    ldr r3, [r8, #20]
    bl slots
    movs r0, #0
    str r0, [r8, #16]
bdraw:
    cbz r4, bdone
    mov r0, r4
    movs r1, #1
    mov r2, r6
    mov r3, r7
    bl slots
    str r4, [r8, #16]
    str r7, [r8, #20]
bdone:
    pop {r4-r8, pc}

claim:                              @ r0 the view painting, 1 Edit or 2 Home; r10 data: a change of view repainted the whole screen,
    ldr r1, [r10, #56]              @ so what the other view drew is gone and its saved pixels are not this screen's
    cmp r1, r0
    it eq
    bxeq lr
    str r0, [r10, #56]
    b.w forget

settings:                           @ GR Meter's settings into data + 52 for the frame: bit 0 Segment Size Small, bit 1 Show dB On
    push {r4, lr}
    movs r0, #SETTING_GR_SEG_SIZE
    movs r1, #SETTING_GR_SEG_SIZE_MAX
    movs r2, #SETTING_GR_SEG_SIZE_DEFAULT
    bl hxtra_setting_get
    mov r4, r0
    movs r0, #SETTING_GR_SHOW_DB
    movs r1, #SETTING_GR_SHOW_DB_MAX
    movs r2, #SETTING_GR_SHOW_DB_DEFAULT
    bl hxtra_setting_get
    orr.w r0, r4, r0, lsl #1
    adr.w r1, data
    str r0, [r1, #52]
    pop {r4, pc}
.endif

slots:                              @ r0 a layout, r1 0 to take every light off, 1 to draw it, r2 the bar, r3 its offset; r11 the framebuffer
    push {r4-r9, lr}                @ [sp] the bottom row, [sp, #4] the colour, [sp, #8] the one drawn, [sp, #12] the bar's eprev,
    sub sp, #28                     @ [sp, #16] its esave, [sp, #20] its offset
    mov r7, r0
    mov r8, r1
    str r3, [sp, #20]
    mov r0, r2
    bl barbufs
    str r0, [sp, #12]
    str r1, [sp, #16]
    movs r9, #0                     @ slot j, counting left to right or top to bottom
eslot:
.if !GR_XL
    cmp r9, #24
    bhs eseg                        @ the readout's pixels
    tst r7, #0x20
    bne eslotdone                   @ the readout alone
    tst r7, #0x20000
    bne eseg                        @ Small's segments
    cmp r9, #10
    bhs eslotdone                   @ Large: ten lights
.endif
    ubfx r0, r7, #8, #8             @ Position, as layout places it
    ubfx r1, r7, #24, #7            @ Thickness
    cbz r0, emid
    subs r0, #1
    lsls r2, r0, #31
    bne eupright
    lsl.w r4, r9, #5                @ x
    movs r6, #30                    @ w
    mov r5, r1                      @ h
    cmp r0, #0
    ite eq
    rsbeq.w r3, r1, #240            @ Top's bottom row; Bottom's is 0
    movne r3, #0
    b erect
eupright:
    movs r2, #24
    mul r3, r9, r2
    rsb.w r3, r3, #216
    mov r6, r1
    movs r5, #21
    cmp r0, #1
    ite eq
    moveq r4, #0
    rsbne.w r4, r1, #320
    b erect
emid:
    lsl.w r4, r9, #5
    movs r6, #30
    mov r5, r1
    adds r3, r1, #1
    lsrs r3, r3, #1
    adds r3, #0x76
    subs r3, r3, r1
erect:                              @ x r4, bottom row r3, w r6, h r5
    str r3, [sp, #0]
    mov r0, r9
.if GR_XL
    ubfx r2, r7, #16, #8
.else
    ubfx r2, r7, #16, #1
.endif
    cbz r2, eforward
    rsb.w r0, r9, #9
eforward:
    movs r1, #0                     @ an unlit light draws nothing: the text under it shows whole
.if GR_XL
    uxtb r2, r7
.else
    and r2, r7, #15
.endif
    cmp r0, r2
    bhs ecolour
    adr.w r3, colours               @ 0xRRGGBB to the screen's 5-6-5, blue high and red low
    ldr.w r3, [r3, r0, lsl #2]
    ubfx r1, r3, #3, #5
    lsls r1, r1, #11
    ubfx r2, r3, #10, #6
    orr.w r1, r1, r2, lsl #5
    ubfx r2, r3, #19, #5
    orrs r1, r2
ecolour:                            @ x r4, bottom row [sp], w r6, h r5, the colour r1: moved by the bar's offset, away from the edge
    ldr r0, [sp, #20]               @ or up from Middle, then left out where it would leave the screen
    cbz r0, eplaced
    ubfx r2, r7, #8, #8
    cmp r2, #2
    beq eleft
    cmp r2, #4
    beq eright
    ldr r3, [sp, #0]
    cmp r2, #1
    ite eq
    subeq r3, r3, r0
    addne r3, r3, r0
    str r3, [sp, #0]
    b eplaced
eleft:
    add r4, r0
    b eplaced
eright:
    subs r4, r4, r0
eplaced:
    ldr r3, [sp, #0]
    cmp r3, #0
    blt eslotdone
    adds r0, r3, r5
    cmp r0, #240
    bgt eslotdone
    cmp r4, #0
    blt eslotdone
    adds r0, r4, r6
    cmp.w r0, #320
    bgt eslotdone
    cmp r8, #0
    it eq
    moveq r1, #0
    str r1, [sp, #4]
    ldr r0, [sp, #12]
    add.w r0, r0, r9, lsl #1
    ldrh r2, [r0]                   @ the colour this slot is drawn in, 0 for none
    strh r1, [r0]
    str r2, [sp, #8]
    orrs r1, r2
    beq eslotdone
    ldr r12, [sp, #16]              @ this slot's saved pixels: 600 for a 30 x 20 light at most
.if GR_XL
    mov.w r0, #1200
    mla r12, r9, r0, r12
.else
    cmp r9, #24
    bhs esegglyph
    tst r7, #0x20000
    bne esegsave
    mov.w r0, #1200
    mla r12, r9, r0, r12
    b ecol
esegsave:                           @ 160 for a segment
    mov.w r0, #320
    mul r0, r9, r0
    b esegat
esegglyph:                          @ 4 for each readout pixel, after the lights'
    movw r0, #10 * 1200 - 24 * 8
    add.w r0, r0, r9, lsl #3
esegat:
    add r12, r0
.endif
ecol:                               @ the framebuffer is column-major and bottom-up: pixel (x, y) at fb + 2 * (240 x + y)
    ldr r3, [sp, #0]
    movs r0, #240
    mla r0, r4, r0, r3
    add.w r0, r11, r0, lsl #1
    mov lr, r5
epix:
    ldrh r1, [r0]
    ldr r2, [sp, #8]
    ldr r3, [sp, #4]
    cbnz r3, epaint
    cmp r1, r2                      @ restore only what is still ours: a stock paint may have drawn here since
    itt eq
    ldrheq r1, [r12]
    strheq r1, [r0]
    b enext
epaint:
    cbz r2, ekeep                   @ newly lit: save every pixel it covers
    cmp r1, r2
    beq ecover                      @ else only those a stock paint drew since
ekeep:
    strh r1, [r12]
ecover:
    strh r3, [r0]
enext:
    adds r0, #2
    add.w r12, r12, #2
    subs.w lr, lr, #1
    bne epix
    adds r4, #1
    subs r6, #1
    bne ecol
eslotdone:
    add.w r9, r9, #1
.if GR_XL
    cmp.w r9, #10
.else
    cmp r9, #24 + 75
.endif
    bne eslot
    add sp, #28
    pop {r4-r9, pc}

.if !GR_XL
eseg:                               @ Small: slots 0..23 the 1 dB segments; either size: 24..98 the readout's 2 x 2 px pixels
    ubfx r0, r7, #8, #8             @ Position
    ubfx r1, r7, #24, #7            @ Thickness
    cmp r9, #24
    bhs eglyph
    movs r2, #0                     @ a wider gap after 3, 6, 12 and 18 dB
    cmp r9, #3
    it hs
    addhs r2, #2
    cmp r9, #6
    it hs
    addhs r2, #2
    cmp r9, #12
    it hs
    addhs r2, #2
    cmp r9, #18
    it hs
    addhs r2, #2
    cmp r0, #2
    beq ebarup
    cmp r0, #4
    beq ebarup
    movs r3, #10
    mla r4, r9, r3, r2
    adds r4, #8                     @ 8 px wide, x 8..253 left to right
    tst r7, #0x10000
    it ne
    rsbne r4, r4, #312              @ Reverse: right to left
    movs r6, #8
    mov r5, r1
    bl eacross
    b ebarlit
ebarup:
    movs r3, #9
    mla r3, r9, r3, r2
    adds r3, #2                     @ 7 px high, rows 2..223 down from the top
    tst r7, #0x10000
    it eq
    rsbeq r3, r3, #233              @ Normal: top to bottom
    mov r6, r1
    movs r5, #7
    cmp r0, #2
    ite eq
    moveq r4, #0
    rsbne r4, r1, #320
ebarlit:
    str r3, [sp, #0]
    movs r1, #0                     @ an unlit segment draws nothing, as an unlit light
    ubfx r2, r7, #18, #6
    cmp r9, r2
    bhs ecolour
    adr.w r0, segcolours
    ldrh.w r1, [r0, r9, lsl #1]
    b ecolour
eglyph:                             @ the readout at the end the bar fills toward: sign, tens, units, d, b
    tst r7, #0x10
    beq eslotdone                   @ Show dB Off
    sub.w r2, r9, #24
    movs r3, #15
    udiv r12, r2, r3                @ the character
    mls r2, r12, r3, r2             @ its pixel, row-major from the top left
    movs r3, #3
    udiv r5, r2, r3
    mls r6, r5, r3, r2              @ the pixel's column, r5 its row
    lsl.w r4, r12, #3
    add.w r4, r4, r6, lsl #1        @ 8 px a character
    lsls r5, r5, #1
    tst r7, #0x20000
    beq eglarge
    cmp r0, #2
    beq eglyphup
    cmp r0, #4
    beq eglyphup
    tst r7, #0x10000
    ite eq
    addeq.w r4, r4, #264
    addne r4, #18
    cmp r0, #1
    beq eglyphtop
    cmp r0, #3
    beq eglyphbottom
    bl eacross                      @ Middle: centred on the bar
    add.w r3, r3, r1, lsr #1
    adds r3, #3
    b eglyphy
eglyphtop:
    movs r3, #238
    b eglyphy
eglyphbottom:
    movs r3, #8
    b eglyphy
eglyphup:
    cmp r0, #2
    ite eq
    addeq r4, #2
    addne.w r4, r4, #280
    tst r7, #0x10000
    ite eq
    moveq r3, #10                   @ Normal: under the bar
    movne r3, #236
eglyphy:
    subs r3, r3, r5
    str r3, [sp, #0]
    ubfx r6, r7, #18, #6            @ the reduction in dB
    cmp r12, #0
    bne enotsign
    movs r0, #11                    @ blank at 0 dB, else a minus
    cbz r6, eglyphbits
    movs r0, #10
    b eglyphbits
enotsign:
    movs r3, #10
    udiv r0, r6, r3                 @ tens
    cmp r12, #2
    blo eglyphbits
    bne eletters
    mls r0, r0, r3, r6              @ units
    b eglyphbits
eletters:
    add.w r0, r12, #9               @ d, b
eglyphbits:
    adr.w r3, glyphs
    ldrh.w r0, [r3, r0, lsl #1]
    lsr.w r0, r0, r2
    movw r1, #0x0841                @ a dark cell, so the digits read over text; 0 would mean nothing drawn
    tst r0, #1
    it ne
    movwne r1, #0xffff
    movs r5, #2
    movs r6, #2
    b ecolour

eglarge:                            @ Large: beside the lights, 2 px in from them, at the end they fill toward
    cmp r0, #2
    beq eglup
    cmp r0, #4
    beq eglup
    tst r7, #0x10000
    ite eq
    addeq.w r4, r4, #280
    addne r4, #2
    cmp r0, #1
    beq egltop
    bl eacross                      @ Bottom, Middle: above the band
    add r3, r1
    adds r3, #10
    b eglyphy
egltop:                             @ Top: under it
    rsb.w r3, r1, #236
    b eglyphy
eglup:                              @ Left, Right: inside the column, at its bottom or, in Reverse, its top
    cmp r0, #2
    bne eglright
    add r4, r1
    adds r4, #2
    b eglrows
eglright:
    add.w r4, r4, #280
    subs r4, r4, r1
eglrows:
    tst r7, #0x10000
    ite eq
    moveq r3, #8
    movne r3, #235
    b eglyphy

eacross:                            @ r0 Position Middle, Top or Bottom, r1 Thickness -> r3 the band's bottom row, as the lights'
    cmp r0, #3
    beq eabottom
    rsb.w r3, r1, #240
    cmp r0, #1
    it eq
    bxeq lr
    adds r3, r1, #1
    lsrs r3, r3, #1
    adds r3, #0x76
    subs r3, r3, r1
    bx lr
eabottom:
    movs r3, #0
    bx lr
.endif

showing:                            @ -> r0 nonzero while list A paints the Edit view and list B its top half, as the UI loop picks them
    push {r4, lr}
    ldr r0, =0x281f35b8             @ list A's head
    bl painted
    ldr r1, =0x28128270
    subs r4, r0, r1
    ldr r0, =0x281f3d2c             @ list B's head
    bl painted
    ldr r1, =0x281282f8
    subs r0, r0, r1
    orrs r0, r4
    ite eq
    moveq r0, #1
    movne r0, #0
    pop {r4, pc}
painted:                            @ r0 a view list's head -> r0 the view of its first active node, 0 for none or no paint
    ldr r0, [r0]
pnode:
    cbz r0, pdone
    ldr r1, [r0, #0]
    lsls r1, r1, #31
    bmi pactive
    ldr r0, [r0, #0x14]
    b pnode
pactive:
    ldr r1, [r0, #4]
    cmp r1, #0
    ite ne
    ldrne r0, [r0, #0xc]
    moveq r0, #0
pdone:
    bx lr

selected:                           @ -> r0 nonzero when the selected block is one of the compressors in gr.inc
    push {r4-r6, lr}
    sub sp, #8
    add r0, sp, #4
    ldr r3, =GR_SELECTED            @ the selected block's ID; takes its own lock
    blx r3
    subs r4, r0, #1                 @ IDs 1..8 are block records 0..7, IDs 11..18 records 8..15, the second row (0x28e07328)
    cmp r4, #8
    blo eblock
    subs r4, r0, #3
    subs r0, r4, #8
    cmp r0, #8
    bhs enone
eblock:
    ldr r5, =GR_DSP_PTR             @ the DSP model: block records of 0x54 bytes
    ldr r5, [r5]
    cbz r5, enone
    movs r0, #0
    ldr r3, =GR_DSP_LOCK            @ its lock, as dsp_meter.s takes it
    blx r3
    movs r6, #0
    movs r2, #0x54
    mla r0, r4, r2, r5
    ldr r0, [r0, #0x14]             @ the block's handle among the preset's nodes
    cmp r0, #0x4b
    bhi eunlock
    add.w r1, r5, #0x4400
    ldr r1, [r1]
    add.w r1, r1, r0, lsl #2
    ldr r1, [r1, #0x24]
    cbz r1, eunlock
    ldrb r2, [r1, #5]
    cmp r2, #1
    bne eunlock                     @ kind 1: a block object
    ldr r6, [r1, #0x54]             @ its model's name, an Entry 3 string index
eunlock:
    movs r0, #0
    ldr r3, =GR_DSP_UNLOCK
    blx r3
    adr.w r1, comps
    movs r2, #COMP_COUNT
ecomp:
    ldrh r0, [r1], #2
    cmp r0, r6
    beq eyes
    subs r2, #1
    bne ecomp
enone:
    movs r0, #0
    b eout
eyes:
    movs r0, #1
eout:
    add sp, #8
    pop {r4-r6, pc}

.if GR_XL
.thumb_func
gr_view_lock:                       @ before a Pedal Edit transition's widget lock: the view-list mutex first, as the paint task takes it
    ldr r0, =GR_VIEW_MUTEX
    ldr r3, =GR_MUTEX_LOCK
    bx r3

.thumb_func
gr_view_unlock:                     @ after the transition's view sync
    ldr r0, =GR_VIEW_MUTEX
    ldr r3, =GR_MUTEX_UNLOCK
    bx r3
.endif

.if !GR_XL
HXTRA_SETTING_GET
.endif

.ltorg
.balign 4
lights:                             @ a compressor pedal's GR lights, 1 2 3 4 6 8 10 14 19 25 dB, in 1/256 octaves
    .hword 43, 85, 128, 170, 255, 340, 425, 595, 808, 1063
colours:                            @ lights 1..10
    .word 0x00ff00, 0x66ff00, 0xb3ff00, 0xffff00, 0xffd000, 0xffa500, 0xff7f00, 0xff5500, 0xff2a00, 0xff0000
.if !GR_XL
segcolours:                         @ Segments 1..24 dB, green to red, in the screen's 5-6-5
    .hword 0x26e3, 0x26e5, 0x26e7, 0x26e9, 0x26ec, 0x26ee, 0xef2, 0xef4, 0xef6, 0xef8, 0xefb, 0xefd, 0x67f, 0x5bf, 0x4ff, 0x45f
    .hword 0x39f, 0x2df, 0x21f, 0x1bf, 0x15f, 0x11f, 0xbf, 0x5f
glyphs:                             @ the readout's 3 x 5 font, bit 0 the top left pixel, rows of 3 bits: 0..9, minus, blank, d, b (a capital B reads as 8)
    .hword 0x7b6f, 0x749a, 0x73e7, 0x79e7, 0x49ed, 0x79cf, 0x7bcf, 0x24a7, 0x7bef, 0x79ef, 0x1c0, 0x0, 0x7be4, 0x7bc9
.endif
comps:                              @ the compressor models' names, from gr.inc
    COMP_NAMES
knobat:                             @ the index of each one's first GR knob (Mtr Position), from gr.inc
    COMP_KNOBS
.balign 2
events:                             @ the events' names, from gr.inc
    EVENTS
.balign 4
data:                               @ 0 shown reduction (Q16), 4 a slot gone silent (bars -> sync), 8 spare, 12 a paint has run, 16 repaint,
    .space 52                       @ 20 ours shown, 24 spare, 28 frames, 32 the shown compressor's knobs (sync), 36 relayout at frame, 40 layout,
                                    @ 44 the selected divider segment, 48 the layout drawn into the framebuffer, 52 GR Meter's settings,
.if !GR_XL                          @ 56 the view that drew it (1 Edit, 2 Home), 60 the Home widgets shown, 64 held by Footswitch View
    .space 16
.endif
.if GR_XL
.balign 4
gr_line_middle:
    .word 0

.thumb_func
gr_play:
    movs r2, #0
    b gr_xl_paint

.thumb_func
gr_edit:
    movs r2, #1
gr_xl_paint:
    push {r4-r8, r11, lr}
    mov r11, r0
    mov r4, r1
    mov r6, r2
    bl sync
    adr.w r5, data
    ldr r0, [r5, #48]
    cbz r0, gr_xl_current
    movs r1, #0
    movs r2, #0
    movs r3, #0
    bl slots
    movs r0, #0
    str r0, [r5, #48]
gr_xl_current:
    ldr r7, [r5, #40]
    cbz r7, gr_xl_line
    cbz r6, gr_xl_line
    bl selected
    cmp r0, #0
    it eq
    moveq r7, #0
gr_xl_line:
    adr.w r3, gr_line_middle
    movs r2, #0
    cbz r7, gr_xl_line_store
    ubfx r2, r7, #8, #8
    cmp r2, #0
    ite eq
    lsreq r2, r7, #31
    movne r2, #0
gr_xl_line_store:
    str r2, [r3]
    cbz r7, gr_xl_out
    mov r0, r7
    movs r1, #1
    movs r2, #0
    movs r3, #0
    bl slots
    str r7, [r5, #48]
gr_xl_out:
    mov r0, r4
    pop {r4-r8, r11, pc}
.endif
want:                               @ colour, x, y, w, h
    .space 20
.if !GR_XL
eprev:                              @ the colour each Edit-view light, segment or readout pixel was drawn in
    .space EPREV_SPACE
.endif
widgets:                            @ ten slots for each edge, Top, Left, Bottom, Right, then Middle's slots 4..9
    .space 46 * 0x1c
nodes:                              @ their backing nodes
    .space 46 * 0x28
.if GR_XL
eprev:                              @ the colour each Edit-view light was drawn in
    .space 20
.endif
esave:                              @ bar 0's: the pixels under each light drawn into the framebuffer, then under the readout's
    .space ESAVE
farbase:                            @ the routines of the compressors' events and knobs, after the big buffers
abo_at:                             @ -> r0 abo
    adr.w r0, abo
    bx lr

barat:                              @ r0 a bar -> r0 its record in btab; keeps r2, r3
    ldr r1, =btab - farbase
    add.w r0, r1, r0, lsl #5
    adr.w r1, farbase
    add r0, r1
    bx lr

barbufs:                            @ r0 a bar -> r0 its eprev, r1 its esave: bar 0 the ones before farbase, bars 1.. in ebufs
    adr.w r2, farbase
.if !GR_XL
    cbnz r0, bbuf
.endif
    ldr r0, =farbase - eprev
    subs r0, r2, r0
    ldr r1, =farbase - esave
    subs r1, r2, r1
    bx lr
.if !GR_XL
bbuf:
    subs r0, #1
    ldr r1, =ebufs - farbase
    add r2, r1
    movw r1, #EPREV_SPACE + ESAVE
    mla r0, r0, r1, r2
    add.w r1, r0, #EPREV_SPACE
    bx lr

forget:                             @ every bar drawn nowhere, no colour of its eprev drawn: a change of view
    push {r4, r5, lr}
    movs r5, #0
fbar:
    mov r0, r5
    bl barat
    movs r1, #0
    str r1, [r0, #16]
    str r1, [r0, #20]
    mov r0, r5
    bl barbufs
    movs r1, #0
    movs r2, #EPREV_SPACE / 4
fclear:
    str r1, [r0], #4
    subs r2, #1
    bne fclear
    adds r5, #1
    cmp r5, #NBAR
    bne fbar
    pop {r4, r5, pc}
.endif

bars:                               @ from the frame: a bar for each event of each compressor whose Mtr Size is on, NBAR at most,
    push {r4-r11, lr}               @ into btab -> r1 bar 0's layout, 0 for none; r0 nonzero when a bar's layout or place changed
    sub sp, #76                     @ [sp, #0..#16] the room taken at each Position so far, [sp, #20] changed, [sp, #24] bar 0's
    movs r0, #0                     @ reduction, [sp, #28..#44] the bar with the last readout on Home at each Position, [sp, #48]
    movs r1, #0                     @ the bar with the last readout within the compressor (0: none yet),
                                    @ [sp, #52..#72] each bar's readout flags, written into btab once all are known (a paint
                                    @ between would see a flag set that a later bar takes back)
bclear:
    str r0, [sp, r1]
    adds r1, #4
    cmp r1, #76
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
    bhs bflags
    add.w r4, r9, #A_TAB
    add.w r4, r4, r7, lsl #5
    ldr r6, [r4, #16]               @ its first slot
    ldr r8, [r4, #20]               @ its events
    movs r5, #0                     @ the room its bars before took: the offset within it
    movs r0, #0
    str r0, [sp, #48]
bev:
    cmp r8, #0
    beq bnextc
    cmp r11, #NBAR
    beq bflags
    ldr r1, [r6, #S_AGE]
    cmp r1, #STALE
    bhs bquiet                      @ silent for a second: 0 dB, as sync's resubscribing will bring the events back
    adds r1, #1
    str r1, [r6, #S_AGE]
    ldr r0, [r6, #S_VAL]
    cmp r1, #STALE
    bne bread
    ldr r2, =data - farbase         @ the first silent frame: ask for a paint, whose sync subscribes afresh
    adr.w r3, farbase
    add r2, r3
    movs r3, #1
    str r3, [r2, #4]
    str r3, [r2, #16]
    b bread
bquiet:
    movs r0, #0
bread:
    bl fdb
    mov r2, r0
    cmp r11, #0
    it eq
    streq r0, [sp, #24]
    ldr r3, [r4, #24]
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
    str r3, [r10, #8]
    str r5, [r10, #12]
    ubfx r1, r0, #8, #8             @ Show dB: does its readout fit? It lies beyond the bar's room, 10 px across, at Left and Right
    add.w r12, r2, #10              @ 40; when a later bar comes closer than that, its lights would cover the readout, so the
    cmp r1, #2                      @ earlier bar gives it up: of the bars at one Position the last shows it, beyond the stack
    it eq                           @ (+ 24: bit 0 on Home, bit 1 in Edit)
    addeq.w r12, r2, #40
    cmp r1, #4
    it eq
    addeq.w r12, r2, #40
    movs r0, #3
    add.w lr, sp, #52
    str.w r0, [lr, r11, lsl #2]
    add.w r1, sp, r1, lsl #2
    ldr lr, [r1, #28]               @ the bar with the last readout on Home at its Position
    cmp lr, #0
    beq bhfit
    ldr r0, [lr, #8]
    subs r0, r3, r0
    cmp r0, r12
    bge bhfit
    sub.w r0, lr, r10               @ its flags: (its index - this bar's) * BAR bytes back
    add.w r0, sp, r0, asr #3
    add.w r0, r0, r11, lsl #2
    ldr lr, [r0, #52]
    bic lr, lr, #1
    str lr, [r0, #52]
bhfit:
    str r10, [r1, #28]
    ldr lr, [sp, #48]               @ the bar with the last readout within the compressor
    cmp lr, #0
    beq befit
    ldr r0, [lr, #12]
    subs r0, r5, r0
    cmp r0, r12
    bge befit
    sub.w r0, lr, r10               @ its flags: (its index - this bar's) * BAR bytes back
    add.w r0, sp, r0, asr #3
    add.w r0, r0, r11, lsl #2
    ldr lr, [r0, #52]
    bic lr, lr, #2
    str lr, [r0, #52]
befit:
    str r10, [sp, #48]
    add r5, r2
    adds r10, #BAR
    adds r11, #1
    adds r6, #SLOT
    subs r8, #1
    b bev
bnextc:
    adds r7, #1
    b bcomp
bflags:                             @ the flags into btab, one write each
    sub.w r0, r10, r11, lsl #5
    add r1, sp, #52
    movs r2, #0
bflag:
    cmp r2, r11
    beq brest
    ldr.w r3, [r1, r2, lsl #2]
    str r3, [r0, #24]
    adds r0, #BAR
    adds r2, #1
    b bflag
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
    add sp, #76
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
    add.w r2, r0, #0x4400
    ldr r2, [r2]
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
    cmp r4, #16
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
    ldr r3, =GR_UNSUBSCRIBE
    blx r3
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
    add.w r1, r5, #0x4400
    ldr r1, [r1]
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
    cmp r4, #8
    ite lo
    addlo r0, r4, #1                @ IDs 1..8 are records 0..7, 11..18 records 8..15 (selected)
    addhs r0, r4, #3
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
    cmp r4, #16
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
    add.w r0, r5, #0x4400
    ldr r8, [r0, #8]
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
    add.w r0, r5, #0x4400
    ldr r8, [r0, #8]                @ the events' owner table, the app's word 0x1102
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
    str r0, [r11]
    ldr r0, [r11, #0x20]
    str r0, [r11, #4]
    ldrb r0, [r11, #0x1c]
    strb r0, [r11, #8]
    movs r0, #0
    str r0, [r11, #S_VAL]
    str r0, [r11, #S_AGE]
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
.if !GR_XL
ebufs:                              @ bars 1..: each its eprev, then its esave
    .space (NBAR - 1) * (EPREV_SPACE + ESAVE)
.endif
