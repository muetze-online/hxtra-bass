"""floor_overlay feature fx_gate (tools/patch_floor_gate.py, src/sharc/fx_gate.asm) on the stock Floor base (HELIX_FLOOR_HXF).

Two builds: fx_gate alone (floor_overlay.overlay, for what it changes) and click, di_blend, fx_gate through floor_overlay's main
(budget, integrity check, partition guard, packing; the gate between the Metronome's kernel and DI Blend's reader wrapper).
The DSP: the built image's own Entry 2 runs in ssim, our code and the stock reader (and DI Blend's wrapper around it) it hands on
to; the stock image's reader is the Gegenprobe. Stubbed: the reader's stock control function (VISA code ssim doesn't run), which
only notes what reached it. The gate's algorithm itself is tests/test_gate.py's (the same source).
The DSP tests run on both gates over the Unbound base too (on_unbound); where they go there: tests/test_floor_dsp_room.py.
Not covered: the UI (the knobs on the Floor's screen), saving, Snapshots, the unit (Prüfliste F).
Checked 2026-12-17."""
import math
import os
import random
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
import patch_floor_click as fc  # noqa: E402
import patch_floor_diblend as fd  # noqa: E402
import patch_floor_gate as fg  # noqa: E402
import patch_gate as pg  # noqa: E402
import sasm  # noqa: E402
import ssim  # noqa: E402
import visa_dis  # noqa: E402
from patch_autogain import registry_row  # noqa: E402

pytestmark = pytest.mark.firmware
QUIET = dict(log=lambda *_: None)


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
        self.row = registry_row(self.entries[2], fg.READER)

    def blob(self, name):
        return pa.entry4_blob.blob(self.w4, kp.find_model(self.info, name)['blob_index'])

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
    """(stock, fx_gate alone, click + di_blend + fx_gate)"""
    stock = os.environ.get('HELIX_FLOOR_HXF')
    if not stock or not os.path.exists(stock) or not os.path.exists(m4asm.CLANG):
        pytest.skip('HELIX_FLOOR_HXF not set or no clang')
    base = kp.load_l6ia_from_any(stock)[0]
    alone = fo.overlay(base, ['fx_gate'])
    out, argv = str(tmp_path_factory.mktemp('floor') / 'out.hxf'), sys.argv
    sys.argv = ['floor_overlay.py', stock, '-o', out, '--features', 'click,di_blend,fx_gate']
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
    """Entry 2 differs in our own Block 3 words and the reader row's control and process words."""
    (a, b), (dm, pm) = (i.e2 for i in images[:2]), fg.place()
    top = fc.place()[0]
    assert a.sw == b.sw and {k: v for k, v in b.pm.items() if not pm <= k < top} == a.pm
    at = images[0].row[0]
    new = {k for k in b.dm if a.dm.get(k) != b.dm[k]}
    assert {k for k in new if not dm <= k < block3.nw(top)} == {at + fg.ROW_CTRL, at + fg.ROW_PROC}
    assert not {k for k in a.dm if dm <= k < block3.nw(top)}
    ra, rb = images[0].row[1], images[1].row[1]
    assert (ra[fg.ROW_CTRL], ra[fg.ROW_PROC]) == (fg.STOCK_CTRL, fg.STOCK_PROC)
    assert pm <= rb[fg.ROW_PROC] < top and pm <= rb[fg.ROW_CTRL] < top
    assert ra[:4] + ra[6:] == rb[:4] + rb[6:]


def test_block3_order(images):
    """DI Blend at the top of Block 3, the Metronome right under it, the gate right under that; none overlaps."""
    d_dm, _ = fd.place()
    c_pm, c_top = fc.place()
    g_dm, g_pm = fg.place()
    n_dm, n_pm = fg.dsp_size()
    assert c_top == block3.pm_at(d_dm) and g_pm + n_pm <= c_pm and g_pm % 2 == 0
    assert g_dm + n_dm == block3.nw(g_pm) and g_dm >= fd.BLOCK3[0]
    assert fg.cost() == block3.nw(c_pm) - g_dm == 291


