"""floor_overlay feature bpm (tools/patch_floor_bpm.py, src/m4/floor/floor_bpm.s) on both Floor bases (HELIX_FLOOR_HXF: stock,
HXTRA_FLOOR_BASE: HX Unbound Floor), alone, after the DSP meter and with others, built through floor_overlay.

The image: the beat task's sleep call on bpm_tick, the home view's paint literal on bpm_paint (which runs the paint before), the colour pairs.
The M4, the built image's own Entry 0 in the emulator: the tick sleeps as before and asks for the home view's repaint (1, 0) only
when something shown changed, and only while the home view is up; the beat is the ring's, our own without Tap Tempo LED, red on a tap;
the paint wipes what the frame had of ours, then draws the dot pixel by pixel and the text in the font, colour and place, by the
firmware's own size function and, once, its own draw function; narrow while path 1 is split. The settings page shows them.
Not covered: the render task and the LCD on the unit, the beat task's timing, saving the settings (muetze's test)."""
import os
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for d in ('tools', 'tools/sharc'):
    sys.path.insert(0, str(ROOT / d))
import floor_overlay as fo  # noqa: E402
import floor_setting_ids as ids  # noqa: E402
import image_store  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import patch_floor_bpm as bp  # noqa: E402
import patch_floor_dsp_meter as dm  # noqa: E402
import patch_floor_virtual as vs  # noqa: E402
from features import bpm as stomp_bpm  # noqa: E402
from features import tap_color as stomp  # noqa: E402
from test_floor_label_color import bl_target  # noqa: E402
from test_floor_menu import hx_pages, rd  # noqa: E402
from test_floor_mirror import machine  # noqa: E402
from test_floor_virtual import data_of  # noqa: E402

pytestmark = pytest.mark.firmware
ALL = ('dsp_meter', 'tap_color', 'bpm', 'tuner', 'gr', 'breathing_line', 'label_color')
CASES = (('bpm',), ('dsp_meter', 'bpm'), ALL)
REDRAW, HOME_VIEW, CLOCK, EXTERNAL = 0x2808a060, 0x2818c21c, 0x28156d10, 0x2809305c
BLINKS, TAPPED = 0x281b9b40, 0x281b9f70
LED_TAP = 0x281751c0 + 12 * 11
STORE, CONTAINER = 0x284e80ac, 57
TEXT, GLYPH, IMAGE, LAYOUT, GLYPHS = 0x2808c760, 0x2808cccc, 0x2808b5a4, 0x2818c104, 0x2971b950
FB, W, X0, Y0 = 0x285a3f50, 800, 4, 49
FB2 = FB + 0xbb800
BACK, SENTINEL = 0x1234, 0x5a5a
EXTERNAL_TEMPO = 0x28150910                                          # GET_VALUE's literal
XL, L, M, S, OFF = range(5)
LEFT, RIGHT, NO_DOT = range(3)
FONT = {XL: 2, L: 4, M: 1, S: 0}
FONTS = (b'10_regularFont', b'13_boldFont', b'23_boldFont', b'13_lightFont', b'23_lightFont')      # by number; test_fonts holds it to the boot's code
NAME = {XL: b'23_boldFont', L: b'23_lightFont', M: b'13_boldFont', S: b'10_regularFont'}
TOP = {XL: 52, L: 52, M: 53, S: 49}
COLOURS = (0xffffff, 0xb1b1b1, 0xff0000, 0xff7f00, 0xffff00, 0x00ff00, 0x00ffff, 0x0080ff, 0xb000ff)


@pytest.fixture(scope='module', params=['stock', 'unbound'])
def images(request):
    """{features: Entry 0}, the base under (), its fonts under 'fonts'"""
    data = data_of(request.param)
    out = {n: kp.get_entry_swapped(fo.overlay(data, n), 0) for n in CASES}
    return {(): kp.get_entry_swapped(data, 0), 'fonts': fonts(kp.get_entry_swapped(data, 8)), **out}


