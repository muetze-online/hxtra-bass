"""floor_overlay feature tap_color (tools/patch_floor_tap_color.py, src/m4/floor/floor_tap_color.s) on the stock Floor base
(HELIX_FLOOR_HXF), alone and with every other feature, built through floor_overlay's main.

The image: the three stock calls that light the TAP ring red on the module, the module in its window of the Entry 2 copy, the
setting's limits case, its place on the Displays page, its labels and the value-text jump. The M4, the built image's own
Entry 0 in the emulator: the stock refresh (0x280dd6dc) and the beat's call light the ring in each colour; Rainbow steps through
tools/features/tap_color.py's rainbow at each beat and the refresh keeps its colour; Random lights palette colours, never the
same twice in a row; the external clock's blue stays stock. The firmware's limits function gives 0..11, default 0 (stock 0..14);
the page function, the long label and the value text show the setting, and the other features' and the stock texts still come.
Not covered: the LED driver on the unit, the beat task's timing, saving the setting (muetze's test)."""
import os
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for d in ('tools', 'tools/sharc'):
    sys.path.insert(0, str(ROOT / d))
import floor_overlay as fo  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import m4asm  # noqa: E402
import patch_floor_auto_gain as fa  # noqa: E402
import patch_floor_mirror as fm  # noqa: E402
import patch_floor_tap_color as tc  # noqa: E402
from features import tap_color as stomp  # noqa: E402
from test_floor_label_color import bl_target  # noqa: E402
from test_floor_mirror import machine  # noqa: E402

pytestmark = pytest.mark.firmware
ALL = 'click,dist_mix,auto_gain,di_blend,dsp_meter,tap_color,label_color,screen_mirror'
CASES = ('tap_color', ALL)
LED_MODE, MODE_FLAG, CLOCK = 0x2808a1d8, 0x2809305c, 0x28156d10
REFRESH, BLUE = 0x280dd6dc, 0xff3200
STORE, LIMITS, PAGE_ID, LONG_LABEL = 0x284e80ac, 0x2814ea2c, 0x280c2cd8, 0x28094020
OBJ, VALUE, OUT = 0x29f00000, 0x29f01000, 0x29f02000
NAMES = (b'Red', b'Dark Orange', b'Light Orange', b'Yellow', b'Green', b'Turquoise', b'Blue', b'Violet', b'Pink', b'White',
         b'Rainbow', b'Random')


def build(stock, path, names):
    argv, sys.argv = sys.argv, ['floor_overlay.py', stock, '-o', path, '--features', names]
    try:
        fo.main()
    finally:
        sys.argv = argv
    return kp.get_entry_swapped(kp.load_l6ia_from_any(path)[0], 0)


@pytest.fixture(scope='module')
def images(tmp_path_factory):
    """{features: Entry 0}, stock under ''"""
    stock = os.environ.get('HELIX_FLOOR_HXF')
    if not stock or not os.path.exists(stock) or not os.path.exists(m4asm.CLANG):
        pytest.skip('HELIX_FLOOR_HXF not set or no clang')
    out = {'': kp.get_entry_swapped(kp.load_l6ia_from_any(stock)[0], 0)}
    for names in CASES:
        out[names] = build(stock, str(tmp_path_factory.mktemp('floor') / 'out.hxf'), names)
    return out


def rd(e0, va, n):
    at = fm.offset(e0, va, n)
    return bytes(e0[at:at + n])


def module(e0):
    """(its address, symbols): from the beat's bl."""
    _, sym = m4asm.assemble_module(tc.SRC)
    return bl_target(e0, tc.SITES[0][0]) - sym['tc_led'], sym


