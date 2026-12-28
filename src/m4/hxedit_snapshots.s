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
    ldrh r5, [r6, #MARKED]          @ kept: the match is no bank's turn at being live
    add.w r0, r4, #4                @ the manager's lock after D, as a cross takes them
    ldr r3, =LOCK
    blx r3
    mov r0, r7
    add.w r1, r4, #RECS
    ldr r3, =SNAPS_MATCH_BANK       @ (to, from; r4 the manager)
    blx r3
    add.w r0, r4, #4
    ldr r3, =UNLOCK
    blx r3
    strh r5, [r6, #MARKED]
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
six_parse_broken:                   @ a section that cannot be walked: a list the parser would take for more than three is cut all
    cmp r9, #0                      @ the same, and the parser stops at what follows its three
    beq six_parse_out
    adds r1, r9, #2
    cmp r1, r6
    bhs six_parse_out
    ldrb r0, [r9]
    cmp r0, #0xdc
    ite eq
    ldrbeq r0, [r9, #2]
    subne r0, r0, #0x90
    cmp r0, #3
    bls six_parse_out
    cmp r0, #15                     @ past a fixarray's: not a list
    bhi six_parse_out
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
    bls six_parse_out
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
    cbz r2, six_notify_index_done   @ snapshot they tell of, the data's first byte, is the manager's
    push {r4, lr}
    mov r4, r2
    bl six_bank
    cbz r0, six_notify_index_out
    ldrb r1, [r4]
    cmp r1, #2
    bhi six_notify_index_out
    adds r1, #3
    strb r1, [r4]
    adr.w r0, six_data
    movs r1, #1
    strb r1, [r0, #BUMPED]
six_notify_index_out:
    pop {r4, pc}
six_notify_index_done:
    bx lr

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
    .ascii "hxedit-six 1"           @ what tools/hxedit_snaps.py knows an image with this module by, and the dialect's number
