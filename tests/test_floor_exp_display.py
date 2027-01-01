"""floor_overlay feature exp_display (tools/patch_floor_exp_display.py, src/m4/floor/floor_exp_display.s) on both Floor bases, built
through floor_overlay.

The image: three functions' starts and two literals, nothing else beyond segment 0; both literals go on to the feature before.
The M4, the built image's own Entry 0 in the emulator: a controller's drive is kept for EXP 1..3 and goes on in the stock with its
arguments; a preset's load and a snapshot make them stale by EXP Position; the tick asks for a repaint only for a change, on Home;
the paint draws bars, names and numbers, nothing outside their places, clear of every output image a split can put there,
and wipes them once when switched off.
Not covered: the pedal task, the render task and the screen on the unit, saving the settings (muetze's test)."""
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for d in ('tools', 'tools/sharc', 'tests'):
    sys.path.insert(0, str(ROOT / d))
import floor_images as im  # noqa: E402
import floor_setting_ids as ids  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import patch_floor_exp_display as ep  # noqa: E402
import test_floor_bpm as tfb  # noqa: E402
from floor_images import machine  # noqa: E402
from patch_floor_mirror import jump  # noqa: E402

pytestmark = pytest.mark.firmware
ONE = 'exp_display'
TICK_LIT, HOME_LIT = ep.LITERALS[0][0], ep.LITERALS[1][0]
TICK, HOME = ep.LITERALS[0][1] & ~1, ep.LITERALS[1][1] & ~1
CLOCK, REDRAW, HOME_VIEW = 0x28156d10, 0x2808a060, 0x2818c21c
ONE_PATH, THE_PATH = 0x28091eac, 0x28091e88
TEXT = 0x2808c760
FB, W, H = 0x285a3f50, 800, 480
VIEW = 0x29f03000
POSITIONS = 66, 71, 72
SNAPSHT, PRESET, GLOBAL = range(3)
OFF, EXP1, EXP2, EXP3, AUTO = range(5)
PEDAL2, PEDAL3, ACTIVE = 0x28175a3a, 0x28175a4e, 0x281854e1         # a pedal in the jack of EXP 2, of EXP 3; the toe switch's state
BARS = (84, 192), (200, 308)                    # upper, lower; x 794..799
BOX = 755, 792                                  # the texts' columns
# the texts' first rows, upper and lower: the name over the number, None for the upper one: under an arrow, the number alone from ALONE on
PLAIN_AT, SPLIT_AT, BARE, ALONE = (166, 290), (183, 255), (None, 255), 195
COLOUR = {EXP1: 0x7c00, EXP2: 0x23e8, EXP3: 0x035e}
TRACK, MARK = 0x14a5, 0x294a
GLYPHS = {0x79e7: 'E', 0x5aad: 'X', 0x7be4: 'P', 0x7b6f: '0', 0x2c97: '1', 0x73e7: '2', 0x73cf: '3', 0x5bc9: '4', 0x79cf: '5', 0x79ef: '6',
          0x7249: '7', 0x7bef: '8', 0x7bcf: '9', 0x01c0: '-', 0: ' '}
IMAGES = [0x9e4 + 0x98 * p + 0x4c * k for p in (0, 1) for k in (0, 1)], [0xb14 + 0x98 * p + 0x4c * k for p in (0, 1) for k in (0, 1)]


@pytest.fixture(scope='module', params=['stock', 'unbound'])
def base(request):
    return request.param


def f2u(x):
    return struct.unpack('<I', struct.pack('<f', x))[0]


def before(e0, k):
    """The function literal k's entry goes on to, in the built Entry 0 e0; asserts that the literal is this feature's, the
    paint's behind update_screen."""
    code, sym = ep.module()
    lit, _, entry, goes_on, _ = ep.LITERALS[k]
    first = im.home_paint(e0) if lit == HOME_LIT else struct.unpack('<I', im.read(e0, lit, 4))[0]
    at = first - 1 - sym[entry]
    assert im.read(e0, at + sym[entry], 8) == code[sym[entry]:sym[entry] + 8]
    return struct.unpack('<I', im.read(e0, at + sym[goes_on], 4))[0] & ~1


