#!/usr/bin/env python3
"""patch_floor_dsp_meter.py - DSP Usage on the Helix Floor (floor_overlay feature dsp_meter, stock base): HX Unbound Floor's
DSP meter (github.com/Suddl3/hx-unbound-floor, helix-floor/floor/dsp_meter.py and m4/floor_dsp_meter.s at 9a20bfccab9d,
GPL-3.0; itself ported from HXtra's dsp_meter, wisemandenny/hxtra), so both Floor firmwares show the same thing.

The home view shows each block's DSP cost (whole per cent, grey) under its icon and each path's sum against what blocks may
use on its DSP, as "P1 used/75" or as bars, in the title bar. Global Settings > HXtra gets "DSP Meter / Blocks"
(Off/On, ID 74, default On: HXtra's change, BLOCKS_HXTRA) and "DSP Meter / Paths" (Off/Meters/Numbers, ID 122, default Meters), the IDs Unbound uses.
The costs are the firmware's own declared ones, not measured load.

src/m4/floor/floor_dsp_meter.s is Unbound's source unchanged (our clang assembles it to Unbound's committed bytes, MD5
below). It goes behind segment 0 (patch_floor_mirror.add_code). The boot registers the home view's paint function from the
literal PAINT_LIT, which points at dm_paint: that runs the stock paint, then draws the labels. Unbound's Focus View (its event
post hook) is left out.

The value-text function (TEXT_FN) gets a jump to dm_text, which gives the two settings' texts and goes on to the stock one.
With auto_gain the jump there is already Auto-Gain's: its ag_text then goes on to dm_text through its word ag_else.
Checked live on a unit 2026-12-17 (Image D, the module poked into RAM, the home view's paint node redirected): bars, block
costs and numbers as Unbound's (tests/test_floor_dsp_meter.py: the built image in the emulator)."""
import os
import struct

import kit_patch_amp as kp
import l6ia
import m4asm
from patch_floor_mirror import add_code, jump, offset

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src', 'm4', 'floor', 'floor_dsp_meter.s')
AG_SRC = os.path.join(ROOT, 'src', 'm4', 'floor', 'floor_auto_gain.s')
CODE_MD5 = '6b4c241c749abc5114ae852d43d2335b'   # Unbound's m4/floor_dsp_meter.bin at 9a20bfccab9d, 1 988 B

# Device block: Helix Floor 3.80.0, Entry 0 (Unbound's dsp_meter.py)
PAINT_LIT, PAINT = 0x2809372c, 0x280d6be9       # the home view's paint, as the boot registers it (ldr r0 at 0x28093590)
TEXT_FN = 0x280941c0                            # a setting's value text (id, value, out, size)
TEXT_STOCK = '2de9f0432ded028b'                 # push.w {r4-r9, lr}; vpush {d8}
SETTINGS = ((74, b'DSP Meter\nBlocks'), (122, b'DSP Meter\nPaths'))
LABELS, LABEL_LEN = (0x28097c58, 0x28098acc), 27
STOCK = (                                       # what the module calls or reads, by its first bytes (Unbound's list)
    (0x28093590, '6648', "the registration's ldr r0 of the home view's paint (literal 0x2809372c)"),
    (0x280d6be8, '2de9f04f01f5c858', "the home view's paint"),
    (0x2813e63c, '20b9044b', "the DSP model's lock"),
    (0x2813e654, '20b9044b', "the DSP model's unlock"),
    (0x2808ee38, '0148c7f0', 'the widget lock'),
    (0x2808ee44, '0148c7f0', 'the widget unlock'),
    (0x281404b8, '4ff0540c', 'the block address map: records of 0x54 bytes'),
    (0x2814048c, '00f5a040', 'the node container at model + 0x505c'),
    (0x2811d63c, '5b6a', 'the block-node lookup'),
    (0x28150828, 'b0f5bf7f', 'GET_VALUE'),
    (0x2808e56c, '70b51446', "the image widget's paint"),
    (0x2808af14, '00f046bb', "the image store's lookup"),
    (0x2808cbec, '2de9f04182b002ac', 'the image draw'),
    (0x281043e8, '01f03eb9', "the selected block's id"),
    (0x28155f34, '830730b548d0541e', 'memset'),
    (0x28114a1c, '32f050bd', 'the current preset'),
    (0x28148ccc, 'f0b5064697b00846', "a block's descriptor"),
    (0x2813e650, '58574e28', "the DSP model lock's literal: the model pointer 0x284e5758"),
)


