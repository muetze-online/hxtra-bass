"""floor_overlay feature menu (tools/patch_floor_menu.py, src/m4/floor/floor_menu.s): HXtra's pages behind the stock ones of
Footswitches, EXP Pedals and Displays and its own category in the Helix Floor's Global Settings, on the stock base (HELIX_FLOOR_HXF), built through floor_overlay's main, which adds it to every feature with settings.

The image: the hooks, the two jumps, the grid's code and positions, the literals, the module at its place, the three
pictures' pixels in Entry 9 and nothing else in it; without a setting for the category the grid and the pictures stay stock, a
feature without settings leaves the whole menu so.
The M4, the built image's own Entry 0 in the emulator, entered at the stock functions: the page function gives HXtra's pages in
their places (test_layout: the whole menu by its labels) and the stock ones as in the stock image, and so do a knob's turn and press
in every category, page and slot; the limits function, labels and value texts of every setting; the change handler repaints the knob that shows a changed setting, in all seven categories. The module's other hooks are
entered as their jumps enter them, the firmware's widget functions stubbed: knob turn and press, title, the cell's init, paint, show
and highlight. The grid: the stock move code's column and row for all seven cells and the empty eighth.
Stubbed, so not covered: the widgets' drawing, the store's write to flash, the icon on the LCD (muetze's test)."""
import re
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for d in ('tools', 'tools/sharc'):
    sys.path.insert(0, str(ROOT / d))
from floor_images import every, archives as written_archives, machine, needed, read as rd, written  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import m4asm  # noqa: E402
import patch_floor_breathing_line as bl  # noqa: E402
import patch_floor_gr as gr  # noqa: E402
import patch_floor_label_color as lc  # noqa: E402
import patch_floor_menu as mn  # noqa: E402
import patch_floor_mirror as fm  # noqa: E402
import patch_floor_virtual as vs  # noqa: E402

pytestmark = pytest.mark.firmware
ALL = 'click,dist_mix,auto_gain,di_blend,dsp_meter,tap_color,bpm,tuner,gr,breathing_line,label_color,screen_mirror'
BPM = [s[0] for s in vs.BPM]
LC = vs.LABEL[0][0]                              # Label Color, in the images with label_color
FULL = every('stock')
FS, EXP, DISP, HX = 3, 4, 5, 6                  # Footswitches, EXP Pedals, Displays, HXtra's own
CASES = {'breathing_line': {DISP: [[131, 58, 59, 60]]}, 'gr': {DISP: [[132, 119]]}, 'tap_color,bpm': {DISP: [[*BPM, 121]]},
         'tuner': {HX: [[125, 129]]},
         ALL: {DISP: [[131, 58, 59, 60, LC], [*BPM, 121], [132, 119, 74, 122]], HX: [[vs.AUTO_GAIN[0][0]], [125, 129]]},
         FULL: {FS: [[*range(0xcf, 0xd4), 0xde], [*range(0xd4, 0xd9)], [*range(0xd9, 0xde)]], EXP: [[s[0] for s in vs.EXP_SETTINGS]],
                DISP: [[131, 58, 59, 60, LC], [*BPM, 121, 123, 124], [132, 119, 74, 122, *(s[0] for s in vs.IO_SETTINGS)]],
                HX: [[63, 120, vs.AUTO_GAIN[0][0]], [125, 129, *(s[0] for s in vs.LOOPER)], [s[0] for s in vs.TEST_SETTINGS]]}}
