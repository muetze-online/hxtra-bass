"""floor_overlay feature gate_sidechain (tools/patch_floor_sidechain.py, src/sharc/floor_gate_sc.asm) on the stock Floor base
(HELIX_FLOOR_HXF).

Two builds: gate_sidechain alone (floor_overlay.overlay, for what it changes) and click, di_blend, fx_gate, gate_sidechain through
floor_overlay's main (budget, integrity check, partition guard, packing; the code under the FX Loop gate's, its bus writer and meter
wrappers around DI Blend's). The graph: what floor_gate_sc.asm counts on in both DSPs' root graphs (Blob 0). The DSP: the built
image's own Entry 2 in ssim, our code and DI Blend's; stubbed at their stock addresses: the gate core (it hands back the key it was
given), its control function (VISA code ssim doesn't run), the bus writer and the meter (they note their call). The core's algorithm
is the stock one; tests/test_gate_sc.py runs the Stomp's wrapper.
The DSP tests run on both gates over the Unbound base too (on_unbound); where they go there: tests/test_floor_dsp_room.py.
Not covered: the UI (the knob on the Floor's screen), saving, Snapshots, the unit (Prüfliste F).
Checked 2026-12-17."""
import os
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'tools' / 'sharc'))

import block3  # noqa: E402
import floor_budget as bud  # noqa: E402
import floor_overlay as fo  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import l6ia  # noqa: E402
import m4asm  # noqa: E402
import patch_amp as pa  # noqa: E402
import patch_comp as pc  # noqa: E402
import patch_dist as pd  # noqa: E402
import patch_floor_diblend as fd  # noqa: E402
import patch_floor_gate as fg  # noqa: E402
import patch_floor_sidechain as fs  # noqa: E402
import sasm  # noqa: E402
import ssim  # noqa: E402
import visa_dis  # noqa: E402
from patch_autogain import registry_row  # noqa: E402

pytestmark = pytest.mark.firmware
QUIET = dict(log=lambda *_: None)
eb = pa.entry4_blob
WRITER, METER = 0x25e6, 0x2390
ROOTS = {0: 0xcbe, 1: 0x1fed}           # each DSP's root graph in Blob 0 (tests/test_floor_di_blend.py's test_graph)
INPUTS = {0: 'HD2_AppDSPFlow1Input', 1: 'HD2_AppDSPFlow2Input'}


def f2u(x):
    return struct.unpack('<I', struct.pack('<f', x))[0]


def u2f(u):
    return struct.unpack('<f', struct.pack('<I', u))[0]


