"""floor_overlay feature dsp_meter (tools/patch_floor_dsp_meter.py, src/m4/floor/floor_dsp_meter.s, from HX Unbound Floor's
DSP meter) on the stock Floor base (HELIX_FLOOR_HXF), alone and behind auto_gain, built through floor_overlay's main.
The image: the module's bytes behind segment 0, the home view's paint literal on dm_paint, the two settings' labels and
the value-text chain (the menu's jump, then dm_text). The M4: the built Entry 0's value-text
function in the emulator, the stock rest stubbed.
The paint, with the firmware's own text functions and its font's pictures (Home): where the costs and sums are, in which pixels, that
they stay clear of the icons and of each other and leave nothing behind, and a block that moves, with the render task's copy of the
painted buffer into the other one.
Not covered: how it looks on a unit, saving the settings."""
import functools
import re
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for d in ('tools', 'tools/sharc'):
    sys.path.insert(0, str(ROOT / d))
from floor_images import base, entries0, machine, read as rd  # noqa: E402
import image_store  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import m4asm  # noqa: E402
import patch_floor_dsp_meter as dm  # noqa: E402
import patch_floor_mirror as fm  # noqa: E402
import patch_floor_virtual as vs  # noqa: E402
from test_floor_bpm import GLYPHS, LAYOUT, fonts, width  # noqa: E402
from test_floor_menu import text_next  # noqa: E402

pytestmark = pytest.mark.firmware
VALUE, OUT = 0x29f01000, 0x29f02000
TEXT_REST = dm.TEXT_FN + 8


@pytest.fixture(scope='module')
def images(tmp_path_factory):
    """{features: Entry 0} for stock, dsp_meter, and dist_mix + auto_gain with and without dsp_meter"""
    return entries0(tmp_path_factory, ('dsp_meter', 'dist_mix,auto_gain', 'dist_mix,auto_gain,dsp_meter'))


def module_at(e0):
    return struct.unpack('<I', rd(e0, dm.PAINT_LIT, 4))[0] & ~1


def test_page_labels_and_paint(images):
    code, sym = m4asm.assemble_module(dm.SRC)
    for names in ('dsp_meter', 'dist_mix,auto_gain,dsp_meter'):
        e0 = images[names]
        for sid, label in dm.SETTINGS:
            for table in dm.LABELS:
                assert rd(e0, table + dm.LABEL_LEN * sid, dm.LABEL_LEN).rstrip(b'\0') == label
        va = module_at(e0)
        assert 0x10011870 <= va < fm.CAVE_END and rd(e0, va, len(code)) == bytes(code)
    assert struct.unpack('<I', rd(images[''], dm.PAINT_LIT, 4))[0] == dm.PAINT


def test_value_text_chain(images):
    _, sym = m4asm.assemble_module(dm.SRC)
    alone, both = images['dsp_meter'], images['dist_mix,auto_gain,dsp_meter']
    assert text_next(alone) == (module_at(alone) + sym['dm_text']) | 1
    assert text_next(both) == (module_at(both) + sym['dm_text']) | 1 and text_next(images['dist_mix,auto_gain']) == 0


@pytest.mark.parametrize('names', ['dsp_meter', 'dist_mix,auto_gain,dsp_meter', 'dist_mix,auto_gain'])
def test_value_texts(m4emu, images, names):
    m = machine(m4emu, images[names])
    m.stub(TEXT_REST, lambda m: m.reg('r0', 0x77), bytes.fromhex('bdec028bbde8f083'))   # vpop {d8}; pop.w {r4-r9, pc}

    def text(sid, value, size=0x20):
        m.write(VALUE, struct.pack('<2I', 2, value))
        m.write(OUT, b'\xee' * 64)
        r0 = m.call(dm.TEXT_FN, sid, VALUE, OUT, size)
        return r0, m.read(OUT, 64).split(b'\0')[0]
    meter = 'dsp_meter' in names
    if meter:
        assert [text(74, v)[1] for v in (0, 1)] == [b'Off', b'On']     # not Unbound's order
        assert [text(122, v)[1] for v in (0, 1, 2)] == [b'Off', b'Meters', b'Numbers']
        assert text(122, 2, 4) == (0, b'Num')
    else:
        assert text(74, 0)[0] == 0x77
    if 'auto_gain' in names:
        ag = vs.AUTO_GAIN[0][0]
        assert (text(ag, 1)[1], text(ag, 0)[1]) == (b'On', b'Off')
    for sid in (27, 65, 103):
        assert text(sid, 1)[0] == 0x77, sid                       # every other ID reaches the stock text


