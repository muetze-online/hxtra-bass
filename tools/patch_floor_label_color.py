#!/usr/bin/env python3
"""patch_floor_label_color.py - Label Color on the Helix Floor (floor_overlay feature label_color, after auto_gain and
dsp_meter): the labels of the settings HXtra adds to Global Settings > Preferences page 2 in Teal, the stock ones white,
as the HX Stomp's tools/features/label_color.py does for its Global Settings.

The settings section paint 0x280c2ee8 colours each of its six slots' labels white with 0x280cd88c(slot, 0xffffff), the
slot's setting ID in r5 (its value-text call two lines up takes it from there; Stomp: 0x28dce854 / 0x28dc6454, the same
code). That bl (SITE) goes to src/m4/floor/floor_label_color.s, which swaps white for Teal when r5 is one of its IDs.
The IDs are page 2's places that are not stock (Auto-Gain's 118, the DSP meter's 74 and 122): read from the image, so the
feature goes after the ones that fill the page. The module sits in the unused Entry 2 copy right under the Metronome's
256 B (patch_floor_click.CODE_TOP; segment 0 is out of a bl's reach). The Stomp's Edit-view half (block parameter labels)
is left out: the Floor's knob drawer has no matching call (Adresskarte Stomp-Floor, PARAM_CALL not found)."""
import hashlib
import os
import struct

import kit_patch_amp as kp
import l6ia
import m4asm
import patch_amp as pa
from patch_floor_mirror import offset

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src', 'm4', 'floor', 'floor_label_color.s')

# Device block: Helix Floor 3.80.0, Entry 0
SITE = 0x280c2fc8                               # bl 0x280cd88c (the slot's label colour), after mvn r1, #0xff000000
SITE_STOCK = '6ff07f41' + '0af060fc'            # mvn r1, #0xff000000; bl 0x280cd88c
PAGE2, EMPTY = 0x280c3e98, 0x17e                # Preferences page 2's six IDs (u16)
PAGE2_STOCK = (127, 136, EMPTY, EMPTY, EMPTY, EMPTY)
CODE_TOP = kp.FLOOR_E0.TABLE_HOME[2] - 0x100    # under the Metronome's module (patch_floor_click: at most 256 B)
ROOM = 0x40                                     # the module's window below CODE_TOP
ROOM_MD5 = '0b689e8772c589bf383098d65f083257'   # its stock bytes (Entry 2's, as the copy has them)
MAX_IDS = 7                                     # label_ids: 16 B, 0-terminated


def ids(page):
    """Page 2's setting IDs that the stock page does not have."""
    return [sid for sid, stock in zip(page, PAGE2_STOCK) if sid != stock and sid != EMPTY]


def patch(l6ia_bytes, log=print):
    """The image with HXtra's Preferences labels in Teal (Entry 0 only)."""
    e0 = bytearray(kp.get_entry_swapped(l6ia_bytes, 0))

    def rd(va, n):
        at = offset(e0, va, n)
        return bytes(e0[at:at + n])
    have = rd(SITE - 4, 8).hex()
    if have != SITE_STOCK:
        raise SystemExit(f"patch_floor_label_color.py: {SITE:#x} (the settings label colour call) is not stock: {have}")
    page = struct.unpack('<6H', rd(PAGE2, 12))
    own = ids(page)
    if not own:
        raise SystemExit(f'patch_floor_label_color.py: Preferences page 2 is stock {page}: nothing to colour '
                         '(label_color goes with auto_gain or dsp_meter)')
    assert len(own) <= MAX_IDS
    code, sym = m4asm.assemble_module(SRC)
    assert len(code) <= ROOM
    o = offset(e0, CODE_TOP - ROOM, ROOM)
    if hashlib.md5(bytes(e0[o:o + ROOM])).hexdigest() != ROOM_MD5:
        raise SystemExit(f'patch_floor_label_color.py: {CODE_TOP - ROOM:#x}..{CODE_TOP:#x} in the Entry 2 copy is in use')
    va = (CODE_TOP - len(code)) & ~3
    o = offset(e0, va, len(code))
    code = bytearray(code)
    struct.pack_into(f'<{len(own)}H', code, sym['label_ids'], *own)
    e0[o:o + len(code)] = code
    hw1, hw2 = struct.unpack('<2H', pa.thumb_bw(SITE, va + sym['label_colour']))
    o = offset(e0, SITE, 4)
    e0[o:o + 4] = struct.pack('<2H', hw1, hw2 | 0x4000)      # BL
    log(f'[+] Helix Floor: Label Color, {len(code)} B of M4 code at {va:#x}: settings {", ".join(map(str, own))} in Teal')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