def test_needs(images):
    """floor_budget's numbers for the feature are the built image's (alone), the shared string copy counted once."""
    need = bud.NEEDS['fx_gate']
    assert need['block3'] == fg.cost()
    grown = [len(b) - len(a) for a, b in zip(*(i.entries for i in images[:2]))]
    assert (grown[2], grown[4], grown[5]) == (need['entry2'], need['meta'], need['db']), grown
    room = bud.free(images[0].data, fo.BASES['stock'])
    both = bud.NEEDS['di_blend']['meta'] + need['meta'] - bud.shared('meta', ['di_blend', 'fx_gate'])
    assert both == bud.NEEDS['di_blend']['meta'] + 4_736 and not bud.check(room, list(fo.FEATURES))
    assert bud.shared('meta', ['fx_gate']) == 0
    assert bud.shared('meta', ['click', 'fx_gate']) == 105_104, 'click moved the string section home: no copy'


@pytest.mark.parametrize('model', fg.MODELS)
def test_knobs(images, model):
    """Gate, Threshold, Decay after the block's own parameters, as the Floor Input block's, with the Floor's state word."""
    old, new = (kp.find_model(i.info, model) for i in images[:2])
    n = len(old['params'])
    strip = lambda ps: [{k: v for k, v in p.items() if k != 'off'} for p in ps]   # noqa: E731 (the records move)
    assert strip(new['params'][:n]) == strip(old['params'])
    assert [(p['slot'], p['name'], p['displayName'], p['type'], p['min'], p['max'], p['default']) for p in new['params'][n:]] == [
        (n + 1, 'NoiseGate', 'Gate', 1, 0, 0, 0), (n + 2, 'GateThreshold', 'Threshold', 3, -96, 0, -48),
        (n + 3, 'GateDecay', 'Decay', 3, pytest.approx(0.01), 1, pytest.approx(0.1))]
    assert new['params'][n]['meta'] == {'false': 'Off', 'true': 'On', 'displayName': 'Gate'}
    assert new['words'][6] == new['words'][7] == n + 3 and new['meta'] == old['meta']
    tags = [struct.unpack_from('<I', images[1].e3, new['words'][10] + 20 * k + 4)[0] for k in range(n + 3)]
    assert tags == [fg.STATE_TAG] * (n + 3)


@pytest.mark.parametrize('model', fg.MODELS)
def test_knobs_reach_each_reader(images, model):
    """Each knob's input node feeds a writer to each reader as pid 100..102; root defaults Off, -48 dB, 0.1 s."""
    img = images[1]
    m = kp.find_model(img.info, model)
    b, b0 = img.blob(model), pa.entry4_blob.blob(img.w4, 0)
    pm = b[b[6]: b[6] + b[7]]
    nodes = [pm[pm[0] + 10 * k: pm[0] + 10 * k + 10] for k in range(pm[18])]
    edges = [pm[pm[4] + 4 * k: pm[4] + 4 * k + 4] for k in range(pm[20])]
    slots = [pm[pm[6] + 4 * k: pm[6] + 4 * k + 4] for k in range(pm[21])]
    first = len(m['params']) - 2
    ins = [next(s[0] for s in slots if s[2] == first + k) for k in range(3)]
    assert [nodes[k][3] for k in ins] == [0x0d, 0x0a, 0x0a]
    readers = pg.reader_slots(b, b0)
    assert len(readers) == (2 if 'Stereo' in model else 1)
    got = {(b[pm[n[0]] + 1], pm[n[0] + 1], e[0]) for k, n in enumerate(nodes) if n[3] == 1
           for e in edges if e[1] == k and b[pm[n[0]]] == 1 and pm[n[0] + 1] >= pg.GATE_PID}
    assert got == {(r, pg.GATE_PID + k, ins[k]) for r in readers for k in range(3)}
    assert pc.pmap_sizes(pm) == pm[12:18]
    assert not pa.pmap_slots_without_param(img.e4, m['blob_index'], m['params'])
    pins = [b[b[10] + 4 * k: b[10] + 4 * k + 4] for k in range(b[11])]
    root = {r[1]: b[r[2] + 1] for r in pins if b[r[0]: r[0] + 2] == [1, 0]}
    assert [root[first + k] for k in range(3)] == [f2u(0.0), f2u(-48.0), f2u(0.1)]


