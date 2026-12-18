#!/usr/bin/env python3
"""patch_floor_bpm.py - BPM on the Helix Floor's Home screen (floor_overlay feature bpm): the tempo as a whole BPM under the
preset number, and left of it a dot lit while the TAP footswitch's ring is, both in the ring's colour, as the HX Stomp's
tools/features/bpm.py shows them on its Home view. Global Settings > Displays > "Home Screen / BPM": Off, Small, Large; default
Small.

What the Floor has of its own: the TAP scribble strip shows the BPM (Displays > Tempo BPM Display, 126: Temporary or Persistent;
0x280b3e58 draws it), and the tempo panel; the Home screen shows no tempo (its paint 0x280d6be8 and the view's code read no tempo
setting and call no tempo getter). The Stomp's three settings (Font Size, Color, Dot Position) become one, as the Displays page
has one place left after Tap LED Color: the colour is the ring's (Tap LED Color's, the stock red, the external clock's blue,
Rainbow's steps), the dot is always on, the place is fixed (left under the preset number: the title bar is full with the name and
the DSP meter's path totals, the paths start below y 66 at x 75).

How (src/m4/floor/floor_bpm.s): the beat task 0x280dd590 sleeps 1 ms a round; that call (SLEEP_SITE) goes to bpm_tick, which
sleeps and then compares the setting, the TAP ring's LED record (on or off, colour) and the beat's period with what it last asked
for, and on a change while the home view is the active screen asks the render task for a repaint of the view list the home view
is in (0x2808a060(1, 0), as the view's own refresh 0x280d5ef4 does; the Stomp's (0, 1) is the other list on the Floor). The boot
registers the home view's paint from PAINT_LIT: it points at bpm_paint, which runs the paint that was there (the DSP meter's
dm_paint, else the stock one; bpm_else), then wipes its box black and draws the dot and the digits into the frame, with a 5 x 7
font of its own. The tempo is read there, as the stock code picks it: Global BPM (15) when Tempo Select (14) is Global, else
Preset BPM (16); GET_VALUE gives an external clock's tempo for both. Ring colours map to the screen's through the pairs of
tools/features/tap_color.py (LEDS and TEXTS, rainbow()), the build writes them.

The setting is the spare main-store ID 130 (HX Unbound Floor FINDINGS: no stock reader, empty labels; stock limits int 0..9,
default 8). Its own case in the limits function's switch (LIMIT_CASE, no other ID goes there) loads default and maximum with two
movs: 8, 9 become 1, 2. Its row takes the first empty place of the Displays page (6 after Tap LED Color, else 5); its value text
goes before the others: TEXT_FN's jump goes to bpm_text, which goes on to what was there (Tap LED Color's, Auto-Gain's, the
meter's texts, else the stock function) through its word bpm_else_text. So the feature goes after dsp_meter and tap_color and
before label_color, which colours its label Teal. The module sits in the unused Entry 2 copy right under Tap LED Color's window
(a bl's reach from the beat task).
Checked 2026-12-17: tests/test_floor_bpm.py (emulator, on the built image). Not yet run on a unit."""
import hashlib
import os
import struct

import kit_patch_amp as kp
import l6ia
import m4asm
import patch_floor_dsp_meter as dm
import patch_floor_tap_color as tc
from features import tap_color as stomp
from patch_floor_mirror import jump, offset

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src', 'm4', 'floor', 'floor_bpm.s')

