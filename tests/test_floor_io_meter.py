"""floor_overlay feature io_meter (tools/patch_floor_iometer.py, src/sharc/floor_io_meter.asm, src/m4/floor/floor_io_meter.s) on the
images built from both Floor bases (tests/floor_images.py).

The DSP: the built image's code in ssim, entered through its registry rows and handing on to the image's own stock process code,
alone and behind the wrappers of DI Blend and Input Sidechain: which samples count on which DSP, the K filter against a double-precision
one, the window, the four frame words. The M4: the built Entry 0 in the emulator, entered through the three literals: windows to bars and
numbers, when a repaint is asked for, what the strip shows, Instrument Level on the input. Stubbed: the Home view's own paint, the
redraw request. Not covered: the graph's order of calls (read in the stock image), the look on the screen, the load (a unit)."""
import random
import struct

import pytest

import floor_budget as bud
import floor_images as im
import floor_setting_ids as ids
import floor_sharc as fsh
import kit_patch_amp as kp
import patch_floor_inst_level as il
import patch_floor_iometer as io
import patch_floor_overload as po
import sasm
import ssim
import test_floor_bpm as tfb
import visa_dis
from patch_autogain import registry_row
from test_floor_mirror import machine

pytestmark = pytest.mark.firmware
DSP = 'click,di_blend,fx_gate,gate_sidechain,overload_guard'
QUIET = lambda *_: None  # noqa: E731


def f2u(x):
    return struct.unpack('<I', struct.pack('<f', x))[0]


def u2f(u):
    return struct.unpack('<f', struct.pack('<I', u))[0]


@pytest.fixture(scope='module', params=('stock', 'unbound'))
def base(request):
    if im.base(request.param) is None:
        pytest.skip(f'{im.VARS[request.param]} not set or no clang')
    return request.param


@pytest.fixture(scope='module')
def e2s(base):
    """Entry 2: the base's, with the meters, with the other DSP features, with both."""
    a = im.base(base)
    full = im.fo.overlay(a, DSP.split(','))
    return [fsh.entry2(x) for x in (a, io.patch_dsp(a, QUIET), full, io.patch_dsp(full, QUIET))]


# ------------------------------------------------------------------ Entry 2
@pytest.mark.parametrize('k', (0, 2))
def test_dsp_memory(base, e2s, k):
    """Entry 2 differs in the meters' own words, word 5 of the three rows and nothing else; each row's old target is handed on to."""
    a, b = (visa_dis.parse_entry2(e) for e in e2s[k:k + 2])
    dm, pm = io.place(base == 'unbound')
    rows = {rid: (registry_row(e2s[k], rid), registry_row(e2s[k + 1], rid)) for rid, *_ in io.ROWS}
    secs, syms = io.assembled(dm, pm, {name: rows[rid][0][1][5] for rid, _, name, _ in io.ROWS})
    codes = [s for s in secs if s.kind == 'pm']
    for rid, _, _, entry in io.ROWS:
        (at, old), (at2, new) = rows[rid]
        assert at == at2 and new == old[:5] + [syms[entry]] + old[6:]
    own = {at + 5 for (at, _), _ in rows.values()}
    if base == 'unbound':
        assert [s.addr for s in codes] == [at for at, *_ in fsh.DEAD[io.NAME]]
        for x, y, own_code in ((a.sw, b.sw, {s.addr + i: v for s in codes if s.addr >= fsh.DDR_VISA for i, v in enumerate(fsh.parcels(s))}),
                               (a.pm, b.pm, {s.addr + i: v for s in codes if s.addr < fsh.DDR_VISA for i, v in enumerate(s.words)})):
            assert own_code and set(x) == set(y) and {**x, **own_code} == y
    else:
        code, = codes
        assert [b.pm[pm + i] for i in range(len(code.words))] == list(code.words) and a.sw == b.sw
        assert {i: v for i, v in b.pm.items() if i in a.pm} == a.pm
        assert not any(v for i, v in b.pm.items() if i not in a.pm and not pm <= i < pm + len(code.words))      # the block's padding
        own |= set(range(dm, dm + io.dsp_size()[0]))
    assert {i for i in b.dm if a.dm.get(i) != b.dm[i]} <= own


