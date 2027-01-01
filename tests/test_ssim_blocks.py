"""ssim_blocks.py against ssim's own step(): random code leaves the same registers, flags, memory, cycles, and refuses the same."""
import platform
import random

import pytest

import ssim
import ssim_blocks

RTS, NOP = 0x0A << 40 | 31 << 33, 0
FLOATS = [0, 0x80000000, 0x3F800000, 0xBF800000, 0x40490FDB, 0x00000001, 0x80400000, 0x00800000, 0x7F7FFFFF, 0x4B000001, 0x3EFFFFFF]
RD0 = 0x4000                                # where the pointers aim
SUB = 0x400                                 # a routine that the code at 0x100 calls


def field(rng, *parts):
    """An instruction word of (value or None for random bits, low bit, width) parts."""
    w = 0
    for value, low, width in parts:
        w |= (rng.getrandbits(width) if value is None else value) << low
    return w


def compute(rng):
    alu = [0x01, 0x02, 0x05, 0x06, 0x09, 0x0A, 0x0B, 0x21, 0x22, 0x25, 0x26, 0x29, 0x2A, 0x30, 0x40, 0x41, 0x42, 0x43, 0x61, 0x62, 0x63,
           0x81, 0x82, 0x8A, 0x91, 0x92, 0xA1, 0xA2, 0xA5, 0xB0, 0xBD, 0xC4, 0xC5, 0xC9, 0xCA, 0xD9, 0xDA, 0xE0, 0xE1, 0xE2, 0xE3]
    kind = rng.randrange(8)
    if kind == 0:
        return 0
    if kind < 4:
        return rng.choice(alu) << 12 | rng.getrandbits(12)
    if kind == 4:
        return 1 << 20 | rng.choice([0x30, 0x40, 0x70, 0x78, 0x79, rng.getrandbits(8)]) << 12 | rng.getrandbits(12)
    if kind == 5:
        return 2 << 20 | rng.choice([0, 4, 0x20, 0x24, 0xC0, 0xC4, 0xC8, 0xCC, rng.getrandbits(8)]) << 12 | rng.getrandbits(12)
    if kind == 6:
        return rng.choice([7, 15]) << 16 | rng.getrandbits(16)
    return 1 << 22 | rng.choice([*range(0x18, 0x20), *range(0x30, 0x40)]) << 16 | rng.getrandbits(16)


def instruction(rng):
    cc = 31 if rng.random() < 0.85 else rng.randrange(32)
    c = compute(rng)
    ureg = rng.choice([rng.randrange(16), rng.randrange(0x50, 0x60), rng.randrange(0x10, 0x50)])
    kind = rng.randrange(13)
    if kind < 2:
        return field(rng, (1, 45, 3), (None, 23, 22)) | c
    if kind < 4:
        return field(rng, (2, 45, 3), (None, 44, 1), (None, 38, 6), (cc, 33, 5), (None, 31, 2), (ureg, 23, 7)) | c
    if kind == 4:
        return field(rng, (3, 45, 3), (None, 38, 6), (cc, 33, 5), (None, 23, 10)) | c
    if kind == 5:
        return field(rng, (3, 45, 3), (1, 44, 1), (rng.random() < .1, 43, 1), (ureg >> 2, 38, 5), (cc, 33, 5), (ureg & 3, 31, 2),
                     (rng.choice([rng.randrange(16), rng.randrange(0x10, 0x60)]), 23, 7)) | c
    if kind == 6:
        return field(rng, (4, 45, 3), (1, 44, 1), (None, 37, 7), (None, 0, 32))
    if kind == 7:
        shift = rng.choice([0, 1, 8, 9, 0x10, 0x11, 0x18, 0x19, 0x30, 0x31, 0x32, 0x33, rng.getrandbits(6)])
        w = field(rng, (None, 27, 4), (shift, 16, 6), (None, 0, 16), (cc, 33, 5))
        return w | (2 << 40 if rng.random() < .5 else field(rng, (4, 45, 3), (None, 38, 6), (None, 31, 2), (None, 23, 4)))
    if kind == 8:
        return field(rng, (5, 45, 3), (None, 40, 5), (ureg, 32, 7)) | rng.randrange(-4, 5) & ssim.M32
    if kind == 9:
        return rng.choice([field(rng, (1, 40, 8), (cc, 33, 5)) | c,
                           field(rng, (4, 40, 8), (None, 38, 1), (cc, 33, 5), (None, 24, 9)) | c])
    if kind == 10:
        return field(rng, (0x0F, 40, 8), (ureg, 32, 7)) | (rng.choice(FLOATS) if not 0x10 <= ureg < 0x50 else rng.randrange(8))
    if kind == 11:
        return field(rng, (rng.randrange(0x10, 0x14), 40, 8), (ureg, 32, 7)) | RD0 + rng.randrange(40)
    return rng.choice([field(rng, (0x16, 40, 8), (None, 38, 1), (None, 32, 6)) | rng.randrange(-9, 10) & ssim.M32,
                       0x14 << 40 | rng.randrange(3) << 37 | rng.choice([ssim.PEYEN, ssim.TRUNC, ssim.CBUFEN, ssim.SRRFL, ssim.SRRFH])])


