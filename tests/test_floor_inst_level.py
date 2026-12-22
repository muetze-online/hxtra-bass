"""floor_overlay feature inst_level (tools/patch_floor_inst_level.py, src/m4/floor/floor_inst_level.s) on the stock Floor base
(HELIX_FLOOR_HXF), alone and beside every other feature with settings, built through floor_overlay.

The built image's own Entry 0 runs in the emulator. Real code: the Global Settings' setter, reset, limits, knob turn, press, value
text, labels, page function and the function that sends a path's source. Stubbed: the parameter functions (they record what goes
to the DSP), locks, log, the setter's notices, the knobs' widgets.
Gegenproben: the stock image sends no gain; other settings turn, press and read as in the stock image; other sources get 0 dB.
Not covered: the DSPs themselves, a preset load on the unit, saving, the screen (muetze's test).
Checked 2026-12-22."""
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
import patch_floor_inst_level as il  # noqa: E402
import patch_floor_mirror as fm  # noqa: E402
from test_floor_menu import hx_pages, limits, value_text  # noqa: E402
from test_floor_mirror import machine  # noqa: E402

pytestmark = pytest.mark.firmware
ALL = 'dist_mix,auto_gain,dsp_meter,tap_color,bpm,tuner,gr,breathing_line,preset_color,long_press,inst_level'
CASES = ('inst_level', ALL)
STOCK = (100, 1)                    # the stock's defaults of ACTIVE and LEVEL
SELECT, SETTER, RESET, TURN, CLICK, PAINT, TEXT = (va for va, *_ in il.JUMPS)
STORE, CTX_PTR = 0x284e80ac, 0x282c69b0
CTX, PCTX, VALUE, OUT, PANEL, APPS = 0x29f00000, 0x29f01000, 0x29f02000, 0x29f03000, 0x29f04000, 0x29e00000
APP_SIZE, PATH_SIZE, INSTANCE, N_APPS = 0xb424, 0x150, 0xac8, 0x16878
FIND, SEND, NOTICE = 0x28116768, 0x281167bc, 0x2813b360
PAD_SWITCH = 0x2808c0a4                         # (setting, on): the input pad itself
SLOT_TEXT, SLOT_RING = 0x280cde30, 0x280cd8c4
GUITAR, MULTI, USB, RETURN1 = 2, 1, 14, 7
GLOBAL_PAD, NUMBERING = 0x1f, 27


@pytest.fixture(scope='module')
def images():
    """{features: Entry 0}, stock under ''"""
    stock = os.environ.get('HELIX_FLOOR_HXF')
    if not stock or not os.path.exists(stock) or not os.path.exists(m4asm.CLANG):
        pytest.skip('HELIX_FLOOR_HXF not set or no clang')
    data = kp.load_l6ia_from_any(stock)[0]
    return {'': kp.get_entry_swapped(data, 0),
            **{names: kp.get_entry_swapped(fo.overlay(data, names.split(',')), 0) for names in CASES}}


