"""floor_overlay feature overload_guard (tools/patch_floor_overload.py, src/sharc/floor_overload_guard.asm,
src/m4/floor/floor_overload.s) on the images built from both Floor bases (tests/floor_images.py).

The DSP: the guard in ssim at the image's place, with the image's own stock wait (48-bit code): when it runs a block, when it gives one
away (nearly all of tests/test_overload_guard.py's cases), the count in both frames, what DSP 1 does with the packets that wait. Stubbed: the packet release (VISA code of the stock's
own coding, which ssim doesn't run): it counts one off, as the stock code does by its listing.
The M4: the built Entry 0 in the emulator, entered through the two literals: counts of both DSPs, the notice through the firmware's
own short-message function and tick, how long it stays. Stubbed: what those two draw.
Not covered: a DSP past 100 % load, the link port between the DSPs then, the message's width on the screen (a unit)."""
import struct
from types import SimpleNamespace as N

import pytest

import floor_budget as bud
import floor_images as im
import floor_sharc as fsh
import kit_patch_amp as kp
import patch_floor_overload as po
import sasm
import ssim
import visa_dis
from floor_images import machine

pytestmark = pytest.mark.firmware
BASES = ('stock', 'unbound')
EVERY = ','.join(n for n, need in bud.NEEDS.items() if need.get('block3'))      # every feature with DSP code


@pytest.fixture(scope='module', params=BASES)
def base(request):
    if im.base(request.param) is None:
        pytest.skip(f'{im.VARS[request.param]} not set or no clang')
    return request.param


@pytest.fixture(scope='module')
def built(base):
    """(the base's name, its image of Entry 2, the same with the guard)"""
    a = im.base(base)
    return base, *(visa_dis.parse_entry2(fsh.entry2(x)) for x in (a, po.patch_dsp(a, lambda *_: None)))


# ------------------------------------------------------------------ Entry 2
def place(name):
    return po.place(name == 'unbound')


def test_dsp_memory(built):
    """Entry 2 differs in the guard's own words, the call's target and nothing else."""
    name, a, b = built
    secs, syms = po.assembled(*place(name))
    code, *more = codes = [s for s in secs if s.kind == 'pm']
    assert (b.sw[po.HOOK] << 16 | b.sw[po.HOOK + 1]) == syms['AY_WAIT'] == code.addr
    if name == 'unbound':
        own = set()
        for c in codes:
            p = fsh.parcels(c)
            assert [b.sw[c.addr + k] for k in range(len(p))] == p
            own |= set(range(c.addr, c.addr + len(p)))
        assert a.pm == b.pm
    else:                               # one LDR block, filled up to an even number of instructions
        assert not more
        assert [b.pm[code.addr + k] for k in range(len(code.words))] == list(code.words)
        assert {k: v for k, v in b.pm.items() if k in a.pm} == a.pm and len(b.pm) == len(a.pm) + len(code.words) + len(code.words) % 2
        own = set()
    assert set(a.sw) == set(b.sw) and {k for k in a.sw if a.sw[k] != b.sw[k]} <= own | {po.HOOK, po.HOOK + 1}
    dm, n = place(name)[0], po.dsp_size()[0]
    assert {k for k in b.dm if a.dm.get(k) != b.dm[k]} <= set(range(dm, dm + n))


def test_only_once(base):
    out = po.patch_dsp(im.base(base), lambda *_: None)
    with pytest.raises(SystemExit, match='patched already'):
        po.patch_dsp(out, lambda *_: None)


def test_dead_code_is_checked(base):
    """Another code where the guard goes (or a wrong place) is refused."""
    e2 = bytearray(fsh.entry2(im.base(base)))
    secs = [s for s in po.assembled(*po.place(True))[0] if s.kind == 'pm']
    out = fsh.over_dead(bytes(e2), po.NAME, secs)
    assert len(out) == len(e2) and out != bytes(e2)
    with pytest.raises(SystemExit, match='not the stock code'):
        fsh.over_dead(out, po.NAME, secs)


