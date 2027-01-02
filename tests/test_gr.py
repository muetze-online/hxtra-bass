"""The gain-reduction meter: the compressor knobs (tools/patch_comp.py), the M4 meter (src/m4/gr.s) in unicorn, which reads the
compressors' own GainEvent* events and their knobs through the UI's getter, and its feature (tools/features/gr.py)."""
import math
import os
import re
import struct
from pathlib import Path

import pytest

import features
from features import dsp_meter
from firmware import reader
import patch_amp as pa
import patch_click
import patch_comp as pc
import patch_menu as pm
import setting_ids

ROOT = Path(__file__).resolve().parent.parent


def f2u(x):
    return struct.unpack('<I', struct.pack('<f', x))[0]


def u2f(u):
    return struct.unpack('<f', struct.pack('<I', u))[0]


# ---- the compressor knobs, on the stock firmware

def stock_l6ia():
    stock = os.environ.get('HX_STOMP_HXF')
    if not stock:
        pytest.skip('HX_STOMP_HXF is not set')
    return pa.load_l6ia_from_any(stock)[0]


def test_gr_knob_names_and_values_fit_the_screen():
    # stock short names run to 8 characters ("Hi Shelf"); the 9-character "Meter Thk" did not display
    for _, _, short, labels, _ in pc.GR_KNOBS:
        assert len(short) <= 8 and all(len(v) <= 8 for v in labels)
    assert pc.GR_KNOBS[2][2:4] == ('Mtr Size', ('Off', 'S', 'M', 'L', 'XL'))


@pytest.fixture(scope='module')
def comp_patched():
    data = stock_l6ia()
    return data, pc.patch_comp(data, log=lambda *_: None)


@pytest.mark.firmware
@pytest.mark.parametrize('model', pc.COMP_MODELS)
def test_comp_models_get_the_three_knobs(comp_patched, model):
    data, new = comp_patched
    old_m = pa.find_model(pa.parse_entry3_full(pa.get_entry_swapped(data, 3)), model)
    m = pa.find_model(pa.parse_entry3_full(pa.get_entry_swapped(new, 3)), model)
    n = len(old_m['params'])
    assert [p['slot'] for p in m['params']] == list(range(1, n + 4))
    assert [p['name'] for p in m['params'][n:]] == [k[0] for k in pc.GR_KNOBS]
    # integer lists: their raw words, which the parser reads as floats
    assert [tuple(f2u(p[k]) for k in ('min', 'max', 'default')) for p in m['params'][n:]] == [(0, len(k[3]) - 1, k[4]) for k in pc.GR_KNOBS]
    assert [p['name'] for p in m['params'][:n]] == [p['name'] for p in old_m['params']]
    size = m['params'][n + 2]['meta']
    assert (size['displayNameShort'], size['0'], size['4'], size.get('5')) == ('Mtr Size', 'Off', 'XL', None)

    e4, old4 = pa.get_entry_swapped(new, 4), pa.get_entry_swapped(data, 4)
    pmap = lambda e, k: (lambda b: b[b[6]:b[6] + b[7]])(pa.entry4_blob.blob(struct.unpack(f'<{len(e) // 4}I', e), k))
    pmw, old = pmap(e4, m['blob_index']), pmap(old4, old_m['blob_index'])
    nodes = lambda w: [w[w[0] + 10 * k:w[0] + 10 * k + 10] for k in range(w[18])]
    assert nodes(pmw)[:old[18]] == nodes(old), 'the stock nodes stay as they were'
    assert [nd[3] for nd in nodes(pmw)[old[18]:]] == [pc.INT_INPUT_OP] * 3, 'one int input per knob, and nothing in the DSP reads it'
    assert not pa.pmap_slots_without_param(e4, m['blob_index'], m['params'])


DEFAULT_E3 = 0xf0d00            # the default build's Entry 3: amps load [verified on unit]; 0xf3888 drops every amp and preamp


@pytest.fixture(scope='module')
def added_then_comp():
    """(Entry 3 after add-model, after patch_comp too): add-model has moved the string section and model table to the tail."""
    added, _ = patch_click.add_click(stock_l6ia(), log=lambda *_: None)
    return pa.get_entry_swapped(added, 3), pa.get_entry_swapped(pc.patch_comp(added, log=lambda *_: None), 3)


@pytest.mark.firmware
def test_comp_patch_puts_the_strings_back_in_the_stock_tables_place(added_then_comp):
    before, after = added_then_comp
    h0, h1 = struct.unpack_from('<10I', before, 0), struct.unpack_from('<10I', after, 0)
    assert h0[3] > pc.STOCK_E3_END and h1[3] == pc.STR_HOME and h1[6] == h0[3]
    assert len(after) < len(before) - 0x10000


@pytest.fixture(scope='module')
def gated_then_comp():
    """(Entry 3 after patch_gate, after patch_comp too), with no add-model first: a NAM-off build with no Metronome."""
    import patch_gate
    gated = patch_gate.patch_gate(stock_l6ia(), log=lambda *_: None)
    return pa.get_entry_swapped(gated, 3), pa.get_entry_swapped(pc.patch_comp(gated, log=lambda *_: None), 3)


@pytest.mark.firmware
def test_comp_patch_grows_a_tail_string_section_in_place(gated_then_comp):
    # The v1.2.0 release's HX_NAM_SLOTS=0 HX_GR HX_FX_GATE build failed here: the section was at the tail, the model table home
    before, after = gated_then_comp
    h0, h1 = struct.unpack_from('<10I', before, 0), struct.unpack_from('<10I', after, 0)
    assert h0[3] > pc.STOCK_E3_END and h0[6] < h0[3] and (h1[3], h1[6]) == (h0[3], h0[6]) and h1[5] > h0[5]
    assert len(after) < DEFAULT_E3
    comps = set(pc.COMP_MODELS)
    view = lambda e3: [pc.models_view({'models': [m]}) for m in pa.parse_entry3_full(e3)['models'] if m['name'] not in comps]
    assert view(before) == view(after)
    assert pc.slot_lists(before) == pc.slot_lists(after)


@pytest.mark.firmware
def test_comp_patch_keeps_every_other_model_and_slot_list(added_then_comp):
    before, after = added_then_comp
    comps = set(pc.COMP_MODELS)
    view = lambda e3: [pc.models_view({'models': [m]}) for m in pa.parse_entry3_full(e3)['models'] if m['name'] not in comps]
    assert view(before) == view(after)
    assert pc.slot_lists(before) == pc.slot_lists(after)


@pytest.mark.firmware
def test_comp_patch_refuses_a_second_run(comp_patched):
    _, new = comp_patched
    with pytest.raises(AssertionError, match='has the knobs already'):
        pc.patch_comp(new, log=lambda *_: None)


# ---- the whole GR build, pinned as tests/test_firmware.py pins the default one

GR_BUILT_MD5 = {
    'HX_GR': 'a05c6b77a823cf3e64392b7e152ecd85',
    'HX_GR HX_CLICK': '3989ba90bd9477ac614e190ccb6fa432',    # patch_click.py adds a model, which would drop knobs written before it
}