class Unit:
    def __init__(self, m4emu, base, upper=EXP2, lower=EXP3, features=ONE, draw=None, alone=False):
        """alone: the features before this one on the tick and the paint are stubbed in the stock functions' place."""
        self.e0 = im.entry0(base, features)
        self.m = m = machine(m4emu, self.e0)
        self.us, self.single, self.path, self.draw = 0x1000, 0, 0, draw
        m.stub(CLOCK, lambda m: m.reg('r0', self.us))
        m.stub(REDRAW)
        self.next_tick, home = (before(self.e0, k) for k in (0, 1)) if alone else (TICK, HOME)
        m.stub(self.next_tick)
        m.stub(home, self.stock)
        m.stub(ONE_PATH, lambda m: m.reg('r0', self.single))
        m.stub(THE_PATH, lambda m: m.reg('r0', self.path))
        m.stub(TEXT, self.text)
        m.stub(ep.DRIVE + 8, self.passed, bytes.fromhex('bdec068b bde8f08f'))           # vpop {d8-d10}; pop {r4-r11, pc}
        for at in (ep.RESTORE + 8, ep.SNAPSHOT + 8):
            m.stub(at, self.passed, bytes.fromhex('bdec028b bde8f08f'))
        self.gone_on, self.texts, self.before = [], [], None
        self.fonts = tfb.fonts(kp.get_entry_swapped(im.base(base), 8))
        m.write(tfb.GLYPHS, self.fonts)
        m.u32(HOME_VIEW, 1)
        self.setting('upper', upper), self.setting('lower', lower)
        self.positions(SNAPSHT, SNAPSHT, SNAPSHT)
        self.layout(*PLAIN)
        m.write(FB, bytes(2 * W * H))

    def setting(self, key, value):
        _, cid, bit, bits = ids.field(f'exp_display.{key}')
        at, mask = ids.STORE + ids.RECORD * cid + ids.VALUE, (1 << bits) - 1 << bit
        self.m.u32(at, self.m.u32(at) & ~mask | value << bit)

    def positions(self, *values):
        for sid, v in zip(POSITIONS, values):
            self.m.u32(ids.STORE + ids.RECORD * sid + ids.VALUE, v)

    def layout(self, *shown):
        """The view's inputs and outputs: (0 input, 1 output; path; 0 upper, 1 lower; its middle's row; picture)."""
        self.m.write(VIEW, bytes(0x2000))
        for side, path, k, y, pic in shown:
            at = VIEW + IMAGES[side][2 * path + k]
            self.m.u32(at, pic), self.m.u32(at + 0x10, y), self.m.u8(at + 0x1d, 1)

    def passed(self, m):
        self.gone_on.append(tuple(m.reg(f'r{i}') for i in range(4)))

    def drive(self, ctl, x):
        args = 0x281b0000, ctl, 0, x if isinstance(x, int) else f2u(x)
        self.m.call(ep.DRIVE, *args)
        assert self.gone_on.pop() == args

    def load(self):
        self.m.call(ep.RESTORE, 1, 2, 3, 4)
        assert self.gone_on.pop() == (1, 2, 3, 4)

    def snapshot(self, busy=0):
        self.m.u8(VIEW + 0x4000 + 0x19b1, busy)
        self.m.call(ep.SNAPSHOT, VIEW + 0x4000, 2, 3, 4)
        assert self.gone_on.pop() == (VIEW + 0x4000, 2, 3, 4)

    def tick(self, n=1):
        """-> the repaints asked for"""
        k = len(self.m.calls(REDRAW))
        for _ in range(n):
            self.us += 10_000
            self.m.call(self.m.u32(TICK_LIT) & ~1, 0x11, 0x22, 0x33, 0x44)
            assert self.m.calls(self.next_tick)[-1] == (0x11, 0x22, 0x33, 0x44)
        asked = self.m.calls(REDRAW)[k:]
        assert all(c[:2] == (1, 0) for c in asked)
        return len(asked)

    def stock(self, m):
        assert (m.reg('r0'), m.reg('r1')) == (FB, VIEW)
        self.before = self.px()
        if self.draw:
            self.draw(m)
        m.reg('r0', 0x77)

    def text(self, m):
        x = [m.reg(f'r{i}') for i in range(4)] + m.stack_args(5)
        assert x[0] == FB and x[2] == 8 and x[7:] == [0, 1]         # drawn without its cells' black: they reach into the lower name
        self.texts.append((m.read(x[1], 8).split(b'\0')[0].decode(), *x[3:7]))

    def paint(self):
        self.texts = []
        assert self.m.call(self.m.u32(HOME_LIT) & ~1, FB, VIEW) == 0x77
        return self.texts

    def px(self):
        return struct.unpack(f'<{W * H}H', self.m.read(FB, 2 * W * H))

    def bar(self, side):
        """(its lit rows, whole or as an outline) or None for an empty track"""
        px = self.px()
        rows = [px[y * W + 794:y * W + 800] for y in range(*BARS[side])]
        colour = COLOUR[self.shown[side]]
        lit = [r for r in rows if colour in r]
        unlit = rows[:len(rows) - len(lit)]
        assert unlit == [(MARK if y == 54 else TRACK,) * 6 for y in range(len(unlit))]
        if all(set(r) == {colour} for r in lit):
            return len(lit), True
        assert set(lit[0]) == set(lit[-1]) == {colour} and set(lit[1:-1]) == {(colour, *[TRACK] * 4, colour)}
        return len(lit), False

    @property
    def shown(self):
        """The controllers the settings mean now"""
        pedal3, exp2 = self.m.read(PEDAL3, 1) != b'\0', self.m.read(ACTIVE, 1) == b'\2'
        auto = (EXP1 if exp2 else EXP2, EXP3) if pedal3 else (EXP1, EXP2)
        raw = [self.m.u32(ids.STORE + ids.RECORD * 57 + ids.VALUE) >> ids.field(f'exp_display.{k}')[2] & 7 for k in ('upper', 'lower')]
        return [next(a for a in (auto[k], auto[1 - k]) if a != raw[1 - k]) if raw[k] == AUTO else raw[k] for k in (0, 1)]

    def cells(self, x0, y0, n, colour):
        """n glyphs of 3 x 5 cells of 2 x 2 pixels, read off the frame: every pixel of a cell the same, in the colour or black"""
        px, out = self.px(), ''
        for x in range(x0, x0 + 8 * n, 8):
            bits = ''
            for y in range(y0, y0 + 10, 2):
                for c in range(x, x + 6, 2):
                    cell = {px[(y + j) * W + c + i] for j in (0, 1) for i in (0, 1)}
                    assert len(cell) == 1 and cell <= {0, colour}
                    bits += str(int(cell != {0}))
            out += GLYPHS[int(bits, 2)]
        return out

    def shows(self, place=PLAIN_AT):
        """[(name, number) of the upper, of the lower one], None for one that is Off, off the frame and the last paint's texts"""
        out, texts = [], list(self.texts)
        for ctl, top in zip(self.shown, place):
            if ctl == OFF:
                out.append(None)
                continue
            text, x, y, font, colour = texts.pop(0)
            assert (y, font, colour) == (top + 11 if top else ALONE, 0, 0x666666 if text == '--' else 0xffffff)
            wide = tfb.width(self.fonts, 0, text)
            assert BOX[0] <= x < x + wide <= BOX[1] and abs(2 * x + wide - 1546) <= 2
            out.append((self.cells(759, top, 4, COLOUR[ctl]) if top else '', text))
        assert not texts
        if place[0] is None:                                        # no name in the upper one's place
            px = self.px()
            assert not any(px[y * W + x] for x in range(*BOX) for y in range(ALONE, ALONE + 20))
        return out


