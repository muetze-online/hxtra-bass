@ hxedit_snapshots.s - all six snapshots for a patched HX Edit (tools/features/hxedit_snapshots.py, tools/hxedit_snaps.py), on top of
@ More Snapshots (src/m4/more_snapshots.s), whose data and routines six.inc names by address.
@
@ The patched HX Edit reads the edit buffer with CMD_GET and writes it with CMD_SET where stock uses 0x16 and 0x15. CMD_GET's
@ reply lists six snapshots, bank A then bank B, with the current one 0..5, and no flip to bank A for the read; CMD_SET, and any
@ other preset data whose snapshot list is longer than three, has its entries 4..6 parsed into bank B and its list cut to the three
@ the stock parser has room for. The stock parser writes entry k at manager + k * 0x260 without a limit, so the cut is also what
@ keeps a longer list from overwriting the manager's fields.
@ From a CMD_GET until the next stock 0x16 the editor speaks the six dialect: recall (0x58), rename (0x59) and colour (0x62) take
@ 0..5, and the notifies that carry a snapshot give 0..5.
.syntax unified
.thumb
.include "hxtra.inc"
.include "six.inc"                  @ SNAPS_DATA, SNAPS_SHADOW, SNAPS_NAMES, SNAPS_VALUE, SNAPS_USB_RENAME, SNAPS_DSP_LOCK,
                                    @ SNAPS_DSP_UNLOCK, SNAPS_MATCH_BANK, CMD_GET, CMD_SET
.equ MANAGER, 0x2812c630
.equ REC, 0x260                     @ a snapshot record
.equ RECS, 0xc                      @ record 0, in the manager
.equ VALID, 0x24b                   @ in a record: it holds a sound
.equ RENAMED, 0x24c                 @ it has a name of its own
.equ COLOUR, 0x254                  @ its colour, 0 the default
.equ CONTROLLERS, 0x741             @ in the manager: the snapshot controllers' count,
.equ SWITCHES, 0x742                @ the footswitch entries',
.equ CUR, 0x743                     @ the current snapshot
.equ SAVING, 2                      @ in snaps_data: a serializer has bank A in the manager while bank B is live
.equ RELAYOUT, 7                    @ the Home view's labels are to be laid out again
.equ LEDS, 12                       @ the footswitch rings are to be refreshed
.equ OPEN, 13                       @ 1 the data being parsed opens in bank B
.equ MARKED, 14                     @ a halfword, snaps_match_bank clears it
.equ CROSSING, 16                   @ a cross's select runs, before byte 0 flips
.equ SIX, 17                        @ the serializer running writes six snapshots: no flip to bank A (snaps_saving)
.equ USB_REGISTER, 0x28e165f1       @ (command, &{first, then, deferred}): the editor service's command table
.equ NO_PARAMS, 0x28e19205          @ () -> 0: the check of a command without parameters, 0x16's first
.equ GET_STOCK, 0x28e1c55d          @ (stream, request): get edit buffer, 0x16's then
.equ SET_FIRST, 0x28e19209          @ set edit buffer, 0x15's first,
.equ SET_DEFERRED, 0x28e1c189       @ and its deferred word
.equ SERIALIZE, 0x28deacf5          @ (stream, toc): the preset serializer 0x16 calls
.equ WRITER, 0x28de3c9d             @ (manager, stream {context, write}, 0): the snapshot section, the list written in full
.equ PARSE, 0x28de42c5              @ (manager, data, length, flag) -> negative on an error: the section into the manager
.equ RECORD_INIT, 0x28de14b5        @ (manager, record, name): a record's defaults; takes the manager's lock itself
.equ LOCK, 0x28e24c01
.equ UNLOCK, 0x28e24bb1
.equ MEMCPY, 0x28e24c79
.equ MEMSET, 0x28e24b79
.equ SELECT, 0x28de2f91             @ (manager, index): recalls a snapshot
.equ RENAME, 0x28de3889             @ (manager, index, name)
.equ COLOUR_SET, 0x28de2f55         @ (manager, index, colour): stores it and posts 0x44119
.equ CUR_GET, 0x28de3751            @ (manager) -> the current snapshot
.equ NAME_GET, 0x28de3865           @ (manager, k) -> record k's name
.equ COLOUR_GET, 0x28de2f81         @ (manager, k) -> record k's colour; neither limits k
.equ POST, 0x28d99821               @ (event, data): an event for the editor's notify listener; nothing while stock's count is up
.equ COUNT, 0x281caa8c              @ stock's count: POST drops its event while it is above 0
.equ EVENTS, 0x281caa28             @ the editor's event queue (POST's 0x28d99884),
.equ EVENT_DONE, 0x28d996bd         @ what POST gives each of its events (0x28d99880),
.equ EVENT_NEW, 0x28d93885          @ (queue, 0, 0, 0, done, event) -> a free event of the queue or 0; takes its lock, waits for none
.equ EVENT_SEND, 0x28d93919         @ (queue, event): queued for the listener
.equ EVENT_ID, 0x30                 @ in an event: which one it is
.equ HELD, 10                       @ in snaps_data: how many times the module holds D
.equ TAIL, 24                       @ the writer's last bytes: key 13 and its array of 20 bools
.equ NAME_LEN, 10
.equ REQ, 0                         @ in six_data: CMD_GET's handler runs
.equ DIALECT, 1                     @ the editor's last edit buffer read was CMD_GET
.equ NEST, 2                        @ six_parse's own call of the parser runs
.equ BUMPED, 3                      @ a notify's snapshot was raised by 3 for its writer

