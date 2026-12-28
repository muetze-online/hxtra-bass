#!/usr/bin/env python3
"""patch_floor_preset_color.py - Preset LED Color on the Helix Floor (floor_overlay feature preset_color), as the HX Stomp's
tools/features/preset_color.py: in Preset footswitch mode each preset's ring in its colour from the stock footswitch palette (Red ..
White). Global Settings > LoXtra > This Preset gives the current preset a colour of its own, kept in its file as key 0x65: lit
while the preset is selected, dimmed while another one of the bank is. A preset without one (None) is lit in Preset LED Color's
colour (default Red, the stock colour) and off while not selected, as stock. The Stomp's switch icons have no counterpart: the
Floor's Home screen shows no footswitches.

The stock preset LEDs function 0x280b3970 (eleven callers: preset load, bank and mode changes) lights the current preset's ring,
then in a loop over the bank's switches (r5 the switch's preset slot) gives each ring the red (LED_COLOUR(led, *RED), SITE) and
turns every other one off (LED_MODE(led, 0), OFF_SITE). Those bls go to src/m4/floor/floor_preset_color.s pc_led, which gives the
current one (r8 == r10 in the stock loop) its colour, and pc_off, which keeps a coloured preset's ring on in its dim colour, read
from the last 8 bytes of that preset's file (the Stomp's preset_colour_of: the file key is the last a save writes). A setting
changed in Global Settings shows when the Home view paints again (pc_paint, chained on the home view's paint pointer like the GR
Meter's), as long as the ring still shows the colour lit (Snapshot and Stomp mode light it their own way).

The key goes through the Stomp's preset-key engine src/m4/preset_keys.s, on the Floor's sites (KEY_CALLS): the save's two
serializers (by a flag byte, A with four arguments, B with two; both count their keys as PRESET_FLAG(PRESET(), 2) + 9), its second
TOC write, the load's read of section 10 and HX Edit's set edit buffer (its call of the snapshot parser). Not hooked, as on the
Stomp: the save's second, short map (0x28106c54) and HX Edit's export (0x280f3b1e, 0x280f3c1a), so HX Edit loses the key.
Both modules sit in the unused Entry 2 copy under Label Color's parameter window (patch_floor_label_color.PARAM_ROOM).

The settings are the spare main-store IDs 123 and 124 (no stock reader, empty labels; their stock limits cases are their own,
floats). Their ranges, defaults and value texts come from Global Settings > LoXtra's table (patch_floor_menu INTS), so the feature
goes before menu, which reads their labels, and before label_color, which colours them Teal. This Preset is a store record like
the others: the key's finder sets it on every load (None for a file without the key), the writer saves it with the preset.
Checked 2026-12-21: tests/test_floor_preset_color.py (emulator, on the built image). Not yet run on a unit."""
import hashlib
import os
import struct
import tempfile
import types

import kit_patch_amp as kp
import l6ia
import m4asm
import patch_floor_tap_color as tc
import patch_menu as pm
from features import tap_color as stomp
from patch_floor_mirror import offset

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src', 'm4', 'floor', 'floor_preset_color.s')
ENGINE = os.path.join(ROOT, 'src', 'm4', 'preset_keys.s')

COLOURS = tuple(n.encode() for n in ('Red', 'Dark Orange', 'Light Orange', 'Yellow', 'Green', 'Turquoise', 'Blue', 'Violet',
                                     'Pink', 'White'))     # the stock palette's names, as Tap LED Color's
SETTINGS = (                                    # (ID, label, values, default), as patch_floor_breathing_line.SETTINGS
    (123, b'Preset LED\nColor', COLOURS, 0),
    (124, b'This\nPreset', (b'None',) + COLOURS, 0),
)

# Device block: Helix Floor 3.80.0, Entry 0
FN = 0x280b3970                                 # the preset LEDs function (view)
SITE, SITE_BEFORE = 0x280b39d8, bytes.fromhex('59462046')    # bl LED_COLOUR after mov r1, r11 (the red); mov r0, r4 (the ring)
OFF_SITE, OFF_BEFORE = 0x280b39e6, bytes.fromhex('20461ad0')   # bl LED_MODE (led, 0) after mov r0, r4; beq (the current one)
LED_MODE = 0x2808a1d8
PRESET_KEY = 0x65                               # the Stomp's (features.preset_color.PRESET_KEY)
KEY_CALLS = (       # (site, its stock target, the engine's handler): the preset file's save, load and HX Edit's set edit buffer
    (0x28106bc6, 0x280fdc74, 'pk_serialize'),   # serializer A (stream, toc, *0x28106c30, 1), when the flag byte is set
    (0x28106c00, 0x280fdb94, 'pk_serialize_b'), # serializer B (stream, toc), when it is not
    (0x28106bde, 0x280fda64, 'pk_toc'),         # the second TOC write, after the seek back: the map's count follows it
    (0x280fe544, 0x28103abc, 'pk_section'),     # the load's read of section 10 (handle, 10, 0, buffer, max 0x5000 on the stack)
    (0x280fe13e, 0x280dc8e4, 'pk_buffer'),      # set edit buffer's snapshot parser (manager, data + toc[9], length - toc[9], 0)
)
PRESET, PRESET_FLAG, PRESET_FLAG_ARG = 0x28114a1c, 0x2813818c, 2    # the serializers' key count: PRESET_FLAG(PRESET(), 2) + 9
RED_LIT, RED_PTR = 0x280b3a60, 0x280b927c       # the function's literal: the address of the red word
LED_COLOUR, RED_VALUE = tc.LED_COLOUR, tc.RED_VALUE
LED_STATE, LED_STATE_LIT = 0x281751c0, 0x2808a1c8   # the LED driver's state, as LED_COLOUR's literal names it
PALETTE = 0x2808ae40                            # the LED driver's (lit, dim) colour pairs, ten of them in its own order
PAINT_LIT = 0x2809372c                          # the home view's paint, as the boot registers it (patch_floor_dsp_meter.PAINT_LIT)
CODE_TOP = 0x28079a60                           # under Label Color's parameter window (patch_floor_menu.CODE_TOP - ROOM - 
                                                # patch_floor_label_color.PARAM_ROOM; menu imports this module, so a number)