def test_free_words_beside_nam():
    """The data words beside NAM: zeros of the heaps' own fill or DDR2 nobody loads, in no feature's slot."""
    if im.base('unbound') is None:
        pytest.skip('no Unbound base')
    size = dict(io.DATA)
    words = [at + i for name, at in io.NAM_DATA.items() for i in range(size[name])]
    assert len(set(words)) == len(words) == sum(size.values())
    full = visa_dis.parse_entry2(fsh.entry2(im.fo.overlay(im.base('unbound'), DSP.split(','))))
    for w in words:
        assert full.dm.get(w, 0) == 0
        assert not any(s.dm <= w < s.dm + s.n_dm or s.code <= w < s.code + s.n_code for s in fsh.SLOTS.values())
        assert any(lo <= w < hi for lo, hi in (*fsh.SPARE_DM, fsh.CODE))


def test_only_once(base):
    out = io.patch(im.base(base), QUIET)
    with pytest.raises(SystemExit):
        io.patch(io.patch_dsp(out, QUIET), QUIET) if base == 'stock' else io.patch(out, QUIET)


def test_visa_keeps_the_instructions():
    secs = [s for s in io.assembled(*io.place(True))[0] if s.addr >= fsh.DDR_VISA]
    assert len(secs) == 4
    for sec in secs:
        sw = {sec.addr + k: v for k, v in enumerate(fsh.parcels(sec))}
        got = visa_dis.disasm(sw, sec.addr, sec.addr + 3 * len(sec.words))
        assert [g.addr for g in got] == [sec.addr + 3 * i for i in range(len(sec.words))]
        assert not [hex(w) for w in sec.words if w >> 46 == 3]


def test_pieces_beside_nam():
    """In six pieces the code is the one piece of the stock base with a jump more where a piece runs on into the next; no two features'
    pieces overlap, and none goes over the code of the registry's second table (its 0x50..0x52: the Floor hung, 2026-12-24)."""
    one, = (s for s in io.assembled(*io.place(False))[0] if s.kind == 'pm')
    many = io.assembled(*io.place(True))[0]
    assert sum(len(s.words) for s in many) == len(one.words) + 2
    spans = sorted((at, at + n) for d in fsh.DEAD.values() for at, n, _ in d)
    assert all(a[1] <= b[0] for a, b in zip(spans, spans[1:]))
    assert not [hex(a) for a, b in spans if a < 0x61a57e + 394 and b > 0x618000]


def test_needs(base, e2s):
    need = {**bud.NEEDS['io_meter'], **(bud.NAM_NEEDS['io_meter'] if base == 'unbound' else {})}
    assert [len(e2s[1]) - len(e2s[0]), len(e2s[3]) - len(e2s[2])] == [need['entry2']] * 2
    assert need['block3'] in (0, io.cost()) and need['m4'] == len(io.module()[0])


# ------------------------------------------------------------------ the DSP
ROLE, FRAME0, FRAME_STEP = 0xc7360, 0xc745d, 0xc745f
F0, STEP, WORD, TAG = 0xc3eb6, 0x100, 248, 0x4E
I0, I1, I2, MODE1 = 0x10, 0x11, 0x12, sasm.UREG_CODE['MODE1']
IRPTEN = 0x1000
INST, IN_L, IN_R, OUT, OTHER = 0xe8100, 0xe8200, 0xe8220, 0xe8240, 0xe8280      # words nothing here uses
WINDOW = 75


