#!/usr/bin/env python3
"""patch_floor_label_color.py - Label Color on the Helix Floor (floor_overlay feature label_color, after menu, every feature
with settings and every one that adds parameters): the labels of the settings HXtra adds to Global Settings and of the block
parameters it adds in the colour Global Settings > Displays > Label Color picks, as the HX Stomp's tools/features/label_color.py
does: its colours (COLOURS), Turquoise by default; White leaves them as the stock ones. The setting is a virtual one
(patch_floor_virtual, 'label_color.color'), its page and texts are the menu's.

Settings: the section paint 0x280c2ee8 colours each of its six slots' labels white with 0x280cd88c(slot, 0xffffff), the
slot's setting ID in r5 (its value-text call two lines up takes it from there; Stomp: 0x28dce854 / 0x28dc6454, the same
code). That bl (SITE) goes to src/m4/floor/floor_label_color.s, which swaps white for Label Color's colour when r5 is one of its IDs.
The IDs are the spare ones that have a label and the virtual ones (patch_floor_menu.own): read from the image, so the feature goes after the ones that
write them; the same section paint draws every Global Settings page. The module sits behind Entry 0's segment 0 or in the Unbound
base's hole (patch_floor_mirror.add_code), out of a bl's reach: the bl goes to a jump in the unused Entry 2 copy right under the
Metronome's 256 B (patch_floor_click.CODE_TOP).
A change: the menu's change handler 0x280c31f8 repaints single knobs, without their labels. Its jump (CHANGED, the menu's own) goes to
label_changed first, which for Label Color's container runs the whole section paint instead, as the stock code does on a knob's press
or a page turn; so every label shown takes the colour at once. The Edit view takes it at its next paint.

Parameters: the Edit view's knob drawer 0x280ad17c (the Stomp's 0x28dbf5c4; block info in r5, the parameter's index in its frame)
writes a slot's label with 0x280cd804(slot, name). That bl (PARAM_SITE) goes to src/m4/floor/floor_label_param.s, which colours the
label first when the model and index are in its table (hxtra_params, read from the image). The stock code sets a label's
colour only on some ways there, so every label text (TEXT_FN, its own first instructions moved into the module) turns a colour
left by another block's parameter back to white: any of Label Color's, each with a last bit that tells it from a setting's label.
This module lies under the category's (patch_floor_menu)."""
import hashlib
import os
import struct

import kit_patch_amp as kp
import l6ia
import patch_amp as pa
import patch_click
import patch_comp
import patch_diblend
import patch_dist
import patch_gate
import patch_sidechain
from features import label_color as stomp
from patch_floor_mirror import add_code, assemble, jump, offset

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src', 'm4', 'floor', 'floor_label_color.s')

# Device block: Helix Floor 3.80.0, Entry 0
SITE = 0x280c2fc8                               # bl 0x280cd88c (the slot's label colour), after mvn r1, #0xff000000
SITE_STOCK = '6ff07f41' + '0af060fc'            # mvn r1, #0xff000000; bl 0x280cd88c
CODE_TOP = kp.FLOOR_E0.TABLE_HOME[2] - 0x100    # under the Metronome's module (patch_floor_click: at most 256 B)
ROOM = 0x40                                     # the jump's window below CODE_TOP
ROOM_MD5 = '0b689e8772c589bf383098d65f083257'   # its stock bytes (Entry 2's, as the copy has them)
FIRST, BITS = 58, 80                            # label_bits: bit (ID - FIRST) for IDs FIRST..FIRST+BITS-1, as the module's .equ
CHANGED = 0x280c3200                            # the change handler's jump to the menu's mn_repaint (patch_floor_menu.REPAINT)
PARAM_SRC = os.path.join(ROOT, 'src', 'm4', 'floor', 'floor_label_param.s')
PARAM_SITE = 0x280ad3b6                         # bl 0x280cd804 (the slot's label), after mov r1, r10; mov r0, r4
PARAM_STOCK = '51462046' + '20f025fa'
TEXT_FN, TEXT_STOCK = 0x280cd804, '052828d8' + '30b50d46'   # cmp r0, #5; bhi; push {r4, r5, lr}; mov r5, r1
PARAM_ROOM = 0x300                              # the parameters' window, under patch_floor_menu's
PARAM_ROOM_MD5 = '55b14c06a5eea73c5419759bc8a83e8b'
MARKS = (patch_comp.GR_KNOBS[0][0], patch_gate.KNOBS[0][0], patch_sidechain.KNOB, patch_diblend.KNOB_NAME)    # each feature's first parameter
TABLE_MARK = 0x7ab1e7ab                         # floor_label_param.s's place for its table's address
DIST = (('Frequency', 'Mode'), ('Frequency', 'Xover'))      # Distortion Mix's first two (patch_dist)