@pytest.mark.parametrize('model', fg.MODELS)
def test_entry0(images, model):
    """Table 2 counts +3, Table 1 cost + 20 a reader, in both builds (the full one with click's moved tables)."""
    n = len(kp.find_model(images[0].info, model)['params'])
    rise = pg.GATE_COST * (2 if 'Stereo' in model else 1)
    (r1, ), (r2, ) = (x for x in images[0].tables(model))
    assert r2 == (n,) * 3
    for img in images[1:]:
        (s1, ), (s2, ) = img.tables(model)
        assert s2 == (n + 3,) * 3 and s1 == (r1[0], r1[1], r1[2] + rise)


def test_other_models_unchanged(images):
    """Every other model, Blob 0 and the slot lists as stock."""
    a, b = images[:2]
    keep = lambda img: [pc.models_view({'models': [m]}) for m in img.info['models'] if m['name'] not in fg.MODELS]  # noqa: E731
    assert keep(a) == keep(b)
    assert pc.slot_lists(a.e3) == pc.slot_lists(b.e3)
    assert pa.entry4_blob.blob(a.w4, 0) == pa.entry4_blob.blob(b.w4, 0)
    for name in fg.MODELS:
        assert len(b.blob(name)) > len(a.blob(name))


def test_refuses_a_second_run(images):
    with pytest.raises(SystemExit, match='overlaps|control function'):
        fg.patch(images[1].data, **QUIET)


# ------------------------------------------------------------------ the DSP
INST, STATE, OUT, HOST, STACK, VAL = 0xd0000, 0xd0010, 0xd0200, 0xa0000, 0xd0800, 0xd0100
SEEN = 0xd0400                          # the stub control function's calls, pid, value word
BUS_MO, RETURN_BUS = 0xe7012, 4         # the mono buses (16 words each); one a Return reads


class Dsp:
    """Entry 2 of an image as the SHARC holds it after the boot; the reader called as the graph calls it."""

    def __init__(self, image):
        self.row, self.s = image.row[1], ssim.Sim()
        self.s.pm, self.s.dm = dict(image.e2.pm), dict(image.e2.dm)
        self.s.load(sasm.assemble(f"""
.section pm {HOST:#x}
    CJUMP {self.row[fg.ROW_CTRL]:#x} (DB);
    DM(I7, M7) = R2;
    DM(I7, M7) = h1 - 1;
h1: RTS;
.section pm {fg.STOCK_CTRL:#x}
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
""", 'host')[0])
        for k in range(0x140):
            self.s.wr(BUS_MO + k, 0)

    def block(self, xs, bus=RETURN_BUS, inst=INST):
        """One call of the reader with xs on its bus -> the 16 samples it leaves; R1..R9 as before."""
        s, u = self.s, self.s.u
        for k, x in enumerate(xs):
            s.wr(BUS_MO + 16 * bus + k, f2u(x))
        for k in range(16):
            u[k], u[0x10 + k], u[0x30 + k], u[0x40 + k] = 0x300 + k, 0xd0500 + k, 0, 0
            u[0x20 + k] = {5: 0, 6: 1, 7: 0xffffffff}.get(k & 7, 0)
        u[0x10], u[0x12], u[0x42] = inst, OUT, OUT
        s.wr(inst, bus)
        s.call(self.row[fg.ROW_PROC])
        assert [u[r] for r in range(3, 10)] == [0x300 + r for r in range(3, 10)]
        return [u2f(s.rd(OUT + k)) for k in range(16)]

    def ctrl(self, pid, value, inst=INST):
        """The reader's control function as the framework calls it -> did the stock one get it."""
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

    def knobs(self, on, thr, decay, inst=INST):
        assert not any([self.ctrl(pg.GATE_PID, int(on), inst), self.ctrl(pg.GATE_PID + 1, f2u(thr), inst),
                        self.ctrl(pg.GATE_PID + 2, f2u(decay), inst)])