@ ---- the commands ----
.thumb_func
.global six_register
six_register:                       @ after the editor registers its commands at boot: CMD_GET as 0x16 with six_get, CMD_SET as 0x15
    push {r4, lr}
    sub sp, #16
    adr.w r0, six_get
    orr r0, r0, #1
    ldr r1, =NO_PARAMS
    movs r2, #0
    str r1, [sp, #4]
    str r0, [sp, #8]
    str r2, [sp, #12]
    movs r0, #CMD_GET
    add r1, sp, #4
    ldr r3, =USB_REGISTER
    blx r3
    ldr r0, =SET_FIRST
    movs r1, #0
    ldr r2, =SET_DEFERRED
    str r0, [sp, #4]
    str r1, [sp, #8]
    str r2, [sp, #12]
    movs r0, #CMD_SET
    add r1, sp, #4
    ldr r3, =USB_REGISTER
    blx r3
    bl sf_register
    add sp, #16
    pop {r4, pc}

six_get:                            @ (stream, request): stock's get edit buffer, its serializer call (six_serialize) told to write six
    push {r4, lr}
    adr.w r4, six_data
    movs r3, #1
    strb r3, [r4, #REQ]
    ldr r3, =GET_STOCK
    blx r3
    movs r3, #0
    strb r3, [r4, #REQ]
    pop {r4, pc}

.thumb_func
.global six_serialize
six_serialize:                      @ in place of get edit buffer's call of the serializer (stream, toc), under the handler's D: the
    push {r4, r5, r6, lr}           @ dialect from this read on, and SIX for the serializer's hooks (snaps_saving, six_write)
    adr.w r4, six_data
    ldr r5, =SNAPS_DATA
    ldrb r6, [r4, #REQ]
    strb r6, [r4, #DIALECT]
    cbz r6, six_serialize_run
    push {r0, r1, r2, r3}
    movs r0, #0                     @ a preset without bank B: 4..6 as three unused snapshots, and still no bank B
    bl six_blank
    pop {r0, r1, r2, r3}
six_serialize_run:
    strb r6, [r5, #SIX]
    ldr r6, =SERIALIZE
    blx r6
    movs r2, #0
    strb r2, [r5, #SIX]
    pop {r4, r5, r6, pc}

six_blank:                          @ (r0: 1 the preset has a bank B from now): where it has none, the shadow gets three default
    push {r3-r9, lr}                @ records, in step with the live bank as a flip would bring them; under D
    mov r9, r0
    ldr r3, =SNAPS_DSP_LOCK
    blx r3
    mov r8, r0
    ldr r6, =SNAPS_DATA
    ldrb r0, [r6, #1]
    cbnz r0, six_blank_done
    ldr r4, =MANAGER
    ldr r7, =SNAPS_SHADOW
    mov r0, r7
    movs r1, #0
    movw r2, #3 * REC
    ldr r3, =MEMSET
    blx r3
    movs r5, #0
six_blank_record:
    mov.w r1, #REC
    mla r1, r1, r5, r7
    ldr r2, =SNAPS_NAMES
    add.w r2, r2, r5, lsl #4
    mov r0, r4
    ldr r3, =RECORD_INIT
    blx r3
    adds r5, #1
    cmp r5, #3
    bne six_blank_record
    add.w r0, r4, #4                @ the manager's lock after D, as a cross takes them
    ldr r3, =LOCK
    blx r3
    ldrh r5, [r6, #MARKED]          @ kept: the match is no bank's turn at being live. Under the lock, as a removal sets one
    mov r0, r7
    add.w r1, r4, #RECS
    ldr r3, =SNAPS_MATCH_BANK       @ (to, from; r4 the manager)
    blx r3
    strh r5, [r6, #MARKED]
    add.w r0, r4, #4
    ldr r3, =UNLOCK
    blx r3
    strb.w r9, [r6, #1]
six_blank_done:
    mov r0, r8
    ldr r3, =SNAPS_DSP_UNLOCK
    blx r3
    pop {r3-r9, pc}

@ ---- the write: six entries ----
.equ W_POS, 0                       @ six_window's context: the bytes the writer has written,
.equ W_LO, 4                        @ the ones that go on, from
.equ W_HI, 8                        @ and up to,
.equ W_INNER, 12                    @ and the stream they go on to
.thumb_func
.global six_write
six_write:                          @ in place of the serializer's call of the snapshot writer (manager, stream, 0)
    ldr r3, =SNAPS_DATA
    ldrb r3, [r3, #SIX]
    cbnz r3, six_write_six
    ldr r3, =WRITER
    bx r3
six_write_six:                      @ the head with six in its list and the current snapshot 0..5, bank A's three entries and bank
    push {r4-r11, lr}               @ B's, each the stock writer's own bytes for the bank's records, then the live manager's tail
    sub sp, #44                     @ sp: the windowed stream {context, write}, +8 the context, +24 the head's bytes
    mov r4, r0
    mov r5, r1
    ldr r6, =SNAPS_DATA
    mov r11, sp
    add r0, sp, #8
    str r0, [sp]
    adr.w r0, six_window
    orr r0, r0, #1
    str r0, [sp, #4]
    str r5, [sp, #8 + W_INNER]
    add.w r8, sp, #24
    movs r0, #0x86
    strb r0, [r8], #1
    movs r0, #6
    strb r0, [r8], #1
    ldrb.w r0, [r4, #CUR]
    ldrb r1, [r6]
    add.w r1, r1, r1, lsl #1
    add r0, r1
    bl six_enc
    movs r0, #7
    strb r0, [r8], #1
    ldrb.w r0, [r4, #SWITCHES]
    bl six_enc
    movs r0, #8
    strb r0, [r8], #1
    ldrb.w r0, [r4, #CONTROLLERS]
    bl six_enc
    movs r0, #9
    strb r0, [r8], #1
    movs r0, #0x14
    strb r0, [r8], #1
    movs r0, #10
    strb r0, [r8], #1
    movs r0, #0x96
    strb r0, [r8], #1
    add r1, sp, #24
    sub.w r2, r8, r1
    ldr r0, [r5]
    ldr r3, [r5, #4]
    blx r3
    ldr r7, =SNAPS_SHADOW
    sub.w r9, r7, #RECS             @ the shadow's records as a manager's: the writer reads the records from it, and fields past
    mov r10, r4                     @ them only for its head and its tail, which six_entries cuts off
    ldrb r0, [r6]
    cbz r0, six_write_banks
    mov r10, r9                     @ bank B live: bank A is the shadow
    mov r9, r4
six_write_banks:
    mov r0, r10
    bl six_entries
    mov r0, r9
    bl six_entries
    mov r0, r4
    movs r1, #0
    movs r2, #0
    bl six_run
    mov r2, r0
    sub.w r1, r0, #TAIL
    mov r0, r4
    bl six_run
    add sp, #44
    pop {r4-r11, pc}

six_enc:                            @ (value; r8 the bytes' end): the value as the writer encodes a byte; keeps r2 and r3
    cmp r0, #0x80
    itt hs
    movhs r1, #0xcc
    strbhs r1, [r8], #1
    strb r0, [r8], #1
    bx lr

six_entries:                        @ (a manager; r11 the windowed stream): its three entries, all the writer writes for it but
    push {r3, r4, r5, lr}           @ the head and the tail
    mov r4, r0
    movs r1, #0
    movs r2, #0
    bl six_run
    sub.w r2, r0, #TAIL
    ldrb.w r1, [r4, #CUR]           @ the head's length: 11 bytes, and one more for each of its three values above 0x7f
    lsrs r1, r1, #7
    ldrb.w r3, [r4, #SWITCHES]
    add.w r1, r1, r3, lsr #7
    ldrb.w r3, [r4, #CONTROLLERS]
    add.w r1, r1, r3, lsr #7
    adds r1, #11
    mov r0, r4
    bl six_run
    pop {r3, r4, r5, pc}

six_run:                            @ (a manager, lo, hi; r11 the windowed stream) -> the bytes the writer wrote, of which those
    push {r4, lr}                   @ at lo..hi went on
    ldr r4, [r11]
    movs r3, #0
    str r3, [r4, #W_POS]
    str r1, [r4, #W_LO]
    str r2, [r4, #W_HI]
    mov r1, r11
    movs r2, #0
    ldr r3, =WRITER
    blx r3
    ldr r0, [r4, #W_POS]
    pop {r4, pc}

six_window:                         @ the windowed stream's write (context, bytes, length)
    push {r4, r5, r6, lr}
    ldr r3, [r0, #W_POS]
    adds r4, r3, r2
    str r4, [r0, #W_POS]
    ldr r5, [r0, #W_LO]
    ldr r6, [r0, #W_HI]
    mov r12, r3
    cmp r12, r5
    it lo
    movlo r12, r5
    cmp r4, r6
    it hi
    movhi r4, r6
    cmp r12, r4
    bhs six_window_none
    sub.w r3, r12, r3
    add r1, r3
    sub.w r2, r4, r12
    ldr r3, [r0, #W_INNER]
    ldr r0, [r3]
    ldr r3, [r3, #4]
    blx r3
    pop {r4, r5, r6, pc}
six_window_none:
    movs r0, #0
    pop {r4, r5, r6, pc}

.ltorg

@ ---- the read back: entries 4..6 into bank B, the list cut to three ----
.equ F_SAVE, 0                      @ six_parse's frame: the four bytes its nested section's head stands on,
.equ F_WORD, 4                      @ snaps_data's first word, which the nested parse's snaps_loaded resets,
.equ F_FLAG, 8                      @ the parser's r3,
.equ F_B3, 12                       @ the list past its entry 3,
.equ F_B6, 16                       @ past entry 6, or its last before,
.equ F_END, 20                      @ and past all of them
.equ F_SIZE, 28
.thumb_func
.global six_parse
six_parse:                          @ before the parser (manager, data: the section from its key byte on, length, flag), after
    push {r4-r11, lr}               @ snaps_loaded
    sub sp, #F_SIZE
    adr.w r12, six_data
    ldrb.w r12, [r12, #NEST]
    cmp r12, #0
    bne six_parse_out
    mov r4, r0
    mov r5, r1
    str r3, [sp, #F_FLAG]
    adds r6, r1, r2                 @ the data's end
    adds r0, r5, #1                 @ the section's map, as the parser takes it: 0xde with its count's low byte, or a fixmap
    cmp r0, r6
    bhs six_parse_out
    ldrb r7, [r0], #1
    cmp r7, #0xde
    bne six_parse_fixmap
    adds r1, r0, #2
    cmp r1, r6
    bhi six_parse_out
    ldrb r7, [r0, #1]
    adds r0, #2
    b six_parse_keys
six_parse_fixmap:
    and r1, r7, #0xf0
    cmp r1, #0x80
    bne six_parse_out
    and r7, r7, #0x0f
six_parse_keys:
    movs r8, #0                     @ key 6's value, the current snapshot
    movs r9, #0                     @ key 10's, the list
six_parse_key:
    cbz r7, six_parse_walked
    cmp r0, r6
    bhs six_parse_broken
    ldrb r1, [r0], #1
    cmp r1, #0x80
    bhs six_parse_broken
    cmp r1, #6
    it eq
    moveq r8, r0
    cmp r1, #10
    it eq
    moveq r9, r0
    mov r1, r6
    bl six_skip
    cmp r0, #0
    beq six_parse_broken
    subs r7, #1
    b six_parse_key
six_parse_broken:                   @ a section that cannot be walked: a list of more than three entries is cut all the same, and
    cmp r9, #0                      @ the parser stops after three
    beq six_parse_out
    adds r1, r9, #2
    cmp r1, r6
    bhs six_parse_out
    ldrb r0, [r9]
    cmp r0, #0xdc
    beq six_parse_broken16
    subs r0, r0, #0x90
    cmp r0, #15                     @ past a fixarray's: not a list
    bhi six_parse_out
    b six_parse_broken_count
six_parse_broken16:
    ldrh r0, [r9, #1]
    rev16 r0, r0
six_parse_broken_count:
    cmp r0, #3
    bls six_parse_out
    b six_parse_cut
six_parse_walked:
    mov r10, r0                     @ the section's end
    cmp r9, #0
    beq six_parse_out
    ldrb r0, [r9]
    cmp r0, #0xdc
    beq six_parse_array16
    and r1, r0, #0xf0
    cmp r1, #0x90
    bne six_parse_out
    and r11, r0, #0x0f
    adds r0, r9, #1
    b six_parse_count
six_parse_array16:
    ldrb.w r11, [r9, #2]            @ as the parser: the count's low byte
    ldrb r1, [r9, #1]
    adds r0, r9, #3
    cbz r1, six_parse_count
    cmp r11, #3                     @ a count above 255, which the parser would take for its low byte: three, and what follows
    bls six_parse_out               @ them is no key of the section's, so the parser stops with its error
    b six_parse_cut
six_parse_count:
    cmp r11, #3
    blo six_parse_out
    beq six_parse_three
    movs r7, #0                     @ past each entry; the list was passed whole above, so each is there
six_parse_entry:
    cmp r7, #3
    it eq
    streq r0, [sp, #F_B3]
    cmp r7, #6
    it ls
    strls r0, [sp, #F_B6]
    cmp r7, r11
    beq six_parse_entries
    mov r1, r10
    bl six_skip
    cmp r0, #0
    beq six_parse_cut
    adds r7, #1
    b six_parse_entry
six_parse_entries:
    str r0, [sp, #F_END]
    ldr r7, [sp, #F_B3]             @ entries 4..6 as a section of their own, {10: [them]}, its head on the four bytes before
    subs r7, #4                     @ them, which are entry 3's and go back after
    cmp r7, r5
    blo six_parse_cut
    movs r0, #3
six_parse_save:
    ldrb r1, [r7, r0]
    strb.w r1, [sp, r0]
    subs r0, #1
    bpl six_parse_save
    movs r0, #10
    strb r0, [r7]
    strb r0, [r7, #2]
    movs r0, #0x81
    strb r0, [r7, #1]
    cmp r11, #6
    ite hi
    movhi r0, #3
    subls.w r0, r11, #3
    orr r0, r0, #0x90
    strb r0, [r7, #3]
    ldr r1, =SNAPS_DATA
    ldr r0, [r1]
    str r0, [sp, #F_WORD]
    adr.w r12, six_data
    movs r0, #1
    strb.w r0, [r12, #NEST]
    mov r0, r4
    mov r1, r7
    ldr r2, [sp, #F_B6]
    subs r2, r2, r7
    ldr r3, [sp, #F_FLAG]
    ldr r12, =PARSE
    blx r12
    adr.w r12, six_data
    movs r1, #0
    strb.w r1, [r12, #NEST]
    ldr r1, =SNAPS_DATA
    ldr r2, [sp, #F_WORD]
    str r2, [r1]
    movs r2, #3
six_parse_restore:
    ldrb.w r1, [sp, r2]
    strb r1, [r7, r2]
    subs r2, #1
    bpl six_parse_restore
    cmp r0, #0
    blt six_parse_close
    ldr r0, =SNAPS_SHADOW           @ the manager's records are snapshots 4..6 now: bank B, in the shadow while the parser fills
    add.w r1, r4, #RECS             @ the manager with bank A
    movw r2, #3 * REC
    ldr r3, =MEMCPY
    blx r3
    cmp r11, #6
    ite hi
    movhi r7, #3
    subls.w r7, r11, #3
six_parse_default:                  @ a list of four or five: the rest of bank B unused
    cmp r7, #3
    bhs six_parse_current
    ldr r0, =SNAPS_SHADOW
    mov.w r1, #REC
    mla r0, r1, r7, r0
    movs r1, #0
    mov.w r2, #REC
    ldr r3, =MEMSET
    blx r3
    ldr r1, =SNAPS_SHADOW
    mov.w r2, #REC
    mla r1, r2, r7, r1
    ldr r2, =SNAPS_NAMES
    add.w r2, r2, r7, lsl #4
    mov r0, r4
    ldr r3, =RECORD_INIT
    blx r3
    adds r7, #1
    b six_parse_default
six_parse_current:                  @ the current snapshot: 3..5 is bank B's 0..2 for the parser, and the data opens in bank B
    ldr r7, =SNAPS_DATA
    movs r0, #0
    cmp r8, #0
    beq six_parse_bank_a
    ldrb r0, [r8]
    cmp r0, #0xcc
    itt eq
    addeq r8, #1
    ldrbeq r0, [r8]
    subs r1, r0, #3
    cmp r1, #2
    bhi six_parse_bank_a
    strb r1, [r8]
    movs r0, #1
    strb r0, [r7, #OPEN]
    strb r0, [r7, #1]
    b six_parse_close
six_parse_bank_a:                   @ in bank A: there, and the preset has a bank B if one of 4..6 holds a sound, a name or a colour
    movs r0, #0
    strb r0, [r7, #OPEN]
    ldr r1, =SNAPS_SHADOW
    movs r2, #3
six_parse_used:
    ldrb.w r3, [r1, #VALID]
    orrs r0, r3
    ldrb.w r3, [r1, #RENAMED]
    orrs r0, r3
    ldrb.w r3, [r1, #COLOUR]
    orrs r0, r3
    add.w r1, r1, #REC
    subs r2, #1
    bne six_parse_used
    cmp r0, #0
    it ne
    movne r0, #1
    strb r0, [r7, #1]
six_parse_close:                    @ what follows the list moves up to its entry 3; the bytes left at the section's end are past
    ldr r0, [sp, #F_B3]             @ its map's last value, where the parser stops
    ldr r1, [sp, #F_END]
six_parse_move:
    cmp r1, r10
    bhs six_parse_cut
    ldrb r2, [r1], #1
    strb r2, [r0], #1
    b six_parse_move
six_parse_cut:                      @ the list's count: three
    ldrb r0, [r9]
    cmp r0, #0xdc
    itete eq
    moveq r0, #0
    movne r0, #0x93
    strbeq r0, [r9, #1]
    strbne r0, [r9]
    itt eq
    moveq r0, #3
    strbeq r0, [r9, #2]
six_parse_out:
    add sp, #F_SIZE
    pop {r4-r11, pc}
six_parse_three:                    @ a list of three in a file that has entries 4..6 under our key (sf_key_found): those into bank
    bl sf_staged                    @ B, through the parser as a section of their own. Not beside More Snapshots' key, whose bank B
    cmp r0, #0                      @ snaps_loaded has put in the shadow
    beq six_parse_out
    mov r7, r0
    mov r6, r1
    mov r8, r2
    ldr r1, =SNAPS_DATA
    ldrb r0, [r1, #1]
    cmp r0, #0
    bne six_parse_out
    ldr r0, [r1]
    str r0, [sp, #F_WORD]
    adr.w r12, six_data
    movs r0, #1
    strb.w r0, [r12, #NEST]
    mov r0, r4
    mov r1, r7
    mov r2, r6
    ldr r3, [sp, #F_FLAG]
    ldr r12, =PARSE
    blx r12
    adr.w r12, six_data
    movs r1, #0
    strb.w r1, [r12, #NEST]
    ldr r1, =SNAPS_DATA
    ldr r2, [sp, #F_WORD]
    str r2, [r1]
    cmp r0, #0
    blt six_parse_out
    ldr r0, =SNAPS_SHADOW
    add.w r1, r4, #RECS
    movw r2, #3 * REC
    ldr r3, =MEMCPY
    blx r3
    ldr r7, =SNAPS_DATA
    str r10, [sp, #F_B3]            @ nothing moves and the list stays three (six_parse_close)
    str r10, [sp, #F_END]
    cmp r8, #0
    beq six_parse_bank_a
    movs r0, #1
    strb r0, [r7, #OPEN]
    strb r0, [r7, #1]
    b six_parse_out

.ltorg

six_skip:                           @ (p, end) -> r0 past the MessagePack value at p, 0 if it is not one or runs past end; keeps r1
    push {r4, lr}                   @ (src/m4/preset_keys.s's pk_skip, which is built after the features)
    movs r2, #1                     @ values still to pass
six_skip_next:
    cmp r2, #0
    beq six_skip_done
    cmp r0, r1
    bhs six_skip_fail
    ldrb r3, [r0], #1
    subs r2, #1
    cmp r3, #0x80                   @ positive fixint
    blo six_skip_next
    cmp r3, #0xe0                   @ negative fixint
    bhs six_skip_next
    cmp r3, #0x90
    bhs six_skip_fixarray
    and r3, r3, #0x0f               @ fixmap
    add.w r2, r2, r3, lsl #1
    b six_skip_next
six_skip_fixarray:
    cmp r3, #0xa0
    bhs six_skip_fixstr
    and r3, r3, #0x0f
    add r2, r3
    b six_skip_next
six_skip_fixstr:
    cmp r3, #0xc0
    bhs six_skip_tag
    and r3, r3, #0x1f
    b six_skip_data
six_skip_tag:                       @ 0xc0..0xdf: {bytes after the tag and any length, length bytes | kind << 4}
    sub.w r3, r3, #0xc0
    adr.w r12, six_skip_table
    add.w r12, r12, r3, lsl #1
    ldrb.w r4, [r12, #1]
    ldrb.w r12, [r12]
    and r3, r4, #0x0f
    lsrs r4, r4, #4
    cmp r4, #3
    beq six_skip_fail
    subs r3, #1                     @ the length, big-endian, of 0, 1, 2 or 4 bytes
    bmi six_skip_fixed
    push {r12}
    movs r12, #0
six_skip_len_byte:
    cmp r0, r1
    bhs six_skip_len_fail
    lsl.w r12, r12, #8
    push {r4}
    ldrb r4, [r0], #1
    orr r12, r12, r4
    pop {r4}
    subs r3, #1
    bpl six_skip_len_byte
    mov r3, r12
    pop {r12}
    add r0, r12                     @ the bytes after the length (ext's type)
    cmp r4, #0
    beq six_skip_data
    subs r12, r1, r0                @ a count: never more than the bytes left, each value taking one at least
    bcc six_skip_fail
    cmp r3, r12
    bhi six_skip_fail
    cmp r4, #2
    it eq
    lsleq r3, r3, #1
    add r2, r3
    b six_skip_next
six_skip_fixed:
    mov r3, r12
six_skip_data:                      @ r3 bytes of data
    subs r12, r1, r0
    bcc six_skip_fail
    cmp r3, r12
    bhi six_skip_fail
    add r0, r3
    b six_skip_next
six_skip_len_fail:
    pop {r12}
six_skip_fail:
    movs r0, #0
    pop {r4, pc}
six_skip_done:
    cmp r0, r1
    it hi
    movhi r0, #0
    pop {r4, pc}

@ ---- the dialect: the editor's commands and notifies that carry a snapshot ----
.thumb_func
.global six_recall
six_recall:                         @ in place of recall snapshot's (0x58) call of select (manager, index): 0..5 as MIDI CC 69's value
    adr.w r3, six_data
    ldrb r3, [r3, #DIALECT]
    cbz r3, six_recall_stock
    cmp r1, #5
    bhi six_recall_stock
    ldr r2, =SNAPS_DATA
    ldr r3, =SNAPS_VALUE
    bx r3
six_recall_stock:
    ldr r3, =SELECT
    bx r3

.thumb_func
.global six_post
six_post:                           @ in place of select's posts without data (event, 0): "the snapshot will change" (0x44113, the
    ldr r3, =COUNT                  @ editor's notify 42) and "it did not" (0x44118). A select under More Snapshots' D runs with
    ldr r3, [r3]                    @ stock's count up, which drops them with select's other posts; More Snapshots posts 0x2102
    cbz r3, six_post_stock          @ again afterwards. An editor that hears of that one alone takes what the select changed for
    cmp r3, #1                      @ changes of the preset, reads the preset anew and drops its copied snapshot (Paste Snapshot
    bne six_post_none               @ greyed after a footswitch's or CC 69's select). So these two go out all the same, as stock
    ldr r3, =SNAPS_DATA             @ posts them: under D, and with no data there is no wait for a block. Not when the count was up
    ldrb r2, [r3, #HELD]            @ before the module's select (a load's), nor without the module's D, nor for a serializer's flip
    cbz r2, six_post_none           @ (SAVING), which the editor is not told of
    ldrb r2, [r3, #SAVING]
    cbnz r2, six_post_none
    push {r4, lr}
    sub sp, #8
    mov r4, r0
    ldr r3, =EVENT_DONE             @ as POST past its check of the count (0x28d9982c): an event of the editor's queue,
    str r3, [sp]
    str r4, [sp, #4]
    ldr r0, =EVENTS
    movs r1, #0
    movs r2, #0
    movs r3, #0
    ldr r12, =EVENT_NEW
    blx r12
    add sp, #8
    cbz r0, six_post_full
    str r4, [r0, #EVENT_ID]         @ named,
    mov r1, r0
    ldr r0, =EVENTS
    ldr r3, =EVENT_SEND             @ and sent
    blx r3
    pop {r4, pc}
six_post_full:
    mvn r0, #0x12                   @ no event free: POST's own result
    pop {r4, pc}
six_post_none:
    movs r0, #0
    bx lr
six_post_stock:
    ldr r3, =POST
    bx r3

.thumb_func
.global six_rename
six_rename:                         @ in place of rename snapshot's (0x59) call of the rename (manager, index, name): 0..5, in the
    adr.w r3, six_data              @ record that holds it; 4..6 of a preset without bank B give it one
    ldrb r3, [r3, #DIALECT]
    cbz r3, six_rename_stock
    cmp r1, #5
    bhi six_rename_stock
    push {r4, r5, r6, lr}
    mov r4, r1
    mov r5, r2
    cmp r4, #3
    blo six_rename_length
    movs r0, #1
    bl six_blank
six_rename_length:
    movs r2, #0
six_rename_byte:
    ldrb r3, [r5, r2]
    cbz r3, six_rename_run
    adds r2, #1
    cmp r2, #NAME_LEN
    blo six_rename_byte
six_rename_run:
    mov r0, r4
    mov r1, r5
    ldr r3, =SNAPS_USB_RENAME
    blx r3
    bl six_labels
    pop {r4, r5, r6, pc}
six_rename_stock:
    ldr r3, =RENAME
    bx r3

six_labels:                         @ the labels and rings again, at the next tick: with Hold they may show the bank not live
    ldr r3, =SNAPS_DATA
    movs r2, #1
    strb r2, [r3, #LEDS]
    strb r2, [r3, #RELAYOUT]
    bx lr

.thumb_func
.global six_colour
@ Known limit: the lock is off again before stock's setter runs (it posts to the editor), so a bank change from a footswitch in
@ between sends the colour to the same number of the other bank.
six_colour:                         @ in place of set snapshot colour's (0x62) call of the setter (manager, index, colour): 0..5
    adr.w r3, six_data
    ldrb r3, [r3, #DIALECT]
    cbz r3, six_colour_stock
    cmp r1, #5
    bhi six_colour_stock
    push {r4, r5, r6, lr}
    mov r4, r1
    mov r5, r2
    cmp r4, #3
    blo six_colour_bank
    movs r0, #1
    bl six_blank
six_colour_bank:
    ldr r3, =SNAPS_DSP_LOCK         @ under D no cross swaps the banks while this decides and writes
    blx r3
    mov r6, r0
    movs r2, #0
    cmp r4, #3
    itt hs
    subhs r4, #3
    movhs r2, #1
    ldr r3, =SNAPS_DATA
    ldrb r3, [r3]
    cmp r2, r3
    bne six_colour_shadow
    mov r0, r6                      @ the live bank: stock's, without D (it posts to the editor)
    ldr r3, =SNAPS_DSP_UNLOCK
    blx r3
    ldr r0, =MANAGER
    mov r1, r4
    mov r2, r5
    pop {r4, r5, r6, lr}
six_colour_stock:
    ldr r3, =COLOUR_SET
    bx r3
six_colour_shadow:
    ldr r0, =SNAPS_SHADOW
    mov.w r1, #REC
    mla r0, r4, r1, r0
    strb.w r5, [r0, #COLOUR]
    mov r0, r6
    ldr r3, =SNAPS_DSP_UNLOCK
    blx r3
    bl six_labels
    pop {r4, r5, r6, pc}

six_bank:                           @ -> r0 3 in the dialect with bank B live, else 0: what the manager's 0..2 lack of the editor's
    adr.w r0, six_data              @ 0..5. Bank B is live during a cross's select from bank A, before byte 0 flips, and through a
    ldrb r0, [r0, #DIALECT]         @ serializer's flip to bank A; keeps r1-r3
    cbz r0, six_bank_done
    push {r1, r2}
    ldr r2, =SNAPS_DATA
    ldrb r0, [r2]
    ldrb r1, [r2, #CROSSING]
    eors r0, r1
    ldrb r1, [r2, #SAVING]
    orrs r0, r1
    it ne
    movne r0, #3
    pop {r1, r2}
six_bank_done:
    bx lr

.thumb_func
.global six_notify_cur
six_notify_cur:                     @ in place of the notify writer's read of the current snapshot (manager), its key 0x5c
    push {r4, lr}
    ldr r3, =CUR_GET
    blx r3
    mov r4, r0
    bl six_bank
    add r0, r4
    pop {r4, pc}

.thumb_func
.global six_notify_index
six_notify_index:                   @ before the notify writers of a rename, a cleared name and a colour (stream, event, data): the
    cbz r2, six_notify_index_done   @ snapshot they tell of, the data's first byte, is its bank's 0..2, the bank the second (six_told)
    adr.w r0, six_data
    ldrb r1, [r0, #DIALECT]
    cbz r1, six_notify_index_done
    ldrb r1, [r2, #1]
    cbz r1, six_notify_index_done
    ldrb r1, [r2]
    cmp r1, #2
    bhi six_notify_index_done
    adds r1, #3
    strb r1, [r2]
    movs r1, #1
    strb r1, [r0, #BUMPED]
six_notify_index_done:
    bx lr

.thumb_func
.global six_told
six_told:                           @ in place of the post (event, data) of the rename, the cleared name and the colour, whose data is the
    push {r4, r5, r6, lr}           @ index alone: with the bank it is in after it, as another may be live when the notify is written.
    mov r4, r0                      @ The manager has the other bank already while a cross's select runs
    ldrb r5, [r1]
    ldr r2, =SNAPS_DATA
    ldrb r6, [r2]
    ldrb r3, [r2, #CROSSING]
    eors r6, r3
    movs r0, #0
    movs r1, #0
    movs r2, #0
    movs r3, #0
    push {r0-r3}                    @ the post copies 0x40 bytes
    push {r0-r3}
    push {r0-r3}
    push {r0-r3}
    strb.w r5, [sp]
    strb.w r6, [sp, #1]
    mov r0, r4
    mov r1, sp
    ldr r3, =POST
    blx r3
    add sp, #0x40
    pop {r4, r5, r6, pc}

.thumb_func
.global six_notify_name
six_notify_name:                    @ in place of those writers' reads of the name and the colour (manager, the index they wrote, in the
    ldr.w r12, =NAME_GET            @ dialect 0..5): from the bank's records, wherever they are. Without D, which the listener must not
    b six_notify_record             @ wait for: a cross waits for it under D when the events run out
.thumb_func
.global six_notify_colour
six_notify_colour:
    ldr.w r12, =COLOUR_GET
six_notify_record:
    movs r3, #0
    cmp r1, #3
    itt hs
    subhs r1, #3
    movhs r3, #1                    @ its bank
    bhs six_notify_bank
    adr.w r2, six_data
    ldrb r2, [r2, #DIALECT]
    cbz r2, six_notify_get          @ a stock HX Edit: the manager's 0..2, as stock
six_notify_bank:
    push {r4}
    ldr r2, =SNAPS_DATA
    ldrb r4, [r2]
    eors r3, r4
    ldrb r4, [r2, #CROSSING]
    eors r3, r4
    pop {r4}
    cbz r3, six_notify_get
    ldr r0, =SNAPS_SHADOW - RECS    @ the bank that waits
six_notify_get:
    bx r12

.thumb_func
.global six_notify_indexed
six_notify_indexed:                 @ after them: the data as it was
    adr.w r0, six_data
    ldrb r1, [r0, #BUMPED]
    cbz r1, six_notify_indexed_done
    movs r1, #0
    strb r1, [r0, #BUMPED]
    cbz r2, six_notify_indexed_done
    ldrb r1, [r2]
    subs r1, #3
    strb r1, [r2]
six_notify_indexed_done:
    bx lr

.ltorg
six_skip_table:                     @ by tag 0xc0..0xdf: bytes after (the length and) the tag, then length bytes | kind << 4; kind 0
    .byte 0, 0x00, 0, 0x30          @ data, 1 an array's count, 2 a map's, 3 not MessagePack. nil, (never used)
    .byte 0, 0x00, 0, 0x00          @ false, true
    .byte 0, 0x01, 0, 0x02, 0, 0x04 @ bin8, bin16, bin32
    .byte 1, 0x01, 1, 0x02, 1, 0x04 @ ext8, ext16, ext32: a type byte after the length
    .byte 4, 0x00, 8, 0x00          @ float32, float64
    .byte 1, 0x00, 2, 0x00, 4, 0x00, 8, 0x00   @ uint8..uint64
    .byte 1, 0x00, 2, 0x00, 4, 0x00, 8, 0x00   @ int8..int64
    .byte 2, 0x00, 3, 0x00, 5, 0x00, 9, 0x00, 17, 0x00   @ fixext1..fixext16, their type byte included
    .byte 0, 0x01, 0, 0x02, 0, 0x04 @ str8, str16, str32
    .byte 0, 0x12, 0, 0x14          @ array16, array32
    .byte 0, 0x22, 0, 0x24          @ map16, map32
.balign 4
six_data:                           @ REQ, DIALECT, NEST, BUMPED
    .byte 0, 0, 0, 0
    .ascii "hxedit-six 2"           @ what tools/hxedit_snaps.py knows an image with this module by, and the dialect's number

@ ---- preset files: six through the librarian ----
@ The patched HX Edit reads a preset file with CMD_FILE_GET and writes one with CMD_FILE_PUT or CMD_FILE_PUT_NAMED where stock uses
@ the librarian's 4, 5 and 8. A file read so lists six snapshots: its entries 4..6 are written by the stock writer from bank B's
@ records in More Snapshots' key, or come from FILE_KEY, or are three unused ones. A file written so with a list of six is stored
@ with a list of three, the only one the stock parser has room for, and its entries 4..6 under FILE_KEY as they came; a load reads
@ them into bank B (six_parse_three). The unit's own save writes bank B as More Snapshots' key again and not FILE_KEY. The
@ librarian's own numbers pass their files as they are.
@ A write with a name: stock names the preset in the preset list as soon as the place is open, before the file's first byte. For
@ CMD_FILE_PUT_NAMED the name waits (sf_name) until sf_write has the whole file and takes it; a file refused leaves the list as it is.
@ The current snapshot of a file read: a save on the unit in bank B flips to bank A for its serializer (snaps_saving), so that
@ file's blocks hold bank A's snapshot of the same number, and it goes out with that one 0..2 as its current snapshot. HX Edit
@ takes the current snapshot's values from the blocks; named 3..5, the file would give it bank A's values for a snapshot of bank
@ B. A file HX Edit wrote with its current snapshot in 3..5 (FILE_KEY's mark) has bank B's values in its blocks and keeps 3..5.
.equ LIB, 0x28458018                @ the librarian's transfer: its state,
.equ LIB_STORE, 4                   @ the storage it writes to,
.equ LIB_TOTAL, 0x60                @ the file's length as the host gave it,
.equ LIB_DONE, 0x64                 @ and the bytes passed so far
.equ STORE_MAX, 0x10                @ in the storage: a file's most bytes
.equ H_POS, 0x44                    @ in a file handle: where its next read starts
.equ LIB_GET, 0x28e1af25            @ (stream, request): read preset, the librarian's 4,
.equ LIB_GET_CHECK, 0x28e17399      @ and its first
.equ LIB_PUT, 0x28e1a8d9            @ (stream, request): write preset, the deferred step of the librarian's 5,
.equ LIB_PUT_CHECK, 0x28e17579
.equ LIB_PUT_NAMED, 0x28e19d79      @ and of its 8
.equ LIB_PUT_NAMED_CHECK, 0x28e177bd
.equ FILE_LENGTH, 0x28daa3ed        @ (handle) -> the open file's length
.equ FILE_READ, 0x28daa269          @ (handle, to, n) -> the bytes read, negative on an error
.equ FILE_WRITE, 0x28daa369         @ (handle, from, n) -> negative on an error
.equ NAME_SET, 0x28df0205           @ (setlist, place, name): the preset's name in the preset list, 16 bytes of it, and its event
.equ REFUSED, -0x2e                 @ the librarian's answer to a file longer than the storage takes
.equ BANK_KEY, 0x64                 @ More Snapshots' key in a file: "HX6B", 1, 1 for a save in bank B, two spare, bank B's records
.equ BANK_LEN, 8 + 3 * REC
.equ PAD, 3                         @ a file stands at sf_data + S_BUF + PAD, its offsets on words
.equ TOC, 13                        @ in a file: twelve offsets, little-endian, after "l6-helix" and a str16's head,
.equ TOC_SNAPS, 9                   @ the ones of the snapshot section's key byte,
.equ TOC_TAIL, 10                   @ of what follows the section, stock's key 12 when there,
.equ TOC_END, 11                    @ and of the features' keys after that, which run to the file's end (the loader's section 10)
.equ MAP, 61                        @ the file's map, a fixmap
.equ S_MODE, 0                      @ in sf_data: one of our three commands runs
.equ S_SERVE, 1                     @ the sender's reads come from the buffer
.equ S_NAMED, 2                     @ a name waits for its file
.equ S_POS, 4                       @ the bytes of it served,
.equ S_LEN, 8                       @ of all it holds
.equ S_FILL, 12                     @ the bytes of a file being written that are in the buffer
.equ S_STAGED, 16                   @ the length of FILE_KEY's data in the stage, 0 for none
.equ S_OUT, 20                      @ the bytes the stock writer has written to sf_capture
.equ S_END, 24                      @ of the file walked: its end,
.equ S_CUR, 28                      @ the current snapshot's byte, the value of the section's key 6, or 0,
.equ S_LIST, 32                     @ the list's head,
.equ S_E3, 36                       @ the list past its entry 3, or 0,
.equ S_EK, 40                       @ and past its last,
.equ S_COUNT, 44                    @ and its count
.equ S_K64, 48                      @ the data of BANK_KEY, or 0,
.equ S_K66, 52                      @ and of FILE_KEY,
.equ S_K66_LEN, 56                  @ with its length
.equ S_BUF, 64
.equ BUF_SIZE, 0x5000               @ the longest section the loader takes, and so more than a file's bytes
.equ FILE_MAX, BUF_SIZE - 4
.equ S_FM, S_BUF + BUF_SIZE         @ a manager of our own, for the stock writer
.equ FM_SIZE, 0x748
.equ S_OUT_AT, S_FM + FM_SIZE       @ entries 4..6 on their way
.equ OUT_SIZE, 0xc00                @ three entries of the longest form and the writer's head and tail
.equ S_STAGE, S_OUT_AT + OUT_SIZE   @ FILE_KEY's data from the file's read to the parser's call
.equ STAGE_SIZE, OUT_SIZE + 12      @ every key sf_three writes: its head and OUT_SIZE of entries
.equ S_NAME, S_STAGE + STAGE_SIZE   @ the name that waits: its setlist, its place and the name,
.equ NAME_SIZE, 32                  @ a fixstr's 31 bytes at most and a zero

.equ STREAM_CMD, 0x18               @ in a handler's stream: the command it runs for
.equ LIB_CMD_GET, 4                 @ stock's numbers of read preset, write preset and write preset with a name
.equ LIB_CMD_PUT, 5
.equ LIB_CMD_PUT_NAMED, 8

six_register3:                      @ (command, first, then, deferred) into the command table
    push {r1, r2, r3, lr}
    mov r1, sp
    ldr r3, =USB_REGISTER
    blx r3
    pop {r1, r2, r3, pc}

sf_register:                        @ the librarian's read and its two writes under our numbers, through sf_get and sf_put
    push {r4, lr}
    movs r0, #CMD_FILE_GET
    ldr r1, =LIB_GET_CHECK
    adr.w r2, sf_get
    orr r2, r2, #1
    movs r3, #0
    bl six_register3
    movs r0, #CMD_FILE_PUT
    ldr r1, =LIB_PUT_CHECK
    movs r2, #0
    adr.w r3, sf_put
    orr r3, r3, #1
    bl six_register3
    movs r0, #CMD_FILE_PUT_NAMED
    ldr r1, =LIB_PUT_NAMED_CHECK
    movs r2, #0
    adr.w r3, sf_put_named
    orr r3, r3, #1
    bl six_register3
    pop {r4, pc}

sf_get:                             @ (stream, request): stock's read preset, its hooks (sf_length, sf_read) told to give six
    push {r4, r5, r6, lr}
    ldr r12, =LIB_GET
    movs r3, #LIB_CMD_GET
    b sf_run
sf_put:                             @ (stream, request): stock's write preset, its hook (sf_write) told to store three
    push {r4, r5, r6, lr}
    ldr r12, =LIB_PUT
    movs r3, #LIB_CMD_PUT
    b sf_run
sf_put_named:
    push {r4, r5, r6, lr}
    ldr r12, =LIB_PUT_NAMED
    movs r3, #LIB_CMD_PUT_NAMED
sf_run:                             @ r3 stock's number of the command: the handler runs with it in the stream, as the word that
    adr.w r4, sf_data               @ a write is done goes out as the librarian's note only for a command below 0x14 (0x28e15e6c),
    mov r5, r0                      @ and HX Edit's librarian waits for that one
    ldr r6, [r5, #STREAM_CMD]
    str r3, [r5, #STREAM_CMD]
    mov.w lr, #1
    strb.w lr, [r4, #S_MODE]
    ldr.w lr, =LIB                  @ no name waits from a transfer that broke off: not at a transfer's first request, nor in a
    ldrb.w lr, [lr]                 @ command without one. Stock's state has no end for a write that broke off, so the next write's
    cmp r3, #LIB_CMD_PUT_NAMED      @ first request goes on with it, in its place
    it ne
    movne.w lr, #0
    cmp.w lr, #0
    bne sf_run_handler
    strb.w lr, [r4, #S_NAMED]
sf_run_handler:
    blx r12
    str r6, [r5, #STREAM_CMD]
    movs r3, #0
    strb r3, [r4, #S_MODE]
    strb r3, [r4, #S_SERVE]
    pop {r4, r5, r6, pc}

.thumb_func
.global sf_length
sf_length:                          @ in place of read preset's call for the opened file's length (handle): for CMD_FILE_GET the
    push {r3-r9, lr}                @ file is read whole, given six snapshots and served from the buffer (sf_read), and its
    mov r5, r0                      @ length is the new one
    ldr r3, =FILE_LENGTH
    blx r3
    mov r6, r0
    adr.w r4, sf_data
    ldrb r0, [r4, #S_MODE]
    cbz r0, sf_length_done
    cbz r6, sf_length_done
    movw r0, #FILE_MAX
    cmp r6, r0
    bhi sf_length_done
    ldr.w r8, [r5, #H_POS]
    bl sf_file
    mov r7, r0
    mov.w r9, #0
sf_length_read:
    cmp r9, r6
    bhs sf_length_have
    mov r0, r5
    add.w r1, r7, r9
    sub.w r2, r6, r9
    ldr r3, =FILE_READ
    blx r3
    cmp r0, #0
    ble sf_length_back
    add r9, r0
    b sf_length_read
sf_length_have:
    mov r0, r7
    mov r1, r6
    bl sf_six
    cbz r0, sf_length_back
    mov r6, r0
    str r6, [r4, #S_LEN]
    movs r0, #0
    str r0, [r4, #S_POS]
    movs r0, #1
    strb r0, [r4, #S_SERVE]
sf_length_back:                     @ a file left as it is goes out from the handle, read again from where it stood
    str.w r8, [r5, #H_POS]
sf_length_done:
    mov r0, r6
    pop {r3-r9, pc}

.thumb_func
.global sf_read
sf_read:                            @ in place of the sender's read of a file's next bytes (handle, to, n) -> the bytes read: from
    push {r4, r5, r6, lr}           @ the buffer for a file sf_length made
    adr.w r4, sf_data
    ldrb r3, [r4, #S_SERVE]
    cbz r3, sf_read_stock
    ldr r5, [r4, #S_POS]
    ldr r3, [r4, #S_LEN]
    subs r3, r3, r5
    cmp r2, r3
    it hi
    movhi r2, r3
    mov r6, r2
    adds r3, r5, r2
    str r3, [r4, #S_POS]
    bl sf_file
    adds r3, r0, r5
    mov r0, r1
    mov r1, r3
    ldr r3, =MEMCPY
    blx r3
    mov r0, r6
    pop {r4, r5, r6, pc}
sf_read_stock:
    pop {r4, r5, r6, lr}
    ldr r3, =FILE_READ
    bx r3

.thumb_func
.global sf_write
sf_write:                           @ in place of write preset's two calls that write a request's bytes (handle, from, n): for our
    push {r3-r9, lr}                @ commands they gather in the buffer, and with the last the file is written, a list of three
    adr.w r4, sf_data
    ldrb r3, [r4, #S_MODE]
    cmp r3, #0
    beq sf_write_stock
    mov r5, r0
    mov r6, r1
    mov r7, r2
    ldr.w r8, =LIB
    ldr.w r0, [r8, #LIB_DONE]
    ldr.w r9, [r8, #LIB_TOTAL]
    cbnz r0, sf_write_more
    str r0, [r4, #S_FILL]           @ a file's first bytes
sf_write_more:
    movw r1, #FILE_MAX - 16         @ the key the file may gain
    cmp r9, r1
    bhi sf_write_refuse
    ldr r1, [r4, #S_FILL]           @ every byte so far came this way
    cmp r1, r0
    bne sf_write_refuse
    adds r0, r1, r7
    cmp r0, r9
    bhi sf_write_refuse
    str r0, [r4, #S_FILL]
    bl sf_file
    add r0, r1
    mov r1, r6
    mov r2, r7
    ldr r3, =MEMCPY
    blx r3
    ldr r0, [r4, #S_FILL]
    cmp r0, r9
    blo sf_write_ok
    bl sf_file
    mov r6, r0
    mov r1, r9
    bl sf_three
    cmp r0, #0
    blt sf_write_out
    mov r9, r0
    ldr.w r1, [r8, #LIB_STORE]
    ldr r1, [r1, #STORE_MAX]
    cmp r9, r1
    bhi sf_write_refuse
    ldrb r0, [r4, #S_NAMED]         @ the file is taken: its name into the preset list, before the first byte as stock sets it
    cbz r0, sf_write_piece
    movs r0, #0
    strb r0, [r4, #S_NAMED]
    bl sf_named
    mov r2, r0
    ldr r0, [r2]
    ldr r1, [r2, #4]
    adds r2, #8
    ldr r3, =NAME_SET
    blx r3
sf_write_piece:
    cmp.w r9, #0
    beq sf_write_ok
    mov r7, r9
    cmp.w r7, #0x200
    it hi
    movhi.w r7, #0x200
    mov r0, r5
    mov r1, r6
    mov r2, r7
    ldr r3, =FILE_WRITE
    blx r3
    cmp r0, #0
    blt sf_write_out
    add r6, r7
    sub.w r9, r9, r7
    b sf_write_piece
sf_write_ok:
    movs r0, #0
sf_write_out:
    pop {r3-r9, pc}
sf_write_refuse:                    @ stock has opened the preset's place, but voids the older of its two copies with FILE_WRITE's
    mvn r0, #-REFUSED - 1           @ first byte only: refused before that, the place keeps its preset (test_hxedit_snapshots_stock.py).
    b sf_write_out                  @ The name of a write with one still waits, and the next transfer drops it
sf_write_stock:
    pop {r3-r9, lr}
    ldr r3, =FILE_WRITE
    bx r3

.thumb_func
.global sf_name
sf_name:                            @ in place of write preset with a name's call that names the preset (setlist, place, name), with
    push {r4, lr}                   @ the place open and none of the file written: for our command the name waits for sf_write to
    adr.w r4, sf_data               @ take the file, as the request it came in may be gone by then, a copy of it
    ldrb r3, [r4, #S_MODE]
    cbz r3, sf_name_stock
    movs r3, #1
    strb r3, [r4, #S_NAMED]
    mov r3, r0
    bl sf_named
    str r3, [r0]
    str r1, [r0, #4]
    adds r0, #8
    movs r3, #0
    strb r3, [r0, #NAME_SIZE - 1]
    mov r1, r2
    movs r2, #NAME_SIZE - 1
    ldr r3, =MEMCPY
    blx r3
    pop {r4, pc}
sf_name_stock:
    pop {r4, lr}
    ldr r3, =NAME_SET
    bx r3

sf_walk:                            @ (file, length) -> 1 with the snapshot section's places in sf_data, 0 for a file not walked
    push {r4-r8, lr}
    adr.w r4, sf_data
    mov r5, r0
    adds r6, r0, r1
    str r6, [r4, #S_END]
    movs r0, #0
    str r0, [r4, #S_CUR]
    str r0, [r4, #S_LIST]
    str r0, [r4, #S_E3]
    cmp r1, #MAP + 2
    blo sf_walk_fail
    ldrb r0, [r5]                   @ "l6-helix" with its 0, a fixstr, and the offsets' str16
    cmp r0, #0xa9
    bne sf_walk_fail
    ldrb r0, [r5, #TOC - 3]
    cmp r0, #0xda
    bne sf_walk_fail
    ldrb r0, [r5, #TOC - 2]
    cmp r0, #0
    bne sf_walk_fail
    ldrb r0, [r5, #TOC - 1]
    cmp r0, #48
    bne sf_walk_fail
    ldr r0, [r5, #TOC + 4 * TOC_SNAPS]
    cmp r0, r1
    bhs sf_walk_fail
    adds r7, r5, r0                 @ the section: key 10 and a fixmap
    adds r0, r7, #2
    cmp r0, r6
    bhs sf_walk_fail
    ldrb r1, [r7]
    cmp r1, #10
    bne sf_walk_fail
    ldrb.w r8, [r7, #1]
    and r1, r8, #0xf0
    cmp r1, #0x80
    bne sf_walk_fail
    and r8, r8, #0x0f
sf_walk_key:
    cmp.w r8, #0
    beq sf_walk_list
    cmp r0, r6
    bhs sf_walk_fail
    ldrb r1, [r0], #1
    cmp r1, #6
    it eq
    streq r0, [r4, #S_CUR]
    cmp r1, #10
    it eq
    streq r0, [r4, #S_LIST]
    mov r1, r6
    bl six_skip
    cmp r0, #0
    beq sf_walk_fail
    sub.w r8, r8, #1
    b sf_walk_key
sf_walk_list:                       @ the list, a fixarray, and its entries
    ldr r7, [r4, #S_LIST]
    cmp r7, #0
    beq sf_walk_fail
    ldrb r0, [r7]
    and r1, r0, #0xf0
    cmp r1, #0x90
    bne sf_walk_fail
    and r8, r0, #0x0f
    str.w r8, [r4, #S_COUNT]
    adds r0, r7, #1
    movs r7, #0
sf_walk_entry:
    cmp r7, #3
    it eq
    streq r0, [r4, #S_E3]
    cmp r7, r8
    beq sf_walk_done
    mov r1, r6
    bl six_skip
    cmp r0, #0
    beq sf_walk_fail
    adds r7, #1
    b sf_walk_entry
sf_walk_done:
    str r0, [r4, #S_EK]
    movs r0, #1
    pop {r4-r8, pc}
sf_walk_fail:
    movs r0, #0
    pop {r4-r8, pc}

sf_keys:                            @ (r4 sf_data, r5 a file walked): the features' keys after its map, as preset_keys.s's pk_scan
    push {r6, r7, r8, lr}           @ reads them: the data of More Snapshots' bank B and of our entries, 0 for none
    movs r0, #0
    str r0, [r4, #S_K64]
    str r0, [r4, #S_K66]
    ldr r7, [r4, #S_END]
    ldr r0, [r5, #TOC + 4 * TOC_TAIL]
    subs r1, r7, r5
    cmp r0, r1
    bhs sf_keys_done
    add r0, r5
    ldrb r1, [r0]
    cmp r1, #12                     @ stock's key 12 first, when there
    bne sf_keys_key
    adds r0, #1
    mov r1, r7
    bl six_skip
    cmp r0, #0
    beq sf_keys_done
sf_keys_key:
    adds r1, r0, #4
    cmp r1, r7
    bhi sf_keys_done
    ldrb r6, [r0]
    cmp r6, #0x80
    bhs sf_keys_done
    ldrb r2, [r0, #1]
    cmp r2, #0xc4                   @ a bin8
    bne sf_keys_bin16
    ldrb r2, [r0, #2]
    subs r1, #1
    b sf_keys_data
sf_keys_bin16:
    cmp r2, #0xc5
    bne sf_keys_done
    ldrb r2, [r0, #2]
    ldrb r3, [r0, #3]
    orr.w r2, r3, r2, lsl #8
sf_keys_data:                       @ r6 the key, r1 its data, r2 the data's length
    adds r0, r1, r2
    cmp r0, r7
    bhi sf_keys_done
    cmp r6, #BANK_KEY
    bne sf_keys_ours
    movw r3, #BANK_LEN
    cmp r2, r3
    bne sf_keys_key
    movs r3, #'B'
    bl sf_magic
    it eq
    streq r1, [r4, #S_K64]
    b sf_keys_key
sf_keys_ours:
    cmp r6, #FILE_KEY
    bne sf_keys_key
    bl sf_ours
    itt eq
    streq r1, [r4, #S_K66]
    streq r2, [r4, #S_K66_LEN]
    b sf_keys_key
sf_keys_done:
    pop {r6, r7, r8, pc}

sf_ours:                            @ (r1 data, r2 length) -> eq for FILE_KEY's: "HX6E", 1, 1 for the current snapshot in bank B, two
    cmp r2, #12                     @ spare, then a snapshot section of entries 4..6 alone, {10: [three]}; keeps r0-r2
    blo sf_ours_not
    movw r3, #STAGE_SIZE
    cmp r2, r3
    bhi sf_ours_not
    ldrb.w r12, [r1, #8]
    cmp.w r12, #10
    bne sf_ours_not
    ldrb.w r12, [r1, #9]
    cmp.w r12, #0x81
    bne sf_ours_not
    ldrb.w r12, [r1, #10]
    cmp.w r12, #10
    bne sf_ours_not
    ldrb.w r12, [r1, #11]
    cmp.w r12, #0x93
    bne sf_ours_not
    movs r3, #'E'
sf_magic:                           @ (r1 data, r3 a letter) -> eq for "HX6" with the letter and version 1; keeps r0-r3
    ldrb.w r12, [r1]
    cmp.w r12, #'H'
    bne sf_ours_not
    ldrb.w r12, [r1, #1]
    cmp.w r12, #'X'
    bne sf_ours_not
    ldrb.w r12, [r1, #2]
    cmp.w r12, #'6'
    bne sf_ours_not
    ldrb.w r12, [r1, #3]
    cmp r12, r3
    bne sf_ours_not
    ldrb.w r12, [r1, #4]
    cmp.w r12, #1
    bx lr
sf_ours_not:
    movs.w r12, #1                  @ ne
    bx lr

sf_six:                             @ (file, length) -> the length with six snapshots listed, 0 for a file left as it is
    push {r4-r11, lr}
    sub sp, #12                     @ the stock writer's stream, {context, write}, and D's token
    mov r5, r0
    mov r6, r1
    bl sf_walk
    cmp r0, #0
    beq sf_six_none
    adr.w r4, sf_data
    ldr r0, [r4, #S_COUNT]
    cmp r0, #3
    bne sf_six_none
    bl sf_keys
    mov.w r9, #0                    @ 1: the file's current snapshot is bank B's, which only FILE_KEY's mark says
    ldr.w r10, [r4, #S_K64]
    cmp.w r10, #0
    bne sf_six_records
    ldr r7, [r4, #S_K66]
    cmp r7, #0
    beq sf_six_records
    ldrb r0, [r7, #5]               @ our key: its entries as they are
    cmp r0, #1
    it eq
    moveq.w r9, #1
    ldr.w r11, [r4, #S_K66_LEN]
    add r11, r7
    add.w r0, r7, #12
    mov.w r8, #3
sf_six_key_entry:
    mov r1, r11
    bl six_skip
    cmp r0, #0
    beq sf_six_none
    subs.w r8, r8, #1
    bne sf_six_key_entry
    add.w r1, r7, #12
    sub.w r8, r0, r1
    movw r0, #OUT_SIZE
    cmp r8, r0
    bhi sf_six_none
    bl sf_out
    mov r7, r0
    mov r2, r8
    ldr r3, =MEMCPY
    blx r3
    b sf_six_insert
sf_six_records:                     @ the stock writer's entries, from a manager of our own: bank B's records, r10, or three unused
    bl sf_fm
    mov r11, r0
    movs r1, #0
    movw r2, #FM_SIZE
    ldr r3, =MEMSET
    blx r3
    cmp.w r10, #0
    beq sf_six_blank
    add.w r0, r11, #RECS            @ its mark of a save in bank B (byte 5) is not read: that save wrote the blocks with bank A live
    add.w r1, r10, #8
    movw r2, #3 * REC
    ldr r3, =MEMCPY
    blx r3
    b sf_six_write
sf_six_blank:
    ldr r3, =SNAPS_DSP_LOCK         @ the record defaults take D after the manager's lock: D first, as a cross takes them
    blx r3
    str r0, [sp, #8]
    movs r7, #0
sf_six_blank_record:
    mov.w r1, #REC
    mla r1, r1, r7, r11
    adds r1, #RECS
    ldr r2, =SNAPS_NAMES
    add.w r2, r2, r7, lsl #4
    ldr r0, =MANAGER
    ldr r3, =RECORD_INIT
    blx r3
    adds r7, #1
    cmp r7, #3
    bne sf_six_blank_record
    ldr r0, [sp, #8]
    ldr r3, =SNAPS_DSP_UNLOCK
    blx r3
sf_six_write:
    movs r0, #0
    str r0, [r4, #S_OUT]
    str r4, [sp]
    adr.w r0, sf_capture
    orr r0, r0, #1
    str r0, [sp, #4]
    mov r0, r11
    mov r1, sp
    movs r2, #0                     @ as the serializer writes a file's
    ldr r3, =WRITER
    blx r3
    ldr.w r11, [r4, #S_OUT]         @ what it wrote: a fixmap with the list of three under key 10
    movw r0, #OUT_SIZE
    cmp r11, r0
    bhi sf_six_none
    bl sf_out
    add r11, r0
    cmp r0, r11
    bhs sf_six_none
    ldrb.w r8, [r0], #1
    and r1, r8, #0xf0
    cmp r1, #0x80
    bne sf_six_none
    and r8, r8, #0x0f
sf_six_head:
    cmp.w r8, #0
    beq sf_six_none
    cmp r0, r11
    bhs sf_six_none
    ldrb r1, [r0], #1
    cmp r1, #10
    beq sf_six_list
    mov r1, r11
    bl six_skip
    cmp r0, #0
    beq sf_six_none
    sub.w r8, r8, #1
    b sf_six_head
sf_six_list:
    cmp r0, r11
    bhs sf_six_none
    ldrb r1, [r0], #1
    cmp r1, #0x93
    bne sf_six_none
    mov r7, r0
    mov.w r8, #3
sf_six_entry:
    mov r1, r11
    bl six_skip
    cmp r0, #0
    beq sf_six_none
    subs.w r8, r8, #1
    bne sf_six_entry
    sub.w r8, r0, r7
sf_six_insert:                      @ r7 the three entries, r8 their length
    add.w r0, r6, r8
    movw r1, #FILE_MAX
    cmp r0, r1
    bhi sf_six_none
    ldr r0, [r4, #S_LIST]
    movs r1, #0x96
    strb r1, [r0]
    cmp.w r9, #0
    beq sf_six_move
    ldr r0, [r4, #S_CUR]
    cmp r0, #0
    beq sf_six_move
    ldrb r1, [r0]
    cmp r1, #2
    bhi sf_six_move
    adds r1, #3
    strb r1, [r0]
sf_six_move:                        @ what follows entry 3 up by their length
    ldr.w r10, [r4, #S_E3]
    ldr r1, [r4, #S_END]
    add.w r0, r1, r8
sf_six_up:
    cmp r1, r10
    bls sf_six_put
    ldrb r2, [r1, #-1]!
    strb r2, [r0, #-1]!
    b sf_six_up
sf_six_put:
    mov r0, r10
    mov r1, r7
    mov r2, r8
    ldr r3, =MEMCPY
    blx r3
    sub.w r0, r10, r5
    mov r1, r8
    bl sf_offsets
    add.w r0, r6, r8
    b sf_six_out
sf_six_none:
    movs r0, #0
sf_six_out:
    add sp, #12
    pop {r4-r11, pc}

sf_offsets:                         @ (an offset, a difference; r5 the file): the difference onto each of the file's offsets from
    push {r4, lr}                   @ that one on
    add.w r2, r5, #TOC
    movs r3, #12
sf_offsets_each:
    ldr r4, [r2]
    cmp r4, r0
    it hs
    addhs r4, r1
    str r4, [r2], #4
    subs r3, #1
    bne sf_offsets_each
    pop {r4, pc}

sf_capture:                         @ the stock writer's stream (sf_data, bytes, n): into sf_out, while it has room
    push {r4, r5, r6, lr}
    mov r4, r0
    ldr r5, [r4, #S_OUT]
    adds r6, r5, r2
    str r6, [r4, #S_OUT]            @ past OUT_SIZE: too long, and nothing after is kept
    movw r3, #OUT_SIZE
    cmp r6, r3
    bhi sf_capture_done
    bl sf_out
    add r0, r5
    ldr r3, =MEMCPY
    blx r3
sf_capture_done:
    movs r0, #0
    pop {r4, r5, r6, pc}

sf_three:                           @ (file, length) -> its length with a list of three, negative for a file that is refused: one
    push {r4-r11, lr}               @ that cannot be walked, or whose list is neither three at most nor six
    sub sp, #4
    mov r5, r0
    mov r6, r1
    bl sf_walk
    cmp r0, #0
    beq sf_three_refuse
    adr.w r4, sf_data
    ldr r0, [r4, #S_COUNT]
    cmp r0, #3
    bls sf_three_same
    cmp r0, #6
    bne sf_three_refuse
    ldr r7, [r4, #S_E3]
    ldr.w r10, [r4, #S_EK]
    sub.w r8, r10, r7
    movw r0, #OUT_SIZE
    cmp r8, r0
    bhi sf_three_refuse
    ldr r0, [r5, #TOC + 4 * TOC_END]    @ the features' keys: past the list, at the file's end at most
    cmp r0, r6
    bhi sf_three_refuse
    sub.w r1, r10, r5
    cmp r0, r1
    blo sf_three_refuse
    subs r0, r7, r5                 @ no offset into the entries that go
    sub.w r1, r10, r5
    add.w r2, r5, #TOC
    movs r3, #12
sf_three_offset:
    ldr r12, [r2], #4
    cmp r12, r0
    bls sf_three_offset_next
    cmp r12, r1
    blo sf_three_refuse
sf_three_offset_next:
    subs r3, #1
    bne sf_three_offset
    mov.w r9, #0                    @ 1: the current snapshot is one of 4..6
    ldr r0, [r4, #S_CUR]
    cbz r0, sf_three_use
    ldrb r1, [r0]
    cmp r1, #5
    bhi sf_three_refuse
    cmp r1, #3
    it hs
    movhs.w r9, #1
sf_three_use:                       @ r11 1: one of 4..6 holds a sound, a name or a colour
    mov r0, r7
    mov r1, r10
    mov.w r11, #0
    movs r2, #3
    str r2, [sp]
sf_three_used:
    bl sf_used
    cmp r0, #0
    beq sf_three_refuse
    ldr r2, [sp]
    subs r2, #1
    str r2, [sp]
    bne sf_three_used
    orrs.w r11, r11, r9             @ the key: for a bank B in use, or the current snapshot in it
    beq sf_three_cut
    ldrb.w r0, [r5, #MAP]           @ one key more in the file's map
    and r1, r0, #0xf0
    cmp r1, #0x80
    bne sf_three_refuse
    cmp r0, #0x8f
    beq sf_three_refuse
    adds r0, #1
    strb.w r0, [r5, #MAP]
    bl sf_out
    mov r1, r7
    mov r2, r8
    ldr r3, =MEMCPY
    blx r3
sf_three_cut:
    cmp.w r9, #0
    beq sf_three_list
    ldr r0, [r4, #S_CUR]
    ldrb r1, [r0]
    subs r1, #3
    strb r1, [r0]
sf_three_list:
    ldr r0, [r4, #S_LIST]
    movs r1, #0x93
    strb r1, [r0]
    sub.w r0, r10, r5
    rsb r1, r8, #0
    bl sf_offsets
    mov r0, r7                      @ what follows the list down to its entry 3
    mov r1, r10
    ldr r2, [r4, #S_END]
sf_three_down:
    cmp r1, r2
    bhs sf_three_key
    ldrb r3, [r1], #1
    strb r3, [r0], #1
    b sf_three_down
sf_three_key:                       @ r0 the file's end. The keys with a bank B that came with the file go, More Snapshots' and
    mov r10, r0                     @ ours: the list had their snapshots, and a file read and written back must not grow by a key
    ldrb.w r0, [r5, #MAP]
    and r1, r0, #0xf0
    cmp r1, #0x80
    bne sf_three_append
    ldr r6, [r5, #TOC + 4 * TOC_END]
    add r6, r5
sf_three_stale:                     @ r6 a key: a positive fixint with a bin8 or a bin16, as preset_keys.s's pk_scan reads them
    adds r0, r6, #4
    cmp r0, r10
    bhi sf_three_append
    ldrb r1, [r6]
    cmp r1, #0x80
    bhs sf_three_append
    ldrb r2, [r6, #1]
    cmp r2, #0xc4
    bne sf_three_stale16
    ldrb r2, [r6, #2]
    adds r2, #3
    b sf_three_stale_whole
sf_three_stale16:
    cmp r2, #0xc5
    bne sf_three_append
    ldrb r2, [r6, #2]
    ldrb r3, [r6, #3]
    orr.w r2, r3, r2, lsl #8
    adds r2, #4
sf_three_stale_whole:               @ r2 its length with its head
    adds r0, r6, r2
    cmp r0, r10
    bhi sf_three_append
    cmp r1, #BANK_KEY
    it ne
    cmpne r1, #FILE_KEY
    beq sf_three_stale_goes
    mov r6, r0
    b sf_three_stale
sf_three_stale_goes:                @ what follows it down, and a key fewer in the map
    ldrb.w r3, [r5, #MAP]
    tst r3, #0x0f
    beq sf_three_append
    subs r3, #1
    strb.w r3, [r5, #MAP]
    mov r1, r6
sf_three_stale_down:
    cmp r0, r10
    bhs sf_three_stale_gone
    ldrb r3, [r0], #1
    strb r3, [r1], #1
    b sf_three_stale_down
sf_three_stale_gone:
    mov r10, r1
    b sf_three_stale
sf_three_append:
    mov r0, r10
    cmp.w r11, #0
    beq sf_three_length
    movs r1, #FILE_KEY              @ the key, a bin16, at the file's end
    strb r1, [r0], #1
    movs r1, #0xc5
    strb r1, [r0], #1
    add.w r1, r8, #12
    lsrs r2, r1, #8
    strb r2, [r0], #1
    strb r1, [r0], #1
    mov r7, r0
    adr.w r1, sf_key_head
    movs r2, #12
    ldr r3, =MEMCPY
    blx r3
    strb.w r9, [r7, #5]
    adds r7, #12
    bl sf_out
    mov r1, r0
    mov r0, r7
    mov r2, r8
    ldr r3, =MEMCPY
    blx r3
    add.w r10, r7, r8               @ the offsets stay: the last is where the features' keys start, not the file's end
sf_three_length:
    sub.w r0, r10, r5
    b sf_three_out
sf_three_same:
    mov r0, r6
    b sf_three_out
sf_three_refuse:
    mvn r0, #-REFUSED - 1
sf_three_out:
    add sp, #4
    pop {r4-r11, pc}

sf_used:                            @ (an entry, the end) -> past it, 0 if it is none; r11 1 if it holds a sound (key 0), a name of
    push {r4, r5, r6, lr}           @ its own (key 14) or a colour (key 12), and for an entry that is no fixmap. Keeps r1
    mov r4, r0
    bl six_skip
    cmp r0, #0
    beq sf_used_out
    mov r6, r0
    ldrb r5, [r4], #1
    and r2, r5, #0xf0
    cmp r2, #0x80
    bne sf_used_yes
    and r5, r5, #0x0f
sf_used_key:
    cbz r5, sf_used_done
    ldrb r2, [r4], #1
    ldrb r3, [r4]
    cmp r2, #0
    it ne
    cmpne r2, #14
    bne sf_used_colour
    cmp r3, #0xc3
    beq sf_used_yes
    b sf_used_next
sf_used_colour:
    cmp r2, #12
    bne sf_used_next
    cmp r3, #0
    bne sf_used_yes
sf_used_next:
    mov r0, r4
    bl six_skip
    cmp r0, #0
    beq sf_used_yes
    mov r4, r0
    subs r5, #1
    b sf_used_key
sf_used_yes:
    mov.w r11, #1
sf_used_done:
    mov r0, r6
sf_used_out:
    pop {r4, r5, r6, pc}

.thumb_func
.global sf_key_write
sf_key_write:                       @ preset_keys.s's writer (stream) -> the keys written: none, the unit writes bank B as More
    movs r0, #0                     @ Snapshots' key
    bx lr

.thumb_func
.global sf_key_found
sf_key_found:                       @ preset_keys.s's finder (key, data, length): our key's data into the stage, for six_parse_three
    adr.w r3, sf_data
    cmp r0, #FILE_KEY
    beq sf_key_ours
    adds r0, #2                     @ START, before a file is read, and KEEP, a set edit buffer without our keys: none staged
    cmp r0, #1
    itt ls
    movls r0, #0
    strls r0, [r3, #S_STAGED]
    bx lr
sf_key_ours:
    push {r4, r5, r6, lr}
    mov r4, r3
    mov r5, r1
    mov r6, r2
    bl sf_ours
    bne sf_key_none
    bl sf_stage
    mov r1, r5
    mov r2, r6
    ldr r3, =MEMCPY
    blx r3
    str r6, [r4, #S_STAGED]
sf_key_none:
    pop {r4, r5, r6, pc}

sf_staged:                          @ -> r0 the staged section of entries 4..6, 0 for none; r1 its length, r2 1 if the current
    adr.w r3, sf_data               @ snapshot is bank B's. Once: the stage is free after
    ldr r1, [r3, #S_STAGED]
    movs r0, #0
    cbz r1, sf_staged_done
    str r0, [r3, #S_STAGED]
    mov r0, r3
    movw r12, #S_STAGE
    add r0, r12
    ldrb r2, [r0, #5]
    cmp r2, #1
    it ne
    movne r2, #0
    adds r0, #8
    subs r1, #8
sf_staged_done:
    bx lr

sf_file:                            @ -> r0 the file's place in the buffer; these five keep r1-r3
    adr.w r0, sf_data
    adds r0, #S_BUF + PAD
    bx lr
sf_fm:
    adr.w r0, sf_data
    movw r12, #S_FM
    add r0, r12
    bx lr
sf_out:
    adr.w r0, sf_data
    movw r12, #S_OUT_AT
    add r0, r12
    bx lr
sf_stage:
    adr.w r0, sf_data
    movw r12, #S_STAGE
    add r0, r12
    bx lr
sf_named:
    adr.w r0, sf_data
    movw r12, #S_NAME
    add r0, r12
    bx lr

.ltorg
.balign 4
sf_key_head:                        @ FILE_KEY's data up to its entries
    .ascii "HX6E"
    .byte 1, 0, 0, 0, 10, 0x81, 10, 0x93
sf_data:
    .space S_NAME + 8 + NAME_SIZE