ROOM = 0x600                                    # the module's window below CODE_TOP
ROOM_MD5 = 'a55ef3b20406dc918ceec2d1b51fae4c'   # its stock bytes (Entry 2's, as the copy has them)


def engine_inc(writer, finder):
    """preset_keys.inc for src/m4/preset_keys.s on the Floor's sites, with key 0x65's writer and finder (Thumb addresses)."""
    layout = types.SimpleNamespace(preset_calls=tuple((0, KEY_CALLS[i][1], '') for i in (0, 2, 3)), preset_get=PRESET,
                                   preset_flag=PRESET_FLAG, preset_buffer=(0, KEY_CALLS[4][1], ''))
    return (pm.preset_keys_inc({PRESET_KEY: ('preset_color', writer, finder)}, layout) +
            f'.equ SERIALIZE_B, {KEY_CALLS[1][1] | 1:#x}\n.equ PRESET_FLAG_ARG, {PRESET_FLAG_ARG}\n')


def engine(writer, finder):
    """(code, symbols) of the preset-key engine with key 0x65's writer and finder."""
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, 'preset_keys.inc'), 'w') as f:
            f.write(engine_inc(writer, finder))
        code, sym = m4asm.assemble_module(ENGINE, [d])
    return bytes(code), sym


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

    for site, target, _ in KEY_CALLS:
        if rd(site, 4) != tc.bl(site, target):
            raise SystemExit(f'patch_floor_preset_color.py: {site:#x} is not the stock call of {target:#x}: {rd(site, 4).hex()}')
    if rd(OFF_SITE - 4, 4) != OFF_BEFORE or rd(OFF_SITE, 4) != tc.bl(OFF_SITE, LED_MODE):
        raise SystemExit(f'patch_floor_preset_color.py: {OFF_SITE:#x} is not the preset LEDs\' off call: {rd(OFF_SITE - 4, 8).hex()}')

    code, sym = m4asm.assemble_module(SRC)
    code = bytearray(code)
    assert sym['pc_dims'] - sym['pc_leds'] == sym['pc_end'] - sym['pc_dims'] == 4 * len(stomp.LEDS) == 4 * len(COLOURS)
    dim = dict(zip(pairs[0::2], pairs[1::2]))
    struct.pack_into(f'<{len(stomp.LEDS)}I', code, sym['pc_leds'], *stomp.LEDS)
    struct.pack_into(f'<{len(stomp.LEDS)}I', code, sym['pc_dims'], *(dim[c] for c in stomp.LEDS))
    struct.pack_into('<I', code, sym['pc_else'], before)
    va = (CODE_TOP - len(code)) & ~3
    keys, ksym = engine(va + sym['pc_key_write'], va + sym['pc_key_found'])
    kva = (va - len(keys)) & ~3
    if kva < CODE_TOP - ROOM:
        raise SystemExit(f'patch_floor_preset_color.py: {len(code)} + {len(keys)} B of code do not fit in {ROOM:#x}')
    put(va, bytes(code))
    put(kva, keys)
    put(SITE, tc.bl(SITE, va + sym['pc_led']))
    put(OFF_SITE, tc.bl(OFF_SITE, va + sym['pc_off']))
    for site, _, handler in KEY_CALLS:
        put(site, tc.bl(site, kva + ksym[handler]))
    put(PAINT_LIT, struct.pack('<I', (va + sym['pc_paint']) | 1))
    for sid, label, *_ in SETTINGS:
        for table in tc.LABELS:
            put(table + tc.LABEL_LEN * sid, label.ljust(tc.LABEL_LEN, b'\0'))
    log(f'[+] Helix Floor: Preset LED Color (Global Settings {SETTINGS[0][0]}, {SETTINGS[1][0]}), {len(code)} B of M4 code at '
        f'{va:#x}, the preset-key engine {len(keys)} B at {kva:#x}; Home paint after {before:#x}')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