# Device block: Helix Floor 3.80.0, Entry 0
ID, LABEL = 130, b'Home Screen\nBPM'           # as the neighbour 102 'Pedal Position\nDisplay' reads
NAMES = (b'Off', b'Small', b'Large')
DEFAULT = 1
LABELS, LABEL_LEN = tc.LABELS, tc.LABEL_LEN     # long and short labels, IDs 0..0x88
DISPLAYS, EMPTY, DISPLAYS_STOCK = tc.DISPLAYS, tc.EMPTY, tc.DISPLAYS_STOCK
LIMIT_CASE = 0x2814f0c0                         # ID 130's case: movs r3, #2 (int); movs r2, #8 (default); movs r4, #9 (max)
LIMIT_STOCK = bytes.fromhex('0223 0822 0924')
LIMIT_NEW = bytes.fromhex('0223') + bytes([DEFAULT, 0x22, len(NAMES) - 1, 0x24])
TEXT_FN, TEXT_STOCK = tc.TEXT_FN, tc.TEXT_STOCK
PAINT_LIT, PAINT = dm.PAINT_LIT, dm.PAINT       # the home view's paint, as the boot registers it
SLEEP_SITE, SLEEP = 0x280dd5b2, 0x28156af0      # the beat task's bl to its 1 ms sleep, after mov.w r0, #1000
SLEEP_ARG = bytes.fromhex('4ff47a70')           # mov.w r0, #1000
STOCK = (                                       # what the module reads or calls, by the literals and first bytes that show it
    (0x2808a1c8, struct.pack('<I', 0x281751c0), "LED_COLOUR's LED records (12 B each; colour at +8)"),
    (0x2808a254, struct.pack('<I', 0x281751c0), "LED_ONOFF's LED records (the mode at +1: 1 off, 2 on)"),
    (0x2808a1e0, bytes.fromhex('0446'), 'LED_ONOFF (mov r4, r0)'),
    (0x280dd69c, struct.pack('<I', 0x281b9b3c), "the beat task's period (ms)"),
    (0x280dd6d4, struct.pack('<I', 0x281b9b3c), 'the period setter 0x280dd6a8'),
    (0x2808a060, bytes.fromhex('70b50e4e05463046'), 'the redraw request (push {r4-r6, lr}; ldr r6; mov r5, r0; mov r0, r6)'),
    (0x2808a0a0, struct.pack('<I', 0x28175304), "the redraw request's first flag"),
    (0x2808a00c, struct.pack('<I', 0x28175304), "the render task's flag for ..."),
    (0x28089fec, struct.pack('<I', 0x28175908), '... the view list (the home view node)'),
    (0x28150828, bytes.fromhex('b0f5bf7f'), 'GET_VALUE'),
    (0x280941c8, bytes.fromhex('97b0'), "the value-text function after its first 8 bytes (TEXT_REST: sub sp, #0x5c)"),
)
CODE_TOP = tc.CODE_TOP - tc.ROOM                # under Tap LED Color's window
ROOM = 0x600                                    # the module's window below CODE_TOP
ROOM_MD5 = '358b1c1be8f50b30014a8972bd707fdc'   # its stock bytes (Entry 2's, as the copy has them)
PAIRS = 52


def rgb555(rgb):
    """0xRRGGBB -> the frame's RGB555."""
    return (rgb >> 19 & 31) << 10 | (rgb >> 11 & 31) << 5 | (rgb >> 3 & 31)


def pairs():
    """[(ring colour 0xBBGGRR, screen colour RGB555)]: the palette's, then Rainbow's steps (tap_color.py)."""
    out = [(led, rgb555(text)) for led, text in zip(stomp.LEDS, stomp.TEXTS)]
    out += [(ring, rgb555(label)) for ring, label in stomp.rainbow()]
    assert len(out) == PAIRS
    return out


def limit_ids(rd, case=LIMIT_CASE):
    """The IDs the limits switch sends to case."""
    n = 0x17e - tc.LIMITS_FIRST
    tbh = struct.unpack(f'<{n}H', rd(tc.LIMITS_TBH, 2 * n))
    return [tc.LIMITS_FIRST + i for i, h in enumerate(tbh) if tc.LIMITS_TBH + 2 * h == case]


