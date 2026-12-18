"""floor_overlay feature breathing_line (tools/patch_floor_breathing_line.py, src/m4/floor/floor_breathing_line.s) on the stock
Floor base (HELIX_FLOOR_HXF), alone, after Home Screen BPM and with every other feature, built through floor_overlay's main.

The image: the beat task's sleep call on bl_tick (which runs the sleep or BPM's tick first), the panel paint's call on bl_paint
(which runs the panel paint first), the setting's limits entry, its place on Preferences page 2, its labels, the value-text jump,
and the Stomp's level, shade, mix, hue and sine code line for line.
The M4, the built image's own Entry 0 in the emulator: the tick asks for the panel's repaint (0, 1) START_MS after the first
paint on the home view, then every FRAME_MS while the line runs and the home view is up, once on the way back to it, and no more
after HOME_GONE_MS without a paint; the paint fills the track's and the thumb's rows strip by strip in the colours of the Stomp's
models (tests/test_breathing_line.py) at the phase the clock gives, in the thumb's colour or the hues, skips a hidden rect, and
at Off marks both rects for the stock draw and stops a paint later. The firmware's limits function gives 0..6, default 0 (stock
0..9, default 9); the page function, the long label and the value text show the setting, and the other texts still come.
Not covered: the render task, the frame copy and the LCD on the unit, the beat task's timing, saving the setting (muetze's test)."""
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
import patch_floor_breathing_line as bl  # noqa: E402
import patch_floor_mirror as fm  # noqa: E402
import patch_floor_tap_color as tc  # noqa: E402
import patch_floor_tuner as tu  # noqa: E402
from test_breathing_line import dim, hue, level, lift, mix, rgb  # noqa: E402
from test_floor_label_color import bl_target  # noqa: E402
from test_floor_mirror import machine  # noqa: E402

pytestmark = pytest.mark.firmware
ALL = 'click,dist_mix,auto_gain,di_blend,dsp_meter,tap_color,bpm,tuner,breathing_line,label_color,screen_mirror'
CASES = ('breathing_line', 'bpm,breathing_line', ALL)
REDRAW, HOME_VIEW, CLOCK = 0x2808a060, 0x2818c21c, 0x28156d10
WLOCK, WUNLOCK = 0x2808ee38, 0x2808ee44
STORE, LIMITS, PAGE_ID, LONG_LABEL = 0x284e80ac, 0x2814ea2c, 0x280c2cd8, 0x28094020
OBJ, VALUE, OUT = 0x29f00000, 0x29f01000, 0x29f02000
NODES = 0x29f04000                              # the two rects' nodes (0x28 B each)
FB, W = 0x285a3f50, 800
BACK = 0x1234
START_MS, FRAME_MS, HOME_GONE_MS, RATE = 2000, 40, 1000, 1074
MOTIONS = (0, 2, 3, 4, 5, 6, 1)                 # the Stomp's Type for each value
M32 = 0xffffffff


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
    """(its address, symbols): from the panel paint's call."""
    _, sym = m4asm.assemble_module(bl.SRC)
    return bl_target(e0, bl.PAINT_SITE) - sym['bl_paint'], sym


def elses(e0):
    va, sym = module(e0)
    return struct.unpack('<3I', rd(e0, va + sym['bl_else_tick'], 12))