# HXtra's change to Unbound's module (muetze 2026-12-17): "DSP Meter / Blocks" counts Off, On (0 = Off left, 1 = On right),
# as Auto-Gain (ID 118) does; Unbound has On, Off (0 = On). The setting's stock default 1 is then On: block costs show after an
# install. Same size, so no symbol moves: dm_paint's "clz r0, r0; lsrs r0, r0, #5" (1 for 0) becomes "cmp r0, #0; it ne;
# movne r0, #1" (1 for not 0), and dt_onoff's two strings swap.
BLOCKS_UNBOUND = bytes.fromhex('b0fa80f04009')  # clz r0, r0; lsrs r0, r0, #5
BLOCKS_HXTRA = bytes.fromhex('002818bf0120')    # cmp r0, #0; it ne; movne r0, #1
# The second change: one record of the labels on the screen, not one for each framebuffer. After every paint the render task
# copies the painted buffer into the other one, so the other's record was a paint behind: a label that moved was wiped a second
# time, then in an icon the stock had drawn there since (seen on a unit 2026-12-20: a gap in an icon of path 2 once a split was
# taken out). "it ne; addne r9, r9, #136" goes to the second record; with #0 both paints use the first.
TRACK_UNBOUND = bytes.fromhex('18bf09f18809')   # it ne; addne.w r9, r9, #136
TRACK_HXTRA = bytes.fromhex('18bf09f10009')     # it ne; addne.w r9, r9, #0
ONOFF_UNBOUND, ONOFF_HXTRA = b'On'.ljust(8, b'\0') + b'Off'.ljust(8, b'\0'), b'Off'.ljust(8, b'\0') + b'On'.ljust(8, b'\0')


def hxtras(code, sym):
    """Unbound's module bytes with HXtra's changes: Blocks as Off, On (BLOCKS_HXTRA), one record of the labels (TRACK_HXTRA)."""
    code = bytearray(code)
    for old, new, what in ((BLOCKS_UNBOUND, BLOCKS_HXTRA, 'the Blocks test (clz; lsrs #5)'),
                           (TRACK_UNBOUND, TRACK_HXTRA, "the second buffer's record (addne r9, r9, #136)")):
        if code.count(old) != 1:
            raise SystemExit(f'patch_floor_dsp_meter.py: {what} is not once in the module')
        at = code.index(old)
        code[at:at + len(old)] = new
    o = sym['dt_onoff']
    if code[o:o + 16] != ONOFF_UNBOUND:
        raise SystemExit(f'patch_floor_dsp_meter.py: dt_onoff is {bytes(code[o:o + 16])}')
    code[o:o + 16] = ONOFF_HXTRA
    return bytes(code)


def patch(l6ia_bytes, log=print):
    """The image with the meter in Entry 0 (and nothing else)."""
    e0 = kp.get_entry_swapped(l6ia_bytes, 0)

    def rd(va, n):
        at = offset(e0, va, n)
        return bytes(e0[at:at + n])
    for va, want, what in STOCK:
        if rd(va, len(want) // 2).hex() != want:
            raise SystemExit(f'patch_floor_dsp_meter.py: {va:#x} ({what}) is not stock: {rd(va, len(want) // 2).hex()}')
    if struct.unpack('<I', rd(PAINT_LIT, 4))[0] != PAINT:
        raise SystemExit(f"patch_floor_dsp_meter.py: the home view's paint literal is not stock (the Unbound base has a meter)")
    for sid, label in SETTINGS:
        for table in LABELS:
            assert rd(table + LABEL_LEN * sid, LABEL_LEN) == bytes(LABEL_LEN) and len(label) < LABEL_LEN, f'setting {sid}'
    text = rd(TEXT_FN, 8)
    ag = None
    if text.hex() != TEXT_STOCK:                # Auto-Gain's jump to its ag_text: chain through its ag_else
        ag_code, ag_sym = m4asm.assemble_module(AG_SRC)
        target = struct.unpack('<I', text[4:])[0] & ~1
        if text != jump(target) or rd(target - ag_sym['ag_text'], 12) != bytes(ag_code[:12]):
            raise SystemExit(f'patch_floor_dsp_meter.py: the value-text function is neither stock nor Auto-Gain\'s: {text.hex()}')
        ag = target - ag_sym['ag_text'] + ag_sym['ag_else']
        if rd(ag, 4) != bytes(4):
            raise SystemExit(f'patch_floor_dsp_meter.py: Auto-Gain already goes on to {rd(ag, 4).hex()}')
    code, sym = m4asm.assemble_module(SRC)
    code = hxtras(code, sym)
    e0, va = add_code(e0, code)
    e0 = bytearray(e0)

    def put(at, new):
        o = offset(e0, at, len(new))
        e0[o:o + len(new)] = new
    put(PAINT_LIT, struct.pack('<I', (va + sym['dm_paint']) | 1))
    if ag is None:
        put(TEXT_FN, jump(va + sym['dm_text']))
    else:
        put(ag, struct.pack('<I', (va + sym['dm_text']) | 1))
    for sid, label in SETTINGS:
        for table in LABELS:
            put(table + LABEL_LEN * sid, label.ljust(LABEL_LEN, b'\0'))
    log(f'[+] Helix Floor: DSP meter (Unbound\'s), {len(code)} B at {va:#x}; settings '
        f'{", ".join(str(s) for s, _ in SETTINGS)}; value text {"after Auto-Gain" if ag else "jump"} to dm_text')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
