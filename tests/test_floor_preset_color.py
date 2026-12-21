"""floor_overlay feature preset_color (tools/patch_floor_preset_color.py, src/m4/floor/floor_preset_color.s) on the stock Floor base
(HELIX_FLOOR_HXF), alone and with every other feature, built through floor_overlay's main.

The image: the preset LEDs function's colour call on the module, the module in its window of the Entry 2 copy, the Home paint
pointer on pc_paint and on to the paint that was there, the setting's labels. The M4, the built image's own Entry 0 in the
emulator, the stock preset LEDs function 0x280b3970 run on a view of 4 and of 8 switches, in Preset mode and with the presets on the
second row: the current preset's ring lit and in the setting's colour, every other ring red and off, as stock; red before the boot
fills the store and past the range; the stock image red whatever the record says. The Home paint: a changed setting recolours the
ring it lit, once; not when the LED shows another colour by now (another mode lit it). The firmware's limits function gives
0..9, default 0, Global Settings > HXtra a page "Preset LEDs" with it, and its value texts are the palette's names.
Not covered: the LED driver on the unit, which callers of 0x280b3970 run on which events (muetze's test)."""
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
import patch_floor_label_color as lc  # noqa: E402
import patch_floor_menu as mn  # noqa: E402
import patch_floor_mirror as fm  # noqa: E402
import patch_floor_preset_color as pc  # noqa: E402
import patch_floor_tap_color as tc  # noqa: E402
from features import tap_color as stomp  # noqa: E402
from test_floor_label_color import bl_target  # noqa: E402
from test_floor_menu import hx_pages  # noqa: E402
from test_floor_mirror import machine  # noqa: E402
from test_floor_tap_color import text  # noqa: E402

pytestmark = pytest.mark.firmware
ALL = ','.join(fo.FEATURES)
CASES = ('preset_color', ALL)
ID = pc.SETTINGS[0][0]
STORE, LIMITS, LONG_LABEL = 0x284e80ac, 0x2814ea2c, 0x28094020
LED_MODE, STRIP, CLOCK_OBJ, STRIP_TEXT, SWITCH_FN = 0x2808a1d8, 0x2808a3bc, 0x280928cc, 0x280b3150, 0x280b3264
RINGS = (7, 8, 9, 10, 1, 2, 3, 4)               # *0x280b3a5c: the preset switches' rings
STOCK_PAINT = 0x280d6be9
VIEW, FRAME = 0x28f80000, 0x28f90000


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


def u32(e0, va):
    return struct.unpack('<I', rd(e0, va, 4))[0]


def module(e0):
    """(its address, symbols): from the colour call's bl."""
    _, sym = m4asm.assemble_module(pc.SRC)
    return bl_target(e0, pc.SITE) - sym['pc_led'], sym


def test_window():
    assert pc.CODE_TOP == mn.CODE_TOP - mn.ROOM - lc.PARAM_ROOM


def test_image(images):
    stock = images['']
    code, sym = m4asm.assemble_module(pc.SRC)
    assert bl_target(stock, pc.SITE) == pc.LED_COLOUR and u32(stock, pc.PAINT_LIT) == STOCK_PAINT
    for names in CASES:
        e0 = images[names]
        va, _ = module(e0)
        assert pc.CODE_TOP - pc.ROOM <= va and va + len(code) <= pc.CODE_TOP
        assert rd(e0, pc.SITE - 4, 4) == rd(stock, pc.SITE - 4, 4)
        assert struct.unpack('<10I', rd(e0, va + sym['pc_leds'], 40)) == stomp.LEDS
        for table in tc.LABELS:
            assert rd(e0, table + tc.LABEL_LEN * ID, tc.LABEL_LEN).rstrip(b'\0') == pc.SETTINGS[0][1]
        before = u32(e0, va + sym['pc_else'])
        if names == 'preset_color':
            assert u32(e0, pc.PAINT_LIT) == (va + sym['pc_paint']) | 1 and before == STOCK_PAINT
        else:                                   # the GR Meter's gr_home, and what runs before ours: the paint chain holds it
            assert before & 1 and before != (va + sym['pc_paint']) | 1


def unit(m4emu, e0, value=None):
    """The emulated M4 with the setting's record (type 2, value; None: not filled yet), the LED driver's colour calls kept in its
    state as the driver keeps them, the other calls of the preset LEDs function stubbed."""
    m = machine(m4emu, e0)
    m.write(STORE + 40 * ID + 8, struct.pack('<2I', 0 if value is None else 2, value or 0))

    def colour(m):
        led, c = m.reg('r0'), m.reg('r1')
        if led < 12:
            state = pc.LED_STATE + 12 * led
            m.write(state + 8, struct.pack('<HB', c & 0xffff, c >> 16))
    m.stub(pc.LED_COLOUR, colour)
    for fn in (LED_MODE, STRIP, CLOCK_OBJ, STRIP_TEXT, SWITCH_FN):
        m.stub(fn)
    return m


def setting(m, value):
    m.write(STORE + 40 * ID + 8, struct.pack('<2I', 2, value))


