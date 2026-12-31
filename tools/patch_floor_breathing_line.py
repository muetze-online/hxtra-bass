#!/usr/bin/env python3
"""patch_floor_breathing_line.py - Breathing Line on the Helix Floor (floor_overlay feature breathing_line): the Home screen's
divider animated, as the HX Stomp's tools/features/breathing_line.py animates its own. Global Settings > Displays, "Breathing / Type" to "Breathing / Size":
"Type" (Off, the default, Steady, Breathe, Cylon, Comet, Heart, Sparkle), "Color" (Block, the default: the selected block's; then
the Stomp's White .. Rainbow), "Speed" (1..10, Tempo) and "Size" (Normal, S, M, L, XL: 2, 4, 6, 8 px more above the line).

The divider: the line between the signal flow (paths A and B) and the block parameter panel, at y 350, is the panel's page
indicator, two rect widgets: a 1 px track 800 px wide (TRACK) and a 2 px thumb over it (THUMB), 800 / pages wide at the page's
place, in the selected block's colour (constructor 0x280ce260, setters 0x280cdf6c, 0x280cdfc4, 0x280cd420, 0x280cd438). The
panel paint 0x280cc764 draws them (0x2808ea38 on each, when marked); the render task runs it from the panel list's paint
0x28090090 through one bl (PAINT_SITE), its only caller, before the popups.

How (src/m4/floor/floor_breathing_line.s): PAINT_SITE goes to bl_paint, which runs the panel paint (bl_else_paint) and then,
while the home view is the active screen, fills the Stomp's 80 strips (10 px each here) straight into the frame over the track
and the thumb, each strip as tall as the stock rect under it and skipped where that one is hidden: the thumb stays 2 px, so the
page shows as on the stock line. The beat task's 1 ms sleep call (SLEEP_SITE, Home Screen BPM's bpm_tick when bpm is built)
goes to bl_tick, which runs what was there (bl_else_tick) and asks for a repaint of the panel list (0x2808a060(0, 1)) every
40 ms while the line runs on the home view. Off again: the two rects marked for their next draw and one more paint (as the
Stomp's restore). Levels, shading and hues are the Stomp's code line for line.

Not as on the Stomp: the colour Block and the default Off (muetze), no Views setting (the line is on the Home screen only).
Size's rows lie in the lowest pixels of the signal flow's area: they are drawn on black pixels only and marked by bit 15, which the
screen's RGB555 does not use; the next paint clears the marked ones first, so nothing there is lost (floor_gr.s takes a marked pixel
for black when it keeps what is under its lights).

The settings are spare main-store IDs (HX Unbound Floor FINDINGS: no stock reader, empty labels); their limits, value texts and
page are patch_floor_menu.py's, which takes SETTINGS. Their values are read from the settings' records (bl_setting), Tempo's through
GET_VALUE, as the stock code picks it. The module sits in the unused Entry 2 copy right under the tuner's window.
Sites found 2026-12-17 (fdis, Ghidra on the stock image, screenshots of the unit). Checked 2026-12-17:
tests/test_floor_breathing_line.py (emulator, on the built image). Not yet run on a unit."""
import hashlib
import os
import struct

import kit_patch_amp as kp
import l6ia
import m4asm
import patch_floor_bpm as bpm
import patch_floor_tap_color as tc
import patch_floor_tuner as tu
from features import breathing_line as stomp
from patch_floor_mirror import assemble_at, offset

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src', 'm4', 'floor', 'floor_breathing_line.s')
STOMP_SRC = os.path.join(ROOT, 'src', 'm4', 'breathing_line.s')

