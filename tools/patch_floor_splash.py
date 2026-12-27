#!/usr/bin/env python3
"""patch_floor_splash.py - the Helix Floor's boot screen (floor_overlay feature splash), as the HX Stomp's tools/features/splash.py
does with its own: LoXtra's picture in place of the stock one and a line of text of ours under it.

The picture: the app's boot code (in the main task's start, 0x28115340) shows Helix_Splash, 800 x 350 RGB555 (red in the top bits)
in Entries 8 and 9. Its pixels become tools/splash_loxtra_floor.png's, drawn by tools/loxtra_art.py; the index stays as it is.

The text: the same code copies "Version  .  .   " (24 bytes, TEMPLATE) to the stack, writes the version's digits into it with four
stores (DIGITS) and gives it to the label under the picture. Our text (HX_FLOOR_SPLASH_TEXT, at most 23 characters) goes into
the template and the four stores become nops. Its default TEXT is the HX Stomp's splash line: its HX_SPLASH_TEXT or
tools/features/splash.py's TEXT (the HXtra version), then the firmware's version as the Stomp's boot view appends it, so a release
changes both units' lines in one place. The bootloader's own copy of the picture (shown from power-on until the app starts) is not
changed.
Checked: tests/test_floor_splash.py (the bytes and the picture, offline); the text on a unit in Image J (2026-12-21, then "Version
3.80.0 HXtra"); LoXtra's picture on a unit (2026-12-27, started from RAM)."""
import hashlib
import os
import struct

import numpy as np

import image_store
import kit_patch_amp as kp
import l6ia
import patch_splash as ps
from patch_floor_mirror import offset

from features.splash import TEXT as STOMP_TEXT

TEXT = f"{os.environ.get('HX_SPLASH_TEXT') or STOMP_TEXT} 3.80.0"

# Device block: Helix Floor 3.80.0, Entry 0 (the boot code) and Entries 8 / 9 (the pictures' index and pixels)
TEMPLATE, TEMPLATE_LIT = 0x28115244, 0x281155c0     # the text's template, and the boot code's literal of it
TEMPLATE_STOCK = b'Version  .  .' + b' ' * 10 + b'\0'
DIGITS = {                                          # strb / strh of the digits and the end into the stack copy: (stock bytes)
    0x2811532e: '8df83830', 0x28115336: 'adf83a30', 0x2811533c: '8df83d30', 0x28115346: 'adf83e30',
}
NOP_W = bytes.fromhex('aff30080')                   # nop.w
E_INDEX, E_PIXELS = 8, 9
PICTURE, W, H = b'Helix_Splash', 800, 350
PICTURE_MD5 = 'c5ce596343a3db02a5d52052b9042773'
OURS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'splash_loxtra_floor.png')


def decode(raw):
    """(H, W, 3) floats 0..31 of the picture's RGB555 pixels (channels in the store's order)."""
    p = np.frombuffer(raw, '<u2').reshape(H, W).astype(np.float64)
    return np.stack([(p.astype(int) >> s) & 31 for s in (10, 5, 0)], 2).astype(np.float64)


def encode(pic):
    q = np.rint(pic).clip(0, 31).astype(np.uint16)
    return (q[..., 0] << 10 | q[..., 1] << 5 | q[..., 2]).astype('<u2').tobytes()


def ours():
    """LoXtra's picture as Helix_Splash's pixels."""
    w, h, rows = ps.read_png(OURS)
    if (w, h) != (W, H):
        raise SystemExit(f'patch_floor_splash.py: {os.path.basename(OURS)} is {w} x {h}, not {W} x {H}')
    return encode(np.array(rows, dtype=np.float64) * 31 / 255)


def text_bytes(text):
    raw = text.encode('ascii') if text.isascii() and text.isprintable() else None
    if not raw or len(raw) >= len(TEMPLATE_STOCK):
        raise SystemExit(f'patch_floor_splash.py: the text must be 1 to {len(TEMPLATE_STOCK) - 1} printable ASCII characters: {text!r}')
    return raw.ljust(len(TEMPLATE_STOCK), b'\0')


def patch(l6ia_bytes, log=print, text=None):
    """The image with our boot picture and text (Entries 0 and 9)."""
    text = text or os.environ.get('HX_FLOOR_SPLASH_TEXT') or TEXT
    new_text = text_bytes(text)
    e0 = bytearray(kp.get_entry_swapped(l6ia_bytes, 0))

    def rd(va, n):
        at = offset(e0, va, n)
        return bytes(e0[at:at + n])

    def put(va, new):
        at = offset(e0, va, len(new))
        e0[at:at + len(new)] = new
    if rd(TEMPLATE, len(TEMPLATE_STOCK)) != TEMPLATE_STOCK or struct.unpack('<I', rd(TEMPLATE_LIT, 4))[0] != TEMPLATE:
        raise SystemExit(f'patch_floor_splash.py: {TEMPLATE:#x} is not the boot text\'s stock template')
    for va, stock in DIGITS.items():
        if rd(va, 4) != bytes.fromhex(stock):
            raise SystemExit(f'patch_floor_splash.py: {va:#x} is not the boot text\'s stock digit store: {rd(va, 4).hex()}')
    e8, e9 = kp.get_entry_swapped(l6ia_bytes, E_INDEX), bytearray(kp.get_entry_swapped(l6ia_bytes, E_PIXELS))
    img = image_store.image(e8, bytes(e9), PICTURE)
    if (img.width, img.height, img.bpp, img.length) != (H, W, 16, 2 * W * H):      # the store names rows width and columns height
        raise SystemExit(f'patch_floor_splash.py: {PICTURE.decode()} is {img.width} x {img.height}, {img.bpp} bpp')
    raw = bytes(e9[img.offset:img.offset + img.length])
    if hashlib.md5(raw).hexdigest() != PICTURE_MD5:
        raise SystemExit(f'patch_floor_splash.py: {PICTURE.decode()} is not the stock picture')

    put(TEMPLATE, new_text)
    for va in DIGITS:
        put(va, NOP_W)
    e9[img.offset:img.offset + img.length] = ours()
    log(f'[+] Helix Floor: boot screen, LoXtra picture, text "{text}"')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0), E_PIXELS: bytes(e9)})[0]


def export(l6ia_bytes, path):
    """The image's boot picture as a PNG (its channels as the store has them), to look at."""
    e8, e9 = kp.get_entry_swapped(l6ia_bytes, E_INDEX), kp.get_entry_swapped(l6ia_bytes, E_PIXELS)
    img = image_store.image(e8, e9, PICTURE)
    pic = decode(e9[img.offset:img.offset + img.length]) * 255 / 31
    ps.write_png(path, [[tuple(int(v) for v in px) for px in row] for row in pic.round()])


if __name__ == '__main__':
    import sys
    if len(sys.argv) != 3:
        sys.exit('patch_floor_splash.py <in.hxf> <out.png>: the boot picture an image has, as a PNG')
    export(kp.load_l6ia_from_any(sys.argv[1])[0], sys.argv[2])