def test_visa_keeps_the_instructions():
    """Beside NAM the code runs as VISA: each instruction is a 48-bit one to that decoder too, none a type 10 (ISA only)."""
    secs = [s for s in po.assembled(*po.place(True))[0] if s.kind == 'pm']
    assert len(secs) == 3
    for sec in secs:
        sw = {sec.addr + k: v for k, v in enumerate(fsh.parcels(sec))}
        got = visa_dis.disasm(sw, sec.addr, sec.addr + 3 * len(sec.words))
        assert [g.addr for g in got] == [sec.addr + 3 * i for i in range(len(sec.words))]
        assert not [hex(w) for w in sec.words if w >> 46 == 3]


def test_dead_pieces_are_apart():
    """No two pieces of floor_sharc.DEAD share an address: the guard's last two lie behind io_meter's in the same stock routines."""
    runs = sorted((at, at + n) for pieces in fsh.DEAD.values() for at, n, _ in pieces)
    assert all(end <= start for (_, end), (start, _) in zip(runs, runs[1:]))


def test_needs(base):
    need = {**bud.NEEDS['overload_guard'], **(bud.NAM_NEEDS['overload_guard'] if base == 'unbound' else {})}
    a, b = (kp.get_entry_swapped(x, 2) for x in (im.base(base), po.patch_dsp(im.base(base), lambda *_: None)))
    assert len(b) - len(a) == need['entry2'] and need['block3'] in (0, po.cost())
    assert need['m4'] == len(po.m4asm.assemble_module(po.SRC)[0])


def test_beside_the_other_dsp_features(base):
    """With every feature that has DSP code: the guard's words are as alone."""
    b = visa_dis.parse_entry2(fsh.entry2(im.fo.overlay(im.base(base), EVERY.split(','))))
    for code in (s for s in po.assembled(*place(base))[0] if s.kind == 'pm'):
        if base == 'unbound':
            assert [b.sw[code.addr + k] for k in range(3 * len(code.words))] == fsh.parcels(code)
        else:
            assert [b.pm[code.addr + k] for k in range(len(code.words))] == list(code.words)


# ------------------------------------------------------------------ the DSP
EMU, MODE1 = sasm.UREG_CODE['EMUCLK'], sasm.UREG_CODE['MODE1']
I6, I7, M5, M6, M7, M13, M14 = 0x16, 0x17, 0x25, 0x26, 0x27, 0x2d, 0x2e
IRPTEN = 0x1000
SEM, READY, WORKER_Q = 0xc74d4, 0xe4159, 0xc74ca
FRAME0, FRAME_STEP, ROLE, PACKETS, RELEASE = 0xc745d, 0xc745f, 0xc7360, 0xc487a, 0x174bc9
F0, STEP = 0xc3eb6, 0x100
WORD, TAG = 252, 0x0F5A
RUN, SLEEP = 0xd0001, 0x8ecdf           # the audio task's code after its wait; the RTOS's reschedule
KEEP = (3, 5, 6, 7, 9, 10, 11, 13, 14, 15, 0x10, 0x11, 0x12, 0x13, 0x15, 0x18, 0x19)


RX_ARG, RX_FREE, LINK = 0xc7461, 24, 0xc3c00
LATCH, FILL = 0x40000, 460_000          # the source's own, as tests/test_overload_guard.py has them for the HX Stomp's: the debt from
#                                         which a block is dropped whatever the count says, the cycles of sleep that end it;
NET_AT, NET_BITS = 4, 9                 # and EMUCLK's bits that are 0 at the end of the wait of the one block in 512
DEBT = LATCH + FILL
BLOCK, BSERVED = 150_000, 160_000       # a block's cycles, and the bucket's floor once nobody waits
WHOLE = BLOCK - 100                     # the sleep of a block dropped by a task that had waited for it
STOCK_WAIT = 0x8ebe3


class Clock(ssim.Sim):
    """EMUCLK one cycle an instruction; the guard's own writes logged with MODE1 as they were."""

    def __init__(self, code, **kw):
        super().__init__(**kw)
        self.log, self.code, self.sleep = [], code, 0

    def step(self):
        if self.pc == STOCK_WAIT and self.sleep:    # the cycles the audio task sleeps in the stock wait, once
            self.u[EMU], self.sleep = (self.u[EMU] + self.sleep) & 0xFFFFFFFF, 0
        r = super().step()
        self.u[EMU] = (self.u[EMU] + 1) & 0xFFFFFFFF
        return r

    def wr(self, a, v):
        if self.pc in self.code:
            self.log.append((a, v, self.u[MODE1]))
        super().wr(a, v)