class Dsp:
    """The image's code as a graph calls it. Its stock process code and wrappers run; what they read and write besides is a stand-in's:
    0x261a's stock code is replaced by one that puts self.bus at I2, 0x25e6's and 0x2390's by a return."""

    def __init__(self, e2, base, role=0, frame0=F0, lengths=(10, 10), garbage=False):
        self.rows = {rid: registry_row(e2, rid)[1][5] for rid, *_ in io.ROWS}
        self.bus, self.nexts = [0.0] * 32, []
        self.image = visa_dis.parse_entry2(e2)
        dm, pm = io.place(base == 'unbound')

        def back(rid):
            def f(s):
                self.nexts.append(rid)
                if rid == 0x261a:
                    for k, v in enumerate(self.bus):
                        s.wr(s.u[I2] + k, f2u(v))
                for r in range(16):
                    s.u[r] = 0x7fc00000 + r         # stock process code keeps no data register
                s.pc = s.pcstk.pop() if s.pcstk else None
                return s.pc is not None         # a jump here: the wrapper's caller is next
            return f
        self.s = s = ssim.Sim(hle={stock: back(rid) for rid, stock, *_ in io.ROWS})
        s.pm.update(self.image.pm)
        s.pm.update(fsh.code_words(self.image))
        if base == 'unbound':
            for sec in io.assembled(dm, pm)[0]:
                s.pm.update({a: self.image.sw[a] << 32 | self.image.sw[a + 1] << 16 | self.image.sw[a + 2]
                             for a in range(sec.addr, sec.addr + 3 * len(sec.words), 3) if a >= fsh.DDR_VISA})
        s.dm.update(self.image.dm)
        self.at = io.NAM_DATA if dm is None else dict(zip((n for n, _ in io.DATA), (dm, dm + 8, dm + 9, dm + 10, dm + 11, dm + 12)))
        if garbage:
            for name, words in io.DATA:
                for i in range(words):
                    s.wr(self.at[name] + i, garbage)
        s.wr(ROLE, role), s.wr(FRAME0, frame0), s.wr(FRAME_STEP, STEP)
        for k, length in enumerate(lengths):
            s.wr(F0 + k * STEP + 1, 0x12340000 | length)
        s.u[MODE1] = IRPTEN

    def call(self, rid, i0, i1=0, i2=0):
        s = self.s
        s.u[I0], s.u[I1], s.u[I2] = i0, i1, i2
        s.call(self.rows[rid])
        assert self.nexts.pop() == rid and not self.nexts and s.u[MODE1] == IRPTEN

    def put(self, at, xs):
        for k, x in enumerate(xs):
            self.s.wr(at + k, f2u(x))

    def block(self, left=None, right=None, bus=None, arm=8):
        """A block's calls: the mono bus writer and Input A's two meters, another block's meter, bus 1's reader, bus 2's."""
        self.put(IN_L, left or [0.0] * 16), self.put(IN_R, right or [0.0] * 16)
        self.put(OTHER, [0.99] * 16)
        self.s.wr(INST, 3), self.s.wr(INST + 1, arm), self.s.wr(INST + 2, 1), self.s.wr(INST + 3, 2)
        self.call(0x25e6, INST, OTHER)
        self.call(0x2390, INST + 8, OTHER) if arm != 8 else None
        self.call(0x25e6, INST + 1, OTHER)
        self.call(0x2390, INST + 8, IN_L), self.call(0x2390, INST + 9, IN_R)
        self.call(0x2390, INST + 10, OTHER)
        self.bus = [0.98] * 32
        self.call(0x261a, INST + 2, 0, OUT)
        self.bus = bus or [0.0] * 32
        self.call(0x261a, INST + 3, 0, OUT)

    def sent(self, k=0):
        w = [self.s.rd(F0 + k * STEP + WORD + i) for i in range(4)]
        assert w[3] == w[0] ^ w[1] ^ w[2]
        return w[0] >> 24, w[0] & 0xffffff, u2f(w[1]), u2f(w[2])