@pytest.fixture
def make(m4emu, base):
    return lambda *a, **kw: Unit(m4emu, base, *a, **kw)


def test_entry0(base):
    """Beyond segment 0 only the three functions' starts and the two literals change."""
    a = im.entry0(base)
    out = kp.get_entry_swapped(ep.patch(im.base(base), log=lambda *_: None), 0)
    places = [(at, at + 8) for at, *_ in ep.HOOKS] + [(at, at + 4) for at, *_ in ep.LITERALS]
    ours = im.changed(a, out)
    assert len(ours) == 5 and all(any(lo <= x and y <= hi for lo, hi in places) for x, y in ours)
    for at, stock, _, _ in ep.HOOKS:
        assert at % 4 == 0 and im.read(a, at, 8).hex() == stock and im.read(out, at, 4) == jump(0)[:4]


def test_beside_every_other_feature(make, base):
    """With every feature the base takes: both literals are ours and go on to a feature before; a drive, the tick and the paint
    as without them."""
    e0 = im.entry0(base, im.every(base))
    for k, (_, stock, *_) in enumerate(ep.LITERALS):
        assert before(e0, k) != stock & ~1
    u = make(features=im.every(base), alone=True)
    u.paint()
    u.drive(EXP2, 1.0)
    u.drive(EXP3, 0.5)
    assert u.tick(5) == 1               # a repaint is asked for every 45 ms until it is drawn
    u.paint()
    assert u.tick(5) == 0
    assert u.shows() == [('EXP2', '100'), ('EXP3', '50')] and [u.bar(k) for k in (0, 1)] == [(108, True), (54, True)]


