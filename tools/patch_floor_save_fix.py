#!/usr/bin/env python3
"""patch_floor_save_fix.py - Save Fix on the Helix Floor (floor_overlay feature save_fix), as the HX Stomp's
tools/features/save_fix.py: a preset saved on the unit or from HX Edit no longer comes back one byte short and unreadable. No
setting; it changes no sound and no screen. Both bases.

The Floor's stock save has the Stomp's fault: the snapshot capture 0x280dbd18(manager) copies the live value of each of the current
snapshot's controllers into the snapshot's record, a block parameter's through 0x2813aab8 (VALUE_CALL), a setting's through
0x28150828 (SETTING_CALL) and the conversion 0x28148568. Both reads have returns that write nothing (0x2813aab8 when it cannot
resolve the parameter or the model is not ready, 0x28150828 for an ID above 0x17d); the capture stores the result anyway, and the
value writer 0x280f8ce4 writes nothing for a type it does not know, so every byte after it moves by one. The two calls go to
src/m4/floor/floor_save_fix.s, which sets the result to nil and goes on into the read.

The module sits in the unused Entry 2 copy right under Long Press's window. Sites found 2026-12-23 (Ghidra; the Stomp's
0x28de3924 side by side). Checked 2026-12-23: tests/test_floor_save_fix.py (emulator, on the built images of both bases). On a unit
2026-12-27 (stock base): presets saved on the unit and from HX Edit loaded again whole, five times each."""
import hashlib
import os

import kit_patch_amp as kp
import l6ia
import m4asm
import patch_floor_long_press as long_press
import patch_floor_tap_color as tc
from patch_floor_mirror import offset

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'm4', 'floor', 'floor_save_fix.s')

# Device block: Helix Floor 3.80.0, Entry 0
CAPTURE = 0x280dbd18                            # (manager): the save's snapshot capture
VALUE_CALL, READ_VALUE = 0x280dbf92, 0x2813aab8     # (model, block, param, &out at sp + 0x20): a block parameter's live value
SETTING_CALL, READ_SETTING = 0x280dbf40, 0x28150828  # (id, &value at sp + 0x38): a setting's value, converted after it
SITES = (                                       # (call, the instructions before it, the read, the module's entry)
    (VALUE_CALL, bytes.fromhex('e96a 08ab 05f1 3002'), READ_VALUE, 'sf_value'),     # ldr r1, [r5, #0x2c]; add r3, sp, #0x20; add.w r2, r5, #0x30
    (SETTING_CALL, bytes.fromhex('0ea9 288e'), READ_SETTING, 'sf_setting'),         # add r1, sp, #0x38; ldrh r0, [r5, #0x30]
)
CODE_TOP = long_press.CODE_TOP - long_press.ROOM    # under Long Press's window
ROOM = 0x40                                     # the module's window below CODE_TOP
ROOM_MD5 = '4aeb3bd4cc4b0611a28efe99f72edd57'   # its stock bytes (Entry 2's, as the copy has them)


def patch(l6ia_bytes, log=print):
    """The image with the save's two reads going through the module (Entry 0, nothing else)."""
    e0 = bytearray(kp.get_entry_swapped(l6ia_bytes, 0))

    def rd(va, n):
        at = offset(e0, va, n)
        return bytes(e0[at:at + n])

    def put(va, new):
        at = offset(e0, va, len(new))
        e0[at:at + len(new)] = new
    for site, before, read, _ in SITES:
        if rd(site - len(before), len(before) + 4) != before + tc.bl(site, read):
            raise SystemExit(f"patch_floor_save_fix.py: {site:#x} is not the save's call of {read:#x}: "
                             f'{rd(site - len(before), len(before) + 4).hex()}')
    if hashlib.md5(rd(CODE_TOP - ROOM, ROOM)).hexdigest() != ROOM_MD5:
        raise SystemExit(f'patch_floor_save_fix.py: {CODE_TOP - ROOM:#x}..{CODE_TOP:#x} in the Entry 2 copy is in use')
    code, sym = m4asm.assemble_module(SRC)
    assert len(code) <= ROOM, len(code)
    va = (CODE_TOP - len(code)) & ~3
    put(va, code)
    for site, _, _, entry in SITES:
        put(site, tc.bl(site, va + sym[entry]))
    log(f'[+] Helix Floor: Save Fix, {len(code)} B of M4 code at {va:#x}')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