def k_sum(xs, state):
    """BS.1770's K filter in double precision over xs, the squares' sum over b0 squared."""
    b0, b1, b2, a1, a2 = io.SHELF
    out = 0.0
    x1, x2, y1, y2, z1, z2 = state
    for x in xs:
        y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        z = y - 2 * y1 + y2 - io.RLB[0] * z1 - io.RLB[1] * z2
        x1, x2, y1, y2, z1, z2 = x, x1, y, y1, z, z1
        out += (z / b0) ** 2
    state[:] = x1, x2, y1, y2, z1, z2
    return out


@pytest.mark.parametrize('k', (1, 3))
@pytest.mark.parametrize('role', (0, 1))
def test_each_dsp_measures_its_own(base, e2s, role, k):
    """DSP 0 the input's two channels, DSP 1 the output's; peak and K-weighted sum of three windows, state carried over."""
    d, rnd = Dsp(e2s[k], base, role), random.Random(1)
    states = [0.0] * 6, [0.0] * 6
    for window in range(1, 4):
        peak = total = 0.0
        for _ in range(WINDOW):
            a, b = ([u2f(f2u(rnd.uniform(-.5, .4))) for _ in range(16)] for _ in range(2))
            quiet = [0.01] * 16
            d.block(*((a, b, quiet * 2) if role == 0 else (quiet, quiet, a + b)))
            peak = max(peak, *map(abs, a + b))
            total += k_sum(a, states[0]) + k_sum(b, states[1])
        for f in (0, 1):
            tag, count, got, s = d.sent(f)
            assert (tag, count) == (TAG, window) and got == peak and s == pytest.approx(total, rel=1e-4)


def test_only_input_1a(base, e2s):
    """Other writers' buses arm nothing (block() has a loud meter after the pair and another bus's writer before)."""
    d = Dsp(e2s[1], base)
    for _ in range(WINDOW):
        d.block([0.25] * 16, [-0.5] * 16, arm=7)
    assert d.sent()[2:] == (0.0, 0.0)
    for _ in range(WINDOW):
        d.block([0.25] * 16, [-0.5] * 16)
    assert d.sent()[1:3] == (2, 0.5)


@pytest.mark.parametrize('lengths,written', (((246, 246), (True, True)), ((247, 10), (False, True))))
def test_long_payloads_keep_their_words(base, e2s, lengths, written):
    d = Dsp(e2s[1], base, lengths=lengths)
    for _ in range(WINDOW):
        d.block()
    assert [d.s.rd(F0 + k * STEP + WORD) != 0 for k in (0, 1)] == list(written)


def test_no_link_no_write(base, e2s):
    d = Dsp(e2s[1], base, frame0=0)
    before = dict(d.s.dm)
    for _ in range(WINDOW):
        d.block()
    assert not [a for a in d.s.dm if a < 0x200 or before.get(a) != d.s.dm[a] and F0 <= a < F0 + 2 * STEP]


@pytest.mark.parametrize('garbage', (0xffffffff, 0x7f7fffff, 0x7f800000, 0x12345678))
def test_no_boot_value_matters(base, e2s, garbage):
    """Whatever the words hold at first, a few windows later the measures are right."""
    d = Dsp(e2s[1], base, garbage=garbage)
    for _ in range(8 * WINDOW):
        d.block([0.5, -0.5] * 8, [0.5, -0.5] * 8)
    clean = Dsp(e2s[1], base)
    for _ in range(8 * WINDOW):
        clean.block([0.5, -0.5] * 8, [0.5, -0.5] * 8)
    assert d.sent()[2] == 0.5 and d.sent()[3] == pytest.approx(clean.sent()[3], rel=1e-3)


def test_cycles(base, e2s):
    """What a block costs beyond the stock calls, in instructions: some 1 % of a DSP's 450 MHz / 3000 blocks a second."""
    d = Dsp(e2s[1], base, role=1)
    d.block()
    at = d.s.cycles
    d.block()
    assert d.s.cycles - at < 1_500