def font_names(e0):
    """The boot's font names by font number, from its own literals: not the image store's order."""
    return [rd(e0, struct.unpack('<I', rd(e0, at, 4))[0], 16).split(b'\0')[0] for at in bp.FONT_NAMES]


def fonts(e7):
    """The five fonts as the boot lays them out: the gap, then 128 of {width, height, picture}."""
    names = image_store.names(e7)
    out = b''
    for name in FONTS:
        r = struct.unpack_from('<12I', e7, image_store.record_at(e7, names.index(name)))
        out += struct.pack('<I', r[5]) + e7[r[11]:r[11] + 128 * 12]
    return out


def width(fonts, font, text):
    gap, = struct.unpack_from('<I', fonts, 0x604 * font)
    return sum(struct.unpack_from('<I', fonts, 0x604 * font + 4 + 12 * ord(c))[0] + gap for c in text) - gap


def module(e0):
    """(its address, symbols): the end of its window (other features' ticks may come before it)."""
    code, sym = bp.module()
    va = (bp.CODE_TOP - len(code)) & ~3
    assert rd(e0, va, sym['bpm_else']) == bytes(code[:sym['bpm_else']])
    return va, sym


def test_image(images):
    stock = images[()]
    code, sym = bp.module()
    assert bl_target(stock, bp.SLEEP_SITE) == bp.SLEEP and rd(stock, bp.PAINT_LIT, 4) != b''
    base_paint = rd(stock, bp.PAINT_LIT, 4)
    for names in CASES[:2]:
        e0 = images[names]
        va, _ = module(e0)
        assert bl_target(e0, bp.SLEEP_SITE) == va + sym['bpm_tick']
        assert va % 4 == 0 and bp.CODE_TOP - bp.ROOM <= va and va + len(code) <= bp.CODE_TOP
        assert rd(e0, va, sym['bpm_else']) == bytes(code[:sym['bpm_else']])
        assert rd(e0, bp.SLEEP_SITE - 4, 4) == bp.SLEEP_ARG
        assert rd(e0, bp.PAINT_LIT, 4) == struct.pack('<I', (va + sym['bpm_paint']) | 1)
        before = rd(e0, va + sym['bpm_else'], 4)
        assert (before == base_paint) == (names == ('bpm',) or base_paint != struct.pack('<I', dm.PAINT))
        got = struct.unpack(f'<{2 * bp.PAIRS}I', rd(e0, struct.unpack('<I', rd(e0, va + sym['bpm_pairs'], 4))[0], 8 * bp.PAIRS))
        assert list(zip(got[0::2], got[1::2])) == bp.pairs()


def test_fonts(images):
    """Each Font Size is the font it says, by the boot's order, and the sizes go down from XL to S."""
    names, glyphs = font_names(images[()]), images['fonts']
    assert names == list(FONTS)
    code, sym = bp.module()
    built = code[sym['bpm_fonts']:sym['bpm_fonts'] + 4]
    assert [names[f] for f in built] == [NAME[s] for s in (XL, L, M, S)] and list(built) == [FONT[s] for s in (XL, L, M, S)]
    heights = [{struct.unpack_from('<I', glyphs, 0x604 * f + 8 + 12 * ord(c))[0] for c in '0123456789'} for f in built]
    assert heights == [{50}, {50}, {30}, {23}]
    for text in ('60', '120', '300'):
        wide = [width(glyphs, f, text) for f in built]
        assert wide == sorted(set(wide), reverse=True), (text, wide)


def test_choices():
    """The settings are the Stomp's, less its dead Both."""
    for (_, _, choices, default), theirs in zip(vs.BPM, stomp_bpm.SETTINGS):
        assert choices == tuple(c for c in theirs.choices if c) and default == theirs.default


def word(values):
    """The container's record for {'font': ..}."""
    out = ids.CONTAINERS[CONTAINER]
    for (_, _, _, default), key in zip(vs.BPM, ('font', 'color', 'dot')):
        out ^= (values.get(key, default) ^ default) << ids.field(f'bpm.{key}')[2]
    return out