LAYOUT = {                                      # the whole of HXtra's menu as a unit shows it (muetze 2026-12-31), but for the test page
    (FS, 1): 'Hold FS1, Hold FS2, Hold FS3, Hold FS4, Hold FS5, Hold Time', (FS, 2): 'Hold FS7, Hold FS8, Hold FS9, Hold FS10, Hold FS11',
    (FS, 3): 'Function FS13, Function FS14, Function FS15, Function FS16, Function FS17',
    (EXP, 1): 'Home EXP Upper, Home EXP Lower',
    (DISP, 1): 'Breathing Type, Breathing Color, Breathing Speed, Breathing Size, Label Color',
    (DISP, 2): 'BPM Font Size, BPM Color, BPM Dot Position, Tap LED Color, Preset LED Color, This Preset',
    (DISP, 3): 'GR Meter Size, GR Meter dB, DSP Meter Blocks, DSP Meter Paths, I/O Meter Source, I/O Meter Number',
    (HX, 0): 'Active Instr., Instr. Level, Dist Mix Auto-Gain',
    (HX, 1): 'Tuner Activation, Lock Tuner Settings, Looper Stop>Ply, Looper DblPress',
    (HX, 2): 'Virtual Choice, Virtual Switch',
}
PAGE_ID, LONG_LABEL, CHANGED = 0x280c2cd8, 0x28094020, 0x280c31f8
MOVE, RETURN = 0x280c3ed4, 0x28ff0000
PANEL, PANEL_TURN, PANEL_PRESS = 0x29f03000, 0x280c3b08, 0x280c3738      # the knob panel's own (event, panel), (panel, slot)
STORE_TURN, STORE_RESET = 0x28150cb0, 0x28150930                        # (ID, clicks, ...), (context, ID, ...)
OWN_CODE = (0x2809305c, 0x28125f98, 0x280c312c)                         # what a press calls besides: a lock's state, the context, the redraw
OBJ, VALUE, OUT, DATA = 0x29f00000, 0x29f01000, 0x29f02000, 0x2818884c
STORE = 0x284e80ac
LOCK, UNLOCK, KNOB, REDRAW = 0x2808ee38, 0x2808ee44, 0x280c2da4, 0x2808a060
WIDGETS = {'set_image': 0x2808e604, 'set_colour': 0x2808e080, 'erase_image': 0x2808e4e0, 'erase_label': 0x2808de50,
           'paint_image': 0x2808e56c, 'paint_label': 0x2808de84, 'inval_image': 0x2808e4c4, 'inval_label': 0x2808de24,
           'image_init': 0x2808e78c, 'image_pos': 0x2808e678, 'image_anchor': 0x2808e6f4, 'label_init': 0x2808e200,
           'label_pos': 0x2808e008, 'label_font': 0x2808e0b0, 'label_anchor': 0x2808e140, 'label_buffer': 0x2808e198,
           'set_text': 0x2808df40, 'set_title': 0x280cd274}


def module(e0):
    """(its address, symbols): from the jump at the limits function."""
    _, sym = m4asm.assemble_module(mn.SRC)
    lit = rd(e0, mn.LIMITS, 8)
    assert lit[:4] == fm.jump(0)[:4]
    return (struct.unpack('<I', lit[4:])[0] & ~1) - sym['mn_limits'], sym


def text_next(e0):
    """Where the module's value text goes on to for the IDs that are not its own (0: the stock code)."""
    va, sym = module(e0)
    assert rd(e0, mn.TEXT_FN, 8) == fm.jump(va + sym['mn_text'])
    return struct.unpack('<I', rd(e0, va + sym['mn_next'], 4))[0]


def lc_menu(e0):
    """Where Label Color's check of a changed setting goes on to."""
    _, sym = fm.assemble(lc.SRC, lc.head())
    at = struct.unpack('<I', rd(e0, lc.CHANGED + 4, 4))[0] - 1 - sym['label_changed']
    return struct.unpack('<I', rd(e0, at + sym['label_menu'], 4))[0]


def page_ids(m, cat, page):
    m.write(OUT, bytes(10) + bytes([cat, page]))
    return [m.call(PAGE_ID, OUT, k) for k in range(6)]


def counts(m):
    """The pages of each stock category and of HXtra's, 0 without it, as the panel's code reads them."""
    at, = struct.unpack('<I', m.read(next(iter(mn.COUNTS_AT)), 4))
    return [*struct.unpack('<6I', m.read(at, 24)), 0 if at == mn.COUNTS else struct.unpack('<I', m.read(at + 24, 4))[0]]