def wait(built, bucket, third=True, worker_busy=False, frame0=F0, lengths=(10, 10), role=0, packets=0, count=1, free=7, most=8,
         link=LINK, busy=BLOCK, slept=0, emu=2_000_000):
    """(sim, symbols, releases) after the guard was called with the semaphore's count: stopped where the audio task runs, or
    sleeps. free: the link's free receive buffers now; most: the most the guard has seen. By default one holds a message.
    busy: the cycles the audio task was busy before this wait; slept: the cycles it sleeps in it; emu: EMUCLK when it begins (the
    default's wait ends on a cycle that is not the net's)."""
    name, _, image = built
    secs, syms = po.assembled(*place(name))
    released = []

    def release(c):                     # the stock function, by its listing: count and read index; back as a C function returns
        released.append(1)
        c.wr(PACKETS, c.rd(PACKETS) - 1)
        c.pc = c.rd(c.u[I6] - 1) + 1
        c.u[I7] = c.u[I6]
        c.u[I6] = c.rd(c.u[I6])
        return True
    own = {c.addr + k for c in secs if c.kind == 'pm' for k in range((3 if c.addr >= fsh.DDR_VISA else 1) * len(c.words))}
    s = Clock(own, hle={RUN: lambda c: False, SLEEP: lambda c: False, RELEASE: release})
    s.load(secs)
    for lo, hi in ((0x8ebe3, 0x8ec04), (0x8ec56, 0x8ec70), (0x8edbf, 0x8edc8)):
        s.load([N(kind='pm', addr=lo, words=[image.pm[a] for a in range(lo, hi)])])
    for k in KEEP:
        s.u[k] = 0x9000 + k
    s.u[M5], s.u[M6], s.u[M7], s.u[M13], s.u[M14], s.u[MODE1] = 0, 1, 0xFFFFFFFF, 0, 1, IRPTEN
    s.u[EMU], s.sleep = emu & 0xFFFFFFFF, slept
    s.wr(syms['AY_L'], (emu - busy) & 0xFFFFFFFF)
    s.wr(SEM, count), s.wr(SEM + 1, 1)
    s.wr(READY + 2, 0xc4cf8), s.wr(0xc4cf8, 0x5a)
    s.wr(WORKER_Q, WORKER_Q if worker_busy else 0xc4d06)
    s.wr(READY, 0xc4cfa), s.wr(0xc4cfa, 0xc7660), s.wr(0xc7660, 0xc1002 if third else READY), s.wr(0xc1002, READY)
    s.wr(syms['AY_B'], bucket & 0xFFFFFFFF), s.wr(syms['AY_N'], 0), s.wr(syms['AY_M'], most)
    s.wr(FRAME0, frame0), s.wr(FRAME_STEP, STEP), s.wr(ROLE, role), s.wr(PACKETS, packets)
    s.wr(RX_ARG, link), s.wr(LINK + RX_FREE, free)
    for k, n in enumerate(lengths):
        s.wr(F0 + k * STEP + 1, 0x12340000 | n)
        s.wr(F0 + k * STEP + WORD, 0)
    s.u[I7], s.u[I6] = 0xc8000, 0xc8010
    s.wr(0xc8010, 0xc8020)
    s.u[2] = s.u[I6]                    # the audio task's CJUMP: its frame and return
    s.u[I6] = s.u[I7]
    s.wr(s.u[I7], s.u[2])
    s.u[I7] -= 1
    s.wr(s.u[I7], RUN - 1)
    s.u[I7] -= 1
    s.log.clear()
    s.pc = syms['AY_WAIT']
    for _ in range(3000):
        if not s.step():
            return s, syms, len(released)
    raise AssertionError('the guard did not return or sleep')


def signed(v):
    return v - ((v >> 31) << 32)