# Device block: Helix Floor 3.80.0, Entry 0
COLOR, SPEED, TYPE, SIZE = (next(s for s in stomp.SETTINGS if s.key == k) for k in ('color', 'speed', 'motion', 'thickness'))
SETTINGS = (                                    # (ID, label, values, default)
    (131, b'Breathing\nType', TYPE.values, 0),
    (58, b'Breathing\nColor', (b'Block',) + COLOR.values, 0),
    (59, b'Breathing\nSpeed', SPEED.values, SPEED.default),
    (60, b'Breathing\nSize', SIZE.values, 0),
)
LABELS, LABEL_LEN = tc.LABELS, tc.LABEL_LEN     # long and short labels, IDs 0..0x88
PAINT_SITE, PANEL_PAINT = 0x280900c4, 0x280cc764    # the panel list's paint 0x28090090: bl to the panel paint (fb, fb)
PAINT_BEFORE = bytes.fromhex('2146 2046')       # mov r1, r4; mov r0, r4
SLEEP_SITE, SLEEP_ARG = bpm.SLEEP_SITE, bpm.SLEEP_ARG   # the beat task's bl to its 1 ms sleep (or BPM's tick), after r0 1000
TRACK, THUMB = 0x281b8914, 0x281b8930           # the divider's two rect widgets
STOCK = (                                       # what the module reads or calls, by the literals and first bytes that show it
    (0x280ce55c, struct.pack('<I', TRACK), "the indicator's constructor 0x280ce260: the track (800 x 1 at 0, 350)"),
    (0x280ce56c, struct.pack('<I', THUMB), '... and the thumb (800 x 2)'),
    (0x280cca5c, struct.pack('<I', TRACK), "the panel paint's literals: the track, ..."),
    (0x280cca64, struct.pack('<I', THUMB), '... the thumb'),
    (0x280cc8f4, bytes.fromhex('594a 2146 2846'), "the panel paint's draw: ldr r2 (the track); mov r1, r4; mov r0, r5"),
    (0x280cc764, bytes.fromhex('2de9f04f8fb00c46'), 'the panel paint: push.w {r4-r11, lr}; sub sp, #0x3c; mov r4, r1'),
    (0x2808ea38, bytes.fromhex('30b5 1446 85b0'), "the rect draw: push {r4, r5, lr}; mov r4, r2; sub sp, #0x14"),
    (0x2808ea60, bytes.fromhex('637d 002b'), "... if shown: ldrb r3, [r4, #0x15]; cmp r3, #0"),
    (0x2808ee28, bytes.fromhex('20b1 0022 0123 0262'), 'DIRTY: cbz r0; movs r2, #0; movs r3, #1; str r2, [r0, #0x20]'),
    (0x2808ee38, bytes.fromhex('0148c7f0d1bc'), 'WLOCK'),
    (0x2808ee44, bytes.fromhex('0148c7f0d7bd'), 'WUNLOCK'),
    (0x2808a060, bytes.fromhex('70b50e4e05463046'), 'the redraw request (push {r4-r6, lr}; ldr r6; mov r5, r0; mov r0, r6)'),
    (0x2808a0a4, struct.pack('<I', 0x281752f0), "the redraw request's second flag, ..."),
    (0x2808a008, struct.pack('<I', 0x281752f0), "... the render task's for ..."),
    (0x28089fe8, struct.pack('<I', 0x281739e0), '... panel list'),
    (0x28156d10, bytes.fromhex('5ff800f0') + struct.pack('<I', 0x10009bcd), 'CLOCK: ldr.w pc, [pc, #-0], the µs clock'),
    (0x280dd5b6, tc.bl(0x280dd5b6, 0x28156d10), "the beat task's clock read after its sleep"),
    (0x28150828, bytes.fromhex('b0f5bf7f'), 'GET_VALUE'),
)
CODE_TOP = tu.CODE_TOP - tu.ROOM                # under the tuner's window
ROOM = 0xa00                                    # the module's window below CODE_TOP
GR_PANEL = CODE_TOP - ROOM - 0x18               # patch_floor_gr's paint entry, then the address of its gr_covered: under this window
ROOM_MD5 = '127fc6a9cb09adad53852fa2afa9bad6'   # its stock bytes (Entry 2's, as the copy has them)
SHARED = ('bl_colour', 'bl_tempo_rate', 'bl_get', 'bl_rates', 'bl_schemes', 'bl_shade', 'bl_mix', 'bl_hue', 'bl_level', 'bl_spark', 'bl_beat', 'bl_fall', 'bl_fall2', 'bl_sine')  # the Stomp's


def bl_target(at, word):
    """The target of the Thumb-2 bl encoded in word (4 bytes) at address at."""
    h1, h2 = struct.unpack('<2H', word)
    s = h1 >> 10 & 1
    i1, i2 = 1 ^ (h2 >> 13 & 1) ^ s, 1 ^ (h2 >> 11 & 1) ^ s
    off = s << 24 | i1 << 23 | i2 << 22 | (h1 & 0x3ff) << 12 | (h2 & 0x7ff) << 1
    return at + 4 + off - (s << 25)


def blocks(path):
    """{label: its lines} of the Stomp's shared blocks in the source at path: from the label to the next blank line or
    alignment directive (the Stomp's bl_sine is followed by Thick's buffers with no blank line between)."""
    lines = open(path).read().split('\n')
    out = {}
    for label in SHARED:
        k = next(i for i, ln in enumerate(lines) if ln.startswith(label + ':'))
        end = next((i for i in range(k, len(lines)) if not lines[i].strip() or lines[i].startswith(('.balign', '.align'))),
                   len(lines))
        out[label] = lines[k:end]
    return out