@pytest.mark.firmware
@pytest.mark.parametrize('flags', GR_BUILT_MD5)
def test_gr_build(tmp_path, flags):
    import hashlib
    import subprocess
    import sys
    stock = os.environ.get('HX_STOMP_HXF')
    if not stock:
        pytest.skip('HX_STOMP_HXF is not set')
    out = tmp_path / 'gr.hxf'
    env = {k: v for k, v in os.environ.items() if k not in ('HX_GR', 'HX_CLICK')} | {f: '1' for f in flags.split()}
    r = subprocess.run([sys.executable, str(ROOT / 'build.py'), stock, '-o', str(out), '--no-check', '--work', str(tmp_path / 'work')],
                       capture_output=True, text=True, cwd=ROOT, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    shown = 'gr, blocks_off, capture_order, edit_keep, fs_xl_ids, hang_guard, metronome, nam_title, save_fix, splash; Entry 3; Entry 7; Entry 8' if 'HX_CLICK' in flags else 'gr, capture_order, edit_keep, fs_xl_ids, hang_guard, nam_title, save_fix, splash; Entry 3; Entry 7; Entry 8'    # GR Meter's strip icons; the boot picture
    assert 'ALL OK' in r.stdout and f'Entry 0: features {shown}\n' in r.stdout
    assert r.stdout.count(': Mtr Position, Mtr Direction, Mtr Size on slots') == len(pc.COMP_MODELS)
    assert hashlib.md5(out.read_bytes()).hexdigest() == GR_BUILT_MD5[flags]
    assert len(pa.get_entry_swapped(pa.load_l6ia_from_any(str(out))[0], 3)) <= DEFAULT_E3


def build_steps(tmp_path, monkeypatch, unit, env):
    """The commands build.py's main() runs for `unit` with `env`, each step stubbed out."""
    import hashlib
    import importlib.util
    import sys
    spec = importlib.util.spec_from_file_location('customos_build', ROOT / 'build.py')
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    stock = tmp_path / 'stock.hxf'
    stock.write_bytes(b'not firmware')
    monkeypatch.setattr(build, 'STOCK_MD5', {hashlib.md5(stock.read_bytes()).hexdigest(): unit})
    for k in ('HX_GR', 'HX_CLICK'):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(build.os, 'replace', lambda *a: None)
    monkeypatch.setattr(build.os, 'remove', lambda *a: None)
    monkeypatch.setattr(sys, 'argv', ['build.py', str(stock), '-o', str(tmp_path / 'out.hxf'), '--no-check',
                                      '--work', str(tmp_path / 'work')])
    ran = []
    monkeypatch.setattr(build, 'run', lambda *a: ran.append(a[1:]) or 'ALL OK')
    build.main()
    return ran


@pytest.mark.parametrize('env', [{}, {'HX_CLICK': '1'}])
def test_gr_leaves_nam_three_slots_and_patches_last(tmp_path, monkeypatch, env):
    """The meter has no DSP code: NAM keeps its three slots, and patch_comp still runs after every step that adds models."""
    ran = build_steps(tmp_path, monkeypatch, 'HX_Stomp', {'HX_GR': '1'} | env)
    assert '--slots' not in next(a for a in ran if a[0] == 'tools/sharc/nam_multi.py')
    patch = next(a for a in ran if a[:2] == ('tools/patch_amp.py', 'patch'))
    assert '--wrap-prim' not in patch and patch[patch.index('--asm') + 1].endswith('nam_lite.asm')
    assert [a[0] for a in ran][-6:] == ['tools/patch_comp.py', 'tools/e4_compact.py', 'tools/l6ia_verify.py',
                                        'tools/partition_guard.py', 'tools/value_guard.py', 'tools/hxf.py']


# ---- the feature: its hooks on the stock firmware

@pytest.mark.firmware
def test_gr_feature_chains_its_five_hooks():
    import features.gr as gr
    e0 = pa.get_entry_swapped(stock_l6ia(), 0)
    mods = features.load()
    others = lambda n: pa.get_entry_swapped(stock_l6ia(), n)     # the boot picture reads Entry 8
    plain, _ = pm.menu_entry0(e0, [m for m in mods if features.name(m) != 'gr'], {}, others=others)     # GR is in every build
    new, on = pm.menu_entry0(e0, mods, {'HX_GR': '1'}, others=others)
    assert 'gr' in [features.name(m) for m in on]
    segs, psegs = pa._parse_e0_segments(new), pa._parse_e0_segments(plain)

    def u32(e, s, va):
        o = pa._e0_vaddr_to_foff(s, va, 4)
        return struct.unpack('<I', e[o:o + 4])[0]

    for lit, stock in ((gr.RX_CB_LIT, gr.RX_CB), (gr.HOME_PAINT_LIT, gr.HOME_PAINT), (gr.EDIT_PAINT_LIT, gr.EDIT_PAINT),
                       (gr.VIEW_PAINT_LIT, gr.VIEW_PAINT)):
        assert u32(plain, psegs, lit) == stock
        stub = u32(new, segs, lit)
        assert stub != stock and stub & 1
    o = pa._e0_vaddr_to_foff(segs, gr.HOME_CTOR_CALL, 4)
    assert new[o:o + 4] != pm.bl(gr.HOME_CTOR_CALL, gr.HOME_CTOR)


@pytest.mark.firmware
def test_xl_gr_build_chains_receive_play_and_edit_painters():
    import features.gr as gr
    path = os.environ.get('HX_STOMP_XL_HXF')
    if not path:
        pytest.skip('HX_STOMP_XL_HXF is not set')
    archive = pa.load_l6ia_from_any(path)[0]
    load = lambda n: pa.get_entry_swapped(archive, n)
    entries, enabled = pm.menu_entries(load, features.load(), {'HX_GR': '1'}, setting_ids.by_name(), layout=pm.XL_MENU)
    assert 'gr' in [features.name(feature) for feature in enabled]
    patched, stock = reader(entries[0]), reader(load(0))
    for site in (gr.XL.rx_cb_lit, gr.XL.play_paint_lit, gr.XL.edit_paint_lit, gr.PEDAL_PAINT_LIT):
        assert patched(site, 4) != stock(site, 4), hex(site)
    assert struct.unpack('<I', stock(gr.PEDAL_PAINT_LIT, 4))[0] == gr.PEDAL_PAINT, 'Pedal Edit, the view MODE held opens'
    for site, original in [*((s, gr.WIDGET_LOCK) for s in gr.PEDAL_LOCKS), *((s, gr.VIEW_SYNC) for s in gr.PEDAL_SYNCS)]:
        assert stock(site, 4) == pm.bl(site, original) and patched(site, 4) != stock(site, 4), hex(site)


@pytest.mark.firmware
def test_comp_names_are_the_models_in_the_model_table():
    """The names the Edit view looks for are the stock Entry 3's, and each is a model the cost table prices by it."""
    import features.gr as gr
    names = gr.comp_names(pa.get_entry_swapped(stock_l6ia(), 3))
    assert tuple(names) == COMP_NAMES
    e0 = pa.get_entry_swapped(stock_l6ia(), 0)
    segs = pa._parse_e0_segments(e0)
    base = struct.unpack_from('<I', e0, pa._e0_vaddr_to_foff(segs, 0x28e01c08, 4))[0]     # the Static Model Table
    o = pa._e0_vaddr_to_foff(segs, base, 12 * 823)
    keys = {struct.unpack_from('<I', e0, o + 12 * i)[0] for i in range(823)}
    assert set(names) <= keys


# ---- the M4 meter, in unicorn

MODULE, FRAME_VA = 0x28e60000, 0x28e80000                # where the module and a frame sit in the emulator's SDRAM
NUMBOX = 0x28e88000                                     # where numbox.s sits
COMP_NAMES = (671, 2699, 656, 2700, 1317, 2985, 1981, 3085, 1508, 3010, 669, 2701, 969, 2790)     # gr.comp_names() of the stock Entry 3
SET_COLOR, SET_POS, SET_SIZE, GET_VALUE, REDRAW = 0x28e24b98, 0x28e24af0, 0x28e24b28, 0x28e1f844, 0x28db8508
LOCK, UNLOCK = 0x28e24970, 0x28e24ae8
SETTERS = (SET_COLOR, SET_POS, SET_SIZE)
DIVIDER = 0x2812a594
OCT = 256 / (20 * math.log10(2))                         # 1/256 octaves per dB


EVENT_NAMES = (11, 12, 13, 14)                           # stand-ins for gr.event_names(): GainEvent, Low, Mid, High
A_NC, A_NS, A_TAB, ENT, SLOT = 0, 4, 8, 32, 0x78                       # gr.s's abo: its header, compressors, slots
EVS, XL_EVS = A_TAB + 2 * ENT, A_TAB + 3 * ENT                       # the slots after MAXC compressors: two, the XL three
NBAR, BAR = 6, 32                                                   # gr.s's btab: layout, ID, offset on Home, within its block, drawn
S_REC, S_SUB, S_VAL = 0x10, 0x50, 0x70


def inc(names=COMP_NAMES, knobs=None):
    import features.gr as gr
    return gr.inc(names, knobs, EVENT_NAMES)


def show(m, sym, db, pos=0, dir_=0, thk=4, knobs=True, block=3):
    """What a paint's sync and the event callback leave in the module at MODULE (symbols sym): one compressor, ID block, with
    these knobs (knobs=False: none), its GainEvent at -db."""
    data, abo = MODULE + sym['data'], MODULE + sym['abo']
    m.u32(data + 12, 1)
    m.u32(abo + A_NC, 1 if knobs else 0)
    m.u32(abo + A_NS, 1 if knobs else 0)
    m.write(abo + A_TAB, struct.pack('<7I', block, 0x500, 0, 0, abo + EVS, 1, 0x6B000000 | pos << 16 | dir_ << 8 | thk))
    m.u32(abo + EVS + S_VAL, f2u(-db))


def bars(e):
    """btab: each bar's (layout, ID, offset on Home, offset within its block), up to the first without a layout."""
    out = []
    for k in range(NBAR):
        rec = struct.unpack('<4I', e.m.read(MODULE + e.sym['btab'] + BAR * k, 16))
        if not rec[0]:
            break
        out.append(rec)
    return out


def stub_sync(m, xl=False, getter=None, events=lambda handle: EVENT_NAMES[:1], record=lambda handle: 0):
    """The firmware functions sync calls for the events and knobs: a block has the events events(its handle) names (by default
    a GainEvent alone), each a record whose word + 0x10 is record(its handle), subscribing does nothing, and the knob getter is
    getter(m), by default -3 (no block)."""
    import features.gr as gr
    at = {name: va[xl] for name, (va, _, _) in gr.CALLED.items()}

    def event(m):
        found = m.reg('r2') in events(m.reg('r1'))
        if found:
            m.u32(m.reg('r3') + 0x10, record(m.reg('r1')))
        m.reg('r0', 0 if found else 0xffffffff)
    m.stub(at['event'], event)
    m.stub(at['subscribe'])
    m.stub(at['unsubscribe'])
    m.stub(at['ctx'], lambda m: m.reg('r0', 0x28c00000))
    m.stub(at['knob_get'], getter or (lambda m: m.reg('r0', 0xfffffffd)))


def with_numbox(m4emu):
    """numbox.s assembled for NUMBOX -> (its code, the numbox.inc that names it to gr.s), as tools/numbox.py builds them."""
    import numbox
    code, sym = m4emu.assemble(numbox.MODULE, [], {}, inc=numbox.module_inc())
    return code, numbox.inc({k: NUMBOX + v for k, v in sym.items()})


class Meter:
    """gr.s in tests/m4emu.py, numbox.s beside it: the stock widget setters write the widget as the firmware's do."""

    def __init__(self, m4emu):
        import features.gr as gr
        box_code, box_inc = with_numbox(m4emu)
        code, self.sym = m4emu.assemble('src/m4/gr.s', [gr], setting_ids.by_name(),
                        inc={**inc(), 'gr_profile.inc': gr.profile_inc(gr.STOMP), **box_inc})
        m = self.m = m4emu.M4(code, MODULE)
        m.load(NUMBOX, box_code)
        self.values = {}                                # setting ID -> the value GET_VALUE gives, 0 for any other
        m.stub(SET_COLOR, lambda m: m.u32(m.reg('r0'), m.reg('r1')))
        m.stub(SET_POS, lambda m: m.write(m.reg('r0') + 4, struct.pack('<2I', m.reg('r1'), m.reg('r2'))))
        m.stub(SET_SIZE, lambda m: m.write(m.reg('r0') + 12, struct.pack('<2I', m.reg('r1'), m.reg('r2'))))
        m.stub(GET_VALUE, lambda m: (m.u32(m.reg('r1') + 4, self.values.get(m.reg('r0'), 0)), m.reg('r0', 0)))
        m.stub(REDRAW)
        m.stub(LOCK)
        m.stub(UNLOCK)
        self.id, self.knobs = 0, None                   # the selected block's ID; its Mtr knobs as the getter gives them, None: no block
        m.stub(SELECTED, lambda m: m.reg('r0', self.id))
        m.stub(DSP_LOCK)
        m.stub(DSP_UNLOCK)
        self.events = {}                                # a block's event handle -> its events' names; any other: a GainEvent
        self.records = {}                               # a block's event handle -> its events' record word + 0x10; any other: 0
        stub_sync(m, getter=self.getter, events=lambda handle: self.events.get(handle, EVENT_NAMES[:1]),
                  record=lambda handle: self.records.get(handle, 0))

    def getter(self, m):
        """The UI's knob getter: req + 4 the parameter's index, req + 0x10 its position (0..1); -3 for no block."""
        knobs = self.knobs.get(m.reg('r1')) if isinstance(self.knobs, dict) else self.knobs    # a dict: by block ID
        if knobs is None:
            m.reg('r0', 0xfffffffd)
            return
        k = m.u32(m.reg('r2') + 4)
        m.u32(m.reg('r2') + 0x10, f2u(knobs[k] / (1 if k == 1 else 4)))
        m.reg('r0', 0)

    @property
    def abo(self):
        return MODULE + self.sym['abo']

    def call(self, sym, *args):
        """(r0, r2) after the module's function sym."""
        r0 = self.m.call(MODULE + self.sym[sym], *args)
        return r0, self.m.reg('r2')

    def word(self, sym, k=0):
        return self.m.u32(MODULE + self.sym[sym] + 4 * k)

    def setters(self):
        """The widget setters the last frame called."""
        return [at for at, _ in self.m.log if at in SETTERS]

    def set(self, db, pos=0, dir_=0, thk=4, knobs=True):
        show(self.m, self.sym, db, pos, dir_, thk, knobs)

    def frame(self, db, pos=0, dir_=0, thk=4, knobs=True):
        """A frame with the shown compressor's reduction at db, then the paint that the frame's redraw request brings."""
        self.set(db, pos, dir_, thk, knobs)
        self.m.log.clear()
        self.call('frame', 0, FRAME_VA)
        self.call('layout')

    def colours(self, pos):
        """The colours of the ten lights, left to right, of Top (1) or Middle (0, the divider's four segments then ours)."""
        if pos == 0:
            segs = [DIVIDER + 0x1c * k for k in range(4)] + [MODULE + self.sym['widgets'] + 0x1c * (40 + k) for k in range(6)]
        else:
            segs = [MODULE + self.sym['widgets'] + 0x1c * (10 * (pos - 1) + k) for k in range(10)]
        return [self.m.u32(s) for s in segs]


def lit(m, pos=1):
    """The lights the meter shows: at Middle the Home widgets lit; at an edge, where Home draws them into the framebuffer after its
    paint (home_fb), the count the frame laid out."""
    if pos == 0:
        return sum(1 for c in m.colours(0) if c)
    layout = m.word('data', 10)
    return layout & 15 if layout >> 31 else 0


def test_xl_gr_frame_uses_the_xl_redraw_profile(m4emu):
    import features.gr as gr
    code, symbols = m4emu.assemble('src/m4/gr.s', [], {},
                                   inc={**inc(), 'gr_profile.inc': gr.profile_inc(gr.XL)},
                                   layout=pm.XL_MENU)
    m = m4emu.M4(code, MODULE)
    m.stub(gr.XL.redraw)
    data, abo = MODULE + symbols['data'], MODULE + symbols['abo']
    show(m, symbols, 6.0, thk=4)
    for _ in range(64):
        m.call(MODULE + symbols['frame'], 0, FRAME_VA)
    data = MODULE + symbols['data']
    assert m.u32(data + 20) == 1
    assert m.u32(data + 40) & 0x80000000
    redraws = m.calls(gr.XL.redraw)
    assert redraws and redraws[0][:2] == (1, 1), 'XL requests both display lists'


def test_xl_gr_pedal_edit_transitions_take_the_view_mutex_first(m4emu):
    """Pedal Edit's transitions lock the widget lock and then the view-list mutex, the paint task the other way round: with the
    meter repainting that view too, the chain stubs take the mutex first and release it after the sync."""
    import features.gr as gr
    code, symbols = m4emu.assemble('src/m4/gr.s', [], {},
                                   inc={**gr.inc(COMP_NAMES), 'gr_profile.inc': gr.profile_inc(gr.XL)},
                                   layout=pm.XL_MENU)
    m = m4emu.M4(code, MODULE)
    lock_cave, sync_cave = MODULE + 0x40000, MODULE + 0x40100
    m.load(lock_cave, pm.chain_cave(lock_cave, gr.WIDGET_LOCK, [MODULE + symbols['gr_view_lock']], []))
    m.load(sync_cave, pm.chain_cave(sync_cave, gr.VIEW_SYNC, [], [MODULE + symbols['gr_view_unlock']]))
    for fn in (gr.MUTEX_LOCK, gr.WIDGET_LOCK, gr.VIEW_SYNC, gr.MUTEX_UNLOCK):
        m.stub(fn)
    m.call(lock_cave)
    m.call(sync_cave)
    assert [(fn, regs[0]) for fn, regs in m.log] == [
        (gr.MUTEX_LOCK & ~1, gr.VIEW_MUTEX), (gr.WIDGET_LOCK, 0), (gr.VIEW_SYNC, 0), (gr.MUTEX_UNLOCK & ~1, gr.VIEW_MUTEX)]


def test_xl_gr_play_overlay_draws_lights_into_the_framebuffer(m4emu):
    import features.gr as gr
    code, symbols = m4emu.assemble('src/m4/gr.s', [], {},
                                   inc={**inc(), 'gr_profile.inc': gr.profile_inc(gr.XL)},
                                   layout=pm.XL_MENU)
    m = m4emu.M4(code, MODULE)
    for fn in (gr.XL.selected, gr.XL.dsp_lock, gr.XL.dsp_unlock):     # no DSP model yet: sync finds no compressor
        m.stub(fn)
    stub_sync(m, xl=True)
    m.write(FB, bytes(320 * 240 * 2))
    data = MODULE + symbols['data']
    layout = 0x80000000 | (1 << 8) | (20 << 24) | 3
    m.u32(data + 40, layout)
    m.call(MODULE + symbols['gr_play'], FB, 0)
    pixel = lambda x, y: struct.unpack('<H', m.read(FB + 2 * (240 * x + y), 2))[0]
    assert m.u32(data + 48) == layout
    assert pixel(0, 220) == rgb565(0x00ff00)
    assert pixel(32, 220) == rgb565(0x66ff00)
    assert pixel(96, 220) == 0
    assert m.u32(MODULE + symbols['gr_line_middle']) == 0

    middle = 0x80000000 | (20 << 24) | 3
    m.u32(data + 40, middle)
    m.call(MODULE + symbols['gr_play'], FB, 0)
    assert m.u32(MODULE + symbols['gr_line_middle']) == 1

    selected_id = [3]
    m.stub(gr.XL.selected, lambda machine: machine.reg('r0', selected_id[0]))
    m.stub(gr.XL.dsp_lock)
    m.stub(gr.XL.dsp_unlock)
    m.u32(gr.XL.dsp_ptr, DSP)
    m.u32(DSP + 0x4400, BLOCKS)
    m.u32(DSP + 0x14 + 0x54 * 2, 7)
    block_object = BLOCKS + 0x100 * 2
    m.u32(BLOCKS + 0x24 + 4 * 7, block_object)
    m.u8(block_object + 5, 1)
    m.u32(block_object + 0x54, COMP_NAMES[0])
    top = 0x80000000 | (1 << 8) | (20 << 24) | 3
    m.u32(data + 40, top)
    m.u8(gr.XL_PANEL, gr.XL_EDIT_PANEL)
    m.call(MODULE + symbols['gr_edit'], FB, 0x2812a0a0)
    assert pixel(0, 220) == rgb565(0x00ff00)

    selected_id[0] = 4
    m.u32(BLOCKS + 0x14 + 0x54 * 3, 8)
    other = BLOCKS + 0x100 * 3
    m.u32(BLOCKS + 0x24 + 4 * 8, other)
    m.u8(other + 5, 1)
    m.u32(other + 0x54, 1234)
    m.call(MODULE + symbols['gr_edit'], FB, 0x2812a0a0)
    assert pixel(0, 220) == 0


class XlMeter:
    """The XL module in unicorn over a framebuffer of one colour, with a compressor selected in the Edit view."""
    GROUND = 0x1234

    def __init__(self, m4emu, gr):
        code, self.sym = m4emu.assemble('src/m4/gr.s', [], {},
                                        inc={**gr.inc(COMP_NAMES), 'gr_profile.inc': gr.profile_inc(gr.XL)},
                                        layout=pm.XL_MENU)
        self.gr, self.m = gr, m4emu.M4(code, MODULE)
        stub_sync(self.m, xl=True)
        self.m.write(FB, struct.pack('<H', self.GROUND) * (320 * 240))
        self.selected = [3]
        self.m.stub(gr.XL.selected, lambda machine: machine.reg('r0', self.selected[0]))
        self.m.stub(gr.XL.dsp_lock)
        self.m.stub(gr.XL.dsp_unlock)
        self.m.u32(gr.XL.dsp_ptr, DSP)
        self.m.u32(DSP + 0x4400, BLOCKS)
        self.m.u32(DSP + 0x14 + 0x54 * 2, 7)
        block = BLOCKS + 0x100 * 2
        self.m.u32(BLOCKS + 0x24 + 4 * 7, block)
        self.m.u8(block + 5, 1)
        self.m.u32(block + 0x54, COMP_NAMES[0])
        self.panel(0)

    def panel(self, panel):
        self.m.u8(self.gr.XL_PANEL, panel)

    def show(self, t, pos=0):
        """Every light lit at Position pos (Middle 0), t px."""
        self.m.u32(MODULE + self.sym['data'] + 40, 0x80000000 | (pos << 8) | (t << 24) | 10)

    def paint(self, view):
        self.m.call(MODULE + self.sym['gr_' + view], FB, 0x2812a0a0)
        return self

    def rows(self, x=0):
        """The bottom-up rows of column x that are not the ground."""
        col = struct.unpack('<240H', self.m.read(FB + 2 * 240 * x, 480))
        return [y for y, c in enumerate(col) if c != self.GROUND]

    def line_middle(self):
        return self.m.u32(MODULE + self.sym['gr_line_middle'])


def bottom_up(rows):
    first, last = rows
    return list(range(239 - last, 240 - first))


@pytest.mark.parametrize('t', [5, 10, 15, 20])
def test_xl_gr_middle_sits_on_the_play_line(m4emu, t):
    """XL Play's middle line (the Breathing Line's, rows 84..85) is 36 rows above Edit's: Middle centres on it there, inside the
    13 rows (77..89) between the preset name and the tiles, at most M's 10 px; Edit keeps its place and every size."""
    import features.gr as gr
    meter = XlMeter(m4emu, gr)
    meter.show(t)
    play = meter.paint('play').rows()
    assert play == bottom_up(gr.xl_play_middle_rows(t))
    assert 77 <= gr.xl_play_middle_rows(t)[0] and gr.xl_play_middle_rows(t)[1] <= 89
    first, last = gr.xl_play_middle_rows(t)
    assert first + last in (84 + 85, 84 + 85 - 1), 'centred on the line'
    assert meter.line_middle() == 1
    meter.panel(gr.XL_EDIT_PANEL)
    lo, hi = gr.middle_rows(t)
    assert meter.paint('edit').rows() == list(range(lo, hi + 1)), 'Edit at its old place, its whole size'


def test_xl_gr_play_lift_keeps_top_bottom_left_right(m4emu):
    """Only Middle moves in Play: the edges stay where they were."""
    import features.gr as gr
    meter = XlMeter(m4emu, gr)
    meter.show(20, pos=1)
    assert meter.paint('play').rows() == list(range(220, 240))
    meter.show(20, pos=3)
    assert meter.paint('play').rows() == list(range(0, 20))


def test_xl_gr_erases_where_it_drew_across_views(m4emu):
    """Lights drawn in Play come off at Play's rows when the next paint is Edit's, and the other way round."""
    import features.gr as gr
    meter = XlMeter(m4emu, gr)
    meter.show(10)
    assert meter.paint('play').rows()
    meter.selected[0] = 4                   # Edit on a block the meter doesn't measure: nothing to draw, only the erase
    meter.panel(gr.XL_EDIT_PANEL)
    assert meter.paint('edit').rows() == []
    meter.selected[0] = 3
    assert meter.paint('edit').rows()
    meter.panel(0)
    meter.m.u32(MODULE + meter.sym['data'] + 40, 0)
    assert meter.paint('play').rows() == []


@pytest.mark.parametrize('panel', [2, 10])
def test_xl_gr_draws_nothing_under_another_panel(m4emu, panel):
    """The Menu (panel 2) or another panel over Play or Edit: their paints run on under it, and the lights stay off it; Pedal
    Edit's panel over Play is Play's."""
    import features.gr as gr
    meter = XlMeter(m4emu, gr)
    meter.show(10)
    assert meter.paint('play').rows()
    meter.panel(panel)
    assert meter.paint('play').rows() == [] and meter.line_middle() == 0
    meter.panel(gr.XL_PEDAL_PANEL)
    assert meter.paint('play').rows() == bottom_up(gr.xl_play_middle_rows(10))
    meter.panel(gr.XL_EDIT_PANEL)
    assert meter.paint('edit').rows()
    meter.panel(panel)
    assert meter.paint('edit').rows() == [] and meter.line_middle() == 0


@pytest.mark.firmware
def test_xl_gr_composes_with_bpm_dsp_and_breathing_line():
    import features.gr as gr
    path = os.environ.get('HX_STOMP_XL_HXF')
    if not path:
        pytest.skip('HX_STOMP_XL_HXF is not set')
    archive = pa.load_l6ia_from_any(path)[0]
    entries, enabled = pm.menu_entries(lambda n: pa.get_entry_swapped(archive, n), features.load(),
                                       {'HX_GR': '1', 'HX_BPM': '1', 'HX_DSP_METER': '1',
                                        'HX_BREATHING_LINE': '1', 'HX_REAL_NAMES': '1'},
                                       setting_ids.by_name(), layout=pm.XL_MENU)
    names = {features.name(feature) for feature in enabled}
    assert {'gr', 'bpm', 'dsp_meter', 'breathing_line', 'real_names'} <= names
    read, stock = reader(entries[0]), reader(pa.get_entry_swapped(archive, 0))
    for site in (gr.XL.rx_cb_lit, gr.XL.play_paint_lit, gr.XL.edit_paint_lit, gr.PEDAL_PAINT_LIT, *gr.PEDAL_LOCKS,
                 *gr.PEDAL_SYNCS):
        assert read(site, 4) != stock(site, 4), hex(site)


LIGHTS_DB = (1, 2, 3, 4, 6, 8, 10, 14, 19, 25)


def test_m4_light_table(m4emu):
    m = Meter(m4emu)
    table = struct.unpack('<10H', m.m.read(MODULE + m.sym['lights'], 20))
    assert table == tuple(round(db * OCT) for db in LIGHTS_DB)


@pytest.mark.parametrize('n', range(10))
def test_m4_light_thresholds(n, m4emu):
    """Light n + 1 comes on between 0.25 dB below its step and 0.25 dB above it, in its colour."""
    for db, lights in ((LIGHTS_DB[n] - 0.25, n), (LIGHTS_DB[n] + 0.25, n + 1)):
        m = Meter(m4emu)
        m.frame(db, pos=0)
        assert lit(m, 0) == lights, db
        assert m.colours(0)[:lights] == [m.word('colours', k) for k in range(lights)]


def test_m4_reverse_fills_from_the_other_end(m4emu):
    m = Meter(m4emu)
    m.frame(4.5, pos=0, dir_=1)
    assert [bool(c) for c in m.colours(0)] == [False] * 6 + [True] * 4


def test_m4_shows_the_events_value_as_it_comes(m4emu):
    """The block's own GainEvent is already smoothed by its detector: the meter shows each value as it is, up and down."""
    m = Meter(m4emu)
    m.frame(12)
    assert (m.word('data') >> 16) == pytest.approx(12 * OCT, abs=0.3 * OCT)
    m.frame(0)
    assert m.word('data') >> 16 == 0


def test_m4_setters_only_on_a_change(m4emu):
    m = Meter(m4emu)
    m.frame(6.5, pos=0)
    assert m.setters()
    m.frame(6.5, pos=0)
    assert m.setters() == []
    m.frame(8.5, pos=0)
    assert m.setters() == [SET_COLOR]


@pytest.mark.parametrize('pos', range(5))
def test_m4_widgets_change_only_in_the_paint_under_the_widget_lock(m4emu, pos):
    """The frame runs on the DSP stream's thread: it only records the layout, and the paint applies it inside one lock and unlock."""
    m = Meter(m4emu)
    widget_calls = (LOCK, UNLOCK) + SETTERS
    for db in (8.5, 20, 0):
        m.frame(db, pos=pos)
        seq = [at for at, _ in m.m.log if at in widget_calls]
        assert seq[0] == LOCK and seq[-1] == UNLOCK and seq.count(LOCK) == seq.count(UNLOCK) == 1
        assert [at for at, _ in m.m.log if at in (GET_VALUE, LOCK)] == [GET_VALUE] * 3 + [LOCK], 'the settings are read outside the lock'
    m.m.log.clear()
    m.set(20, pos=pos, thk=4)
    m.call('frame', 0, FRAME_VA)
    assert not [at for at, _ in m.m.log if at in widget_calls], 'the frame calls no setter and takes no lock'
    assert m.word('data', 4) == 1 or m.m.calls(REDRAW), 'a changed layout asks for a repaint'


def test_m4_repaints_wait_while_footswitch_view_holds_the_meter(m4emu):
    """Footswitch View sets data + gr.HELD after each paint under its screen (footswitch_view.py HOLDS): the frames go on, but no
    repaint is asked for; the next Home paint's layout lets it go, and the waiting repaint is asked for."""
    import features.gr as gr
    m = Meter(m4emu)

    def frames(n):
        asked = 0
        for k in range(n):
            m.m.u32(m.abo + EVS + S_VAL, f2u(-float(k % 20)))           # the GainEvent moving: bars change
            m.m.log.clear()
            m.call('frame', 0, FRAME_VA)
            asked += len(m.m.calls(REDRAW))
        return asked

    m.frame(1.0, pos=1)
    assert frames(64) > 0
    m.m.u32(MODULE + m.sym['data'] + gr.HELD, 1)
    assert frames(64) == 0
    m.call('layout')
    assert m.word('data', gr.HELD // 4) == 0
    assert frames(64) > 0


def test_an_edit_paint_lets_footswitch_views_hold_go(m4emu):
    """Footswitch View holds the meter only while its screen shows, and an Edit view's paint means it doesn't: edit clears data +
    gr.HELD, so leaving the screen straight into Edit leaves no frozen meter there. Another list A view's paint leaves it."""
    import features.gr as gr
    e = Edit(m4emu)
    held = MODULE + e.sym['data'] + gr.HELD
    for half in (EDIT_B, EDIT_A):
        e.m.u32(held, 1)
        e.paint(half)
        assert e.m.u32(held) == 0
    e.m.u32(held, 1)
    e.call('edit_params', FB, BROWSER)
    assert e.m.u32(held) == 1


def test_m4_shown_word_says_whether_the_meter_shows(m4emu):
    """The breathing line reads data + gr.SHOWN (tools/features/breathing_line.py): nonzero while the meter shows."""
    import features.gr as gr
    m = Meter(m4emu)
    m.frame(6.02, pos=1)
    assert m.word('data', gr.SHOWN // 4) == 1
    m.frame(6.02, pos=1, thk=0)
    assert m.word('data', gr.SHOWN // 4) == 0
    m.frame(6.02, pos=0)
    assert m.word('data', gr.SHOWN // 4) == 1
    m.frame(6.02, knobs=False)
    assert m.word('data', gr.SHOWN // 4) == 0


def test_m4_layout_word_says_where_the_meter_shows_and_how_thick(m4emu):
    """The EXP display reads data + gr.LAYOUT while data + gr.SHOWN is set (tools/features/exp_display.py): Position, as
    gr.POSITIONS names it, in bits 8..15 and Mtr Size in px in bits 24..30."""
    import features.gr as gr
    assert gr.POSITIONS == ('Middle', 'Top', 'Left', 'Bottom', 'Right')
    m = Meter(m4emu)
    for pos, want in ((0, 0), (1, 1), (2, 2), (3, 3), (4, 4), (6, 4)):
        for thk, px in ((1, 5), (2, 10), (3, 15), (4, 20), (7, 20)):
            m.frame(6.02, pos=pos, thk=thk)
            layout = m.word('data', gr.LAYOUT // 4)
            assert m.word('data', gr.SHOWN // 4) == 1 and layout >> 31 == 1
            assert (layout >> 8 & 0xff, layout >> 24 & 0x7f) == (want, px), (pos, thk)
    m.frame(6.02, pos=2, thk=0)
    assert m.word('data', gr.SHOWN // 4) == 0 and m.word('data', gr.LAYOUT // 4) == 0
    m.frame(6.02, pos=2, thk=4)
    m.frame(6.02, knobs=False)
    assert m.word('data', gr.SHOWN // 4) == 0 and m.word('data', gr.LAYOUT // 4) == 0


def test_m4_middle_rows_are_the_rows_the_middle_lights_fill(m4emu):
    """gr.middle_rows(t), which the EXP display keeps its value clear of: each Middle light's widget, as layout places it, at y and
    t px high, which the rectangle widgets' layer 6 (the ROM fill's anchor 6) fills over rows [y - t, y)."""
    import features.gr as gr
    m = Meter(m4emu)
    for thk, t in zip((1, 2, 3, 4), gr.SIZES):
        m.frame(6.02, pos=0, thk=thk)
        widgets = [DIVIDER + 0x1c * k for k in range(4)] + [MODULE + m.sym['widgets'] + 0x1c * (40 + k) for k in range(6)]
        for w in widgets:
            y, _, h = struct.unpack('<3I', m.m.read(w + 8, 12))
            assert (h, y - h, y - 1) == (t, *gr.middle_rows(t)), (t, hex(w))


def test_m4_off_without_knobs_or_at_thickness_0(m4emu):
    m = Meter(m4emu)
    m.frame(20, pos=1, thk=0)
    assert lit(m) == 0
    m.frame(20, pos=1, knobs=False)
    assert lit(m) == 0


@pytest.mark.parametrize('thk, px', [(1, 5), (2, 10), (3, 15), (4, 20), (7, 20)])
def test_m4_mtr_size_steps_are_5_px(m4emu, thk, px):
    # 7: a preset saved when the knob was Mtr Thk 0..20
    m = Meter(m4emu)
    m.frame(20, pos=0, thk=thk)
    assert m.m.u32(DIVIDER + 16) == px


def test_m4_handlers_through_the_chain_stubs(m4emu):
    """On their shared hooks the stock callback and paint still run, once, with the hook's arguments: every erase before the
    stock paint, every draw after it, as the stock paint does."""
    import features.gr as gr
    mt = Meter(m4emu)
    m, cave, home = mt.m, 0x28e70000, 0x28e90000
    erase, draw, lock, unlock = 0x28e24b40, 0x28e24b58, 0x28e24970, 0x28e24ae8
    for fn in (gr.RX_CB, gr.HOME_PAINT, erase, draw, lock, unlock, 0x28e24b00, 0x28dc87cc):
        m.stub(fn)
    m.load(cave, pm.chain_cave(cave, gr.RX_CB & ~1, [MODULE + mt.sym['frame']], []))
    m.write(FRAME_VA, bytes(1024))
    m.call(cave, 7, FRAME_VA, 8, 9)
    assert m.calls(gr.RX_CB) == [(7, FRAME_VA, 8, 9)]

    m.log.clear()
    paint = cave + 0x100
    m.load(paint, pm.chain_cave(paint, gr.HOME_PAINT & ~1, [MODULE + mt.sym['erase']], [MODULE + mt.sym['draw']]))
    m.call(paint, 0x1234, home, 5, 6)
    order = [at for at, _ in m.log if at in (erase, draw, gr.HOME_PAINT & ~1)]
    assert order == [erase] * 46 + [gr.HOME_PAINT & ~1] + [draw] * 46
    assert m.calls(gr.HOME_PAINT) == [(0x1234, home, 5, 6)]


# ---- the events and knobs: their floats taken apart by hand, and sync

@pytest.mark.parametrize('db', [0.0, 0.1, 1.0, 3.0, 6.0, 12.0, 30.0, 35.2, 60.0, 200.0])
def test_fdb_is_the_magnitude_in_256ths_of_an_octave(m4emu, db):
    m = Meter(m4emu)
    for sign in (1, -1):
        got, _ = m.call('fdb', f2u(sign * db))
        assert got == pytest.approx(min(db * OCT, 1500), abs=0.3 * OCT), sign * db


@pytest.mark.parametrize('n', [2, 5])
def test_fstep_rounds_a_knobs_position_to_its_step(m4emu, n):
    m = Meter(m4emu)
    for v in (0.0, 0.25, 0.5, 0.75, 1.0, 0.3, 0.6):
        got, _ = m.call('fstep', f2u(v), n - 1)
        assert got == round(v * (n - 1) + 1e-9), v


def subscribed(e):
    import features.gr as gr
    return len(e.m.calls(gr.CALLED['subscribe'][0][0])), len(e.m.calls(gr.CALLED['unsubscribe'][0][0]))


def sync(e):
    e.m.log.clear()
    e.call('sync')
    return [e.m.u32(e.abo + k) for k in (A_NC, A_NS)]


def test_sync_subscribes_to_each_compressors_events_and_only_on_a_change(m4emu):
    e = Edit(m4emu)
    e.id = 1
    e.block(0, COMP_NAMES[0])                           # Deluxe Comp, ID 1
    e.block(1, 1234, handle=8)                          # no compressor
    e.block(9, COMP_NAMES[2], handle=9)                 # LA Studio Comp, ID 12
    e.knobs = {1: (1, 0, 2), 12: (3, 1, 4)}
    assert sync(e) == [2, 2]
    assert subscribed(e) == (2, 0)
    assert [e.m.u32(e.abo + A_TAB + ENT * k) for k in range(2)] == [1, 12]
    assert [e.m.u32(e.abo + EVS + SLOT * k) for k in range(2)] == [0x500, 0x509], 'each slot keyed by its block'
    assert [e.m.u32(e.abo + A_TAB + ENT * k + 24) for k in range(2)] == [0x6B010002, 0x6B030104], 'each its knobs'
    assert sync(e) == [2, 2] and subscribed(e) == (0, 0), 'the same compressors: nothing again'
    e.block(9, COMP_NAMES[4], handle=9)                 # another model in that slot
    sync(e)
    assert subscribed(e) == (2, 2)


def frames(e, dbs):
    """The events at -dbs, slot by slot, then a frame."""
    for k, db in enumerate(dbs):
        e.m.u32(e.abo + EVS + SLOT * k + S_VAL, f2u(-db))
    e.m.log.clear()
    return e.call('frame', 0, FRAME_VA)


def test_bars_one_for_each_compressor_with_its_meter_on(m4emu):
    e = Edit(m4emu)
    e.block(0, COMP_NAMES[0])                           # ID 1
    e.block(1, COMP_NAMES[2], handle=8)                 # ID 2
    e.block(2, COMP_NAMES[4], handle=9)                 # ID 3: a third, not metered
    e.knobs = {1: (1, 0, 2), 2: (1, 0, 3), 3: (1, 0, 3)}
    sync(e)
    frames(e, (6.0, 6.0))
    got = bars(e)
    assert [(b[1], b[2], b[3]) for b in got] == [(1, 0, 0), (2, 12, 0)], 'Top: the second below the first, 10 px and 2 apart'
    assert [b[0] >> 24 & 0x7f for b in got] == [10, 15]
    assert e.word('data', 10) == got[0][0], "bar 0's layout for the Home widgets"
    assert [e.m.u32(MODULE + e.sym['btab'] + BAR * k + 28) for k in range(2)] == [0, 1], 'each its compressor, for its number'
    e.knobs = {1: (2, 0, 2), 2: (1, 0, 0), 3: (1, 0, 3)}
    sync(e)
    frames(e, (6.0, 6.0))
    assert [(b[1], b[2]) for b in bars(e)] == [(1, 0)], 'Mtr Size Off: no bar; the third compressor is not metered'


def test_bars_none_without_a_compressor_on(m4emu):
    e = Edit(m4emu)
    e.block(0, COMP_NAMES[0])
    e.knobs = {1: (1, 0, 0)}
    sync(e)
    frames(e, (6.0,))
    assert bars(e) == [] and e.word('data', 10) == 0 and e.word('data', 5) == 0 and e.word('data') == 0


def test_sync_finds_no_compressor_without_a_dsp_model(m4emu):
    m = Meter(m4emu)
    assert sync(m) == [0, 0] and subscribed(m) == (0, 0)
    assert m.word('data', 3) == 1, 'a paint has run'


def test_three_band_comp_has_a_bar_for_each_band(m4emu):
    e = Edit(m4emu)
    e.id = 1
    e.block(0, COMP_NAMES[12])                          # 3-Band Comp Mono
    e.events = {0x500: EVENT_NAMES[1:]}
    e.knobs = {1: (1, 0, 4)}
    assert sync(e) == [1, 3]
    frames(e, (3.5, 9.0, 5.0))                          # Low, Mid, High
    got = bars(e)
    assert [(b[1], b[2], b[3]) for b in got] == [(1, 0, 0), (1, 9, 9), (1, 18, 18)], 'a stack: 7 px each, 2 apart'
    assert [(b[0] >> 24 & 0x7f, b[0] & 0x80) for b in got] == [(7, 0x80)] * 3
    assert [b[0] & 15 for b in got] == [3, 6, 4], 'each its own band: 3.5, 9 and 5 dB'


# ---- the Edit view's lights, straight into the framebuffer

FB = 0x28a00000                                         # a framebuffer: 320 columns of 240 pixels, bottom-up
LIST_A, LIST_B = 0x281f35b8, 0x281f3d2c
EDIT_A, EDIT_B, BROWSER = 0x28128270, 0x281282f8, 0x281299d0
NODES, DSP, BLOCKS, SELECTED = 0x28b00000, 0x28b10000, 0x28b20000, 0x28df0280
DSP_LOCK, DSP_UNLOCK = 0x28e07844, 0x28e0785c


def rgb565(c):
    return (c >> 3 & 31) << 11 | (c >> 10 & 63) << 5 | (c >> 19 & 31)


def rects(pos, t, dir_=0):
    """Each slot's (x, bottom row, w, h), as layout places the Home widgets: 23 px at a 25 px pitch from the end the bar starts at."""
    out = []
    for j in range(10):
        x = 25 * j + (72 if dir_ else 0)
        if pos == 0:
            out.append((x, 0x76 + (t + 1) // 2 - t, 23, t))
        elif pos in (1, 3):
            out.append((x, 240 - t if pos == 1 else 0, 23, t))
        else:
            out.append((0 if pos == 2 else 320 - t, 216 - 24 * j, t, 21))
    return out


class Edit(Meter):
    """The meter with an Edit view on screen: list A shows its bottom half, list B its top half, and block record 2 (ID 3) is selected."""

    def __init__(self, m4emu):
        super().__init__(m4emu)
        m = self.m
        self.id, self.name = 3, COMP_NAMES[0]
        self.knobs = (1, 0, 4)
        self.views(EDIT_A, EDIT_B)
        m.u32(0x28449e78, DSP)
        m.u32(DSP + 0x4400, BLOCKS)
        self.pattern = bytes((x * 7 + y * 3) & 0xff for x in range(320) for y in range(480))
        m.write(FB, self.pattern)

    def views(self, a, b):
        """List A's first active node paints a, list B's b; an inactive node goes first in each."""
        for k, (head, view) in enumerate(((LIST_A, a), (LIST_B, b))):
            node, off = NODES + 0x40 * 2 * k, NODES + 0x40 * (2 * k + 1)
            self.m.write(off, struct.pack('<6I', 0, 0x1234, 0, 0x99, 0, node))
            self.m.write(node, struct.pack('<6I', 1, 0x1235, 0, view, 0, 0))
            self.m.u32(head, off)

    def block(self, record, name, handle=7):
        """A block in record (ID record + 1, or + 3 on the second row): its node handle, its model's name and, at + 0x34, its
        handle among the events' owners, 0x500 + record."""
        self.m.u32(DSP + 0x14 + 0x54 * record, handle)
        obj = 0x28b30000 + 0x100 * record
        self.m.u32(BLOCKS + 0x24 + 4 * handle, obj)
        self.m.write(obj + 5, b'\x01')
        self.m.u32(obj + 0x54, name)
        self.m.u32(obj + 0x34, 0x500 + record)

    def place(self):
        rows = {i: i - 1 for i in range(1, 9)} | {i: i - 3 for i in range(11, 19)}
        self.block(rows.get(self.id, 2), self.name)         # a compressor in record 2 for an ID that is no block

    def frame(self, db, pos=0, dir_=0, thk=4, knobs=True):
        """A paint's sync with these knobs, the block's GainEvent at -db, then a frame and the paint it brings."""
        self.knobs = (pos, dir_, thk) if knobs else None
        self.place()
        self.call('sync')
        for k in range(self.m.u32(self.abo + A_NS)):
            self.m.u32(self.abo + EVS + SLOT * k + S_VAL, f2u(-db))
        self.m.log.clear()
        self.call('frame', 0, FRAME_VA)
        self.call('layout')

    def paint(self, half=EDIT_B):
        self.place()
        self.m.log.clear()
        self.call('edit_top' if half == EDIT_B else 'edit_params', FB, half)

    def px(self, x, y):
        return struct.unpack('<H', self.m.read(FB + 2 * (240 * x + y), 2))[0]

    def stock(self, x, y):
        return struct.unpack_from('<H', self.pattern, 2 * (240 * x + y))[0]

    def screen(self):
        return self.m.read(FB, 320 * 480)


def lights(e, pos, t, n, dir_=0):
    """n Edit-view lights are lit, each in its colour over every pixel of its rectangle; the unlit ones leave the screen as it was."""
    for j, (x, y, w, h) in enumerate(rects(pos, t, dir_)):
        i = 9 - j if dir_ else j
        got = [e.px(x + dx, y + dy) for dx in range(w) for dy in range(h)]
        want = [rgb565(e.word('colours', i))] * (w * h) if i < n else [e.stock(x + dx, y + dy) for dx in range(w) for dy in range(h)]
        assert got == want, (j, x, y)


@pytest.mark.parametrize('pos', range(5))
def test_edit_lights_follow_mtr_pos(m4emu, pos):
    e = Edit(m4emu)
    e.frame(4.5, pos=pos, thk=3)
    e.paint()
    lights(e, pos, 15, 4)
    inside = {(x + dx, y + dy) for x, y, w, h in rects(pos, 15) for dx in range(w) for dy in range(h)}
    assert all(e.px(x, y) == e.stock(x, y) for x in range(0, 320, 3) for y in range(0, 240, 3) if (x, y) not in inside)


def test_edit_lights_follow_mtr_dir_and_size(m4emu):
    e = Edit(m4emu)
    e.frame(4.5, pos=2, dir_=1, thk=4)
    e.paint()
    lights(e, 2, 20, 4, dir_=1)


def test_edit_lights_go_and_leave_the_screen_as_it_was(m4emu):
    e = Edit(m4emu)
    e.frame(12, pos=1, thk=4)
    e.paint()
    assert e.screen() != e.pattern
    e.frame(12, pos=1, thk=0)          # Mtr Size Off
    e.paint()
    assert e.screen() == e.pattern


def test_edit_lights_keep_what_a_stock_paint_drew_under_them(m4emu):
    """A knob value redrawn under a lit light shows when the light dims, and the dimmed light leaves the text alone after that."""
    e = Edit(m4emu)
    e.frame(12, pos=3, thk=4)
    e.paint()
    x, y = rects(3, 20)[2][:2]
    e.m.write(FB + 2 * (240 * x + y), b'\x34\x12')                   # a stock paint draws over light 3
    e.m.write(FB + 2 * (240 * (x + 1) + y), b'\x00\x00')             # and a stock erase leaves black
    e.paint()
    lights(e, 3, 20, 7)
    e.frame(1.5, pos=3, thk=4)         # fewer lights lit
    e.paint()
    assert e.px(x, y) == 0x1234 and e.px(x + 1, y) == 0 and e.px(x + 2, y) == e.stock(x + 2, y)
    e.m.write(FB + 2 * (240 * (x + 3) + y), b'\x78\x56')             # text redrawn under the unlit light
    e.paint()
    assert e.px(x + 3, y) == 0x5678


def test_edit_lights_leave_what_a_stock_paint_drew_since(m4emu):
    """The paint that selects another block may draw under a lit light before the lights go: those pixels stay."""
    e = Edit(m4emu)
    e.frame(12, pos=1, thk=4)
    e.paint()
    x, y = rects(1, 20)[0][:2]
    e.m.write(FB + 2 * (240 * x + y), b'\xbc\x9a')
    e.id, e.name = 5, 1234
    e.paint()
    assert e.px(x, y) == 0x9abc and e.px(x + 1, y) == e.stock(x + 1, y)


def test_edit_unlit_lights_never_touch_the_screen(m4emu):
    """Text under an unlit light is never covered, though it changes while the meter shows."""
    e = Edit(m4emu)
    e.frame(12, pos=1, thk=4)
    e.paint()
    e.frame(1.5, pos=1, thk=4)        # one light lit: light 6 has saved pixels to give back
    e.paint()
    x, y, w, h = rects(1, 20)[5]
    text = struct.pack(f'<{h}H', *[0 if k % 2 else 0x4321 for k in range(h)])    # black between strokes
    e.m.write(FB + 2 * (240 * x + y), text)
    e.paint()
    assert e.m.read(FB + 2 * (240 * x + y), 2 * h) == text


def test_edit_lights_move_with_mtr_pos(m4emu):
    e = Edit(m4emu)
    e.frame(12, pos=1, thk=4)
    e.paint()
    e.frame(12, pos=4, thk=4)
    e.paint()
    lights(e, 4, 20, 7)
    for x, y, w, h in rects(1, 20):
        assert all(e.px(x + dx, y + dy) == e.stock(x + dx, y + dy) for dx in range(w) for dy in range(h) if x + dx < 300)


@pytest.mark.parametrize('block_id, record', [(1, 0), (8, 7), (11, 8), (18, 15)])
def test_edit_lights_for_a_compressor_on_either_row(m4emu, block_id, record):
    e = Edit(m4emu)
    e.id, e.name = block_id, COMP_NAMES[-1]
    e.frame(12, pos=1, thk=4)
    e.paint()
    lights(e, 1, 20, 7)
    assert e.m.calls(DSP_LOCK) and len(e.m.calls(DSP_LOCK)) == len(e.m.calls(DSP_UNLOCK))


@pytest.mark.parametrize('block_id, name', [(3, 1234), (0, COMP_NAMES[0]), (9, COMP_NAMES[0]), (10, COMP_NAMES[0]),
                                            (19, COMP_NAMES[0])])
def test_edit_no_lights_for_another_block(m4emu, block_id, name):
    # IDs 0, 9, 10 and 19 are the input, output, split and merge: no block record
    e = Edit(m4emu)
    e.id, e.name = block_id, name
    e.frame(12, pos=1, thk=4)
    e.paint()
    assert e.screen() == e.pattern


@pytest.mark.parametrize('a, b', [(EDIT_A, BROWSER), (0x2812a05c, 0x2812aae0)])
def test_edit_no_lights_unless_both_halves_are_the_edit_view(m4emu, a, b):
    e = Edit(m4emu)
    e.views(a, b)
    e.frame(12, pos=1, thk=4)
    e.paint(EDIT_A)
    assert e.screen() == e.pattern


def test_edit_params_skips_every_other_view(m4emu):
    e = Edit(m4emu)
    e.frame(12, pos=1, thk=4)
    e.m.log.clear()
    e.call('edit_params', FB, 0x2812a05c)
    assert e.screen() == e.pattern and not e.m.log
    e.paint(EDIT_A)
    lights(e, 1, 20, 7)


def test_edit_handlers_through_the_chain_stubs(m4emu):
    """The stock paints still run once with their arguments, and the lights go on after them."""
    import features.gr as gr
    e = Edit(m4emu)
    e.frame(12, pos=1, thk=4)
    e.block(2, COMP_NAMES[0])
    m, cave = e.m, 0x28e70000
    for k, (stock, sym, view) in enumerate(((gr.EDIT_PAINT, 'edit_top', EDIT_B), (gr.VIEW_PAINT, 'edit_params', EDIT_A))):
        m.stub(stock)
        at = cave + 0x100 * k
        m.load(at, pm.chain_cave(at, stock & ~1, [], [MODULE + e.sym[sym]]))
        m.write(FB, e.pattern)
        m.log.clear()
        m.call(at, FB, view, 5, 6)
        assert m.calls(stock) == [(FB, view, 5, 6)]
        lights(e, 1, 20, 7)


# ---- Global Settings > GR Meter: Segment Size (Large: the ten lights; Small: 24 segments of 1 dB; Number) and Show dB (-24dB, in a
# box), drawn into the framebuffer after the Edit view's paints and, for Small and the number, after the Home paint

SEG, SHOW = (setting_ids.by_name()[f'gr.{k}'] for k in ('seg_size', 'show_db'))
DB = 20 * math.log10(2) / 256                           # dB per 1/256 octave
def across(pos, t):
    """The bottom row of a Middle, Top or Bottom band t px high, as the lights'."""
    return {0: 0x76 + (t + 1) // 2 - t, 1: 240 - t, 3: 0}[pos]


def segment_rects(pos, t, dir_):
    """Small's 24 segments, 1 dB first: (x, bottom row, w, h)."""
    out = []
    for j in range(24):
        if pos in (2, 4):
            a = 2 + 9 * j
            out.append((0 if pos == 2 else 320 - t, a if dir_ else 233 - a, t, 7))
        else:
            x = 8 + 10 * j
            out.append((312 - x if dir_ else x, across(pos, t), 8, t))
    return out


NUMBER = 0x20000 | 0x40 | 0x20 | 0x10                   # Small's places, Number, the readout alone, the readout shown
TEXT_CALLS = {getattr(dsp_meter.STOMP, 'text_' + k) & ~1: k for k in ('init', 'pos', 'anchor', 'font', 'color', 'set', 'visible',
                                                                       'erase', 'draw')}
TEXT_COLOR = 0xf0f8f8                                   # off-white: never what the stock paints, as the box's black
INK = 0xffde                                            # the font's white ANDed with it, as the fake draw writes
BOX_BLACK = 0x0020                                      # the box's black: 1/63 green, never what the stock paints


def number(tenths):
    """Number's text: -18.1dB, -5.3dB, 0.0dB."""
    return f'-{tenths // 10}.{tenths % 10}dB' if tenths else '0.0dB'


def place(pos, dir_, t=15, w=86, first=0, last=0):
    """Where gr.s puts a compressor's number alone, (box x, its bottom row): at its bars' end. Middle, Top and Bottom: right of the
    end (left in Reverse), the digits' ink (rows top - 16 .. top - 1) on its bars' middle row, kept on the screen; Left and Right:
    beside the bar a column clear, at its end, the bottom (the top in Reverse). Its bars t px, the first and last first and last px
    from where a single bar lies (a stack's offsets, or a second compressor's)."""
    x, row = wanted(pos, dir_, t, w, first, last)
    return x, min(max(row, 0), 218)


def wanted(pos, dir_, t=15, w=86, first=0, last=0):
    """place's (x, row) before the row is kept on the screen."""
    if pos in (2, 4):
        return (last + t + 1 if pos == 2 else 319 - t - last - w), (218 if dir_ else 0)
    b = across(0, t)
    lo, high = {0: (b + first, b + last + t), 1: (240 - t - last, 240 - first), 3: (first, last + t)}[pos]
    return (1 if dir_ else 320 - w), (lo + high) // 2 - 12


def stacked(pos, t, first=None):
    """A 3-Band Comp's (first, last) offsets: its three bars of t px, 2 apart; alone at Middle STACK_DROP lower."""
    first = (-5 if pos == 0 else 0) if first is None else first
    return first, first + 2 * (t + 2)


def pair(a, b):
    """Two compressors' numbers, a and b each (pos, dir_, t, w, first, last), as gr.s places them -> [(x, row), (x, row)]: each at
    its bars' end (place); two that would overlap moved apart: beside two bars at the same side (Left, Right) in the bars' order,
    the outer bar's number next to the bars and the other's beyond it; else the one that wants the higher row (b on a tie) up
    and the other down, half each, then both back onto the screen together."""
    (xa, ya), (xb, yb) = place(*a), place(*b)
    wa, wb = a[3], b[3]
    if not (xa < xb + wb and xb < xa + wa and abs(ya - yb) < 22):
        return [(xa, ya), (xb, yb)]
    if a[0] == b[0] and a[0] in (2, 4):
        if a[0] == 2:
            xa = max(xa, xb)
            xb = xa + wa
        else:
            xa = min(xa + wa, xb + wb) - wa
            xb = xa - wb
        return [(xa, ya), (xb, yb)]
    ys = [ya, yb]
    low, up = (0, 1) if wanted(*b)[1] >= wanted(*a)[1] else (1, 0)
    share = 22 - (ys[up] - ys[low])
    ys[low] -= share // 2
    ys[up] += share - share // 2
    if ys[low] < 0:
        ys[up] -= ys[low]
        ys[low] = 0
    if ys[up] > 218:
        ys[low] -= ys[up] - 218
        ys[up] = 218
    return [(xa, ys[0]), (xb, ys[1])]


def anchored(pos, dir_):
    """The text's anchor: 8 its right edge (toward bars at Right, and the end of Normal's bars), 6 its left edge."""
    return 8 if pos == 4 or pos != 2 and not dir_ else 6


def text_at(pos, dir_, t=15, w=86, at=None):
    """Where the number's text goes, (x, top row, anchor), for a box at at (place's (x, row)) or where place puts it."""
    x, row = at or place(pos, dir_, t, w)
    anchor = anchored(pos, dir_)
    return (x + w if anchor == 8 else x + 1), row + 21, anchor


def edit_at(pos, dir_=0, t=15, w=86):
    """The Edit view's number box, as place's (x, row): at Top the page count holds the top row, so the number sits at the middle
    line's end, as a single bar's at Middle (muetze 2026-12-21); elsewhere None, place's own."""
    return place(0, dir_, t, w) if pos == 1 else None


def box_rect(pos, dir_, w=86, t=15, at=None):
    """The box the text draws into: 86 x 22, the widest text (-88.8dB, 83 px) and either reading of the font's 21 px cell; 65 wide
    for Show dB's whole dB."""
    x, row = at or place(pos, dir_, t, w)
    return [(x, row, w, 22)]


def text_rect(x, top, anchor, text):
    """The fake draw's ink: 11 px a character and 3 px of spacing, rows 1..16 of the cell, as anchored."""
    w = 11 * len(text) + 3
    left = x - w if anchor == 8 else x
    return left, top - 16, w - 3, 16


def with_text(e):
    """Stub the stock text widget as the firmware's: the setters store; draw writes the text's ink (never black). Each box has its
    own widget: e.widgets by its address, e.widget the one last called. Once: a second call only starts the record afresh."""
    e.widgets, e.widget, e.calls = {}, {}, []
    if getattr(e, 'text_stubbed', False):
        return e
    e.text_stubbed = True

    def call(name):
        def run(m):
            e.calls.append(name)
            if name in ('draw', 'erase'):
                assert m.reg('r0') == m.reg('r1') == FB and m.reg('r2') in e.widgets
                w = e.widgets[m.reg('r2')]
            else:
                w = e.widgets.setdefault(m.reg('r0'), {'at': m.reg('r0')})
            e.widget = w
            if name == 'init':
                w.update(node=m.reg('r1'), visible=1)
            elif name == 'pos':
                w['pos'] = (m.reg('r1'), m.reg('r2'))
            elif name == 'set':
                raw = m.read(m.reg('r1'), m.reg('r2') + 1)
                assert raw[-1:] == b'\0', 'ended as the DSP total\'s text is'
                w['text'] = raw[:-1].decode()
            elif name in ('anchor', 'font', 'color', 'visible'):
                w[name] = m.reg('r1')
            elif name == 'draw':
                w['drawn'] = len(e.calls)
                x, y, wd, h = text_rect(*w['pos'], w['anchor'], w['text'])
                for dx in range(wd):
                    m.write(FB + 2 * (240 * (x + dx) + y), struct.pack('<H', rgb565(w['color'])) * h)
        return run

    for at, name in TEXT_CALLS.items():
        e.m.stub(at, call(name))
    return e


def tenths(e):
    """The reduction in tenths of a dB, as the frame packed it for Number."""
    w = e.word('data', 10)
    return (w >> 18 & 63) * 10 + (w & 15)


def segments(e, pos, t, db, dir_=0):
    """db segments lit in their colours, the rest leaving the screen as it was."""
    colours = struct.unpack_from('<24H', e.m.read(MODULE + e.sym['segcolours'], 48))
    for j, (x, y, w, h) in enumerate(segment_rects(pos, t, dir_)):
        want = [colours[j]] * (w * h) if j < db else [e.stock(x + dx, y + dy) for dx in range(w) for dy in range(h)]
        assert [e.px(x + dx, y + dy) for dx in range(w) for dy in range(h)] == want, (j, x, y)


def shows_text(e, pos, dir_, text, width=86, t=15, at=None):
    """The text in the knob values' font, off-white, anchored at its place (at: place's (x, row), else place's for one compressor
    alone with bars of t px); the rest of the box the box's black."""
    x, top, anchor = text_at(pos, dir_, t, width, at)
    there = [w for w in e.widgets.values() if w.get('pos') == (x, top) and 'drawn' in w]
    assert there, ([w.get('pos') for w in e.widgets.values()], (x, top))
    w = max(there, key=lambda w: w['drawn'])                # the box drawn there last
    assert (w['text'], w['anchor'], w['font'], w['color'], w['visible']) == (text, anchor, 1, TEXT_COLOR, 1)
    tx, ty, tw, th = text_rect(x, top, anchor, text)
    (bx, by, bw, bh), = box_rect(pos, dir_, width, t, at)
    for px in range(bx, bx + bw):
        for py in range(by, by + bh):
            assert e.px(px, py) == (INK if tx <= px < tx + tw and ty <= py < ty + th else BOX_BLACK), (px, py)


def whole(db):
    """Show dB's text: -24dB, -5dB, 0dB."""
    return f'-{db}dB' if db else '0dB'


def shows_db(e, pos, dir_, db, t=15, at=None):
    """Show dB's number in its box."""
    shows_text(e, pos, dir_, whole(db), 65, t, at)


def db_box(pos, dir_=0, t=15, at=None):
    return box_rect(pos, dir_, 65, t, at)


def untouched(e, *areas, step=3):
    """Every pixel outside the rectangles is as the stock paint left it."""
    inside = {(x + dx, y + dy) for rects in areas for x, y, w, h in rects for dx in range(w) for dy in range(h)}
    assert all(e.px(x, y) == e.stock(x, y) for x in range(0, 320, step) for y in range(0, 240, step) if (x, y) not in inside)


def meter(m4emu, small=0, show=0):
    """An Edit view with GR Meter's settings read by a first paint, before the frames come."""
    e = with_text(Edit(m4emu))
    e.values[SEG], e.values[SHOW] = small, show
    e.paint()
    return e


def numbered(m4emu):
    return meter(m4emu, small=2)


def home(e):
    """The Home paint's after-handler, with the stock divider shown."""
    e.m.u32(MODULE + e.sym['data'] + 60, 1)
    e.m.log.clear()
    e.call('home_fb', FB, 0)


def test_gr_meter_settings():
    import features.gr as gr
    assert [(s.key, s.values, s.default) for s in gr.SETTINGS] == [('seg_size', (b'Large', b'Small', b'Number'), 0), ('show_db', (b'Off', b'On'), 0)]
    assert (setting_ids.packing()[SEG], setting_ids.packing()[SHOW]) == ((115, 4, 4), (115, 8, 2))
    assert gr.TITLE == 'GR Meter' and gr.XL_SETTINGS == ()


def test_segment_colours(m4emu):
    e = Edit(m4emu)
    colours = struct.unpack_from('<24H', e.m.read(MODULE + e.sym['segcolours'], 48))
    red, green = [c & 31 for c in colours], [c >> 5 & 63 for c in colours]     # 5-6-5, red low
    assert len(set(colours)) == 24 and all(colours)
    assert red == sorted(red) and green == sorted(green, reverse=True) and red[0] < 8 and green[-1] < 8


@pytest.mark.parametrize('pos', range(5))
@pytest.mark.parametrize('dir_', [0, 1])
@pytest.mark.parametrize('t', [5, 10, 15, 20])
@pytest.mark.parametrize('small', [0, 1])
def test_meter_and_show_db_fit_the_screen_apart(pos, dir_, t, small):
    seen = set()
    for x, y, w, h in (segment_rects(pos, t, dir_) if small else rects(pos, t, dir_)) + db_box(pos, dir_, t):
        assert 0 <= x < x + w <= 320 and 0 <= y < y + h <= 240
        px = {(x + dx, y + dy) for dx in range(w) for dy in range(h)}
        assert seen.isdisjoint(px)
        seen |= px


@pytest.mark.parametrize('pos', range(5))
@pytest.mark.parametrize('dir_', [0, 1])
def test_edit_small_with_readout_follows_mtr_pos_and_dir(m4emu, pos, dir_):
    e = meter(m4emu, small=1, show=1)
    e.frame(12, pos=pos, dir_=dir_, thk=3)
    e.paint()
    segments(e, pos, 15, 12, dir_)
    shows_db(e, pos, dir_, 12, at=edit_at(pos, dir_, w=65))
    untouched(e, segment_rects(pos, 15, dir_), db_box(pos, dir_, at=edit_at(pos, dir_, w=65)))


@pytest.mark.parametrize('pos', range(5))
@pytest.mark.parametrize('dir_', [0, 1])
def test_edit_large_number_sits_beside_the_lights(m4emu, pos, dir_):
    e = meter(m4emu, small=0, show=1)
    e.frame(12, pos=pos, dir_=dir_, thk=3)
    e.paint()
    lights(e, pos, 15, 7, dir_)
    shows_db(e, pos, dir_, 12, at=edit_at(pos, dir_, w=65))
    untouched(e, rects(pos, 15, dir_), db_box(pos, dir_, at=edit_at(pos, dir_, w=65)))


@pytest.mark.parametrize('small', [0, 1])
def test_edit_without_show_db_draws_no_number(m4emu, small):
    e = meter(m4emu, small=small, show=0)
    e.frame(12, pos=1, thk=3)
    e.paint()
    if small:
        segments(e, 1, 15, 12)
    else:
        lights(e, 1, 15, 7)
    untouched(e, segment_rects(1, 15, 0) if small else rects(1, 15), step=1)


@pytest.mark.parametrize('thk, t', [(1, 5), (2, 10), (4, 20)])
def test_edit_small_follows_mtr_size(m4emu, thk, t):
    e = meter(m4emu, small=1, show=1)
    e.frame(7, pos=0, thk=thk)
    e.paint()
    segments(e, 0, t, 7)
    shows_db(e, 0, 0, 7)


@pytest.mark.parametrize('db, lit', [(0.0, 0), (0.3, 0), (0.8, 1), (5.0, 5), (23.7, 24), (30.0, 24)])
def test_small_lights_one_segment_a_db_to_24(m4emu, db, lit):
    e = meter(m4emu, small=1, show=1)
    e.frame(db, pos=1, thk=2)
    e.paint()
    shown = (e.word('data', 10) >> 18) & 63
    assert shown == round(db)
    segments(e, 1, 10, shown)
    shows_db(e, 1, 0, shown, at=edit_at(1, 0, 10, 65))
    assert sum(e.px(x, y) != e.stock(x, y) for x, y, _, _ in segment_rects(1, 10, 0)) == lit


def test_db_is_the_reduction_rounded(m4emu):
    """The readout is the measured reduction (1/256 octaves) in dB, rounded; within 0.01 dB of a half it may go either way."""
    e = meter(m4emu, show=1)
    for k, db in enumerate((0.49, 0.51, 1.0, 9.6, 14.5, 25.0, 35.0)):
        e.frame(db, pos=1, thk=2)
        g = e.word('data') >> 16
        shown = (e.word('data', 10) >> 18) & 63
        assert shown == round(g * DB) or abs(g * DB % 1 - 0.5) < 0.01


def test_default_settings_leave_the_layout_word_as_before(m4emu):
    """Large and Show dB Off: lights, Position, Direction, Mtr Size and shown, as before these settings."""
    m = Meter(m4emu)
    for _ in (1, 2):
        m.frame(12, pos=2, dir_=1, thk=3)
        assert m.word('data', 10) == 0x80000000 | 15 << 24 | 1 << 16 | 2 << 8 | 7


def test_settings_reach_the_frame_through_a_paint(m4emu):
    """The frame packs Small, Show dB and the dB once a paint (here the Home layout) has read the settings, and stops once it reads
    them back at their defaults."""
    m = Meter(m4emu)
    m.values[SEG], m.values[SHOW] = 1, 1
    m.frame(12, pos=1, thk=4)
    assert not m.word('data', 10) & 0xfe0010
    m.frame(12, pos=1, thk=4)
    assert m.word('data', 10) & 0xfe0030 == 0x20000 | 0x10 | 12 << 18
    m.values[SEG], m.values[SHOW] = 0, 0
    m.frame(12, pos=1, thk=4)
    m.frame(12, pos=1, thk=4)
    assert not m.word('data', 10) & 0xfe0030


@pytest.mark.parametrize('dir_', [0, 1])
def test_home_middle_lights_with_show_db(m4emu, dir_):
    """The dB packed beside Direction leaves the Home widgets at Middle as they are, Normal and Reverse."""
    e = meter(m4emu, show=1)
    for _ in (1, 2):
        e.frame(12, pos=0, dir_=dir_, thk=4)
    assert [bool(c) for c in e.colours(0)] == ([True] * 7 + [False] * 3)[::-1 if dir_ else 1]


@pytest.mark.parametrize('pos', range(1, 5))
@pytest.mark.parametrize('dir_', [0, 1])
@pytest.mark.parametrize('show', [0, 1])
def test_home_large_at_an_edge_draws_its_lights_into_the_framebuffer(m4emu, pos, dir_, show):
    """Off Middle the widgets stay parked (a widget's erase would black out what an unlit light covered, the preset number and the
    snapshot icons at Top); the after-handler draws the lights, and the readout with Show dB."""
    e = meter(m4emu, small=0, show=show)
    for _ in (1, 2):
        e.frame(12, pos=pos, dir_=dir_, thk=3)
    assert not any(e.colours(pos)), 'the edge widgets stay parked'
    home(e)
    lights(e, pos, 15, 7, dir_)
    if show:
        shows_db(e, pos, dir_, 12)
    untouched(e, rects(pos, 15, dir_), db_box(pos, dir_) if show else [])


def test_home_large_at_an_edge_gives_back_what_an_unlit_light_covered(m4emu):
    """The preset number under the Top band shows whole again when its lights go out."""
    e = meter(m4emu)
    e.frame(26, pos=1, thk=4)
    e.frame(26, pos=1, thk=4)
    home(e)
    assert e.screen() != e.pattern
    e.frame(0, pos=1, thk=4)
    e.m.u32(MODULE + e.sym['data'], 0)                              # the reduction gone: every light out
    e.frame(0, pos=1, thk=4)
    home(e)
    assert e.screen() == e.pattern


@pytest.mark.parametrize('pos', range(5))
@pytest.mark.parametrize('dir_', [0, 1])
def test_home_small_draws_segments_and_readout_into_the_framebuffer(m4emu, pos, dir_):
    e = meter(m4emu, small=1, show=1)
    for _ in (1, 2):
        e.frame(12, pos=pos, dir_=dir_, thk=3)
    if pos:
        assert not any(e.colours(pos)), 'Small leaves the Home widgets parked'
    else:
        divider = e.colours(0)
        assert set(divider[:4]) <= {0x666666, 0xffffff} and not any(divider[4:]), 'at Middle the divider stays stock'
    home(e)
    segments(e, pos, 15, 12, dir_)
    shows_db(e, pos, dir_, 12)
    untouched(e, segment_rects(pos, 15, dir_), db_box(pos, dir_))


@pytest.mark.parametrize('dir_', [0, 1])
def test_home_large_at_middle_with_show_db_draws_the_readout_alone(m4emu, dir_):
    """At Middle the Home widgets light the lights in the divider's place; the after-handler adds only the readout above them."""
    e = meter(m4emu, small=0, show=1)
    for _ in (1, 2):
        e.frame(12, pos=0, dir_=dir_, thk=3)
    assert lit(e, 0) == 7
    home(e)
    shows_db(e, 0, dir_, 12)
    untouched(e, db_box(0, dir_), step=1)


@pytest.mark.parametrize('pos, show, shown', [(0, 0, 1), (0, 1, 0), (1, 0, 0)])
def test_home_draws_nothing_for_large_at_middle_or_while_hidden(m4emu, pos, show, shown):
    e = meter(m4emu, small=0, show=show)
    for _ in (1, 2):
        e.frame(12, pos=pos, thk=3)
    e.m.u32(MODULE + e.sym['data'] + 60, shown)
    e.call('home_fb', FB, 0)
    assert e.screen() == e.pattern


def test_a_view_change_forgets_the_other_views_drawing(m4emu):
    """Home's paint after the Edit view drew Small repaints the whole screen: what the Edit view saved is not this screen's, so
    Home never writes it back, even where Home's own pixels happen to be in the segments' colours."""
    e = meter(m4emu, small=1, show=1)
    e.frame(12, pos=0, thk=3)
    e.paint()
    home_screen = e.screen()                    # Home's paint, drawn where the segments were, in their colours
    e.values[SEG], e.values[SHOW] = 0, 0
    e.call('layout')
    e.frame(12, pos=0, thk=3)
    home(e)                                     # Large at Middle: the widgets, nothing into the framebuffer
    assert e.screen() == home_screen


def test_edit_switches_sizes_and_readout_whole(m4emu):
    """A change of Segment Size or Show dB takes the old drawing off whole before the new one draws."""
    e = meter(m4emu)
    steps = ((0, 0), (1, 1), (0, 1), (1, 0), (0, 0))
    for window, (small, show) in enumerate(steps, 1):
        e.values[SEG], e.values[SHOW] = small, show
        e.paint()
        e.frame(12, pos=3, thk=4)
        e.paint()
        bars = segment_rects(3, 20, 0) if small else rects(3, 20)
        segments(e, 3, 20, 12) if small else lights(e, 3, 20, 7)
        if show:
            shows_db(e, 3, 0, 12)
        untouched(e, bars, db_box(3, 0) if show else [])
    e.frame(12, pos=3, thk=0)
    e.paint()
    assert e.screen() == e.pattern


def test_edit_small_goes_and_leaves_the_screen_as_it_was(m4emu):
    e = meter(m4emu, small=1, show=1)
    e.frame(20, pos=4, dir_=1, thk=2)
    e.paint()
    e.frame(3, pos=4, dir_=1, thk=2)      # fewer lit, another readout
    e.paint()
    segments(e, 4, 10, 3, dir_=1)
    shows_db(e, 4, 1, 3, t=10)
    e.id, e.name = 5, 1234                                          # another block selected
    e.paint()
    assert e.screen() == e.pattern


def test_edit_small_keeps_what_a_stock_paint_drew_under_it(m4emu):
    e = meter(m4emu, small=1, show=1)
    e.frame(12, pos=1, thk=4)
    e.paint()
    x, y = segment_rects(1, 20, 0)[3][:2]
    gx, gy = db_box(1, 0)[0][:2]
    e.m.write(FB + 2 * (240 * x + y), b'\x34\x12')                   # a stock paint draws over segment 4
    e.m.write(FB + 2 * (240 * gx + gy), b'\x78\x56')                 # and over the readout
    e.paint()
    segments(e, 1, 20, 12)
    e.frame(2, pos=1, thk=4)           # segment 4 goes out
    e.paint()
    assert e.px(x, y) == 0x1234 and e.px(x + 1, y) == e.stock(x + 1, y)
    e.frame(2, pos=1, thk=0)
    e.paint()
    assert e.px(gx, gy) == 0x5678 and e.px(gx + 1, gy) == e.stock(gx + 1, gy)


def bar_lit(e, pos, t, off, n):
    """The bar of thickness t at Top or Left, off px in from the edge, shows n lights lit and the rest as the stock paint left them."""
    for j, (x, y, w, h) in enumerate(rects(pos, t)):
        x, y = (x + off, y) if pos == 2 else (x, y - off)
        want = rgb565(e.word('colours', j)) if j < n else e.stock(x + 1, y + 1)
        assert e.px(x + 1, y + 1) == want, (off, j)


def test_edit_three_band_comp_draws_a_bar_for_each_band(m4emu):
    e = Edit(m4emu)
    e.id, e.name = 1, COMP_NAMES[12]
    e.events = {0x500: EVENT_NAMES[1:]}
    e.frame(0, pos=1, thk=2)
    frames(e, (3.5, 9.0, 5.0))
    e.call('layout')
    e.paint()
    for k, n in enumerate((3, 6, 4)):
        bar_lit(e, 1, 5, 7 * k, n)                      # Mtr Size M: 5 px each, 2 apart
    e.id = 2                                            # another block selected: every bar comes off
    e.paint()
    assert e.screen() == e.pattern


def test_home_draws_a_bar_for_each_compressor(m4emu):
    e = meter(m4emu)
    e.block(0, COMP_NAMES[0])
    e.block(1, COMP_NAMES[2], handle=8)
    e.knobs = {1: (2, 0, 1), 2: (2, 0, 2)}               # both Left: 5 and 10 px
    e.call('sync')
    for _ in (1, 2):
        frames(e, (6.0, 12.0))
        e.call('layout')
    home(e)
    bar_lit(e, 2, 5, 0, 5)
    bar_lit(e, 2, 10, 7, 7)


# ---- Segment Size Number: the reduction alone, -NN.NdB, in numbox.s's box

def test_number_draws_through_numbox_s():
    """Number and Show dB call numbox.s's entries, which take the stock text widget's calls from dsp_meter's table; the XL build
    has neither."""
    import numbox
    calls = numbox.module_inc()['numbox_calls.inc']
    for k in ('init', 'pos', 'anchor', 'font', 'color', 'set', 'visible', 'draw'):
        assert f'.equ NB_CALL_TEXT_{k.upper()}, {getattr(dsp_meter.STOMP, "text_" + k):#x}\n' in calls
    src = (ROOT / 'src/m4/gr.s').read_text()
    assert 'GR_TEXT' not in src and 'NB_CALL' not in src, 'gr.s draws text only through numbox.s'
    assert re.search(r'\.if !GR_XL\n\.include "numbox\.inc"', src)


@pytest.mark.parametrize('pos', range(5))
@pytest.mark.parametrize('dir_', [0, 1])
@pytest.mark.parametrize('t', [5, 10, 15, 20])
@pytest.mark.parametrize('w, text', [(86, '-88.8dB'), (65, '-63dB')])
def test_number_box_fits_the_screen_and_holds_the_widest_text(pos, dir_, t, w, text):
    (x, y, bw, h), = box_rect(pos, dir_, w, t)
    assert 0 <= x and x + w <= 320 and 0 <= y and y + h <= 240, 'whole on the screen'
    tx, ty, tw, th = text_rect(*text_at(pos, dir_, t, w), text)
    assert x <= tx and tx + tw + 3 <= x + w + 1 and y <= ty and ty + th <= y + h
    if pos == 0:
        assert ty + th // 2 in (118, 119), 'the digits centred on the middle line, rows 118..119, as before'


@pytest.mark.parametrize('pos', range(5))
@pytest.mark.parametrize('dir_', [0, 1])
@pytest.mark.parametrize('t', [5, 10, 15, 20])
@pytest.mark.parametrize('small', [0, 1])
def test_show_db_sits_at_its_bars_end(pos, dir_, t, small):
    """Right of the bars' end at Middle, Top and Bottom (left in Reverse), within 10 px, on the bars' middle row at Middle and
    flush with the edge at Top and Bottom; beside the bar at Left and Right, a column clear, at its end: the bottom, the top in
    Reverse."""
    lights = segment_rects(pos, t, dir_) if small else rects(pos, t, dir_)
    (x, y, w, h), = db_box(pos, dir_, t)
    if pos in (0, 1, 3):
        end = max(lx + lw for lx, _, lw, _ in lights) if not dir_ else min(lx for lx, _, _, _ in lights)
        assert (0 < x - end <= 10) if not dir_ else (0 < end - (x + w) <= 10)
        assert y == {0: 106, 1: 218, 3: 0}[pos]
    else:
        assert x == (t + 1 if pos == 2 else 320 - t - 1 - w) and y == (218 if dir_ else 0)


@pytest.mark.parametrize('show', [0, 1])
def test_number_packs_the_reduction_in_tenths(m4emu, show):
    """Number packs whole dB in bits 18..23 and the tenths in place of the lights lit, the reduction rounded to 0.1 dB; within
    0.001 dB of a half it may go either way. Show dB makes no difference."""
    e = meter(m4emu, small=2, show=show)
    for k, db in enumerate((0.04, 0.26, 1.0, 5.3, 9.96, 18.1, 25.0, 35.0)):
        e.frame(db, pos=1, thk=2)
        w, g = e.word('data', 10), e.word('data') >> 16
        assert w & 0x300f0 == NUMBER and w & 15 < 10 and w & 0xff00 == 1 << 8, 'at its Position, Top'
        assert tenths(e) == round(g * DB * 10) or abs(g * DB * 10 % 1 - 0.5) < 0.01


def test_number_leaves_large_and_small_as_they_were(m4emu):
    """Only Number sets bit 6; Large and Small with Show dB keep the lights lit and whole dB."""
    e = meter(m4emu, small=1, show=1)
    e.frame(12, pos=1, thk=2)
    assert not e.word('data', 10) & 0x40
    e.values[SEG] = 0
    e.paint()
    e.frame(12, pos=1, thk=2)
    assert not e.word('data', 10) & 0x40 and e.word('data', 10) & 15 == 7


@pytest.mark.parametrize('n, text', [(181, '-18.1dB'), (100, '-10.0dB'), (53, '-5.3dB'), (3, '-0.3dB'), (0, '0.0dB'),
                                     (352, '-35.2dB')])
def test_number_text(m4emu, n, text):
    """Whole dB without a leading zero, the tenths after a point, then dB; no reduction reads 0.0dB."""
    assert number(n) == text
    e = numbered(m4emu)
    e.frame(12, pos=1, thk=3)
    e.m.u32(MODULE + e.sym['btab'], 0x80000000 | 15 << 24 | NUMBER | n // 10 << 18 | n % 10)    # bar 0, as the frame packs it
    e.paint()
    shows_text(e, 0, 0, text)


@pytest.mark.parametrize('pos', range(5))
@pytest.mark.parametrize('dir_', [0, 1])
def test_edit_number_draws_the_text_alone_in_its_box(m4emu, pos, dir_):
    """The text widget is the module's own, in the knob values' font, made once; its stock erase, which would black what was under
    it for good, is never called; only the box's pixels change."""
    e = numbered(m4emu)
    for window in (1, 2):
        e.frame(12, pos=pos, dir_=dir_, thk=3)
        e.paint()
    assert 115 <= tenths(e) <= 125
    shows_text(e, pos, dir_, number(tenths(e)), at=edit_at(pos, dir_))
    untouched(e, box_rect(pos, dir_, at=edit_at(pos, dir_)), step=1)
    assert e.calls.count('init') == 1 and 'erase' not in e.calls and e.calls.count('draw') == 2


@pytest.mark.parametrize('pos', range(5))
@pytest.mark.parametrize('dir_', [0, 1])
def test_home_number_draws_the_text_into_the_framebuffer(m4emu, pos, dir_):
    e = numbered(m4emu)
    for window in (1, 2):
        e.frame(12, pos=pos, dir_=dir_, thk=3)
    divider = e.colours(0)
    assert set(divider[:4]) <= {0x666666, 0xffffff} and not any(divider[4:]), 'the divider widgets stay stock at every Position'
    home(e)
    shows_text(e, pos, dir_, number(tenths(e)))
    untouched(e, box_rect(pos, dir_), step=1)


def test_number_follows_the_reduction_live(m4emu):
    e = numbered(m4emu)
    for window, db in enumerate((20.0, 3.4, 12.7), 1):
        e.frame(db, pos=3, thk=4)
        e.paint()
        shows_text(e, 3, 0, number(tenths(e)))
        untouched(e, box_rect(3, 0), step=1)


def test_number_box_gives_back_the_screen(m4emu):
    """Mtr Size Off, another Segment Size or a move gives back what the box covered, and the box draws whole where it goes."""
    e = numbered(m4emu)
    e.frame(12, pos=1, thk=3)
    e.paint()
    e.frame(12, pos=3, dir_=1, thk=3)
    e.paint()
    shows_text(e, 3, 1, number(tenths(e)))
    untouched(e, box_rect(3, 1), step=1)
    e.frame(12, pos=3, dir_=1, thk=0)
    e.paint()
    assert e.screen() == e.pattern


def test_number_box_keeps_what_a_stock_paint_drew_under_it(m4emu):
    """A stock paint that redraws under the box (a knob's name at Bottom) is what the box gives back, not the older pixels."""
    e = numbered(m4emu)
    e.frame(12, pos=3, thk=3)
    e.paint()
    (x, y, w, h), = box_rect(3, 0)
    stock = bytearray(e.pattern)
    for dx in range(4):
        at = 2 * (240 * (x + dx) + y)
        e.m.write(FB + at, b'\x34\x12')
        stock[at:at + 2] = b'\x34\x12'
    e.pattern = bytes(stock)
    e.paint()
    shows_text(e, 3, 0, number(tenths(e)))
    e.frame(12, pos=3, thk=0)
    e.paint()
    assert e.screen() == e.pattern


@pytest.mark.parametrize('under', [0, 0xffff])
def test_number_box_forgets_what_covered_it_for_a_while(m4emu, under):
    """Something that covers the box for a paint (a passing screen) and goes, the stock painting black or white under the box
    again, is not given back on a move: the box's black and its text's white are not the stock's, so that repaint reads as a
    change."""
    assert rgb565(TEXT_COLOR) == INK and INK != 0xffff
    e = numbered(m4emu)
    (x, y, w, h), = box_rect(3, 0)
    plain = bytearray(e.pattern)
    for dx in range(w):
        at = 2 * (240 * (x + dx) + y)
        plain[at:at + 2 * h] = struct.pack('<H', under) * h
    e.pattern = bytes(plain)
    e.m.write(FB, e.pattern)
    e.frame(12, pos=3, thk=3)
    e.paint()
    for fill in (0x2925, under):
        for dx in range(w):
            e.m.write(FB + 2 * (240 * (x + dx) + y), struct.pack('<H', fill) * h)
        e.paint()
    shows_text(e, 3, 0, number(tenths(e)))
    e.frame(12, pos=2, dir_=1, thk=3)
    e.paint()
    assert all(e.px(x + dx, y + dy) == under for dx in range(w) for dy in range(h)), 'no ghost of the cover'


def test_a_view_change_asks_for_one_repaint_a_moment_later(m4emu):
    """Back on Home the stock paint can draw the snapshot icon after ours, over a number at Top; with a steady reduction nothing
    else would paint again. One repaint follows about 128 frames after the view opened, and no more until the next change."""
    e = meter(m4emu, show=1)
    e.set(6.0, pos=1)
    again = MODULE + e.sym['data'] + 24

    def asked(n):
        e.m.log.clear()
        for _ in range(n):
            e.call('frame', 0, FRAME_VA)
        return len(e.m.calls(REDRAW))

    asked(200)                                                      # settled
    assert e.m.u32(again) == 0 and asked(200) == 0
    home(e)
    assert e.m.u32(again)
    assert asked(100) == 0
    assert asked(60) == 1 and e.m.u32(again) == 0
    home(e)                                                         # the same view again
    assert e.m.u32(again) == 0 and asked(200) == 0


def test_a_view_change_forgets_the_number_box(m4emu):
    """Home after the Edit view repaints the whole screen, so the box gives nothing of the Edit view's back to it."""
    e = numbered(m4emu)
    e.frame(12, pos=1, thk=3)
    e.paint()
    home_screen = e.screen()
    e.values[SEG] = 0
    e.call('layout')
    e.frame(12, pos=0, thk=3)
    home(e)                                     # Large at Middle: the widgets, nothing into the framebuffer
    assert e.screen() == home_screen


def test_edit_switches_to_and_from_number_whole(m4emu):
    """A change to or from Number takes the old drawing off whole before the new one draws, and Mtr Size Off leaves the screen as
    it was."""
    e = meter(m4emu)
    steps = ((2, 0), (1, 1), (2, 1), (0, 1), (2, 0), (0, 0))
    for window, (seg, show) in enumerate(steps, 1):
        e.values[SEG], e.values[SHOW] = seg, show
        e.paint()
        e.frame(12, pos=3, thk=4)
        e.paint()
        if seg == 2:
            shows_text(e, 3, 0, number(tenths(e)))
            untouched(e, box_rect(3, 0), step=1)
            continue
        small = seg == 1
        bars = segment_rects(3, 20, 0) if small else rects(3, 20)
        segments(e, 3, 20, 12) if small else lights(e, 3, 20, 7)
        if show:
            shows_db(e, 3, 0, 12)
        untouched(e, bars, db_box(3, 0) if show else [])
    e.values[SEG] = 2
    e.paint()
    e.frame(12, pos=3, thk=4)
    e.paint()
    e.frame(12, pos=3, thk=0)
    e.paint()
    assert e.screen() == e.pattern


EDIT_LINE = 0x281f7204                                  # the Edit view's middle line: the page's part, then the rest


def middle_line(e, home_view=False):
    """Show the view's middle line as the stock paint leaves it, its widgets visible and their rows y - h .. y - 1 filled in their
    colours, the rows from y - 6 to y around it black as on the unit (the breathing line's strips go there); the screen with it
    becomes the stock screen. -> {(x, y): pixel} of the line."""
    if home_view:
        widgets = [DIVIDER + 0x1c * k for k in range(4)]
    else:
        widgets = [EDIT_LINE, EDIT_LINE + 0x1c]
        e.m.write(EDIT_LINE, struct.pack('<5I', 0xe6d632, 0, 120, 80, 2))     # rows 118..119, as on the unit
        e.m.write(EDIT_LINE + 0x1c, struct.pack('<5I', 0x625910, 80, 120, 240, 1))
    px, dark = {}, set()
    for w in widgets:
        e.m.write(w + 0x15, b'\x01')
        c, x, y, wd, h = struct.unpack('<5I', e.m.read(w, 20))
        px |= {(x + dx, y - 1 - dy): rgb565(c) for dx in range(wd) for dy in range(h)}
        dark |= {(x + dx, row) for dx in range(wd) for row in range(y - 6, y + 1)}
    e.pattern = paint_px(paint_px(e.screen(), dict.fromkeys(dark - px.keys(), 0)), px)
    e.m.write(FB, e.pattern)
    return px


def paint_px(screen, px):
    out = bytearray(screen)
    for (x, y), c in px.items():
        struct.pack_into('<H', out, 2 * (240 * x + y), c)
    return bytes(out)


def outside(px, cover):
    inside = {(x + dx, y + dy) for x, y, w, h in cover for dx in range(w) for dy in range(h)}
    return {xy: c for xy, c in px.items() if xy not in inside}


def on_screen(e, px):
    return {xy: e.px(*xy) for xy in px}


@pytest.mark.parametrize('seg, show', [(1, 0), (1, 1), (2, 0)])
def test_edit_small_and_number_at_middle_take_the_middle_line_off(m4emu, seg, show):
    """While Small or Number shows at Middle the Edit view's middle line goes, as Large's lights take the divider's place; once the
    meter leaves Middle the line comes back as the stock paint drew it, and the rest of the screen was never touched."""
    e = meter(m4emu, small=seg, show=show)
    px = middle_line(e)
    stock = e.pattern
    e.frame(12, pos=0, thk=3)
    e.paint()
    cover = box_rect(0, 0) if seg == 2 else segment_rects(0, 15, 0) + (db_box(0, 0) if show else [])
    e.pattern = paint_px(stock, dict.fromkeys(px, 0))
    if seg == 2:
        shows_text(e, 0, 0, number(tenths(e)))
    else:
        segments(e, 0, 15, 12)
    untouched(e, cover, step=1)
    e.pattern = stock
    e.frame(12, pos=3, thk=3)
    e.paint()
    assert on_screen(e, px) == px, 'its number goes with it to Bottom: the line comes back'
    e.frame(12, pos=3, thk=0)
    e.paint()
    assert e.screen() == stock


@pytest.mark.parametrize('seg, show', [(0, 1), (1, 1), (2, 0)])
@pytest.mark.parametrize('dir_', [0, 1])
def test_edit_number_at_top_sits_at_the_middle_line_and_takes_it_off(m4emu, seg, show, dir_):
    """The Edit view's top row holds the page count: a number at Top goes to the middle line's end, as a single bar's at Middle, and
    the line goes while it is there, the screen's layout Middle's (the breathing line and the I/O numbers give way to it); the bars
    stay at Top. Back on Home the number is at Top again."""
    e = meter(m4emu, small=seg, show=show)
    px = middle_line(e)
    stock = e.pattern
    e.frame(12, pos=1, dir_=dir_, thk=3)
    e.paint()
    w = 86 if seg == 2 else 65
    at = place(0, dir_, 15, w)
    assert (e.word('data', 12) >> 8) & 0xff == 0, 'the screen layout drawn: Middle'
    e.pattern = paint_px(stock, dict.fromkeys(px, 0))
    shows_text(e, 1, dir_, number(tenths(e)) if seg == 2 else whole(12), w, at=at)
    bars = [] if seg == 2 else segment_rects(1, 15, dir_) if seg == 1 else rects(1, 15, dir_)
    untouched(e, bars, box_rect(1, dir_, w, at=at), step=1)
    e.pattern = stock
    e.frame(12, pos=3, thk=3)
    e.paint()
    assert on_screen(e, px) == px, 'at Bottom the number is at the edge: the line comes back'


def test_edit_middle_line_comes_back_when_the_meter_hides(m4emu):
    e = numbered(m4emu)
    middle_line(e)
    e.frame(12, pos=0, thk=3)
    e.paint()
    e.frame(12, pos=0, thk=0)
    e.paint()
    assert e.screen() == e.pattern


@pytest.mark.parametrize('seg, pos', [(0, 1), (0, 4), (1, 1), (1, 3), (1, 4)])
def test_middle_line_stays_off_middle(m4emu, seg, pos):
    """Without Show dB, bars away from Middle leave the line as stock outside what they cover."""
    e = meter(m4emu, small=seg)
    px = middle_line(e)
    e.frame(12, pos=pos, thk=3)
    e.paint()
    cover = rects(pos, 15) if seg == 0 else segment_rects(pos, 15, 0)
    assert on_screen(e, outside(px, cover)) == outside(px, cover)


def test_edit_large_at_middle_takes_the_middle_line_off_too(m4emu):
    """Large's narrower lights end at x 248: the line must not stick out beside them."""
    e = meter(m4emu)
    px = middle_line(e)
    stock = e.pattern
    e.frame(12, pos=0, thk=3)
    e.paint()
    assert set(on_screen(e, outside(px, rects(0, 15))).values()) == {0}
    e.frame(12, pos=0, thk=0)
    e.paint()
    assert e.screen() == stock


# ---- a 3-Band Comp's stack, and one number for all bars

def three_band(m4emu, pos, size, small=0, show=0):
    e = meter(m4emu, small, show)
    e.id, e.name = 1, COMP_NAMES[12]
    e.events = {0x500: EVENT_NAMES[1:]}
    e.frame(0, pos=pos, thk=size)
    return e


@pytest.mark.parametrize('size', [1, 2, 3, 4])
def test_edit_three_band_stack_at_middle(m4emu, size):
    """Three bars of 3, 5, 6 or 7 px, 2 px apart, Low the lowest, on the rows gr.stack_rows gives; nothing else on the screen."""
    import features.gr as gr
    t = gr.STACK_SIZES[size - 1]
    e = three_band(m4emu, 0, size)
    frames(e, (3.5, 9.0, 5.0))
    e.paint()
    low, high = gr.stack_rows(t)
    areas = []
    for k, n in enumerate((3, 6, 4)):
        y = low + k * (t + 2)
        for j in range(10):
            lit = e.px(25 * j + 1, y + 1) == rgb565(e.word('colours', j))
            assert lit == (j < n), (k, j)
        areas += [(25 * j, y, 23, t) for j in range(n)]
    assert max(y + h - 1 for _, y, _, h in areas) == high
    untouched(e, areas, step=1)


@pytest.mark.parametrize('dbs, text', [((3.4, 9.2, 5.0), '-9dB'), ((12.2, 1.0, 0.0), '-12dB'), ((0.0, 2.0, 18.1), '-18dB'), ((0.0, 0.0, 0.0), '0dB')])
def test_show_db_is_the_largest_of_the_three_bands(m4emu, dbs, text):
    e = three_band(m4emu, 0, 2, show=1)
    frames(e, dbs)
    e.paint()
    shows_text(e, 0, 0, text, 65, at=place(0, 0, 5, 65, *stacked(0, 5)))


def test_number_is_the_largest_of_the_three_bands(m4emu):
    e = three_band(m4emu, 1, 2, small=2)
    frames(e, (3.5, 18.1, 5.0))
    e.paint()
    shows_text(e, 1, 0, '-18.1dB', at=edit_at(1))
    untouched(e, box_rect(1, 0, at=edit_at(1)), step=1)


# ---- two compressors, each its own number at its own bars' end

SIZE = {1: 5, 2: 10, 3: 15, 4: 20}                      # Mtr Size S..XL in px


def two(m4emu, knobs, dbs, small=0, show=1, names=(COMP_NAMES[0], COMP_NAMES[2]), events=None):
    """Home with two compressors, records 0 and 1 (IDs 1 and 2), their knobs (pos, dir_, thk) and their events at -dbs."""
    e = meter(m4emu, small=small, show=show)
    e.block(0, names[0])
    e.block(1, names[1], handle=8)
    e.knobs = {1: knobs[0], 2: knobs[1]}
    e.events = events or {}
    e.call('sync')
    for _ in (1, 2):
        frames(e, dbs)
        e.call('layout')
    home(e)
    return e


def test_what_the_displays_beside_the_meter_read(m4emu):
    """gr.reader_inc: EXP display and I/O Meters read every bar's record and both numbers' boxes where gr.s keeps them."""
    import numbox
    import features.gr as gr
    e = two(m4emu, ((1, 0, 2), (2, 0, 3)), (6.0, 12.0), events={0x501: EVENT_NAMES[1:]}, names=(COMP_NAMES[0], COMP_NAMES[12]))
    meter = {name: MODULE + e.sym[name] for name in ('data', 'btab', 'nbox')}
    at = {k: int(v, 16) for k, v in (line[5:].split(', ') for line in gr.reader_inc(meter).splitlines())}
    recs = [at['GR_BARS'] + at['GR_BAR_SIZE'] * k for k in range(at['GR_BAR_COUNT'])]
    got = [(w >> 8 & 0xff, w >> 24 & 0x7f, e.m.u32(r + at['GR_BAR_OFFSET'])) for r in recs if (w := e.m.u32(r))]
    assert got == [(1, 10, 0), (2, 6, 0), (2, 6, 8), (2, 6, 16)]
    assert e.sym['ebufs'] - e.sym['btab'] == at['GR_BAR_COUNT'] * at['GR_BAR_SIZE']
    assert e.m.u32(at['GR_SHOWN']) == 1
    boxes = [tuple(e.m.u32(at['GR_BOXES'] + at['GR_BOX_ROOM'] * k + at[f'NB_{f}']) for f in ('DRAWN', 'X', 'ROW', 'W')) for k in range(2)]
    assert boxes == [(1, *place(1, 0, 10, 65), 65), (1, *place(2, 0, 6, 65, 0, 16), 65)]
    assert e.m.u32(at['GR_BOXES'] + numbox.FIELDS['H']) == at['GR_BOX_H']


def boxes_apart(*rects):
    """No two boxes share a pixel, and each is whole on the screen."""
    for x, y, w, h in rects:
        assert 0 <= x and x + w <= 320 and 0 <= y and y + h <= 240, (x, y)
    for k, (x, y, w, h) in enumerate(rects):
        for x2, y2, w2, h2 in rects[k + 1:]:
            assert not (x < x2 + w2 and x2 < x + w and y < y2 + h2 and y2 < y + h), ((x, y), (x2, y2))


def test_a_third_compressor_is_ignored(m4emu):
    """The first two compressors in path order have bars and numbers; a third, wherever it is, none."""
    e = Edit(m4emu)
    e.block(0, COMP_NAMES[0])                           # ID 1
    e.block(1, COMP_NAMES[2], handle=8)                 # ID 2
    e.block(9, COMP_NAMES[4], handle=9)                 # ID 12, path 2
    e.knobs = {1: (1, 0, 1), 2: (1, 0, 2), 12: (1, 0, 3)}
    assert sync(e) == [2, 2]
    assert [e.m.u32(e.abo + A_TAB + ENT * k) for k in range(2)] == [1, 2]
    frames(e, (6.0, 6.0))
    assert [b[1] for b in bars(e)] == [1, 2]
    e.block(1, 1234, handle=8)                          # the second gone: path 2's comes in
    assert sync(e) == [2, 2]
    frames(e, (6.0, 6.0))
    assert [b[1] for b in bars(e)] == [1, 12]


@pytest.mark.parametrize('small', [0, 1, 2])
def test_two_compressors_show_each_its_own_number(m4emu, small):
    """Two Deluxe Comps at Top and Bottom, 6 and 12 dB: each its own number at its own bars' end, no shared largest."""
    e = two(m4emu, ((1, 0, 3), (3, 0, 3)), (6.0, 12.0), small=small)
    if small == 2:
        texts, w = [number((b[0] >> 18 & 63) * 10 + (b[0] & 15)) for b in bars(e)], 86
        assert texts[0] != texts[1]
    else:
        texts, w = [whole(6), whole(12)], 65
    shows_text(e, 1, 0, texts[0], w)
    shows_text(e, 3, 0, texts[1], w)
    assert len(e.widgets) == 2, 'a box each'


@pytest.mark.parametrize('pos', [0, 1, 3])
@pytest.mark.parametrize('thk', [1, 2, 3, 4])
@pytest.mark.parametrize('dir_', [0, 1])
@pytest.mark.parametrize('small', [0, 1])
def test_numbers_at_the_same_position_move_apart(m4emu, pos, thk, dir_, small):
    """Two bars side by side: the numbers just clear of each other, the upper one's up and the lower one's down, half each, kept on
    the screen, both at their bars' end; at XL (a 22 px pitch, the box's height) neither moves. Large at Middle: the first bar is
    Home's widgets, the second drawn into the framebuffer."""
    t = SIZE[thk]
    e = two(m4emu, ((pos, dir_, thk), (pos, dir_, thk)), (6.0, 12.0), small=small)
    a, b = (pos, dir_, t, 65, 0, 0), (pos, dir_, t, 65, t + 2, t + 2)
    pa, pb = pair(a, b)
    shows_db(e, pos, dir_, 6, t, at=pa)
    shows_db(e, pos, dir_, 12, t, at=pb)
    boxes_apart(*db_box(pos, dir_, t, pa), *db_box(pos, dir_, t, pb))
    assert pa[0] == pb[0], 'both at the same end'
    if thk == 4 and pos != 3:
        assert (pa, pb) == (place(*a), place(*b)), 'XL: nothing moves'
    else:
        assert abs(pa[1] - pb[1]) == 22, 'just clear (at Bottom the first sits on the edge, 2 px above its middle at XL)'
    upper = pa if pos == 1 else pb
    assert upper[1] > (pb if pos == 1 else pa)[1], "the upper bar's number above"
    if pos == 0 and thk < 4:
        (_, ya), (_, yb) = place(*a), place(*b)
        assert (ya - pa[1], pb[1] - yb) == ((22 - (yb - ya)) // 2, 22 - (yb - ya) - (22 - (yb - ya)) // 2), 'half each'


@pytest.mark.parametrize('pos', [2, 4])
@pytest.mark.parametrize('thk', [1, 4])
@pytest.mark.parametrize('dir_', [0, 1])
@pytest.mark.parametrize('small', [0, 1, 2])
def test_numbers_beside_two_bars_at_one_side(m4emu, pos, thk, dir_, small):
    """Two bars at Left (or Right): both numbers at the bars' end, side by side in the bars' order, the outer bar's next to the
    bars, clear of both bars and of each other."""
    t = SIZE[thk]
    w = 86 if small == 2 else 65
    e = two(m4emu, ((pos, dir_, thk), (pos, dir_, thk)), (6.0, 12.0), small=small)
    a, b = (pos, dir_, t, w, 0, 0), (pos, dir_, t, w, t + 2, t + 2)
    pa, pb = pair(a, b)
    texts = [number((r[0] >> 18 & 63) * 10 + (r[0] & 15)) for r in bars(e)] if small == 2 else [whole(6), whole(12)]
    shows_text(e, pos, dir_, texts[0], w, t, at=pa)
    shows_text(e, pos, dir_, texts[1], w, t, at=pb)
    ra, rb = box_rect(pos, dir_, w, t, pa)[0], box_rect(pos, dir_, w, t, pb)[0]
    boxes_apart(ra, rb)
    edge = 2 * t + 2                                    # the bars' width from the edge
    if pos == 2:
        assert ra[0] == edge + 1 and rb[0] == ra[0] + w, 'outer then inner, left to right'
    else:
        assert ra[0] + w == 320 - edge - 1 and rb[0] + w == ra[0], 'outer then inner, right to left'
    assert pa[1] == pb[1] == (218 if dir_ else 0)


def test_three_band_and_deluxe_each_their_number(m4emu):
    """A 3-Band Comp's number is the largest of its bands, the Deluxe Comp's its own; at Top the stack's above, kept at the edge,
    the Deluxe's just below it."""
    e = two(m4emu, ((1, 0, 2), (1, 0, 2)), (3.5, 9.0, 5.0, 12.0), names=(COMP_NAMES[12], COMP_NAMES[0]),
            events={0x500: EVENT_NAMES[1:]})
    first, last = stacked(1, 5)
    a, b = (1, 0, 5, 65, first, last), (1, 0, 10, 65, last + 7, last + 7)
    pa, pb = pair(a, b)
    assert (pa, pb) == ((255, 218), (255, 196))
    shows_db(e, 1, 0, 9, at=pa)
    shows_db(e, 1, 0, 12, at=pb)


def test_three_band_and_deluxe_at_middle(m4emu):
    e = two(m4emu, ((0, 0, 2), (0, 0, 2)), (3.5, 9.0, 5.0, 2.0), small=1, names=(COMP_NAMES[12], COMP_NAMES[0]),
            events={0x500: EVENT_NAMES[1:]})
    first, last = stacked(0, 5)
    pa, pb = pair((0, 0, 5, 65, first, last), (0, 0, 10, 65, last + 7, last + 7))
    shows_db(e, 0, 0, 9, at=pa)
    shows_db(e, 0, 0, 2, at=pb)
    boxes_apart(*db_box(0, 0, at=pa), *db_box(0, 0, at=pb))


def test_two_numbers_give_the_screen_back(m4emu):
    """Each box gives back what it covered: a move takes the old place off whole, Mtr Size Off on both leaves the screen as the
    stock paint drew it."""
    e = two(m4emu, ((1, 0, 2), (1, 0, 1)), (6.0, 12.0), small=1)
    assert e.screen() != e.pattern
    e.knobs = {1: (3, 1, 2), 2: (2, 0, 1)}                # to Bottom Reverse and Left
    e.call('sync')
    for _ in (1, 2):
        frames(e, (6.0, 12.0))
        e.call('layout')
    home(e)
    pa, pb = pair((3, 1, 10, 65, 0, 0), (2, 0, 5, 65, 0, 0))
    assert (pa, pb) == ((1, 0), (6, 22)), 'Bottom Reverse and Left meet in the corner: the one that wants the lower row stays'
    shows_db(e, 3, 1, 6, 10, at=pa)
    shows_db(e, 2, 0, 12, 5, at=pb)
    untouched(e, segment_rects(3, 10, 1), segment_rects(2, 5, 0), db_box(3, 1, 10, pa), db_box(2, 0, 5, pb), step=1)
    e.knobs = {1: (3, 1, 0), 2: (2, 0, 0)}
    e.call('sync')
    for _ in (1, 2):
        frames(e, (6.0, 12.0))
        e.call('layout')
    home(e)
    assert e.screen() == e.pattern


def test_edit_shows_the_selected_compressors_number_alone(m4emu):
    """The Edit view draws the selected compressor's bars and number only, each where it would be alone."""
    e = two(m4emu, ((1, 0, 1), (1, 0, 2)), (6.0, 12.0), small=1)
    e.id, e.place = 2, lambda: None
    e.m.write(FB, e.pattern)                            # the change of view repaints the whole screen
    e.paint()
    segments(e, 1, 10, 12)
    shows_db(e, 1, 0, 12, 10, at=edit_at(1, 0, 10, 65))
    untouched(e, segment_rects(1, 10, 0), db_box(1, 0, 10, at=edit_at(1, 0, 10, 65)), step=1)


def test_a_hidden_middle_line_is_left_alone(m4emu):
    e = meter(m4emu, small=1)
    px = middle_line(e)
    for w in (EDIT_LINE, EDIT_LINE + 0x1c):
        e.m.write(w + 0x15, b'\x00')
    e.frame(12, pos=0, thk=3)
    e.paint()
    assert on_screen(e, outside(px, segment_rects(0, 15, 0))) == outside(px, segment_rects(0, 15, 0))


@pytest.mark.parametrize('pos', range(5))
@pytest.mark.parametrize('dir_', [0, 1])
def test_number_keeps_its_position_and_direction(m4emu, pos, dir_):
    """Number draws where its bars' end would be, so its layout keeps Mtr Pos and Direction: the EXP bars give way to it as to a
    meter there."""
    e = meter(m4emu, small=2)
    e.frame(12, pos=pos, dir_=dir_, thk=3)
    w = e.word('data', 10)
    assert w & 0x40 and w >> 8 & 0xff == pos and bool(w & 0x10000) == bool(dir_)


def thick_strips(e, rows, colour=0x1234):
    """The breathing line's strips at Size S..XL, rows under the line the stock never paints: in the framebuffer only."""
    for x in range(320):
        for y in rows:
            e.m.write(FB + 2 * (240 * x + y), struct.pack('<H', colour))


@pytest.mark.parametrize('seg', [1, 2])
@pytest.mark.parametrize('hide', ['off', 'seg'])
def test_breathing_lines_thick_strips_go_with_the_line_and_never_come_back(m4emu, seg, hide):
    """Strips the breathing line drew under the middle line before the meter showed are taken off with it, so the box never keeps
    them; once the meter goes (Mtr Size Off, or another Segment Size off Middle) the line comes back as stock and the strips' rows
    black, for the breathing line to draw again."""
    e = meter(m4emu, small=seg)
    px = middle_line(e)
    stock = e.pattern
    thick_strips(e, range(114, 118))
    e.frame(12, pos=0, thk=3)
    e.paint()
    cover = box_rect(0, 0) if seg == 2 else segment_rects(0, 15, 0)
    for x in range(320):
        for y in range(114, 118):
            if not any(cx <= x < cx + cw and cy <= y < cy + ch for cx, cy, cw, ch in cover):
                assert e.px(x, y) == 0, (x, y)
    assert set(on_screen(e, outside(px, cover)).values()) == {0}
    if hide == 'off':
        e.frame(12, pos=0, thk=0)
    else:
        e.values[SEG] = 1 if seg == 2 else 0
        e.paint()
        e.frame(12, pos=3, thk=3)
    e.paint()
    assert on_screen(e, px) == px
    assert all(e.px(x, y) == 0 for x in range(320) for y in range(114, 118)
               if not (hide == 'seg' and any(cx <= x < cx + cw and cy <= y < cy + ch for cx, cy, cw, ch in
                                             (segment_rects(3, 15, 0) if seg == 2 else rects(3, 15)))))


@pytest.mark.parametrize('seg', [1, 2])
def test_home_small_and_number_at_middle_take_the_divider_off(m4emu, seg):
    """On Home the four divider segments stay stock widgets; their pixels go while Small or Number shows at Middle, and come back
    when it moves off."""
    e = meter(m4emu, small=seg)
    for window in (1, 2):
        e.frame(12, pos=0, thk=3)
    px = middle_line(e, home_view=True)
    assert len(px) == 5 * 80, 'the selected segment 2 px, the others 1 px'
    stock = e.pattern
    home(e)
    cover = box_rect(0, 0) if seg == 2 else segment_rects(0, 15, 0)
    e.pattern = paint_px(stock, dict.fromkeys(px, 0))
    untouched(e, cover, step=1)
    e.pattern = stock
    for window in (3, 4):
        e.frame(12, pos=3, thk=0 if seg == 2 else 3)
    home(e)
    assert on_screen(e, px) == px