class Image:
    def __init__(self, data):
        self.data = data
        self.entries = [data[e['payload_off']:e['payload_off'] + e['payload_len']] for e in l6ia.parse(data)]
        self.e0, self.e3, self.e4 = (kp.get_entry_swapped(data, i) for i in (0, 4, 5))
        self.info = kp.parse_entry3_full(self.e3)
        self.w4 = struct.unpack('<%dI' % (len(self.e4) // 4), self.e4)
        self.e2 = visa_dis.parse_entry2(self.entries[2])
        self.rows = {rid: registry_row(self.entries[2], rid) for rid in (fs.CORE, WRITER, METER)}

    def blob(self, name):
        return eb.blob(self.w4, kp.find_model(self.info, name)['blob_index'])

    def tables(self, name):
        """(Table 1 row: name, preset ID, cost; Table 2 counts) of a model."""
        fo_, t1, n1, t2, n2 = pd.e0_tables(self.e0)
        idx = kp.find_model(self.info, name)['words'][2]
        r1 = [struct.unpack_from('<3I', self.e0, fo_(t1 + 12 * k, 12)) for k in range(n1)
              if struct.unpack_from('<I', self.e0, fo_(t1 + 12 * k))[0] == idx]
        r2 = [struct.unpack_from('<3I', self.e0, fo_(t2 + 44 * k + 24, 12)) for k in range(n2)
              if struct.unpack_from('<I', self.e0, fo_(t2 + 44 * k))[0] == idx]
        return r1, r2


@pytest.fixture(scope='module')
def images(tmp_path_factory):
    """(stock, gate_sidechain alone, click + di_blend + fx_gate + gate_sidechain)"""
    stock = os.environ.get('HELIX_FLOOR_HXF')
    if not stock or not os.path.exists(stock) or not os.path.exists(m4asm.CLANG):
        pytest.skip('HELIX_FLOOR_HXF not set or no clang')
    base = kp.load_l6ia_from_any(stock)[0]
    alone = fo.overlay(base, ['gate_sidechain'])
    out, argv = str(tmp_path_factory.mktemp('floor') / 'out.hxf'), sys.argv
    sys.argv = ['floor_overlay.py', stock, '-o', out, '--features', 'click,di_blend,fx_gate,gate_sidechain']
    try:
        fo.main()
    finally:
        sys.argv = argv
    return Image(base), Image(alone), Image(kp.load_l6ia_from_any(out)[0])


@pytest.fixture(scope='module')
def on_unbound():
    """fx_gate + gate_sidechain over the Unbound base (HXTRA_FLOOR_BASE), whose NAM has Block 3: in the dead run of Block 2."""
    base = os.environ.get('HXTRA_FLOOR_BASE')
    if not base or not os.path.exists(base):
        pytest.skip('HXTRA_FLOOR_BASE not set')
    return Image(fo.overlay(kp.load_l6ia_from_any(base)[0], ['fx_gate', 'gate_sidechain']))


# ------------------------------------------------------------------ the image
def test_only_its_entries_change(images):
    a, b = (i.entries for i in images[:2])
    assert len(a) == len(b) and [k for k, (x, y) in enumerate(zip(a, b)) if x != y] == [0, 2, 4, 5]


def test_dsp_memory(images):
    """Entry 2 differs in our own Block 3 words and the rows' words: 0x2720 control and process, 0x25e6 and 0x2390 process."""
    (a, b), (dm, pm) = (i.e2 for i in images[:2]), fs.place()
    top = fg.place()[0]
    assert a.sw == b.sw and {k: v for k, v in b.pm.items() if not pm <= k < block3.pm_at(top)} == a.pm
    rows = images[0].rows
    new = {k for k in b.dm if a.dm.get(k) != b.dm[k]}
    want = {rows[fs.CORE][0] + 4, rows[fs.CORE][0] + 5, rows[WRITER][0] + 5, rows[METER][0] + 5}
    assert {k for k in new if not dm <= k < top} == want
    assert not {k for k in a.dm if dm <= k < top}
    for rid, k, stock, _, _ in fs.ROWS:
        assert rows[rid][1][k] == stock
        assert pm <= images[1].rows[rid][1][k] < block3.pm_at(top)


def test_block3_order(images):
    """The code right under the FX Loop gate's data, its own data right under it; none overlaps; 366 words."""
    g_dm, _ = fg.place()
    s_dm, s_pm = fs.place()
    n_dm, n_pm = fs.dsp_size()
    assert s_pm % 2 == 0 and s_pm + n_pm <= block3.pm_at(g_dm) and block3.nw(s_pm + n_pm) <= g_dm
    assert s_dm + n_dm == block3.nw(s_pm) and s_dm >= fs.floor_dsp_room.Block3.lo
    assert fs.cost() == g_dm - s_dm == 366


def test_needs(images):
    """floor_budget's numbers for the feature are the built image's (alone), the shared string copy counted once."""
    need = bud.NEEDS['gate_sidechain']
    assert need['block3'] == fs.cost()
    grown = [len(b) - len(a) for a, b in zip(*(i.entries for i in images[:2]))]
    assert (grown[2], grown[4], grown[5]) == (need['entry2'], need['meta'], need['db']), grown
    both = bud.NEEDS['di_blend']['meta'] + need['meta'] - bud.shared('meta', ['di_blend', 'gate_sidechain'])
    assert both == bud.NEEDS['di_blend']['meta'] + 616     # built: +620 (alignment); partition_guard checks the image
    room = bud.free(images[0].data, fo.BASES['stock'])
    assert not bud.check(room, list(fo.FEATURES)) and 'gate_sc' not in bud.PLANNED
    assert room['block3'] - sum(bud.NEEDS.get(n, {}).get('block3', 0) for n in fo.FEATURES) == 2_065   # 2 146 before DI Delay


@pytest.mark.parametrize('model', fs.MODELS)
def test_knob(images, model):
    """Input Sidechain after the block's own parameters: the Floor Input block's noiseGate with the Stomp's names, the Floor's
    state word."""
    old, new = (kp.find_model(i.info, model) for i in images[:2])
    n = len(old['params'])
    strip = lambda ps: [{k: v for k, v in p.items() if k != 'off'} for p in ps]   # noqa: E731 (the records move)
    assert strip(new['params'][:n]) == strip(old['params'])
    p = new['params'][n]
    assert (p['slot'], p['name'], p['displayName'], p['type'], p['min'], p['max'], p['default']) == \
        (n + 1, 'InputSidechain', 'Input Sidechain', 1, 0, 0, 0)
    assert p['meta'] == fs.META and len(new['params']) == n + 1
    assert new['words'][6] == new['words'][7] == n + 1 and new['meta'] == old['meta']
    tags = [struct.unpack_from('<I', images[1].e3, new['words'][10] + 20 * k + 4)[0] for k in range(n + 1)]
    assert tags == [fg.STATE_TAG] * (n + 1)


@pytest.mark.parametrize('model', fs.MODELS)
def test_knob_reaches_each_core(images, model):
    """The knob's input node feeds a writer to each gate core as pid 100; root default Off; the stock writers stay."""
    img = images[1]
    m = kp.find_model(img.info, model)
    b, b0 = img.blob(model), eb.blob(img.w4, 0)
    pm = b[b[6]: b[6] + b[7]]
    nodes = [pm[pm[0] + 10 * k: pm[0] + 10 * k + 10] for k in range(pm[18])]
    edges = [pm[pm[4] + 4 * k: pm[4] + 4 * k + 4] for k in range(pm[20])]
    slots = [pm[pm[6] + 4 * k: pm[6] + 4 * k + 4] for k in range(pm[21])]
    knob = len(m['params'])
    ins = [s[0] for s in slots if s[2] == knob]
    assert len(ins) == 1 and nodes[ins[0]][3] == 0x0d
    cores = fs.patch_sidechain.core_slots(b0, eb.top_type(b))
    assert cores == ([3, 7] if 'Stereo' in model else [3])
    writers = {(b[pm[n[0]] + 1], pm[n[0] + 1], e[0]) for k, n in enumerate(nodes) if n[3] == 1
               for e in edges if e[1] == k and b[pm[n[0]]] == 1}
    assert {w for w in writers if w[1] == fs.SC_PID} == {(c, fs.SC_PID, ins[0]) for c in cores}
    assert {(c, pid) for c, pid, _ in writers if pid != fs.SC_PID} >= {(c, pid) for c in cores for pid in (0, 1)}
    assert pc.pmap_sizes(pm) == pm[12:18]
    assert not pa.pmap_slots_without_param(img.e4, m['blob_index'], m['params'])
    pins = [b[b[10] + 4 * k: b[10] + 4 * k + 4] for k in range(b[11])]
    root = {r[1]: b[r[2] + 1] for r in pins if b[r[0]: r[0] + 2] == [1, 0]}
    assert root[knob] == 0


@pytest.mark.parametrize('model', fs.MODELS)
def test_entry0(images, model):
    """Table 2 counts +1, Table 1 cost + 10 a core, in both builds (the full one with click's moved tables)."""
    n = len(kp.find_model(images[0].info, model)['params'])
    rise = fs.SC_COST * (2 if 'Stereo' in model else 1)
    (r1, ), (r2, ) = images[0].tables(model)
    assert r2 == (n,) * 3
    for img in images[1:]:
        (s1, ), (s2, ) = img.tables(model)
        assert s2 == (n + 1,) * 3 and s1 == (r1[0], r1[1], r1[2] + rise)


def test_other_models_unchanged(images):
    """Every other model, Blob 0 and the slot lists as stock."""
    a, b = images[:2]
    keep = lambda img: [pc.models_view({'models': [m]}) for m in img.info['models'] if m['name'] not in fs.MODELS]  # noqa: E731
    assert keep(a) == keep(b)
    assert pc.slot_lists(a.e3) == pc.slot_lists(b.e3)
    assert eb.blob(a.w4, 0) == eb.blob(b.w4, 0)


def test_refuses_a_second_run(images):
    with pytest.raises(SystemExit, match='overlaps|word'):
        fs.patch(images[1].data, **QUIET)


# ------------------------------------------------------------------ the graph
def flat_root(b0, at):
    """A root graph's primitives in record order: (top-level record, its type), primitive, init values."""
    def flat(rec, top):
        ini = [b0[rec[12] + 2 * k + 1] for k in range(rec[11])] if rec[11] else []
        if rec[6] >= 0x600000 and rec[6] >> 20 == 6:
            h = b0[b0[0x10] + (rec[6] - 0x600000) * 7:][:7]
            for k in range(h[2]):
                yield from flat(b0[h[3] + 20 * k:h[3] + 20 * k + 20], top)
        elif rec[6]:
            yield top, rec[6], ini
    out, k = [], 0
    while b0[at + 20 * k] == k:
        rec = b0[at + 20 * k:at + 20 * k + 20]
        out += flat(rec, (k, rec[6]))
        k += 1
    return out


def test_graph(images):
    """What floor_gate_sc.asm counts on, in each DSP's root graph: its arm bus is written once (DSP 0 bus 8, DSP 1 bus 7; DSP 1
    writes no bus 8), and the next METERS[dsp] meters are those of the composite right after it, the DSP's Input model's (DSP 0:
    Flow1Input, two; DSP 1: Flow2Input, four), with no gate core between; on DSP 0 its bus 7 writer comes before bus 8, no meter
    between. The Input models' own meters are as many."""
    img = images[1]
    b0 = eb.blob(img.w4, 0)
    for dsp, at in ROOTS.items():
        g = flat_root(b0, at)
        top = eb.top_type(img.blob(INPUTS[dsp]))
        mem = [m['type_id'] for m in eb.parse_composite(b0, top)['members']]
        assert mem.count(METER) == fs.METERS[dsp] and mem.count(0x600014) == 1
        writes = {bus: [i for i, (_, r, ini) in enumerate(g) if r == WRITER and ini[:1] == [bus]] for bus in (7, 8)}
        arm = writes[fs.ARM[dsp]]
        assert len(arm) == 1
        meters = [i for i, (_, r, _) in enumerate(g) if r == METER and i > arm[0]][:fs.METERS[dsp]]
        k = g[arm[0]][0][0]
        (rec, ), = {g[i][0] for i in meters},
        assert rec[1] == top and k < rec[0] <= k + 2, (dsp, k, rec)
        assert not [1 for _, r, _ in g[arm[0] + 1:meters[-1]] if r == fs.CORE]
        if dsp == 0:
            (b7, ), (b8, ) = writes[7], writes[8]
            assert b7 < b8 and not [1 for _, r, _ in g[b7:b8] if r == METER]
        else:
            assert writes[8] == []


def test_input_blocks_and_bus_writers():
    """Input Sidechain's other assumptions, on the stock image's models: the Input blocks are only these two models; the bus
    writer's blocks are the root graphs, Send, FX Loop and Output (their buses are the Sends' 0..3, not 7 or 8: INFERRED)."""
    stock = os.environ.get('HELIX_FLOOR_HXF')
    if not stock or not os.path.exists(stock):
        pytest.skip('HELIX_FLOOR_HXF not set')
    img = Image(kp.load_l6ia_from_any(stock)[0])
    b0 = eb.blob(img.w4, 0)
    has = {}
    for m in img.info['models']:
        top = eb.top_type(img.blob(m['name']))
        if top and top >= 0x600000:
            for p in set(eb.expand_composite_primitives(b0, top)):
                has.setdefault(p, set()).add(m['name'])
    assert sorted(n for n in has[0x2720] if not n.startswith('HD2_AppDSP')) == sorted(fs.MODELS)
    assert {n for n in has[0x2720] if n.startswith('HD2_AppDSPFlow')} == set(INPUTS.values())
    assert {n.rstrip('01234_') for n in has[WRITER]} == {'HD2_AppDSP', 'HD2_SendMono', 'HD2_FXLoopMono', 'HD2_SendStereo',
                                                       'HD2_FXLoopStereo', 'HD2_AppDSPFlowOutput'}


# ------------------------------------------------------------------ the DSP
STATE, VAL, HOST, STACK = 0xd0010, 0xd0100, 0xa0000, 0xd0800
SIG, OUT, MBUF, WINST = 0xd0200, 0xd0300, 0xd0400, 0xd0500
SEEN = 0xd0600                          # stubs: control calls, pid, value; core's I1; writer calls; meter's I1
S1, S2 = 0xd1000, 0xd1008               # two cores' instances


class Dsp:
    """Entry 2 of an image as the SHARC holds it after the boot, stubs at the stock addresses our code hands on to."""

    def __init__(self, image):
        self.rows = {rid: row for rid, (_, row) in image.rows.items()}
        self.s = ssim.Sim()
        self.s.pm, self.s.dm = dict(image.e2.pm), dict(image.e2.dm)
        stock = {name: v for _, _, v, name, _ in fs.ROWS}
        self.s.load(sasm.assemble(f"""
.section pm {HOST:#x}
    CJUMP {self.rows[fs.CORE][4]:#x} (DB);
    DM(I7, M7) = R2;
    DM(I7, M7) = h1 - 1;
h1: RTS;
.section pm {stock['NEXT_CTRL_2720']:#x}
    R0 = DM({SEEN:#x});
    R0 = R0 + 1;
    DM({SEEN:#x}) = R0;
    DM({SEEN + 1:#x}) = R4;
    I4 = R8;
    R0 = DM(0, I4);
    DM({SEEN + 2:#x}) = R0;
    R0 = 0;
    I12 = DM(M7, I6);
    JUMP (M14, I12) (DB);
    NOP;
    RFRAME;
.section pm {stock['NEXT_2720']:#x}
    R3 = I1;
    DM({SEEN + 3:#x}) = R3;
    I4 = I1;
    MODIFY(I4, 16);
    I5 = I2;
    LCNTR = 16, DO fr UNTIL LCE;
      F3 = DM(I4, 1);
fr:   DM(I5, 1) = F3;
    RTS (LR);
.section pm {stock['NEXT_25E6']:#x}
    R3 = DM({SEEN + 4:#x});
    R3 = R3 + 1;
    DM({SEEN + 4:#x}) = R3;
    RTS (LR);
.section pm {stock['NEXT_2390']:#x}
    R3 = I1;
    DM({SEEN + 5:#x}) = R3;
    RTS (LR);
""", 'stubs')[0])

    def regs(self):
        u = self.s.u
        for k in range(16):
            u[k], u[0x30 + k], u[0x40 + k] = 0x300 + k, 0, 0
            u[0x20 + k] = {5: 0, 6: 1, 7: 0xffffffff}.get(k & 7, 0)
            u[0x10 + k] = 0xd0700 + k

    def kept(self, regs):
        u = self.s.u
        assert [u[r] for r in regs] == [0x300 + r for r in regs]
        assert [u[0x10 + k] for k in (3, 4, 5, 6, 7)] == [0xd0700 + k for k in (3, 4, 5, 6, 7)]
        assert [u[0x30 + k] for k in (4, 5)] == [0, 0] and u[0x24] == 0

    def writer(self, bus):
        """The mono bus writer on bus."""
        s = self.s
        self.regs()
        s.wr(WINST, bus)
        s.wr(SEEN + 4, 0)
        s.u[0x10] = WINST
        s.call(self.rows[WRITER][5])
        assert s.rd(SEEN + 4) == 1, 'the stock writer runs'
        self.kept([r for r in range(16) if r != 3])     # the stub's R3

    def meter(self, xs):
        """A meter on xs."""
        s = self.s
        self.regs()
        for k, x in enumerate(xs):
            s.wr(MBUF + k, f2u(x))
        s.wr(SEEN + 5, 0)
        s.u[0x11] = MBUF
        s.call(self.rows[METER][5])
        assert s.rd(SEEN + 5) == MBUF, 'the stock meter runs on its own I1'
        self.kept([r for r in range(16) if r != 3])
        assert [s.rd(MBUF + k) for k in range(16)] == [f2u(x) for x in xs], 'its input is left alone'

    def core(self, inst, key):
        """One call of the gate core with its signal 0.5 and its own key: the key it was given."""
        s = self.s
        self.regs()
        for k in range(16):
            s.wr(SIG + k, f2u(0.5))
            s.wr(SIG + 16 + k, f2u(key[k]))
        s.u[0x10], s.u[0x11], s.u[0x12] = inst, SIG, OUT
        s.call(self.rows[fs.CORE][5])
        assert s.rd(SEEN + 3) == SIG
        assert [s.rd(SIG + k) for k in range(16)] == [f2u(0.5)] * 16, 'the signal is left alone'
        assert [s.u[r] for r in (0, 1, 2)] == [0x300, 0x301, 0x302]
        return [round(u2f(s.rd(OUT + k)), 6) for k in range(16)]

    def ctrl(self, pid, value, inst):
        """The core's control function as the framework calls it -> did the stock one get it."""
        s = self.s
        for k, v in ((0x25, 0), (0x26, 1), (0x27, 0xffffffff), (0x2d, 1), (0x2e, 1), (0x16, STACK), (0x17, STACK), (3, 0x1234),
                     (0x15, 0x4321), (5, 0x55), (6, 0x66), (7, 0x77)):
            s.u[k] = v
        for k in range(3):
            s.wr(SEEN + k, 0)
        s.wr(VAL, value)
        s.wr(STATE, inst)
        s.u[4], s.u[8], s.u[12] = pid, VAL, STATE
        s.call(HOST)
        assert (s.u[0x16], s.u[0x17], s.u[0]) == (STACK, STACK, 0)
        assert [s.u[k] for k in (3, 0x15, 5, 6, 7)] == [0x1234, 0x4321, 0x55, 0x66, 0x77]
        calls, got, word = (s.rd(SEEN + k) for k in range(3))
        assert calls == 0 or (calls, got, word) == (1, pid, value)
        return bool(calls)

    def knob(self, on, inst=S1):
        assert not self.ctrl(fs.SC_PID, f2u(1.0) if on else 0, inst)

    def input_a(self, dsp, sides):
        """DSP dsp's root graph up to its Input A's meters: (DSP 0) bus 7 and 8 written, then the meters on sides."""
        for bus in ((7, 8) if dsp == 0 else (7,)):
            self.writer(bus)
        for xs in sides:
            self.meter(xs)


def ramp(a):
    return [a + k / 64 for k in range(16)]


def half_sum(*sides):
    return [round(sum(v) / 2, 6) for v in zip(*sides)]


@pytest.fixture(params=[1, 2, None], ids=['alone', 'full', 'on_unbound'])
def dsp(images, request):
    return Dsp(images[request.param] if request.param else request.getfixturevalue('on_unbound'))


def test_the_rows_enter_it_and_hand_on(images):
    """Alone it hands on to the stock code; in the full build the bus writer and the meter to DI Blend's wrappers: the image holds
    floor_gate_sc.asm assembled with those, and the rows enter it."""
    _, dsyms = pa.sasm.assemble(fd.dsp_asm(*fd.place()), 'floor_di_blend.asm')
    dm, pm = fs.place()
    stock = {name: v for _, _, v, name, _ in fs.ROWS}
    for img, nexts in ((images[1], stock), (images[2], dict(stock, NEXT_25E6=dsyms['ENTRY_25E6'], NEXT_2390=dsyms['ENTRY_2390']))):
        secs, syms = pa.sasm.assemble(fs.dsp_asm(dm, pm, nexts), 'floor_gate_sc.asm')
        code = next(sec for sec in secs if sec.kind == 'pm')
        assert [img.e2.pm[pm + k] for k in range(len(code.words))] == list(code.words)
        for rid, k, _, _, entry in fs.ROWS:
            assert img.rows[rid][1][k] == syms[entry]


def test_an_untracked_core_is_as_stock(dsp):
    """The Input blocks' own gate cores and any other: their own key, nothing counted."""
    dsp.input_a(0, [ramp(0.2), ramp(0.4)])
    assert dsp.core(S2, ramp(0.7)) == [round(x, 6) for x in ramp(0.7)]


@pytest.mark.parametrize('dsp_no, n', [(0, 2), (1, 4)], ids=['dsp0_input_1a', 'dsp1_input_2a'])
def test_a_sidechained_gate_takes_input_as_key(dsp, dsp_no, n):
    """DSP 0: Input 1A's two meters (L, R); DSP 1: Input 2A's four (L, link L, R, link R): half their sum is the key."""
    sides = [ramp(0.1 * (k + 1)) for k in range(n)]
    dsp.knob(True)
    dsp.input_a(dsp_no, sides)
    assert dsp.core(S1, ramp(0.9)) == pytest.approx(half_sum(*sides), abs=1e-6)
    dsp.meter(ramp(0.05))                                       # a block's meter later: not the input
    assert dsp.core(S1, ramp(0.9)) == [round(x, 6) for x in ramp(0.9)], 'no fresh capture: its own key'
    dsp.input_a(dsp_no, [ramp(0.3)] * n)
    assert dsp.core(S1, ramp(0.9)) == pytest.approx(half_sum(*[ramp(0.3)] * n), abs=1e-6)


def test_other_buses_do_not_arm(dsp):
    dsp.knob(True)
    for bus in (0, 3, 4, 6, 9):
        dsp.writer(bus)
    dsp.meter(ramp(0.2))
    dsp.meter(ramp(0.2))
    assert dsp.core(S1, ramp(0.9)) == [round(x, 6) for x in ramp(0.9)]


def test_knob_off_keeps_its_own_key(dsp):
    dsp.knob(True)
    dsp.knob(False)
    dsp.input_a(0, [ramp(0.2), ramp(0.4)])
    assert dsp.core(S1, ramp(0.9)) == [round(x, 6) for x in ramp(0.9)]


def test_each_core_its_own_knob(dsp):
    dsp.knob(True, S1)
    dsp.knob(False, S2)
    dsp.input_a(1, [ramp(0.2)] * 4)
    assert dsp.core(S2, ramp(0.9)) == [round(x, 6) for x in ramp(0.9)]
    assert dsp.core(S1, ramp(0.9)) == pytest.approx(half_sum(*[ramp(0.2)] * 4), abs=1e-6)


def test_a_noise_gate_disarms_meters_that_didnt_run(dsp):
    dsp.knob(True)
    dsp.writer(8)
    dsp.core(S1, ramp(0.9))
    dsp.meter(ramp(0.4))
    dsp.meter(ramp(0.4))
    assert dsp.core(S1, ramp(0.9)) == [round(x, 6) for x in ramp(0.9)]


def test_other_pids_go_to_the_stock_control_function(dsp):
    for pid, value in ((0, 4), (1, 7), (fs.SC_PID - 1, 9), (fs.SC_PID + 1, 3)):
        assert dsp.ctrl(pid, value, S1)


def test_di_blend_still_captures_input_1a(images):
    """In the full build DI Blend's wrappers run after ours: its capture of Input 1A is (L + R) / 2 as before."""
    dsp = Dsp(images[2])
    _, dsyms = pa.sasm.assemble(fd.dsp_asm(*fd.place()), 'floor_di_blend.asm')
    dsp.knob(True)
    dsp.input_a(0, [ramp(0.2), ramp(0.6)])
    cap = [round(u2f(dsp.s.rd(dsyms['DB_CAP'] + k)), 6) for k in range(16)]
    assert cap == pytest.approx(half_sum(ramp(0.2), ramp(0.6)), abs=1e-6)
    assert dsp.core(S1, ramp(0.9)) == pytest.approx(cap, abs=1e-6)
