#!/usr/bin/env python3
"""patch_floor_edit_keep.py - Edit Keep on the Helix Floor (floor_overlay feature edit_keep), as the HX Stomp's
tools/features/edit_keep.py: the knobs HXtra adds to stock models (Distortion Mix's, the FX Loop gate's, the Noise Gate's Input
Sidechain, the GR Meter's) keep their values when HX Edit writes the whole preset. HX Edit does that when a drag makes another
block change places, from its own copy, which has only its own model list's knobs, and the unit then leaves the added ones at
their defaults. No setting. Both bases; it does nothing where no model has an added knob.

src/m4/floor/floor_edit_keep.s notes each block's first list of values before that write (editor command 0x15, parsed by
0x28104584) rebuilds the preset, and puts the missing ones into the record of the block whose values it holds. Before that it reads
the preset about to come in, with the stock parser, and gives each cell its note, in the cells' order, so two blocks of one model
with the same stock values keep their own, also one on each path (2027-01-02; the stock loads path 2 first). Only a preset with the
very effects of the present one, wherever they stand now, takes the notes. Another preset that HX Edit loads keeps the values it has, also where a block of it has the same model with the
same stock values. Unlike the Stomp's it notes 32 blocks (the Floor's two paths of two rows of eight, positions 1..8, 11..18,
21..28, 31..38), and a record grows to 27 values, not 48: past them, at +0x99, the record has its second model's values (an
Amp+Cab's cab).

The module goes behind segment 0 (patch_floor_mirror.add_code), which is SRAM and takes the notes with it (4 008 B of its size). A bl from the
app does not reach there, so the two functions it runs before, REBUILD (its one caller is command 0x15's parse) and APPLY, get an
8-byte jump at their entry; the module has the bytes it replaces. DI Blend jumps at APPLY too (tools/patch_floor_diblend.py
db_entry): where its jump is, the module goes on to that one's target, so the features are laid over in the order DI Blend, Edit Keep.
Sites found 2026-12-23 (Ghidra). Checked 2026-12-31: tests/test_floor_edit_keep.py (emulator, on the built images of both bases).
Run on a unit 2026-12-30 from RAM (stock base): blocks changed places on a path and across the two, and other presets; 2026-12-31 from RAM
(beside NAM): 30 factory presets written back whole."""
import os
import struct

import kit_patch_amp as kp
import l6ia
import m4asm
import patch_floor_tap_color as tc
from patch_floor_mirror import add_code, assemble_at, jump, offset

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'm4', 'floor', 'floor_edit_keep.s')

# Device block: Helix Floor 3.80.0, Entry 0
REBUILD_CALL, REBUILD = 0x28104598, 0x28106acc  # in 0x28104584 (editor command 0x15's parse): its call of the rebuild
APPLY = 0x28144f50                              # (model, &{kind, cell}, record)
JUMPS = (                                       # (function, its first 8 bytes, the module's entry)
    (REBUILD, bytes.fromhex('10b5 82b0 0446 0191'), 'ek_rebuild'),     # push {r4, lr}; sub sp, #8; mov r4, r0; str r1, [sp, #4]
    (APPLY, bytes.fromhex('2de9 f04f 2ded 028b'), 'ek_record'),        # push.w {r4-r11, lr}; vpush {d8}
)
STOCK = (                                       # what the module calls, by its first bytes
    (REBUILD_CALL, tc.bl(REBUILD_CALL, REBUILD), "command 0x15's call of the rebuild"),
    (0x28114a1c, bytes.fromhex('32f0 50bd'), "the block model's context: b.w 0x281474c0"),
    (0x28148ccc, bytes.fromhex('f0b5 0646 97b0'), "a block's info by its position: push {r4-r7, lr}; mov r6, r0; sub sp, #0x5c"),
    (0x2814a834, bytes.fromhex('2de9 f043 85b0'), "a block's parameter by its position and index: push.w {r4-r9, lr}; sub sp, #0x14"),
    (0x280fdaa4, bytes.fromhex('70b5 0378 da2b 0446'), "the sections of a preset's stream: push {r4-r6, lr}; ldrb r3, [r0]; ..."),
    (0x28101608, bytes.fromhex('2de9 f04f 1446 1268'), "a path's records from its section: push.w {r4-r11, lr}; mov r4, r2; ..."),
    (0x280fdeac, struct.pack('<I', 0x281dd46c), 'the buffer the stock parse puts those records into'),
    (0x28091eac, bytes.fromhex('014b 1878 7047 00bf'), 'one path a preset (Preset Spillover): ldr r3, =...; ldrb r0, [r3]; bx lr'),
    (0x28091e88, bytes.fromhex('014b 1878 7047 00bf'), 'which path that is: ldr r3, =...; ldrb r0, [r3]; bx lr'),
    (0x28155f34, bytes.fromhex('8307 30b5 48d0'), 'memset: lsls r3, r0, #30; push {r4, r5, lr}; beq'),
)


def patch(l6ia_bytes, log=print):
    """The image with the module behind segment 0 and the two jumps (Entry 0, nothing else)."""
    e0 = kp.get_entry_swapped(l6ia_bytes, 0)
    at = offset(e0, APPLY, 8)
    before = struct.unpack_from('<I', e0, at + 4)[0] if e0[at:at + 4] == jump(0)[:4] else None      # DI Blend's entry
    for va, want, what in STOCK + JUMPS:
        if va == APPLY and before:
            continue
        at = offset(e0, va, len(want))
        if e0[at:at + len(want)] != want:
            raise SystemExit(f'patch_floor_edit_keep.py: {va:#x} ({what}) is not stock: {e0[at:at + len(want)].hex()}')
    code, sym = assemble_at(SRC, 'NEXT', before) if before else m4asm.assemble_module(SRC)
    e0, va = add_code(bytes(e0), bytes(code))
    e0 = bytearray(e0)
    for fn, _, entry in JUMPS:
        at = offset(e0, fn, 8)
        e0[at:at + 8] = jump(va + sym[entry])
    log(f'[+] Helix Floor: Edit Keep, {len(code)} B (its notes among them) at {va:#x}'
        + (f'; then DI Blend at {before:#x}' if before else ''))
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