# ------------------------------------------------------------------ the M4
RX_LIT, TICK_LIT, HOME_LIT = (lit[0] for lit in io.LITERALS)
RX, TICK, HOME = (lit[1] & ~1 for lit in io.LITERALS)
LINKS = 0x2820093c, 0x2820093c + 0x98
HOME_VIEW, REDRAW, CLOCK, CUR_REF, CTX = 0x2818c21c, 0x2808a060, 0x28156d10, 0x281043b4, 0x28125f98
FB, FRAME, MODEL, APPS = 0x29d00000, 0x29f00000, 0x29f10000, 0x29e00000
W, H = 800, 480
MAGIC = 0xf00dface
OFF, LIVE, MAX10 = 0, 1, 2
IN_X, OUT_X, PITCH, SEG_W, BAR = 172, 554, 15, 13, (55, 63)
STRIP = 168, 54, 796, 64
IN_TEXT, MID = 418, 482
GREEN, YELLOW, RED, UNLIT, WHITE = 0x0340, 0x7b00, 0x7c00, 0x18c6, 0x7fff
GLYPHS = {'111101101101111': '0', '010110010010111': '1', '111001111100111': '2', '111001111001111': '3', '101101111001001': '4',
          '111100111001111': '5', '111100111101111': '6', '111001001001001': '7', '111101111101111': '8', '111101111001111': '9',
          '000000111000000': '-', '000000000000010': '.'}
IO = 'io_meter'


def rot(w):
    return (w << 16 | w >> 16) & 0xffffffff


class Unit:
    def __init__(self, m4emu, base, show=1, number=OFF, features=IO):
        self.e0 = im.entry0(base, features)
        self.m = m = machine(m4emu, self.e0)
        self.us, self.n, self.preset, self.background = 0x100, [0, 0], (0, 2), 0x1234
        m.stub(CLOCK, lambda m: m.reg('r0', self.us & 0xffffffff))
        m.stub(REDRAW)
        for f in (RX, TICK):
            m.stub(f)
        m.stub(HOME, lambda m: m.reg('r0', 0x77))
        m.stub(CUR_REF, lambda m: m.write(m.reg('r0'), struct.pack('<2I', *self.preset)))
        self.setting('show', show), self.setting('number', number)
        m.u32(HOME_VIEW, 1)
        m.write(FB, bytes(2 * W * H))
        self.paint()

    def setting(self, key, value):
        _, cid, bit, bits = ids.field(f'io_meter.{key}')
        at, mask = ids.STORE + ids.RECORD * cid + ids.VALUE, (1 << bits) - 1 << bit
        self.m.u32(at, self.m.u32(at) & ~mask | value << bit)     # defaults 0, the container's stock default 0: plain

    def frame(self, dsp, peak=0.0, total=0.0, tag=TAG, length=10, magic=MAGIC, spoil=0, new=True):
        self.n[dsp] += new
        w = [tag << 24 | self.n[dsp], f2u(peak), f2u(total)]
        w.append(w[0] ^ w[1] ^ w[2] ^ spoil)
        m = self.m
        m.u32(FRAME, magic), m.u32(FRAME + 4, rot(length))
        m.write(FRAME + 4 * WORD, struct.pack('<4I', *map(rot, w)))
        n = len(m.calls(RX))
        m.call(m.u32(RX_LIT) & ~1, LINKS[dsp], FRAME)
        assert [c[:2] for c in m.calls(RX)[n:]] == [(LINKS[dsp], FRAME)]

    def tick(self, n=1):
        for _ in range(n):
            self.us += 10_000
            k = len(self.m.calls(TICK))
            self.m.call(self.m.u32(TICK_LIT) & ~1, 0x11, 0x22)
            assert [c[:2] for c in self.m.calls(TICK)[k:]] == [(0x11, 0x22)]

    def redraws(self):
        return len(self.m.calls(REDRAW))

    def paint(self):
        assert self.m.call(self.m.u32(HOME_LIT) & ~1, FB, 0x55) == 0x77 and self.m.calls(HOME)[-1][:2] == (FB, 0x55)

    def play(self, windows, ins=(0.0, 0.0), outs=(0.0, 0.0)):
        """windows of 25 ms, a paint whenever one was asked for."""
        for k in range(windows):
            self.frame(0, *ins), self.frame(1, *outs)
            before = self.redraws()
            self.tick(2 + k % 2)
            if self.redraws() != before:
                self.paint()

    def px(self):
        return struct.unpack(f'<{W * H}H', self.m.read(FB, 2 * W * H))

    def bars(self):
        px, out = self.px(), []
        for x0 in (IN_X, OUT_X):
            colours = []
            for k in range(16):
                seg = {px[y * W + x] for y in range(*BAR) for x in range(x0 + PITCH * k, x0 + PITCH * k + SEG_W)}
                assert len(seg) == 1
                colours.append(seg.pop())
            lit = [c for c in colours if c != UNLIT]
            assert colours == ([GREEN] * 12 + [YELLOW] * 3 + [RED])[:len(lit)] + [UNLIT] * (16 - len(lit))
            out.append(len(lit))
        return out

    def texts(self):
        px, out = self.px(), []
        for lo, hi in ((IN_X + 16 * PITCH, MID), (MID, OUT_X)):
            cols = [x for x in range(lo, hi) if any(px[y * W + x] == WHITE for y in range(54, 64))]
            text = ''
            if cols:
                left = IN_TEXT if lo < MID else min(546 - 8 * n + 2 for n in range(1, 7) if 546 - 8 * n + 2 <= cols[0])
                left = left if lo < MID else 548 - 8 * round((548 - cols[0]) / 8 + .3)
                for x in range(left, cols[-1] + 1, 8):
                    text += GLYPHS[''.join(str(int(px[y * W + c] == WHITE)) for y in range(54, 64, 2) for c in range(x, x + 6, 2))]
                assert lo < MID or left + 8 * len(text) - 2 == 546
            out.append(text)
        return out


