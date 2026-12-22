"""floor_overlay feature dsp_browser (tools/patch_floor_dsp_browser.py, src/m4/floor/floor_dsp_browser.s: DSP costs in the
model browser) on the stock Floor base (HELIX_FLOOR_HXF), alone and with dsp_meter, built through floor_overlay's main.
The image: the module behind segment 0, the browser's paint literal on db_paint. The M4: db_paint in the emulator with the
stock list functions (init, row text, visibility, colour) running; the browser's paint, the model list's lookups, the
setting and the list's erase and draw stubbed. Not covered: how it looks on the unit (font, place, the stock's erase)."""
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
import patch_floor_dsp_browser as db  # noqa: E402
import patch_floor_mirror as fm  # noqa: E402
from test_floor_mirror import machine  # noqa: E402

pytestmark = pytest.mark.firmware
STOCK_PAINT, LEVEL, COUNT, ITEM, COST = 0x280cb84c, 0x281043e8, 0x2814781c, 0x28126c70, 0x28134fb4
GET_VALUE, WLOCK, WUNLOCK, ERASE, PAINT = 0x28150828, 0x2808ee38, 0x2808ee44, 0x2808e22c, 0x2808e27c
BROWSER, MODEL_LABELS, ITEMS, FRAME = 0x29f30000, 0x29f38000, 0x29f40000, 0x285a3f50
MODELS = 0x13fc


@pytest.fixture(scope='module')
def images(tmp_path_factory):
    """{features: Entry 0} for stock, dsp_browser, dsp_meter + dsp_browser"""
    stock = os.environ.get('HELIX_FLOOR_HXF')
    if not stock or not os.path.exists(stock) or not os.path.exists(m4asm.CLANG):
        pytest.skip('HELIX_FLOOR_HXF not set or no clang')
    out, argv = {'': kp.get_entry_swapped(kp.load_l6ia_from_any(stock)[0], 0)}, sys.argv
    for names in ('dsp_browser', 'dsp_meter,dsp_browser'):
        path = str(tmp_path_factory.mktemp('floor') / 'out.hxf')
        sys.argv = ['floor_overlay.py', stock, '-o', path, '--features', names]
        try:
            fo.main()
        finally:
            sys.argv = argv
        out[names] = kp.get_entry_swapped(kp.load_l6ia_from_any(path)[0], 0)
    return out


def rd(e0, va, n):
    at = fm.offset(e0, va, n)
    return bytes(e0[at:at + n])


def test_image(images):
    code, sym = m4asm.assemble_module(db.SRC)
    assert struct.unpack('<I', rd(images[''], db.PAINT_LIT, 4))[0] == db.PAINT
    for names in ('dsp_browser', 'dsp_meter,dsp_browser'):
        e0 = images[names]
        va = (struct.unpack('<I', rd(e0, db.PAINT_LIT, 4))[0] & ~1) - sym['db_paint']
        assert 0x10011870 <= va < fm.CAVE_END and rd(e0, va, len(code)) == bytes(code)


class Browser:
    """The emulator with the built image, a browser object and the model list's lookups: count models, item i costs
    cost(i) hundredths (None: no cost)."""

    def __init__(self, m4emu, e0):
        self.m = m = machine(m4emu, e0)
        _, self.sym = m4asm.assemble_module(db.SRC)
        self.paint = struct.unpack('<I', rd(e0, db.PAINT_LIT, 4))[0]
        self.va = (self.paint & ~1) - self.sym['db_paint']
        self.count, self.first, self.level, self.setting, self.mode = 20, 5, 1, 1, 2
        self.cost = lambda i: 150 * i + 49
        for fn in (WLOCK, WUNLOCK, ERASE, PAINT):
            m.stub(fn)

        def stock_paint(m):                                             # its frame and browser, as the display task passes them
            assert (m.reg('r0'), m.reg('r1')) == (FRAME, BROWSER)
        m.stub(STOCK_PAINT, stock_paint)
        m.stub(LEVEL, lambda m: m.u8(m.reg('r0'), self.level))
        m.stub(COUNT, lambda m: m.reg('r0', self.count if (m.reg('r0'), m.reg('r1')) == (7, 2) else -44))

        def item(m):
            assert (m.reg('r0'), m.reg('r1')) == (7, 2) and m.reg('r2') < self.count
            m.u32(m.reg('r3'), ITEMS + m.reg('r2'))
            m.reg('r0', 0)
        m.stub(ITEM, item)

        def cost(m):
            c = self.cost(m.reg('r0') - ITEMS)
            if c is not None:
                m.u32(m.reg('r1'), c)
            m.reg('r0', 0 if c is not None else -3)
        m.stub(COST, cost)
        m.stub(GET_VALUE, lambda m: (m.u32(m.reg('r1') + 4, self.setting if m.reg('r0') == 74 else 0), m.reg('r0', 0)))
        m.write(BROWSER, bytes(0x1500))
        m.u8(BROWSER + 0x4f + self.level, 7)                           # category 7, subcategory 2 at level 1
        m.u8(BROWSER + 0x51 + self.level, 2)
        m.u32(BROWSER + MODELS + 0x20, MODEL_LABELS)
        for i in range(8):
            self.model_row(i, True, 0xffffff)

    def model_row(self, i, shown, colour):
        self.m.u8(MODEL_LABELS + 0x30 * i + 0x2a, int(shown))
        self.m.u32(MODEL_LABELS + 0x30 * i + 0x1c, colour)

    def run(self):
        self.m.u8(BROWSER + 0x49, self.first)
        self.m.u8(BROWSER + 0x43, self.mode)
        self.m.call(self.paint, FRAME, BROWSER)

    def rows(self):
        """[(text or None when hidden, colour)] of the module's 8 rows"""
        out, labels = [], self.va + self.sym['db_labels']
        for i in range(8):
            lab = labels + 0x30 * i
            text = self.m.read(self.m.u32(lab + 0x24), 8).split(b'\0')[0].decode()
            out.append((text if self.m.read(lab + 0x2a, 1)[0] else None, self.m.u32(lab + 0x1c)))
        return out

    def marked(self):
        """the rows whose node the stock marked for a repaint since the last call (and clears the marks)"""
        out, nodes = [], self.va + self.sym['db_nodes']
        for i in range(8):
            if self.m.read(nodes + 0x28 * i + 0x24, 1)[0]:
                out.append(i)
            self.m.u8(nodes + 0x28 * i + 0x24, 0)
        return out


