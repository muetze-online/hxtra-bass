#!/usr/bin/env python3
"""patch_floor_tap_color.py - Tap LED Color on the Helix Floor (floor_overlay feature tap_color): Global Settings > Displays >
"Tap LED / Color" picks the TAP footswitch's ring colour from the stock footswitch palette (Red .. White), or Rainbow (a small
step round the colour wheel at each beat) or Random (a random palette colour at each beat), as the HX Stomp's
tools/features/tap_color.py does for its ring. Default Red, the stock colour.

Left as stock, unlike the Stomp: the Tap Tempo LED setting (ID 26) keeps its place and its Off (the Floor's Displays page has
room, so Tap LED Color has no Off and does not keep 26 in step); the external clock's blue ring. The Stomp's label and icon
half has no counterpart: the Floor's home view shows no footswitch labels, and its TAP scribble strip ("TAP", the BPM, "HOLD
FOR TUNER", 0x280b3e58) has text calls only, no colour.

The stock code lights the ring red at three places, each LED_COLOUR(11, *RED) with RED's literal loaded just before (SITES): the
beat task 0x280dd590 as it turns the ring on, the refresh 0x280dd6dc and the tap handler (its call at 0x280dda08). Their bl's go to
src/m4/floor/floor_tap_color.s: the beat's to tc_led, the others to tc_led_again. The module sits in the unused Entry 2 copy right
under Label Color's window (patch_floor_label_color: CODE_TOP - ROOM; segment 0 is out of a bl's reach).

The setting is the spare main-store ID 121 (HX Unbound Floor FINDINGS: no stock reader, empty labels; stock limits int 0..14,
default 0). Its own case in the limits function's switch (LIMIT_CASE, no other ID goes there) loads the maximum with a movs:
14 becomes 11, one byte. Its row takes the first empty place of the Displays page; its value text goes before the others: the
value-text function's start (TEXT_FN) jumps to tc_text, which goes on to whatever was there (Auto-Gain's or the DSP meter's
texts, else the stock function) through its word tc_else. So the feature goes after auto_gain and dsp_meter, and before
label_color, which colours its label Teal.
Checked 2026-12-17: tests/test_floor_tap_color.py (emulator, on the built image). Not yet run on a unit."""
import hashlib
import os
import struct

import kit_patch_amp as kp
import l6ia
import m4asm
import patch_amp as pa
import patch_floor_label_color as lc
from features import tap_color as stomp
from patch_floor_mirror import jump, offset

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src', 'm4', 'floor', 'floor_tap_color.s')