@pytest.fixture
def make(m4emu, base):
    return lambda *a, **kw: Unit(m4emu, base, *a, **kw)


def amp(db):
    return 10 ** (db / 20)


def k_total(lufs):
    """A window's sum for this loudness."""
    return 10 ** ((lufs + 0.691) / 10) * io.WINDOW / io.SHELF[0] ** 2


def test_entry0(base):
    """Beyond segment 0 only the three literals change."""
    a = im.entry0(base)
    out = kp.get_entry_swapped(io.patch(im.base(base), QUIET), 0)
    ours = [(lo, hi) for lo, hi in im.changed(a, out, 0x28000000)]
    assert len(ours) == 2 and all(any(lit <= lo and hi <= lit + 4 for lit in (TICK_LIT, HOME_LIT)) for lo, hi in ours)
    assert struct.unpack('<I', im.read(a, RX_LIT, 4))[0] == RX | 1


def test_off_does_nothing(make):
    u = make(show=0, number=LIVE)
    u.play(8, (1.0, 1.0), (1.0, 1.0))
    u.paint()
    assert u.redraws() == 0 and not any(u.px())


def test_bars(make):
    u = make()
    assert u.bars() == [0, 0]
    for db_in, db_out in ((-75, -20.1), (-0.1, 0), (3, -15), (-76, -74.9)):
        u.play(120), u.play(3, (amp(db_in) * 1.0001, 0), (amp(db_out) * 1.0001, 0))
        want = [sum(d <= db + 1e-3 for d in io.DB) for db in (db_in, db_out)]
        assert u.bars() == want, (db_in, db_out)


def test_only_the_strip_is_drawn(make):
    u = make(number=MAX10)
    u.m.write(FB, struct.pack('<H', u.background) * (W * H))
    u.play(8, (1.0, k_total(-14)), (1.0, k_total(-14)))
    px, (x0, y0, x1, y1) = u.px(), STRIP
    assert all((px[y * W + x] == u.background) != (x0 <= x < x1 and y0 <= y < y1) for y in range(H) for x in range(W))