def branch(rng, call):
    """A jump over the next instructions or a call of the code at SUB or a return, on any condition, delayed or not."""
    cc, delayed = rng.choice([31, rng.randrange(32)]), rng.random() < 0.3
    after = [instruction(rng) for _ in range(rng.randrange(2, 6))]
    if call and rng.random() < 0.5:
        word = 0x06 << 40 | 1 << 39 | SUB
    elif not call and rng.random() < 0.5:
        word = 0x0A << 40 | 1 << 25             # bit 25: its compute field (empty) goes with the return
    else:
        word = 0x07 << 40 | rng.randrange(1, len(after) + 2)
    return [word | cc << 33 | delayed << 26, *after]


def program(rng, call=None):
    """Straight pieces, counted loops one in another, an RTS. With call (True, False) branches too, and among them calls, or returns."""
    def piece(depth):
        out = []
        for _ in range(rng.randrange(1, 4)):
            if depth and rng.random() < 0.5:
                body = piece(depth - 1)
                out += [0x0C << 40 | rng.choice([0, 1, 2, 5]) << 24 | len(body), *body]
            elif call is not None and rng.random() < 0.6:
                out += branch(rng, call)
            else:
                out += [instruction(rng) for _ in range(rng.randrange(1, 7))]
        return out
    return [*piece(2), NOP, RTS]


class Dma:
    """A model in front of the memory, as nam_multi.ChainDma stands there: it runs for a while after a write to its register."""
    REGISTERS = frozenset({RD0 + 3})

    def __init__(self, sim):
        self.sim, self.rd0, self.wr0, self.until, self.seen = sim, sim.rd, sim.wr, 0, []
        sim.rd, sim.wr = self.rd, self.wr

    @property
    def active(self):
        return self.sim.cycles < self.until

    def rd(self, a):
        if self.active:
            self.seen.append((self.sim.cycles, self.sim.pc, a & ssim.M32))
        return self.rd0(a)

    def wr(self, a, v):
        if self.active or a in self.REGISTERS:
            self.seen.append((self.sim.cycles, self.sim.pc, a & ssim.M32, v & ssim.M32))
        if a in self.REGISTERS:
            self.until = self.sim.cycles + 9
        self.wr0(a, v)


class Watched(ssim.Sim):
    """step() alone, and what it read as floats that leaves the resulting NaN to the host: a signalling NaN; or two different NaNs in one
    instruction, where x86 keeps the first operand and Python's own paths differ in which one that is. ARM settles the second case."""
    signalling = two_nans = False

    def step(self):
        self.nans = set()
        return super().step()

    def F(self, n):
        bits = self.u[n] & ssim.M32
        if bits & 0x7FFFFFFF > 0x7F800000:
            self.nans.add(bits)
            self.signalling |= not bits & 0x00400000
            self.two_nans |= len(self.nans) > 1
        return super().F(n)

    @property
    def unclear(self):
        return self.signalling or self.two_nans and platform.machine() not in ("arm64", "aarch64")


