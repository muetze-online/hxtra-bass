#!/usr/bin/env python3
"""patch_floor_splash.py - the Helix Floor's boot screen (floor_overlay feature splash), as the HX Stomp's tools/features/splash.py
does with its own: the stock picture relabelled "HXtra" and a line of text of ours under it.

The picture: the app's boot code (in the main task's start, 0x28115340) shows Helix_Splash, 800 x 350 RGB555 in Entries 8 and 9,
with "HELIX" in thin white capitals across its middle. Its letters are lifted off the picture, the background under them filled
in from around them (as tools/splash_hxtra.py does on the Stomp), and "H" and "X" laid back, with "tra" drawn here in the same
5 px strokes, the word centred. Made from the firmware's own pixels at build time, so the repo holds no Line 6 artwork.

The text: the same code copies "Version  .  .   " (24 bytes, TEMPLATE) to the stack, writes the version's digits into it with four
stores (DIGITS) and gives it to the label under the picture. Our text (HX_FLOOR_SPLASH_TEXT, at most 23 characters) goes into
the template and the four stores become nops. Its default TEXT is the HX Stomp's splash line: its HX_SPLASH_TEXT or
tools/features/splash.py's TEXT (the HXtra version), then the firmware's version as the Stomp's boot view appends it, so a release
changes both units' lines in one place. The bootloader's own copy of the picture (shown from power-on until the app starts) is not
changed.
Checked 2026-12-21: tests/test_floor_splash.py (the bytes and the picture, offline); on a unit in Image J (then with the text
"Version 3.80.0 HXtra")."""
import hashlib
import os
import struct

import numpy as np

import image_store
import kit_patch_amp as kp
import l6ia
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
# The stock word: its rows (cap line and baseline: the strokes' outer edges) and the letters' columns, anti-aliasing included
CAP, BASE, BAND = 196, 257, (186, 268)
LETTERS = {'H': (180, 251), 'E': (290, 353), 'L': (393, 456), 'I': (493, 501), 'X': (542, 620)}
HALF = 2.5                                          # half a stroke: the stock strokes are 5 px
XH = 216.0                                          # the x-height's outer edge, 0.33 down the capitals
GAP, LOWER, KERN = 43, 30, 22                   # between the capitals (as stock), capital to lowercase, lowercase letters
SS = 8                                              # supersampling per axis


def letters():
    """[(width, [centre-line polylines])] of "t", "r" and "a", x from 0, y in picture rows."""
    top, foot, xh = CAP + HALF, BASE - HALF, XH + HALF
    t = [np.array([[11.0, top + 8], [11.0, foot]]), np.array([[0.0, xh], [24.0, xh]])]
    arc = np.linspace(np.pi, 1.5 * np.pi, 24)
    r = [np.array([[HALF, xh], [HALF, foot]]),
         np.stack([HALF + 20 + 20 * np.cos(arc), xh + 18 + 18 * np.sin(arc)], 1)]
    rx = (foot - xh) / 2
    a_ = np.linspace(0, 2 * np.pi, 96)
    a = [np.stack([HALF + rx + rx * np.cos(a_), xh + rx + rx * np.sin(a_)], 1),
         np.array([[HALF + 2 * rx, xh], [HALF + 2 * rx, foot]])]
    return [(24, t), (int(np.ceil(HALF + 20)) + 1, r), (int(np.ceil(2 * HALF + 2 * rx)), a)]


def stroke(lines, w, h, y0):
    """Coverage (h, w) of the polylines drawn 2 HALF thick on the pixels from (0, y0), supersampled."""
    ys, xs = np.mgrid[0:h * SS, 0:w * SS]
    px, py = (xs + 0.5) / SS, y0 + (ys + 0.5) / SS
    d = np.full(px.shape, np.inf)
    for pl in lines:
        for (ax, ay), (bx, by) in zip(pl[:-1], pl[1:]):
            vx, vy = bx - ax, by - ay
            k = np.clip(((px - ax) * vx + (py - ay) * vy) / max(vx * vx + vy * vy, 1e-9), 0, 1)
            d = np.minimum(d, np.hypot(px - ax - k * vx, py - ay - k * vy))
    return (d <= HALF).reshape(h, SS, w, SS).mean((1, 3))


