@ A save's capture and a change of snapshot.
@
@ The stock capture (HX Stomp 0x28de3924, HX Stomp XL 0x28de9790) copies the live values of the current snapshot into its record before a save. It holds the footswitch
@ manager's lock and takes D, the DSP model's lock, for each read; select takes D first and then the manager's lock, so a save and a
@ change of snapshot in two tasks could wait on each other for ever. This stands at the calls of the capture and takes, before
@ it, every lock the capture takes, waiting for one only while it holds none of them (docs/research/features/capture-order.md).
.syntax unified
.cpu cortex-m4
.thumb
.include "capture_order.inc"          @ CAPTURE, DSP_MODEL, SETTINGS_LOCK, FOOTSWITCH_LOCK (of the footswitch assignments' object), and the
                                      @ ROM's LOCK and UNLOCK (a recursive mutex, no timeout) and TASK_SELF (() -> the running task, as a
                                      @ mutex it takes names its owner), all of the unit (tools/features/capture_order.py)

.global capture_locked
.thumb_func
capture_locked:                       @ (manager), in place of the capture; its result, which no caller reads, is kept.
    push {r4, r5, r6, lr}             @ Taken before the capture, all of what it takes: D, the manager's lock, the settings' and the
    mov r4, r0                        @ footswitch assignments'. lock_all waits only while it holds none of the four, so this adds
    ldr r0, =DSP_MODEL                @ no order between them; the capture's own takes are then this task's and do not wait
    ldr r0, [r0]
    cbz r0, capture_locked_alone      @ no model yet, so no D: the capture as stock calls it
    sub sp, #16
    adds r0, #8                       @ D, the mutex DSP_LOCK takes
    str r0, [sp]
    adds r0, r4, #4
    str r0, [sp, #4]
    ldr r0, =SETTINGS_LOCK
    str r0, [sp, #8]
    ldr r0, =FOOTSWITCH_LOCK
    str r0, [sp, #12]
    mov r0, sp
    movs r1, #4
    bl take_all                       @ lock_all under its local name: no relocation
    mov r0, r4
    ldr r3, =CAPTURE
    blx r3
    mov r5, r0
    mov r0, sp
    movs r1, #4
    bl give_all
    add sp, #16
    mov r0, r5
    pop {r4, r5, r6, pc}
capture_locked_alone:
    mov r0, r4
    ldr r3, =CAPTURE
    blx r3
    pop {r4, r5, r6, pc}
.ltorg

@ Take every mutex of a list, or none. The task waits for one only while it holds none of the others: the first, and after that
@ whichever was found taken, which it then keeps while it tries the rest. Interrupts are masked from the look at a mutex's owner
@ to its take, so that no other task takes it between: the ROM's take of a free mutex or of one's own neither waits nor unmasks
.global lock_all
.thumb_func
lock_all:                             @ (list, n)
take_all:
    push {r4, r5, r6, r7, r8, r9, r10, lr}
    mov r4, r0
    mov r5, r1
    ldr r3, =TASK_SELF
    blx r3
    mov r8, r0
    mov.w r9, #0                      @ the one waited for
lock_all_wait:
    ldr.w r0, [r4, r9, lsl #2]
    ldr r3, =LOCK
    blx r3
    movs r6, #0
lock_all_try:
    cmp r6, r5
    bhs lock_all_done
    cmp r6, r9
    beq lock_all_next
    ldr.w r0, [r4, r6, lsl #2]
    mrs r7, primask
    cpsid i
    ldr r1, [r0]
    cbz r1, lock_all_free
    cmp r1, r8
    bne lock_all_busy
lock_all_free:
    ldr r3, =LOCK
    blx r3
    msr primask, r7
lock_all_next:
    adds r6, #1
    b lock_all_try
lock_all_busy:                        @ let go of what is taken, the last first, then wait for this one with empty hands
    msr primask, r7
    mov r10, r6
lock_all_back:
    cbz r6, lock_all_first
    subs r6, #1
    cmp r6, r9
    beq lock_all_back
    ldr.w r0, [r4, r6, lsl #2]
    ldr r3, =UNLOCK
    blx r3
    b lock_all_back
lock_all_first:
    ldr.w r0, [r4, r9, lsl #2]
    ldr r3, =UNLOCK
    blx r3
    mov r9, r10
    b lock_all_wait
lock_all_done:
    pop {r4, r5, r6, r7, r8, r9, r10, pc}

.global unlock_all
.thumb_func
unlock_all:                           @ (list, n)
give_all:
    push {r4, r5, r6, lr}
    mov r4, r0
    mov r5, r1
unlock_all_next:
    cbz r5, unlock_all_done
    subs r5, #1
    ldr.w r0, [r4, r5, lsl #2]
    ldr r3, =UNLOCK
    blx r3
    b unlock_all_next
unlock_all_done:
    pop {r4, r5, r6, pc}
.ltorg