def test_image(images):
    stock = images['']
    code, sym = m4asm.assemble_module(bl.SRC)
    assert bl_target(stock, bl.PAINT_SITE) == bl.PANEL_PAINT and bl_target(stock, bl.SLEEP_SITE) == bp.SLEEP
    # the blockwise comparison with the Stomp's source: test_floor_drift.py
    bp_code, bp_sym = m4asm.assemble_module(bp.SRC)
    tu_code, tu_sym = m4asm.assemble_module(tu.SRC)
    for names in CASES:
        e0 = images[names]
        va, _ = module(e0)
        assert va % 4 == 0 and bl.CODE_TOP - bl.ROOM <= va and va + len(code) <= bl.CODE_TOP
        assert rd(e0, va, sym['bl_else_tick']) == bytes(code[:sym['bl_else_tick']])
        assert rd(e0, va + sym['bl_data'], len(code) - sym['bl_data']) == bytes(code[sym['bl_data']:])
        assert bl_target(e0, bl.SLEEP_SITE) == va + sym['bl_tick'] and rd(e0, bl.SLEEP_SITE - 4, 4) == bl.SLEEP_ARG
        assert rd(e0, bl.PAINT_SITE - 4, 4) == bl.PAINT_BEFORE
        tick, paint, text = elses(e0)
        assert paint == bl.PANEL_PAINT | 1
        if names == 'breathing_line':
            assert (tick, text) == (bp.SLEEP | 1, 0)
        else:                                   # BPM's tick, then the value texts: BPM's, or the tuner's
            bpm_va = (struct.unpack('<I', rd(e0, bp.PAINT_LIT, 4))[0] & ~1) - bp_sym['bpm_paint']
            assert tick == (bpm_va + bp_sym['bpm_tick']) | 1
            if names == ALL:
                tu_va = bl_target(e0, tu.TAP_SITE) - tu_sym['tu_tap']
                assert text == (tu_va + tu_sym['tu_text']) | 1
            else:
                assert text == (bpm_va + bp_sym['bpm_text']) | 1
        assert struct.unpack('<H', rd(e0, bl.TBH, 2))[0] == (bl.LIMIT_CASE - tc.LIMITS_TBH) // 2
        assert rd(e0, bl.LIMIT_OWN, 6) == bl.LIMIT_OWN_STOCK and rd(e0, bl.LIMIT_CASE, 8) == bl.LIMIT_CASE_STOCK
        page = (127, 136) + ((118, 74, 122, bl.ID) if names == ALL else (bl.ID, bl.EMPTY, bl.EMPTY, bl.EMPTY))
        assert struct.unpack('<6H', rd(e0, bl.PAGE2, 12)) == page
        for table in bl.LABELS:
            assert rd(e0, table + bl.LABEL_LEN * bl.ID, bl.LABEL_LEN).rstrip(b'\0') == bl.LABEL
        assert rd(e0, bl.TEXT_FN, 8) == fm.jump(va + sym['bl_text'])


def rect(m, at, colour, x, y, w, h, shown=1, anchor=0, node=None):
    m.write(at, struct.pack('<5I2BxxI', colour, x & M32, y, w, h, anchor, shown, node or 0))
    if node:
        m.write(node, bytes(0x28))


def unit(m4emu, e0, value=1, home=1, thumb=(0xff0000, 200, 200)):
    """The emulated M4: the setting's record (type 2, value; None: not filled yet), the home view up or not, the divider as
    the stock leaves it (the track dimmed, the thumb in the block colour at x, w), a frame of BACK; stubs for the tick before,
    the panel paint, the redraw request, the clock, the widget lock."""
    m = machine(m4emu, e0)
    m.write(STORE + 40 * bl.ID + 8, struct.pack('<2I', 0 if value is None else 2, value or 0))
    m.u32(HOME_VIEW, home)
    rect(m, bl.TRACK, 0x630000, 0, 350, 800, 1, node=NODES)
    rect(m, bl.THUMB, thumb[0], thumb[1], 350, thumb[2], 2, node=NODES + 0x28)
    m.write(FB + 2 * W * 340, struct.pack('<H', BACK) * (W * 20))
    tick, paint, _ = elses(e0)
    for fn in (tick, paint, REDRAW, WLOCK, WUNLOCK):
        m.stub(fn)
    m.now = 0
    m.stub(CLOCK, lambda m: m.reg('r0', m.now))
    return m


def data(m, e0, at, value=None):
    """bl_data's word at byte at, or set it."""
    va, sym = module(e0)
    return m.u32(va + sym['bl_data'] + at, value)


def tick(m, e0, n=1):
    """n of the beat task's sleeps -> the repaints asked for."""
    before = elses(e0)[0]
    k, c = len(m.calls(REDRAW)), len(m.calls(before))
    for _ in range(n):
        m.call(bl_target(e0, bl.SLEEP_SITE) | 1, 1000)
    assert [x[0] for x in m.calls(before)[c:]] == [1000] * n
    return [x[:2] for x in m.calls(REDRAW)[k:]]


