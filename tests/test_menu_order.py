"""The HX Stomp's and the HX Stomp XL's Global Settings as tools/menu_order.py orders them, on the built Entry 0 run in an emulator:
every category, page and slot, a turn and a press of each knob, titles, icons, and builds that lack a feature."""
import struct
import types

import pytest

import features
from features import inst_level as il
import hxedit_settings as hs
import image_store as ims
import menu_order
import patch_amp as pa
import patch_menu as pm
import setting_ids
from firmware import reader, stock_entry, stock_xl_entry
from test_virtual_settings import OUT, VIEW

FLAGS = sorted({f for m in features.load() for f in features.flags(m)
                if any(n.startswith(features.name(m) + '.') for n in setting_ids.by_name())})
EMPTY = None
MENU = [        # (title, its pages after the stock ones that stay as they are, how many those are)
    ('Ins/Outs', [('phones_block.monitor', 'volume_off.controls', EMPTY), ('usb_monitor.path_a', 'usb_monitor.usb34_trim', EMPTY)], 2),
    ('Preferences', [(127, 136, 'more_blocks.enabled')], 3),
    ('Footswitches', [(17, 97, 98), (99, 'long_press.fs1', 'long_press.fs2'), ('long_press.fs3', 'long_press.fs4', 'long_press.fs5'),
                      ('long_press.hold_time', 'long_press.fs6_function', 'long_press.fs7_function'),
                      ('long_press.fs8_function', 'long_press.fs9_function', 'long_press.fs10_function'),
                      ('looper.stop_play', 'looper.dbl_press', 'more_snapshots.bank_switch')], 0),
    ('EXP Pedals', [(66, 71, EMPTY), ('exp_display.left', 'exp_display.right', EMPTY)], 0),
    ('MIDI/Tempo', [], 4),
    ('Displays', [(25, 'tap_color.color', 'label_color.color'), ('preset_color.color', 'preset_color.this', EMPTY),
                  ('bpm.font', 'bpm.color', 'bpm.dot'), ('breathing_line.motion', 'breathing_line.color', 'breathing_line.speed'),
                  ('breathing_line.thickness', 'breathing_line.views', EMPTY)], 0),
    ('Meters', [('gr.seg_size', 'gr.show_db', EMPTY), ('dsp_meter.browser', 'dsp_meter.blocks', 'dsp_meter.total'),
                ('io_meter.show', 'io_meter.number', EMPTY)], 0),
    ('LoXtra', [('inst_level.instrument', 'inst_level.level', 'dist_xover.auto_gain')], 0),
]
XL_MENU = [     # the XL has no More Blocks, EXP Display, Instrument, Distortion or I/O Meters, no Phones Monitor of ours, GR Meter or
                # Snapshot BankSel setting
    ('Ins/Outs', [(158, 'volume_off.controls', EMPTY), MENU[0][1][1]], 2), ('Preferences', [], 4),
    ('Footswitches', [('long_press.fs1', 'long_press.fs2', 'long_press.fs3'), ('long_press.fs4', 'long_press.fs5', 'long_press.fs6_hold'),
                      ('long_press.fs7_hold', 'long_press.fs8_hold', 'long_press.hold_time'),
                      ('long_press.fs6_function', 'long_press.fs7_function', 'long_press.fs8_function'),     # FS9..FS11
                      ('long_press.fs9_function', 'long_press.fs10_function', EMPTY), ('looper.stop_play', 'looper.dbl_press', EMPTY)], 3),
    ('EXP Pedals', [], 1), MENU[4], MENU[5],
    ('Meters', [('dsp_meter.browser', 'dsp_meter.blocks', 'dsp_meter.total')], 0),
]
STOMP = types.SimpleNamespace(key='stomp', layout=pm.STOMP_MENU, load=stock_entry, menu=MENU, pages=29, shift=0, sections=('Meters', 'LoXtra'))
XL = types.SimpleNamespace(key='xl', layout=pm.XL_MENU, load=stock_xl_entry, menu=XL_MENU, pages=28, shift=pm.XL_MENU_SHIFT, sections=('Meters',))


def build(*without, on=STOMP):
    mods = [m for m in features.load() if on is STOMP or getattr(m, 'XL_PORTED', False)]
    env = {f: '1' for m in mods for f in features.flags(m) if f in FLAGS and f not in without}
    env.pop('HX_REAL_NAMES', None)
    return pm.menu_entries(on.load, None, env, layout=on.layout)[0]


@pytest.fixture(scope='module')
def full():
    pytest.importorskip('unicorn')
    return build()


@pytest.fixture(scope='module', params=[STOMP, XL], ids=['stomp', 'xl'])
def unit(request):
    """The unit, with its full build's entries as .full."""
    pytest.importorskip('unicorn')
    request.param.load(0)
    request.param.full = build(on=request.param)
    return request.param


