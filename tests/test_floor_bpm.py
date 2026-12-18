"""floor_overlay feature bpm (tools/patch_floor_bpm.py, src/m4/floor/floor_bpm.s) on the stock Floor base (HELIX_FLOOR_HXF),
alone, after the DSP meter and with every other feature, built through floor_overlay's main.

The image: the beat task's sleep call on bpm_tick, the home view's paint literal on bpm_paint (which runs the stock paint or the
meter's first), the setting's limits case, its place on the Displays page, its labels, the value-text jump and the colour pairs.
The M4, the built image's own Entry 0 in the emulator: the tick sleeps as before and asks for the home view's repaint (1, 0) only
when the size, the ring's light, its colour or the period changed, and only while the home view is up; the paint draws the
tempo (Global BPM or Preset BPM as Tempo Select says, by the firmware's own GET_VALUE) and the dot in the ring's screen colour,
pixel by pixel, Small and Large, '--' without a tempo, nothing when Off. The firmware's limits function gives 0..2, default 1
(stock 0..9, default 8); the page function, the long label and the value text show the setting, and the other texts still come.
Not covered: the render task and the LCD on the unit, the beat task's timing, saving the setting (muetze's test)."""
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
import patch_floor_bpm as bp  # noqa: E402
import patch_floor_dsp_meter as dm  # noqa: E402
import patch_floor_mirror as fm  # noqa: E402
import patch_floor_tap_color as tc  # noqa: E402
from features import tap_color as stomp  # noqa: E402
from test_floor_label_color import bl_target  # noqa: E402
from test_floor_mirror import machine  # noqa: E402

pytestmark = pytest.mark.firmware
ALL = 'click,dist_mix,auto_gain,di_blend,dsp_meter,tap_color,bpm,label_color,screen_mirror'
CASES = ('bpm', 'dsp_meter,bpm', ALL)
REDRAW, HOME_VIEW, PERIOD = 0x2808a060, 0x2818c21c, 0x281b9b3c
LED_TAP = 0x281751c0 + 12 * 11
STORE, LIMITS, PAGE_ID, LONG_LABEL = 0x284e80ac, 0x2814ea2c, 0x280c2cd8, 0x28094020
OBJ, VALUE, OUT = 0x29f00000, 0x29f01000, 0x29f02000
FB, W, X0, Y0 = 0x285a3f50, 800, 4, 58
BACK, SENTINEL = 0x1234, 0x5a5a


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
    """(its address, symbols): from the beat task's bl."""
    _, sym = m4asm.assemble_module(bp.SRC)
    return bl_target(e0, bp.SLEEP_SITE) - sym['bpm_tick'], sym


def test_image(images):
    stock = images['']
    code, sym = m4asm.assemble_module(bp.SRC)
    assert bl_target(stock, bp.SLEEP_SITE) == bp.SLEEP and rd(stock, bp.PAINT_LIT, 4) == struct.pack('<I', bp.PAINT)
    assert rd(stock, bp.LIMIT_CASE, 6) == bp.LIMIT_STOCK
    dm_code, dm_sym = m4asm.assemble_module(dm.SRC)
    dm_code = dm.blocks_off_on(dm_code, dm_sym)
    for names in CASES:
        e0 = images[names]
        va, _ = module(e0)
        assert va % 4 == 0 and bp.CODE_TOP - bp.ROOM <= va and va + len(code) <= bp.CODE_TOP
        assert rd(e0, va, sym['bpm_else']) == bytes(code[:sym['bpm_else']])
        assert rd(e0, bp.SLEEP_SITE - 4, 4) == bp.SLEEP_ARG
        assert rd(e0, bp.PAINT_LIT, 4) == struct.pack('<I', (va + sym['bpm_paint']) | 1)
        before = struct.unpack('<I', rd(e0, va + sym['bpm_else'], 4))[0]
        if names == 'bpm':
            assert before == bp.PAINT
        else:                                   # the DSP meter's dm_paint, which runs the stock paint
            assert before & 1 and rd(e0, (before & ~1) - dm_sym['dm_paint'], len(dm_code)) == dm_code
        assert rd(e0, bp.LIMIT_CASE, 6) == bytes.fromhex('0223 0122 0224')            # default 1, max 2
        page = (25, 26, 102, 126) + ((tc.ID, bp.ID) if 'tap_color' in names else (bp.ID, bp.EMPTY))
        assert struct.unpack('<6H', rd(e0, bp.DISPLAYS, 12)) == page
        for table in bp.LABELS:
            assert rd(e0, table + bp.LABEL_LEN * bp.ID, bp.LABEL_LEN).rstrip(b'\0') == bp.LABEL
        assert rd(e0, bp.TEXT_FN, 8) == fm.jump(va + sym['bpm_text'])
        got = struct.unpack(f'<{2 * bp.PAIRS}I', rd(e0, va + sym['bpm_pairs'], 8 * bp.PAIRS))
        assert list(zip(got[0::2], got[1::2])) == bp.pairs()