# ------------------------------------------------------------------ what it shows
@pytest.mark.parametrize('ctl', (EXP1, EXP2, EXP3))
@pytest.mark.parametrize('side', (0, 1))
def test_values(make, ctl, side):
    u = make(*((ctl, OFF) if side == 0 else (OFF, ctl)))
    for x, number, rows in ((0.0, 0, 0), (1.0, 100, 108), (0.5, 50, 54), (0.004, 0, 0), (0.006, 1, 1), (0.996, 100, 108), (1e-20, 0, 0), (0x80000000, 0, 0),
                            (1.5, 100, 108)):
        u.drive(ctl, x)
        u.paint()
        assert u.bar(side) == (rows, True), x
        one = f'EXP{ctl}', str(number)
        assert u.shows() == ([one, None] if side == 0 else [None, one])


def test_every_step(make):
    u = make(EXP1, OFF)
    for k in range(0, 128):
        x = struct.unpack('<f', struct.pack('<f', k / 127))[0]
        u.drive(EXP1, x)
        assert u.paint()[0][0] == str(int(x * 100 + 0.5)) and u.bar(0)[0] == int(x * 108 + 0.5)


def test_no_value_yet(make):
    u = make()
    u.drive(EXP3, 0.25)
    assert [(t[0], t[4]) for t in u.paint()] == [('--', 0x666666), ('25', 0xffffff)]
    assert u.bar(0) == (0, True) and u.shows() == [('EXP2', '--'), ('EXP3', '25')]


def test_the_number_alone(make):
    """Under the arrow of path 1's lower row to path 2, with path 2 split too, the upper number stands without its name."""
    u = make(EXP1, EXP3)
    u.layout(*LAYOUTS['lower row to 2B'][0])
    u.paint()
    assert u.shows(BARE) == [('', '--'), ('EXP3', '--')]
    u.drive(EXP1, 1.0), u.drive(EXP3, 0.07)
    u.paint()
    assert u.shows(BARE) == [('', '100'), ('EXP3', '7')]


def test_other_controllers_are_left(make):
    u = make(EXP1, EXP3)
    for ctl in (0, 4, 5, 8, 18, 70):
        u.drive(ctl, 0.7)
    assert [t[0] for t in u.paint()] == ['--', '--']


def test_off_is_stock(make):
    """Both Off: no pixel, no repaint, whatever the pedals do."""
    u = make(OFF, OFF)
    u.m.write(FB, b'\x34\x12' * (W * H))
    for x in (0.1, 0.9):
        for ctl in (1, 2, 3):
            u.drive(ctl, x)
        u.load(), u.snapshot()
        assert u.tick(20) == 0 and u.paint() == []
    assert set(u.px()) == {0x1234}


def test_nothing_outside_its_places(make):
    u = make(EXP1, EXP2)
    u.m.write(FB, b'\x34\x12' * (W * H))
    u.drive(EXP1, 0.6), u.drive(EXP2, 1.0)
    u.paint(), u.paint()
    px = u.px()
    allowed = {(x, y) for x in range(794, 800) for bar in BARS for y in range(*bar)} | {(x, y) for x in range(*BOX) for y in (*range(166, 196), *range(221, 251))}       # the meter's rows are not black
    assert all((x, y) in allowed for y in range(H) for x in range(W) if px[y * W + x] != 0x1234)


def test_off_takes_it_away_once(make):
    u = make()
    u.drive(EXP2, 0.5), u.drive(EXP3, 0.5)
    u.paint()
    u.setting('lower', OFF)
    u.paint()
    px = u.px()
    assert not any(px[y * W + x] for y in range(198, H) for x in range(W)) and u.shows() == [('EXP2', '50'), None]
    u.setting('upper', OFF)
    u.paint()
    assert not any(u.px())
    u.m.write(FB, b'\x11' * (2 * W * H))
    u.paint()
    assert set(u.px()) == {0x1111}