def leds(m, current, count=4, mode=0, row=0):
    """The stock preset LEDs function on a view of count switches with preset current selected -> ({ring: colour}, {ring: mode})."""
    m.write(VIEW, bytes(0x100))
    m.u8(VIEW + 0x40, mode)
    m.u32(VIEW + 0x44, current)
    m.u32(VIEW + 0xac, count)
    m.u8(VIEW + 0xba, row)
    m.log.clear()
    m.call(pc.FN | 1, VIEW)
    colours = {r: c for r, c, *_ in m.calls(pc.LED_COLOUR)}
    modes = {r: c for r, c, *_ in m.calls(LED_MODE)}
    return colours, modes


def lit(current, count=4, second_row=False):
    """The ring of the current preset, and the bank's rings."""
    first = count if second_row else 0
    return RINGS[first + current % count], RINGS[first:first + count]


@pytest.mark.parametrize('names', CASES)
def test_ring(m4emu, images, names):
    e0 = images[names]
    for value, want in enumerate(stomp.LEDS):
        for current, count, mode, row in ((5, 4, 0, 0), (2, 8, 0, 0), (7, 8, 0, 0), (1, 4, 1, 1)):
            m = unit(m4emu, e0, value)
            colours, modes = leds(m, current, count, mode, row)
            ring, bank = lit(current, count, mode == 1)
            assert set(colours) == set(bank)
            assert colours == {r: want if r == ring else tc.RED_VALUE for r in bank}
            assert modes == {r: 1 if r == ring else 0 for r in bank}
    for value in (None, 10, 14):                # before the boot fills the store, and a value past the limits: Red
        m = unit(m4emu, e0, value)
        assert set(leds(m, 5)[0].values()) == {tc.RED_VALUE}


def test_stock_red(m4emu, images):
    """Gegenprobe: the stock image lights every ring red, whatever the record says; Stomp mode lights none."""
    m = unit(m4emu, images[''], 6)
    assert set(leds(m, 5)[0].values()) == {tc.RED_VALUE}
    m = unit(m4emu, images['preset_color'], 6)
    assert leds(m, 5, mode=2) == ({}, {})


def paint(m, e0):
    """The Home view's paint through the pointer the boot registers -> the colour calls it made."""
    m.log.clear()
    m.call(u32(e0, pc.PAINT_LIT), FRAME, VIEW)
    return [c[:2] for c in m.calls(pc.LED_COLOUR)]


def test_paint(m4emu, images):
    e0 = images['preset_color']
    m = unit(m4emu, e0, 2)
    m.stub(STOCK_PAINT)
    assert paint(m, e0) == []                   # nothing lit yet
    assert len(m.calls(STOCK_PAINT)) == 1
    leds(m, 5)
    ring = lit(5)[0]
    assert paint(m, e0) == []                   # no change
    setting(m, 6)
    assert paint(m, e0) == [(ring, stomp.LEDS[6])] and len(m.calls(STOCK_PAINT)) == 1
    assert paint(m, e0) == []                   # once
    m.write(pc.LED_STATE + 12 * ring + 8, struct.pack('<HB', 0x1234, 0x56))    # another mode lit the ring
    setting(m, 7)
    assert paint(m, e0) == []
    m.write(pc.LED_STATE + 12 * ring + 8, struct.pack('<HB', stomp.LEDS[6] & 0xffff, stomp.LEDS[6] >> 16))
    assert paint(m, e0) == []                   # not ours any more until the preset LEDs function lights it again
    leds(m, 5)
    setting(m, 3)
    assert paint(m, e0) == [(ring, stomp.LEDS[3])]


def test_paint_chain(m4emu, images):
    """With every feature the Home paint still runs the GR Meter's and on to the stock one."""
    e0 = images[ALL]
    m = unit(m4emu, e0, 2)
    va, sym = module(e0)
    nxt = u32(e0, va + sym['pc_else'])
    m.stub(nxt)
    m.call(u32(e0, pc.PAINT_LIT), FRAME, VIEW)
    assert len(m.calls(nxt)) == 1


@pytest.mark.parametrize('names', ('',) + CASES)
def test_settings_page(m4emu, images, names):
    """The setting as the unit shows it, by the firmware's own functions: its limits, place, label and value text."""
    e0 = images[names]
    m = machine(m4emu, e0)
    m.write(0x29f00000, bytes(0x28))
    m.u32(0x29f00000 + 4, ID)
    m.call(LIMITS, 0x29f00000)
    rec = struct.unpack('<10I', m.read(0x29f00000, 40))[2:]
    pages = hx_pages(m)
    m.call(LONG_LABEL, ID, 0x29f02000, 27)
    label = m.read(0x29f02000, 27).rstrip(b'\0')
    if names == '':
        assert pages == [] and label == b''
        return
    assert [x & 0xff for x in rec[0::2]] == [2, 2, 2, 2] and rec[1::2] == (0, 0, 9, 0)    # int, value, min, max, default
    assert [ID] in pages and label == pc.SETTINGS[0][1]                                 # its own page (Long Press may follow)
    assert [text(m, ID, v) for v in range(10)] == list(pc.COLOURS)
    assert text(m, ID, 12) == b'Red'            # past the range: the default, as the menu's table gives it
