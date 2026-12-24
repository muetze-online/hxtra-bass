@ floor_looper.s - Helix Floor: the 1 Switch Looper's footswitch, for tools/patch_floor_looper.py; the HX Stomp's src/m4/looper.s
@ on the Floor's firmware, whose state machine, tick and looper object are the same code. With Looper Stop>Ply on Release, a press
@ on a stopped loop opens the double-press window as stock does but holds its play back: the release plays the loop as the stock
@ press would have, and a hold instead stops and clears it as the stock hold does after a double press, so nothing plays. With
@ Looper DblPress on Release, a release that finds the loop playing (not that of the press that stopped) sets the double-press window to
@ the 21 ticks the stock release gives the overdub it arms, so the window closes in the very tick that posts the overdub, and a second
@ press before it stops. Every other event, and every event with both settings on their stock values, goes to the stock unchanged.
@ The build puts VIRTUAL_GET and the two settings' lines before this file (patch_floor_virtual.head).
.syntax unified
.thumb
.equ PRESS, 1
.equ RELEASE, 2
.equ HOLD, 5
.equ TAIL, 0                        @ an event none of its cases takes: it runs only its common tail, which starts the DSP listener
.equ RELEASE_PLAYS, 1               @ Stop>Ply's Release
.equ FROM_RELEASE, 0                @ DblPress's Release
.equ LOOPER, 0x2809289d             @ () -> the looper
.equ PLAY, 0x280c6c81               @ (looper)
.equ STOCK_REST, 0x2807ebad         @ the state machine behind its first 8 bytes, which run here: r0 the looper, r5 the event
.equ STATE, 0x56                    @ the looper's state: 0 stopped, 1 playing, 2 recording, 3 overdubbing, 5 and 6 play once
.equ PLAYING, 1
.equ LOOP, 0x60                     @ a loop is recorded
.equ ACTED, 0x66                    @ halfword: the press started playback (a hold then clears) and acted (its release arms no overdub)
.equ SECOND, 0x68                   @ the second press of a double press is held: a hold while stopped stops and clears
.equ WINDOW, 0x74                   @ the double-press window in ticks, which a press opens
.equ WINDOW_TICKS, 20
.equ OVERDUB_TICKS, 21              @ the stock release's deferred overdub countdown; the tick counts the window down first

.thumb_func
.global lo_event
lo_event:                           @ r0 the switch, r1 the event: in place of the state machine 0x2807eba4
    push {r3, r4, r5, lr}           @ its own first instructions
    mov r5, r1
    ldr r3, =LOOPER
    blx r3
    mov r4, r0
    adr r2, pending
    ldrb r0, [r2]
    movs r3, #0
    strb r3, [r2]                   @ any event ends a held-back play
    ldrb.w r1, [r4, #STATE]
    cmp r5, #PRESS
    beq press
    cmp r5, #RELEASE
    beq release
    cmp r0, #0
    beq stock
    cmp r5, #HOLD
    bne stock
    cmp r1, #0
    bne stock                       @ playing since (MIDI, a Command Center command): the stock hold clears, as ACTED says
    ldrb.w r3, [r4, #LOOP]
    cbz r3, stock                   @ cleared since (as on a preset change): the stock hold does nothing
    movs r3, #1
    strb.w r3, [r4, #SECOND]
    b stock
release:
    cbz r0, window
    cbnz r1, window
    ldrb.w r3, [r4, #LOOP]
    cbz r3, window
    mov r0, r4
    ldr r3, =PLAY
    blx r3
window:
    ldrb.w r3, [r4, #SECOND]
    cbnz r3, stock                  @ the release of the press that stopped, even after MIDI's Play: the stock release clears SECOND
    ldrb.w r3, [r4, #STATE]         @ not r1: the held-back Play has changed the state since
    cmp r3, #PLAYING
    bne stock
    VIRTUAL_GET r2, r3, LOOPER_DBL_PRESS
    cmp r2, #FROM_RELEASE
    bne stock
    movs r3, #OVERDUB_TICKS
    str r3, [r4, #WINDOW]
    b stock
press:
    ldr r3, [r4, #WINDOW]
    cbnz r3, stock                  @ a second press: the stock press stops
    ldrb.w r3, [r4, #LOOP]
    cbz r3, stock                   @ no loop: it records
    cbnz r1, stock                  @ not stopped: it closes the loop, ends the overdub or does nothing
    VIRTUAL_GET r2, r3, LOOPER_STOP_PLAY
    cmp r2, #RELEASE_PLAYS
    bne stock
    movs r3, #WINDOW_TICKS
    str r3, [r4, #WINDOW]
    movw r3, #0x101
    strh.w r3, [r4, #ACTED]         @ as the stock press leaves it after its play
    adr r2, pending
    movs r3, #1
    strb r3, [r2]
    movs r5, #TAIL
stock:
    mov r0, r4
    ldr r3, =STOCK_REST
    bx r3

.ltorg
.balign 4
pending:                            @ 1 while a press holds its play back for its release
    .word 0