# ------------------------------------------------------------------ stale after a load or a snapshot
@pytest.mark.parametrize('position, after_load, after_snapshot', ((SNAPSHT, False, False), (PRESET, False, True), (GLOBAL, True, True)))
def test_stale(make, position, after_load, after_snapshot):
    """An outline until the pedal moves; the number stays."""
    u = make(EXP3, OFF)
    u.positions(*(position if k == 2 else (position + 1) % 3 for k in range(3)))
    for recall, whole in ((u.load, after_load), (u.snapshot, after_snapshot)):
        u.drive(EXP3, 0.5)
        u.paint()
        u.tick(10)
        recall()
        assert u.tick(10) == (0 if whole else 2)
        assert u.paint()[0][0] == '50' and u.bar(0) == (54, whole)
        u.drive(EXP3, 0.25)
        u.paint()
        assert u.bar(0) == (27, True)


def test_a_refused_snapshot_leaves_it(make):
    u = make(EXP1, OFF)
    u.drive(EXP1, 0.5)
    u.snapshot(busy=1)
    u.paint()
    assert u.bar(0) == (54, True)


def test_tiny_outlines(make):
    u = make(EXP1, OFF)
    for rows in (0, 1, 2, 3, 4):
        u.drive(EXP1, rows / 108)
        u.load()
        u.paint()
        assert u.bar(0) == (rows, rows < 3)


# ------------------------------------------------------------------ Auto
AUTOS = [(0, 0, EXP1, EXP2), (0, 1, EXP1, EXP2), (0, 2, EXP1, EXP2),    # no pedal in the EXP 3 jack, whatever the toe switch
         (1, 1, EXP2, EXP3), (1, 2, EXP1, EXP3), (1, 0, EXP2, EXP3)]    # one there: the one the built-in pedal is not on, and EXP 3
VALUES = {EXP1: (0.25, '25'), EXP2: (0.5, '50'), EXP3: (0.75, '75')}


def on_auto(make, pedal3=0, active=1, upper=AUTO, lower=AUTO):
    u = make(upper, lower)
    u.m.u8(PEDAL3, pedal3), u.m.u8(ACTIVE, active)
    for ctl, (x, _) in VALUES.items():
        u.drive(ctl, x)
    u.paint()
    return u


@pytest.mark.parametrize('pedal3, active, upper, lower', AUTOS)
def test_auto(make, pedal3, active, upper, lower):
    u = on_auto(make, pedal3, active)
    assert u.shown == [upper, lower]
    assert u.shows() == [(f'EXP{c}', VALUES[c][1]) for c in (upper, lower)]
    assert [u.bar(side) for side in (0, 1)] == [(round(108 * VALUES[c][0]), True) for c in (upper, lower)]
    assert u.px() == on_fixed(make, upper, lower)
    assert u.tick(50) == 0


def on_fixed(make, upper, lower):
    return on_auto(make, 0, 1, upper, lower).px()


def test_auto_follows_the_jack_and_the_toe_switch(make):
    """One repaint for each change that shows, no pedal moved; the frame is then the one with the two controllers set by hand."""
    u = on_auto(make)
    for pedal3, active, upper, lower, asks in ((0, 2, EXP1, EXP2, 0), (1, 2, EXP1, EXP3, 1), (1, 1, EXP2, EXP3, 1), (1, 0, EXP2, EXP3, 0),
                                               (1, 2, EXP1, EXP3, 1), (0, 2, EXP1, EXP2, 1), (0, 1, EXP1, EXP2, 0)):
        u.m.u8(PEDAL3, pedal3), u.m.u8(ACTIVE, active)
        assert u.tick(5) == asks, (pedal3, active)
        u.paint()
        assert u.px() == on_fixed(make, upper, lower)
        assert u.tick(20) == 0


