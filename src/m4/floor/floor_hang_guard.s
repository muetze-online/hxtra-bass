@ floor_hang_guard.s - Hang Guard's restart on the Helix Floor (tools/patch_floor_hang_guard.py), src/m4/hang_guard.s at the Floor's
@ addresses: the HardFault vector and the vectors the stock app leaves on a bkpt point here. A fault, or a stock assert (cpsid i; bkpt,
@ which with no debugger becomes a HardFault even with interrupts off), then restarts the unit as the stock restart does, instead
@ of leaving it stopped until a power cycle. No stack (the fault may come from one), no calls. The third fault in a row that
@ comes within 60 s of its boot stops the unit as stock does, so a build or preset that faults at every boot does not restart it for
@ ever. The Floor keeps its request for the update mode in a file, not in SRAM: nothing to clear before the restart.
.syntax unified
.thumb

.equ RESET, 0x40053100              @ the reset generator's RESET_CTRL0: 1 resets the core, as the stock restart (0x28114d88) does
.equ CLOCK, 0x10086200              @ the SysTick's count, 64 bits, one every 10 us, zeroed at boot
.equ EARLY, 6000000                 @ 60 s of it
.equ RECORD, 0x1008c000             @ SRAM no stock code uses, kept over a restart: MAGIC, the count, ~(MAGIC + the count)
.equ MAGIC, 0x31524748              @ "HGR1"
.equ STOP_AT, 3

.global hg_restart
hg_restart:
    cpsid i
    ldr r0, =RECORD
    ldr r12, =MAGIC
    ldr r1, [r0]
    ldr r2, [r0, #4]
    ldr r3, [r0, #8]
    cmp r1, r12
    bne 1f
    add r1, r1, r2
    mvns r1, r1
    cmp r1, r3
    bne 1f
    cmp r2, #STOP_AT
    blo 2f
1:  movs r2, #0                     @ no record: a power cycle leaves these words garbled, not cleared
2:  ldr r1, =CLOCK
    ldr r3, [r1, #4]
    ldr r1, [r1]
    cbnz r3, 3f
    ldr r3, =EARLY
    cmp r1, r3
    bhs 3f
    adds r2, #1
    b 4f
3:  movs r2, #0
4:  subs r3, r2, #STOP_AT
    it eq
    moveq r2, #0                    @ after the stop, the power cycle starts a new row even if the words survive it
    str r12, [r0]
    str r2, [r0, #4]
    add r1, r12, r2
    mvns r1, r1
    str r1, [r0, #8]
    dsb
    cbz r3, stop
    ldr r0, =RESET
    movs r1, #1
    str r1, [r0]
    dsb
stop:
    b stop                          @ until the reset; after the third fault as stock: interrupts off, here until a power cycle
.ltorg
