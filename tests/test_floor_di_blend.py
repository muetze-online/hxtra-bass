"""floor_overlay feature di_blend (tools/patch_floor_diblend.py, src/sharc/floor_di_blend.asm, src/m4/floor/floor_di_blend.s) on the
stock Floor base (HELIX_FLOOR_HXF), built through floor_overlay's main.

The DSP: the built image's own Entry 2 runs in ssim, our code and the stock bus writer, meter and bus readers it hands on to; the
same calls on the stock image are the Gegenprobe (registers, memory and sound differ by the DI alone). Stubbed: the Level gain's
stock control function (VISA code ssim doesn't run), which only notes what reached it.
The M4: the built image's own Entry 0 runs in the emulator, our code and the firmware's value setter, target setter, defaults,
node search, Model Info Table and preset entry. Stubbed: the parameter functions under the model (they answer from the image's
Entry 4), locks, log, the preset entry's two callees (they go straight on to the firmware's target and value setters).
End to end: the codes the M4 sends set the bus gains of the DSP.
Not covered: the graph itself (its order is checked in the data), the UI, saving, Snapshots, the unit (muetze's test).
Checked 2026-12-13."""
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for d in ('tools', 'tools/sharc'):
    sys.path.insert(0, str(ROOT / d))
import e2_compact  # noqa: E402
import entry4_blob as eb  # noqa: E402
import floor_budget as bud  # noqa: E402
import floor_overlay as fo  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import m4asm  # noqa: E402
import patch_diblend  # noqa: E402
import patch_dist as pd  # noqa: E402
import patch_floor_diblend as fd  # noqa: E402
import sasm  # noqa: E402
import ssim  # noqa: E402
import visa_dis  # noqa: E402
from floor_images import archives, machine  # noqa: E402
from patch_autogain import registry_row  # noqa: E402

pytestmark = pytest.mark.firmware


def f2u(x):
    return struct.unpack('<I', struct.pack('<f', x))[0]


def u2f(u):
    return struct.unpack('<f', struct.pack('<I', u))[0]


