#!/usr/bin/env python3
"""patch_floor_breathing_line.py - Breathing Line on the Helix Floor (floor_overlay feature breathing_line): the Home screen's
divider animated, as the HX Stomp's tools/features/breathing_line.py animates its own. Global Settings > Preferences page 2 >
"Breathing / Line": Off (the default), Breathe, Cylon, Comet, Heart, Sparkle, Rainbow.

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

The Stomp's three settings (Color, Type, Speed) become one, as Preferences page 2 has one place left after Auto-Gain and the
DSP meter (Displays is full after Tap LED Color and Home Screen BPM): the colour is the thumb's, the selected block's, as
muetze wants the line in it; Rainbow is the Stomp's Steady in its Rainbow colours (Steady in the block's colour would be the
stock line); the speed is the Stomp's default (4 s a cycle; Tempo is left out: the TAP ring shows the tempo).

The setting is the spare main-store ID 131 (HX Unbound Floor FINDINGS: no stock reader, empty labels; stock limits int 0..9,
default 9, a case of its own). Its limits: the switch entry goes to the case of ID 101 (int 0..6, default 0; LIMIT_CASE), no
code changes. Its row takes the first empty place of Preferences page 2; its value text goes before the others: TEXT_FN's jump
goes to bl_text, which goes on to what was there through bl_else_text. So the feature goes after auto_gain, dsp_meter,
tap_color, bpm and tuner and before label_color, which colours its label Teal. The module sits in the unused Entry 2 copy right
under the tuner's window.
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
from patch_floor_mirror import assemble, jump, offset

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src', 'm4', 'floor', 'floor_breathing_line.s')
STOMP_SRC = os.path.join(ROOT, 'src', 'm4', 'breathing_line.s')

# Device block: Helix Floor 3.80.0, Entry 0
ID, LABEL = 131, b'Breathing\nLine'
NAMES = (b'Off', b'Breathe', b'Cylon', b'Comet', b'Heart', b'Sparkle', b'Rainbow')
LABELS, LABEL_LEN = tc.LABELS, tc.LABEL_LEN     # long and short labels, IDs 0..0x88
PAGE2, EMPTY = 0x280c3e98, 0x17e                # Preferences page 2's six IDs (u16)
PAGE2_STOCK = (127, 136)
TBH = tc.LIMITS_TBH + 2 * (ID - tc.LIMITS_FIRST)    # the limits switch's entry for ID
LIMIT_OWN = 0x2814f0ba                          # its stock case: movs r3, #2 (int); movs r2, #9; b (value, default and max 9)
LIMIT_OWN_STOCK = bytes.fromhex('0223 0922 0ce7')
LIMIT_CASE = 0x2814f07e                         # ID 101's: movs r3, #2 (int); movs r2, #0 (value, default); movs r1, #6 (max); b
LIMIT_CASE_STOCK = bytes.fromhex('0223 0022 0621 25e6')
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
    (0x280941c8, bytes.fromhex('97b0'), "the value-text function after its first 8 bytes (TEXT_REST: sub sp, #0x5c)"),
)
TEXT_FN, TEXT_STOCK = tc.TEXT_FN, tc.TEXT_STOCK
CODE_TOP = tu.CODE_TOP - tu.ROOM                # under the tuner's window
ROOM = 0x700                                    # the module's window below CODE_TOP
GR_PANEL = CODE_TOP - ROOM - 0x18               # patch_floor_gr's paint entry, then the address of its shown word: under this window
ROOM_MD5 = '4b578016be5064d7beb81157bbd78a35'   # its stock bytes (Entry 2's, as the copy has them)
SHARED = ('bl_shade', 'bl_mix', 'bl_hue', 'bl_level', 'bl_spark', 'bl_beat', 'bl_fall', 'bl_fall2', 'bl_sine')  # the Stomp's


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


def module(shown=0):
    """(code, symbols); with shown, the address of the GR Meter's shown word, the line holds still while that is nonzero."""
    return assemble(SRC, f'.equ GR_SHOWN, {shown:#x}\n') if shown else m4asm.assemble_module(SRC)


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
    tbh = struct.unpack('<H', rd(TBH, 2))[0]
    if (tc.LIMITS_TBH + 2 * tbh != LIMIT_OWN or rd(LIMIT_OWN, 6) != LIMIT_OWN_STOCK or bpm.limit_ids(rd, LIMIT_OWN) != [ID]
            or rd(LIMIT_CASE, 8) != LIMIT_CASE_STOCK or bpm.limit_ids(rd, LIMIT_CASE) != [101]):
        raise SystemExit(f'patch_floor_breathing_line.py: the limits switch is not stock for {ID} and 101')
    page = list(struct.unpack('<6H', rd(PAGE2, 12)))
    if tuple(page[:2]) != PAGE2_STOCK or EMPTY not in page or ID in page:
        raise SystemExit(f'patch_floor_breathing_line.py: Preferences page 2 is {page}')
    for table in LABELS:
        if rd(table + LABEL_LEN * ID, LABEL_LEN) != bytes(LABEL_LEN) or len(LABEL) >= LABEL_LEN:
            raise SystemExit(f'patch_floor_breathing_line.py: setting {ID} has a label')
    text = rd(TEXT_FN, 8)
    if text == TEXT_STOCK:
        before_text = 0
    elif text[:4] == jump(0)[:4]:               # another feature's value texts (tu_text, bpm_text, tc_text, ag_text, dm_text)
        before_text = struct.unpack('<I', text[4:])[0]
    else:
        raise SystemExit(f'patch_floor_breathing_line.py: the value-text function is neither stock nor a jump: {text.hex()}')
    if hashlib.md5(rd(CODE_TOP - ROOM, ROOM)).hexdigest() != ROOM_MD5:
        raise SystemExit(f'patch_floor_breathing_line.py: {CODE_TOP - ROOM:#x}..{CODE_TOP:#x} in the Entry 2 copy is in use')
    if blocks(SRC) != blocks(STOMP_SRC):
        raise SystemExit('patch_floor_breathing_line.py: the shared blocks differ from the Stomp\'s src/m4/breathing_line.s')

    shown = struct.unpack('<I', rd(GR_PANEL + 8, 4))[0] if before_paint == GR_PANEL else 0
    code, sym = module(shown)
    code = bytearray(code)
    assert len(code) <= ROOM
    struct.pack_into('<3I', code, sym['bl_else_tick'], before_tick | 1, before_paint | 1, before_text)
    va = (CODE_TOP - len(code)) & ~3
    put(va, bytes(code))
    put(SLEEP_SITE, tc.bl(SLEEP_SITE, va + sym['bl_tick']))
    put(PAINT_SITE, tc.bl(PAINT_SITE, va + sym['bl_paint']))
    put(TBH, struct.pack('<H', (LIMIT_CASE - tc.LIMITS_TBH) // 2))
    for table in LABELS:
        put(table + LABEL_LEN * ID, LABEL.ljust(LABEL_LEN, b'\0'))
    k = page.index(EMPTY)
    put(PAGE2 + 2 * k, struct.pack('<H', ID))
    put(TEXT_FN, jump(va + sym['bl_text']))
    log(f'[+] Helix Floor: Breathing Line (Global Setting {ID}, Preferences page 2, place {k + 1}, '
        f'{"/".join(n.decode() for n in NAMES)}), {len(code)} B of M4 code at {va:#x}; tick after '
        f'{"the sleep" if before_tick == bpm.SLEEP else hex(before_tick)}, value text '
        f'{"before " + hex(before_text) if before_text else "jump"}' + (', still while the GR Meter shows' if shown else ''))
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