def test_auto_on_one_side(make):
    """Beside Off or a pedal set by hand, Auto shows its own one of the pair, and the pair's other one when its own is set by hand."""
    for pedal3, active, up, low in AUTOS:
        for hand in (OFF, EXP1, EXP2, EXP3):
            for upper, lower, shown in ((AUTO, hand, [low if hand == up else up, hand]), (hand, AUTO, [hand, up if hand == low else low])):
                u = on_auto(make, pedal3, active, upper, lower)
                assert u.shown == shown and shown[0] != shown[1], (pedal3, active, upper, lower)
                assert u.px() == on_fixed(make, *shown)


def test_auto_makes_way_as_the_toe_switch_turns(make):
    """EXP 2 set by hand below, a pedal in the EXP 3 jack: the upper one is EXP 1 or, with the built-in pedal on EXP 1, EXP 3."""
    u = on_auto(make, 1, 2, AUTO, EXP2)
    assert u.shown == [EXP1, EXP2] and u.tick(20) == 0
    u.m.u8(ACTIVE, 1)
    assert u.tick(5) == 1
    u.paint()
    assert u.shown == [EXP3, EXP2] and u.px() == on_fixed(make, EXP3, EXP2)
    assert u.tick(20) == 0


def test_hand_set_pedals_ignore_the_jack(make):
    u = on_auto(make, 0, 1, EXP1, EXP2)
    before = u.px()
    for pedal3, active in ((1, 1), (1, 2), (0, 0)):
        u.m.u8(PEDAL3, pedal3), u.m.u8(ACTIVE, active)
        assert u.tick(20) == 0
        u.paint()
        assert u.px() == before


def test_auto_without_a_value(make):
    """The pedal just plugged in has posted nothing yet: its name with --."""
    u = make(AUTO, AUTO)
    u.m.u8(PEDAL3, 1), u.m.u8(ACTIVE, 1)
    u.paint()
    assert u.shows() == [('EXP2', '--'), ('EXP3', '--')]
    u.drive(EXP3, 1.0)
    assert u.tick(5) == 1
    u.paint()
    assert u.shows() == [('EXP2', '--'), ('EXP3', '100')]


TASK, RUNNING, READY = 0x2808b8ca, 0x28177add, 0x281802bc
ADC, POST, SLEEP, TOE = 0x28156ab8, 0x2808b668, 0x28156af0, 0x280b4e44


def test_the_stock_task_marks_the_jacks(make):
    """The firmware's own pedal task, run on readings: it sets and clears the bytes Auto goes by."""
    u = make(AUTO, AUTO)
    m, readings, left = u.m, [500, 1023, 1023], [0]
    m.stub(0x2808b7e0), m.stub(0x2808b6c0), m.stub(POST), m.stub(TOE), m.stub(0x280b5090)
    m.stub(0x28156960, lambda m: m.reg('r0', 512))
    m.stub(ADC, lambda m: m.reg('r0', readings[m.reg('r0') & 0xff]))

    def sleep(m):
        left[0] -= 1
        m.u8(RUNNING, left[0] > 0)
    m.stub(SLEEP, sleep)

    def run(n):
        left[0] = n
        m.u8(RUNNING, 1), m.u8(READY, 1)
        m.call(TASK)
        return m.read(PEDAL2, 1)[0], m.read(PEDAL3, 1)[0]
    assert run(40) == (0, 0)
    readings[2] = 400
    assert run(29) == (0, 0) and run(1) == (0, 1)               # 0.3 s
    u.paint()
    assert u.shown == [EXP2, EXP3]
    readings[2] = 1023
    assert run(1) == (0, 0)
    readings[1] = 400
    assert run(30) == (1, 0) and [c[1] for c in m.calls(TOE)] == [0]        # EXP 2's jack: the toe switch is off
    assert u.tick(5) == 1


# ------------------------------------------------------------------ the repaints
def test_repaints_only_for_a_change(make):
    u = make()
    u.drive(EXP2, 0.5), u.drive(EXP3, 0.5)
    u.paint()
    assert u.tick(50) == 0
    u.drive(EXP1, 0.9)                          # not shown
    u.drive(EXP2, 0.5 + 1e-5)                   # the same picture
    assert u.tick(50) == 0
    u.drive(EXP3, 0.6)
    assert u.tick(5) == 1
    u.paint()
    assert u.tick(50) == 0
    u.m.u32(HOME_VIEW, 0)
    u.drive(EXP3, 0.7)
    assert u.tick(50) == 0
    u.m.u32(HOME_VIEW, 1)
    assert u.tick(5) == 1