class Unit:
    """The emulated M4 with the DSP model's two apps; .sent: {(app, path): gain in dB} of what went out since the last look."""

    def __init__(self, m4emu, e0, apps=2):
        self.m, self.sends, self.slots = machine(m4emu, e0), [], []
        m = self.m
        m.write(CTX, struct.pack('<4I', APPS if apps else 0, 0, 0, PCTX))
        m.write(APPS + N_APPS, bytes([apps]))
        m.u32(CTX_PTR, CTX)
        for a in range(apps):
            app = APPS + a * APP_SIZE
            m.u32(app + INSTANCE, 0x1000 + a)
            for h in range(8):
                m.u32(app + INSTANCE + 4 + 4 * h, 0x500 + h)

        def find(m):                                            # (context, instance, name, &handle)
            assert m.reg('r0') == PCTX + 4
            m.u32(m.reg('r3'), m.reg('r2') + 0x10000)
            m.reg('r0', 0)

        def send(m):
            t, v = m.read(m.reg('r3'), 1)[0], m.read(m.reg('r3') + 4, 4)
            self.sends.append((m.reg('r1'), m.reg('r2'), t, v))
            m.reg('r0', 0)

        def zero(m):
            m.reg('r0', 0)

        def text(m):
            self.slots.append((m.reg('r0'), m.read(m.reg('r1'), 16).split(b'\0')[0]))

        def ring(m):
            self.slots.append((m.reg('r0'), round(struct.unpack('<f', struct.pack('<I', m.reg('r1')))[0], 4)))
        for fn, h in ((FIND, find), (SEND, send), (NOTICE, zero), (0x2811d7dc, zero), (0x10009388, None), (0x10009418, None),
                      (0x100106b8, zero), (0x10089148, None), (0x10089168, None), (0x2809300c, zero), (0x2809305c, zero),
                      (0x2808c280, None), (PAD_SWITCH, zero), (0x2811d67c, zero), (0x2811d750, zero), (SLOT_TEXT, text), (SLOT_RING, ring)):
            m.stub(fn, h)
        assert m.call(RESET) == 0                               # the boot fills the store with the defaults
        self.sends.clear()

    @property
    def sent(self):
        names = {0x10000 + 4178: 0, 0x10000 + 4179: 1}          # the Entry 3 strings of inputGain.0 and .1
        out = {(i - 0x1000, names[h]): struct.unpack('<f', v)[0] for i, h, t, v in self.sends if h in names and t == 3}
        self.sends.clear()
        return out

    def select(self, app, path, source):
        assert self.m.call(SELECT, CTX, APPS + app * APP_SIZE, path, source) == 0
        return self.sent

    def setting(self, sid, value, source=1):
        self.m.write(VALUE, struct.pack('<2I', self.m.read(STORE + 40 * sid + 8, 1)[0], value))
        assert self.m.call(SETTER, CTX, sid, VALUE, source) == 0
        return self.sent

    def turn(self, sid, clicks):
        """clicks of a knob whose stock step takes 4 -> (changed, what was sent)"""
        return self.m.call(TURN, sid, clicks & 0xffffffff, 1), self.sent

    def text(self, sid, value=None, size=0x20):
        self.m.write(VALUE, struct.pack('<2I', self.m.read(STORE + 40 * sid + 8, 1)[0], self.raw(sid) if value is None else value))
        self.m.write(OUT, b'\xee' * 64)
        assert self.m.call(TEXT, sid, VALUE, OUT, size) == 0
        return self.m.read(OUT, 64).split(b'\0')[0].decode()

    def raw(self, sid):
        return self.m.u32(STORE + 40 * sid + 12)


@pytest.fixture(params=CASES)
def unit(request, m4emu, images):
    u = Unit(m4emu, images[request.param])
    for app in (0, 1):
        for path in (0, 1):
            u.select(app, path, GUITAR)
    return u


@pytest.mark.parametrize('names', ('',) + tuple(CASES))
def test_defaults_are_the_stocks(m4emu, images, names):
    """Every unit has the stock's defaults of the two spare IDs in its saved settings, so they have to mean Inst 1 and 0 dB."""
    u = Unit(m4emu, images[names])
    assert [u.raw(sid) for sid in (il.ACTIVE, il.LEVEL)] == list(STOCK)


def every(db):
    return {(a, p): db for a in (0, 1) for p in (0, 1)}


def test_settings(m4emu, images):
    """Place, labels, limits; the Guitar Pad's range is wider only with the feature, its default stays Global."""
    for names, e0 in images.items():
        m = machine(m4emu, e0)
        assert ([il.ACTIVE, il.LEVEL] in hx_pages(m)) == bool(names)
        done, types, (value, low, top, default) = limits(m, il.PAD)
        assert done == 0 and (value, low, default) == (0, 0, 0) and top == (il.PAD_TOP if names else 2)
        if names:
            for sid, label, top, default in il.SETTINGS:
                assert limits(m, sid) == (0, [2] * 4, (default, 0, top, default))
                m.call(0x28094020, sid, OUT, 27)
                assert m.read(OUT, 27).rstrip(b'\0') == label