def hxtra_params(e0, e3):
    """[(preset ID, index of the first of HXtra's parameters)] of every model that has any, from the image's Entries 0 and 4;
    HXtra's come after a model's own (patch_dist.insert_at: before its hidden ones)."""
    fo, t1, n1, _, _ = patch_dist.e0_tables(e0)
    pid = dict(struct.unpack_from('<IH', e0, fo(t1 + 12 * i)) for i in range(n1))
    out = []
    for m in kp.parse_entry3_full(e3)['models']:
        names = [p['name'] for p in m['params']]
        first = 0 if m['name'] == patch_click.NAME else next(
            (i for i, name in enumerate(names) if name in MARKS or tuple(names[i:i + 2]) in DIST), None)
        if first is not None:
            out.append((pid[m['words'][2]], first))
    return sorted(out)


def head():
    """The lines before both modules: the setting, its container and the colours by its value."""
    import patch_floor_virtual as vs            # (it imports the features, as the menu)
    name = 'label_color.color'
    return (vs.head(name) + f'.equ LABEL_CONTAINER, {vs.ids.field(name)[1]}\n'
            f'.macro COLOURS\n    .word {", ".join(f"{c:#08x}" for c in stomp.COLOURS)}\n.endm\n')


def bl(site, va):
    hw1, hw2 = struct.unpack('<2H', pa.thumb_bw(site, va))
    return struct.pack('<2H', hw1, hw2 | 0x4000)


def patch(l6ia_bytes, log=print):
    """The image with the labels of HXtra's Global Settings and block parameters in Label Color's colour (Entry 0 only)."""
    import patch_floor_menu as menu             # (it imports the features, and those this module's window)
    e0 = bytearray(kp.get_entry_swapped(l6ia_bytes, 0))

    def rd(va, n):
        at = offset(e0, va, n)
        return bytes(e0[at:at + n])

    def put(va, new):
        at = offset(e0, va, len(new))
        e0[at:at + len(new)] = new
    own = menu.own(rd)
    mine = [s[0] for s in menu.vs.LABEL]
    params = hxtra_params(bytes(e0), kp.get_entry_swapped(l6ia_bytes, patch_dist.FLOOR_DEV['META']))
    if not set(own) - set(mine) and not params:
        raise SystemExit("patch_floor_label_color.py: the image has no other setting and no block parameter of HXtra's: nothing to colour")
    repaint = rd(CHANGED, 8)
    if not set(mine) <= set(own) or repaint[:4] != jump(0)[:4]:
        raise SystemExit('patch_floor_label_color.py: the image has no Label Color setting: virtual and menu go before it')
    param_top = menu.CODE_TOP - menu.ROOM
    for site, want, what in ((SITE - 4, SITE_STOCK, 'the settings label colour call'), (PARAM_SITE - 4, PARAM_STOCK, "the knob drawer's label call"),
                             (TEXT_FN, TEXT_STOCK, 'the label text function')):
        have = rd(site, len(want) // 2).hex()
        if have != want:
            raise SystemExit(f'patch_floor_label_color.py: {site:#x} ({what}) is not stock: {have}')
    for top, room, md5 in ((CODE_TOP, ROOM, ROOM_MD5), (param_top, PARAM_ROOM, PARAM_ROOM_MD5)):
        if hashlib.md5(rd(top - room, room)).hexdigest() != md5:
            raise SystemExit(f'patch_floor_label_color.py: {top - room:#x}..{top:#x} in the Entry 2 copy is in use')
    lines = head()
    code, sym = assemble(SRC, lines)
    assert all(FIRST <= sid < FIRST + BITS for sid in menu.SPARE)
    code = bytearray(code)
    for sid in (sid for sid in own if sid in menu.SPARE):           # (the module knows the virtual IDs by their range)
        code[sym['label_bits'] + (sid - FIRST) // 8] |= 1 << (sid - FIRST) % 8
    code[sym['label_menu']:sym['label_menu'] + 4] = repaint[4:]
    out, va = add_code(bytes(e0), bytes(code))
    e0 = bytearray(out)
    put(CODE_TOP - 8, jump(va + sym['label_colour']))
    put(SITE, bl(SITE, CODE_TOP - 8))
    put(CHANGED, jump(va + sym['label_changed']))
    log(f'[+] Helix Floor: Label Color, {len(code)} B of M4 code at {va:#x}: settings {", ".join(map(str, own))}')
    if params:
        code, sym = assemble(PARAM_SRC, lines)
        assert sym['label_table'] == len(code) and len(code) % 4 == 0
        code = bytes(code) + b''.join(struct.pack('<HBB', pid, first, 0) for pid, first in params) + bytes(4)
        assert len(code) <= PARAM_ROOM, len(code)
        va = param_top - len(code)
        # label_table's address: the code is assembled at 0
        at = code.index(struct.pack('<I', TABLE_MARK))
        code = code[:at] + struct.pack('<I', va + sym['label_table']) + code[at + 4:]
        put(va, code)
        put(PARAM_SITE, bl(PARAM_SITE, va + sym['label_param']))
        put(TEXT_FN, pa.thumb_bw(TEXT_FN, va + sym['label_text']))
        log(f'[+] Helix Floor: Label Color, {len(code)} B of M4 code at {va:#x}: the parameters of {len(params)} models')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