class Unit:
    def __init__(self, m4emu, e0, fonts=b'', home=1, tempo=120.0, filled=True, draw=False, **values):
        self.e0, self.now = e0, 5_000_000
        self.external = 0
        m = self.m = machine(m4emu, e0)
        self.put(14, 2, 2) if filled else m.write(STORE + 40 * 14 + 8, bytes(8))
        self.set(**values)
        self.tempo(tempo)
        m.u32(HOME_VIEW, home)
        m.u8(BLINKS, 1)
        self.led(1)
        m.write(GLYPHS, fonts)
        m.write(LAYOUT + 0x25, bytes(6))
        m.stub(bp.SLEEP)
        m.stub(REDRAW)
        m.stub(CLOCK, lambda m: m.reg('r0', self.now))
        m.stub(EXTERNAL, lambda m: m.reg('r0', self.external))
        self.texts = []
        if not draw:
            m.stub(TEXT, self.text)
        self.va, self.sym = module(e0)
        self.before = struct.unpack('<I', rd(e0, self.va + self.sym['bpm_else'], 4))[0]
        m.stub(self.before, self.stock_paint)
        self.at_stock = None

    def put(self, sid, kind, value):
        self.m.write(STORE + 40 * sid + 8, struct.pack('<If' if kind == 3 else '<2I', kind, value))

    def set(self, **values):
        self.put(CONTAINER, 2, word(values))

    def tempo(self, bpm, sid=15):
        self.put(sid, *((3, bpm) if isinstance(bpm, float) else bpm))
        at, = struct.unpack('<I', rd(self.e0, EXTERNAL_TEMPO, 4))       # with an external clock the getter reads it here
        self.m.write(at, self.m.read(STORE + 40 * sid + 8, 8))

    def led(self, mode, colour=0x0300ff):
        self.m.u8(LED_TAP + 1, mode)
        self.m.write(LED_TAP + 8, struct.pack('<HB', colour & 0xffff, colour >> 16))

    def tick(self, ms=1):
        """ms rounds of the beat task's sleep -> the repaints asked for."""
        n = len(self.m.calls(REDRAW))
        for _ in range(ms):
            self.now += 1000
            self.m.call(bl_target(self.e0, bp.SLEEP_SITE) | 1, 1000)
        assert self.m.calls(bp.SLEEP)[-1][0] == 1000
        asked = [c[:2] for c in self.m.calls(REDRAW)[n:]]
        assert set(asked) <= {(1, 0)}
        return len(asked)

    def text(self, m):
        x = [m.reg(f'r{i}') for i in range(4)] + list(struct.unpack('<5I', m.read(m.reg('sp'), 20)))
        text = m.read(x[1], x[2]).split(b'\0')[0].decode()
        assert x[5] & 0xff == x[5] and x[7:] == [0, 0]
        self.texts.append((x[0], text, x[3], x[4], x[5], x[6]))

    def stock_paint(self, m):
        assert m.reg('r1') == 0x29f03000
        self.at_stock = self.pixels(m.reg('r0'))
        m.reg('r0', SENTINEL)

    def pixels(self, frame):
        raw = self.m.read(frame + 2 * W * 45, 2 * W * 65)
        px = struct.unpack(f'<{W * 65}H', raw)
        return {(i % W, 45 + i // W): v for i, v in enumerate(px) if v != BACK}

    def paint(self, frame=FB, fresh=True):
        """The home view's paint -> (the texts drawn, the pixels that are not BACK)"""
        if fresh:
            self.m.write(frame + 2 * W * 45, struct.pack('<H', BACK) * (W * 65))
        self.texts = []
        lit = self.va + self.sym['bpm_paint'] | 1
        assert self.m.call(lit, frame, 0x29f03000) == SENTINEL
        assert all(t[0] == frame for t in self.texts)
        return [t[1:] for t in self.texts], self.pixels(frame)


@pytest.mark.parametrize('names', CASES)
def test_tick(m4emu, images, names):
    u = Unit(m4emu, images[names], color=9)
    if names == ALL:                                                    # the others' ticks run in front of or behind it
        u.set(font=OFF, dot=NO_DOT)
        base = u.tick(40)
        u.set(color=9)
        assert u.tick(40) > base
        return
    assert u.tick() == 1 and u.tick(40) == 0                            # the first: the home view's list
    u.led(2)
    assert u.tick() == 1 and u.tick(40) == 0                            # the beat
    u.led(2, 0xff3200)                                                  # another colour, as Color is Tempo
    assert u.tick() == 1 and u.tick(40) == 0
    u.tempo(98.6)
    assert u.tick(40) == 1 and u.tick(40) == 0
    u.external = 1
    assert u.tick() == 1 and u.tick() == 0
    u.set(color=2)
    assert u.tick() == 1 and u.tick() == 0
    u.led(2, 0x0300ff)                                                  # the ring's colour does not matter now
    assert u.tick(40) == 0
    u.set(font=S, dot=NO_DOT)
    assert u.tick() == 1
    u.led(1)                                                            # no dot: no beat
    assert u.tick(40) == 0
    u.m.u32(HOME_VIEW, 0)                                               # another screen: nothing, the change waits
    u.set(font=XL)
    assert u.tick(40) == 0
    u.m.u32(HOME_VIEW, 1)
    assert u.tick() == 1 and u.tick() == 0


def test_tick_off(m4emu, images):
    """Off, and before the boot fills the store: no repaint, whatever the ring does; then one."""
    u = Unit(m4emu, images['bpm',], font=OFF, dot=NO_DOT)
    for mode in (2, 1, 2):
        u.led(mode)
        assert u.tick(40) == 0
    u.set()
    assert u.tick() == 1
    u = Unit(m4emu, images['bpm',], filled=False)
    assert u.tick(40) == 0
    u.put(14, 2, 2)
    assert u.tick() == 1


def lit(u):
    word, = struct.unpack('<I', u.m.read(u.va + u.sym['bpm_asked'], 4))
    return word >> 5 & 1, word >> 6 & 1


def test_beat(m4emu, images):
    """The dot: as the ring, red on a tap for 0.1 s at least and until the ring turns; our own beat with Tap Tempo LED Off."""
    u = Unit(m4emu, images['bpm',])
    u.tick(5)
    assert lit(u) == (0, 0)
    u.led(2)
    u.tick()
    assert lit(u) == (1, 0)
    u.led(1)
    u.tick(5)
    u.m.u32(TAPPED, u.now)
    u.tick()
    assert lit(u) == (1, 1)
    u.led(2)                                                            # the tap itself lights the ring a moment later
    u.tick(50)
    assert lit(u) == (1, 1)
    u.tick(60)
    assert lit(u) == (1, 0)
    u.m.u32(TAPPED, u.now)
    u.tick(200)
    assert lit(u) == (1, 1)                                             # no turn yet
    u.led(1)
    u.tick()
    assert lit(u) == (0, 0)
    u.m.u8(BLINKS, 0)                                                   # 120 BPM: a turn each 250 ms
    got = []
    for _ in range(1100):
        u.tick()
        got.append(lit(u)[0])
    turns = [i for i in range(1, len(got)) if got[i] != got[i - 1]]
    assert len(turns) == 4 and {b - a for a, b in zip(turns, turns[1:])} == {250}


def disc(d, x, y):
    return {(x + i, y + j) for i in range(d) for j in range(d) if (2 * i + 1 - d) ** 2 + (2 * j + 1 - d) ** 2 <= d * d}


def rgb555(rgb):
    return (rgb >> 19 & 31) << 10 | (rgb >> 11 & 31) << 5 | (rgb >> 3 & 31)


@pytest.mark.parametrize('names', CASES[:2])
@pytest.mark.parametrize('font, dot, text, x, split', (
    (XL, LEFT, '120', 36, ''), (L, LEFT, '120', 36, ''), (M, RIGHT, '120', 0, ''), (S, RIGHT, '120', 0, ''), (L, NO_DOT, '120', 0, ''),
    (OFF, LEFT, '', 0, ''), (OFF, RIGHT, '', 0, ''),
    (XL, LEFT, '120', 18, 'split'), (L, RIGHT, '120', 0, 'split'), (S, LEFT, '120', 18, 'split'), (OFF, LEFT, '', 0, 'split'),
    (L, LEFT, '120', 18, 'input'), (OFF, LEFT, '', 0, 'input')))
def test_paint(m4emu, images, names, font, dot, text, x, split):
    glyphs = images['fonts']
    u = Unit(m4emu, images[names], glyphs, font=font, dot=dot, color=3)
    if split:
        u.m.u8(LAYOUT + (0x25 if split == 'split' else 0x27), 1)
        font = max(font, S)
    d = 0 if dot == NO_DOT else 14 if split else 30
    gap = 4 if split else 6
    for on, tap in ((0, 0), (1, 0), (1, 1)):
        u.led(1 + on)
        if tap:
            u.m.u32(TAPPED, u.now)
        u.tick()
        assert lit(u) == ((on, tap) if d else (0, 0))
        drawn, px = u.paint()
        assert drawn == ([] if font == OFF else [(text, X0 + x, TOP[font], FONT[font], 0xff7f00)])
        wide = 0 if font == OFF else width(glyphs, FONT[font], text)
        ink = {L: 75, XL: 75, M: 66, S: 59, OFF: 59}[font]
        left = X0 + (wide + gap if dot == RIGHT and wide else 0)
        colour = rgb555(0xff0000 if tap else 0xff7f00 if on else 0x404040)
        want = disc(d, left, max(52, ink - d // 2)) if d else set()
        assert {p: v for p, v in px.items() if v} == {p: colour for p in want}    # black: the round before's box, wiped
        if split:                                                       # the input's icon starts at y 72: the text's cells end above it
            assert X0 + wide + gap + d <= 75
            assert all(y < 72 for _, y in want) and (font == OFF or TOP[font] + 23 <= 72)


def test_paint_wipe(m4emu, images):
    """What the last paint drew of ours goes black before the stock paint, once, and nothing else does. The firmware copies each painted
    framebuffer into the other, so a second wipe of an old box there would cut what the stock has drawn in its place since."""
    glyphs = images['fonts']
    u = Unit(m4emu, images['bpm',], glyphs, font=L, dot=LEFT)

    def paint(frame):
        u.paint(frame)
        u.m.write({FB: FB2, FB2: FB}[frame], bytes(u.m.read(frame, 2 * W * 110)))
        return u.at_stock

    def area(wide, top, bottom):
        return dict.fromkeys(((x, y) for x in range(X0, X0 + wide) for y in range(top, bottom)), 0)
    u.tick()
    large, small = area(36 + width(glyphs, 4, '120'), 52, 102), area(width(glyphs, 0, '120'), 49, 72)
    assert paint(FB) == {}
    assert paint(FB2) == large
    u.set(font=S, dot=NO_DOT)
    u.tick()
    assert paint(FB) == large
    assert paint(FB2) == small                                          # not the large box again
    assert paint(FB) == small
    u.set(font=OFF, dot=NO_DOT)
    u.tick()
    assert paint(FB2) == small and u.texts == []
    assert paint(FB) == {}


@pytest.mark.parametrize('select, bpm, external, font, text', (
    (2, {15: 120.0, 16: 90.0}, 0, L, '120'),    # Global: Global BPM
    (1, {15: 120.0, 16: 90.0}, 0, L, '90'),     # Per Preset: Preset BPM, no leading 0
    (0, {15: 120.0, 16: 98.6}, 0, M, '99'),     # Per Snapshot: Preset BPM, whole, rounded
    (2, {15: 100.0}, 0, XL, '100'), (2, {15: 5.0}, 0, S, '5'), (2, {15: 105.0}, 0, S, '105'),
    (2, {15: 120.0}, 1, L, '120 X'), (2, {15: 120.0}, 1, XL, '120'),
    (1, {16: (2, 90)}, 0, L, '--'),             # not a float: no tempo
    (1, {16: 0.5}, 0, XL, '--'),                # the bold digits have no dash: the light font
))
def test_text(m4emu, images, select, bpm, external, font, text):
    u = Unit(m4emu, images['bpm',], images['fonts'], font=font, color=0)
    u.put(14, 2, select)
    for sid, v in bpm.items():
        u.tempo(v, sid)
    u.external = external
    u.tick()
    drawn, _ = u.paint()
    font = L if text == '--' else font
    assert drawn == [(text, X0 + 36, TOP[font], FONT[font], 0xffffff)]


def test_text_fits(m4emu, images):
    """Split: S whatever Font Size says, and every tempo fits in what the split leaves."""
    glyphs = images['fonts']
    for external in (0, 1):
        for bpm in (20, 99, 100, 111, 120, 200, 240, 288, 300, 888):
            u = Unit(m4emu, images['bpm',], glyphs, font=XL, tempo=float(bpm))
            u.external = external
            u.m.u8(LAYOUT + 0x25, 1)
            u.tick()
            (text, x, y, font, _), = u.paint()[0]
            assert text == str(bpm) + ' X' * external and x == X0 + 18
            assert font == FONT[S]
            assert 14 + 4 + width(glyphs, font, text) <= 71 + (2 if external else 0), (text, font)


def test_text_draw(m4emu, images):
    """The firmware's own text function with our arguments: each glyph's top left on the frame, in our colour."""
    glyphs, got = images['fonts'], []
    u = Unit(m4emu, images['bpm',], glyphs, font=L, dot=NO_DOT, color=7, draw=True)

    def glyph(m):
        got.append([m.reg('r2'), m.reg('r3')] + list(struct.unpack('<4I', m.read(m.reg('sp'), 16))))
    u.m.stub(GLYPH, glyph)
    u.m.stub(IMAGE, lambda m: m.reg('r0', 0))
    u.tick()
    u.paint()
    gap, = struct.unpack_from('<I', glyphs, 0x604 * 4)
    x, want = X0, []
    for c in '120':
        w = width(glyphs, 4, c)
        want.append([x, 52, w, 50, 0x0080ff, 0])
        x += w + gap
    assert got == want


def test_colours(m4emu, images):
    """Color's list, and Tempo: every ring colour the tap_color feature sends has its screen colour; another, its own channels."""
    u = Unit(m4emu, images['bpm',], images['fonts'])
    for i, rgb in enumerate(COLOURS):
        u.set(color=i)
        u.tick()
        assert u.paint()[0][0][-1] == rgb
    u.set(color=9)
    for ring, screen in bp.pairs()[::7] + [(0, bp.pairs()[0][1]), (0x123456, 0x563412)]:
        u.led(1, ring)
        u.tick()
        assert u.paint()[0][0][-1] == screen, hex(ring)


def test_tempo_values(m4emu, images):
    """Whole BPM as the stock's tenths, rounded: 20..300 in steps of 0.1."""
    u = Unit(m4emu, images['bpm',])
    for t in [20 + k / 10 for k in range(2801)][::7] + [999.4, 999.6, 1000.0]:
        u.tempo(t)
        want = (int(struct.unpack('<f', struct.pack('<f', t))[0] * 10 + 0.5) + 5) // 10
        assert u.m.call((u.va + u.sym['bpm_tempo']) | 1) == (want if want < 1000 else 0), t


def test_page(m4emu, images):
    m = machine(m4emu, images[ALL])
    assert [s[0] for s in vs.BPM] in hx_pages(m)