FONT, IMAGE = 0, 0x2808b5a4
FBS, SIZE, WIDTH = (0x285a3f50, 0x285a3f50 + 0xbb800), 800 * 480 * 2, 800
MODEL, TABLE, NODES, VIEW, PICTURE = 0x29f10000, 0x29f18000, 0x29f19000, 0x29f20000, 0x29f30000
GREY, WHITE, ICON = 0x6318, 0x7fff, 0x1234
OFF, METERS, NUMBERS = range(3)
ICON_X = [79 + 85 * k for k in range(8)]
STRAIGHT, SPLIT, FOLDED = ((126, 0), (270, 0)), ((90, 162), (234, 306)), ((126, 0), (234, 306))      # the rows' middles by path
EQU = {n: int(v, 0) for n, v in re.findall(r'^\.equ (\w+), (0x[0-9a-f]+|\d+)', Path(dm.SRC).read_text(), re.M)}


@functools.lru_cache(maxsize=None)
def glyphs():
    """(the fonts as the boot lays them out, {picture: its rows of pixels}) of the stock Floor's digits, '/', 'P' and blank in FONT."""
    data = base('stock')
    e7, e8 = (kp.get_entry_swapped(data, k) for k in (8, 9))
    table, out = fonts(e7), {}
    for c in '0123456789/P ':
        w, h, picture = struct.unpack_from('<3I', table, 0x604 * FONT + 4 + 12 * ord(c))
        at, size = image_store.item(e8, picture)
        assert size == 2 * w * h
        out[picture] = [e8[at + 2 * w * y:at + 2 * w * (y + 1)] for y in range(h)]
    return table, out


def drawn(text, x, y, colour):
    """{(x, y): pixel} of text in FONT, its cells' top left at x, y."""
    table, pictures = glyphs()
    gap, = struct.unpack_from('<I', table, 0x604 * FONT)
    out = {}
    for c in text:
        w, _, picture = struct.unpack_from('<3I', table, 0x604 * FONT + 4 + 12 * ord(c))
        for dy, row in enumerate(pictures[picture]):
            out.update({(x + dx, y + dy): v & colour for dx, v in enumerate(struct.unpack(f'<{w}H', row)) if v})
        x += w + gap
    return out