def paint(m, e0):
    """The panel's paint: the stock one once, then ours -> {(x, y): colour} of rows 348..353."""
    before = elses(e0)[1]
    n = len(m.calls(before))
    m.call(bl_target(e0, bl.PAINT_SITE) | 1, FB, FB)
    assert [c[:2] for c in m.calls(before)[n:]] == [(FB, FB)]
    return {(x, y): struct.unpack('<H', m.read(FB + 2 * (W * y + x), 2))[0] for y in range(348, 354) for x in range(W)}


def started(m, e0, phase=0, clock=0, cycles=0):
    """The line past its start, on the home view since the last tick: the boot count done, the phase and the clock as given."""
    data(m, e0, 24, START_MS + 1)
    data(m, e0, 28, 1)
    data(m, e0, 16, phase)
    data(m, e0, 12, clock)
    data(m, e0, 20, cycles)


def rgb555(c):
    return (c >> 19 & 31) << 10 | (c >> 11 & 31) << 5 | (c >> 3 & 31)


def strips(value, t16, base, cycles=0):
    """The strips' RGB555 colours by the Stomp's models: Type value's level in base's colour, or in the hues."""
    out = []
    for s in range(80):
        c = rgb(*hue((s * 16 // 5 + (t16 >> 8)) & 255)) if value == 6 else base
        out.append(rgb555(mix(dim(c), c, lift(level(MOTIONS[value], s, t16, cycles)))))
    return out


def check(frame, rows):
    """rows: {y: (x0, x1, colours)} drawn, else BACK."""
    for (x, y), c in frame.items():
        x0, x1, cols = rows.get(y, (0, 0, None))
        want = cols[x // 10] if x0 <= x < x1 else BACK
        assert c == want, f'({x}, {y}): {c:#06x}, not {want:#06x}'


@pytest.mark.parametrize('names', CASES)
def test_tick(m4emu, images, names):
    e0 = images[names]
    m = unit(m4emu, e0)
    assert tick(m, e0, 50) == []                                        # no paint on the home view yet
    paint(m, e0)                                                        # the first: the boot count starts
    assert data(m, e0, 0) == 0 and data(m, e0, 24) == 1
    assert tick(m, e0, START_MS - 1) == [] and tick(m, e0) == [(0, 1)]  # START_MS later: a paint to start the line
    paint(m, e0)
    assert data(m, e0, 0) == 1
    got = []
    for _ in range(10):                                                 # every FRAME_MS, each answered by a paint
        got.append(len(tick(m, e0, FRAME_MS)))
        paint(m, e0)
    assert got == [1] * 10
    m.u32(HOME_VIEW, 0)                                                 # another screen: none
    assert tick(m, e0, 2 * FRAME_MS) == []
    m.u32(HOME_VIEW, 1)                                                 # back: one at once, then the frames again
    assert tick(m, e0) == [(0, 1)]
    paint(m, e0)
    assert tick(m, e0, FRAME_MS) == [(0, 1)]
    n = len(tick(m, e0, HOME_GONE_MS + 100))                            # no paint answers: they stop HOME_GONE_MS
    assert n == HOME_GONE_MS // FRAME_MS - 1 and tick(m, e0, 100) == []  # after the last paint (a frame before these)
    paint(m, e0)                                                        # a paint: they go on
    assert tick(m, e0, FRAME_MS) == [(0, 1)]


@pytest.mark.parametrize('value', (None, 0, 7, 9))
def test_off(m4emu, images, value):
    """Off, before the boot fills the store and past the limits: the stock panel paint, nothing drawn, no repaints."""
    e0 = images['breathing_line']
    m = unit(m4emu, e0, value)
    started(m, e0)
    check(paint(m, e0), {})
    assert data(m, e0, 0) == 0 and tick(m, e0, 3 * FRAME_MS) == []
    assert m.calls(WLOCK) == [] and m.read(NODES + 0x24, 1) == b'\0'


def test_too_soon(m4emu, images):
    e0 = images['breathing_line']
    m = unit(m4emu, e0, 2)
    paint(m, e0)
    data(m, e0, 24, START_MS)
    check(paint(m, e0), {})
    assert data(m, e0, 0) == 0


@pytest.mark.parametrize('names', CASES)
@pytest.mark.parametrize('value', range(1, 7))
def test_paint(m4emu, images, names, value):
    """Each pattern at a few phases: the track's row and the thumb's two, strip by strip as the Stomp's models."""
    e0 = images[names]
    m = unit(m4emu, e0, value)
    for phase, us, cycles in ((0, 0, 0), (0x12345678, 1_000_000, 3), (0xfff00000, 300_000, 7)):
        started(m, e0, phase, 5_000_000, cycles)
        m.now = 5_000_000 + us
        p = phase + us * RATE
        t16 = (p & M32) >> 16
        cyc = cycles + (p >> 32 > 0)
        cols = strips(value, t16, 0xff0000, cyc)
        check(paint(m, e0), {350: (0, 800, cols), 351: (200, 400, cols)})
        assert data(m, e0, 0) == 1 and data(m, e0, 16) == p & M32 and data(m, e0, 20) == cyc
        assert len(m.calls(WLOCK)) == len(m.calls(WUNLOCK))


def test_paint_colour_and_place(m4emu, images):
    """The thumb's colour, wherever the thumb is: a narrow one at the right, one over the whole line."""
    e0 = images['breathing_line']
    for colour, x, w in ((0x00b0ff, 600, 200), (0xffffff, 0, 800), (0x12f0a0, 795, 100)):
        m = unit(m4emu, e0, 1, thumb=(colour, x, w))
        started(m, e0, 0x40000000)
        cols = strips(1, 0x4000, colour)
        check(paint(m, e0), {350: (0, 800, cols), 351: (x, min(x + w, 800), cols)})


def test_paint_hidden(m4emu, images):
    """A hidden rect, one not anchored at the top left, one out of the frame: skipped; one partly out: clipped."""
    e0 = images['breathing_line']
    m = unit(m4emu, e0, 6)
    cols = strips(6, 0, 0)
    for track, thumb, rows in (
            ({}, {'shown': 0}, {350: (0, 800, cols)}),
            ({'shown': 0}, {'shown': 0}, {}),
            ({'shown': 0}, {'anchor': 6}, {}),
            ({'anchor': 1}, {'x': -100, 'w': 150}, {350: (0, 50, cols), 351: (0, 50, cols)}),
            ({'shown': 0}, {'x': 900, 'w': 100}, {}),
            ({'shown': 0}, {'y': 478, 'h': 5}, {}),             # rows 478, 479: below the rows checked
    ):
        m.write(FB + 2 * W * 340, struct.pack('<H', BACK) * (W * 20))
        started(m, e0)
        rect(m, bl.TRACK, 0x630000, 0, 350, 800, 1, node=NODES, **track)
        place = dict(x=200, y=350, w=200, h=2)
        place.update({k: thumb.pop(k) for k in list(thumb) if k in place})
        rect(m, bl.THUMB, 0xff0000, place['x'], place['y'], place['w'], place['h'], node=NODES + 0x28, **thumb)
        check(paint(m, e0), rows)
    bottom = [struct.unpack('<H', m.read(FB + 2 * (W * y + 250), 2))[0] for y in (477, 478, 479)]
    assert bottom[1:] == [cols[25]] * 2 and bottom[0] != cols[25]


def test_paint_not_home(m4emu, images):
    """Another screen: the panel paint only, the state as it was."""
    e0 = images['breathing_line']
    m = unit(m4emu, e0, 2, home=0)
    started(m, e0)
    data(m, e0, 4, 5)
    check(paint(m, e0), {})
    assert data(m, e0, 0) == 0 and data(m, e0, 4) == 5 and m.calls(WLOCK) == []


def test_off_restores(m4emu, images):
    """Off while the line runs: both rects marked for the stock draw, one more paint, then still."""
    e0 = images['breathing_line']
    m = unit(m4emu, e0, 3)
    started(m, e0)
    paint(m, e0)
    assert data(m, e0, 0) == 1
    for node in (NODES, NODES + 0x28):
        m.write(node + 0x20, struct.pack('<I', 7))
    m.write(STORE + 40 * bl.ID + 12, struct.pack('<I', 0))
    locks = len(m.calls(WLOCK))
    m.write(FB + 2 * W * 340, struct.pack('<H', BACK) * (W * 20))
    check(paint(m, e0), {})
    assert data(m, e0, 0) == 2 and len(m.calls(WLOCK)) == locks + 1 == len(m.calls(WUNLOCK))
    for node in (NODES, NODES + 0x28):
        assert m.read(node + 0x20, 5) == bytes(4) + b'\1'
    assert tick(m, e0, FRAME_MS) == [(0, 1)]
    check(paint(m, e0), {})
    assert data(m, e0, 0) == 0 and tick(m, e0, 3 * FRAME_MS) == []


def test_colour_function(m4emu, images):
    """bl_colour against the model, plain colours and the hues, at every level."""
    e0 = images['breathing_line']
    va, sym = module(e0)
    m = unit(m4emu, e0)
    for base in (0xff0000, 0x00b0ff, 0x808080, M32):
        for s, t16, lvl in ((0, 0, 0), (13, 0x1234, 77), (79, 0xff00, 255), (40, 0x8000, 128)):
            c = rgb(*hue((s * 16 // 5 + (t16 >> 8)) & 255)) if base == M32 else base
            assert m.call((va + sym['bl_colour']) | 1, base, s, t16, lvl) == mix(dim(c), c, lift(lvl))


def find_page(m):
    """Preferences page 2 by the firmware's page function: (category, page 1) whose first two are 127, 136."""
    for cat in range(8):
        m.write(OUT, bytes(10) + bytes([cat, 1]))
        page = [m.call(PAGE_ID, OUT, k) for k in range(6)]
        if page[:2] == [127, 136]:
            return page
    raise AssertionError('no Preferences page 2')


@pytest.mark.parametrize('names', ('',) + CASES)
def test_settings_page(m4emu, images, names):
    """The setting as the unit shows it, by the firmware's own functions: its limits, place, label and value text."""
    e0 = images[names]
    m = machine(m4emu, e0)
    for sid, want in ((bl.ID, (9, 0, 9, 9) if names == '' else (0, 0, 6, 0)), (101, (0, 0, 6, 0))):
        m.write(OBJ, bytes(0x28))
        m.u32(OBJ + 4, sid)
        assert m.call(LIMITS, OBJ) == 0
        rec = struct.unpack('<10I', m.read(OBJ, 40))[2:]
        assert [x & 0xff for x in rec[0::2]] == [2, 2, 2, 2] and rec[1::2] == want      # value, min, max, default
    want = {'': [bl.EMPTY] * 4, ALL: [118, 74, 122, bl.ID]}.get(names, [bl.ID] + [bl.EMPTY] * 3)
    assert find_page(m) == [127, 136] + want
    m.call(LONG_LABEL, bl.ID, OUT, 27)
    assert m.read(OUT, 27).rstrip(b'\0') == (b'' if names == '' else bl.LABEL)

    stock = {(sid, v): text(machine(m4emu, images['']), sid, v) for sid in (25, 26, 27, 14) for v in (0, 1, 2)}
    assert {k: text(m, *k) for k in stock} == stock                     # the stock texts still come
    if names == '':
        return
    assert [text(m, bl.ID, v) for v in range(7)] == list(bl.NAMES)
    assert text(m, bl.ID, 9) == b'Off' and text(m, bl.ID, 1, 4) == b'Bre'
    if names == ALL:                                                    # and the tuner's, BPM's, Tap LED Color's, the meter's
        assert (text(m, tu.ACTIVATE, 1), text(m, bp.ID, 2), text(m, tc.ID, 6), text(m, 122, 2)) == \
            (b'Press', b'Large', b'Blue', b'Numbers')
    elif names == 'bpm,breathing_line':
        assert text(m, bp.ID, 1) == b'Small'


def text(m, sid, value, size=0x20):
    """The value text of value, typed as the firmware's limits type sid."""
    m.write(OBJ, bytes(0x28))
    m.u32(OBJ + 4, sid)
    assert m.call(LIMITS, OBJ) == 0
    m.write(VALUE, struct.pack('<2I', m.read(OBJ + 8, 1)[0], value))
    m.write(OUT, b'\xee' * 64)
    assert m.call(tc.TEXT_FN, sid, VALUE, OUT, size) == 0
    return m.read(OUT, 64).split(b'\0')[0]