def decode(raw):
    """(H, W, 3) floats 0..31 of the picture's RGB555 pixels (channels in the store's order)."""
    p = np.frombuffer(raw, '<u2').reshape(H, W).astype(np.float64)
    return np.stack([(p.astype(int) >> s) & 31 for s in (10, 5, 0)], 2).astype(np.float64)


def encode(pic):
    q = np.rint(pic).clip(0, 31).astype(np.uint16)
    return (q[..., 0] << 10 | q[..., 1] << 5 | q[..., 2]).astype('<u2').tobytes()


def layout():
    """(x of "H", x of "X", [x of "t", "r", "a"]) with the word centred where the stock one is."""
    widths = [lw for lw, _ in letters()]
    h, x = (LETTERS[k][1] - LETTERS[k][0] for k in 'HX')
    width = h + GAP + x + LOWER + sum(widths) + KERN * (len(widths) - 1)
    left = (LETTERS['H'][0] + LETTERS['X'][1] - width) // 2
    xs = [left + h + GAP + x + LOWER]
    for lw in widths[:-1]:
        xs.append(xs[-1] + lw + KERN)
    return left, left + h + GAP, xs


def relabel(raw):
    """The stock Helix_Splash pixels with "HELIX" relabelled "HXtra"."""
    pic = decode(raw)
    y0, y1 = BAND
    band = pic[y0:y1]
    lum = band.min(2)                                   # the letters are white: every channel high
    hole = np.zeros(lum.shape, bool)
    for a, b in LETTERS.values():
        hole[:, a:b] = lum[:, a:b] > 12
    for _ in range(2):                                  # the letters' anti-aliased edges
        hole[1:] |= hole[:-1]; hole[:-1] |= hole[1:]; hole[:, 1:] |= hole[:, :-1]; hole[:, :-1] |= hole[:, 1:]
    bg = band.copy()
    bg[hole] = band[~hole].mean(0)
    for _ in range(400):                                # Laplace fill from the background around
        p = np.pad(bg, ((1, 1), (1, 1), (0, 0)), mode='edge')
        bg[hole] = ((p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:]) / 4)[hole]
    alpha = np.where(hole, ((band - bg) / np.maximum(31 - bg, 1e-9)).mean(2), 0).clip(0, 1)
    ink = np.zeros_like(alpha)
    xh, xx, xs = layout()
    for k, at in (('H', xh), ('X', xx)):
        a, b = LETTERS[k]
        ink[:, at:at + b - a] = alpha[:, a:b]
    for x, (lw, lines) in zip(xs, letters()):
        ink[:, x:x + lw + 4] = np.maximum(ink[:, x:x + lw + 4], stroke(lines, lw + 4, y1 - y0, y0))
    pic[y0:y1] = bg * (1 - ink[..., None]) + 31 * ink[..., None]
    return encode(pic)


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
    e9[img.offset:img.offset + img.length] = relabel(raw)
    log(f'[+] Helix Floor: boot screen, {PICTURE.decode()} relabelled "HXtra", text "{text}"')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0), E_PIXELS: bytes(e9)})[0]


def export(l6ia_bytes, path):
    """The image's boot picture as a PNG (its channels as the store has them), to look at."""
    import patch_splash as ps
    e8, e9 = kp.get_entry_swapped(l6ia_bytes, E_INDEX), kp.get_entry_swapped(l6ia_bytes, E_PIXELS)
    img = image_store.image(e8, e9, PICTURE)
    pic = decode(e9[img.offset:img.offset + img.length]) * 255 / 31
    ps.write_png(path, [[tuple(int(v) for v in px) for px in row] for row in pic.round()])


if __name__ == '__main__':
    import sys
    if len(sys.argv) != 3:
        sys.exit('patch_floor_splash.py <in.hxf> <out.png>: the boot picture an image has, as a PNG')
    export(kp.load_l6ia_from_any(sys.argv[1])[0], sys.argv[2])