class Home:
    """The home view's paint in the emulator: blocks at their icons, the stock paint drawing what changed, the render task's copy."""
    def __init__(self, m4emu, e0, blocks=1, paths=OFF):
        m = self.m = machine(m4emu, e0)
        self.values = {74: blocks, 122: paths}
        self.locked, self.icons, self.shown, self.lines, self.row = 0, {}, {}, {}, 0
        for fn, d in (('DSP_LOCK', 1), ('DSP_UNLOCK', -1), ('WLOCK', 2), ('WUNLOCK', -2)):
            m.stub(EQU[fn], lambda m, d=d: setattr(self, 'locked', self.locked + d))
        m.stub(EQU['GET_VALUE'], lambda m: (m.u32(m.reg('r1') + 4, self.values.get(m.reg('r0'), 0)), m.reg('r0', 0)))
        m.stub(EQU['STOCK_PAINT'], self.stock)
        table, self.pictures = glyphs()
        m.write(GLYPHS, table)
        m.write(LAYOUT + 0x25, bytes(6))
        m.write(PICTURE, struct.pack('<2I', PICTURE + 4, PICTURE + 0x10 | 1))
        m.stub(IMAGE, self.picture)
        m.stub(PICTURE + 0x10, self.read)
        m.u32(EQU['DSP_MODEL'], MODEL)
        m.u32(MODEL + EQU['NODES'], TABLE)
        for k in range(32):
            m.u32(MODEL + 0x54 * k + 0x14, 0xffffffff)
        for fb in FBS:
            m.write(fb, bytes(SIZE))
        m.write(VIEW, bytes(0x1000))
        self.paint_at = struct.unpack('<I', rd(e0, dm.PAINT_LIT, 4))[0]
        self.frames = 0

    def picture(self, m):
        self.now, self.row = self.pictures[m.reg('r0')], 0
        m.u32(m.reg('r1'), PICTURE)
        m.reg('r0', 0)

    def read(self, m):
        assert m.reg('r0') == PICTURE and m.reg('r2') == len(self.now[self.row])
        m.write(m.reg('r1'), self.now[self.row])
        self.row += 1

    def block(self, k, cost, x=None, y=None):
        """Block record k (16 path + slot) costs cost per cent, its icon's top left at x, y."""
        self.m.u32(MODEL + 0x54 * k + 0x14, k)
        self.m.u32(TABLE + 0x24 + 4 * k, NODES + 0x80 * k)
        self.m.u8(NODES + 0x80 * k + 5, 1)
        self.m.u32(NODES + 0x80 * k + 0x44, 100 * cost)
        if x is not None:
            at = VIEW + EQU['SLOTS'] + EQU['PATH_SLOTS'] * (k // 16) + EQU['WIDGET'] * (k % 16)
            self.m.write(at, struct.pack('<7I2B', 0, 0, 0, x, y, 48, 48, 0, 1))
            self.icons[k] = {(i, j) for i in range(x, x + 48) for j in range(y, y + 48)}

    def layout(self, rows, cost):
        for p, pair in enumerate(rows):
            for k in range(16 if pair[1] else 8):
                self.block(16 * p + k, cost, ICON_X[k % 8], pair[k // 8] - 24)

    def stock(self, m):                                                 # paints only what changed
        assert not self.locked
        for k, icon in self.icons.items():
            if self.shown.get(k) != icon:
                for x, y in icon:
                    m.write(m.reg('r0') + 2 * (WIDTH * y + x), struct.pack('<H', ICON))
        self.shown = dict(self.icons)
        for (x, y), c in self.lines.items():
            m.write(m.reg('r0') + 2 * (WIDTH * y + x), struct.pack('<H', c))
        self.lines = {}

    def paint(self):
        """-> the frame's pixels that are not black"""
        fb, other = FBS[self.frames % 2], FBS[1 - self.frames % 2]
        self.frames += 1
        self.m.call(self.paint_at, fb, VIEW)
        assert not self.locked
        raw = self.m.read(fb, SIZE)
        self.m.write(other, raw)
        return {(i % WIDTH, i // WIDTH): c for i, c in enumerate(struct.unpack(f'<{SIZE // 2}H', raw)) if c}

    def labels(self):
        """-> the same without the icons, every one of which is whole"""
        got = self.paint()
        icons = set().union(*self.icons.values()) if self.icons else set()
        assert all(got.get(at) == ICON for at in icons)
        return {at: c for at, c in got.items() if at not in icons}


def cost(text, x, y):
    """A block's label under the icon at x, y."""
    return drawn(text, x + 24 - width(glyphs()[0], FONT, text) // 2, y + 48 + EQU['GAP'] - EQU['INK'], GREY)


def total(text, right):
    return drawn(text, right - width(glyphs()[0], FONT, text), EQU['TOTAL_TOP'], WHITE)


RIGHT = EQU['TOTAL_RIGHT1'] - EQU['TOTAL_WIDE'] - 16, EQU['TOTAL_RIGHT1']


def test_the_fonts_digits():
    """The rows and the width the module counts on."""
    table, pictures = glyphs()
    for text, rows in (('0123456789P', (EQU['INK'], EQU['INK'] + EQU['INK_H'] - 1)), ('/', (1, 18))):
        for c in text:
            ys = {y for _, y in drawn(c, 0, 0, WHITE)}
            assert (min(ys), max(ys)) == rows, c
    assert width(table, FONT, 'P2  999/75') == EQU['TOTAL_WIDE'] and width(table, FONT, 'P2') < EQU['BAR_X']


@pytest.mark.parametrize('rows', [STRAIGHT, SPLIT, FOLDED], ids=['straight', 'split', 'folded'])
def test_costs_under_the_icons(m4emu, images, rows):
    """Each cost in the firmware's font under its icon, clear of the row below and of the panel's line (y 350), the same at every paint;
    fewer digits leave nothing of the more."""
    h = Home(m4emu, images['dsp_meter'])
    for per_cent in (100, 23, 8, 0, 41):
        h.layout(rows, per_cent)
        want = {}
        for p, pair in enumerate(rows):
            for mid in pair:
                for x in ICON_X if mid else ():
                    want.update(cost(str(per_cent), x, mid - 24))
        assert max(y for _, y in want) < 350
        for k in range(3):
            assert h.labels() == want, (per_cent, k)
    h.values[74] = 0
    assert h.labels() == {}


def test_the_connecting_line(m4emu, images):
    """A split path's line back to its lower row runs between the rows, where the upper row's costs are: it has a gap around each, and
    is whole again once they go, though the stock paints it once."""
    h = Home(m4emu, images['dsp_meter'])
    h.layout(SPLIT, 23)
    line = {(x, y): 0x4210 for first in (125, 269) for y in (first, first + 1) for x in range(60, 400)}
    h.lines = dict(line)
    pad = EQU['PAD']
    for text in ('23', '8', '8'):
        h.layout(SPLIT, int(text))
        got, w = h.labels(), width(glyphs()[0], FONT, text)
        gaps = {x for left in ICON_X for x in range(left + 24 - w // 2 - pad, left + 24 - w // 2 + w + pad)}
        want = {at: c for at, c in line.items() if at[0] not in gaps}
        for p, pair in enumerate(SPLIT):
            for mid in pair:
                for x in ICON_X:
                    want.update(cost(text, x, mid - 24))
        assert got == want, text
    h.values[74] = 0
    assert h.labels() == line


def test_path_sums(m4emu, images):
    """"P1 used/75" and "P2 used/75" right-aligned, apart from each other at their widest and left of the snapshot icon; then bars, then
    nothing, and nothing left of what was there."""
    h = Home(m4emu, images['dsp_meter'], blocks=0, paths=NUMBERS)
    assert h.labels() == total('P1  0/75', RIGHT[0]) | total('P2  0/75', RIGHT[1])
    for a, b in ((499, 499), (62, 7), (5, 75)):
        h.block(0, a), h.block(16, b)
        one, two = total(f'P1  {a}/75', RIGHT[0]), total(f'P2  {b}/75', RIGHT[1])
        assert min(x for x, _ in one) >= (526 if a > 99 else 532) and max(x for x, _ in one) + 8 < min(x for x, _ in two) and max(x for x, _ in two) < 740
        for _ in range(2):
            assert h.labels() == one | two
    h.values[122] = METERS
    wide = EQU['BAR_X'] + EQU['BAR_W']
    for _ in range(2):
        got = h.labels()
        for p, right in enumerate(RIGHT):
            left = right - wide
            name = drawn(f'P{p + 1}', left, EQU['TOTAL_TOP'], WHITE)
            part = {at: c for at, c in got.items() if left <= at[0] < right}
            assert {at: c for at, c in part.items() if at[0] < left + EQU['BAR_X']} == name
            bar = {at for at in part if at[0] >= left + EQU['BAR_X']}
            assert {y for _, y in bar} == set(range(24, 34)) and max(x for x, _ in bar) == right - 1
            for at in part:
                got.pop(at)
        assert got == {}
    h.values[122] = OFF
    assert h.labels() == {}


def test_blocks_off_on(m4emu, images):
    """DSP Meter / Blocks counts Off, On: no costs for 0, costs for anything else."""
    for value, shown in ((0, False), (1, True), (2, True)):
        h = Home(m4emu, images['dsp_meter'], blocks=value)
        h.block(0, 12, 100, 200)
        assert h.labels() == (cost('12', 100, 200) if shown else {})


def test_moved_block(m4emu, images):
    """A block's icon moves over the place of its old label: the stock paints the icon once, the render task copies each painted
    buffer into the other one, and no paint after the first wipes into the icon."""
    h = Home(m4emu, images['dsp_meter'])
    h.block(0, 12, 100, 200)
    for _ in range(3):
        assert h.labels() == cost('12', 100, 200)
    h.block(0, 12, 100, 230)
    assert cost('12', 100, 200).keys() & h.icons[0]
    for _ in range(4):
        assert {at: c for at, c in h.labels().items() if at[1] >= 230} == cost('12', 100, 230)
