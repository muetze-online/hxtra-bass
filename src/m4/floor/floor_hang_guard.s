@ floor_hang_guard.s - Hang Guard's restart on the Helix Floor (tools/patch_floor_hang_guard.py), src/m4/hang_guard.s at the Floor's
@ addresses: the HardFault vector and the vectors the stock app leaves on a bkpt point here. A fault, or a stock assert (cpsid i; bkpt,
@ which with no debugger becomes a HardFault even with interrupts off), then restarts the unit as the stock restart does, instead
@ of leaving it stopped until a power cycle. No stack (the fault may come from one), no calls. The third fault in a row that
@ comes within 60 s of its boot stops the unit as stock does, so a build or preset that faults at every boot does not restart it for
@ ever. The Floor keeps its request for the update mode in a file, not in SRAM: nothing to clear before the restart.
@ hg_links: the entries of the DSP links' methods that write a message, each under the links' lock (hg_link_send).
.syntax unified
.thumb

.equ RESET, 0x40053100              @ the reset generator's RESET_CTRL0: 1 resets the core, as the stock restart (0x28114d88) does
.equ CLOCK, 0x10086200              @ the SysTick's count, 64 bits, one every 10 us, zeroed at boot
.equ EARLY, 6000000                 @ 60 s of it
.equ RECORD, 0x1008c000             @ SRAM no stock code uses, kept over a restart: MAGIC, the count, ~(MAGIC + the count)
.equ MAGIC, 0x31524748              @ "HGR1"
.equ STOP_AT, 3
.equ LINK_LOCK, 0x28156d20          @ the recursive mutex of both DSPs' links, which stock takes only around its batched sends
.equ MUTEX_LOCK, 0x10089149
.equ MUTEX_UNLOCK, 0x10089169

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

.thumb_func
hg_link_send:                       @ r12 = a stock method that writes one message to a DSP: it, with the links' lock held
    push {r4-r7, lr}
    sub sp, #20                     @ four stack arguments and r3; the caller's own start at sp + 40
    mov r4, r12
    mov r5, r0
    mov r6, r1
    mov r7, r2
    str r3, [sp, #16]
    ldr r0, =LINK_LOCK
    ldr r12, =MUTEX_LOCK
    blx r12
    ldr r3, [sp, #40]
    str r3, [sp]
    ldr r3, [sp, #44]
    str r3, [sp, #4]
    ldr r3, [sp, #48]
    str r3, [sp, #8]
    ldr r3, [sp, #52]
    str r3, [sp, #12]
    ldr r3, [sp, #16]
    mov r12, r4
    mov r4, r0                      @ 0: the lock is held (it is refused only in an interrupt)
    mov r0, r5
    mov r1, r6
    mov r2, r7
    blx r12
    mov r5, r0
    cbnz r4, 1f
    ldr r0, =LINK_LOCK
    ldr r12, =MUTEX_UNLOCK
    blx r12
1:  mov r0, r5
    add sp, #20
    pop {r4-r7, pc}
.ltorg

@ The methods that write, in the order of their table (0x1000f1c8; its entries 14, which reads, and 21, which holds the stream, stay)
.global hg_links
.thumb_func
hg_links:
.irp method, 0x1000e611, 0x1000e5ed, 0x1000e5cd, 0x1000e849, 0x1000eb85, 0x1000ea95, 0x1000f0b1, 0x1000ef69, 0x1000e935, 0x1000eb0d, 0x1000eec5, 0x1000e9a9, 0x1000ea1d, 0x1000e75d, 0x1000e6e9, 0x1000e8c1, 0x1000f00d, 0x1000e7d5, 0x1000ee21, 0x1000e675, 0x1000e631, 0x1000e5a5, 0x1000ebfd, 0x1000ecf5, 0x1000ec79, 0x1000ed79
    movw r12, #(\method & 0xffff)
    movt r12, #(\method >> 16)
    b.w hg_link_send
.endr
