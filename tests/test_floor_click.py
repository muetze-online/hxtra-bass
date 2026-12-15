"""The Metronome on the Helix Floor (tools/patch_floor_click.py, floor_overlay feature click): the model as the HX Stomp's
but for its preset ID, Entry 0's tables in the Entry 2 copy and read back by the Floor firmware's own table code
(unicorn), the browser folder, the kernel at its Floor address clicking in time (ssim), the registry row, the budget.
Needs HELIX_FLOOR_HXF (the stock Floor file); the firmware reads need unicorn."""
import os
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import block3  # noqa: E402
import floor_budget as bud  # noqa: E402
import floor_overlay as fo  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import l6ia  # noqa: E402
import patch_click  # noqa: E402
import patch_floor_click as fc  # noqa: E402
import patch_floor_diblend as fd  # noqa: E402
import test_click as tc  # noqa: E402
import test_firmware_tables as ft  # noqa: E402
from patch_autogain import registry_row  # noqa: E402

pytestmark = pytest.mark.firmware
DB = kp.FLOOR_DB
FEATURES_ALL = ['click', 'dist_mix', 'auto_gain', 'di_blend', 'screen_mirror']


def entries(data):
    return [data[e['payload_off']:e['payload_off'] + e['payload_len']] for e in l6ia.parse(data)]


@pytest.fixture(scope='module')
def images():
    """(stock, click alone, every feature)"""
    path = os.environ.get('HELIX_FLOOR_HXF')
    if not path or not os.path.exists(path):
        pytest.skip('HELIX_FLOOR_HXF is not set')
    stock, _ = kp.load_l6ia_from_any(path)
    return stock, fo.overlay(stock, ['click']), fo.overlay(stock, FEATURES_ALL)


def model(data):
    info = kp.parse_entry3_full(kp.get_entry_swapped(data, DB.META))
    return info, kp.find_model(info, patch_click.NAME)


# ------------------------------------------------------------------ the image
def test_only_its_entries_change(images):
    a, b = entries(images[0]), entries(images[1])
    assert len(a) == len(b) and [k for k, (x, y) in enumerate(zip(a, b)) if x != y] == [0, 2, DB.META, DB.DB]


def test_the_model_is_the_stomps(images):
    """Name, meta, knobs and their records as test_click checks them on the Stomp."""
    _, m = model(images[1])
    assert (m['name'], m['displayName'], m['model_id']) == (patch_click.NAME, 'Metronome', DB.N_STOCK)
    assert m['meta'] == {'subcategory': 'mono', 'displayName': 'Metronome', 'displayParamCount': '4'}
    assert [(q['name'], q['slot'], q['type']) for q in m['params']] == [
        ('Time', 1, 3), ('Level', 2, 3), ('Accent', 3, 2), ('Thru', 4, 1), ('SyncSelect1', 10, 2), ('TempoSync1', 11, 1)]
    p = {q['name']: q for q in m['params']}
    assert (p['Time']['meta']['sync'], p['Time']['meta']['coupledIndex'], p['Time']['meta']['toggleSelectIndex']) == \
        ('1', '10', '11')
    assert p['Time']['default'] == 0.5 and (p['Level']['min'], p['Level']['max'], p['Level']['default']) == (-60.0, 6.0, -14.0)


def test_stock_models_keep_their_meta(images):
    """Every stock model reads back as before, with click alone and with every feature but those the others change."""
    view = lambda d: {m['name']: (m['words'][2], repr(m['params']), m['meta'])  # noqa: E731
                      for m in kp.parse_entry3_full(kp.get_entry_swapped(d, DB.META))['models']}
    s, c = view(images[0]), view(images[1])
    assert list(c) == list(s) + [patch_click.NAME] and all(c[n] == s[n] for n in s)
    a = view(images[2])
    assert list(a) == list(s) + [patch_click.NAME] and a[patch_click.NAME] == c[patch_click.NAME]
    assert fd.MODEL in [n for n in s if a[n] != s[n]]


