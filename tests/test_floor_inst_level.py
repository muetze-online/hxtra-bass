"""floor_overlay feature inst_level (tools/patch_floor_inst_level.py, src/m4/floor/floor_inst_level.s) on the stock Floor base
(HELIX_FLOOR_HXF), alone and beside every other feature with settings, built through floor_overlay.

The built image's own Entry 0 runs in the emulator. Real code: the Global Settings' setter, reset, limits, knob turn, press, value
text, labels, page function and the function that sends a path's source. Stubbed: the parameter functions (they record what goes
to the DSP), locks, log, the setter's notices, the knobs' widgets.
Gegenproben: the stock image sends no gain; other settings turn, press and read as in the stock image; other sources get 0 dB.
The names: real are also the editor's page and buttons, the settings' save task and the whole file code down to its sector reads and
writes, which go to a dict here (Flash).
Not covered: the DSPs themselves, a preset load on the unit, the flash itself, the screen (muetze's test).
Checked 2026-12-23."""
import os
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for d in ('tools', 'tools/sharc'):
    sys.path.insert(0, str(ROOT / d))
import floor_images  # noqa: E402
import floor_overlay as fo  # noqa: E402
import hxedit_settings as hs  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import m4asm  # noqa: E402
import patch_floor_inst_level as il  # noqa: E402
import patch_floor_mirror as fm  # noqa: E402
import usb_commands  # noqa: E402
from floor_images import machine  # noqa: E402
from test_floor_menu import hx_pages, hx_places, limits, value_text  # noqa: E402

pytestmark = pytest.mark.firmware
ALL = 'dist_mix,auto_gain,dsp_meter,tap_color,bpm,tuner,gr,breathing_line,preset_color,long_press,inst_level'
CASES = ('inst_level', ALL)
STOCK = (100, 1)                    # the stock's defaults of ACTIVE and LEVEL
SELECT, SETTER, RESET, TURN, CLICK, PAINT, TEXT, DRAW, KEY, _, LOAD = (va for va, *_ in il.JUMPS)
STORE, CTX_PTR = 0x284e80ac, 0x282c69b0
CTX, PCTX, VALUE, OUT, PANEL, APPS = 0x29f00000, 0x29f01000, 0x29f02000, 0x29f03000, 0x29f04000, 0x29e00000
APP_SIZE, PATH_SIZE, INSTANCE, N_APPS = 0xb424, 0x150, 0xac8, 0x16878
FIND, SEND, NOTICE = 0x28116768, 0x281167bc, 0x2813b360
PAD_SWITCH = 0x2808c0a4                         # (setting, on): the input pad itself
SLOT_TEXT, SLOT_RING = 0x280cde30, 0x280cd8c4
GUITAR, MULTI, USB, RETURN1 = 2, 1, 14, 7
GLOBAL_PAD, NUMBERING = 0x1f, 27
# the name editor and the settings' partition
EDITOR, EVENT, HOLDER, VIEW, SHOWN_PANEL = 0x2818a380, 0x29f05000, 0x29f05100, 0x2818a32f, 0x2818a32e
CANCEL, DELETE, INSERT, SAVE, PRESS, RELEASE = 0xc, 0xd, 0xe, 0x11, 1, 2
SAVE_TASK, SAVE_DUE, UNSAVED, NO_COPY = 0x2814f14c, 0x284e9650, 0x284e80a5, 0x284e9644
MAIN_SAVE, APPLY, FACTORY_CALL = 0x280fa4cc, 0x28150914, 0x280c394e
SECTOR_OPEN, SECTOR_CLOSE, FILES, FILE_SECTORS = 0x1000446c, 0x10004510, 0x1ec82, 0x14
WIDGETS = (0x2808de24, 0x2808e4c4, 0x2808ee38, 0x2808ee44, 0x280cf450, 0x2808a060, 0x2808a0e0, 0x2808c1a4, 0x2808c248)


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
        assert any(p[:2] == [il.ACTIVE, il.LEVEL] for p in hx_pages(m)) == bool(names)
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
    u.m.call(CLICK, CTX, il.ACTIVE, 8)                          # not from the unit's own knob, which opens the name editor
    assert u.sent == every(0.0) and u.text(il.ACTIVE) == 'Inst 1'
    for i in range(1, 7):
        assert u.turn(il.ACTIVE, 4) == (1, every(steps[i] / 2))
    assert u.m.call(RESET) == 0
    assert u.sent == every(0.0) and (u.raw(il.ACTIVE), u.raw(il.LEVEL)) == STOCK