def put_labels(rd, put, settings, who):
    """Write the labels of settings (SETTINGS), which the stock image has empty."""
    for sid, label, *_ in settings:
        assert len(label) < LABEL_LEN, sid
        for table in LABELS:
            if rd(table + LABEL_LEN * sid, LABEL_LEN) != bytes(LABEL_LEN):
                raise SystemExit(f'{who}: setting {sid} has a label')
            put(table + LABEL_LEN * sid, label.ljust(LABEL_LEN, b'\0'))


def module(covered=0):
    """(code, symbols); with covered, the address of the GR Meter's gr_covered, the line holds still while that is nonzero."""
    return assemble_at(SRC, 'GR_COVERED', covered) if covered else m4asm.assemble_module(SRC)


def patch(l6ia_bytes, log=print):
    """The image with Breathing Line in Entry 0 (and nothing else)."""
    e0 = bytearray(kp.get_entry_swapped(l6ia_bytes, 0))

    def rd(va, n):
        at = offset(e0, va, n)
        return bytes(e0[at:at + n])

    def put(va, new):
        at = offset(e0, va, len(new))
        e0[at:at + len(new)] = new
    for va, want, what in STOCK:
        if rd(va, len(want)) != want:
            raise SystemExit(f'patch_floor_breathing_line.py: {va:#x} ({what}) is not stock: {rd(va, len(want)).hex()}')
    for site, call in ((0x280cc8fa, 0x2808ea38), (0x280cc904, 0x2808ea38), (0x280cc868, 0x2808ea08), (0x280cc872, 0x2808ea08)):
        if rd(site, 4) != tc.bl(site, call):
            raise SystemExit(f'patch_floor_breathing_line.py: {site:#x} is not the panel paint\'s bl {call:#x}')
    site = rd(PAINT_SITE, 4)
    if rd(PAINT_SITE - 4, 4) != PAINT_BEFORE or site[1] & 0xf8 != 0xf0 or site[3] & 0xd0 != 0xd0:
        raise SystemExit(f"patch_floor_breathing_line.py: {PAINT_SITE:#x} is not the panel paint's call: "
                         f"{rd(PAINT_SITE - 4, 8).hex()}")
    before_paint = bl_target(PAINT_SITE, site)
    if before_paint != PANEL_PAINT:
        log(f'[i] patch_floor_breathing_line.py: {PAINT_SITE:#x} calls {before_paint:#x}, not the panel paint: chained after it')
    tick = rd(SLEEP_SITE, 4)
    if rd(SLEEP_SITE - 4, 4) != SLEEP_ARG or tick[1] & 0xf8 != 0xf0 or tick[3] & 0xd0 != 0xd0:
        raise SystemExit(f"patch_floor_breathing_line.py: {SLEEP_SITE:#x} is not the beat task's sleep: "
                         f"{rd(SLEEP_SITE - 4, 8).hex()}")
    before_tick = bl_target(SLEEP_SITE, tick)
    put_labels(rd, put, SETTINGS, 'patch_floor_breathing_line.py')
    if hashlib.md5(rd(CODE_TOP - ROOM, ROOM)).hexdigest() != ROOM_MD5:
        raise SystemExit(f'patch_floor_breathing_line.py: {CODE_TOP - ROOM:#x}..{CODE_TOP:#x} in the Entry 2 copy is in use')
    if blocks(SRC) != blocks(STOMP_SRC):
        raise SystemExit('patch_floor_breathing_line.py: the shared blocks differ from the Stomp\'s src/m4/breathing_line.s')

    covered = struct.unpack('<I', rd(GR_PANEL + 8, 4))[0] if before_paint == GR_PANEL else 0
    code, sym = module(covered)
    code = bytearray(code)
    assert len(code) <= ROOM
    struct.pack_into('<2I', code, sym['bl_else_tick'], before_tick | 1, before_paint | 1)
    va = (CODE_TOP - len(code)) & ~3
    put(va, bytes(code))
    put(SLEEP_SITE, tc.bl(SLEEP_SITE, va + sym['bl_tick']))
    put(PAINT_SITE, tc.bl(PAINT_SITE, va + sym['bl_paint']))
    log(f'[+] Helix Floor: Breathing Line (Global Settings {", ".join(str(s[0]) for s in SETTINGS)}), {len(code)} B of M4 code at '
        f'{va:#x}; tick after {"the sleep" if before_tick == bpm.SLEEP else hex(before_tick)}' + (', still while the GR Meter covers it' if covered else ''))
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