def menu(e0, on=STOMP):
    """[(title, [the IDs of each page])] of the menu, asked of the image's own lookup."""
    unit = hs.Unit(e0, hs.layouts()[on.key])
    counts = unit.word(unit.layout.counts)
    return [(hs._titles(unit, c, 0)[0], [tuple(unit.slot(c, p, s) for s in range(3)) for p in range(unit.word(counts + 4 * c))])
            for c in range(unit.read(on.layout.nav_cmp, 1)[0] + 1)]


def ids(page):
    by = setting_ids.by_name()
    return tuple(pm.EMPTY_SLOT if x is EMPTY else by.get(x, x) for x in page)


def test_the_order_names_settings_that_exist_once():
    names = menu_order.placed()
    known = {f'{features.name(m)}.{s.key}': m for m in features.load() for on in (STOMP, XL) for s in pm.feature_settings(m, on.layout)}
    assert len(set(names)) == len(names) and set(names) <= set(known) and set(menu_order.LABELS) <= set(names)
    assert set(menu_order.STOCK) <= set(pm.STOCK_CATEGORIES)
    for name in names:
        m = known[name]
        assert getattr(m, 'REPLACES', None) is None and getattr(m, 'BESIDE', None) is None, f'{name}: its module places it'
        assert all(f'{features.name(m)}.{s.key}' in names for on in (STOMP, XL)
                   for s in pm.feature_settings(m, on.layout)), f'{features.name(m)}: placed only in part'


def test_no_feature_keeps_a_section_of_its_own_on_the_stomp():
    names = {n.split('.')[0] for n in menu_order.placed()}
    own = [features.name(m) for m in features.load() if getattr(m, 'SETTINGS', ()) and getattr(m, 'MENU', True) is True]
    assert set(own) <= names, 'give its settings a place in tools/menu_order.py'


@pytest.mark.firmware
def test_every_category_page_and_slot(unit):
    got, stock = menu(unit.full[0], unit), menu(unit.load(0), unit)
    assert [t for t, _ in got] == [t for t, _, _ in unit.menu]
    for c, (title, pages, kept) in enumerate(unit.menu):
        assert got[c][1] == (stock[c][1][:kept] if kept else []) + [ids(p) for p in pages], title
    assert sum(len(p) for _, p in got) == unit.pages


@pytest.mark.firmware
def test_every_dispatch_loads_the_same_pages(unit):
    from test_hxtra import page_table
    read, grown = reader(unit.full[0]), [c for c, (_, pages, _) in enumerate(unit.menu) if pages]
    for c, (_, pages) in enumerate(menu(unit.full[0], unit)):
        want = tuple(i for p in pages for i in p)
        for site in unit.layout.sites:
            if c in grown:                      # the others are stock: no table of ours
                assert struct.unpack(f'<{len(want)}H', read(page_table(read, c, site, unit.layout), 2 * len(want))) == want, (c, site)


class Running:
    """A built Entry 0 with the menu's own turn and press handlers and the settings engine run for real; locks and the repaints are
    stubs, as in test_virtual_settings.Built."""

    def __init__(self, m4emu, unit):
        _, poff, slen, va, _ = pa._parse_e0_segments(unit.full[0])[6]
        self.m, self.layout, shift = m4emu.M4(unit.full[0][poff:poff + slen], va), unit.layout, unit.shift
        at = unit.layout.virtual_addresses
        for name in ('MUTEX_LOCK', 'MUTEX_UNLOCK', 'CHANGED'):
            self.m.stub(at[name] & ~1)
        self.m.stub(at['MEMCPY'] & ~1, lambda m: m.write(m.reg('r0'), m.read(m.reg('r1'), m.reg('r2'))))
        self.m.stub(0x28dce854 + shift)                 # the page's repaint, after a press
        if not shift:                                   # Active Instrument: its text, and the name editor a press opens
            for at_ in (il.SET_TEXT, il.SHOW_VIEW, il.SHOW_PANEL):
                self.m.stub(at_)
        self.changed, self.turn, self.press = at['CHANGED'] & ~1, 0x28dcef50 + shift, 0x28dcee60 + shift

    def get(self, sid):
        assert self.m.call(self.layout.get & ~1, sid, OUT) == 0, hex(sid)
        return self.m.read(OUT, 8)


@pytest.mark.firmware
def test_every_setting_of_ours_turns_and_presses_in_its_slot(unit, m4emu):
    """Each knob, through the stock turn and press handlers: only the setting in that slot changes."""
    pages = menu(unit.full[0], unit)
    every = [i for _, ps in pages for p in ps for i in p if i in setting_ids.VIRTUAL_IDS]
    by = setting_ids.by_name()
    assert sorted(every) == sorted(by[x] for _, ps, _ in unit.menu for p in ps for x in p if isinstance(x, str))
    for c, (_, ps) in enumerate(pages):
        for page, slots in enumerate(ps):
            for slot, sid in enumerate(slots):
                if sid not in setting_ids.VIRTUAL_IDS:
                    continue
                b = Running(m4emu, unit)
                b.m.write(VIEW, b'\0' * 0x50)
                b.m.write(VIEW + 0xa, bytes([c, page]))
                before = {v: b.get(v) for v in every}
                changed = lambda b=b, before=before: [v for v in every if b.get(v) != before[v]]
                b.m.call(b.turn, VIEW, slot, 4)
                if not changed():                       # it sits on its last value
                    b.m.call(b.turn, VIEW, slot, -4)
                assert changed() == [sid] and b.m.calls(b.changed)[-1][:2] == (VIEW, sid), (c, page, slot)
                b.m.call(b.press, VIEW, slot)           # a press: a two-value setting flips, another goes to its default or stays
                assert changed() in ([], [sid]), (c, page, slot)