def test_the_window_packs_the_records_as_the_unit_reads_them(unit):
    """tools/hxedit_settings._floor_instruments has the places, widths and stock defaults of the two records written by hand, for the
    Global Settings window of a patched HX Edit. Here each of its eight settings goes through every choice: packed as the window
    packs it, the unit shows that choice, and what the unit's own knob stores reads back as the same in the window."""
    u = unit
    fields = hs._floor_instruments([{'id': il.ACTIVE, 'name': 'Active Instr.'}, {'id': il.LEVEL, 'name': 'Instr. Level'}])
    assert [f['name'] for f in fields] == ['Active Instrument'] + [f'Inst {n + 1} Level' for n in range(7)]
    held = dict(zip((il.ACTIVE, il.LEVEL), STOCK))

    def read(f):
        sid, first, bits = f['field']
        return f['reads'][u.raw(sid) >> first & (1 << bits) - 1]

    def window(f, value):
        sid, first, bits = f['field']
        held[sid] = held[sid] & ~((1 << bits) - 1 << first) | f['stores'][value - f['min']] << first
        u.setting(sid, held[sid])
    active, *levels = fields
    assert [read(f) for f in fields] == [0] * 8                 # the stock's defaults
    for n, level in enumerate(levels):
        window(active, n)
        assert u.text(il.ACTIVE) == dict(active['choices'])[n] and u.text(il.LEVEL) == '0.0dB'
        for value, text in level['choices']:
            window(level, value)
            assert u.text(il.LEVEL) == text.replace(' ', '') and read(level) == value, (level['name'], value)
        window(level, n - 3)                                    # seven levels at once: none is another's
    assert [read(f) for f in fields] == [6] + [n - 3 for n in range(7)]
    for n in reversed(range(7)):                                # and the unit's own knobs, read by the window
        assert read(active) == n and u.text(il.LEVEL) == dict(levels[n]['choices'])[n - 3].replace(' ', '')
        u.turn(il.LEVEL, 4)
        assert read(levels[n]) == n - 2
        u.turn(il.ACTIVE, -4)
    assert [read(f) for f in levels] == [n - 2 for n in range(7)]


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
    place = next(place for place, ids in hx_places(u.m).items() if ids[:2] == [il.ACTIVE, il.LEVEL])
    u.m.write(PANEL, bytes(10) + bytes(place))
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