def start(seed, words, dma, blocks):
    rng = random.Random(seed)
    s = ssim.Sim() if blocks else Watched()
    s.pm.update({0x100 + i: w for i, w in enumerate(words)})
    s.dm = {RD0 + i: rng.choice([rng.choice(FLOATS), rng.getrandbits(32)]) for i in range(-20, 60)}
    for n in (*range(16), *range(0x50, 0x60)):
        s.u[n] = rng.choice([rng.choice(FLOATS), ssim.f2b(rng.uniform(-40, 40)), rng.getrandbits(32), rng.randrange(-9, 9) & ssim.M32])
    for i in range(16):
        s.u[0x10 + i] = RD0 + rng.randrange(20)
        s.u[0x20 + i] = rng.randrange(-3, 4) & ssim.M32
        if rng.random() < 0.4:
            s.u[0x30 + i], s.u[0x40 + i] = rng.randrange(1, 12), RD0 + rng.randrange(8)
    s.u[ssim.U_MODE1] = sum(b for b in (ssim.PEYEN, ssim.BDCST1, ssim.BDCST9, ssim.TRUNC, ssim.CBUFEN) if rng.random() < 0.5)
    s._unpack_flags(rng.getrandbits(19))
    s.u[ssim.U_ASTATY] = rng.getrandbits(19)
    s.strict_cbufen = rng.random() < 0.5
    return s, Dma(s) if dma else None


def outcome(seed, words, dma, blocks, monkeypatch):
    monkeypatch.setattr(ssim, "BLOCKS", blocks)
    s, model = start(seed, words, dma, blocks)
    try:
        s.call(0x100, limit=600)
    except (ssim.SimError, ValueError, OverflowError) as e:
        return type(e), s
    return (s.u, s.dm, s._pack_flags(), s.alt, s.mrf, s.mrb, s.srrf, s.loops, s.pc, s.cycles, model and model.seen), s


def two_calls(seed, dma, blocks, monkeypatch):
    """Code with branches, entered anywhere, and once more after one of its instructions was replaced: the outcome of each call."""
    monkeypatch.setattr(ssim, "BLOCKS", blocks)
    rng = random.Random(seed)
    words, routine = program(rng, call=True), program(rng, call=False)
    s, model = start(seed, words, dma, blocks)
    s.pm.update({SUB + i: w for i, w in enumerate(routine)})
    entry, out = 0x100 + rng.choice([0, rng.randrange(len(words))]), []
    changed = rng.choice([0x100 + rng.randrange(len(words)), SUB + rng.randrange(len(routine))])
    for _ in range(2):
        try:
            s.call(entry, limit=600)
        except (ssim.SimError, ValueError, OverflowError) as e:
            return [*out, type(e)], s
        out.append((dict(s.u) if isinstance(s.u, dict) else list(s.u), dict(s.dm), s._pack_flags(), list(s.alt), s.mrf, s.mrb, s.srrf,
                    [list(lp) for lp in s.loops], list(s.pcstk), s.pc, s.cycles, model and list(model.seen)))
        s.pm[changed] = instruction(rng)
    return out, s


@pytest.mark.parametrize("dma", [False, True])
@pytest.mark.parametrize("part", range(4))
def test_branches_entries_and_changed_code(part, dma, monkeypatch):
    made, whole = len(ssim_blocks.MADE), 0
    for seed in range(50000 + part * 1000, 50000 + part * 1000 + 250):
        want, stepped = two_calls(seed, dma, False, monkeypatch)
        got, _ = two_calls(seed, dma, True, monkeypatch)
        assert got == want or stepped.unclear, f"seed {seed}"
        whole += type(want[-1]) is tuple and not stepped.signalling
    assert whole > 95 and len(ssim_blocks.MADE) > made + 400         # both calls did run to the end, and as functions


@pytest.mark.parametrize("dma", [False, True])
@pytest.mark.parametrize("part", range(4))
def test_random_code_ends_in_the_same_state(part, dma, monkeypatch):
    made, whole = len(ssim_blocks.MADE), 0
    for seed in range(part * 1000, part * 1000 + 250):
        words = program(random.Random(seed))
        want, stepped = outcome(seed, words, dma, False, monkeypatch)
        got, _ = outcome(seed, words, dma, True, monkeypatch)
        assert got == want or stepped.unclear, f"seed {seed}: {[f'{w:012x}' for w in words]}"
        whole += type(want) is tuple and not stepped.signalling
    assert whole > 120 and len(ssim_blocks.MADE) > made + 200         # it did run to the end, and as functions