def unit(m4emu, e0, value=1, home=1, mode=2, colour=0x0300ff, period=500, select=None, bpm=None):
    """The emulated M4: the setting's record (type 2, value; None: not filled yet), the home view up or not, the TAP ring's
    LED record (mode, colour), the beat's period; select (Tempo Select) and bpm ({15: float, 16: float}) for the paint."""
    m = machine(m4emu, e0)
    m.write(STORE + 40 * bp.ID + 8, struct.pack('<2I', 0 if value is None else 2, value or 0))
    m.u32(HOME_VIEW, home)
    led(m, mode, colour)
    m.u32(PERIOD, period)
    m.write(STORE + 40 * 14 + 8, struct.pack('<2I', 2, select or 0))
    for sid, v in (bpm or {}).items():
        m.write(STORE + 40 * sid + 8, struct.pack('<If', 3, v) if isinstance(v, float) else struct.pack('<2I', *v))
    m.stub(bp.SLEEP)
    m.stub(REDRAW)
    return m


def led(m, mode, colour):
    m.u8(LED_TAP + 1, mode)
    m.write(LED_TAP + 8, struct.pack('<HB', colour & 0xffff, colour >> 16))


def tick(m, e0):
    """The beat task's sleep -> the repaints asked for."""
    n = len(m.calls(REDRAW))
    m.call(bl_target(e0, bp.SLEEP_SITE) | 1, 1000)
    assert m.calls(bp.SLEEP)[-1][0] == 1000
    return [c[:2] for c in m.calls(REDRAW)[n:]]


@pytest.mark.parametrize('names', CASES)
def test_tick(m4emu, images, names):
    e0 = images[names]
    m = unit(m4emu, e0)
    assert tick(m, e0) == [(1, 0)]                                      # the first: the home view's list
    assert tick(m, e0) == []
    led(m, 1, 0x0300ff)                                                 # the beat's half period: the ring off
    assert tick(m, e0) == [(1, 0)] and tick(m, e0) == []
    led(m, 1, 0xff3200)                                                 # another colour
    assert tick(m, e0) == [(1, 0)] and tick(m, e0) == []
    m.u32(PERIOD, 400)                                                  # another tempo
    assert tick(m, e0) == [(1, 0)] and tick(m, e0) == []
    m.write(STORE + 40 * bp.ID + 12, struct.pack('<I', 2))             # Large
    assert tick(m, e0) == [(1, 0)] and tick(m, e0) == []
    m.u32(HOME_VIEW, 0)                                                 # another screen: nothing, the change waits
    led(m, 2, 0x0300ff)
    assert tick(m, e0) == [] and tick(m, e0) == []
    m.u32(HOME_VIEW, 1)
    assert tick(m, e0) == [(1, 0)] and tick(m, e0) == []


@pytest.mark.parametrize('value', (None, 0))
def test_tick_off(m4emu, images, value):
    """Off, and before the boot fills the store: no repaint, whatever the ring does; then Small asks once."""
    e0 = images['bpm']
    m = unit(m4emu, e0, value)
    for mode in (2, 1, 2):
        led(m, mode, 0x0300ff)
        assert tick(m, e0) == []
    m.write(STORE + 40 * bp.ID + 8, struct.pack('<2I', 2, 1))
    assert tick(m, e0) == [(1, 0)]


def glyphs(e0, va, sym):
    return [rd(e0, va + sym['bpm_font'] + 7 * k, 7) for k in range(11)]