def blob_words(data, index):
    e4 = kp.get_entry_swapped(data, DB.DB)
    w4 = struct.unpack('<%dI' % (len(e4) // 4), e4)
    d = w4[3]
    ln, off = w4[d + 2 * index], w4[d + 2 * index + 1]
    return list(w4[off:off + ln])


def test_blob_as_on_the_stomp(images):
    """The parameter map: the sync chain of the Floor's Simple Delay, each knob to its pid; member 1 is primitive 0x0128
    with the Stomp's instance sizes."""
    stock, built = images[:2]
    info3 = kp.parse_entry3_full(kp.get_entry_swapped(stock, DB.META))
    _, *delay = tc.pmap(blob_words(stock, kp.find_model(info3, patch_click.SYNC_SRC)['blob_index']))
    _, m = model(built)
    b = blob_words(built, m['blob_index'])
    pm, nodes, edges, slots = tc.pmap(b)
    tc.check_counts(pm, nodes, edges)
    assert tc.sync_chain(nodes, edges, slots) == tc.sync_chain(*delay)
    writer = {nodes[k][3][1]: k for k in nodes if nodes[k][0] == 1}
    assert set(writer) == {5, 6, 7, 8}
    e4 = kp.get_entry_swapped(built, DB.DB)
    w4 = struct.unpack('<%dI' % (len(e4) // 4), e4)
    b0 = kp.entry4_blob.blob(w4, 0)
    comp = kp.entry4_blob.top_type(b)
    hdr = b0[b0[0x10] + 7 * (comp - 0x600000):][:7]
    r = hdr[3] + 20
    assert (b0[r + 6], b0[r + 13], b0[r + 14], b0[r + 15]) == (patch_click.PRIM[0], 0x91, 0x0d, 0)
    assert kp.sharc_blob0_check(list(b0), DB.BLOB0_MAX) is None


# ------------------------------------------------------------------ Entry 0
def test_tables_lie_in_the_entry2_copy(images):
    """Table 1, Table 2 and the new browser list from 0x28001000, inside the unused Entry 2 copy; the copy's first 4 KB
    and everything after the tables as stock."""
    stock, built = (kp.get_entry_swapped(d, 0) for d in images[:2])
    segs = kp._parse_e0_segments(bytearray(built))
    A = kp.e0_device(segs)
    assert A is kp.FLOOR_E0
    u32 = lambda e, va: struct.unpack_from('<I', e, kp._e0_vaddr_to_foff(segs, va))[0]  # noqa: E731
    t1, t2 = u32(built, A.TAB1_BASE_PTRS[0]), u32(built, A.TAB2_BASE_PTR)
    start, lo, hi, _ = A.TABLE_HOME
    assert t1 == start and t1 + 12 * 824 == t2 == u32(built, A.TAB1_END_PTR)
    lists = [u32(built, A.BLIST_PTR_TAB + 4 * i) for i in range(kp.E0_BLIST_SLOTS)]
    new = [p for p in lists if lo <= p < hi]
    assert len(new) == 1 and new[0] == t2 + 44 * 824
    fo_lo = kp._e0_vaddr_to_foff(segs, lo, hi - lo)
    end = kp._e0_vaddr_to_foff(segs, new[0] + 48)
    assert built[fo_lo:fo_lo + start - lo] == stock[fo_lo:fo_lo + start - lo]
    assert built[end:fo_lo + hi - lo] == stock[end:fo_lo + hi - lo]


def test_firmware_reads_the_tables(images):
    """The Floor's own init, cost lookup and Table 2 reader: every stock row as on the stock image, the Metronome found
    with preset ID 381 and DSP cost 50, its Table 2 row with four knobs shown of six (the reader's record has the
    Floor's own layout: words 2 and 4)."""
    pytest.importorskip('unicorn')
    stock, built = (kp.get_entry_swapped(d, 0) for d in images[:2])
    cs, ts = ft.emulate(stock, ft.FLOOR)
    cb, tb = ft.emulate(built, ft.FLOOR)
    rows = ft.table1(built, ft.FLOOR)
    _, m = model(images[1])
    ni = m['words'][2]
    assert {r[0] for r in rows} == set(cs) | {ni} and all(cb[k] == cs[k] and tb[k] == ts[k] for k in cs)
    assert [r[1:] for r in rows if r[0] == ni] == [(fc.PRESET_ID, 0, patch_click.DSP_COST)]
    assert cb[ni] == (0, patch_click.DSP_COST)
    w = struct.unpack('<16I', tb[ni])                   # the reader's record: name index, ..., shown 2, all 4
    assert (w[0], w[2], w[4]) == (ni, 4, 6) and not any(w[5:])
    segs = kp._parse_e0_segments(bytearray(built))       # the row itself: shown, saved, all, no follow, no meter
    rd = lambda va, n: built[kp._e0_vaddr_to_foff(segs, va, n):][:n]  # noqa: E731
    t2, (_, n2) = struct.unpack('<I', rd(kp.FLOOR_E0.TAB2_BASE_PTR, 4))[0], kp._decode_thumb_movw(rd(kp.FLOOR_E0.TAB2_CNT_INSN, 4))
    assert struct.unpack('<I', rd(t2 + 44 * (n2 - 1), 4))[0] == ni
    assert struct.unpack('<5I', rd(t2 + 44 * (n2 - 1) + 24, 20)) == (4, 6, 6, 0, 0)


def test_the_browser_lists_it_under_looper(images):
    stock, built = images[:2]
    before, after = tc.browser(stock), tc.browser(built)
    _, m = model(built)
    assert after[18] == before[18] + [('Metronome', [(1, m['words'][2], 'Metronome')])]
    assert {c: f for c, f in after.items() if c != 18} == {c: f for c, f in before.items() if c != 18}


# ------------------------------------------------------------------ Entry 2
def test_kernel_and_row(images):
    """The kernel's instructions as assembled at fc.place(), under DI Blend's data; 0x0128's row booted with 0x822's
    control functions and sizes and the kernel's entry; the Blob 0 buffer enlarged."""
    stock, built = images[:2]
    e2s, e2b = (entries(d)[2] for d in (stock, built))
    pm, top = fc.place()
    assert pm % 2 == 0 and block3.nw(top) <= fd.place()[0] and block3.nw(pm) >= fd.BLOCK3[0]
    secs, syms = tc.assemble(pm)
    blocks = [(t, a, w) for t, a, w in tc.ldr_blocks(built) if t == 5 and a == pm]
    assert len(blocks) == 1
    want = kp.pack_init_l48(pm, secs[0].words)
    assert list(blocks[0][2]) == list(want[3:])
    at, row = registry_row(e2b, 0x0128)
    assert (at, registry_row(e2s, 0x0128)[1]) == (0x200088, fc.PRIM_ROW)
    assert row == [0x0128, 0x61343a, 0, 0x61349e, 0x613387, syms.get('CUSTOM_AMP_ENTRY', pm), 0x91, 0x0d]
    assert registry_row(e2s, 0x822)[1] == fc.TEMPLATE_ROW
    w = struct.unpack('<%dI' % (len(e2b) // 4), e2b)
    assert all(w[i] == v[1] for i, v in fc.patch_dist.FLOOR_E2.items())


def test_kernel_clicks_at_its_floor_address(monkeypatch):
    """test_click's harness with the kernel assembled where the Floor build puts it: a beat every Time seconds."""
    monkeypatch.setattr(tc, 'BASE', fc.place()[0])
    for time in (0.1, 0.125):
        out = tc.Click(time=time).run(int(4.5 * time * tc.FS))
        assert tc.onsets(out) == [round(k * time * tc.FS) for k in range(5)]


def test_the_click_and_di_blend_share_block_3(images):
    """With every feature: both kernels' blocks are there and do not overlap."""
    blocks = [(a, len(w)) for t, a, w in tc.ldr_blocks(images[2]) if t == 5 and 0xe0000 <= a < 0xe8000]
    pm, top = fc.place()
    assert any(a == pm for a, _ in blocks) and any(a == fd.place()[1] for a, _ in blocks)
    assert block3.nw(top) <= fd.place()[0]


# ------------------------------------------------------------------ budget
def test_needs(images):
    """floor_budget's numbers for click cover the built images'."""
    need = bud.NEEDS['click']
    assert need['block3'] == fc.cost() == 213
    grown = [len(b) - len(a) for a, b in zip(entries(images[0]), entries(images[1]))]
    assert grown[2] == need['entry2'] and grown[DB.META] <= need['meta'] and grown[DB.DB] <= need['db'], grown
    room = bud.free(images[0], fo.BASES['stock'])
    assert not bud.check(room, FEATURES_ALL)


def test_refused_on_unbound():
    base = os.environ.get('HXTRA_FLOOR_BASE')
    if not base or not os.path.exists(base):
        pytest.skip('HXTRA_FLOOR_BASE not set')
    argv, sys.argv = sys.argv, ['floor_overlay.py', base, '-o', '/dev/null', '--features', 'click']
    try:
        with pytest.raises(SystemExit) as e:
            fo.main()
    finally:
        sys.argv = argv
    assert 'block3' in str(e.value).lower(), e.value