def hx_places(m):
    """{(category, page): the IDs there} of HXtra's pages, by the firmware's page function: those behind the stock ones, then category 6's."""
    out, n = {}, counts(m)
    for cat, first in enumerate((*mn.STOCK_COUNTS, 0)):
        for page in range(first, n[cat]):
            ids = page_ids(m, cat, page)
            k = len([i for i in ids if i != mn.EMPTY])
            assert k and ids[k:] == [mn.EMPTY] * (6 - k)                # no gap before the last
            out[cat, page] = ids[:k]
    assert page_ids(m, 6, n[6]) == [mn.EMPTY] * 6
    return out


def hx_pages(m):
    """The IDs on each of them."""
    return list(hx_places(m).values())


def places(case):
    """hx_places' answer for a CASES entry."""
    return {(cat, page): ids for cat, own in case.items() for page, ids in enumerate(own, (*mn.STOCK_COUNTS, 0)[cat])}


def value_text(m, sid, value, size=0x20):
    """The value text of value, typed as the firmware's limits type sid."""
    assert limits(m, sid)[0] == 0
    m.write(VALUE, struct.pack('<2I', m.read(OBJ + 8, 1)[0], value))
    m.write(OUT, b'\xee' * 64)
    assert m.call(mn.TEXT_FN, sid, VALUE, OUT, size) == 0
    return m.read(OUT, 64).split(b'\0')[0]


def limits(m, sid):
    """(the limits function's result, the record's types, its (value, min, max, default))."""
    m.write(OBJ, bytes(0x28))
    m.u32(OBJ + 4, sid)
    done = m.call(mn.LIMITS, OBJ)
    rec = struct.unpack('<8I', m.read(OBJ + 8, 32))
    return done, [x & 0xff for x in rec[0::2]], rec[1::2]


@pytest.fixture(scope='module')
def archives(tmp_path_factory):
    """{features: the image}, stock under ''"""
    return written_archives(tmp_path_factory, (*CASES, 'screen_mirror'))


@pytest.fixture(scope='module')
def images(archives):
    return {names: kp.get_entry_swapped(a, 0) for names, a in archives.items()}


