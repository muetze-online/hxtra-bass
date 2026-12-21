#!/usr/bin/env python3
"""patch_floor_preset_color.py - Preset LED Color on the Helix Floor (floor_overlay feature preset_color): Global Settings > HXtra >
"Preset LED / Color" picks the colour of the current preset's ring in Preset footswitch mode from the stock footswitch palette
(Red .. White), as the HX Stomp's tools/features/preset_color.py does with its Preset LED Color. Default Red, the stock colour.

Not ported (yet): the Stomp's This Preset, a colour of the preset's own kept in its file (key 0x65 through the preset-key
machinery, src/m4/preset_keys.s) and the other presets of the bank dimmed in theirs: the Floor's save, TOC and load sites and the
file reads for the bank's other presets are not placed yet (Entwicklungsweg Floor § Image I). The Stomp's switch icons have no
counterpart: the Floor's Home screen shows no footswitches.

The stock preset LEDs function 0x280b3970 (eleven callers: preset load, bank and mode changes) lights the current preset's ring,
then in a loop over the bank's switches gives each ring the red (LED_COLOUR(led, *RED), SITE) and turns every other one off. That
bl goes to src/m4/floor/floor_preset_color.s pc_led, which gives the current one (r8 == r10 in the stock loop) the setting's
colour. A setting changed in Global Settings shows when the Home view paints again (pc_paint, chained on the home view's paint
pointer like the GR Meter's), as long as the ring still shows the colour lit (Snapshot and Stomp mode light it their own way).
The module sits in the unused Entry 2 copy under Label Color's parameter window (patch_floor_label_color.PARAM_ROOM).

The setting is the spare main-store ID 123 (no stock reader, empty labels; its stock limits case is its own, a float). Its range,
default and value texts come from Global Settings > HXtra's table (patch_floor_menu INTS), so the feature goes before menu, which
reads its label, and before label_color, which colours it Teal.
Checked 2026-12-21: tests/test_floor_preset_color.py (emulator, on the built image). Not yet run on a unit."""
import hashlib
import os
import struct

import kit_patch_amp as kp
import l6ia
import m4asm
import patch_floor_tap_color as tc
from features import tap_color as stomp
from patch_floor_mirror import offset

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src', 'm4', 'floor', 'floor_preset_color.s')

COLOURS = tuple(n.encode() for n in ('Red', 'Dark Orange', 'Light Orange', 'Yellow', 'Green', 'Turquoise', 'Blue', 'Violet',
                                     'Pink', 'White'))     # the stock palette's names, as Tap LED Color's
SETTINGS = (                                    # (ID, label, values, default), as patch_floor_breathing_line.SETTINGS
    (123, b'Preset LED\nColor', COLOURS, 0),
)

# Device block: Helix Floor 3.80.0, Entry 0
FN = 0x280b3970                                 # the preset LEDs function (view)
SITE, SITE_BEFORE = 0x280b39d8, bytes.fromhex('59462046')    # bl LED_COLOUR after mov r1, r11 (the red); mov r0, r4 (the ring)
RED_LIT, RED_PTR = 0x280b3a60, 0x280b927c       # the function's literal: the address of the red word
LED_COLOUR, RED_VALUE = tc.LED_COLOUR, tc.RED_VALUE
LED_STATE, LED_STATE_LIT = 0x281751c0, 0x2808a1c8   # the LED driver's state, as LED_COLOUR's literal names it
PALETTE = 0x2808ae40                            # the LED driver's (lit, dim) colour pairs, ten of them in its own order
PAINT_LIT = 0x2809372c                          # the home view's paint, as the boot registers it (patch_floor_dsp_meter.PAINT_LIT)
CODE_TOP = 0x28079a60                           # under Label Color's parameter window (patch_floor_menu.CODE_TOP - ROOM - 
                                                # patch_floor_label_color.PARAM_ROOM; menu imports this module, so a number)
ROOM = 0x600                                    # the module's window below CODE_TOP
ROOM_MD5 = 'a55ef3b20406dc918ceec2d1b51fae4c'   # its stock bytes (Entry 2's, as the copy has them)


def patch(l6ia_bytes, log=print):
    """The image with Preset LED Color in Entry 0 (and nothing else)."""
    e0 = bytearray(kp.get_entry_swapped(l6ia_bytes, 0))

    def rd(va, n):
        at = offset(e0, va, n)
        return bytes(e0[at:at + n])

    def put(va, new):
        at = offset(e0, va, len(new))
        e0[at:at + len(new)] = new

    def u32(va):
        return struct.unpack('<I', rd(va, 4))[0]
    if rd(SITE - 4, 4) != SITE_BEFORE or rd(SITE, 4) != tc.bl(SITE, LED_COLOUR):
        raise SystemExit(f'patch_floor_preset_color.py: {SITE:#x} is not the preset LEDs\' colour call: {rd(SITE - 4, 8).hex()}')
    if u32(RED_LIT) != RED_PTR or u32(RED_PTR) != RED_VALUE:
        raise SystemExit(f'patch_floor_preset_color.py: the preset LEDs function does not load the stock red ({RED_LIT:#x})')
    if u32(LED_STATE_LIT) != LED_STATE:
        raise SystemExit(f'patch_floor_preset_color.py: the LED driver\'s state is not at {LED_STATE:#x}')
    pairs = struct.unpack('<20I', rd(PALETTE, 80))
    if set(pairs[0::2]) != set(stomp.LEDS):
        raise SystemExit(f'patch_floor_preset_color.py: {PALETTE:#x} is not the stock palette')
    for sid, label, *_ in SETTINGS:
        for table in tc.LABELS:
            if rd(table + tc.LABEL_LEN * sid, tc.LABEL_LEN) != bytes(tc.LABEL_LEN) or len(label) >= tc.LABEL_LEN:
                raise SystemExit(f'patch_floor_preset_color.py: setting {sid} has a label')
    before = u32(PAINT_LIT)
    if not before & 1:
        raise SystemExit(f"patch_floor_preset_color.py: the Home view's paint is no code address: {before:#x}")
    if hashlib.md5(rd(CODE_TOP - ROOM, ROOM)).hexdigest() != ROOM_MD5:
        raise SystemExit(f'patch_floor_preset_color.py: {CODE_TOP - ROOM:#x}..{CODE_TOP:#x} in the Entry 2 copy is in use')

    code, sym = m4asm.assemble_module(SRC)
    code = bytearray(code)
    assert len(code) <= ROOM and sym['pc_end'] - sym['pc_leds'] == 4 * len(stomp.LEDS) == 4 * len(COLOURS)
    struct.pack_into(f'<{len(stomp.LEDS)}I', code, sym['pc_leds'], *stomp.LEDS)
    struct.pack_into('<I', code, sym['pc_else'], before)
    va = (CODE_TOP - len(code)) & ~3
    put(va, bytes(code))
    put(SITE, tc.bl(SITE, va + sym['pc_led']))
    put(PAINT_LIT, struct.pack('<I', (va + sym['pc_paint']) | 1))
    for sid, label, *_ in SETTINGS:
        for table in tc.LABELS:
            put(table + tc.LABEL_LEN * sid, label.ljust(tc.LABEL_LEN, b'\0'))
    log(f'[+] Helix Floor: Preset LED Color (Global Setting {SETTINGS[0][0]}), {len(code)} B of M4 code at {va:#x}; '
        f'Home paint after {before:#x}')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