@pytest.mark.firmware
def test_labels_name_their_feature_and_fit(unit):
    """The label a slot shows is menu_order's, else the module's, no wider than a slot (107 pixels, the screen's third)."""
    asked = hs.Unit(unit.full[0], hs.layouts()[unit.key])
    count, table = ims.font(unit.full[7], b'hx28_lightFont')
    width = lambda line: sum(ims.glyph(unit.full[7], table, ch)[1] for ch in line)
    own = {f'{features.name(m)}.{s.key}': s.label for m in features.load() for s in pm.feature_settings(m, unit.layout)}
    by, shown = setting_ids.by_name(), {i for _, pages in menu(unit.full[0], unit) for p in pages for i in p}
    names = [n for n in menu_order.placed() if by[n] in shown]
    assert len(names) > 20
    for name in names:
        label = menu_order.LABELS.get(name, own[name])
        assert asked.label(by[name]).encode() == label, name
        assert all(width(line) <= 107 for line in label.split(b'\n')), name


@pytest.mark.firmware
def test_our_sections_have_drawn_icons_by_the_title_and_in_the_strip(unit):
    read, full, n = reader(unit.full[0]), unit.full, len(unit.sections)
    stock_vals, lits = unit.layout.arrays['vals']
    vals, = struct.unpack('<I', read(lits[0], 4))
    icons = struct.unpack(f'<{6 + n}I', read(vals, 24 + 4 * n))
    assert icons[:6] == struct.unpack('<6I', reader(unit.load(0))(stock_vals, 24))
    first, = struct.unpack_from('<I', unit.load(7), 0x18)
    assert min(icons[6:]) >= first and len(set(icons)) == 6 + n
    px = lambda im: full[8][im.offset:im.offset + im.length]
    draws = [draw for title, draw, _ in menu_order.SECTIONS if title in unit.sections]
    for draw, index in zip(draws, icons[6:], strict=True):
        im = ims.image_at(full[7], full[8], index)
        assert (im.width, im.height) == (28, 28) and px(im) == draw(28, 28, pm.DRAWN_LEVEL)
        found = [i for i in range(first, struct.unpack_from('<I', full[7], 0x18)[0])
                 if px(ims.image_at(full[7], full[8], i)) in (draw(46, 46, 1), draw(46, 46, pm.STRIP_DIMMED))]
        assert len(found) == 2
    stock = ims.image(unit.load(7), unit.load(8), b'Icon_Prefs')
    assert abs(ims.peak(unit.load(8)[stock.offset:stock.offset + stock.length]) - pm.DRAWN_LEVEL) < 0.02


@pytest.mark.firmware
def test_the_xl_without_the_dsp_meter_has_no_section_of_ours_and_the_looper_joins_a_free_page():
    pytest.importorskip('unicorn')
    got = dict(menu(build('HX_DSP_METER', 'HX_LONG_PRESS', on=XL)[0], XL))
    assert list(got) == ['Ins/Outs', 'Preferences', 'Footswitches', 'EXP Pedals', 'MIDI/Tempo', 'Displays']
    assert got['Footswitches'][3:] == [ids(('looper.stop_play', 'looper.dbl_press', EMPTY))]


@pytest.mark.firmware
@pytest.mark.parametrize('without, gone, pages', [
    (('HX_BREATHING_LINE', 'HX_BPM'), {'breathing_line', 'bpm'}, {'Displays': 2}),
    (('HX_DSP_METER', 'HX_IO_METER'), {'dsp_meter', 'io_meter'}, {'Meters': 1}),
    (('HX_INST_LEVEL', 'HX_DIST_XOVER'), {'inst_level', 'dist_xover'}, {'LoXtra': None}),
    (('HX_INST_LEVEL',), {'inst_level'}, {'LoXtra': 1}),
    (('HX_EXP_DISPLAY', 'HX_MORE_BLOCKS'), {'exp_display', 'more_blocks'}, {'EXP Pedals': 1, 'Preferences': 4}),
    (('HX_LONG_PRESS',), {'long_press'}, {'Footswitches': 3}),
])
def test_a_missing_feature_leaves_no_empty_page_or_category(without, gone, pages):
    pytest.importorskip('unicorn')
    got = dict(menu(build(*without)[0]))
    for title, n in pages.items():
        assert (len(got[title]) if title in got else None) == n, title
    shown = [i for ps in got.values() for p in ps for i in p]
    assert all(any(i != pm.EMPTY_SLOT for i in p) for ps in got.values() for p in ps)
    lost = {i for n, i in setting_ids.by_name().items() if n.split('.')[0] in gone}
    assert not lost & set(shown)
