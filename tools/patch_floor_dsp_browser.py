#!/usr/bin/env python3
"""patch_floor_dsp_browser.py - DSP costs in the Helix Floor's model browser (floor_overlay feature dsp_browser, stock base):
the HX Stomp's dsp_browser (src/m4/dsp_meter.s, its browser half) on the Floor. Each model row shows the model's DSP cost in
whole per cent, right-aligned at x 790; the names stay where they are (the Floor's model column has no icons, the
longest stock name ends near x 670). Global Settings "DSP Meter / Blocks" (ID 74, dsp_meter's) Off hides them.

The Floor's browser is lists of text widgets that the firmware erases and draws itself. src/m4/floor/floor_dsp_browser.s keeps
one more list of 8 rows and goes behind segment 0 (patch_floor_mirror.add_code). The boot registers the browser's paint from
the literal PAINT_LIT; the patch points it at db_paint, which runs the stock paint, then sets the rows that changed and has
the stock list functions erase and draw them. Addresses from Ghidra's pseudocode of the stock 3.80.0 image (Entwicklungsweg
Floor, Image G); tests/test_floor_dsp_browser.py: the built image in the emulator, the stock list functions run."""
import os
import struct

import kit_patch_amp as kp
import l6ia
import m4asm
from patch_floor_mirror import add_code, offset

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src', 'm4', 'floor', 'floor_dsp_browser.s')

# Device block: Helix Floor 3.80.0, Entry 0
PAINT_LIT, PAINT = 0x28093750, 0x280cb84d      # the browser's paint, as the boot registers it (constructor 0x280cc1bc's object)
STOCK = (                                       # what the module calls, by its first bytes
    (0x280cb84c, '2de9f047044601f1', "the browser's paint"),
    (0x281043e8, '01f03eb9', "the browser's level (a jump to 0x28105668)"),
    (0x2814781c, '38b504460d46f0f7', 'the model count'),
    (0x28126c70, '10b401eb80010b4c', 'the browser item'),
    (0x28134fb4, '70b5047882b00022', "an item's cost"),
    (0x28150828, 'b0f5bf7f', 'GET_VALUE'),
    (0x2808e43c, '2de9f04782b00368', "a list's init"),
    (0x2808e390, 'b0b170b503688b42', "a list row's text"),
    (0x2808e360, 'a8b170b503688b42', "a list row's visibility"),
    (0x2808e3c4, 'a8b170b503688b42', "a list row's colour"),
    (0x2808de24, 'c36a8bb110b50446', "a label's mark for repainting"),
    (0x2808e22c, '2de9f8431646156a', "a list's erase"),
    (0x2808e27c, '2de9d04316468046', "a list's paint"),
    (0x2808ee38, '0148c7f0', 'the widget lock'),
    (0x2808ee44, '0148c7f0', 'the widget unlock'),
)


def patch(l6ia_bytes, log=print):
    """The image with the browser's costs in Entry 0 (and nothing else)."""
    e0 = kp.get_entry_swapped(l6ia_bytes, 0)

    def rd(va, n):
        at = offset(e0, va, n)
        return bytes(e0[at:at + n])
    for va, want, what in STOCK:
        if rd(va, len(want) // 2).hex() != want:
            raise SystemExit(f'patch_floor_dsp_browser.py: {va:#x} ({what}) is not stock: {rd(va, len(want) // 2).hex()}')
    if struct.unpack('<I', rd(PAINT_LIT, 4))[0] != PAINT:
        raise SystemExit("patch_floor_dsp_browser.py: the browser's paint literal is not stock")
    code, sym = m4asm.assemble_module(SRC)
    e0, va = add_code(e0, code)
    e0 = bytearray(e0)
    o = offset(e0, PAINT_LIT, 4)
    e0[o:o + 4] = struct.pack('<I', (va + sym['db_paint']) | 1)
    log(f"[+] Helix Floor: DSP costs in the model browser, {len(code)} B at {va:#x}; the browser's paint goes to db_paint")
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
