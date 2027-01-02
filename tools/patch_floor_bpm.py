#!/usr/bin/env python3
"""patch_floor_bpm.py - BPM Display on the Helix Floor's Home screen (floor_overlay feature bpm), the HX Stomp's tools/features/bpm.py:
the tempo as a whole BPM under the preset number, and a dot left or right of it, lit while the TAP footswitch's ring is, red on a tap.
Global Settings > Displays, "BPM / Font Size" to "BPM / Dot Position", virtual settings (patch_floor_virtual) with the Stomp's choices and defaults:
  Font Size     XL, L, M, S, Off; default L. The firmware's own fonts: 23 bold and light (50 px high), 13 bold (30), 10 regular (23).
                Their numbers are the boot's order (FONT_NAMES), which is not the image store's: 2 is 23 bold, 3 is 13 light
  Color         White, Gray, Red, Orange, Yellow, Green, Cyan, Blue, Purple, Tempo (the TAP ring's: Tap LED Color's, the stock red, the
                external clock's blue, Rainbow's steps); default White
  Dot Position  Left, Right, Off; default Left. 30 px, dark grey between the beats
With an external clock " X" follows the number, except in XL, whose font has digits only. While path 1 is split or has a second input, its
upper row's input icon reaches up to the text's place (y 72): the text is then S and the dot 14 px.

What the Floor has of its own: the TAP scribble strip shows the BPM (Displays > Tempo BPM Display, 126: Temporary or Persistent;
0x280b3e58 draws it), and the tempo panel; the Home screen shows no tempo (its paint 0x280d6be8 and the view's code read no tempo
setting and call no tempo getter).

How (src/m4/floor/floor_bpm.s): the beat task 0x280dd590 sleeps 1 ms a round; that call (SLEEP_SITE) goes to bpm_tick, which
sleeps and then packs what the settings, the tempo, the clock and the beat ask for into two words, and on a change while the home view
is the active screen asks the render task for a repaint of the view list the home view is in (0x2808a060(1, 0), as the view's own
refresh 0x280d5ef4 does; the Stomp's (0, 1) is the other list on the Floor). The beat is the ring's light, or a beat of our own
while Tap Tempo LED (26) is Off and the stock does not blink it. The boot registers the home view's paint from PAINT_LIT: it points at
bpm_paint, which wipes what the last paint drew of ours (one box for both
framebuffers: the render task copies each painted one into the other), runs the paint that was there (the DSP meter's dm_paint, else the stock one;
bpm_else), then draws the dot, and the text by the firmware's own text function. The tempo is read as the stock code picks it: Global BPM (15) when
Tempo Select (14) is Global, else Preset BPM (16); GET_VALUE gives an external clock's tempo for both. Ring colours map to the
screen's through the pairs of tools/features/tap_color.py (LEDS and TEXTS, rainbow()), the build writes them.

Before 2026-12-24 the feature had one setting, the spare ID 130 (Off, Small, Large), now a container (floor_setting_ids). After dsp_meter (paint). The
module sits in the unused Entry 2 copy right under Tap LED Color's window (a bl's reach from the beat task), the colour pairs behind segment 0 or in the Unbound base's hole (add_code).
Checked 2026-12-24: tests/test_floor_bpm.py (emulator, on the built images of both bases). On a unit 2026-12-28 (NAM base, started
from RAM): path 1's input icon stays whole on a change from no split to a split path 1, in XL, L and M."""
import hashlib
import os
import struct

import kit_patch_amp as kp
import l6ia
import m4asm
import patch_floor_dsp_meter as dm
import patch_floor_tap_color as tc
import patch_floor_virtual as vs
from features import tap_color as stomp
from patch_floor_mirror import add_code, assemble, offset

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src', 'm4', 'floor', 'floor_bpm.s')

