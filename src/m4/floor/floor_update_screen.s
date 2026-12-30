@ floor_update_screen.s - Helix Floor: nothing of ours on the Home screen while the firmware updates or shuts down
@ (tools/patch_floor_update_screen.py). us_home is the Home view's paint: with the stock's flag set only the stock paint runs, else
@ the paints of our features, which end in the stock one.
.syntax unified
.thumb

.equ UPDATING, 0x28114aa1           @ () -> 1 from the start of an update or a shutdown on, never 0 again before the restart
.equ STOCK_PAINT, 0x280d6be9        @ (frame, view)

.thumb_func
.global us_home
us_home:                            @ (frame, view) -> the paint's result
    push {r0, r1, r4, lr}
    ldr r3, =UPDATING
    blx r3
    cmp r0, #0
    ite eq
    ldreq r3, us_else
    ldrne r3, =STOCK_PAINT
    pop {r0, r1, r4, lr}
    bx r3

.balign 4
us_else:                            @ the paint that was there (Thumb): the build writes it
    .word 0
.ltorg