def test_repaints_at_most_every_50_ms(make):
    u = make()
    u.paint()
    n = 0
    for k in range(100):
        u.drive(EXP2, k / 100)
        asked = u.tick()
        n += asked
        if asked:
            u.paint()
    assert 18 <= n <= 21


# ------------------------------------------------------------------ the texts' place
IN, OUT, MULTI, OUT_MULTI, TO_2A, TO_2B = 0, 1, 0x62, 0xbe, 0xac, 0xb7
PLAIN = [(IN, 0, 0, 126, MULTI), (OUT, 0, 0, 126, OUT_MULTI), (IN, 1, 0, 270, MULTI), (OUT, 1, 0, 270, OUT_MULTI)]


def split(path, first=OUT_MULTI, second=OUT_MULTI):
    y = 126 + 144 * path
    return [(IN, path, 0, y - 36, MULTI), (IN, path, 1, y + 36, MULTI), (OUT, path, 0, y - 36, first), (OUT, path, 1, y + 36, second)]


LAYOUTS = {                                     # name: images, single path or None, the texts' place
    'plain': (PLAIN, None, PLAIN_AT),
    'path 1 split': (split(0) + PLAIN[2:], None, (183, 290)),
    'path 2 split': (PLAIN[:2] + split(1), None, (166, 255)),
    'both split': (split(0) + split(1), None, SPLIT_AT),
    'both split, upper row to 2A': (split(0, first=TO_2A) + split(1), None, SPLIT_AT),
    'path 1 to 2A': ([PLAIN[0], (OUT, 0, 0, 126, TO_2A), *PLAIN[2:]], None, PLAIN_AT),
    'lower row to 2B': (split(0, second=TO_2B) + split(1), None, BARE),
    'both rows to 2A': (split(0, TO_2A, TO_2A) + PLAIN[2:], None, (None, 290)),
    'path 1 alone': ([(IN, 0, 0, 198, MULTI), (OUT, 0, 0, 198, TO_2A)], 0, (134, 282)),
    'path 2 alone, path 1 hidden': ([(IN, 1, 0, 198, MULTI), (OUT, 1, 0, 198, OUT_MULTI), *PLAIN[:2]], 1, (149, 282)),
    'path 1 alone, split': ([(IN, 0, 0, 162, MULTI), (IN, 0, 1, 234, MULTI), (OUT, 0, 0, 162, OUT_MULTI), (OUT, 0, 1, 234, OUT_MULTI)], 0, (183, 282)),
    'path 1 alone, split, to 2A and 2B': ([(IN, 0, 0, 162, MULTI), (IN, 0, 1, 234, MULTI), (OUT, 0, 0, 162, TO_2A), (OUT, 0, 1, 234, TO_2B)], 0, (93, 282)),
}


def covers(images):
    """The pixels of the images: 36 columns; 38 rows, or 66 for an output to path 2."""
    return {(x, y) for side, _, _, mid, pic in images for h in [33 if 0xa6 <= pic <= 0xb7 else 19]
            for x in range((7, 757)[side], (43, 793)[side]) for y in range(mid - h, mid + h)}


@pytest.mark.parametrize('name', LAYOUTS)
def test_clear_of_inputs_and_outputs(make, name):
    images, single, place = LAYOUTS[name]
    u = make()
    if single is not None:
        u.single, u.path = 1, single
    u.layout(*images)
    u.drive(EXP2, 1.0), u.drive(EXP3, 1.0)
    texts = u.paint()
    assert u.shows(place) == [('EXP2' if place[0] else '', '100'), ('EXP3', '100')]
    px = u.px()
    drawn = {(x, y) for y in range(H) for x in range(W) if px[y * W + x]}
    drawn |= {(x, y) for _, x0, y0, _, _ in texts for x in range(x0, x0 + 27) for y in range(y0 + 2, y0 + 19)}      # the digits
    shown = [i for i in images if single is None or i[1] == single]
    assert not drawn & covers(shown)


def test_the_names_move_with_the_layout(make):
    """Another layout since: the old place goes black before the stock paints, so its images stay whole, and only once."""
    u = make()
    u.layout(*PLAIN)
    u.drive(EXP2, 1.0), u.drive(EXP3, 1.0)
    u.paint()
    for name, place in (('both split', SPLIT_AT), ('lower row to 2B', BARE), ('plain', PLAIN_AT)):
        u.layout(*LAYOUTS[name][0])
        u.paint()
        assert not any(u.before[y * W + x] for x in range(*BOX) for y in range(166, 320))
        assert u.shows(place) == [('EXP2' if place[0] else '', '100'), ('EXP3', '100')]


