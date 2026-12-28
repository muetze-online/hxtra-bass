"""floor_overlay feature auto_gain (tools/patch_floor_auto_gain.py, src/m4/floor/floor_auto_gain.s, patch_dist's hidden_ag) on
the stock Floor base (HELIX_FLOOR_HXF), built through floor_overlay's main beside the same build without it.

The data: each auto-gain distortion has the hidden parameter last, all its other parameters, saved counts and costs are the
build's without the feature, and its mixer's expressions give with 1.0 (On) what they gave without the setting (always on), with 0.0 Off, the default.
The M4: the built image's own Entry 0 runs in the emulator. Real code: the model loader (with the Model Info Table's reader),
the Global Settings' setter, reset, limits, page table, labels and value text. Stubbed: the parameter functions under the model
loader (they answer from the image's Entry 4), locks, log, the setter's notices.
Gegenproben: the stock image's setter, reset and loader send nothing; amps, dynamics and a distortion without auto gain get nothing.
Not covered: the DSPs themselves, the boot's order, saving the setting, the unit (muetze's test).
Checked 2026-12-13."""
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
import floor_setting_ids as ids  # noqa: E402
import patch_dist as pd  # noqa: E402
import patch_floor_auto_gain as fa  # noqa: E402
import patch_floor_inst_level as il  # noqa: E402
import patch_floor_mirror as fm  # noqa: E402
import pmap  # noqa: E402
from test_floor_menu import hx_pages, limits, value_text  # noqa: E402
from test_floor_mirror import machine  # noqa: E402

pytestmark = pytest.mark.firmware
NO_AUTO = 'HD2_DistObsidian7000Mono'
MODEL, SETTER, RESET = (va for va, *_ in fa.JUMPS)
STORE, CTX_PTR = 0x284e80ac, 0x282c69b0
CTX, TABLES, PCTX, DESC, VALUE, OUT, INST, NODES = (0x29f00000 + 0x1000 * i for i in range(8))
LOCK, UNLOCK, SEND, NOTICE = 0x2811d67c, 0x2811d750, 0x281167bc, 0x2813b360
ON, OFF = 1, 0
_, CONTAINER, BIT, _ = ids.field('auto_gain.switch')
GET = 0x28150828


