#!/usr/bin/env python3
"""patch_floor_update_screen.py - the Helix Floor's update screen stays clear of our displays (floor_overlay feature update_screen,
in every build).

An update started from normal use (not from update mode, FS6 and FS12 held at power-on) clears the screen and writes its text, but
leaves the Home view the active one, and asks for a repaint with each text (0x2808a060(1, 0)). The stock's Home paint draws
only what is marked, so nothing of it comes back; the paints our features put before it (BPM Display, DSP Usage and the others on
PAINT_LIT) draw each time, over the cleared screen. Seen on a unit 2026-12-30: the tempo and the DSP meter stood there
through the whole update.

The stock has a flag for it, byte 0x282c577c: set at an update's start (0x281144e8, 0x281145dc) and at a shutdown's (0x28114870),
never cleared. Its own paint of the block panel (0x28090090) asks for it (0x28114aa0) and draws nothing then, so what our features
draw behind that paint (GR Meter, Breathing Line) is gone already. Here the Home paint does the same: with the flag set only the
stock paint runs (src/m4/floor/floor_update_screen.s).

M4 only, one module behind Entry 0's segment 0 (patch_floor_mirror.add_code) and the literal PAINT_LIT. After every feature on the
Home paint; without one there is nothing to do and the image stays as it is. Both bases.
Not covered: the other views (the model browser's costs, if an update starts with the browser open).
Checked in the emulator: tests/test_floor_update_screen.py. Not yet run on a unit."""
import os
import struct

import kit_patch_amp as kp
import l6ia
import m4asm
from patch_floor_dsp_meter import PAINT, PAINT_LIT
from patch_floor_iometer import OURS
from patch_floor_mirror import add_code, offset

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'm4', 'floor', 'floor_update_screen.s')

# Device block: Helix Floor 3.80.0, Entry 0
FLAG = 0x282c577c
STOCK = (                                       # what the module relies on, by its first bytes
    (0x280d6be8, '2de9f04f01f5c858', "the Home view's paint"),
    (0x28114aa0, '014b18787047', "the flag's reader: ldr r3, =FLAG; ldrb r0, [r3]; bx lr"),
    (0x28114aa8, struct.pack('<I', FLAG).hex(), "the flag's address"),
    (0x281145c4, struct.pack('<I', FLAG).hex(), "the flag's address where an update starts"),
    (0x281146f8, struct.pack('<I', FLAG).hex(), "the flag's address where the writing starts"),
)


def patch(l6ia_bytes, log=print):
    """The image with the check before our features' Home paints."""
    e0 = kp.get_entry_swapped(l6ia_bytes, 0)

    def rd(va, n):
        at = offset(e0, va, n)
        return bytes(e0[at:at + n])
    for va, want, what in STOCK:
        got = rd(va, len(want) // 2).hex()
        if got != want:
            raise SystemExit(f'patch_floor_update_screen.py: {va:#x} ({what}) is not stock: {got}')
    before, = struct.unpack('<I', rd(PAINT_LIT, 4))
    if before == PAINT:
        log('[i] patch_floor_update_screen.py: no feature on the Home paint, nothing to do')
        return l6ia_bytes
    if not (before & 1 and any(lo <= before < hi for lo, hi in OURS)):
        raise SystemExit(f"patch_floor_update_screen.py: {PAINT_LIT:#x} (the Home view's paint) is {before:#x}, not {PAINT:#x}")
    code, sym = m4asm.assemble_module(SRC)
    code = bytearray(code)
    assert code[sym['us_else']:sym['us_else'] + 4] == bytes(4)
    struct.pack_into('<I', code, sym['us_else'], before)
    out, va = add_code(bytes(e0), bytes(code))
    e0 = bytearray(out)
    struct.pack_into('<I', e0, offset(e0, PAINT_LIT, 4), va + sym['us_home'] | 1)
    log(f'[+] Helix Floor: nothing of ours on the screen during an update, {len(code)} B of M4 code at {va:#x}')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