# Device block: Helix Floor 3.80.0, Entry 0
ID, LABEL = 121, b'Tap LED\nColor'              # as the stock neighbour 26 'Tap Tempo\nLED' reads
VALUES = 12                                     # Red .. White, Rainbow, Random
LABELS, LABEL_LEN = (0x28097c58, 0x28098acc), 27    # long and short labels, IDs 0..0x88
DISPLAYS, EMPTY = 0x280c3e08, 0x17e             # the Displays page's six IDs (u16)
DISPLAYS_STOCK = (25, 26, 102, 126)             # LED Ring Brightness, Tap Tempo LED, Pedal Position Display, Tempo BPM Display
# The Global Settings panel's change handler 0x280c31f8 redraws a knob when its setting changes. For Footswitches, EXP Pedals
# and Displays it compares the setting with IDs fixed in the code, not with the page table: Displays has 25, 26, 102, 126, then
# 0x17e (empty, never sent) for place 5 and nothing for place 6. So an own setting there changes on a turn, but its knob shows
# the old value until the page is opened again (device 2026-12-18, Image F). REDRAW is that 0x17e compare and its beq.w to place
# 5's redraw; it becomes cmp r5, #id5; beq.n and cmp r5, #id6; beq.n to the Footswitches chain's beq.w to place 5's and 6's
# redraw (the flags still say equal there), so the place's ID is compared, the code stays 8 bytes and no M4 code is needed.
REDRAW, REDRAW_STOCK = 0x280c3228, bytes.fromhex('b5f5bf7f 00f05d81')   # cmp.w r5, #0x17e; beq.w 0x280c34ea
REDRAW_TO = (0x280c32a4, 0x280c32aa)            # Footswitches: beq.w 0x280c34ea (place 5), beq.w 0x280c3426 (place 6)
REDRAW_TO_STOCK = (bytes.fromhex('00f02181'), bytes.fromhex('00f0bc80'))
LED_COLOUR, LED = 0x2808a17c, 11                # (led, 0xBBGGRR); the TAP ring
RED, RED_VALUE = 0x280ddac0, 0x0300ff           # the stock ring red, palette Red (stock LEDS[0])
SITES = (                                       # bl LED_COLOUR, after ldr r3, =RED (its literal); movs r0, #11; ldr r1, [r3]
    (0x280dd674, 0x280dd690, 'tc_led', 'the beat task turning the ring on'),
    (0x280dd70a, 0x280dd734, 'tc_led_again', 'the refresh'),
    (0x280dda08, 0x280dda4c, 'tc_led_again', 'the tap'),
)
LIMITS_TBH, LIMITS_FIRST = 0x2814ea4e, 0x3f     # the limits function 0x2814ea2c's tbh table, from ID 0x3f
LIMIT_CASE = 0x2814f0a8                         # ID 121's case: movs r3, #2 (int); movs r2, #0 (default); movs r1, #14 (max)
LIMIT_STOCK, LIMIT_NEW = bytes.fromhex('0223 0022 0e21'), bytes.fromhex('0223 0022') + bytes([VALUES - 1, 0x21])
TEXT_FN = 0x280941c0                            # a setting's value text (id, value, out, size)
TEXT_STOCK = bytes.fromhex('2de9f0432ded028b')  # push.w {r4-r9, lr}; vpush {d8}
CODE_TOP = lc.CODE_TOP - lc.ROOM                # under Label Color's window
ROOM = 0x300                                    # the module's window below CODE_TOP
ROOM_MD5 = '123078e265e9dbddd5302bb49c37c04a'   # its stock bytes (Entry 2's, as the copy has them)