@pytest.mark.parametrize('role', (0, 1))
def test_runs_with_a_full_bucket(built, role):
    s, syms, released = wait(built, 1_280_000, role=role, packets=1)
    assert s.pc == RUN and not released
    assert (s.u[I7], s.u[I6], s.u[MODE1]) == (0xc8000, 0xc8010, IRPTEN)
    assert [k for k in KEEP if s.u[k] != 0x9000 + k] == []
    assert s.rd(syms['AY_N']) == 0
    assert not [a for a, _, _ in s.log if F0 <= a < F0 + 2 * STEP]


def test_drops_counts_and_tells_the_m4(built):
    s, syms, _ = wait(built, 5)
    assert s.pc == SLEEP
    assert s.rd(syms['AY_N']) == 1 and s.rd(SEM) == 0
    for k in range(2):
        assert s.rd(F0 + k * STEP + WORD) == TAG << 16 | 1
    frames = [k for k, (a, _, _) in enumerate(s.log) if F0 <= a < F0 + 2 * STEP]
    assert len(frames) == 2 and all(not s.log[k][2] & IRPTEN for k in frames)
    again = [k for k, (a, _, _) in enumerate(s.log) if a == syms['AY_T']]
    assert len(again) == 2 and again[1] > frames[-1] and s.log[again[1]][2] & IRPTEN


@pytest.mark.parametrize('packets', (0, 1, 2))
def test_a_dropped_block_of_dsp_1_releases_its_packets(built, packets):
    s, _, released = wait(built, 5, role=1, packets=packets)
    assert s.pc == SLEEP and released == packets and s.rd(PACKETS) == 0
    s, _, released = wait(built, 5, role=0, packets=packets)
    assert s.pc == SLEEP and released == 0 and s.rd(PACKETS) == packets


def test_all_receive_buffers_free_runs_the_block_and_leaves_no_debt(built):
    s, syms, _ = wait(built, 5, free=8)
    assert s.pc == RUN
    assert (s.u[I7], s.u[I6], s.u[MODE1]) == (0xc8000, 0xc8010, IRPTEN)
    assert [k for k in KEEP if s.u[k] != 0x9000 + k] == []
    assert (s.rd(syms['AY_N']), s.rd(syms['AY_B']), s.rd(syms['AY_M'])) == (0, 0, 8)
    assert not [a for a, _, _ in s.log if F0 <= a < F0 + 2 * STEP]


@pytest.mark.parametrize('free', [7, 1, 0])
def test_a_held_receive_buffer_drops_the_block_and_leaves_the_debt(built, free):
    src = open(po.ASM).read()
    assert f'.equ LATCH,      {LATCH:#x} ' in src and f'.equ FILL,       {FILL} ' in src and 'R0 = -(LATCH + FILL);' in src
    assert f'.equ NET_BITS,   {NET_BITS} ' in src and f'.equ NET_AT,     {NET_AT} ' in src
    s, syms, _ = wait(built, 5, free=free)
    assert s.pc == SLEEP
    assert (s.rd(syms['AY_N']), s.rd(syms['AY_M']), signed(s.rd(syms['AY_B']))) == (1, 8, -DEBT)


def net_block(emu):
    """Whether a wait that ended at EMUCLK emu is the net's: bits NET_AT.. all 0."""
    return emu >> NET_AT & ((1 << NET_BITS) - 1) == 0


def passes(built, bucket, free, n, busy, slept, third=True, dropped=0, emu=2_000_000):
    """What n waits in a row do, the bucket and EMUCLK carried from one to the next: 'D' a block dropped, 'R' one run, and
    the bucket at the end and the waits' ends that were the net's. busy is (after a block that ran, after one dropped) and
    slept (after a block that ran, after the first block dropped in a row, after a later one): a dropped block's wait begins
    at once and sleeps to the next release, which is a whole block away from the second on. dropped: the blocks dropped in a
    row before the first wait."""
    out, nets = '', []
    for k in range(n):
        s, syms, _ = wait(built, bucket, free=free, busy=busy[dropped > 0], slept=slept[min(dropped, 2)], third=third,
                       emu=emu + busy[dropped > 0])
        dropped = dropped + 1 if s.pc == SLEEP else 0
        out += 'D' if dropped else 'R'
        bucket, emu = signed(s.rd(syms['AY_B'])), s.rd(syms['AY_L'])
        nets += [k] * net_block(emu)
    return out, bucket, nets


