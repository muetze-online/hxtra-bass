"""The NAM block's symbol and color: its category in Entry 3, and its title drawn again from its Model knob (the stock redraw and
ir-title's code run in unicorn, tests/m4emu.py)."""
import functools
import os

import pytest

import patch_amp as pa
import patch_menu as pm
from features import nam_title as nt
from firmware import reader, stock_e0, stock_entry

pytestmark = pytest.mark.firmware

NAM, KNOB = 555, 6
STYLE, TITLE = 0x28d9e01c, 0x28dbea98           # (style, &out 44 bytes); (block, &style)
BLOCK, ENTER = 0x28a00000, 0x28a10000
AMP, IR = 16, 19


def enter(site):
    """(block, knob) -> the drawing's frame, with its block in r5 and the knob it draws at [sp,#0x6c], then on at site."""
    a = pm.Asm(ENTER)
    a.raw(bytes.fromhex('2de9f04f'))            # push.w {r4-r11,lr}
    a.h(0xb0a7, 0x911b, 0x4605)                 # sub sp,#156; str r1,[sp,#0x6c]; mov r5,r0
    a.bw(site)
    return a.bytes()


@functools.lru_cache(maxsize=None)
def with_nam():
    """The stock Entry 0 with a stock effect's preset ID moved to 555, so ir-title takes it, and its title code."""
    e0 = bytearray(stock_e0())
    segs = pa._parse_e0_segments(e0)
    A = pa.e0_device(segs)
    read = reader(bytes(e0))
    found = False
    for idx in range(pa.E0_BLIST_SLOTS):        # the first model of a list that is neither the IRs' nor a subcategory 1
        lptr, count = (int.from_bytes(read(t + 4 * idx, 4), 'little') for t in (A.BLIST_PTR_TAB, A.BLIST_CNT_TAB))
        if not lptr or idx // 4 == 15 or idx % 4 == 1:
            continue
        for k in range(count):
            if read(lptr + 48 * k + 8, 4) == b'\xff' * 4:
                o = pa._e0_vaddr_to_foff(segs, lptr + 48 * k + 12, 2)
                e0[o:o + 2] = NAM.to_bytes(2, 'little')
                found = True
                break
        if found:
            break
    assert found
    plain = pa.ir_title_cave
    seg6 = segs[6][3]
    pa.ir_title_cave = lambda va, pids, X, fx_pids=(): pa.ir_title_knob_cave(va, X, pa.IR_TITLE_KNOB[seg6], fx_pids, KNOB)
    try:
        return pa.ir_title_entry0(bytes(e0), [], [NAM])[0]
    finally:
        pa.ir_title_cave = plain


@functools.lru_cache(maxsize=None)
def nam_entry3():
    """The stock Entry 3 with a second Minotaur under the NAM model's name, as add-fx-model leaves it."""
    e3 = stock_entry(3)
    src = pa.find_model(pa.parse_entry3_full(e3), 'HD2_DistMinotaurMono')
    return pa.add_model_entry3(e3, src, nt.MODEL, 'NAM A2 Lite', src['blob_index'], [])[0]


def redraw(m4emu, e0, preset, knob, style=AMP):
    """Runs the end of the knob drawing; -> (styles loaded, blocks titled, preset IDs looked up)."""
    read = reader(e0)
    _, _, slen, dst, _ = pa._parse_e0_segments(e0)[6]
    u = nt.UNITS[pm.STOMP_MENU.base]
    m = m4emu.M4(read(dst, slen), dst)
    asked, loaded, titled = [], [], []
    m.stub(u['CTX'], lambda m: m.reg('r0', 0x1234))

    def style_of(m):
        asked.append((m.reg('r0'), m.reg('r1')))
        m.write(m.reg('r2'), bytes([style]))
        m.reg('r0', 0)
    m.stub(u['STYLE_OF'], style_of)
    m.stub(STYLE, lambda m: loaded.append((m.reg('r0') & 0xff, m.reg('r1'))))
    m.stub(TITLE, lambda m: titled.append((m.reg('r0'), m.reg('r1'))))
    m.write(BLOCK, b'\1' + preset.to_bytes(4, 'little') + bytes(7) + bytes([4, 0]))
    m.load(ENTER, enter(u['SITE_B']))
    m.call(ENTER, BLOCK, knob)
    assert all(at == sp for (_, at), (_, sp) in zip(loaded, titled))
    return [s for s, _ in loaded], [b for b, _ in titled], asked


@functools.lru_cache(maxsize=None)
def built(nam=True):
    return entries()[0] if nam else pm.menu_entries(stock_entry, None, {})[0][0]


