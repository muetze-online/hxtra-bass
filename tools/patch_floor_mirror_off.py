#!/usr/bin/env python3
"""patch_floor_mirror_off.py - the Unbound base without its screen mirror: the editor's commands 0x50 (read and write memory), 0x51
(press and turn) and 0x52 (the screen) are registered no more, so the unit refuses them as on stock firmware.

The base registers them at the boot through one pointer, ui_impl of HX Unbound Floor's info module
(unbound/helix-floor/floor/m4/unbound_info.s). It gets the value that project's own build writes when it leaves the mirror out: the
module's ui_stock, which runs the stock registrations. The mirror's code stays in the image, and nothing calls it. The module's own
command (0x4f, which firmware this is) and our features' stay.

tools/floor_choice.py does this (tools/floor_overlay.py --no-mirror) for every build with NAM that does not choose Screen mirror, so
on the setup page always.
"""
import json
import os
import struct

import kit_patch_amp as kp
import l6ia
from patch_floor_mirror import REGALL, jump, offset

INFO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'unbound/helix-floor/floor/m4/unbound_info')


def patch(l6ia_bytes, mirror, log=print):
    """The image with the pointer at the stock registrations; mirror: the address of the base's mirror, whose first function
    (fm_regall) the pointer must name before."""
    with open(INFO + '.bin', 'rb') as f:
        code = f.read()
    with open(INFO + '.json') as f:
        sym = json.load(f)
    e0 = bytearray(kp.get_entry_swapped(l6ia_bytes, 0))
    at = offset(e0, REGALL, 8)
    info = (struct.unpack_from('<I', e0, at + 4)[0] & ~1) - sym['ui_regall']
    if e0[at:at + 8] != jump(info + sym['ui_regall']):
        raise SystemExit(f'patch_floor_mirror_off.py: no jump at the command registrations {REGALL:#x}')
    at, n = offset(e0, info, len(code)), sym['ui_impl']
    if e0[at:at + n] != code[:n]:
        raise SystemExit(f'patch_floor_mirror_off.py: {info:#x} is not the info module')
    was, = struct.unpack_from('<I', e0, at + n)
    if was != mirror | 1:
        raise SystemExit(f'patch_floor_mirror_off.py: the registrations are {was:#x}, not the mirror at {mirror:#x}')
    struct.pack_into('<I', e0, at + n, info + sym['ui_stock'] | 1)
    log(f'screen mirror off: {info + n:#x} names {info + sym["ui_stock"]:#x}, the stock registrations')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