def test_image(images):
    stock = images['']
    code, sym = m4asm.assemble_module(tc.SRC)
    for site, *_ in tc.SITES:
        assert bl_target(stock, site) == tc.LED_COLOUR
    assert rd(stock, tc.LIMIT_CASE, 6) == tc.LIMIT_STOCK
    for names in CASES:
        e0 = images[names]
        va, _ = module(e0)
        assert tc.CODE_TOP - tc.ROOM <= va and va + len(code) <= tc.CODE_TOP
        for site, lit, entry, _ in tc.SITES:
            assert bl_target(e0, site) == va + sym[entry]
            assert rd(e0, site - 6, 6) == rd(stock, site - 6, 6) and rd(e0, lit, 4) == rd(stock, lit, 4)
        assert rd(e0, tc.LIMIT_CASE, 6) == bytes.fromhex('0223 0022 0b21')            # movs r1, #11
        assert struct.unpack('<6H', rd(e0, tc.DISPLAYS, 12)) == (25, 26, 102, 126, tc.ID, tc.EMPTY)
        for table in tc.LABELS:
            assert rd(e0, table + tc.LABEL_LEN * tc.ID, tc.LABEL_LEN).rstrip(b'\0') == tc.LABEL
        assert rd(e0, tc.TEXT_FN, 8) == fm.jump(va + sym['tc_text'])
        assert struct.unpack('<10I', rd(e0, va + sym['tc_leds'], 40)) == stomp.LEDS
        before = struct.unpack('<I', rd(e0, va + sym['tc_else'], 4))[0]
        if names == 'tap_color':
            assert before == 0
        else:                                   # Auto-Gain's ag_text, which goes on to the meter's and the stock one
            ag_code, ag_sym = m4asm.assemble_module(fa.SRC)
            assert rd(e0, (before & ~1) - ag_sym['ag_text'], 12) == bytes(ag_code[:12]) and before & 1


def unit(m4emu, e0, value=None, mode=0):
    """The emulated M4 with the setting's record (type 2, value; None: not filled yet) and the stock mode flag."""
    m = machine(m4emu, e0)
    rec = STORE + 40 * tc.ID
    m.write(rec + 8, struct.pack('<2I', 0 if value is None else 2, value or 0))
    flag = struct.unpack('<I', rd(e0, MODE_FLAG + 8, 4))[0]
    m.u8(flag, mode)
    m.stub(tc.LED_COLOUR)
    m.stub(LED_MODE)
    m.stub(CLOCK, lambda m: m.reg('r0', 0x12345678))
    return m


def beat(m, e0):
    """The beat task's call as it turns the ring on: LED_COLOUR(11, red) -> the colour sent."""
    m.call(bl_target(e0, tc.SITES[0][0]) | 1, tc.LED, tc.RED_VALUE)
    return m.calls(tc.LED_COLOUR)[-1][:2]


def refresh(m):
    """The stock refresh, as a tap or a tempo change runs it -> the colour sent and the ring on."""
    n = len(m.calls(tc.LED_COLOUR))
    m.call(REFRESH | 1)
    assert m.calls(LED_MODE)[-1][:2] == (tc.LED, 1)
    got = m.calls(tc.LED_COLOUR)[n:]
    assert len(got) == 1
    return got[0][:2]


@pytest.mark.parametrize('names', CASES)
def test_palette(m4emu, images, names):
    e0 = images[names]
    for value, colour in enumerate(stomp.LEDS):
        m = unit(m4emu, e0, value)
        assert refresh(m) == (tc.LED, colour)
        assert beat(m, e0) == (tc.LED, colour)
    for value in (None, 12, 14):                # before the boot fills the store, and a value past the limits: Red
        m = unit(m4emu, e0, value)
        assert refresh(m) == beat(m, e0) == (tc.LED, tc.RED_VALUE)


def test_stock_refresh(m4emu, images):
    """Gegenprobe: the stock image's refresh lights the ring red, whatever the record says."""
    m = unit(m4emu, images[''], 6)
    assert refresh(m) == (tc.LED, tc.RED_VALUE)