def test_every_pad_value(m4emu, images):
    """0..2 keep the stock texts and give no level; 3..50 are the Stomp's -12..+12 dB without 0."""
    u, stock = Unit(m4emu, images['inst_level']), Unit(m4emu, images[''])
    u.select(0, 0, GUITAR)
    dbs = [i / 2 for i in range(-24, 25) if i]
    for value in range(il.PAD_TOP + 1):
        db = dbs[value - 3] if value > 2 else 0.0
        assert u.setting(il.PAD, value)[0, 0] == db, value
        assert u.text(il.PAD) == ('%+.1fdB' % db if value > 2 else stock.text(il.PAD, value)), value
    assert u.text(il.PAD, 50, 5) == '+12.' and u.text(il.PAD, 50, 1) == ''


def test_levels(unit):
    """Every step of Instr. Level over the knob, up and down, stops at its ends; it reaches all four paths."""
    u = unit
    assert (u.text(il.ACTIVE), u.text(il.LEVEL)) == ('Inst 1', '0.0dB')
    for direction, n in ((4, 30), (-4, 60), (4, 30)):
        for _ in range(n):
            changed, sent = u.turn(il.LEVEL, direction)
            db = next(iter(sent.values()))
            assert changed == 1 and sent == every(db)
            assert u.text(il.LEVEL) == ('%+.1fdB' % db if db else '0.0dB')
        if n != 30 or direction < 0 or db:
            assert abs(db) == 15.0 and u.turn(il.LEVEL, direction) == (0, {})
    assert db == 0.0
    assert u.turn(il.LEVEL, 1) == (0, {})                       # less than a step


def test_each_instrument_keeps_its_own(unit):
    """Seven levels, set one after the other, come back with their instrument; a press clears the picked one's only."""
    u = unit
    steps = (3, -30, 30, -1, 7, -12, 25)
    for i, n in enumerate(steps):
        if i:
            assert u.turn(il.ACTIVE, 4)[0] == 1
        assert u.text(il.ACTIVE) == f'Inst {i + 1}' and u.text(il.LEVEL) == '0.0dB'
        for _ in range(abs(n)):
            u.turn(il.LEVEL, 4 if n > 0 else -4)
    assert u.turn(il.ACTIVE, 4) == (0, {})
    for i in reversed(range(7)):
        assert u.text(il.LEVEL) == '%+.1fdB' % (steps[i] / 2)
        if i:
            assert u.turn(il.ACTIVE, -4) == (1, every(steps[i - 1] / 2))
    u.m.call(CLICK, CTX, il.LEVEL, 1)
    assert u.sent == every(0.0) and u.text(il.LEVEL) == '0.0dB'
    u.turn(il.ACTIVE, 8)
    assert u.text(il.ACTIVE) == 'Inst 3' and u.text(il.LEVEL) == '+15.0dB'
    u.m.call(CLICK, CTX, il.ACTIVE, 1)
    assert u.sent == every(0.0) and u.text(il.ACTIVE) == 'Inst 1'
    for i in range(1, 7):
        assert u.turn(il.ACTIVE, 4) == (1, every(steps[i] / 2))
    assert u.m.call(RESET) == 0
    assert u.sent == every(0.0) and (u.raw(il.ACTIVE), u.raw(il.LEVEL)) == STOCK