def test_off_takes_it_away_once(make):
    u = make()
    u.play(3, (0.5, 0), (0.5, 0))
    u.setting('show', 0)
    u.paint()
    assert not any(u.px())
    u.m.write(FB, b'\x11' * (2 * W * H))
    u.paint()
    assert set(u.px()) == {0x1111}


def test_it_falls_30_db_a_second_and_goes_dark_without_windows(make):
    u = make()
    u.play(3, (1.0, 0), (1.0, 0))
    u.play(40)                                  # 1 s: 30 dB, 6 segments
    assert all(abs(b - 10) <= 1 for b in u.bars())
    u.play(3, (1.0, 0), (1.0, 0))
    u.tick(35)
    u.paint()
    assert u.bars() == [0, 0]
    u.play(3, (1.0, 0), (1.0, 0))
    assert u.bars() == [16, 16]


def test_repaints_only_for_a_change(make):
    u = make()
    u.play(4, (0.5, 0), (0.5, 0))
    n = u.redraws()
    u.play(40, (0.5, 0), (0.5, 0))
    assert u.redraws() == n and set(u.m.calls(REDRAW)[-1][:2]) == {0, 1} and u.m.calls(REDRAW)[-1][0] == 1
    u.m.u32(HOME_VIEW, 0)
    u.play(10, (1.0, 0), (1.0, 0))
    assert u.redraws() == n
    u.m.u32(HOME_VIEW, 1)
    u.play(1, (1.0, 0), (1.0, 0)), u.play(4, (1.0, 0), (1.0, 0))
    assert u.redraws() == n + 1


def test_repaints_at_most_every_50_ms(make):
    u = make(number=LIVE)
    for k in range(60):
        u.frame(0, 1.0 * (k % 2), 0), u.frame(1, 0, 0)
        u.tick(2 + k % 2)
    assert u.redraws() <= 60 * 25 // 50 + 1


@pytest.mark.parametrize('bad', (dict(tag=0x4f), dict(length=247), dict(magic=0), dict(spoil=1)))
def test_other_frames_are_left(make, bad):
    u = make()
    for _ in range(4):
        u.frame(0, 1.0, **bad), u.frame(1, 1.0, **bad)
        u.tick(5)
    u.paint()
    assert u.bars() == [0, 0]


def test_a_repeated_frame_counts_once(make):
    u = make(number=LIVE)
    for _ in range(16):
        u.frame(0, 0.1, k_total(-20))
        for _ in range(12):
            u.frame(0, 0.1, k_total(-20), new=False)
        u.tick(3)
    u.paint()
    assert u.texts()[0] == '-20.0'


def test_numbers(make):
    u = make(number=LIVE)
    u.paint()
    assert u.texts() == ['--.-', '--.-']
    for a, b, want in ((-14.24, -9.95, ['-14.2', '-9.9']), (-69.9, -70.2, ['-69.9', '--.-']), (3.04, 0.0, ['3.0', '0.0'])):
        u.play(24, (0.1, k_total(a)), (0.1, k_total(b)))
        got = u.texts()
        for g, w in zip(got, want):
            assert g == w or abs(float(g) - float(w)) <= 0.101, (got, want)
    u.setting('number', OFF)
    u.paint()
    assert u.texts() == ['', '']


def test_max_10s(make):
    u = make(number=MAX10)
    u.play(16, (0.1, k_total(-12)), (0.1, k_total(-30)))
    u.play(40, (0.1, k_total(-40)), (0.1, k_total(-20)))
    assert u.texts() == ['-12.0', '-20.0']
    u.play(330, (0.1, k_total(-40)), (0.1, k_total(-20)))
    assert u.texts()[0] == '-12.0'
    u.play(80, (0.1, k_total(-40)), (0.1, k_total(-20)))
    assert u.texts() == ['-40.0', '-20.0']