@pytest.mark.parametrize('names', CASES)
def test_rainbow(m4emu, images, names):
    e0 = images[names]
    m = unit(m4emu, e0, 10)
    steps = [ring for ring, _ in stomp.rainbow()]
    assert refresh(m) == (tc.LED, tc.RED_VALUE)                        # no beat yet
    for k in range(len(steps) + 3):
        assert beat(m, e0) == (tc.LED, steps[k % len(steps)])
        assert refresh(m) == (tc.LED, steps[k % len(steps)])           # a tap keeps the beat's colour


@pytest.mark.parametrize('names', CASES)
def test_random(m4emu, images, names):
    e0 = images[names]
    m = unit(m4emu, e0, 11)
    got = []
    for _ in range(60):
        got.append(beat(m, e0)[1])
        assert refresh(m) == (tc.LED, got[-1])
    assert set(got) <= set(stomp.LEDS) and len(set(got)) >= 6
    assert all(a != b for a, b in zip(got, got[1:]))
    assert len(m.calls(CLOCK)) == 1                                    # seeded once


def test_external_clock_blue(m4emu, images):
    """With the mode flag set and the clock's byte 0x1a at 1 the refresh lights the stock blue, not our colour."""
    e0 = images['tap_color']
    m = unit(m4emu, e0, 4, mode=1)
    clock = struct.unpack('<I', rd(e0, 0x280928d0, 4))[0]               # 0x280928cc returns this object
    m.u8(clock + 0x1a, 1)
    assert refresh(m) == (tc.LED, BLUE)


@pytest.mark.parametrize('names', ('',) + CASES)
def test_settings_page(m4emu, images, names):
    """The setting as the unit shows it, by the firmware's own functions: its limits, place, label and value text."""
    e0 = images[names]
    m = machine(m4emu, e0)
    m.write(OBJ, bytes(0x28))
    m.u32(OBJ + 4, tc.ID)
    assert m.call(LIMITS, OBJ) == 0
    rec = struct.unpack('<10I', m.read(OBJ, 40))[2:]
    want_max = 14 if names == '' else 11
    assert [x & 0xff for x in rec[0::2]] == [2, 2, 2, 2] and rec[1::2] == (0, 0, want_max, 0)   # int, value, min, max, default
    m.write(OUT, bytes(10) + bytes([5, 0]))     # category 5 (Displays), page 0
    page = [m.call(PAGE_ID, OUT, k) for k in range(6)]
    assert page == [25, 26, 102, 126] + ([tc.EMPTY] if names == '' else [tc.ID]) + [tc.EMPTY]
    m.call(LONG_LABEL, tc.ID, OUT, 27)
    assert m.read(OUT, 27).rstrip(b'\0') == (b'' if names == '' else tc.LABEL)

    stock = {(sid, v): text(machine(m4emu, images['']), sid, v) for sid in (25, 26, 27) for v in (0, 1)}
    assert stock[27, 0] and stock[27, 0] != stock[27, 1]
    assert {k: text(m, *k) for k in stock} == stock                     # the stock texts still come
    if names == '':
        return
    assert [text(m, tc.ID, v) for v in range(tc.VALUES)] == list(NAMES)
    assert text(m, tc.ID, 1, 5) == b'Dark' and text(m, tc.ID, 13) == b'Red'
    if names == ALL:                                                    # and Auto-Gain's and the meter's
        assert (text(m, fa.ID, 1), text(m, fa.ID, 0), text(m, 122, 2)) == (b'On', b'Off', b'Numbers')


def text(m, sid, value, size=0x20):
    """The value text of value, typed as the firmware's limits type sid."""
    m.write(OBJ, bytes(0x28))
    m.u32(OBJ + 4, sid)
    assert m.call(LIMITS, OBJ) == 0
    m.write(VALUE, struct.pack('<2I', m.read(OBJ + 8, 1)[0], value))
    m.write(OUT, b'\xee' * 64)
    assert m.call(tc.TEXT_FN, sid, VALUE, OUT, size) == 0
    return m.read(OUT, 64).split(b'\0')[0]