def test_sum_and_sources(unit):
    """Level and Guitar Pad add up to +20 dB at most; only Guitar and Multi get it, whichever way the source comes."""
    u = unit
    for _ in range(30):
        u.turn(il.LEVEL, 4)
    assert u.setting(il.PAD, 50, source=8) == every(20.0)
    assert u.setting(il.PAD, 3, source=8) == every(3.0)
    assert u.setting(il.PAD, 2, source=8) == every(15.0)
    for source in range(17):
        want = 15.0 if source in (GUITAR, MULTI) else 0.0
        if source in (GUITAR, MULTI, USB, RETURN1):
            assert u.select(1, 1, source) == {(1, 1): want}
    u.select(0, 1, MULTI)
    assert u.setting(il.PAD, 3) == {**every(3.0), (1, 1): 0.0}


@pytest.mark.parametrize('names', CASES)
def test_boot(m4emu, images, names):
    """Saved values come before any app is there: nothing is sent; the apps get the level with their paths' sources."""
    u = Unit(m4emu, images[names], apps=0)
    assert u.setting(il.LEVEL, 0b111100 ^ STOCK[1], 0) == {} and u.setting(il.ACTIVE, STOCK[0], 0) == {}
    u = Unit(m4emu, images[names])
    assert u.setting(il.LEVEL, 0b111100 ^ STOCK[1], 0) == {}    # apps without an Input block yet
    assert u.select(0, 0, GUITAR) == {(0, 0): -2.0}
    u.m.u32(APPS + INSTANCE, 0)
    assert u.setting(il.LEVEL, 0b111000 ^ STOCK[1], 0) == {}


@pytest.mark.parametrize('names', CASES)
def test_garbage(m4emu, images, names):
    """Records nobody here wrote: an eighth instrument is the first, a level past the ends the end."""
    u = Unit(m4emu, images[names])
    u.select(0, 0, GUITAR)
    assert u.setting(il.LEVEL, 0b011111 ^ STOCK[1])[0, 0] == 15.0 and u.setting(il.LEVEL, 0b100000 ^ STOCK[1])[0, 0] == -15.0
    u.setting(il.ACTIVE, 7 ^ STOCK[0])
    assert u.text(il.ACTIVE) == 'Inst 1' and u.text(il.LEVEL) == '-15.0dB'
    assert u.setting(il.PAD, 0x80)[0, 0] == -15.0


def test_paint(unit):
    """The two slots: text and ring; the instrument's repaints the level's beside it. Another setting's slot is the stock's."""
    u = unit
    page = next(i for i, ids in enumerate(hx_pages(u.m)) if ids == [il.ACTIVE, il.LEVEL])
    u.m.write(PANEL, bytes(10) + bytes([6, page]))
    u.turn(il.ACTIVE, 12)
    u.turn(il.LEVEL, 4 * 15)
    u.m.call(PAINT, PANEL, 1)
    assert u.slots == [(1, b'+7.5dB'), (1, .75)]
    u.slots.clear()
    u.m.call(PAINT, PANEL, 0)
    assert u.slots == [(0, b'Inst 4'), (0, .5), (1, b'+7.5dB'), (1, .75)]


def test_others_as_stock(m4emu, images):
    """The stock image sends no gain; other settings' knob, press, slot and text do the same in both images."""
    seen = []
    for names in ('', 'inst_level'):
        u = Unit(m4emu, images[names])
        assert names or (u.select(0, 0, GUITAR), u.setting(GLOBAL_PAD, 1), u.setting(il.PAD, 1)) == ({}, {}, {})
        assert u.m.call(RESET) == 0
        out = []
        for sid in (GLOBAL_PAD, NUMBERING, 73):
            for clicks in (4, -4, 4):
                out.append((u.turn(sid, clicks), u.raw(sid), u.text(sid)))
            u.m.call(CLICK, CTX, sid, 1)
            out.append(u.raw(sid))
        for cat in range(2):
            u.m.write(PANEL, bytes(10) + bytes([cat, 0]))
            for slot in range(3):
                u.m.call(PAINT, PANEL, slot)
        seen.append((out, u.slots))
    assert seen[0] == seen[1] and seen[0][1]
    assert value_text(machine(m4emu, images['inst_level']), NUMBERING, 0)