def db(xs):
    return 20 * math.log10(math.sqrt(sum(x * x for x in xs) / len(xs)) + 1e-12)


def hiss(rng, level=0.01):
    return [rng.uniform(-level, level) for _ in range(16)]


def tone(k, level=0.3):
    return [level * math.sin(2 * math.pi * 110 * (16 * k + n) / 48000) for n in range(16)]


@pytest.fixture(params=[1, 2, None], ids=['alone', 'with_di_blend', 'on_unbound'])
def dsp(images, request):
    return Dsp(images[request.param] if request.param else request.getfixturevalue('on_unbound'))


def test_the_gate_wraps_what_the_row_entered(images):
    """Alone the gate runs the stock reader; with DI Blend, DI Blend's wrapper (which runs the stock one): the image holds
    fx_gate.asm assembled with that ORIG, and the row enters it."""
    _, dsyms = pa.sasm.assemble(fd.dsp_asm(*fd.place()), 'floor_di_blend.asm')
    dm, pm = fg.place()
    for img, orig in ((images[1], fg.STOCK_PROC), (images[2], dsyms['ENTRY_2618'])):
        secs, syms = pa.sasm.assemble(fg.dsp_asm(dm, pm, orig), 'fx_gate.asm')
        code = next(sec for sec in secs if sec.kind == 'pm')
        assert [img.e2.pm[pm + k] for k in range(len(code.words))] == list(code.words)
        assert (img.row[1][fg.ROW_PROC], img.row[1][fg.ROW_CTRL]) == (syms['ENTRY_2618'], syms['CTRL_2618'])
    assert registry_row(images[2].entries[2], 0x261a)[1][5] >= block3.pm_at(fd.BLOCK3[0])     # DI Blend is on there


def test_without_knobs_or_off_as_stock(images, dsp):
    """No knobs seen, or Gate Off: what the stock image's reader brings in, sample for sample."""
    ref, rng = Dsp(images[0]), random.Random(1)
    for k in range(4):
        x = hiss(rng)
        assert dsp.block(x) == ref.block(x)
    dsp.knobs(False, 0.0, 0.1)
    for k in range(4):
        x = tone(k)
        assert dsp.block(x) == ref.block(x)


def test_hiss_under_the_threshold_is_gated(dsp):
    rng = random.Random(2)
    dsp.knobs(True, -30.0, 0.1)
    out = [db(dsp.block(hiss(rng))) for _ in range(300)]          # 0.1 s
    assert out[0] > -46 and out[-1] < -100


def test_a_signal_over_the_threshold_passes(dsp):
    rng = random.Random(3)
    dsp.knobs(True, -30.0, 0.1)
    for _ in range(100):
        dsp.block(hiss(rng))
    gains = []
    for k in range(30):
        x = tone(k)
        gains.append(sum(abs(v) for v in dsp.block(x)) / sum(abs(v) for v in x))
    assert gains[0] < 0.3 and gains[6] > 0.8 and gains[-1] == pytest.approx(1.0, abs=1e-4)


def test_each_reader_its_own_knobs(dsp):
    """Two readers (a stereo block's sides, or two blocks): one gated, the other not."""
    rng = random.Random(5)
    dsp.knobs(True, -30.0, 0.1, inst=INST)
    dsp.knobs(False, -30.0, 0.1, inst=INST + 8)
    for _ in range(300):
        a, b = dsp.block(hiss(rng), RETURN_BUS, INST), dsp.block(hiss(rng), RETURN_BUS + 1, INST + 8)
    assert db(a) < -100 and db(b) > -46


def test_other_pids_go_to_the_stock_control_function(dsp):
    for pid, value in ((1, 4), (pg.GATE_PID - 1, 7), (pg.GATE_PID + 3, 9)):
        assert dsp.ctrl(pid, value)