def after_a_drop(built, slept, free=8, third=True):
    """The wait after a block dropped for the tasks under the audio task, the dropped block's sleep `slept` cycles."""
    return wait(built, -DEBT, free=free, third=third, busy=60, slept=slept)


def test_somebody_still_waiting_after_a_dropped_block_gets_three_more(built):
    """The work the message asked for, with all receive buffers free again: each whole block of sleep pays 150,000 cycles of
    FILL, so 3 more blocks go after the first, and then the blocks run with the bucket at 0 again."""
    seq, bucket, _ = passes(built, -DEBT, 8, 8, busy=(BLOCK, 60), slept=(0, WHOLE, WHOLE), dropped=1)
    assert seq == 'DDDRRRRR' and bucket == 0


@pytest.mark.parametrize('part, more', [(0.02, 4), (0.5, 3), (0.85, 3)])
def test_a_short_first_sleep_is_made_up_for(built, part, more):
    """The task runs more than a block late, and the first dropped block's sleep was only the rest of a block: 3 whole
    blocks follow, 4 when it was next to nothing."""
    s, syms, _ = after_a_drop(built, int(part * BLOCK))
    assert s.pc == SLEEP and s.rd(syms['AY_N']) == 1 and -DEBT < signed(s.rd(syms['AY_B'])) < -LATCH
    seq, bucket, _ = passes(built, signed(s.rd(syms['AY_B'])), 8, 6, busy=(BLOCK, 60), slept=(0, WHOLE, WHOLE), dropped=2)
    assert seq == 'D' * (more - 1) + 'R' * (7 - more) and bucket == 0