class Flash:
    """The sectors behind the partition's file code, as the driver's handles read and write them; .written: the sectors a
    write went to. cut: writes that still get through, for a power cut."""

    def __init__(self, fill=0xff):
        self.bytes, self.fill, self.written, self.cut, self.pos = {}, fill, set(), None, {}

    def on(self, m):
        table, at = 0x29f06000, {}
        for i, fn in enumerate((self.read, self.write, self.seek, self.sync)):
            stub = 0x29f06100 + 16 * i
            m.u32(table + 4 * i, stub | 1)
            m.stub(stub, lambda m, fn=fn: fn(m, at))

        def start(m):
            at[m.reg('r0')] = m.reg('r3') * 0x200
            self.pos[m.reg('r0')] = 0
            m.u32(m.reg('r0'), table)
            m.u32(m.reg('r0') + 4, m.reg('r3'))         # as the driver: the sector it was opened at
            m.reg('r0', 0)
        m.stub(SECTOR_OPEN, start)
        m.stub(SECTOR_CLOSE, lambda m: m.reg('r0', 0))

    def read(self, m, at):
        h, to, n = m.reg('r0'), m.reg('r1'), m.reg('r2')
        m.write(to, bytes(self.bytes.get(at[h] + self.pos[h] + i, self.fill) for i in range(n)))
        self.pos[h] += n
        m.reg('r0', n)

    def write(self, m, at):
        h, data = m.reg('r0'), m.read(m.reg('r1'), m.reg('r2'))
        if self.cut is None or self.cut > 0:
            for i, b in enumerate(data):
                self.bytes[at[h] + self.pos[h] + i] = b
                self.written.add((at[h] + self.pos[h] + i) // 0x200)
            self.cut = self.cut and self.cut - 1
        self.pos[h] += len(data)
        m.reg('r0', len(data))

    def seek(self, m, at):
        assert m.reg('r2') == 0
        self.pos[m.reg('r0')] = m.reg('r1')
        m.reg('r0', 0)

    def sync(self, m, at):
        m.reg('r0', 0)


class Named(Unit):
    """A Unit with a flash, its name editor and its save task, booted."""

    def __init__(self, m4emu, e0, flash):
        super().__init__(m4emu, e0)
        m, self.titles, self.saves = self.m, [], 0
        flash.on(m)
        for fn in WIDGETS + (0x1008910c, 0x100891b8, 0x100891c8, 0x28107ba8, 0x10089390, 0x280ea374):
            m.stub(fn, lambda m: m.reg('r0', 0))
        m.stub(0x2808df40, lambda m: self.titles.append((m.reg('r0') - EDITOR, m.read(m.reg('r1'), max(m.reg('r2') & 31, 1)))))

        def save(m):
            self.saves += 1
            m.reg('r0', 0)
        m.stub(MAIN_SAVE, save)
        m.write(NO_COPY, b'\1')
        m.u32(HOLDER, EDITOR)
        m.stub(APPLY, lambda m: m.reg('r0', 0))
        assert m.call(LOAD) == 0 and [r[1] for r in m.calls(APPLY)] == [i for i in range(0x89) if i not in (0x22, 0x2d)]

    def view(self, view=None, panel=None):
        if view is not None:
            self.m.write(SHOWN_PANEL, bytes([panel, view]))
        return tuple(self.m.read(SHOWN_PANEL, 2)[::-1])

    def key(self, key, kind):
        self.m.write(EVENT, struct.pack('<BBHI', 0, key, 0, kind))
        self.m.call(KEY, EVENT, HOLDER)

    def tap(self, key):
        self.key(key, PRESS)
        self.key(key, RELEASE)

    def open(self):
        """A press on Active Instr., as the unit sends it: the release comes when the editor is up."""
        self.view(3, 4)
        self.m.call(CLICK, CTX, il.ACTIVE, 1)
        assert self.view() == (5, 3)
        self.m.write(EDITOR, b'\0')
        self.titles.clear()
        self.m.call(DRAW, 0, 1, EDITOR)
        self.key(CANCEL, RELEASE)
        assert self.view() == (5, 3)
        return self.m.read(EDITOR + 0x48, 17)

    def rename(self, name):
        self.open()
        self.m.write(EDITOR + 0x48, name.encode().ljust(8, b' ')[:8])
        self.tap(SAVE)
        assert self.view() == (3, 4)

    def save(self):
        self.m.u32(SAVE_DUE, 1)
        self.m.call(SAVE_TASK)

    def names(self):
        self.setting(il.ACTIVE, STOCK[0])
        out = [self.text(il.ACTIVE)]
        while self.turn(il.ACTIVE, 4)[0]:
            out.append(self.text(il.ACTIVE))
        self.setting(il.ACTIVE, STOCK[0])
        return out


DEFAULTS = [f'Inst {i + 1}' for i in range(7)]
SEVEN = ['P-Bass', 'Jazz 5', 'Preci 62', 'x', 'A B  C', '/', 'Upright']


@pytest.fixture(params=CASES)
def entry(request, images):
    return images[request.param]


def test_editor(m4emu, entry):
    """A press opens it on the picked name; the page has our title and the characters; Save, Cancel, the opening press's release."""
    u = Named(m4emu, entry, Flash())
    u.turn(il.ACTIVE, 8)
    raw = u.raw(il.ACTIVE)
    u.m.write(UNSAVED, b'\0')
    assert u.open() == b'Inst 3  ' + bytes(9)
    assert (0x5c, b'Rename Instrument') in u.titles
    cells = [t[:1] for at, t in u.titles if at >= 0xb4][-16:]
    assert b''.join(cells) == b'Inst 3  ' + bytes(8)
    assert u.m.read(EDITOR + 0x3c, 2) == b'\x08\x08'
    u.m.write(EDITOR + 0x48, b'Fretless')
    u.tap(CANCEL)
    assert u.view() == (3, 4) and u.text(il.ACTIVE) == 'Inst 3' and u.m.read(UNSAVED, 1) == b'\0'
    u.rename('Fretless')
    assert u.text(il.ACTIVE) == 'Fretless' and u.m.read(UNSAVED, 1) == b'\1' and u.raw(il.ACTIVE) == raw
    assert u.open()[:9] == b'Fretless\0'
    u.m.write(EDITOR + 0x48, b'  a\0b \0 ')
    u.tap(SAVE)
    assert u.text(il.ACTIVE) == '  a b'
    u.rename('')
    assert u.text(il.ACTIVE) == 'Inst 3'
    u.open()
    u.tap(DELETE)
    assert u.view() == (5, 3) and u.m.read(EDITOR + 0x48, 9) == b'nst 3  \0\0'
    u.tap(INSERT)
    u.tap(SAVE)
    assert u.text(il.ACTIVE) == ' nst 3'
    u.rename('')
    assert u.text(il.ACTIVE, size=5) == 'Inst'


def test_editor_keeps_the_stocks_names(m4emu, images):
    """The other names' pages and buttons run as in the stock image: a preset's name, Cancel."""
    seen = []
    for names in ('', 'inst_level'):
        u = Unit(m4emu, images[names])
        m, log = u.m, []
        for fn in WIDGETS + (0x100891b8, 0x100891c8, 0x28107ba8, 0x10089390):
            m.stub(fn, lambda m, fn=fn: log.append((hex(fn), m.reg('r0'))))
        m.stub(0x2808df40, lambda m: log.append((m.reg('r0') - EDITOR, m.reg('r1'))))
        for fn in (0x281043c0, 0x281043d4):
            m.stub(fn, lambda m: m.reg('r0', 0))
        m.stub(0x281064a4, lambda m: m.reg('r0', VALUE))
        m.write(VALUE, b'My preset\0')
        m.u32(HOLDER, EDITOR)
        m.write(EDITOR, bytes(0x60))
        m.write(EDITOR + 0x3c, b'\x10\x03')
        for shown in (1, 1, 0):
            m.call(DRAW, 0, shown, EDITOR)
        for kind in (PRESS, RELEASE):
            m.write(EVENT, struct.pack('<BBHI', 0, CANCEL, 0, kind))
            m.call(KEY, EVENT, HOLDER)
            log.append(m.read(SHOWN_PANEL, 2))
        seen.append((log, m.read(EDITOR, 0x60)))
    assert seen[0] == seen[1] and seen[0][0][-1] == b'\5\4'


@pytest.mark.parametrize('fill', (0xff, 0))
def test_names_survive(m4emu, entry, fill):
    """Seven names over two power cycles, a changed one too; only the sectors of files 6 and 7 are written, and only when a name changed."""
    flash = Flash(fill)
    u = Named(m4emu, entry, flash)
    assert u.names() == DEFAULTS
    u.save()
    flash.written.clear()
    u.m.write(UNSAVED, b'\1')
    u.save()
    assert u.saves and not flash.written                        # a setting alone
    u.setting(il.ACTIVE, STOCK[0])
    for i, name in enumerate(SEVEN):
        assert not i or u.turn(il.ACTIVE, 4)[0]
        u.rename(name)
    assert u.names() == SEVEN
    u.save()
    assert flash.written and flash.written <= set(range(FILES + 6 * FILE_SECTORS, FILES + 8 * FILE_SECTORS))
    u = Named(m4emu, entry, flash)
    assert u.names() == SEVEN and u.m.read(UNSAVED, 1) in b'\0\1'
    u.rename('Other')
    u.save()
    assert Named(m4emu, entry, flash).names() == ['Other'] + SEVEN[1:]


def test_power_cut(m4emu, images):
    """A save cut off after any of its writes leaves the names before it or the new ones, never a mix."""
    e0, old = images['inst_level'], ['Old'] + DEFAULTS[1:]
    seen = set()
    for cut in range(16):
        flash = Flash()
        u = Named(m4emu, e0, flash)
        u.rename('Old')
        u.save()
        u.rename('New')
        flash.cut = cut
        u.save()
        flash.cut = None
        u = Named(m4emu, e0, flash)
        got = u.names()
        assert got in (old, ['New'] + DEFAULTS[1:]), cut
        seen.add(got[0])
        u.save()                                                # and what the cut broke is whole again: either file alone has the names
        for file in (6, 7):
            half = Flash()
            half.bytes = {at: b for at, b in flash.bytes.items() if (at // 0x200 - FILES) // FILE_SECTORS != file}
            assert Named(m4emu, e0, half).names() == got, (cut, file)
    assert seen == {'Old', 'New'}


def test_foreign_file(m4emu, images):
    """Files 6 and 7 that are not ours: the defaults."""
    flash = Flash()
    u = Named(m4emu, images['inst_level'], flash)
    u.rename('Mine')
    u.save()
    for at in [a for a in flash.bytes if flash.bytes[a] == ord('M')]:
        flash.bytes[at] = ord('N')
    assert Named(m4emu, images['inst_level'], flash).names() == DEFAULTS


def test_reset_and_restore(m4emu, entry):
    """Global Settings' own reset clears the names, and in the file too; a backup's restore, the other caller, keeps them."""
    import m4emu as emu
    flash = Flash()
    u = Named(m4emu, entry, flash)
    u.rename('Mine')
    u.save()
    u.m.call(RESET)
    assert u.names()[0] == 'Mine'
    u.m.stub(FACTORY_CALL + 4, lambda m: m.reg('lr', emu.RETURN | 1))
    u.m.call(FACTORY_CALL)
    u.m.call(LOAD)                                              # as the reset goes on: not the file's names again
    assert u.names() == DEFAULTS
    u.save()
    assert Named(m4emu, entry, flash).names() == DEFAULTS


# --- the names from the computer (src/m4/inst_names_usb.inc; its forms of a parameter: tests/test_inst_names.py) ---

REGISTER_ALL, REGISTER, NO_PARAMS, REPLY = 0x280ee594, 0x280ee19c, 0x280f77fc, 0x280ed960
STREAM, REQUEST, BYTES = 0x29f06000, 0x29f06800, 0x29f06901


def commands(m):
    """{command: its handler and check} as the boot registers them, in the function that has the last ones."""
    table = {}

    def register(m):
        assert m.reg('r0') not in table
        table[m.reg('r0')] = struct.unpack('<2I', m.read(m.reg('r1'), 8))
        m.reg('r0', 0)
    m.stub(REGISTER, register)
    assert m.call(REGISTER_ALL) == 0
    return table


def usb(u, params):
    """The command as the editor service runs it -> the seven names it replies."""
    if not hasattr(u, 'commands'):                                  # the boot registers them once
        u.commands, u.replies = commands(u.m), []

        def reply(m):
            n, = m.stack_args(1)
            u.replies.append((m.reg('r0'), m.reg('r1'), m.reg('r2'), m.read(m.reg('r3'), n)))
            m.reg('r0', 0)
        u.m.stub(REPLY, reply)
    handler, check = u.commands[usb_commands.by_feature()['inst_level']]
    u.m.write(BYTES, params)
    u.m.write(REQUEST, struct.pack('<IIIH', BYTES, len(params), 0, 9))
    assert check == NO_PARAMS | 1 and u.m.call(check, 0, REQUEST) == 0 and u.m.call(handler, STREAM, REQUEST) == 0
    stream, seq, status, data = u.replies.pop()
    assert not u.replies
    assert (stream, seq, status, data[:3]) == (STREAM, 9, 0, b'\xda\x00\x38') and len(data) == 59
    return [data[i:i + 8].rstrip(b'\0').decode() for i in range(3, 59, 8)]


def test_command_beside_the_stocks_and_the_mirrors(m4emu, images):
    got = commands(machine(m4emu, images['']))
    assert len(got) == 35 and usb_commands.by_feature()['inst_level'] not in got
    for names in CASES:
        mine = commands(machine(m4emu, images[names]))
        assert mine.pop(usb_commands.by_feature()['inst_level']) and mine == got
    data = kp.load_l6ia_from_any(os.environ['HELIX_FLOOR_HXF'])[0]
    both = fm.patch(il.patch(data, log=lambda *_: None), log=lambda *_: None)[0]
    assert set(commands(machine(m4emu, kp.get_entry_swapped(both, 0)))) == set(got) | {0x2c, 0x50, 0x51, 0x52}


def test_command_beside_hx_unbound_floors(m4emu, images):
    """The base with NAM registers commands of its own after ours: a number both had would be its."""
    theirs, ours = (set(commands(machine(m4emu, floor_images.entry0('unbound', f)))) for f in ('', 'inst_level'))
    assert ours == theirs | {usb_commands.by_feature()['inst_level']} and theirs - set(commands(machine(m4emu, images['']))) == {0x4f, 0x50, 0x51, 0x52}


def test_names_from_the_computer(m4emu, entry):
    """Read, set, shown on the page, saved as the unit's own; an empty one is the default again."""
    flash = Flash()
    u = Named(m4emu, entry, flash)
    u.m.write(UNSAVED, b'\0')
    assert usb(u, b'\x81\x7f\x00') == DEFAULTS and u.m.read(UNSAVED, 1) == b'\0'
    for i, name in enumerate(SEVEN):
        assert usb(u, b'\x81' + bytes((i, 0xcf)) + name.encode().ljust(8))[:i + 1] == SEVEN[:i + 1]
    assert u.names() == SEVEN and u.m.read(UNSAVED, 1) == b'\1'
    u.save()
    again = Named(m4emu, entry, flash)
    assert again.names() == SEVEN == usb(again, b'\x81\x7f\x00')
    assert usb(again, b'\x81\x01\x00') == ['P-Bass', 'Inst 2'] + SEVEN[2:] and again.text(il.ACTIVE) == 'P-Bass'


def test_a_character_the_units_editor_lacks_is_a_blank(m4emu, entry):
    """From the computer; the unit's own editor has none of them, and could not put its cursor on one."""
    u = Named(m4emu, entry, Flash())
    assert usb(u, b'\x81\x01\xcfK\xf6l*;[~_')[1] == 'K l    _' and u.names()[1] == 'K l    _'
    assert usb(u, b'\x81\x01\xcf\x7f\x80\xff\x1f*;[~') == DEFAULTS