def test_a_layout_that_changes_during_a_paint(make):
    """The split arrives behind the start of a paint, which draws its images, once: the next paints wipe nothing out of them (seen on a unit,
    2026-12-28)."""
    images = LAYOUTS['both split'][0]
    icons = sorted(p for p in covers(images) if p[0] >= 757)

    def split_now(m):
        if not u.drawn:
            u.layout(*images)
            for x, y in icons:
                m.write(FB + 2 * (y * W + x), b'\x10\x42')
            u.drawn = True
    u = make()
    u.layout(*PLAIN)
    u.drive(EXP2, 1.0), u.drive(EXP3, 1.0)
    u.paint()
    u.drawn, u.draw = False, split_now
    for _ in range(3):
        u.paint()
        px = u.px()
        assert all(px[y * W + x] == 0x4210 for x, y in icons) and u.shows(SPLIT_AT) == [('EXP2', '100'), ('EXP3', '100')]


def test_the_meters_bars_unlit(m4emu, base):
    """Bars of the gain reduction meter that reach under the lower text (gr_top): it stays over path 2's output, lit or not, and does not move
    for bars that end below it, nor beside other outputs that leave it there anyway."""
    u = Unit(m4emu, base, features=im.every(base))
    at = im.home_paint(u.e0) - 1 - ep.module()[1]['exp_home']
    top = u.m.u32(at + ep.module()[1]['exp_gr_top'])
    side = u.m.u32(top + 4)
    assert top and [u.m.u32(side + k) for k in (0, 4)] == [0, 0]            # gr_exp right behind it
    u.m.u32(at + ep.module()[1]['exp_next_home'], HOME | 1)            # the stand-in for the paints before ours, the meter's too
    u.layout(*PLAIN)
    for row, place in ((0, 290), (320, 290), (319, 221), (314, 221), (308, 221), (0, 290)):
        u.m.u32(top, row)
        for _ in range(2):
            u.paint()
            assert u.shows((166, place))[1] == ('EXP3', '--'), row
    u.layout(*LAYOUTS['both split'][0])
    for row in (308, 0):
        u.m.u32(top, row)
        u.paint()
        assert u.shows(SPLIT_AT)[1] == ('EXP3', '--')


def test_the_meter_beside_the_lower_text(make):
    """What the gain reduction meter has on the screen from row 308 on, its numbers: the lower text goes over path 2's output, and comes back."""
    def light(m):
        if u.lit is not None:
            m.write(FB + 2 * (u.lit[1] * W + u.lit[0]), b'\x10\x42')
    for at in ((755, 308), (755, 312), (791, 319)):
        u = make(draw=light)
        u.lit = None
        u.layout(*PLAIN)
        u.paint()
        assert u.shows()[1] == ('EXP3', '--')
        u.lit = at
        for _ in range(2):
            u.paint()
            assert u.shows((166, 221))[1] == ('EXP3', '--') and u.px()[at[1] * W + at[0]] == 0x4210
        u.m.write(FB + 2 * (at[1] * W + at[0]), bytes(2))
        u.lit = None
        u.paint()
        assert u.shows()[1] == ('EXP3', '--')


def test_the_picture_ids(base):
    """The pictures of an output to path 2 are the tall ones, and the only ones."""
    import image_store
    if im.base(base) is None:
        pytest.skip(f'{im.VARS[base]} not set or no clang')
    e8 = kp.get_entry_swapped(im.base(base), 8)
    names = image_store.names(e8)
    assert [i for i, n in enumerate(names) if n.startswith(b'Block_OutPath2')] == list(range(0xa6, 0xb8))
    sizes = {n: struct.unpack_from('<2I', e8, image_store.record_at(e8, i) + 20) for i, n in enumerate(names) if n.startswith((b'Block_In', b'Block_Out'))}
    assert {s for n, s in sizes.items() if n.startswith(b'Block_OutPath2')} == {(36, 66)}
    assert {s for n, s in sizes.items() if not n.startswith(b'Block_OutPath2')} == {(36, 38)}