def expected(e0, size, lit, rgb, text):
    """The box as the paint should leave it: {(x, y): colour}, x and y from the box's corner."""
    va, sym = module(e0)
    s = (0, 2, 3)[size]
    box = {(x, y): 0 for x in range(23 * s) for y in range(7 * s)}
    if lit:
        rows = rd(e0, va + sym['bpm_discs'], 20)[(s - 2) * 8:(s - 2) * 8 + 4 * s]
        for i, w in enumerate(rows):
            for x in range((4 * s - w) // 2, (4 * s - w) // 2 + w):
                box[x, 3 * s // 2 + i] = rgb
    font = glyphs(e0, va, sym)
    for k, ch in enumerate(text):
        g = font[10 if ch == '-' else int(ch)]
        for row in range(7):
            for col in range(5):
                if g[row] >> (4 - col) & 1:
                    for dx in range(s):
                        for dy in range(s):
                            box[6 * s + 6 * s * k + col * s + dx, row * s + dy] = rgb
    return box


def paint(m, e0):
    """The home view's paint on a frame of BACK: the paint before ours once, then the box -> the frame's rows 50..90."""
    va, sym = module(e0)
    before = struct.unpack('<I', rd(e0, va + sym['bpm_else'], 4))[0]
    m.stub(before, lambda m: m.reg('r0', SENTINEL))
    m.write(FB + 2 * W * 50, struct.pack('<H', BACK) * (W * 41))
    n = len(m.calls(before))
    assert m.call(rd_paint(e0), FB, 0x29f03000) == SENTINEL
    assert [c[:2] for c in m.calls(before)[n:]] == [(FB, 0x29f03000)]
    return {(x, y): struct.unpack('<H', m.read(FB + 2 * (W * y + x), 2))[0] for y in range(50, 91) for x in range(0, 120)}


def rd_paint(e0):
    return struct.unpack('<I', rd(e0, bp.PAINT_LIT, 4))[0]


def check(frame, box):
    for (x, y), c in frame.items():
        want = box.get((x - X0, y - Y0), BACK)
        assert c == want, f'({x}, {y}): {c:#06x}, not {want:#06x}'


def tenths(v):
    return int(struct.unpack('<f', struct.pack('<f', v))[0] * 10 + 0.5)


@pytest.mark.parametrize('names', CASES)
@pytest.mark.parametrize('size, select, bpm, text', (
    (1, 2, {15: 120.0, 16: 90.0}, '120'),       # Global: Global BPM
    (2, 1, {15: 120.0, 16: 90.0}, '90'),        # Per Preset: Preset BPM, no leading 0
    (1, 0, {15: 120.0, 16: 98.6}, '99'),        # Per Snapshot: Preset BPM, whole, rounded
    (2, 2, {15: 60.04, 16: 90.0}, '60'),
    (1, 2, {15: 100.0}, '100'),                 # the tens' 0 drawn
    (2, 1, {16: (2, 90)}, '--'),                # not a float: no tempo
    (1, 1, {16: 0.5}, '--'),
))
def test_paint(m4emu, images, names, size, select, bpm, text):
    e0 = images[names]
    for mode, colour in ((2, 0x0300ff), (1, stomp.LEDS[6]), (2, stomp.rainbow()[5][0])):
        m = unit(m4emu, e0, size, mode=mode, colour=colour, select=select, bpm=bpm)
        assert tick(m, e0) == [(1, 0)]
        rgb = dict(bp.pairs())[colour]
        check(paint(m, e0), expected(e0, size, mode == 2, rgb, text))


def test_paint_values(m4emu, images):
    """Whole BPM as the stock's tenths, rounded: 20..300 in steps of 0.1."""
    e0 = images['bpm']
    m = unit(m4emu, e0, 1, select=2, bpm={15: 120.0})
    tick(m, e0)
    va, sym = module(e0)
    tempo = va + sym['bpm_tempo']
    for t in [20 + k / 10 for k in range(2801)][::7] + [999.4, 999.6, 1000.0]:
        m.write(STORE + 40 * 15 + 8, struct.pack('<If', 3, t))
        want = (tenths(t) + 5) // 10
        assert m.call(tempo | 1) == (want if want < 1000 else 0), t


@pytest.mark.parametrize('value', (0, None))
def test_paint_off(m4emu, images, value):
    """Off: the paint before ours, nothing else."""
    e0 = images['dsp_meter,bpm']
    m = unit(m4emu, e0, value, select=2, bpm={15: 120.0})
    tick(m, e0)
    check(paint(m, e0), {})


def test_paint_colours(m4emu, images):
    """Every ring colour the tap_color feature sends has its screen colour; one it does not send, its own channels."""
    e0 = images[ALL]
    va, sym = module(e0)
    m = unit(m4emu, e0)
    for ring, screen in bp.pairs() + [(0, bp.pairs()[0][1]), (0x123456, bp.rgb555(0x563412))]:
        assert m.call((va + sym['bpm_rgb']) | 1, ring) == screen, hex(ring)


@pytest.mark.parametrize('names', ('',) + CASES)
def test_settings_page(m4emu, images, names):
    """The setting as the unit shows it, by the firmware's own functions: its limits, place, label and value text."""
    e0 = images[names]
    m = machine(m4emu, e0)
    m.write(OBJ, bytes(0x28))
    m.u32(OBJ + 4, bp.ID)
    assert m.call(LIMITS, OBJ) == 0
    rec = struct.unpack('<10I', m.read(OBJ, 40))[2:]
    assert [x & 0xff for x in rec[0::2]] == [2, 2, 2, 2]
    assert rec[1::2] == ((8, 0, 9, 8) if names == '' else (1, 0, 2, 1))                # value (the default), min, max, default
    m.write(OUT, bytes(10) + bytes([5, 0]))     # category 5 (Displays), page 0
    page = [m.call(PAGE_ID, OUT, k) for k in range(6)]
    want = {'': [bp.EMPTY, bp.EMPTY], ALL: [tc.ID, bp.ID]}.get(names, [bp.ID, bp.EMPTY])
    assert page == [25, 26, 102, 126] + want
    m.call(LONG_LABEL, bp.ID, OUT, 27)
    assert m.read(OUT, 27).rstrip(b'\0') == (b'' if names == '' else bp.LABEL)

    stock = {(sid, v): text(machine(m4emu, images['']), sid, v) for sid in (25, 26, 27, 14) for v in (0, 1, 2)}
    assert {k: text(m, *k) for k in stock} == stock                     # the stock texts still come
    if names == '':
        return
    assert [text(m, bp.ID, v) for v in range(3)] == list(bp.NAMES)
    assert text(m, bp.ID, 8) == b'Small' and text(m, bp.ID, 2, 3) == b'La'
    if names == ALL:                                                    # and Tap LED Color's, Auto-Gain's and the meter's
        assert (text(m, tc.ID, 6), text(m, 118, 1), text(m, 122, 2)) == (b'Blue', b'On', b'Numbers')


def text(m, sid, value, size=0x20):
    """The value text of value, typed as the firmware's limits type sid."""
    m.write(OBJ, bytes(0x28))
    m.u32(OBJ + 4, sid)
    assert m.call(LIMITS, OBJ) == 0
    m.write(VALUE, struct.pack('<2I', m.read(OBJ + 8, 1)[0], value))
    m.write(OUT, b'\xee' * 64)
    assert m.call(tc.TEXT_FN, sid, VALUE, OUT, size) == 0
    return m.read(OUT, 64).split(b'\0')[0]


CHANGED, KNOB_REDRAW, LOCK, UNLOCK = 0x280c31f8, 0x280c2da4, 0x2808ee38, 0x2808ee44


@pytest.mark.parametrize('names', ('',) + CASES)
def test_displays_redraw(m4emu, images, names):
    """The panel's change handler redraws the knob of a Displays setting that changes, own settings included (place 5 and 6
    compared with fixed IDs in the stock code; device 2026-12-18: Tap LED Color and Home Screen BPM kept the old value)."""
    e0 = images[names]
    if names:
        assert rd(e0, tc.REDRAW_TO[0], 4) + rd(e0, tc.REDRAW_TO[1], 4) == b''.join(tc.REDRAW_TO_STOCK)
    else:
        assert rd(e0, tc.REDRAW, 8) == tc.REDRAW_STOCK
    m = machine(m4emu, e0)
    for va in (KNOB_REDRAW, LOCK, UNLOCK, REDRAW):
        m.stub(va)
    m.write(OUT, bytes(10) + bytes([5, 0]))     # category 5 (Displays), page 0
    page = [m.call(PAGE_ID, OUT, k) for k in range(6)]
    for sid in sorted({*page, tc.ID, bp.ID, 27, 200} - {bp.EMPTY}):
        n = len(m.calls(KNOB_REDRAW))
        m.call(CHANGED, OUT, sid)
        got = [c[1] for c in m.calls(KNOB_REDRAW)[n:]]
        assert got == ([page.index(sid)] if sid in page else []), (names, sid, got)
