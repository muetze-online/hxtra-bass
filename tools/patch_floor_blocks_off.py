#!/usr/bin/env python3
"""patch_floor_blocks_off.py - Blocks off on the Helix Floor (floor_overlay feature blocks_off), as the HX Stomp's
tools/features/blocks_off.py, for the Metronome (feature click, which it needs; both bases): it loads off and is left
alone by snapshots. No setting.

A preset saved with it on comes up with it off and its footswitch unlit, as a press that turned it off would leave them; it would
otherwise click from the moment the preset loads. The footswitch node keeps its light with its own block, as the stock press does,
so a footswitch that also turns other blocks on comes up with them out of step with it. Snapshot select leaves the block's on/off
as it is, whatever the block's Snapshot Bypass says, and the block's action menu has no Snapshot Bypass on Knob 5, as the Output
block's has none.

Each of the six stock calls goes to src/m4/floor/floor_blocks_off.s, which goes on into the function called. The Floor loads the
signal flow before the footswitches (0x280fdeb4), as the Stomp, so the node's block is there to ask. The module sits in the unused
Entry 2 copy right under Save Fix's window. Hold Sustain, the Stomp's other such block, is not on the Floor.
Two calls put a footswitch node in its list: a preset written over USB lists its footswitches as maps (0x280c1c54), one saved on the unit
as packed records (0x280c2194, its call 0x280c21fc). With the first alone a saved preset came up with the block off and the LED on.
Sites found 2026-12-23 (Ghidra), the second list call 2026-12-26. Checked 2026-12-26: tests/test_floor_blocks_off.py (emulator, on the
built image). On the unit 2026-12-26, without the second list call: the block loads off, unlit from USB; a trace showed the saved
preset's node at 0x280c21fc alone, with the same answers to the module's questions. With both calls, on the
unit the same day: a preset saved with the block on and its LED lit loads off and unlit (read back three times over 2 s)."""
import hashlib
import os

import kit_patch_amp as kp
import l6ia
import m4asm
import patch_floor_click as click
import patch_floor_save_fix as save_fix
import patch_floor_tap_color as tc
from patch_floor_mirror import offset

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'm4', 'floor', 'floor_blocks_off.s')

# Device block: Helix Floor 3.80.0, Entry 0
APPLY, LIST_ADD, SET_BYPASS, IS_OUTPUT = 0x28144f50, 0x28107ba8, 0x281483d0, 0x28148548
SITES = (                                       # (stock bl, the function it calls, the module's entry, what it is)
    (0x28146dec, APPLY, 'bo_apply', "a preset load's apply of a block record"),
    (0x280c1c54, LIST_ADD, 'bo_node', "a preset load's footswitch node put in its list"),
    (0x280c21fc, LIST_ADD, 'bo_node', "a stored preset's, from its packed record"),
    (0x280db338, SET_BYPASS, 'bo_select', "snapshot select's on/off of a block"),
    (0x280aced2, IS_OUTPUT, 'bo_hidden', "the Output test of the Snapshot Bypass item's paint"),
    (0x280ae842, IS_OUTPUT, 'bo_hidden', "the Output test of the Snapshot Bypass item's turn"),
)
STOCK = (                                       # what the module calls, by its first bytes, and the node's fields in the stock press
    (0x28114a1c, bytes.fromhex('32f0 50bd'), "the signal flow's model: b.w 0x281474c0"),
    (0x28148ccc, bytes.fromhex('f0b5 0646 97b0'), "a block's info: push {r4-r7, lr}; mov r6, r0; sub sp, #0x5c"),
    (0x2813a7ec, bytes.fromhex('f0b5 83b0 0446'), "a block's bypass: push {r4-r7, lr}; sub sp, #0xc; mov r4, r0"),
    (0x28147a14, bytes.fromhex('2de9 f041 1e46'), "a block's category: push.w {r4-r8, lr}; mov r6, r3"),
    (0x28155f34, bytes.fromhex('8307 30b5 48d0'), 'memset'),
    (0x280b6428, bytes.fromhex('1b03 e168 0122'), "the press: the node's block at +0xc"),
    (0x280b6432, bytes.fromhex('94f8 2010'), "the press: the node's light at +0x20"),
    (0x280b644c, bytes.fromhex('04f1 2100'), "the press: its colour at +0x21"),
)
CODE_TOP = save_fix.CODE_TOP - save_fix.ROOM    # under Save Fix's window
ROOM = 0x140                                    # the module's window below CODE_TOP
ROOM_MD5 = '8e55fcbd9394b4fb15187363b1f5a4f6'   # its stock bytes (Entry 2's, as the copy has them)


def patch(l6ia_bytes, log=print):
    """The image with the six calls going through the module (Entry 0, nothing else)."""
    e0 = bytearray(kp.get_entry_swapped(l6ia_bytes, 0))

    def rd(va, n):
        at = offset(e0, va, n)
        return bytes(e0[at:at + n])

    def put(va, new):
        at = offset(e0, va, len(new))
        e0[at:at + len(new)] = new
    if rd(click.LED[0], 4).hex() == click.LED[1]:
        raise SystemExit('patch_floor_blocks_off.py: no Metronome in this image: blocks_off needs the feature click')
    for va, want, what in STOCK + tuple((site, tc.bl(site, fn), what) for site, fn, _, what in SITES):
        if rd(va, len(want)) != want:
            raise SystemExit(f'patch_floor_blocks_off.py: {va:#x} ({what}) is not stock: {rd(va, len(want)).hex()}')
    if hashlib.md5(rd(CODE_TOP - ROOM, ROOM)).hexdigest() != ROOM_MD5:
        raise SystemExit(f'patch_floor_blocks_off.py: {CODE_TOP - ROOM:#x}..{CODE_TOP:#x} in the Entry 2 copy is in use')
    code, sym = m4asm.assemble_module(SRC)
    assert len(code) <= ROOM, len(code)
    va = (CODE_TOP - len(code)) & ~3
    put(va, code)
    for site, _, entry, _ in SITES:
        put(site, tc.bl(site, va + sym[entry]))
    log(f'[+] Helix Floor: the Metronome loads off and snapshots leave it alone, {len(code)} B of M4 code at {va:#x}')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