def test_the_debt_ends_when_nobody_waits(built):
    """The work is done: the bucket is put back to its floor, and the next one to wait has that much before a block goes."""
    s, syms, _ = after_a_drop(built, BLOCK // 10, third=False)
    assert s.pc == RUN and signed(s.rd(syms['AY_B'])) == BSERVED and s.rd(syms['AY_N']) == 0


def test_a_held_message_past_latch_is_dropped_without_reading_the_count(built):
    s, syms, _ = wait(built, -DEBT, free=7, most=0, busy=60, slept=BLOCK // 10)
    assert s.pc == SLEEP and (s.rd(syms['AY_N']), s.rd(syms['AY_M'])) == (1, 0)
    assert -DEBT < signed(s.rd(syms['AY_B'])) < -LATCH


def test_messages_held_block_after_block_drop_every_block_until_they_are_taken(built):
    """The link task does not get to its messages in the dropped blocks (work of other tasks under the audio task before it):
    when the sleeps have paid one debt the count puts the next, so every block goes until the count is back at its most;
    before the debt it was one block in about 17, and what waited behind that work waited 17 times as long. Taken, the debt
    that was left is paid as any other: 3 more blocks after its first while somebody still waits, none once nobody does."""
    whole = (0, WHOLE, WHOLE)
    seq, bucket, _ = passes(built, 5, 7, 13, busy=(BLOCK * 103 // 100, 60), slept=whole)
    assert seq == 'D' * 13 and bucket == -DEBT, 'the 13th is the first of a debt: 1, 5, 9, 13'
    seq, _, nets = passes(built, bucket, 8, 20, busy=(BLOCK * 103 // 100, 60), slept=whole, dropped=13)
    assert seq == 'DDD' + 'R' * 17 and not nets
    s, syms, _ = wait(built, bucket, free=8, third=False, busy=60, slept=WHOLE)
    assert s.pc == RUN and signed(s.rd(syms['AY_B'])) == BSERVED


def net_emu(built, slept=0, **kw):
    """An EMUCLK at the start of a wait that ends on one of the net's cycles."""
    s, syms, _ = wait(built, 5, free=8, slept=slept, **kw)
    return 2_000_000 - (s.rd(syms['AY_L']) & ((1 << NET_AT + NET_BITS) - 1))


def test_somebody_waiting_with_nothing_held_gets_one_block_in_512(built):
    """Nothing from the M4, and a task under the audio task ready block after block at 103%: the block whose wait ends with
    EMUCLK's bits 4..12 at 0 is dropped, one in 512 as the waits' ends differ from block to block; the whole block of sleep
    pays its debt, so the next ones run."""
    s, syms, _ = wait(built, 5, free=8, emu=net_emu(built))
    assert net_block(s.rd(syms['AY_L']))
    assert s.pc == SLEEP and (s.rd(syms['AY_N']), signed(s.rd(syms['AY_B']))) == (1, -DEBT)
    for off in (1 << NET_AT, -1, 5 << NET_AT + 3):
        s, syms, _ = wait(built, 5, free=8, emu=net_emu(built) + off)
        assert s.pc == RUN and (s.rd(syms['AY_N']), s.rd(syms['AY_B'])) == (0, 0)
    total = 0
    for busy in (BLOCK * 103 // 100 + 37, BLOCK * 104 // 100 + 5, BLOCK * 109 // 100 + 11):    # each a fixed step of EMUCLK
        seq, _, nets = passes(built, 5, 8, 1024, busy=(busy, 60), slept=(0, WHOLE, WHOLE))
        drops = [k for k, c in enumerate(seq) if c == 'D']
        assert [k for k in drops if k - 1 not in drops] == nets, 'the net\'s blocks, each with the 3 after it, and no other'
        assert len(drops) == 4 * len(nets)
        total += len(nets)
    assert 3 <= total <= 12, 'about one in 512 of 3,072'


def test_the_net_s_block_is_followed_like_a_held_message_s(built):
    """Somebody still waiting after the net's block gets the next ones too, as after a held message; nobody waiting ends it."""
    busy = BLOCK * 109 // 100
    seq, _, _ = passes(built, 5, 8, 7, busy=(busy, 60), slept=(0, BLOCK // 4, WHOLE), emu=net_emu(built, busy=busy) - busy)
    assert seq == 'DDDDRRR'
    s, syms, _ = after_a_drop(built, BLOCK // 4, third=False)
    assert s.pc == RUN


def test_the_net_needs_somebody_waiting_and_an_empty_bucket(built):
    s, syms, _ = wait(built, 5, free=8, third=False, emu=net_emu(built))
    assert s.pc == RUN and s.rd(syms['AY_N']) == 0 and signed(s.rd(syms['AY_B'])) == BSERVED
    s, syms, _ = wait(built, 1_280_000, free=8, emu=net_emu(built))
    assert s.pc == RUN and s.rd(syms['AY_N']) == 0


def test_under_its_share_of_sleep_nothing_is_dropped_whoever_waits(built):
    """At 91% the tasks under the audio task have 9% of each block, more than the 1/16 they are owed: the bucket fills, with
    a message held and somebody waiting all the while, and no pending block is counted."""
    seq, bucket, _ = passes(built, 5, 7, 300, busy=(BLOCK * 91 // 100, 60), slept=(BLOCK * 9 // 100, BLOCK, BLOCK))
    assert seq == 'R' * 300 and bucket == 1_280_000


def test_a_block_that_runs_on_its_bucket_reads_no_count(built):
    s, syms, _ = wait(built, 1_280_000, free=7, most=0)
    assert s.pc == RUN and s.rd(syms['AY_M']) == 0


def test_the_most_free_buffers_seen_is_learned(built):
    s, syms, _ = wait(built, 5, free=8, most=0)                    # first look: nothing known yet, so nothing held
    assert s.pc == RUN and s.rd(syms['AY_M']) == 8
    s, syms, _ = wait(built, 5, free=9, most=8)
    assert s.pc == RUN and s.rd(syms['AY_M']) == 9


def test_no_link_yet_drops_as_before(built):
    s, syms, _ = wait(built, 5, free=8, link=0)
    assert s.pc == SLEEP and s.rd(syms['AY_N']) == 1
    assert not [a for a, _, _ in s.log if a < 0x100]


def test_no_link_no_write(built):
    s, syms, _ = wait(built, 5, frame0=0)
    assert s.pc == SLEEP and s.rd(syms['AY_N']) == 1
    assert not [a for a, _, _ in s.log if a < 0x100 or 0xfc <= a <= 0x200]


def test_long_payload_keeps_its_words(built):
    s, *_ = wait(built, 5, lengths=(251, 250))
    assert s.rd(F0 + WORD) == 0 and s.rd(F0 + STEP + WORD) == TAG << 16 | 1


def test_nobody_waiting_resets_the_bucket(built):
    s, syms, _ = wait(built, -7, third=False)
    assert s.pc == RUN and signed(s.rd(syms['AY_B'])) == 160_000 and s.rd(syms['AY_N']) == 0


def test_a_dropped_block_takes_the_releases_already_counted_with_it(built):
    s, *_ = wait(built, 5, count=2)
    assert s.pc == SLEEP and s.rd(SEM) == 0


def test_the_bucket_is_capped(built):
    s, syms, _ = wait(built, 2_000_000)
    assert s.pc == RUN and s.rd(syms['AY_B']) == 1_280_000


def test_worker_time_is_not_credited(built):
    """The busy time before the wait costs 150000 / 16 = 9375: from 9360 the few cycles of the wait itself pay the rest, unless
    the FFT worker was at work in them: then the block goes, and leaves its debt."""
    s, syms, _ = wait(built, 9360)
    assert s.pc == RUN and 0 < signed(s.rd(syms['AY_B'])) < 1000 and s.rd(syms['AY_N']) == 0
    s, syms, _ = wait(built, 9360, worker_busy=True)
    assert s.pc == SLEEP and signed(s.rd(syms['AY_B'])) == -DEBT and s.rd(syms['AY_N']) == 1


# ------------------------------------------------------------------ the M4
RX_LIT, TICK_LIT = 0x100031e4, 0x280ce554
RX_STOCK, TOAST, HIDE = 0x10002c7c, 0x280cd194, 0x280cc6bc
LINKS = 0x2820093c, 0x2820093c + 0x98
HOME_VIEW, DIALOG, LEFT, TEXT = 0x2818c21c, 0x281b8913, 0x281b97dc, 0x281b8b2c
CLOCK, FRAME = 0x28156d10, 0x29f00000
DRAWS = (0x2808e744, 0x2808e1b0, 0x280ccba4, 0x2808a060)        # what the short message does to its widgets
SET_TEXT = 0x2808df40
WINDOW, REARM, SETTLE = 50, 10, 6
MAGIC = 0xf00dface


def swapped(w):
    """A SHARC word as the M4 reads it from a frame."""
    return ((w << 16) | (w >> 16)) & 0xffffffff


class Notice:
    def __init__(self, m4emu, name, features='overload_guard'):
        self.m = m = machine(m4emu, im.entry0(name, features))
        self.clock, self.n = 0xffff0000, [0, 0]
        m.stub(CLOCK, lambda m: m.reg('r0', self.clock & 0xffffffff))
        for f in (*DRAWS, RX_STOCK):
            m.stub(f)
        m.stub(HIDE, lambda m: m.u32(LEFT, 0))
        m.stub(SET_TEXT, lambda m: m.u32(m.reg('r0'), m.reg('r1')))     # the widget keeps the string's pointer
        m.u32(HOME_VIEW, 1), m.u8(DIALOG, 0), m.u32(LEFT, 0)
        for _ in range(SETTLE):
            self.window()

    def frame(self, dsp, tag=TAG, words=10, magic=MAGIC, count=None):
        m = self.m
        m.u32(FRAME, magic), m.u32(FRAME + 4, swapped(words))
        m.u32(FRAME + 4 * WORD, swapped(tag << 16 | (self.n[dsp] if count is None else count) & 0xffff))
        before = len(m.calls(RX_STOCK))
        m.call(m.u32(RX_LIT) & ~1, LINKS[dsp], FRAME)
        assert [c[:2] for c in m.calls(RX_STOCK)[before:]] == [(LINKS[dsp], FRAME)]

    def ticks(self, n, us=10000):
        for _ in range(n):
            self.m.call(self.m.u32(TICK_LIT) & ~1, 0x11, 0x22)
            self.clock += us

    def window(self, *rise):
        """A window in which the DSPs' counts rise."""
        for k, r in enumerate(rise):
            self.n[k] += r
            self.frame(k)
        self.ticks(WINDOW)

    def left(self):
        return self.m.u32(LEFT)

    def shown(self):
        """How often the notice came up, by the text widget."""
        return sum(c[0] == TEXT for c in self.m.calls(SET_TEXT))

    def text(self):
        s = self.m.read(self.m.u32(TEXT), 64)
        return s[:s.index(b'\0')].decode()

    def clear(self):
        self.m.u32(LEFT, 0)


@pytest.fixture
def n(m4emu, base):
    return Notice(m4emu, base)


@pytest.mark.parametrize('rise', ((5, 0), (0, 5), (9, 9)))
def test_an_overloaded_window_shows_the_notice_once(n, rise):
    n.window(*rise)
    assert n.shown() == 1 and n.text() == 'DSP Overload! Sound may glitch' and 0 < n.left() <= 202
    for _ in range(20):
        n.window(50, 0)
    assert n.shown() == 1


def test_nothing_is_known_of_a_dsp_that_gave_no_block_away(n):
    """A DSP's first count comes with its first block given away: 5 of them in one window are an overload from the start, 4 none."""
    assert not n.m.calls(RX_STOCK), 'no frame yet'
    n.window(4)
    assert n.shown() == 0
    n.n[1] = 5
    n.frame(1)
    n.ticks(WINDOW)
    assert n.shown() == 1


def test_four_blocks_a_window_show_nothing(n):
    for _ in range(5):
        n.window(4, 4)
    assert n.shown() == 0


def test_it_shows_again_after_five_quiet_seconds(n):
    n.window(5, 0)
    for _ in range(REARM - 1):
        n.window(0, 0)
    n.window(0, 5)
    assert n.shown() == 1
    for _ in range(REARM):
        n.window(0, 0)
    n.window(0, 9)
    assert n.shown() == 2


@pytest.mark.parametrize('busy', ('dialog', 'message', 'screen'))
def test_it_waits_armed(n, busy):
    at, on, off = dict(dialog=(DIALOG, 1, 0), message=(LEFT, 5000, 0), screen=(HOME_VIEW, 0, 1))[busy]
    put = n.m.u8 if busy == 'dialog' else n.m.u32
    put(at, on)
    n.window(10, 0)
    n.window(10, 0)
    assert n.shown() == 0
    put(at, off)
    for _ in range(SETTLE if busy == 'screen' else 1):
        assert n.shown() == 0
        n.window(10, 0)
    assert n.shown() == 1


@pytest.mark.parametrize('bad', (dict(tag=0x0d5a), dict(words=WORD - 1), dict(magic=0)))
def test_other_frames_are_left(n, bad):
    n.frame(0, count=99, **bad)
    n.ticks(2 * WINDOW)
    assert n.shown() == 0


def test_the_count_wraps(m4emu, base):
    n = Notice(m4emu, base)
    n.n[1] = 0xfffe
    n.frame(1)
    n.ticks(WINDOW)                     # the jump to 0xfffe itself is a rise: it shows
    assert n.shown() == 1
    n.clear()
    for _ in range(REARM):
        n.window(0, 0)
    n.window(0, 4)
    assert n.shown() == 1
    n.window(0, 5)
    assert n.shown() == 2


def test_it_stays_two_seconds(n):
    n.window(5, 0)
    t = 0
    while n.left() and not n.m.calls(HIDE):
        n.ticks(1)
        t += 1
        assert t < 400
    assert 198 <= t <= 203


def test_a_burst_of_held_up_ticks_does_not_cut_it_short(n):
    n.window(5, 0)
    n.ticks(250, us=0)
    assert n.left() > 150


def test_another_message_keeps_its_own_time(n):
    n.window(5, 0)
    n.m.write(FRAME + 0x1000, b'Too many\0')
    n.m.u32(TEXT, FRAME + 0x1000)
    n.m.u32(LEFT, 30)
    n.ticks(10)
    assert n.left() == 20


def test_entry0(base):
    """Beyond segment 0 only the message tick's pointer changes."""
    a, b = im.entry0(base), im.entry0(base, 'overload_guard')
    assert im.changed(a, b) and all(TICK_LIT <= lo and hi <= TICK_LIT + 4 for lo, hi in im.changed(a, b))
    assert struct.unpack('<I', im.read(a, RX_LIT, 4))[0] == RX_STOCK | 1
