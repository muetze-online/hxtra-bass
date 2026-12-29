#!/usr/bin/env python3
"""patch_floor_nam_title.py - the NAM block's panel is titled "NAM" on the Helix Floor (floor_overlay feature nam_title), in the
Amp blocks' red and with their icon. The Unbound base only; the stock one has no NAM block and stays as it is.

The base's title patch (unbound/helix-floor/floor/ir_title.py) shows the capture's name by sending the NAM block through the
stock's IR code. That leaves the category's name, "Amp", and takes the IR's title style (pink, the IR icon), as the branch that
paints the title again after its first knob has that style built in. Here both of the patch's jumps go to our module first
(src/m4/floor/floor_nam_title.s): it writes "NAM" over the category's name, and paints the title again with the Amp style. All
other blocks, and the capture's name, go on in the base's code.

A Model changed from HX Edit with the block's second page open left the old capture's name in the title: the stock handler of a new
value draws only a knob on the page in view. HIDDEN, where it gives up, goes to the module too, which paints the title alone.

M4 only: one module in the hole of Entry 0's segment 0 (patch_floor_mirror.add_code), the two jumps' targets and a jump at HIDDEN.
Checked 2026-12-25: tests/test_floor_nam_title.py (emulator, on the built image) and on a unit (RAM start): the title while the
capture's knob turns, with an empty slot, and the IR block's and a distortion's as before. HIDDEN (2026-12-29): in the emulator only."""
import os
import struct

import floor_sharc
import kit_patch_amp as kp
import l6ia
import m4asm
from patch_floor_mirror import add_code, offset

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'm4', 'floor', 'floor_nam_title.s')

# Device block: Helix Floor 3.80.0 with the pinned Unbound base, Entry 0
JUMPS = (                                       # ldr.w pc, [pc] of the base, its bytes with the target, our entry
    (0x280ac164, 'dff800f0b5f10110', 'nt_title'),
    (0x28135078, 'dff800f0d7f10110', 'nt_knob'),
)
HIDDEN = 0x280afb1c                             # cmp r3,r9; bls.w <second model>; b.w <return 0>: a knob not on the page in view
LDR_PC = bytes.fromhex('dff800f0')              # ldr.w pc,[pc]: the word behind it
STOCK = (                                       # what the module relies on, by its first bytes
    (0x280abe2c, '2de9', "the title's painter"),
    (0x280ac15a, '307b112214a9', "the category's name to sp + 0x50"),
    (0x280ac178, '14a8', 'the title from there'),
    (0x280ad382, '35b0bde8f08f', "the end of the knobs' painter"),
    (0x280ad38e, '299b23b1', 'the knob at sp + 0xa4'),
    (HIDDEN, '4b457ff6f6aafff75ab9', 'the check for a knob out of view'),
    (0x280afb40, '01212046', "the handler's end after a knob"),
    (0x280aedda, '00242046', "the handler's return"),
    (0x280ad39c, '1da91320', "the title style's room at sp + 0x74, the IR's style"),
)


def patch(l6ia_bytes, log=print):
    """The image with the title in Entry 0; a base without NAM as it is."""
    if not floor_sharc.nam(floor_sharc.entry2(l6ia_bytes)):
        log('[=] Helix Floor: no NAM block on this base, no title for it')
        return l6ia_bytes
    e0 = bytes(kp.get_entry_swapped(l6ia_bytes, 0))
    for va, want, what in JUMPS + STOCK:
        at = offset(e0, va, len(want) // 2)
        got = e0[at:at + len(want) // 2].hex()
        if got != want:
            raise SystemExit(f'patch_floor_nam_title.py: {va:#x} ({what}) is not as in the pinned Unbound base: {got}')
    code, sym = m4asm.assemble_module(SRC)
    out, base = add_code(e0, bytes(code))
    e0 = bytearray(out)
    for va, _, name in JUMPS:
        struct.pack_into('<I', e0, offset(e0, va + 4, 4), base + sym[name] | 1)
    at = offset(e0, HIDDEN, 8)
    e0[at:at + 8] = LDR_PC + struct.pack('<I', base + sym['nt_hidden'] | 1)
    log(f'[+] Helix Floor: the NAM block is titled "NAM", {len(code)} B of M4 code at {base:#x}')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