def test_another_preset_starts_the_maximum_again(make):
    u = make(number=MAX10)
    u.play(40, (0.1, k_total(-12)), (0.1, k_total(-12)))
    u.preset = (0, 3)
    u.play(24, (0.1, k_total(-30)), (0.1, k_total(-30)))
    assert u.texts() == ['-30.0', '-30.0']


# ------------------------------------------------------------------ beside the other features
def level(u, steps, source):
    m = u.m
    m.write(MODEL, struct.pack('<4I', APPS, 0, 0, 0))
    m.stub(CTX, lambda m: m.reg('r0', MODEL))
    m.u32(APPS + 0xac8, 1)
    m.u8(APPS + 9, 4), m.u8(APPS + 0x2d, source)
    m.u32(ids.STORE + 40 * il.LEVEL + 12, (steps & 63) ^ 1), m.u32(ids.STORE + 40 * il.ACTIVE + 12, 100)


@pytest.mark.parametrize('steps,source,db', ((12, 2, 6), (-12, 1, -6), (12, 3, 0), (0, 2, 0)))
def test_instrument_level_counts_on_the_input(make, steps, source, db):
    u = make(number=LIVE, features='inst_level,io_meter')
    level(u, steps, source)
    u.play(24, (amp(-31), k_total(-20)), (amp(-31), k_total(-20)))
    assert u.bars() == [sum(d <= -31 + db for d in io.DB), 9]
    assert abs(float(u.texts()[0]) - (-20 + db)) < 0.11 and u.texts()[1] == '-20.0'


def test_the_converters_full_scale_is_red_at_any_level(make):
    u = make(features='inst_level,io_meter')
    level(u, -12, 2)
    u.play(3, (1.0, 0), (0, 0))
    assert u.bars()[0] == 16


ALL = 'dsp_meter,bpm,gr,preset_color,breathing_line,inst_level,overload_guard,io_meter,label_color'


def test_beside_every_other_display(base):
    """All three literals are ours, and each goes on to the feature before."""
    e0, (_, sym) = im.entry0(base, ALL), io.module()
    at = struct.unpack('<I', im.read(e0, RX_LIT, 4))[0] - sym['io_frame'] - 1
    for lit, stock, entry, goes_on, _ in io.LITERALS:
        assert struct.unpack('<I', im.read(e0, lit, 4))[0] == at + sym[entry] | 1
        before, = struct.unpack('<I', im.read(e0, at + sym[goes_on], 4))
        assert before & 1 and before != stock
    assert struct.unpack('<I', im.read(e0, at + sym['io_total'], 4))[0] & 1


def test_the_strip_starts_right_of_the_widest_tempo(base):
    """BPM Display draws from x 4 on, and with nothing split as wide as its font: a dot, 6 px, the text."""
    glyphs = tfb.fonts(kp.get_entry_swapped(im.base(base), 8))
    assert max(tfb.X0 + 36 + tfb.width(glyphs, f, t) for f in tfb.FONT.values() for t in ('888', '888 X')) == 159 < STRIP[0]


def test_the_overload_guard_still_hears_its_word(m4emu, base):
    """Both features on one frame: the guard behind the meters in the receive callback."""
    u = Unit(m4emu, base, features='overload_guard,io_meter')
    u.m.u32(FRAME + 4 * 252, rot(po_tag() << 16 | 7))
    u.frame(0, 0.5, 0)
    _, gsym = po.m4asm.assemble_module(po.SRC)
    _, sym = io.module()
    at = u.m.u32(RX_LIT) - sym['io_frame'] - 1
    guard = u.m.u32(at + sym['io_next_frame']) - gsym['ov_frame'] - 1
    assert u.m.u32(guard + gsym['ov_data']) == 0x10007


def po_tag():
    return 0x0f5a