def test_without_the_fix_the_redraw_takes_the_ir_style(m4emu):
    assert redraw(m4emu, with_nam(), NAM, KNOB) == ([IR], [BLOCK], [])


@pytest.mark.parametrize('style', [AMP, 4, 25])
def test_the_redraw_takes_the_style_of_the_blocks_preset_id(m4emu, style):
    assert redraw(m4emu, built(), NAM, KNOB, style) == ([style], [BLOCK], [(0x1234, NAM)])


@pytest.mark.parametrize('preset, knob', [(NAM, 0), (NAM, 5), (12, KNOB)])
def test_other_knobs_and_blocks_draw_no_title(m4emu, preset, knob):
    assert redraw(m4emu, built(), preset, knob) == ([], [], [])


def category(e3):
    return {m['name']: m['meta'].get('category') for m in pa.parse_entry3_full(e3)['models']}


@functools.lru_cache(maxsize=None)
def entries():
    return pm.menu_entries(lambda n: {0: with_nam, 3: nam_entry3}.get(n, lambda: stock_entry(n))(), None, {})[0]


def test_the_nam_model_is_an_amp_and_no_other_model_changes():
    before, after = category(nam_entry3()), category(entries()[3])
    assert (before[nt.MODEL], after[nt.MODEL]) == ('distortion', 'amp')
    assert {n for n in before if before[n] != after[n]} == {nt.MODEL}
    assert sum(a != b for a, b in zip(nam_entry3(), entries()[3])) <= 4 and len(nam_entry3()) == len(entries()[3])


def test_an_image_without_nam_keeps_entry_3():
    assert 3 not in pm.menu_entries(stock_entry, None, {})[0]


@pytest.mark.parametrize('name, style', [('amp', AMP), ('distortion', 4)])
def test_the_stock_lookup_gives_the_category_its_style(m4emu, name, style):
    """0x28dff824 (Entry 3, a model's name, &style), its search of the model's record given the category's string index."""
    names = pa.parse_entry3_full(stock_entry(3))['strings']
    _, _, slen, dst, _ = pa._parse_e0_segments(stock_e0())[6]
    m = m4emu.M4(reader(stock_e0())(dst, slen), dst)

    def record(m):
        m.write(m.reg('r3') + 4, names.index(name).to_bytes(4, 'little'))
        m.reg('r0', 1)
    m.stub(0x28df35c4, record)
    m.write(BLOCK, bytes(32))
    m.call(0x28dff824, BLOCK, 0, BLOCK + 32)
    assert m.read(BLOCK + 32, 1)[0] == style


def test_the_ir_blocks_own_redraw_is_untouched(m4emu):
    u = nt.UNITS[pm.STOMP_MENU.base]
    assert reader(built())(u['B_REDRAW'], 22) == reader(stock_e0())(u['B_REDRAW'], 22)


def test_an_image_without_nam_is_left_alone():
    u = nt.UNITS[pm.STOMP_MENU.base]
    assert reader(built(nam=False))(u['SITE_B'], 4) == nt.SITE_B_STOCK


def test_the_addresses_are_ir_titles():
    for base, u in nt.UNITS.items():
        k = pa.IR_TITLE_KNOB[base]
        assert (u['SITE_B'], u['B_REDRAW'], u['CTX']) == (pa.IR_TITLE[base].SITE_B, k['B_REDRAW'], k['CTX_FN'])


def test_the_xl_style_lookup_is_the_stomps():
    """The HX Stomp XL's STYLE_OF is the same code but for its calls' targets."""
    path = os.environ.get('HX_STOMP_XL_HXF')
    if not path:
        pytest.skip('HX_STOMP_XL_HXF is not set')
    xl = pa.get_entry_swapped(pa.load_l6ia_from_any(path)[0], 0)

    def code(e0, at):
        hws, out = [int.from_bytes(reader(e0)(at + i, 2), 'little') for i in range(0, 90, 2)], []
        i = 0
        while i < len(hws):
            if hws[i] & 0xf800 == 0xf000 and i + 1 < len(hws) and hws[i + 1] & 0xd000 == 0xd000:
                out.append('bl')
                i += 2
            else:
                out.append(hws[i])
                i += 1
        return out
    stomp, x = nt.UNITS[pm.STOMP_MENU.base], nt.UNITS[pm.XL_MENU.base]
    assert code(xl, x['STYLE_OF']) == code(stock_e0(), stomp['STYLE_OF'])
    assert reader(xl)(x['B_REDRAW'], 4) == nt.REDRAW_STOCK