def patch(l6ia_bytes, log=print):
    """The image with Home Screen BPM in Entry 0 (and nothing else)."""
    e0 = bytearray(kp.get_entry_swapped(l6ia_bytes, 0))

    def rd(va, n):
        at = offset(e0, va, n)
        return bytes(e0[at:at + n])

    def put(va, new):
        at = offset(e0, va, len(new))
        e0[at:at + len(new)] = new
    for va, want, what in STOCK:
        if rd(va, len(want)) != want:
            raise SystemExit(f'patch_floor_bpm.py: {va:#x} ({what}) is not stock: {rd(va, len(want)).hex()}')
    if rd(SLEEP_SITE, 4) != tc.bl(SLEEP_SITE, SLEEP) or rd(SLEEP_SITE - 4, 4) != SLEEP_ARG:
        raise SystemExit(f"patch_floor_bpm.py: {SLEEP_SITE:#x} is not the beat task's sleep: {rd(SLEEP_SITE - 4, 8).hex()}")
    if rd(LIMIT_CASE, 6) != LIMIT_STOCK or limit_ids(rd) != [ID]:
        raise SystemExit(f"patch_floor_bpm.py: {LIMIT_CASE:#x} is not setting {ID}'s own limits case")
    page = list(struct.unpack('<6H', rd(DISPLAYS, 12)))
    if tuple(page[:4]) != DISPLAYS_STOCK or EMPTY not in page or ID in page:
        raise SystemExit(f'patch_floor_bpm.py: the Displays page is {page}')
    tc.check_redraw(rd, 'patch_floor_bpm.py')
    for table in LABELS:
        if rd(table + LABEL_LEN * ID, LABEL_LEN) != bytes(LABEL_LEN) or len(LABEL) >= LABEL_LEN:
            raise SystemExit(f'patch_floor_bpm.py: setting {ID} has a label')
    text = rd(TEXT_FN, 8)
    if text == TEXT_STOCK:
        before_text = 0
    elif text[:4] == jump(0)[:4]:               # another feature's value texts (tc_text, ag_text, dm_text)
        before_text = struct.unpack('<I', text[4:])[0]
    else:
        raise SystemExit(f'patch_floor_bpm.py: the value-text function is neither stock nor a jump: {text.hex()}')
    before_paint = struct.unpack('<I', rd(PAINT_LIT, 4))[0]
    if before_paint != PAINT:                   # the DSP meter's dm_paint: its module's bytes there
        dm_code, dm_sym = m4asm.assemble_module(dm.SRC)
        dm_code = dm.blocks_off_on(dm_code, dm_sym)
        at = (before_paint & ~1) - dm_sym['dm_paint']
        if not before_paint & 1 or rd(at, len(dm_code)) != dm_code:
            raise SystemExit(f"patch_floor_bpm.py: the home view's paint is neither stock nor the DSP meter's: {before_paint:#x}")
    if hashlib.md5(rd(CODE_TOP - ROOM, ROOM)).hexdigest() != ROOM_MD5:
        raise SystemExit(f'patch_floor_bpm.py: {CODE_TOP - ROOM:#x}..{CODE_TOP:#x} in the Entry 2 copy is in use')

    code, sym = m4asm.assemble_module(SRC)
    code = bytearray(code)
    assert len(code) <= ROOM and sym['bpm_end'] - sym['bpm_pairs'] == 8 * PAIRS
    struct.pack_into(f'<{2 * PAIRS}I', code, sym['bpm_pairs'], *[w for p in pairs() for w in p])
    struct.pack_into('<I', code, sym['bpm_else'], before_paint)
    struct.pack_into('<I', code, sym['bpm_else_text'], before_text)
    va = (CODE_TOP - len(code)) & ~3
    put(va, bytes(code))
    put(SLEEP_SITE, tc.bl(SLEEP_SITE, va + sym['bpm_tick']))
    put(PAINT_LIT, struct.pack('<I', (va + sym['bpm_paint']) | 1))
    put(LIMIT_CASE, LIMIT_NEW)
    for table in LABELS:
        put(table + LABEL_LEN * ID, LABEL.ljust(LABEL_LEN, b'\0'))
    k = page.index(EMPTY)
    put(DISPLAYS + 2 * k, struct.pack('<H', ID))
    put(tc.REDRAW, tc.redraw(struct.unpack('<6H', rd(DISPLAYS, 12))[4:]))
    put(TEXT_FN, jump(va + sym['bpm_text']))
    log(f'[+] Helix Floor: Home Screen BPM (Global Setting {ID}, Displays, place {k + 1}, {"/".join(n.decode() for n in NAMES)}),'
        f' {len(code)} B of M4 code at {va:#x}; paint after {"the stock" if before_paint == PAINT else "the DSP meter"}\'s, '
        f'value text {"before " + hex(before_text) if before_text else "jump"}')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