class Image:
    def __init__(self, data):
        self.data = data
        self.entries = [data[e['payload_off']:e['payload_off'] + e['payload_len']] for e in fd.l6ia.parse(data)]
        self.e0, self.e3, e4 = (kp.get_entry_swapped(data, i) for i in (0, 4, 5))
        self.words = struct.unpack('<%dI' % (len(e4) // 4), e4)
        self.e2 = visa_dis.parse_entry2(self.entries[2])
        self.rows = {rid: registry_row(self.entries[2], rid)[1] for rid, *_ in fd.ROWS}
        self.model = kp.find_model(kp.parse_entry3_full(self.e3), fd.MODEL)


@pytest.fixture(scope='module')
def images(tmp_path_factory):
    """(stock, di_blend)"""
    return [Image(data) for data in archives(tmp_path_factory, ['di_blend']).values()]


# ------------------------------------------------------------------ the image
def test_only_its_entries_change(images):
    a, b = (i.entries for i in images)
    assert len(a) == len(b) and [k for k, (x, y) in enumerate(zip(a, b)) if x != y] == [0, 2, 4]


def test_dsp_memory(images):
    """Entry 2 differs in our own Block 3 words, one word of each registry row and DI Delay's ring (zero-filled in DDR2, which
    visa_dis counts as VISA code space: two short words a word)."""
    a, b = (i.e2 for i in images)
    dm, pm = fd.place()
    at, n = patch_diblend.ring()
    ring = {visa_dis.DDR_VISA + 2 * (at - 0x300000) + k for k in range(2 * n)}
    assert {k: v for k, v in b.sw.items() if k not in ring} == a.sw and not ring & set(a.sw)
    assert [b.sw[k] for k in sorted(ring)] == [0] * 2 * n
    assert {k: v for k, v in b.pm.items() if k < pm} == a.pm
    rows = {registry_row(images[0].entries[2], rid)[0] + k: rid for rid, k, *_ in fd.ROWS}
    new = {k for k in b.dm if a.dm.get(k) != b.dm[k]}
    assert {k for k in new if not dm <= k < fd.BLOCK3[1]} == set(rows) and not {k for k in a.dm if dm <= k < fd.BLOCK3[1]}
    for rid, k, stock, *_ in fd.ROWS:
        ra, rb = (i.rows[rid] for i in images)
        assert ra[k] == stock and rb[k] >= pm and ra[:k] + ra[k + 1:] == rb[:k] + rb[k + 1:]


def test_needs(images):
    """floor_budget's numbers for the feature are the built image's."""
    need = bud.NEEDS['di_blend']
    assert need['block3'] == fd.cost() and need['m4'] == len(m4asm.assemble_module(fd.SRC)[0])
    grown = [len(b) - len(a) for a, b in zip(*(i.entries for i in images))]
    assert grown[2] == need['entry2'] and 0 <= need['meta'] - grown[4] < 8, grown


def test_knob(images):
    """The Output model's third and fourth parameters are the HX Stomp's knobs under their names, the block shows and saves them,
    all else as stock."""
    stock, new = (i.model for i in images)
    par = [(p['slot'], p['name'], p['displayName'], p['min'], p['max'], p['default']) for p in new['params']]
    old = [(p['slot'], p['name'], p['displayName'], p['min'], p['max'], p['default']) for p in stock['params']]
    knob = (4, patch_diblend.KNOB_NAME, patch_diblend.KNOB_LABEL, -120.0, 12.0, -120.0)
    delay = (5, patch_diblend.DELAY_NAME, patch_diblend.DELAY_LABEL, 0.0, 20.0, 0.0)
    assert repr(par) == repr(old[:2] + [knob, delay] + old[2:]) and [p[1] for p in old[:3]] == ['pan', 'gain', 'select']
    assert {**stock['meta'], 'displayParamCount': '4', 'presetParamCount': '4'} == new['meta']
    ms, mn = ({m['name']: (m['words'][2], repr([{**p, 'off': 0} for p in m['params']]), m['meta']) for m in kp.parse_entry3_full(i.e3)['models']} for i in images)
    assert [n for n in ms if ms[n] != mn[n]] == [fd.MODEL] and list(ms) == list(mn)

    def counts(i):
        f, _, _, t2, n2 = pd.e0_tables(i.e0)
        return [struct.unpack_from('<3I', i.e0, f(t2 + 44 * k + 24, 12)) for k in range(n2)
                if struct.unpack_from('<I', i.e0, f(t2 + 44 * k))[0] == i.model['words'][2]]
    assert [counts(i) for i in images] == [[(2, 2, 4)], [(4, 4, 6)]]


def test_delay_shows_as_the_stomps(images):
    """DI Delay's meta: the HX Stomp's names, tenths, units 0xFFFF1063 (the Floor's formatter writes " ms" for it, 0x28123884);
    Glitz's Predelay, its source, keeps its own."""
    i = images[1]
    e3 = i.e3
    S = fd.patch_comp.e3_strings(e3)[3]
    R = {v: k for k, v in S.items()}

    def meta(model, name):
        m = kp.find_model(kp.parse_entry3_full(e3), model)
        k = [p['name'] for p in m['params']].index(name)
        prec = struct.unpack_from('<8I', e3, m['words'][11] + 32 * k)
        return {R[a]: (c if R[a] == 'units' and c >> 16 == 0xffff else R.get(c)) for a, _, c in
                (struct.unpack_from('<3I', e3, prec[1] + 12 * j) for j in range(prec[0]))}
    assert meta(fd.MODEL, patch_diblend.DELAY_NAME) == {'units': 0xFFFF1063, 'displayType': 'tenths', 'displayName': 'DI Delay',
                                                       'displayNameShort': 'DI Dly'}
    assert meta('HD2_ReverbGlitzMono', 'Predelay') == {'units': 'sec', 'displayType': 'time', 'displayName': 'Predelay',
                                                      'displayNameShort': 'Predly'}
    m = kp.find_model(kp.parse_entry3_full(e3), fd.MODEL)
    states = [(R[w[2]], w[4]) for w in (struct.unpack_from('<5I', e3, m['words'][10] + 20 * k) for k in range(m['words'][6]))]
    assert states[3:] == [('DIBlendState', 3), ('DIDelayState', 4)]


def test_graph(images):
    """What floor_di_blend.asm counts on: in DSP 0's root graph the bus 8 writer runs once, the next two meters are Input 1A's (in the
    composite right after it, 0x600002) with no bus reader between, and each bus a target can take is read there once; DSP 1 has no
    bus 8 writer."""
    b0 = eb.blob(images[1].words, 0)

    def flat(rec, top):
        ini = [b0[rec[12] + 2 * k + 1] for k in range(rec[11])] if rec[11] else []
        if rec[6] >> 20 == 6 and rec[6] >= 0x600000:
            h = b0[b0[0x10] + (rec[6] - 0x600000) * 7:][:7]
            for k in range(h[2]):
                yield from flat(b0[h[3] + 20 * k:h[3] + 20 * k + 20], top)
        elif rec[6]:
            yield top, rec[6], ini

    def root(at):
        out, k = [], 0
        while b0[at + 20 * k] == k:
            rec = b0[at + 20 * k:at + 20 * k + 20]
            out += flat(rec, (k, rec[6]))
            k += 1
        return out
    dsp0, dsp1 = root(0xcbe), root(0x1fed)
    arm = [i for i, (_, r, ini) in enumerate(dsp0) if r == 0x25e6 and ini[:1] == [8]]
    assert len(arm) == 1 and not [1 for _, r, ini in dsp1 if r == 0x25e6 and ini[:1] == [8]]
    meters = [i for i, (_, r, _) in enumerate(dsp0) if r == 0x2390 and i > arm[0]][:2]
    top = dsp0[arm[0]][0][0]
    assert [dsp0[i][0][1] for i in meters] == [0x600002] * 2 and dsp0[meters[0]][0] == dsp0[meters[1]][0]
    assert not [1 for t, r, _ in dsp0[arm[0] + 1:meters[1]] if r in (0x261a, 0x2618)] and dsp0[meters[0]][0][0] == top + 2
    for rid, n in ((0x261a, fd_equ('STEREO')), (0x2618, fd_equ('MONO'))):
        at = [(ini[0], i) for i, (_, r, ini) in enumerate(dsp0) if r == rid and ini and ini[0] < n]
        assert sorted(b for b, _ in at) == list(range(n)) and min(i for _, i in at) > meters[1], (hex(rid), at)
    # an arm nobody took is dropped by the first bus a DI goes to: no meter runs between the first bus reader and that one
    readers = {(ini[0] + (10 if r == 0x2618 else 0)): i for i, (_, r, ini) in reversed(list(enumerate(dsp0)))
               if ini and (r == 0x261a and ini[0] < 10 or r == 0x2618 and ini[0] < 4)}
    for buses in TARGETS[1:]:
        span = dsp0[min(readers.values()):min(readers[b] for b in buses)]
        assert not [1 for _, r, _ in span if r == 0x2390], buses


def fd_equ(name):
    line = next(x for x in open(fd.ASM) if x.startswith(f'.equ {name},'))
    return int(line.split(',')[1].split('//')[0], 0)


# ------------------------------------------------------------------ the DSP
INST, IN, OUT, MST, HOST, STACK = 0xd0000, 0xd0100, 0xd0200, 0xd0300, 0xa0000, 0xd0800
SEEN = 0xd0400                          # the stub control function's calls, pid, value word
BUS_ST, BUS_MO = 0xe70d2, 0xe7012       # the stock buses: 32 words each, 16 words each
TARGETS = [(), (2, 3, 4, 5, 7), (0,), (1,), (0, 1), (2,), (3,), (10, 11), (12, 13), (4, 5), (7,), (8,), (9,)]
#          none  Multi: all its buses                              Send 1/2  Send 3/4
X_L = [0.5 * ((-1) ** k) * (k + 1) / 16 for k in range(16)]
X_R = [0.25 * (k % 4) for k in range(16)]
DI = [0.5 * (a + b) for a, b in zip(X_L, X_R)]


class Dsp:
    """Entry 2 of an image as the SHARC holds it after the boot; calls as the graph makes them."""

    def __init__(self, image):
        self.rows, self.s = image.rows, ssim.Sim()
        self.s.pm, self.s.dm = dict(image.e2.pm), dict(image.e2.dm)
        self.s.load(sasm.assemble(f"""
.section pm {HOST:#x}
    CJUMP {self.rows[0x80][4]:#x} (DB);
    DM(I7, M7) = R2;
    DM(I7, M7) = h1 - 1;
h1: RTS;
.section pm 0x61095d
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
        for k in range(0x140 + 0x180):
            self.s.wr(BUS_MO + k, 0)

    def registers(self, i1, i2):
        """As the graph leaves them: the instance in I0, its state in I8, input and output in I1 and I2 with their bases."""
        u = self.s.u
        for k in range(16):
            u[k], u[0x10 + k], u[0x30 + k], u[0x40 + k] = 0x300 + k, 0xd0500 + k, 0, 0
            u[0x20 + k] = {5: 0, 6: 1, 7: 0xffffffff}.get(k & 7, 0)
        u[0x10], u[0x11], u[0x12], u[0x18] = INST, i1, i2, MST
        u[0x41], u[0x42] = i1, i2
        u[ssim.U_MODE1] = ssim.CBUFEN                           # the graph calls with it set, as the Stomp's (tests/test_di_blend.py)

    def process(self, rid, bus, i1=None, i2=None):
        """One instance of a primitive -> every register after it."""
        s = self.s
        self.registers(i1 or 0xd0600, i2 or 0xd0640)
        s.wr(INST, bus)
        s.call(self.rows[rid][5])
        return list(s.u)

    def put(self, at, xs):
        for k, x in enumerate(xs):
            self.s.wr(at + k, f2u(x))

    def get(self, at, n):
        return [u2f(self.s.rd(at + k)) for k in range(n)]

    def capture(self, left=X_L, right=X_R):
        """DSP 0's root graph up to Input 1A's meters."""
        r = [self.process(0x25e6, 8, i1=IN)]
        for x in (left, right):
            self.put(IN, x)
            self.meter()
        return r

    def meter(self):
        self.s.wr(INST + 1, 0)
        self.s.wr(MST, 0), self.s.wr(MST + 1, 0), self.s.wr(MST + 2, 0)
        s = self.s
        self.registers(IN, 0xd0640)
        s.wr(INST, 1000)
        s.call(self.rows[0x2390][5])
        return list(s.u)

    def read(self, bus):
        """Bus 0..9 (stereo) or 10..13 (mono 0..3), read as the graph does -> its output words."""
        mono = bus >= 10
        n = 16 if mono else 32
        self.put(OUT, [9.0] * 40)
        self.process(0x2618 if mono else 0x261a, bus - 10 if mono else bus, i2=OUT)
        assert self.get(OUT + n, 8) == [9.0] * 8                 # nothing behind its words
        return self.get(OUT, n)

    def ctrl(self, value, pid=1):
        """The Level gain's control function -> did the stock one get it."""
        s = self.s
        for k, v in ((0x25, 0), (0x26, 1), (0x27, 0xffffffff), (0x2d, 1), (0x2e, 1), (0x16, STACK), (0x17, STACK), (3, 0x1234),
                     (0x15, 0x4321), (5, 0x55), (6, 0x66), (7, 0x77)):
            s.u[k] = v
        for k in range(3):
            s.wr(SEEN + k, 0)
        s.wr(IN, f2u(value))
        s.u[4], s.u[8], s.u[12] = pid, IN, 0xd0700
        s.call(HOST)
        assert (s.u[0x16], s.u[0x17], s.u[0]) == (STACK, STACK, 0)
        assert [s.u[k] for k in (3, 0x15, 5, 6, 7)] == [0x1234, 0x4321, 0x55, 0x66, 0x77]
        calls, got, word = (s.rd(SEEN + k) for k in range(3))
        assert calls == 0 or (calls, got, word) == (1, pid, f2u(value))
        return bool(calls)


def code(o, select, db):
    """What floor_di_blend.s sends for Output block o (0 1A, 1 1B, 2 2A, 3 2B) with that target and DI level (None: Off)."""
    return float(1 << 21 | o << 19 | select << 15 | (0 if db is None else int(100 * db + 16001.5)))


def lin(db):
    return 10 ** (db / 20)


def near(xs):
    return pytest.approx(xs, abs=2e-6)


@pytest.fixture
def dsp(images):
    return Dsp(images[1])


def test_stock_readers_run(images):
    """Gegenprobe: the stock image's writer and reader in ssim carry a signal, and never any DI."""
    d = Dsp(images[0])
    d.put(BUS_ST + 32 * 3, [0.01 * k for k in range(32)])
    d.capture()
    assert d.read(3) == near([0.01 * k for k in range(32)]) and d.read(3) == [0.0] * 32
    assert d.get(BUS_MO + 16 * 8, 16) == near([0.0] * 16)


@pytest.mark.parametrize('select', range(13))
def test_each_target(dsp, select):
    """The DI lands on the target's buses, on both sides, on top of what the bus carries, and on no other bus."""
    assert not dsp.ctrl(code(0, select, -6.0))
    dry = [0.01 * k for k in range(32)]
    for b in range(10):
        dsp.put(BUS_ST + 32 * b, dry)
    for b in range(4):
        dsp.put(BUS_MO + 16 * b, dry[:16])
    dsp.capture()
    for b in range(14):
        got = dsp.read(b)
        di = [lin(-6.0) * x for x in DI] * 2 if b in TARGETS[select] else [0.0] * 32
        assert got == near([a + x for a, x in zip(dry, di)][:len(got)]), (select, b)


def test_four_outputs_add_up(dsp):
    """1A and 2A on Multi, 1B on the 1/4" (its buses are Multi's too), 2B Off: each bus gets the sum of who feeds it."""
    levels = {0: (1, -12.0), 1: (2, 0.0), 2: (1, -20.0), 3: (7, None)}
    for o, (select, db) in levels.items():
        dsp.ctrl(code(o, select, db))
    for _ in range(2):                                          # and the same in the next block
        dsp.capture()
        for b in range(14):
            g = sum(lin(db) for s, db in levels.values() if db is not None and b in TARGETS[s])
            assert dsp.read(b)[:16] == near([g * x for x in DI]), b
    dsp.ctrl(code(0, 1, None))
    dsp.capture()
    assert dsp.read(2)[:16] == near([lin(-20.0) * x for x in DI])


def test_once_a_capture(dsp):
    """Without a new capture (DSP 1, the tuner) nothing is added, and an arm nobody took doesn't catch a later meter."""
    dsp.ctrl(code(0, 1, 0.0))
    assert dsp.read(2) == [0.0] * 32                            # none yet: the code as it boots, DSP 1 for good
    dsp.capture()
    assert dsp.read(2)[:16] == near(DI) and dsp.read(2) == [0.0] * 32
    dsp.process(0x25e6, 8, i1=IN)                               # armed, but Input 1A isn't there
    dsp.read(4)                                                 # one of Multi's: beside NAM the others stay on chip (test_graph)
    dsp.put(IN, [0.7] * 16)
    dsp.meter(), dsp.meter()
    assert dsp.read(2) == [0.0] * 32
    for bus in (0, 4, 5, 6, 7, 9, 11):
        dsp.process(0x25e6, bus, i1=IN)
        dsp.meter(), dsp.meter()
        assert dsp.read(2) == [0.0] * 32, bus


def test_off_is_the_stock(images):
    """Booted, or with every knob Off, the same calls leave the same registers and memory as the stock image's."""
    a, b = (Dsp(i) for i in images)
    for o in range(4):
        b.ctrl(code(o, 1, None))
    dm, _ = fd.place()
    for d in (a, b):
        d.put(IN, X_L)
    for rid, bus in ((0x25e6, 8), (0x25e6, 3), (0x2618, 2), (0x261a, 3), (0x261a, 11), (0x2618, 11), (0x261a, 12), (0x25e6, 12)):
        assert a.process(rid, bus, i1=IN, i2=OUT) == b.process(rid, bus, i1=IN, i2=OUT), (hex(rid), bus)
    for _ in range(3):
        assert a.meter() == b.meter()
    mine = set(range(STACK - 16, STACK + 1)) | {registry_row(images[0].entries[2], r[0])[0] + r[1] for r in fd.ROWS}
    mine |= {IN} | set(range(SEEN, SEEN + 3))
    keys = {k for k in set(a.s.dm) | set(b.s.dm) if k < dm} - mine
    assert [hex(k) for k in keys if a.s.dm.get(k, 0) != b.s.dm.get(k, 0)] == []


def test_registers_with_the_di_on(images):
    """With the DI on the registers still come back as the stock's do."""
    a, b = (Dsp(i) for i in images)
    for o in range(4):
        b.ctrl(code(o, 1, 3.0))
    for d in (a, b):
        d.put(IN, X_L)
    assert a.process(0x25e6, 8, i1=IN) == b.process(0x25e6, 8, i1=IN)
    assert a.meter() == b.meter() and a.meter() == b.meter()
    for rid, bus in ((0x261a, 2), (0x261a, 2), (0x2618, 1), (0x261a, 9), (0x261a, 7)):
        assert a.process(rid, bus, i2=OUT) == b.process(rid, bus, i2=OUT), (hex(rid), bus)


@pytest.mark.parametrize('db', [-160.0, -119.0, -60.0, -40.5, -12.34, -6.0, -0.01, 0.0, 0.01, 3.3, 12.0, 32.0, 40.0])
def test_level(dsp, db):
    dsp.ctrl(code(0, 2, db))
    dsp.capture([1.0] * 16, [1.0] * 16)
    assert dsp.read(0) == pytest.approx([lin(db)] * 32, rel=1e-5), db


def test_other_values_go_on(dsp):
    """Every value the firmware sends (a level in dB, the HX Stomp features' codes) and pid 0 and 2 reach the stock function."""
    dsp.ctrl(code(0, 1, -6.0))
    for v in (-120.0, 0.0, 20.0, 100000.0, 134000.0, 140000.0, float((1 << 21) - 1), float(1 << 23), 1e9, -float(1 << 21)):
        assert dsp.ctrl(v), v
    assert all(dsp.ctrl(code(0, 1, 0.0), pid) for pid in (0, 2))
    dsp.capture()
    assert dsp.read(2)[:16] == near([lin(-6.0) * x for x in DI])
    assert not dsp.ctrl(float(1 << 21)) and not dsp.ctrl(float((1 << 22) - 1))      # the band's ends are ours
    assert not dsp.ctrl(float(1 << 22)) and not dsp.ctrl(float((1 << 23) - 1))      # and the delay band's


# ------------------------------------------------------------------ DI Delay: the ring and the delay band
RING, RING_N = patch_diblend.ring()


def dl(o, d):
    """What floor_di_blend.s sends for Output block o's DI Delay of d samples."""
    return float(1 << 22 | o << 19 | d)


def x_block(b):
    """Block b's input: L and R ramps that differ from block to block, so a sample's place in time shows."""
    return [0.001 * (16 * b + k) for k in range(16)], [0.0005 * (k % 3) - 0.0002 * b for k in range(16)]


def delayed_run(dsp, blocks, bus=0, silent_first=False):
    """(each block's L and R half as the bus reads them, the DI as it came in, sample by sample)."""
    x, got = [], []
    for b in range(blocks):
        xl, xr = x_block(b)
        x += [0.5 * (a + c) for a, c in zip(xl, xr)]
        if silent_first:
            dsp.capture([0.0] * 16, [0.0] * 16)
        dsp.capture(xl, xr)
        out = dsp.read(bus)
        got.append((out[:16], out[16:]))
    return got, x


def late(x, d, b):
    return [x[n - d] if n >= d else 0.0 for n in range(16 * b, 16 * b + 16)]


def test_the_ring_is_the_stomps():
    """The Floor's ring: the HX Stomp's address, size and DL_MAX (patch_floor_diblend checks the source), a whole number of blocks
    from Heap 6's end (moved by patch_dist.FLOOR_E2) to Heap c."""
    eq = fd.ring_equs()
    assert (eq['DB_RING'], eq['RING_N']) == (RING, RING_N) and eq['DL_MAX'] == 20 * 48
    assert RING_N % 16 == 0 and RING_N >= eq['DL_MAX'] + 16
    assert pd.FLOOR_E2[43536][1] < RING and RING + RING_N <= 0x328000
    assert all(fd_equ(k) == v for k, v in eq.items())


def test_the_ring_is_zero_filled(images):
    blocks = [b[:3] for b in e2_compact.blocks(images[1].entries[2])[1] if b[2] == RING]
    assert blocks == [(1, RING_N, RING)]
    assert not [b for b in e2_compact.blocks(images[0].entries[2])[1] if b[2] == RING]


@pytest.mark.parametrize('silent_first', [False, True])
@pytest.mark.parametrize('d', [0, 1, 15, 16, 17, 480, 959, 960])
def test_the_di_comes_d_samples_late(images, d, silent_first):
    """Past one turn of the ring and over its end; silent_first: two captures before an add, as the unit may capture (the Stomp's
    M12d: a ring step per capture gave D/2): the ring steps once."""
    dsp = Dsp(images[1])
    dsp.ctrl(code(1, 2, 0.0))                                   # 1B on bus 0
    dsp.ctrl(dl(1, d))
    blocks = d // 16 + 63
    got, x = delayed_run(dsp, blocks, silent_first=silent_first)
    for b in range(blocks):
        assert got[b][0] == near(late(x, d, b)) and got[b][1] == near(late(x, d, b)), (d, b)


@pytest.mark.parametrize('d', [0, 1, 17, 480, 960])
def test_off_and_on_again_plays_nothing_old(images, d):
    """Nothing is captured while every Output block is Off, and the delay ring stood still with it: up to 20 ms of what was played
    before Off came at the next On. Now a delay starts with silence, wherever in the ring it was left and also when it is left in its
    first turn; a block that stays on keeps its delay."""
    dsp = Dsp(images[1])
    for played in (70, 3, 61):
        dsp.ctrl(dl(0, d)), dsp.ctrl(code(0, 2, 0.0))
        got, x = delayed_run(dsp, played)
        for b in range(played):
            assert got[b][0] == near(late(x, d, b)) and got[b][1] == near(late(x, d, b)), (played, b)
        dsp.capture()                                           # no bus takes this one before Off
        dsp.ctrl(code(0, 2, None))
        for _ in range(2):
            dsp.capture([0.0] * 16, [0.0] * 16)
            assert dsp.read(0) == [0.0] * 32
        dsp.ctrl(code(0, 2, 0.0))
        assert dsp.read(0) == [0.0] * 32                        # On between the input and the bus
        for b in range(64):
            dsp.capture([0.0] * 16, [0.0] * 16)
            assert dsp.read(0) == [0.0] * 32, b
        dsp.ctrl(code(0, 2, None))
    dsp.ctrl(code(0, 2, 0.0)), dsp.ctrl(code(1, 3, 0.0)), dsp.ctrl(dl(1, d))
    x = []
    for b in range(70):
        xl, xr = x_block(b)
        x += [0.5 * (a + c) for a, c in zip(xl, xr)]
        dsp.capture(xl, xr)
        if b == 30:
            dsp.ctrl(code(0, 2, None))                          # 1A off, 1B on: the ring runs on
        assert dsp.read(1)[:16] == near(late(x, d, b)), b


def test_two_blocks_two_delays_on_one_bus(images):
    """1A at -6 dB 0 samples and 2A at 0 dB 100 samples late, both on Multi's bus 4: each comes at its own time."""
    dsp = Dsp(images[1])
    dsp.ctrl(code(0, 1, -6.0)), dsp.ctrl(dl(0, 0))
    dsp.ctrl(code(2, 1, 0.0)), dsp.ctrl(dl(2, 100))
    got, x = delayed_run(dsp, 12, bus=4)
    for b in range(12):
        want = [lin(-6.0) * a + c for a, c in zip(late(x, 0, b), late(x, 100, b))]
        assert got[b][0] == near(want) and got[b][1] == near(want), b


@pytest.mark.parametrize('delays, blocks', [((0,), 0), ((480,), 1), ((480, 480), 1), ((480, 0), None), ((480, 240, 100, 0), None)])
def test_the_ring_is_read_once_a_capture(images, monkeypatch, delays, blocks):
    """A Multi target's five buses take the delayed block from DB_CAP: one read of the ring a capture for blocks with one delay (DDR2
    word by word for each bus overran a DSP with two NAM blocks, 2026-12-25), none without a delay; different delays still come right."""
    dsp = Dsp(images[1])
    for o, d in enumerate(delays):
        dsp.ctrl(code(o, 1, -6.0 * o)), dsp.ctrl(dl(o, d))
    reads, rd, x = [], ssim.Sim.rd, []
    monkeypatch.setattr(ssim.Sim, 'rd', lambda self, a: (reads.append(a) if RING <= a < RING + RING_N else None, rd(self, a))[1])
    for b in range(70):
        xl, xr = x_block(b)
        x += [0.5 * (a + c) for a, c in zip(xl, xr)]
        dsp.capture(xl, xr)
        reads.clear()
        want = [sum(lin(-6.0 * o) * late(x, d, b)[k] for o, d in enumerate(delays)) for k in range(16)]
        for bus in TARGETS[1]:
            got = dsp.read(bus)
            assert got[:16] == near(want) and got[16:] == near(want), (b, bus)
        assert blocks is None or len(reads) == 16 * blocks


def test_a_delay_turned_between_two_buses(images):
    """The held block follows the knob: the second bus gets the new delay, and back."""
    dsp = Dsp(images[1])
    dsp.ctrl(code(0, 1, 0.0))
    x = []
    for b in range(12):
        xl, xr = x_block(b)
        x += [0.5 * (a + c) for a, c in zip(xl, xr)]
        dsp.capture(xl, xr)
        for bus, d in zip(TARGETS[1], (33, 0, 100, 100, 5)):
            dsp.ctrl(dl(0, d))
            assert dsp.read(bus)[:16] == near(late(x, d, b)), (b, d)


def test_mono_buses_delay_too(images):
    dsp = Dsp(images[1])
    dsp.ctrl(code(3, 7, 0.0)), dsp.ctrl(dl(3, 33))               # 2B on Send 1/2: mono 0 and 1
    for b in range(6):
        xl, xr = x_block(b)
        dsp.capture(xl, xr)
        for bus in (10, 11, 12):
            got = dsp.read(bus)
            if bus < 12:
                assert got == near(late([0.5 * (a + c) for k in range(b + 1) for a, c in zip(*x_block(k))], 33, b)), (b, bus)
            else:
                assert got == [0.0] * 16


def f32(x):
    return struct.unpack('<f', struct.pack('<f', x))[0]


def test_zero_delay_is_the_capture_itself(images):
    """D = 0: what DI Blend added before DI Delay, bit for bit, on every target and both halves: the block's gain word times
    (L / 2 + R / 2), each step in float32, onto the bus's 0.0."""
    cap = [f32(f32(0.5 * a) + f32(0.5 * c)) for a, c in zip(X_L, X_R)]
    for select in range(1, 13):
        dsp = Dsp(images[1])
        dsp.ctrl(code(0, select, -6.0))
        g = u2f(dsp.s.rd(fd_sym(dsp, 'DB_OUT')))
        dsp.capture()
        for b in TARGETS[select]:
            assert dsp.read(b) == [f32(g * x) for x in cap] * (1 if b >= 10 else 2), (select, b)


@pytest.mark.parametrize('d, want', [(0, 0), (1, 1), (48, 48), (959, 959), (960, 960), (961, 960), (1023, 960)])
def test_the_delay_code_sets_the_delay_and_goes_no_further(dsp, d, want):
    for o in range(4):
        assert not dsp.ctrl(dl(o, d))
        assert dsp.s.rd(fd_sym(dsp, 'DB_DLY') + o) == want
    assert [dsp.s.rd(fd_sym(dsp, 'DB_OUT') + k) for k in range(8)] == [0] * 8, 'no level, no target'


def test_dsp1_never_writes_the_ring(dsp):
    """Without a capture (DSP 1, the tuner) the readers write nothing into the ring."""
    dsp.ctrl(code(0, 1, 0.0)), dsp.ctrl(dl(0, 5))
    for _ in range(3):
        for b in range(14):
            assert dsp.read(b) == [0.0] * (16 if b >= 10 else 32)
    assert not [k for k in dsp.s.dm if RING <= k < RING + RING_N] and dsp.s.rd(fd_sym(dsp, 'DB_WPOS')) == 0


def fd_sym(dsp, name):
    """A data label of floor_di_blend.asm as placed."""
    dm, pm = fd.place()
    return pa_assemble()[1][name]


def pa_assemble():
    dm, pm = fd.place()
    return fd.pa.sasm.assemble(fd.dsp_asm(dm, pm), 'floor_di_blend.asm')


@pytest.fixture(scope='module')
def image_all(images):
    """Every stock-base feature, Image F's set."""
    return Image(fo.overlay(images[0].data, ['click', 'dist_mix', 'auto_gain', 'di_blend', 'fx_gate', 'gate_sidechain',
                                             'dsp_meter', 'tap_color', 'bpm', 'tuner', 'breathing_line', 'label_color',
                                             'screen_mirror']))


@pytest.mark.parametrize('which', ['stock', 'all'])
def test_no_code_names_the_free_ddr2_the_ring_takes(images, image_all, which):
    """From Heap 6's end (as patch_dist moves it) to Heap c nothing names an address, on the stock image and with every feature
    (besides the ring's own zero fill): no LDR block, no data word, no ISA or VISA branch or immediate. Heap c starts at
    0x328000."""
    import re
    lo, hi = pd.FLOOR_E2[43536][1] + 1, 0x328000
    img = images[0] if which == 'stock' else image_all
    e2 = img.entries[2]
    assert not [b for b in e2_compact.blocks(e2)[1] if b[2] < hi and b[2] + b[1] > lo and b[:3] != (1, RING_N, RING)]
    e = visa_dis.parse_entry2(e2)
    inside = lambda v: lo <= v < hi and not (which == 'all' and RING <= v <= RING + RING_N)   # DI Delay names its ring
    assert not [a for a, w in e.dm.items() if inside(w) or inside(a)]
    num = re.compile(r'0x[0-9a-f]+', re.I)
    for a, w in e.pm.items():
        assert not any(inside(int(h, 16)) for h in num.findall(visa_dis.isa_text(w, a) or '')), hex(a)
    ring = {visa_dis.DDR_VISA + 2 * (RING - 0x300000) + k for k in range(2 * RING_N)}
    sw = {a: w for a, w in e.sw.items() if a not in ring}
    imm = set()
    for a in sorted(sw):
        if a - 1 not in sw:
            for ins in visa_dis.disasm(sw, a, a + 0x100000):
                vals = [int(h, 16) for h in num.findall(ins.text)]
                assert not any(inside(v) for v in vals), hex(ins.addr)
                imm.update(vals)
    assert hi in imm, "Heap c's start"


# ------------------------------------------------------------------ the M4
CTX_M, APPS, TABLES, SCRATCH, PCTX, VALUE, REC, DESC, ARGS = (0x29e00000 + 0x20000 * i for i in range(9))
CTX = CTX_M + 0x505c
APP, PATH = 0xb424, 0x150
LOCK, UNLOCK, SEND, SEND_N, FIND, TRIM = 0x2811d67c, 0x2811d750, 0x281167bc, 0x281167c8, 0x28116768, 0x77
GET, IO_SETUP, IO_UNLOCK, IO_NAMES, IO_RECORDS, IO_TRIM = 0x281167d0, 0x28150f48, 0x281569f8, 0x28151790, 0x284e66fc, 3    # the I/O settings' setup
SET, TARGET, INIT, ENTRY = (va for va, *_ in fd.JUMPS)
STACK_TOP = 0x28f00000
TRIM_DB = -7.5


class Unit:
    """The emulated M4 with the four Output blocks the DSP model holds: handles 0x10..0x13, instances 0x7000..; an amp block 0x20."""

    def __init__(self, m4emu, image):
        self.image, self.m, self.events = image, machine(m4emu, image.e0), []
        m, w, self.fail = self.m, image.model['words'], None
        self.trim, self.get_allowed = f2u(TRIM_DB), False       # USB Input Trim as its DSP has it; only the
                                                                # firmware's setup may ask: at a preset load it hung a unit
        self.setting(TRIM_DB, 3)
        m.u32(CTX_M + 0x505c, APPS)
        m.u32(CTX + 4, TABLES)
        m.u32(CTX + 8, SCRATCH)
        m.u32(CTX + 0xc, PCTX)
        m.u8(APPS + 2 * APP + 0x30, 2)                          # how many DSPs
        for d in range(2):
            app = APPS + APP * d
            m.u32(app + 0xac8, 0x9000 + d)
            for k in range(8):
                m.u32(app + 0xacc + 4 * k, 0x50 + k)
            for p in range(2):
                o = 2 * d + p
                m.u32(self.node(o), 0x10 + o)
                m.u8(self.node(o) + 5, 5)
                m.u32(self.node(o) + 0x24, 0x7000 + o)
                m.u32(TABLES + 0x24 + 4 * (0x10 + o), self.node(o))
        self.info = {}

        def param_at(m):                                        # (ctx, instance, out, index)
            i = m.reg('r3')
            if m.reg('r1') == 0x9000:                           # the app's, for IO_SETUP: the names its table asks for
                name = m.u32(IO_NAMES + 4 * i)
                m.write(m.reg('r2'), struct.pack('<8I', 0, 0, name, 3, TRIM if i == IO_TRIM else 0x200 + i, 0, 0, 0))
                return m.reg('r0', 0)
            assert m.reg('r1') >> 4 == 0x700 and i < w[7]
            m.write(m.reg('r2'), image.e3[w[11] + 32 * i: w[11] + 32 * i + 32])
            m.reg('r0', 0)

        def send(m):
            t, v = m.read(m.reg('r3'), 1)[0], m.u32(m.reg('r3') + 4)
            self.events.append(('send', m.reg('r1'), m.reg('r2'), t, v))
            m.reg('r0', 0 if self.fail != (m.reg('r1'), m.reg('r2')) else 0xfffffffb)
            if (m.reg('r1'), m.reg('r2')) == (0x9000, TRIM) and not self.fail:
                self.trim = v

        def get(m):                                             # the app's: the trim, or 0.0
            assert m.reg('r0') == PCTX + 4 and m.reg('r1') == 0x9000
            assert self.get_allowed
            m.write(m.reg('r3'), struct.pack('<B3xI', 3, self.trim if m.reg('r2') == TRIM else 0))
            m.reg('r0', 0)

        def send_n(m):
            q = m.reg('r1')
            assert m.reg('r2') == 1
            at = m.u32(q + 8)
            self.events.append(('send', m.u32(q), m.u32(q + 4), m.read(at, 1)[0], m.u32(at + 4)))
            m.reg('r0', 0)

        def find(m):
            assert (m.reg('r1'), string(image.e3, m.reg('r2'))) == (0x9000, 'usbInGain0_1')
            m.u32(m.reg('r3'), TRIM)
            m.reg('r0', 0)

        def lock(what):
            return lambda m: (self.events.append((what,)), m.reg('r0', 0))

        def target(m):                                          # the preset entry's target setter -> the firmware's
            o = m.u32(m.reg('r1') + 4)
            s = m.reg('r2')
            m.reg('r0', CTX), m.reg('r1', APPS + APP * (o >> 1)), m.reg('r2', o & 1), m.reg('r3', s), m.reg('r12', TARGET | 1)

        def value(m):                                           # the preset entry's value setter -> the firmware's
            o, i = m.u32(m.reg('r1') + 4), m.u32(m.reg('r2') + 4)
            rec = m.read(m.reg('r3'), 5)
            m.write(ARGS, bytes([rec[0], 0, 0, 0]) + rec[1:])
            m.reg('r0', CTX), m.reg('r1', 0x10 + o), m.reg('r2', 0), m.reg('r3', i), m.reg('r12', ARGS)
        zero = lambda m: m.reg('r0', 0)                         # noqa: E731
        # push {r4-r6, lr}; mov r5, r12; movs r4, #1; push {r4, r5}; ldr r6, =SET; blx r6; add sp, #8; pop {r4-r6, pc}
        go_on = struct.pack('<8HI', 0xb570, 0x4665, 0x2401, 0xb430, 0x4e01, 0x47b0, 0xb002, 0xbd70, SET | 1)
        for fn, h, c in ((0x28116734, param_at, None), (SEND, send, None), (SEND_N, send_n, None), (FIND, find, None), (GET, get, None),
                         (0x28116710, lambda m: m.reg('r0', 0x9000), None), (0x2811672c, lambda m: m.reg('r0', 15), None),
                         (0x281567e0, zero, None), (IO_UNLOCK, zero, None),
                         (LOCK, lock('lock'), None), (UNLOCK, lock('unlock'), None), (0x28125f88, lock('lock'), None),
                         (0x28125f90, lock('unlock'), None), (0x2811d7dc, zero, None), (0x10088de0, zero, None),
                         (0x28109430, None, None), (0x2814e8b4, None, None), (0x2814e9c4, None, None),
                         (0x281418e0, target, struct.pack('<H', 0x4760)), (0x2813f3f4, value, go_on)):
            m.stub(fn, h, *([c] if c else []))

    def node(self, o):
        return APPS + APP * (o >> 1) + PATH * (o & 1) + 0x2a4

    def values(self, o):
        n = self.m.u32(self.node(o) + 0x3c)
        return [u2f(self.m.u32(self.node(o) + 0x48 + 0x2c * i + 8)) for i in range(n)]

    def sent(self):
        """(codes to the DSP, everything else sent); the trim's own value has to follow the codes"""
        s = [e[1:] for e in self.events if e[0] == 'send']
        self.events.clear()
        assert all(t == 3 for i, p, t, _ in s if p == TRIM and i == 0x9000)
        app = [u2f(v) for i, p, _, v in s if (i, p) == (0x9000, TRIM)]
        band = [(1 << 21) <= v < (1 << 22) for v in app]
        dband = [(1 << 22) <= v < (1 << 23) for v in app]
        assert not app or (band[-1] or dband[-1], app[-1]) == (False, u2f(f2u(TRIM_DB))), app
        self.delays = [v for v, b in zip(app, dband) if b]                      # DI Delay's codes, by the way
        return [v for v, b in zip(app, band) if b], [e for e in s if e[:2] != (0x9000, TRIM)]

    def setting(self, db, kind):
        """USB In 1/2 Trim as the I/O settings hold it."""
        self.m.write(IO_RECORDS + 44 * IO_TRIM + 4, struct.pack('<II', kind, f2u(db)))

    def init(self, o, send=1):
        return s32(self.m.call(INIT, CTX, self.node(o), send))

    def set(self, handle, index, x, kind=3):
        self.m.write(VALUE, struct.pack('<II', kind, f2u(x) if kind == 3 else x))
        self.m.write(STACK_TOP, struct.pack('<II', 1, VALUE))
        return s32(self.m.call(SET, CTX, handle, 0, index))

    def target(self, o, select):
        return s32(self.m.call(TARGET, CTX, APPS + APP * (o >> 1), o & 1, select))

    def entry(self, o, select, values, shown=None, kinds=None, kind=1):
        """A preset's entry for Output block o, as it lies in the load buffer."""
        n = len(values)
        rec = bytes([kind, 0, 0, 0, 0, select, n, n if shown is None else shown])
        rec += b''.join(struct.pack('<BI', k, f2u(v) if k == 3 else v) for k, v in zip(kinds or [3] * n, values))
        self.m.write(REC + 1, rec.ljust(0x80, b'\xee'))
        self.m.write(DESC, struct.pack('<B3xI', kind, o))
        return s32(self.m.call(ENTRY, CTX_M, DESC, REC + 1))


def s32(x):
    return x - (1 << 32) if x >> 31 else x


def string(e3, i):
    return kp.parse_entry3_full(e3)['strings'][i]


@pytest.fixture
def unit(m4emu, images):
    u = Unit(m4emu, images[1])
    u.get_allowed = False
    for o in range(4):
        assert u.init(o) >= 0
    u.events.clear()
    return u


def test_defaults(m4emu, images):
    """The defaults function is ours as a whole: it leaves the nodes and sends what the firmware's does, plus the knobs at Off and
    0 ms in the node and the four level and four delay codes."""
    a, b = (Unit(m4emu, i) for i in images)
    for send in (0, 1):
        for o in range(4):
            assert a.init(o, send) == b.init(o, send) == 0
            (ca, sa), (cb, sb) = a.sent(), b.sent()
            assert sa == sb and len(sa) == 2 * send and ca == []
            sel = [0] * 4
            assert cb == ([code(k, sel[k], None) for k in range(4)] if send else [])
            assert b.delays == ([dl(k, 0) for k in range(4)] if send else [])
            assert b.values(o) == a.values(o) + [-120.0, 0.0] and len(a.values(o)) == 2
            na, nb = (u.m.read(u.node(o), 0x48 + 2 * 0x2c) for u in (a, b))
            diff = {k & ~3 for k in range(len(na)) if na[k] != nb[k]}
            assert diff == {0x34, 0x3c} and (nb[0x34], nb[0x3c]) == (4, 4), diff    # the counts of the Model Info Table


def test_knob_and_level(unit):
    for o in range(4):
        unit.target(o, 1)
    assert unit.sent()[0] == [code(o, 1, None) for o in range(4)]
    for o, h in enumerate(range(0x10, 0x14)):
        assert unit.set(h, 2, -6.0) == 0
        assert unit.sent() == ([code(o, 1, -6.0)], []) and unit.values(o)[2] == -6.0
        assert unit.set(h, 2, -6.0) == 0 and unit.sent() == ([], [])            # the same again: nothing
        assert unit.set(h, 1, -10.0) == 0                                       # Level: to the DSP as ever, then the code
        assert unit.sent() == ([code(o, 1, -16.0)], [(0x7000 + o, 2, 3, f2u(-10.0))]) and unit.values(o)[1] == -10.0
        assert unit.set(h, 0, 0.25) == 0 and unit.sent() == ([], [(0x7000 + o, 1, 3, f2u(0.25))])
        assert unit.set(h, 2, -120.0) == 0 and unit.sent()[0] == [code(o, 1, None)]
    assert unit.set(0x10, 2, 5, kind=2) == -3 and unit.sent() == ([], []) and unit.values(0)[2] == -120.0


@pytest.mark.parametrize('knob, level, db', [(-119.6, 20.0, None), (-119.4, 0.0, -119.4), (12.0, 20.0, 32.0), (0.0, -120.0, -120.0),
                                             (-100.0, -120.0, -160.0), (-0.01, 0.0, -0.01)])
def test_code(unit, knob, level, db):
    unit.set(0x11, 2, 1.0)
    unit.set(0x11, 1, level)
    unit.set(0x11, 2, knob)
    assert unit.sent()[0][-1] == code(1, 0, db)


def test_set_level_error(unit):
    """What the firmware refuses stays refused, and sends no code."""
    unit.set(0x10, 2, -6.0)
    unit.sent()
    assert unit.set(0x10, 4, 1.0) < 0 and unit.sent() == ([], [])               # past its values


@pytest.mark.parametrize('select', range(13))
def test_target(unit, images, m4emu, select):
    stock = Unit(m4emu, images[0])
    for o in range(4):
        unit.set(0x10 + o, 2, -3.0)
        unit.sent()
        assert unit.target(o, select) == stock.target(o, select) == 0
        c, rest = unit.sent()
        assert (c, rest) == ([code(o, select, -3.0)] if select else [], stock.sent()[1]) and len(rest) == 1
    assert unit.target(0, 13) == stock.target(0, 13) == -3 and unit.sent()[0] == []


def test_preset(unit):
    """A preset saved with the knobs brings them back on all four blocks; a stock one (two values) leaves Off and 0 ms after the
    defaults, one with DI Blend alone (three, Image F) 0 ms."""
    for o in range(4):
        assert unit.entry(o, 1, [0.5, -10.0, -6.0, 12.5]) == 0
        c, rest = unit.sent()
        assert c[-1] == code(o, 1, -16.0) and unit.values(o) == [0.5, -10.0, -6.0, 12.5], o
        assert unit.delays == [dl(o, 600)]
        assert [e[1] for e in rest if e[0] == 0x7000 + o] == [1, 2]             # the knobs never go to their instance
    for o in range(4):
        unit.init(o)
        unit.sent()
        assert unit.entry(o, 1, [0.5, 0.0]) == 0
        assert unit.values(o) == [0.5, 0.0, -120.0, 0.0] and unit.sent()[0] in ([], [code(o, 1, None)])
        assert unit.delays == []
        assert unit.entry(o, 1, [0.5, 0.0, -3.0]) == 0
        assert unit.values(o) == [0.5, 0.0, -3.0, 0.0] and unit.sent()[0] == [code(o, 1, -3.0)] and unit.delays == []


def test_preset_as_stock(m4emu, images):
    """Stock presets: the same sends and node values as the stock image's, codes aside."""
    a, b = (Unit(m4emu, i) for i in images)
    for u in (a, b):
        for o in range(4):
            u.init(o)
        u.sent()
    for o in range(4):
        for select, v in ((1, [0.5, 0.0]), (5, [0.0, -12.5]), (0, [1.0, 20.0])):
            assert a.entry(o, select, v) == b.entry(o, select, v) == 0
            assert a.sent()[1] == b.sent()[1] and b.values(o)[:2] == a.values(o) == v


def test_preset_odd_entries(unit):
    """A knob counts only as a shown float value of an Output block's own entry."""
    unit.set(0x10, 2, -30.0)
    unit.set(0x10, 3, 7.5)
    unit.sent()
    for kw in (dict(shown=2), dict(kinds=[3, 3, 2])):
        v = [0.5, 0.0, 7 if 'kinds' in kw else -6.0]
        unit.entry(0, 0, v, **kw)
        assert unit.values(0)[2:] == [-30.0, 7.5], kw
    for kw in (dict(shown=3), dict(kinds=[3, 3, 3, 2])):
        v = [0.5, 0.0, -6.0, 9 if 'kinds' in kw else 3.0]
        unit.entry(0, 0, v, **kw)
        assert unit.values(0)[2:] == [-6.0, 7.5], kw
    assert unit.events.count(('lock',)) == unit.events.count(('unlock',))


def test_other_blocks(m4emu, images):
    """A block that is no Output: the same sends as the stock's, no code."""
    res = []
    for i in images:
        u = Unit(m4emu, i)
        node = 0x29e00000 + 0x20000 * 9
        u.m.write(node, struct.pack('<I2B', 0x20, 1, 2))
        u.m.u32(node + 0x24, 0x7100)
        u.m.u32(node + 0x44, 4)
        for k in range(4):
            u.m.u8(node + 0x50 + 0x2c * k + 4, 3)
            u.m.u32(node + 0x50 + 0x2c * k + 0x1c, 0x30 + k)
        u.m.u32(TABLES + 0x24 + 4 * 0x20, node)
        r = [u.set(0x20, k, 0.5 + k) for k in (0, 1, 2, 3, 4)]
        res.append((r, u.sent(), u.m.read(node, 0x200)))
    assert res[0] == res[1] and res[1][0] == [0, 0, 0, 0, -3] and res[1][1][0] == [] and len(res[1][1][1]) == 4


def test_lost_send_goes_again(unit):
    unit.fail = (0x9000, TRIM)
    unit.set(0x10, 2, -6.0)
    unit.fail = None
    unit.sent()
    unit.set(0x10, 2, -6.0)
    assert unit.sent()[0] == [code(0, 0, -6.0)]


def io_trim(unit):
    """The firmware's own setup of the I/O settings at the start -> (type, dB) it takes for USB In 1/2 Trim."""
    assert string(unit.image.e3, unit.m.u32(IO_NAMES + 4 * IO_TRIM)) == 'usbInGain0_1'
    unit.m.u8(0x28151780 + IO_TRIM, 0)
    unit.get_allowed = True
    assert s32(unit.m.call(IO_SETUP, CTX)) == 0
    unit.get_allowed = False
    rec = unit.m.read(IO_RECORDS + 44 * IO_TRIM, 12)
    return rec[4], struct.unpack_from('<f', rec, 8)[0]


def test_trim_survives(unit):
    """Global Settings > Ins/Outs takes the trim from the DSP parameter at the start, after the blocks' defaults (a unit showed
    +3670016 dB there, 2026-12-14): it finds the trim, not a code."""
    unit.setting(0.0, 0)                                        # not set up yet
    for o in range(4):
        unit.init(o)
        unit.set(0x10 + o, 2, -6.0)
    assert io_trim(unit) == (3, 0.0)
    unit.setting(TRIM_DB, 3)                                    # the stored one, loaded
    unit.set(0x10, 2, -7.0)
    assert io_trim(unit) == (3, TRIM_DB)
    unit.trim = f2u(3670016.0)                                  # the cross-check: what the code before left
    assert io_trim(unit) == (3, 3670016.0)


@pytest.mark.parametrize('now, want', [(-60.0, -60.0), (18.0, 18.0), (3.0, 3.0), (-60.5, 0.0), (18.5, 0.0), (float(3 << 20), 0.0),
                                       (float('nan'), 0.0), ('type', 0.0), ('unset', 0.0)])
def test_trim_range(unit, now, want):
    """The setting as it stands follows the codes; what can't be a trim (a code kept by the build before, no settings yet) is 0 dB."""
    unit.setting(*{'type': (5.0, 2), 'unset': (0.0, 0)}.get(now, (now, 3)))
    unit.set(0x10, 2, -7.0)
    assert [u2f(e[4]) for e in unit.events if e[0] == 'send' and e[1:3] == (0x9000, TRIM)][-1] == want


def test_ui(images):
    """The Output view's first page counts four knobs, at the five places and nowhere else in the app."""
    from patch_floor_mirror import offset
    a, b = (i.e0 for i in images)
    for va, old, new, _ in fd.UI:
        assert (a[offset(a, va, 2):][:2].hex(), b[offset(b, va, 2):][:2].hex()) == (old, new)


JUMP, JUMP_END, EDIT_VIEW = 0x280b8f92, 0x280b8bf2, 0x2809287c     # in the footswitches' event handler


@pytest.mark.parametrize('index', range(4))
def test_a_footswitch_jumps_to_its_parameters_knob(m4emu, images, index):
    """A touched footswitch selects its first assignment's knob: the parameter's index as it is when it is below the block's shown
    count (4, set_counts). The knobs are the model's third and fourth record here, before the hidden select, so that is the knob's
    place too; the HX Stomp's lie past its select and need db_jump (src/m4/di_blend.s)."""
    m, view, assignment = machine(m4emu, images[1].e0), 0x28e80000, 0x28e80100
    assert (fd.KNOB_AT, fd.DELAY_AT) == (2, 3)
    m.stub(EDIT_VIEW, lambda m: m.reg('r0', view))
    m.stub(JUMP_END, lambda m: [m.reg(f'r{i}', 0x1000 + i) for i in (7, 9, 10, 11)], struct.pack('<H', 0x4730))     # bx r6
    m.u32(assignment + 0x18, index)
    m.u8(assignment + 0x1c, 0)
    m.u8(STACK_TOP + 0x11, 0)                                   # the block's first model ...
    m.u32(STACK_TOP + 0x88 - 0x20, 4)                           # ... and its shown count
    m.call(JUMP, regs={'r8': assignment, 'r6': m4emu.RETURN | 1})
    assert m.read(view + 0x42, 1)[0] == index


def test_end_to_end(unit, dsp):
    """Knobs, levels and targets as the M4 sends them are what the buses get."""
    want = {0: (1, -6.0, -3.0), 1: (2, 0.0, -10.0), 2: (7, 12.0, 0.0), 3: (12, -20.0, 5.0)}
    ms = {0: 0.0, 1: 0.01, 2: 12.6, 3: 20.0}
    for o, (select, knob, level) in want.items():
        assert unit.entry(o, select, [0.5, level, knob, ms[o]]) == 0
    for c in unit.sent()[0] + unit.delays:
        assert not dsp.ctrl(c)
    assert [dsp.s.rd(fd_sym(dsp, 'DB_DLY') + o) for o in range(4)] == [0, 0, 605, 960]
    for o in range(4):                                          # back to 0 ms: the buses get the capture itself again
        unit.set(0x10 + o, 3, 0.0)
        unit.sent()
        for c in unit.delays:
            assert not dsp.ctrl(c)
    assert [dsp.s.rd(fd_sym(dsp, 'DB_DLY') + o) for o in range(4)] == [0] * 4
    dsp.capture()
    for b in range(14):
        g = sum(lin(k + x) for s, k, x in want.values() if b in TARGETS[s])
        assert dsp.read(b)[:16] == near([g * x for x in DI]), b


# ------------------------------------------------------------------ DI Delay on the M4
@pytest.mark.parametrize('ms, d', [(0.0, 0), (0.01, 0), (0.0104, 0), (0.0105, 1), (1.0, 48), (10.0, 480), (12.5, 600), (12.6, 605),
                                   (19.99, 960), (20.0, 960), (-1.0, 0), (25.0, 960), (float('nan'), 0), (float('inf'), 960)])
def test_delay_code(unit, ms, d):
    """DI Delay turned: D = round(48 * t), t held to 0..20 ms, its code alone goes out (no level code), the node keeps t."""
    for o, h in enumerate(range(0x10, 0x14)):
        assert unit.set(h, 3, ms) == 0
        c, rest = unit.sent()
        assert (c, rest, unit.delays) == ([], [], [dl(o, d)] if d else []), o
        assert repr(unit.values(o)[3]) == repr(u2f(f2u(ms)))


def test_delay_same_again_sends_nothing(unit):
    unit.set(0x12, 3, 12.5)
    unit.sent()
    for ms in (12.5, 12.5001):                                  # the same D
        assert unit.set(0x12, 3, ms) == 0 and unit.sent() == ([], []) and unit.delays == []
    assert unit.set(0x12, 3, 12.52) == 0 and (unit.sent(), unit.delays) == (([], []), [dl(2, 601)])


def test_delay_and_level_apart(unit):
    """Level and DI Blend send the level code, DI Delay its own; neither touches the other's."""
    unit.set(0x11, 3, 5.0)
    unit.sent()
    unit.set(0x11, 2, -6.0)
    assert unit.sent()[0] == [code(1, 0, -6.0)] and unit.delays == []
    unit.set(0x11, 3, 6.0)
    assert unit.sent()[0] == [] and unit.delays == [dl(1, 288)]
    assert unit.values(1)[2:] == [-6.0, 6.0]


def test_delay_wrong_type(unit):
    assert unit.set(0x10, 3, 5, kind=2) == -3 and unit.sent() == ([], []) and unit.delays == [] and unit.values(0)[3] == 0.0


def test_delay_target_keeps_it(unit):
    """A new target sends the level code; the delay stays as it was sent."""
    unit.set(0x13, 3, 3.0)
    unit.sent()
    assert unit.target(3, 4) == 0
    assert unit.sent()[0] == [code(3, 4, None)] and unit.delays == []


def test_delay_after_defaults_again(unit):
    """The defaults (a block rebuilt) send every code again, delay 0."""
    unit.set(0x10, 3, 3.0)
    unit.sent()
    unit.init(0)
    unit.sent()
    assert unit.delays == [dl(o, 0) for o in range(4)] and unit.values(0)[3] == 0.0


def test_lost_delay_goes_again(unit):
    unit.fail = (0x9000, TRIM)
    unit.set(0x10, 3, 2.0)
    unit.fail = None
    unit.sent()
    unit.set(0x10, 3, 2.0)
    unit.sent()
    assert unit.delays == [dl(0, 96)]