# Device block: Helix Floor 3.80.0, Entry 0
PAINT_LIT, PAINT = dm.PAINT_LIT, dm.PAINT       # the home view's paint, as the boot registers it
SLEEP_SITE, SLEEP = 0x280dd5b2, 0x28156af0      # the beat task's bl to its 1 ms sleep, after mov.w r0, #1000
SLEEP_ARG = bytes.fromhex('4ff47a70')           # mov.w r0, #1000
FONT_NAMES = (0x2808b100, 0x2808b108, 0x2808b10c, 0x2808b110, 0x2808b114)      # the boot's (0x2808afc0) literals: font number -> its name
STOCK = (                                       # what the module reads or calls, by the literals and first bytes that show it
    (0x2808a1c8, struct.pack('<I', 0x281751c0), "LED_COLOUR's LED records (12 B each; colour at +8)"),
    (0x2808a254, struct.pack('<I', 0x281751c0), "LED_ONOFF's LED records (the mode at +1: 1 off, 2 on)"),
    (0x2808a1e0, bytes.fromhex('0446'), 'LED_ONOFF (mov r4, r0)'),
    (0x280dd698, struct.pack('<I', 0x281b9b40), "the beat task's flag for a blinking ring"),
    (0x280dda44, struct.pack('<I', 0x281b9b40), 'the tap function sets it, unless Tap Tempo LED is Off'),
    (0x280dda1c, struct.pack('<I', 0x281b9f70), "the tap function's time of the last tap"),
    (0x280dd5b6, tc.bl(0x280dd5b6, 0x28156d10), "the beat task's clock"),
    (0x2809305c, bytes.fromhex('014b18787047'), 'EXTERNAL (ldr r3; ldrb r0, [r3]; bx lr)'),
    (0x2808c760, bytes.fromhex('82b02de9f04f2ded028b'), 'TEXT'),
    (0x2808c4d0, bytes.fromhex('2de9f04f05460026'), 'TEXT_SIZE'),
    (FONT_NAMES[0], struct.pack('<I', 0x2808af78), "the boot's name of font 0, 10_regularFont"),
    (FONT_NAMES[1], struct.pack('<I', 0x2808af88), 'font 1, 13_boldFont'),
    (FONT_NAMES[2], struct.pack('<I', 0x2808af94), 'font 2, 23_boldFont'),
    (FONT_NAMES[4], struct.pack('<I', 0x2808afb0), 'font 4, 23_lightFont'),
    (0x280928a4, bytes.fromhex('00487047'), 'LAYOUT (ldr r0; bx lr)'),
    (0x280d1ab4, bytes.fromhex('01299abf401890f82500'), "the layout's split paths, +0x25"),
    (0x280d1ac4, bytes.fromhex('01299abf401890f82700'), "the layout's second inputs, +0x27"),
    (0x2808a060, bytes.fromhex('70b50e4e05463046'), 'the redraw request (push {r4-r6, lr}; ldr r6; mov r5, r0; mov r0, r6)'),
    (0x2808a0a0, struct.pack('<I', 0x28175304), "the redraw request's first flag"),
    (0x2808a00c, struct.pack('<I', 0x28175304), "the render task's flag for ..."),
    (0x28089fec, struct.pack('<I', 0x28175908), '... the view list (the home view node)'),
    (0x28150828, bytes.fromhex('b0f5bf7f'), 'GET_VALUE'),
)
CODE_TOP = tc.CODE_TOP - tc.ROOM                # under Tap LED Color's window
ROOM = 0x600                                    # the module's window below CODE_TOP
ROOM_MD5 = '358b1c1be8f50b30014a8972bd707fdc'   # its stock bytes (Entry 2's, as the copy has them)
PAIRS = 52


def pairs():
    """[(ring colour 0xBBGGRR, screen colour 0xRRGGBB)]: the palette's, then Rainbow's steps (tap_color.py)."""
    out = list(zip(stomp.LEDS, stomp.TEXTS)) + list(stomp.rainbow())
    assert len(out) == PAIRS
    return out


def module():
    """The module's bytes and symbols, before the build's words."""
    return assemble(SRC, vs.head('bpm.font', 'bpm.color', 'bpm.dot'))


def patch(l6ia_bytes, log=print):
    """The image with BPM Display in Entry 0 (and nothing else)."""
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
    before_paint = struct.unpack('<I', rd(PAINT_LIT, 4))[0]
    if before_paint != PAINT:                   # the DSP meter's dm_paint: its module's bytes there
        dm_code, dm_sym = m4asm.assemble_module(dm.SRC)
        dm_code = dm.hxtras(dm_code, dm_sym)
        at = (before_paint & ~1) - dm_sym['dm_paint']
        if not before_paint & 1 or rd(at, len(dm_code)) != dm_code:
            raise SystemExit(f"patch_floor_bpm.py: the home view's paint is neither stock nor the DSP meter's: {before_paint:#x}")
    if hashlib.md5(rd(CODE_TOP - ROOM, ROOM)).hexdigest() != ROOM_MD5:
        raise SystemExit(f'patch_floor_bpm.py: {CODE_TOP - ROOM:#x}..{CODE_TOP:#x} in the Entry 2 copy is in use')

    code, sym = module()
    code = bytearray(code)
    assert len(code) <= ROOM
    out, table = add_code(bytes(e0), struct.pack(f'<{2 * PAIRS}I', *[w for p in pairs() for w in p]))
    e0 = bytearray(out)
    struct.pack_into('<I', code, sym['bpm_pairs'], table)
    struct.pack_into('<I', code, sym['bpm_else'], before_paint)
    va = (CODE_TOP - len(code)) & ~3
    put(va, bytes(code))
    put(SLEEP_SITE, tc.bl(SLEEP_SITE, va + sym['bpm_tick']))
    put(PAINT_LIT, struct.pack('<I', (va + sym['bpm_paint']) | 1))
    log(f'[+] Helix Floor: BPM Display on Home, {len(code)} B of M4 code at {va:#x}; paint after '
        f'{"the stock" if before_paint == PAINT else "the DSP meter"}\'s')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