def redraw(ids):
    """The 8 bytes at REDRAW for Displays places 5 and 6 holding ids (EMPTY: two nops)."""
    out = b''
    for k, (i, to) in enumerate(zip(ids, REDRAW_TO)):
        if i == EMPTY:
            out += bytes.fromhex('00bf00bf')
            continue
        assert 0 < i < 256, i
        at = REDRAW + 4 * k + 2
        out += struct.pack('<2H', 0x2d00 | i, 0xd000 | ((to - (at + 4)) // 2 & 0xff))
    return out


def check_redraw(rd, who):
    """REDRAW is stock or our form, its targets the stock Footswitches branches."""
    if tuple(rd(a, 4) for a in REDRAW_TO) != REDRAW_TO_STOCK:
        raise SystemExit(f'{who}: the Footswitches redraw branches at {REDRAW_TO[0]:#x} are not stock')
    have = rd(REDRAW, 8)
    if have != REDRAW_STOCK and have != redraw(struct.unpack('<6H', rd(DISPLAYS, 12))[4:]):
        raise SystemExit(f'{who}: the Displays redraw at {REDRAW:#x} is neither stock nor ours: {have.hex()}')


def limit_ids(rd):
    """The IDs the limits switch sends to LIMIT_CASE."""
    n = 0x17e - LIMITS_FIRST
    tbh = struct.unpack(f'<{n}H', rd(LIMITS_TBH, 2 * n))
    return [LIMITS_FIRST + i for i, h in enumerate(tbh) if LIMITS_TBH + 2 * h == LIMIT_CASE]


def patch(l6ia_bytes, log=print):
    """The image with Tap LED Color in Entry 0 (and nothing else)."""
    e0 = bytearray(kp.get_entry_swapped(l6ia_bytes, 0))

    def rd(va, n):
        at = offset(e0, va, n)
        return bytes(e0[at:at + n])

    def put(va, new):
        at = offset(e0, va, len(new))
        e0[at:at + len(new)] = new
    if struct.unpack('<I', rd(RED, 4))[0] != RED_VALUE:
        raise SystemExit(f'patch_floor_tap_color.py: {RED:#x} is not the stock ring red')
    for site, lit, _, what in SITES:
        if rd(site, 4) != bl(site, LED_COLOUR) or rd(site - 4, 4) != bytes([LED, 0x20, 0x19, 0x68]):
            raise SystemExit(f'patch_floor_tap_color.py: {site:#x} ({what}) is not the stock call: {rd(site - 6, 10).hex()}')
        h = struct.unpack('<H', rd(site - 6, 2))[0]
        if h & 0xff00 != 0x4b00 or ((site - 6 + 4) & ~3) + 4 * (h & 0xff) != lit or struct.unpack('<I', rd(lit, 4))[0] != RED:
            raise SystemExit(f'patch_floor_tap_color.py: {site:#x} ({what}) does not load the red from {lit:#x}')
    if rd(LIMIT_CASE, 6) != LIMIT_STOCK or limit_ids(rd) != [ID]:
        raise SystemExit(f'patch_floor_tap_color.py: {LIMIT_CASE:#x} is not setting {ID}\'s own limits case')
    page = list(struct.unpack('<6H', rd(DISPLAYS, 12)))
    if tuple(page[:4]) != DISPLAYS_STOCK or EMPTY not in page or ID in page:
        raise SystemExit(f'patch_floor_tap_color.py: the Displays page is {page}')
    check_redraw(rd, 'patch_floor_tap_color.py')
    for table in LABELS:
        if rd(table + LABEL_LEN * ID, LABEL_LEN) != bytes(LABEL_LEN) or len(LABEL) >= LABEL_LEN:
            raise SystemExit(f'patch_floor_tap_color.py: setting {ID} has a label')
    text = rd(TEXT_FN, 8)
    if text == TEXT_STOCK:
        before = 0
    elif text[:4] == jump(0)[:4]:               # another feature's value texts (Auto-Gain's ag_text, the meter's dm_text)
        before = struct.unpack('<I', text[4:])[0]
    else:
        raise SystemExit(f'patch_floor_tap_color.py: the value-text function is neither stock nor a jump: {text.hex()}')
    if hashlib.md5(rd(CODE_TOP - ROOM, ROOM)).hexdigest() != ROOM_MD5:
        raise SystemExit(f'patch_floor_tap_color.py: {CODE_TOP - ROOM:#x}..{CODE_TOP:#x} in the Entry 2 copy is in use')

    code, sym = m4asm.assemble_module(SRC)
    code = bytearray(code)
    steps = [ring for ring, _ in stomp.rainbow()]
    assert len(code) <= ROOM and sym['tc_end'] - sym['tc_rainbow'] == 4 * len(steps)
    assert sym['tc_rainbow'] - sym['tc_leds'] == 4 * len(stomp.LEDS) and stomp.LEDS[0] == RED_VALUE
    struct.pack_into(f'<{len(stomp.LEDS)}I', code, sym['tc_leds'], *stomp.LEDS)
    struct.pack_into(f'<{len(steps)}I', code, sym['tc_rainbow'], *steps)
    struct.pack_into('<I', code, sym['tc_else'], before)
    va = (CODE_TOP - len(code)) & ~3
    put(va, bytes(code))
    for site, _, entry, _ in SITES:
        put(site, bl(site, va + sym[entry]))
    put(LIMIT_CASE, LIMIT_NEW)
    for table in LABELS:
        put(table + LABEL_LEN * ID, LABEL.ljust(LABEL_LEN, b'\0'))
    k = page.index(EMPTY)
    put(DISPLAYS + 2 * k, struct.pack('<H', ID))
    put(REDRAW, redraw(struct.unpack('<6H', rd(DISPLAYS, 12))[4:]))
    put(TEXT_FN, jump(va + sym['tc_text']))
    log(f'[+] Helix Floor: Tap LED Color (Global Setting {ID}, Displays, place {k + 1}, values 0..{VALUES - 1}), {len(code)} B of '
        f'M4 code at {va:#x}; value text {"before " + hex(before) if before else "jump"}')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]


def bl(site, target):
    """The 4 bytes of a BL at site to target (Thumb)."""
    hw1, hw2 = struct.unpack('<2H', pa.thumb_bw(site, target))
    return struct.pack('<2H', hw1, hw2 | 0x4000)