def test_image(images):
    code, _ = m4asm.assemble_module(mn.SRC)
    for names, want in CASES.items():
        e0 = images[names]
        va, sym = module(e0)
        ids = sorted(i for own in want.values() for p in own for i in p)
        assert mn.own(lambda a, n: rd(e0, a, n)) == ids
        stock = mn.stock_pages(lambda a, n: rd(images[''], a, n))
        longer = {cat: stock[cat] + own for cat, own in mn.behind(ids).items()}
        titles = struct.unpack('<I', rd(e0, va + sym['mn_hx_titles'], 4))[0]
        more, *at_, at_longer = mn.data(ids, mn.pages(ids), longer, titles)
        assert rd(e0, titles, len(more)) == more and set(at_longer) == set(want) - {HX}
        full, at, _ = mn.build(mn.pages(ids), longer, text_next(e0), *at_)
        assert at == va and va % 8 == 0 and mn.CODE_TOP - mn.ROOM <= va and rd(e0, va, len(full)) == full
        filled = {sym[n] + k for n, size in (('mn_next', 4), ('mn_titles7', 28), ('mn_counts7', 28), ('mn_hx_n', 4), ('mn_hx_ids', 4),
                                             ('mn_hx_titles', 4), ('mn_tab', 4)) for k in range(size)}
        assert all(full[i] == b for i, b in enumerate(code) if i not in filled)
        category = HX in want                   # without a page of its own the grid stays the stock's
        before = lc.CHANGED if 'label_color' in names else None       # label_color's goes before the menu's own
        if before:
            assert lc_menu(e0) == va + sym['mn_repaint'] | 1
        for site, (old, name) in (mn.HOOKS | mn.REPAINT).items():
            assert site == before or site % 4 == 0 and rd(e0, site, 8) == (fm.jump(va + sym[name]) if category or site in mn.REPAINT else bytes.fromhex(old))
        for site, versions in mn.CODE.items():
            assert rd(e0, site, len(versions[0]) // 2).hex() == versions[category]
        for site, versions in mn.GRID.items():
            assert struct.unpack('<6I', rd(e0, site, 24)) == versions[category]
        for site, (old, name) in (mn.LITERALS | mn.COUNTS_AT).items():
            assert struct.unpack('<I', rd(e0, site, 4))[0] == (va + sym[name] if category or site in mn.COUNTS_AT else old)
        for cat, sites in mn.TABLE_REFS.items():
            assert {struct.unpack('<I', rd(e0, site, 4))[0] for site in sites} == {at_longer.get(cat, mn.TABLES[cat])}
        assert list(struct.unpack('<7I', rd(e0, va + sym['mn_counts7'], 28))) == \
            [n + len(want.get(cat, ())) for cat, n in enumerate((4, 2, 2, 1, 1, 1, 0))]


def test_image_without_settings(images):
    """screen_mirror alone has no setting: the menu's code as in the stock image."""
    for site, n in [(mn.LIMITS, 10), (mn.TEXT_FN, 8)] + [(s, 8) for s in mn.HOOKS | mn.REPAINT] + [(s, 24) for s in mn.GRID] \
            + [(s, 4) for s in (*mn.LITERALS, *mn.COUNTS_AT, *(x for sites in mn.TABLE_REFS.values() for x in sites))]:
        assert rd(images['screen_mirror'], site, n) == rd(images[''], site, n)


def test_build_log_names_the_pages(tmp_path, capsys):
    written(needed(), str(tmp_path / 'out.hxf'), 'breathing_line,tuner')
    line = next(ln for ln in capsys.readouterr().out.splitlines() if 'Helix Floor: Global Settings, ' in ln)
    assert '; Displays 2: 131, 58, 59, 60; LoXtra: Tuner/Looper: 125, 129; value text' in line


def test_menu_alone_names_what_it_goes_with(tmp_path):
    with pytest.raises(SystemExit, match='menu goes with') as refused:
        written(needed(), str(tmp_path / 'out.hxf'), 'menu')
    for name in (*vs.SETTINGS, 'dsp_meter', 'tap_color', 'tuner', 'gr', 'breathing_line', 'preset_color', 'inst_level'):
        assert re.search(rf'\b{name}\b', str(refused.value)), name


def test_pictures(archives):
    """Entry 9: the three Info pictures are ours, at the stock items' places; no other byte changes; 8 is the stock one. Without the
    category it is the stock one too."""
    stock, new = archives[''], archives['tuner']
    assert kp.get_entry_swapped(stock, mn.E_PIXELS) == kp.get_entry_swapped(archives['breathing_line'], mn.E_PIXELS)
    assert kp.get_entry_swapped(stock, mn.E_INDEX) == kp.get_entry_swapped(new, mn.E_INDEX)
    a, b, index = (kp.get_entry_swapped(x, e) for x, e in ((stock, 9), (new, 9), (stock, 8)))
    assert len(a) == len(b)
    records, items = struct.unpack_from('<I', index, 0x14)[0], struct.unpack_from('<I', a, 12)[0]
    spans = []
    for pic, w, h, level in mn.PICTURES:
        item, = struct.unpack_from('<I', index, records + 48 * pic + 8)
        n, at = struct.unpack_from('<2I', a, items + 8 * item)
        px = struct.unpack(f'<{w * h}H', b[at:at + n])
        assert b[at:at + n] == mn.icon(w, h, level) and max(px) == level * 0x421 and px[0] == 0 == px[w // 2]  # corner, above the square
        assert 40 < sum(p > 0 for p in px) < w * h // 2
        spans.append((at, at + n))
    changed = [i for i in range(0, len(a), 4) if a[i:i + 4] != b[i:i + 4]]
    crc = [i for i in changed if not any(lo - 3 <= i < hi for lo, hi in spans)]
    assert changed and all(i < 32 for i in crc), crc[:8]


@pytest.mark.parametrize('names', list(CASES))
def test_pages(m4emu, images, names):
    """HXtra's pages in their places; the stock pages of the six stock categories show what they show in the stock image."""
    m, stock = machine(m4emu, images[names]), machine(m4emu, images[''])
    assert hx_places(m) == places(CASES[names]) and hx_places(stock) == {}
    for cat, n in enumerate(mn.STOCK_COUNTS):
        for page in range(n):
            assert page_ids(m, cat, page) == page_ids(stock, cat, page), (cat, page)
    assert page_ids(m, 7, 0) == [mn.EMPTY] * 6


def test_layout(m4emu, images):
    """Every setting's place in the image with all features, by the firmware's own labels: the first line above the second."""
    m = machine(m4emu, images[FULL])

    def label(sid):
        assert m.call(LONG_LABEL, sid, OUT, 0x21) >= 0
        return m.read(OUT, 0x21).split(b'\0')[0].decode().replace('\n', ' ')
    assert {place: ', '.join(map(label, ids)) for place, ids in hx_places(m).items()} == LAYOUT


def test_limits_and_texts(m4emu, images):
    """Every setting of the category: limits, label and value texts; the neighbouring and the stock IDs as in the stock image."""
    m, stock = machine(m4emu, images[ALL]), machine(m4emu, images[''])
    for sid, label, choices, default in bl.SETTINGS + gr.SETTINGS:
        assert limits(m, sid) == (0, [2] * 4, (default, 0, len(choices) - 1, default)), sid
        assert [value_text(m, sid, v) for v in range(len(choices))] == list(choices)
        assert value_text(m, sid, len(choices)) == choices[default] and value_text(m, sid, 0, 4) == choices[0][:3]
        m.call(LONG_LABEL, sid, OUT, 27)
        assert m.read(OUT, 27).rstrip(b'\0') == label
    mine = {i for own in CASES[ALL].values() for p in own for i in p}
    for sid in set(range(0x89)) - mine:
        assert limits(m, sid) == limits(stock, sid), sid
    for sid in (25, 26, 27, 14, 73, 103, 127, 136):
        for v in (0, 1):
            assert value_text(m, sid, v) == value_text(stock, sid, v), sid
    for sid in (0x17e, 0x17f):                                          # past the last: the stock function's refusal
        m.u32(OBJ + 4, sid)
        stock.u32(OBJ + 4, sid)
        assert m.call(mn.LIMITS, OBJ) == stock.call(mn.LIMITS, OBJ)
    assert value_text(m, 122, 2) == b'Numbers' and value_text(m, BPM[0], 1) == b'L' and value_text(m, 125, 1) == b'Press'


@pytest.mark.parametrize('names', list(CASES))
def test_redraw(m4emu, images, names):
    """The panel's change handler repaints the knob of a setting that changes in HXtra's pages, and what the stock image's repaints
    in the stock ones (Tempo Select: the BPM's knob too)."""
    machines = [machine(m4emu, images[n]) for n in (names, '')]

    def repainted(m, cat, page, sid):
        m.write(OUT, bytes(10) + bytes([cat, page]))
        m.log.clear()
        m.call(CHANGED, OUT, sid)
        assert len(m.calls(LOCK)) == len(m.calls(UNLOCK)) and all(c[0] == OUT for c in m.calls(KNOB))
        return [c[1] for c in m.calls(KNOB)]
    for m in machines:
        for va in (KNOB, LOCK, UNLOCK, REDRAW):
            m.stub(va)
    m, stock = machines
    for (cat, page), ids in places(CASES[names]).items():
        first = page_ids(stock, cat, 0)[0] if cat < HX else 25          # the stock page's first: shown on another page
        for sid in (*ids, 200, 25, first, 131 if names == 'gr' else 132 if names == 'breathing_line' else 99):
            same = {sid, *vs.ids.VIRTUAL_IDS}                   # the virtual settings with every change: it may be their container's
            assert repainted(m, cat, page, sid) == [k for k, i in enumerate(ids) if i in same], (cat, page, sid)
    for cat in range(6):
        for sid in (*(i for i in page_ids(stock, cat, 0) if i != mn.EMPTY), 121, 131, 200):
            assert repainted(m, cat, 0, sid) == repainted(stock, cat, 0, sid), (cat, sid)


class Hooks:
    """One emulated M4 with the firmware's widget functions stubbed, to enter the module at a hook as its jump does."""

    def __init__(self, m4emu, e0):
        m = self.m = machine(m4emu, e0)
        self.va, self.sym = module(e0)
        self.w7, self.widget_calls, self.reached = self.va + self.sym['mn_w7'], [], None
        for n, at in WIDGETS.items():
            m.stub(at, lambda m, n=n: self.widget_calls.append((n, *(m.reg(r) for r in ('r0', 'r1', 'r2', 'r3')))))
        for at in (LOCK, UNLOCK, REDRAW):
            m.stub(at)
        for at in ENDS:
            m.stub(at, lambda m, at=at: self._arrive(at))

    def _arrive(self, at):
        self.reached = at
        self.m.uc.emu_stop()

    def enter(self, name, stack=b'', **regs):
        """-> where it went on in the stock code (None: to RETURN, the address its caller put on the stack); SP as it went in there, and
        as before the stack given at RETURN."""
        m, sp = self.m, 0x28f00000 - len(stack)
        self.reached, m.stray = None, None
        self.widget_calls.clear()
        m.log.clear()
        m.write(sp, stack)
        for k in range(12):
            m.reg(f'r{k}', regs.get(f'r{k}', 0x1110 + k))
        m.reg('sp', sp)
        m.reg('lr', RETURN | 1)
        m.uc.emu_start((self.va + self.sym[name]) | 1, RETURN, count=20000)
        assert m.stray is None, hex(m.stray)
        assert self.reached or m.reg('pc') == RETURN, 'a loop?'
        assert m.reg('sp') == (sp if self.reached else 0x28f00000)
        return self.reached


TURN = (0x280c3bb6, 0x280c3ba4, 0x280c3b92, 0x280c3b80, 0x280c3b6e, 0x280c3b38)
PRESS = (0x280c3794, 0x280c37a6, 0x280c37b8, 0x280c37ca, 0x280c37dc, 0x280c374e)
ENDS = (*TURN, *PRESS, 0x280c3b48, 0x280c3b34, 0x280c375e, 0x280c3790, 0x280c2f5e)      # ... and where the hooks go on


def test_stock_switch_cases(images):
    """The module's case tables are the stock switches' own (their tbb tables behind the code the jumps cover)."""
    e0, stock = images['tuner'], images['']
    va, _ = module(e0)
    code = rd(e0, va, 0x900)
    for site, tbb, cases in ((0x280c3b1c, 0x280c3b20, TURN), (0x280c3740, 0x280c3744, PRESS)):
        table = rd(stock, tbb + 4, 6)
        assert tuple(tbb + 4 + 2 * b for b in table) == cases, hex(site)
        assert struct.pack('<6I', *(c | 1 for c in cases)) in code


def test_turn_and_press(m4emu, images):
    h = Hooks(m4emu, images[FULL])
    m = h.m
    own = CASES[FULL][HX]
    for page in range(len(own) + 1):
        ids = (own[page] if page < len(own) else []) + [mn.EMPTY] * 6
        m.write(OUT, bytes(10) + bytes([6, page]))                      # the panel's category and page
        for k in range(6):
            assert h.enter('mn_turn', r0=0x55, r1=OUT, r2=6, r3=k) == 0x280c3b48
            assert (m.reg('r4'), m.reg('r0')) == (ids[k], 0x55)
            assert h.enter('mn_press', r0=OUT, r1=k, r3=6, r4=OUT) == 0x280c375e
            assert (m.reg('r5'), m.reg('r4')) == (ids[k], OUT)
    for cat in range(6):
        assert h.enter('mn_turn', r1=OUT, r2=cat) == TURN[cat] and h.enter('mn_press', r0=OUT, r3=cat) == PRESS[cat]
    assert h.enter('mn_turn', r1=OUT, r2=7) == 0x280c3b34 and h.enter('mn_press', r0=OUT, r3=7) == 0x280c3790


@pytest.mark.parametrize('names', ('', *CASES))
def test_every_knob(m4emu, images, names):
    """Whole, from the panel's own turn and press functions: every slot of every page, stock and HXtra's, gives the setting it shows to
    the store's turn and to its reset; an empty one gives nothing. The stock's three with code of their own (14, 15, 128) stop there."""
    m, n = machine(m4emu, images[names]), 0
    for at in (STORE_TURN, STORE_RESET, *OWN_CODE):
        m.stub(at, lambda m: m.reg('r0', 0))
    here = hx_places(m)
    for cat, first in enumerate((*mn.STOCK_COUNTS, 0)):
        for page in range(max(first, counts(m)[cat])):
            shown = page_ids(m, cat, page)
            assert cat == HX or page >= first or shown == list(mn.stock_pages(lambda a, k: rd(images[''], a, k))[cat][page])
            for k, sid in enumerate(shown):
                if sid in (14, 15, 16, 128):
                    continue
                m.write(PANEL, bytes(10) + bytes([cat, page]) + bytes(0x60))
                m.write(OUT, struct.pack('<2Bxxi', 0, k, 4))
                m.log.clear()
                m.call(PANEL_TURN, OUT, PANEL)
                assert [c[:2] for c in m.calls(STORE_TURN)] == ([] if sid == mn.EMPTY else [(sid, 4)]), (cat, page, k)
                m.call(PANEL_PRESS, PANEL, k)
                assert [c[1] for c in m.calls(STORE_RESET)] == ([] if sid == mn.EMPTY else [sid]), (cat, page, k)
                n += (cat, page) in here and sid != mn.EMPTY
    assert n == sum(map(len, here.values()))


def cstr(m, at):
    return m.read(at, 64).split(b'\0')[0]


def test_titles(m4emu, images):
    """The knob panel's title: the page's in category 6, the stock string in the others."""
    h = Hooks(m4emu, images[ALL])
    shown = [b'LoXtra: Instrument', b'LoXtra: Tuner/Looper']
    for cat, page, want in [(6, k, t) for k, t in enumerate(shown)] + [(6, 5, shown[0])] + [(c, p, None) for c in range(6) for p in range(4)]:
        h.m.write(OUT, bytes(10) + bytes([cat, page]))
        assert h.enter('mn_title', r2=cat, r6=OUT) == 0x280c2f5e
        (name, text, *_), = h.widget_calls
        assert name == 'set_title'
        assert cstr(h.m, text) == want if want else text == mn.STOCK_TITLES[cat]


def test_cell(m4emu, images):
    """The seventh cell: its widgets made at the menu's init, painted after the others, placed beside them when the menu shows."""
    h = Hooks(m4emu, images['tuner'])
    m, w = h.m, h.w7
    regs = list(range(0x60, 0x68))                                      # what the stock prologue pushed: r4..r11
    h.enter('mn_init7', struct.pack('<9I', *regs, RETURN | 1), r0=0x400, r1=0x500, r2=9)
    calls = h.widget_calls
    assert calls.pop()[:4] == ('set_text', 0x400, 0x500, 9)             # the call the jump covered, last
    assert [c[0] for c in calls] == ['image_init', 'image_pos', 'image_anchor', 'set_image', 'label_init', 'label_pos', 'label_font',
                                     'set_colour', 'label_anchor', 'label_buffer', 'set_text']
    by = {c[0]: c[1:] for c in calls}
    assert by['image_init'][:2] == (w, w + 0x24) and by['image_pos'][:3] == (w, 490, 249) and by['set_image'][:2] == (w, 690)
    label = w + 0x50
    assert by['label_init'][:2] == (label, label + 0x30) and by['label_pos'][:3] == (label, 490, 283)
    assert by['set_colour'][:2] == (label, 0x666666) and by['label_buffer'][:2] == (label, label + 0x58)
    assert by['set_text'][0] == label and cstr(m, by['set_text'][1]) == b'LoXtra' and by['set_text'][2] == len(b'LoXtra')
    assert [m.reg(f'r{k}') for k in range(4, 12)] == regs

    h.enter('mn_paint7', struct.pack('<8I', *regs[:7], RETURN | 1), r4=0x400)
    assert [c[:4] for c in h.widget_calls] == [(n, 0x400, 0x400, w + d) for n, d in (
        ('erase_image', 0), ('erase_label', 0x50), ('paint_image', 0), ('paint_label', 0x50))]
    assert len(m.calls(UNLOCK)) == 1 and [m.reg(f'r{k}') for k in range(4, 11)] == regs[:7]

    for moved in (False, True):                                         # beside its neighbours: column 2's x, row 1's y
        for at, v in ((0xfc + 2 * 0x24 + 0xc, 490), (0xfc + 4 * 0x24 + 0x10, 249), (0x2c4 + 2 * 0x30 + 8, 490), (0x2c4 + 4 * 0x30 + 0xc, 283)):
            m.u32(DATA + at, v)
        for at, x, y in ((w + 0xc, 490, 249), (w + 0x58, 490, 283)):
            m.write(at, struct.pack('<2I', x - 7 * moved, y))
        h.enter('mn_show7', bytes(8) + struct.pack('<4I', *regs[:3], RETURN | 1), r1=1, r4=DATA)
        places = [('image_pos', w, 490, 249), ('label_pos', w + 0x50, 490, 283)] if moved else []
        assert [c[:4] for c in h.widget_calls if c[0].endswith('_pos')] == places
        assert [c[:2] for c in h.widget_calls if c[0].startswith('inval')] == [('inval_image', w), ('inval_label', w + 0x50)]
        assert [c[:2] for c in m.calls(REDRAW)] == [(1, 1)] and [m.reg(f'r{k}') for k in range(4, 7)] == regs[:3]


GRID_CELLS = ((0, 1, 2, 3), (4, 5, 6, None))
UP, DOWN, LEFT, RIGHT = range(4)


def test_grid(m4emu, images):
    """The stock move code on the 4 x 2 grid: every step from every cell, its highlight moved along; nothing past the edges."""
    e0 = images['tuner']
    dim, lit = (682, 694, 692, 688, 686, 684, 690), (683, 695, 693, 689, 687, 685, 691)
    m = machine(m4emu, e0)
    va, sym = module(e0)
    w7, data, seen = va + sym['mn_w7'], OBJ, []
    for n in ('set_image', 'set_colour'):
        m.stub(WIDGETS[n], lambda m, n=n: seen.append((m.reg('r0'), m.reg('r1'))))
    for at in (LOCK, UNLOCK, REDRAW, 0x28092c5c, 0x28092cfc):
        m.stub(at)
    m.stub(0x28092920, lambda m: m.reg('r0', 0))
    for row, cells in enumerate(GRID_CELLS):
        for col, cat in enumerate(cells):
            if cat is None:
                continue
            for step, (dr, dc) in {UP: (-1, 0), DOWN: (1, 0), LEFT: (0, -1), RIGHT: (0, 1)}.items():
                r, c = row + dr, col + dc
                new = GRID_CELLS[r][c] if 0 <= r < 2 and 0 <= c < 4 else None
                m.write(data, bytes(5) + bytes([cat, 0, 3, col, row]))
                seen.clear()
                m.call(MOVE, data, step)
                got = m.read(data, 10)
                if new is None:
                    assert got[5:] == bytes([cat, 0, 3, col, row]) and not seen, (cat, step)
                    continue
                assert got[5:] == bytes([new, 0, 0, c, r]), (cat, step, got)
                images_ = {k: data + 0xfc + 0x24 * k if k < 6 else w7 for k in (cat, new)}
                labels = {k: data + 0x2c4 + 0x30 * k if k < 6 else w7 + 0x50 for k in (cat, new)}
                assert seen == [(images_[cat], dim[cat]), (labels[cat], 0x666666), (images_[new], lit[new]), (labels[new], 0xffffff)]