class Image:
    def __init__(self, data):
        self.e0, self.e3, e4 = (kp.get_entry_swapped(data, i) for i in (0, 4, 5))
        self.fw = pd.Fw(self.e3, struct.unpack('<%dI' % (len(e4) // 4), e4))
        self.models = {m['name']: m for m in self.fw.e3['models']}

    def rows(self, name):
        """(Table 2's three counts, Table 1's cost) of a model."""
        f, t1, n1, t2, n2 = pd.e0_tables(self.e0)
        u, i = struct.unpack_from, self.models[name]['words'][2]
        c = [u('<3I', self.e0, f(t2 + 44 * k + 24, 12)) for k in range(n2) if u('<I', self.e0, f(t2 + 44 * k))[0] == i]
        k = [u('<I', self.e0, f(t1 + 12 * k + 8))[0] for k in range(n1) if u('<I', self.e0, f(t1 + 12 * k))[0] == i]
        return c, k


@pytest.fixture(scope='module')
def images(tmp_path_factory):
    """(stock, dist_mix, dist_mix + auto_gain)"""
    stock = os.environ.get('HELIX_FLOOR_HXF')
    if not stock or not os.path.exists(stock) or not os.path.exists(m4asm.CLANG):
        pytest.skip('HELIX_FLOOR_HXF not set or no clang')
    out, argv = [stock], sys.argv
    for names in ('dist_mix', 'dist_mix,auto_gain'):
        out.append(str(tmp_path_factory.mktemp('floor') / 'out.hxf'))
        sys.argv = ['floor_overlay.py', stock, '-o', out[-1], '--features', names]
        try:
            fo.main()
        finally:
            sys.argv = argv
    return [Image(kp.load_l6ia_from_any(p)[0]) for p in out]


def auto_models(image):
    return [n for n, m in image.models.items() if m['params'] and m['params'][-1]['name'] == pd.AG_PARAM]


def test_needs_dist_mix(images):
    data = kp.load_l6ia_from_any(os.environ['HELIX_FLOOR_HXF'])[0]
    with pytest.raises(SystemExit, match='feature dist_mix'):
        fa.patch(data, log=lambda *_: None)


def test_models(images):
    """The hidden parameter is all that is new in a block's model; the counts a preset and the knobs go by do not move."""
    stock, plain, new = images
    names = auto_models(new)
    assert len(names) == 57 and set(names) == set(pd.MIX_DELTAS) and NO_AUTO not in names
    assert not any(p['name'] == pd.AG_PARAM for m in stock.models.values() for p in m['params'])
    key = ('name', 'type', 'slot', 'min', 'max', 'default', 'displayName', 'displayNameShort', 'meta')
    for n in plain.models:
        a, b = plain.models[n], new.models[n]
        pa, pb = ([{k: repr(p[k]) for k in key} for p in m['params']] for m in (a, b))     # repr: list ranges are NaN as floats
        (ca, ka), (cb, kb) = plain.rows(n), new.rows(n)
        assert ka == kb
        if n not in names:
            assert pa == pb and ca == cb and a['words'][6:10] == b['words'][6:10], n
            continue
        assert pb[:-1] == pa and [b['params'][-1][k] for k in key[1:6]] == [3, pd.AG_SLOT, 0.0, 1.0, 0.0], n
        assert a['words'][6] == b['words'][6]                       # no state
        assert [(x, y, z + 1) for x, y, z in ca] == cb, n
        meta = {k: v for _, k, _, _, v in b['meta_recs']}
        shown = str(sum(p['slot'] < 10000 for p in b['params']))
        assert meta['displayParamCount'] == meta['presetParamCount'] == shown == str(cb[0][0]), n
        assert {k: v for _, k, _, _, v in a['meta_recs']}.items() <= meta.items()


def test_mixers(images, monkeypatch):
    """1.0 is the setting On and 0.0 Off, at every gain, Mix and Freq tried; only the wet gain reads it."""
    _, plain, new = images
    for n in auto_models(new):
        ra, rb = (pmap.model_report(i.fw, i.models[n]) for i in (plain, new))
        pa, pb = ({(tuple(w['path']), w['pid']): w['expr'] for w in r['writes']} for r in (ra, rb))
        assert set(pa) == set(pb) and pb, n
        knobs = {p['slot']: p['default'] for p in ra['params']}
        mixer = [k for k in pa if pd.AG_KEY in recv(pa[k], [])]
        assert len(mixer) == 1 and not any(pd.AG_KEY in recv(e, []) for e in pb.values()), n
        mine = [p for p in plain.models[n]['params'] if p['slot'] not in {q['slot'] for q in images[0].models[n]['params']}]
        freq, mix = mine[0]['slot'], mine[-1]['slot']
        gain = pd.plan_model(images[0].fw, images[0].models[n])['gain']
        changed = 0
        for g in (0.0, 0.3, 1.0):
            for m in (0.25, 0.5, 1.0):
                for f in (pd.FREQ_OFF, 200.0):
                    kn = {**knobs, gain: g, mix: m, freq: f}
                    got = {}
                    for on in (0.0, 1.0):
                        monkeypatch.setitem(pmap.POSTED, pd.AG_KEY, 1.0 - on)     # plain: 0.0 is On
                        want = {k: pmap.evaluate(e, kn) for k, e in pa.items()}
                        got[on] = {k: pmap.evaluate(e, {**kn, pd.AG_SLOT: on}) for k, e in pb.items()}
                        assert repr(got[on]) == repr({k: want[k] for k in got[on]}), (n, g, m, f, on)
                    assert {k for k in pb if repr(got[0.0][k]) != repr(got[1.0][k])} <= set(mixer), (n, g, m, f)
                    changed += got[0.0][mixer[0]] != got[1.0][mixer[0]]
        assert changed, n                                           # the switch does something in every model


def recv(e, acc):
    if isinstance(e, dict):
        if e.get('op') == '0x2':
            acc.append(tuple(e.get('data') or []))
        for v in e.values():
            recv(v, acc)
    return acc


class Unit:
    """The emulated M4 with a DSP model: blocks whose parameters come from the image's Entry 4."""

    def __init__(self, m4emu, image, model=True):
        self.image, self.m = image, machine(m4emu, image.e0)
        m, self.loaded, self.events = self.m, {}, []
        assert struct.unpack_from('<I', image.e0, fm.offset(image.e0, 0x28125fa0, 4))[0] == CTX_PTR
        if model:
            m.u32(CTX_PTR, CTX)
            m.u32(CTX + 4, TABLES)
            m.u32(CTX + 0xc, PCTX)
        e3 = image.e3
        self.by_id = {x['words'][2]: x for x in image.models.values()}

        def returns(v):
            return lambda m: m.reg('r0', v)

        def load(m):                                            # (ctx, instance, model, &index, 0)
            self.loaded[m.reg('r1')] = m.reg('r2')
            m.u32(m.reg('r3'), 0)
            m.reg('r0', 0)

        def child(m):                                           # (ctx, instance, name, &its instance)
            m.u32(m.reg('r3'), m.reg('r1') + 0x100)
            m.reg('r0', 0)

        def params(inst):
            x = self.by_id.get(self.loaded.get(inst))
            return (0, 0) if x is None else (x['words'][7], x['words'][11])

        def param_at(m):                                        # (ctx, instance, out, index)
            n, at = params(m.reg('r1'))
            i = m.reg('r3')
            assert i < n
            m.write(m.reg('r2'), e3[at + 32 * i: at + 32 * i + 32])
            m.reg('r0', 0)

        def send(m):
            t, v = m.read(m.reg('r3'), 1)[0], m.u32(m.reg('r3') + 4)
            self.events.append(('send', m.reg('r1'), m.reg('r2'), t, v))
            m.reg('r0', 0)

        def note(what):
            return lambda m: (self.events.append((what,)), m.reg('r0', 0))
        for fn, h in ((0x100106b8, returns(1)), (0x28116754, load), (0x281167ac, returns(0)), (0x28116718, child),
                      (0x28116768, lambda m: (m.u32(m.reg('r3'), 0x77), m.reg('r0', 0))),
                      (0x2811672c, lambda m: m.reg('r0', params(m.reg('r1'))[0])), (0x28116734, param_at), (SEND, send),
                      (0x28134fb4, returns(0)), (0x28135080, returns(0)), (LOCK, note('lock')), (UNLOCK, note('unlock')),
                      (NOTICE, note('notice')), (0x10089148, None), (0x10089168, None), (0x2809300c, returns(0)),
                      (0x2808c280, None)):
            m.stub(fn, h)
        assert m.call(RESET) == 0                               # the boot fills the store with the defaults
        self.events.clear()

    def setting(self, value, sid=fa.ID):
        self.m.write(VALUE, struct.pack('<2I', 2, value))
        return self.m.call(SETTER, CTX, sid, VALUE, 1)

    def value(self):
        self.m.call(GET, fa.ID, VALUE)
        return self.m.u32(VALUE + 4)

    def insert(self, handle, name, listed=True):
        """The firmware's loader puts model name into block handle's node -> what went to its distortion's parameters."""
        node, inst = NODES + 0x1000 * handle, INST + 0x200 * handle
        m = self.m
        m.write(node, bytes(0x1000))
        m.write(node, struct.pack('<I2B', handle, 1, 1))
        m.u32(inst, inst)
        m.u32(node + 0x30, inst)
        if listed:
            m.u32(TABLES + 0x24 + 4 * handle, node)
        m.write(DESC, struct.pack('<3I', 1, self.image.models[name]['words'][2], 0xffffffff))
        self.events.clear()
        assert m.call(MODEL, CTX, node, DESC) == 0
        assert m.u32(node + 0x54) == self.image.models[name]['words'][2]
        return self.hidden()

    def hidden(self):
        out = [e[1:] for e in self.events if e[0] == 'send' and e[2] == pd.AG_SLOT]
        self.events.clear()
        return out


F1 = 0x3f800000
TEEMAH, KILLER, AMP, COMP = 'HD2_DistTeemahMono', pd.KILLER_Z, 'HD2_AmpBritPlexiNrm', 'HD2_CompressorLAStudioCompMono'


def inst(handle):
    return INST + 0x200 * handle + 0x100


def test_new_block_starts_at_its_gain():
    """The mixer's init value, heard until a knob moves: 0 dB with the setting (Off by default, as on the HX Stomp), -D
    without it (always on)."""
    plan = dict(delta=[8.0] * 9, gain_default=0.5)
    wet = {always: struct.unpack('<f', struct.pack('<I', pd.mix_init(dict(plan, ag_off_1=always))[0][1]))[0]
           for always in (True, False)}
    assert wet == {True: -8.0, False: 0.0}


def test_settings_page(m4emu, images):
    """The setting as the unit shows it: its place, limits, default, label and text, by the firmware's own functions."""
    stock, _, new = images
    a, m = machine(m4emu, stock.e0), machine(m4emu, new.e0)
    assert hx_pages(a) == [] and hx_pages(m) == [[fa.ID]]
    assert limits(m, fa.ID) == (0, [2, 2, 2, 2], (0, 0, 1, 0))      # 0 of 0..1, default 0: Off
    assert (value_text(m, fa.ID, ON), value_text(m, fa.ID, OFF), value_text(m, fa.ID, OFF, 3)) == (b'On', b'Off', b'Of')
    m.call(0x28094020, fa.ID, OUT, 28)
    assert m.read(OUT, 28).split(b'\0')[0] == fa.LABEL
    assert value_text(a, 27, 0) != value_text(a, 27, 1)             # Preset Numbering: the stock texts still come
    for sid in (27, 65, 73, 103, 104):
        assert [value_text(m, sid, v) for v in (0, 1)] == [value_text(a, sid, v) for v in (0, 1)]


def test_what_a_unit_has_saved(m4emu, images):
    """A record no build with the setting wrote reads as Off: the stock's own defaults, another feature's bits in the container, and
    ID 118, the setting until 2026-12-28, whatever it holds."""
    u = Unit(m4emu, images[2])
    assert u.value() == OFF and u.m.u32(STORE + 40 * 118 + 12) == 1 and u.m.u32(STORE + 40 * 130 + 12) == 8
    u.setting(1, sid=118)
    u.setting(~(1 << BIT) & 0xffffffff, sid=CONTAINER)
    assert u.value() == OFF and u.insert(3, TEEMAH) == []


def test_the_whole_record(m4emu, images):
    """The boot and a restore over USB write the container: On and Off reach the blocks as from the page."""
    u = Unit(m4emu, images[2])
    u.insert(4, TEEMAH)
    for raw, f in ((1 << BIT, F1), (0, 0)):
        assert u.setting(raw, sid=CONTAINER) == 0 and u.value() == raw >> BIT
        assert u.hidden() == [(inst(4), pd.AG_SLOT, 3, f)]


def test_insert_follows_the_setting(m4emu, images):
    u = Unit(m4emu, images[2])
    for name in (TEEMAH, KILLER, AMP, COMP, NO_AUTO):
        assert u.insert(3, name) == []                                  # Off: the model's default
    u.setting(ON)
    for name in auto_models(images[2]):
        assert u.insert(5, name) == [(inst(5), pd.AG_SLOT, 3, F1)], name
    for name in (AMP, COMP, NO_AUTO):
        assert u.insert(3, name) == [], name
    n = len(images[2].models[TEEMAH]['params'])
    u.insert(5, TEEMAH)
    assert u.m.u32(NODES + 0x5000 + 0x5c) == u.m.u32(NODES + 0x5000 + 0x64) == n - 1    # the block holds the shown knobs only


def test_setting_reaches_every_block(m4emu, images):
    """On and Off go to every distortion of both DSPs' handles, under the model's lock, after the stock setter's own notice; the
    reset of all settings brings Off back; another setting, or the same value again, sends nothing."""
    u = Unit(m4emu, images[2])
    for h, name in ((0, TEEMAH), (1, AMP), (7, KILLER), (0x2b, COMP), (0x4b, TEEMAH)):
        u.insert(h, name)
    for value, f in ((ON, F1), (OFF, 0), (ON, F1)):
        assert u.setting(value) == 0
        sent = [('send', inst(h), pd.AG_SLOT, 3, f) for h in (0, 7, 0x4b)]
        assert u.events == [('notice',), ('lock',)] + sent + [('unlock',)]
        assert u.value() == value
        u.events.clear()
        u.setting(value)
        assert u.hidden() == []
    u.setting(0, sid=73)
    assert u.hidden() == []
    assert u.m.call(RESET) == 0
    assert u.hidden() == [(inst(h), pd.AG_SLOT, 3, 0) for h in (0, 7, 0x4b)]
    assert u.value() == OFF


def test_reset_behind_instrument_level(m4emu, tmp_path):
    """With inst_level its il_reset stays the first at the reset (it knows its caller by lr) and goes on to ag_reset: every block
    gets Off."""
    stock, out, argv = os.environ.get('HELIX_FLOOR_HXF'), str(tmp_path / 'out.hxf'), sys.argv
    if not stock or not os.path.exists(stock) or not os.path.exists(m4asm.CLANG):
        pytest.skip('HELIX_FLOOR_HXF not set or no clang')
    sys.argv = ['floor_overlay.py', stock, '-o', out, '--features', 'dist_mix,auto_gain,inst_level']
    try:
        fo.main()
    finally:
        sys.argv = argv
    image = Image(kp.load_l6ia_from_any(out)[0])
    code, sym = m4asm.assemble_module(il.SRC)
    first = fm.offset(image.e0, RESET, 8)
    at = fm.offset(image.e0, struct.unpack_from('<I', image.e0, first + 4)[0] & ~1, 16)
    assert image.e0[at:at + 16] == code[sym['il_reset']:sym['il_reset'] + 16]
    u = Unit(m4emu, image)
    u.insert(4, TEEMAH)
    assert u.setting(ON) == 0 and u.hidden() == [(inst(4), pd.AG_SLOT, 3, F1)]
    assert u.m.call(RESET) == 0 and u.value() == OFF
    assert u.hidden() == [(inst(4), pd.AG_SLOT, 3, 0)]


@pytest.mark.parametrize('model', (False, True))
def test_boot(m4emu, images, model):
    """The boot reads a saved On before any block is there, with or without the DSP model's context: no lock, no send; the
    blocks loaded after it follow. Before the store is filled a block keeps the default."""
    u = Unit(m4emu, images[2], model)
    u.m.write(STORE, bytes(40 * 0x89))
    u.m.u32(CTX_PTR, CTX if model else 0)
    if model:
        assert u.insert(1, TEEMAH, listed=False) == []
    assert u.m.call(RESET) == 0 and u.setting(ON) == 0
    assert ('lock',) not in u.events and u.hidden() == []
    if model:
        assert u.insert(2, TEEMAH) == [(inst(2), pd.AG_SLOT, 3, F1)]


def test_stock_sends_nothing(m4emu, images):
    for image in images[:2]:
        u = Unit(m4emu, image)
        assert u.setting(ON) != 0 and u.setting(1 << BIT, sid=CONTAINER) == 0       # no such setting; the record alone
        assert u.insert(0, TEEMAH) == [] and u.setting(0, sid=CONTAINER) == 0 and u.hidden() == []