@pytest.fixture(params=['dsp_browser', 'dsp_meter,dsp_browser'])
def browser(request, m4emu, images):
    return Browser(m4emu, images[request.param])


def test_costs_beside_the_shown_models(browser):
    browser.run()
    assert browser.rows() == [(str((150 * (5 + i) + 49 + 50) // 100), 0xffffff) for i in range(8)]
    labels = browser.va + browser.sym['db_labels']
    for i in range(8):                                                  # the stock init's place: top right at x 790, 39 apart
        lab = labels + 0x30 * i
        assert (browser.m.u32(lab + 8), browser.m.u32(lab + 0xc), browser.m.read(lab + 0x20, 1)[0]) == (790, 25 + 39 * i, 2)
    assert len(browser.m.calls(ERASE)) == len(browser.m.calls(PAINT)) == 1
    assert len(browser.m.calls(STOCK_PAINT)) == 1


def test_only_changes_mark_rows(browser):
    browser.run()
    assert browser.marked() == list(range(8))
    browser.run()
    assert browser.marked() == []                                       # the same costs: no row marked, no repaint loop
    browser.first = 6                                                   # one row down: every text changes
    browser.run()
    assert browser.marked() == list(range(8))
    browser.model_row(3, True, 0x808080)                                # a model that cannot load: its grey, row 3 alone
    browser.run()
    assert browser.marked() == [3] and browser.rows()[3][1] == 0x808080


def test_reopened_on_the_same_list(browser):
    """Opened again on the same models, the stock marks its rows and nothing of ours changed: our rows beside the marked
    ones are painted too (found on the device 2026-12-22: the costs stayed away)."""
    nodes = 0x29f39000
    for i in range(8):
        browser.m.write(nodes + 0x28 * i, bytes(0x28))
        browser.m.u32(MODEL_LABELS + 0x30 * i + 0x2c, nodes + 0x28 * i)
    browser.run()
    browser.marked()
    browser.run()
    assert browser.marked() == []
    for i in (0, 1, 7):
        browser.m.u8(nodes + 0x28 * i + 0x24, 1)
    browser.run()
    assert browser.marked() == [0, 1, 7]


def test_hidden_rows(browser):
    browser.model_row(2, False, 0xffffff)                               # no model shown there
    browser.cost = lambda i: None if i == 9 else 100 * i                # item 9 (row 4) has no cost
    browser.run()
    rows = browser.rows()
    assert rows[2][0] is None and rows[4][0] is None and rows[0][0] == '5' and rows[7][0] == '12'
    browser.setting = 0                                                 # DSP Meter / Blocks Off
    browser.run()
    assert all(t is None for t, _ in browser.rows())


def test_short_list_and_large_cost(browser):
    browser.count, browser.first = 3, 9                                 # fewer than 8: from the first model, the rest hidden
    browser.cost = lambda i: 123456 if i == 1 else 100 * i
    for i in range(3, 8):
        browser.model_row(i, False, 0xffffff)
    browser.run()
    assert [t for t, _ in browser.rows()] == ['0', '999', '2'] + [None] * 5


def test_only_where_the_model_list_is_drawn(browser):
    """The stock paint draws the model list in modes 2, 6, 7 (and above); in the others (cursor in the category or
    subcategory column, found on the device 2026-12-21) its labels may still be flagged visible."""
    for mode, shown in ((0, False), (1, False), (2, True), (3, False), (4, False), (5, False), (6, True), (7, True)):
        browser.mode = mode
        browser.run()
        assert all((t is not None) == shown for t, _ in browser.rows()), mode
