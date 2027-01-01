"""floor_overlay feature hang_guard (tools/patch_floor_hang_guard.py, src/m4/floor/floor_hang_guard.s) on both Floor bases, built
through floor_overlay: the vector table, and in the emulator the restart, entered through the HardFault vector, the notify builder and
the DSP links' methods.
Not covered: a real fault, the reset itself and whether the record's words come through it, two tasks at once on a link (a unit)."""
import functools
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for d in ('tools', 'tools/sharc', 'tests'):
    sys.path.insert(0, str(ROOT / d))
import floor_budget as bud  # noqa: E402
import floor_choice as fc  # noqa: E402
import floor_images as im  # noqa: E402
import floor_overlay as fo  # noqa: E402
import m4asm  # noqa: E402
import patch_floor_hang_guard as hg  # noqa: E402
from patch_floor_mirror import CAVE_END  # noqa: E402

pytestmark = pytest.mark.firmware
RECORD, MAGIC, EARLY = 0x1008c000, 0x31524748, 6_000_000     # 60 s of the SysTick's count
RESET = 0x40053100


@pytest.fixture(params=['stock', 'unbound'])
def base(request):
    if im.base(request.param) is None:
        pytest.skip(f'{im.VARS[request.param]} not set or no clang')
    return request.param


def test_every_build_has_it(base):
    assert fc.AUTO['hang_guard'](base, set()) and 'hang_guard' in fo.FEATURES


def test_image(base):
    """36 vectors go to the restart (HardFault, NMI, MemManage, BusFault, UsageFault, SVCall, DebugMonitor and 29 interrupts) and
    nothing else in Entry 0 changes but the table's reserved word, which keeps the first eight's sum, the Requests task's stack, the notify
    builder's block allocator and the links' methods."""
    a, b = im.entry0(base), im.entry0(base, 'hang_guard')
    n = (hg.VECTORS_END - 0x10000000) // 4
    old, new = hg.words(a, 0x10000000, n), hg.words(b, 0x10000000, n)
    code, sym = m4asm.assemble_module(hg.SRC)
    restart = new[3]
    assert restart & 1 and im.read(b, restart - 1 - sym['hg_restart'], len(code)) == bytes(code)
    for k, (o, v) in enumerate(zip(old, new)):
        if k != 7:
            assert v == (restart if k >= 2 and o in (hg.HARDFAULT[1], *hg.BKPTS) else o), k
    assert new.count(restart) == 36 and not set(new) & {hg.HARDFAULT[1], *hg.BKPTS}
    assert sum(old[:8]) & 0xffffffff == sum(new[:8]) & 0xffffffff == hg.SUM_IS
    beyond = [(lo, hi) for lo, hi in im.changed(a, b)]                 # beyond segment 0
    assert {(hg.STACK_MOV + 2, hg.STACK_MOV + 3), (hg.STACK_LIT, hg.STACK_LIT + 4)} <= set(beyond)
    blocks = [(lo, hi) for lo, hi in beyond if hg.NOTIFY_BLOCKS <= lo < hi <= hg.NOTIFY_BLOCKS + 20]
    assert blocks and len(beyond) == 2 + len(blocks)
    seg0 = bytearray(im.read(a, 0x10000000, 0x11870))
    seg0[:4 * n] = im.read(b, 0x10000000, 4 * n)
    at = hg.LINK_TABLE - 0x10000000
    seg0[at:at + 4 * hg.LINK_METHODS] = im.read(b, hg.LINK_TABLE, 4 * hg.LINK_METHODS)
    assert im.read(b, 0x10000000, len(seg0)) == bytes(seg0)
    assert bud.NEEDS['hang_guard'] == dict(m4=len(code) + hg.STACK + 4)


def test_the_requests_task_gets_the_larger_stack(m4emu, base):
    """The stock's own set-up of the task, run: 8 KB, aligned to 8, zeros in the image, behind the module and inside segment 0."""
    a, b = im.entry0(base), im.entry0(base, 'hang_guard')
    for e0, size in ((a, 0x1000), (b, 0x2000)):
        m = im.machine(m4emu, e0)
        obj, seen = 0x29f00000, []
        m.stub(0x280e93fc, lambda uc: seen.append((m.u32(obj + 0x24), m.u32(obj + 0x28))) or 0)
        m.call(0x280eb534, obj)
        (stack, n), = seen
        assert n == size and stack % 8 == 0
    restart = hg.words(b, hg.HARDFAULT[0], 1)[0]
    assert restart < stack and stack + n <= CAVE_END and im.read(b, stack, n) == bytes(n)


def test_not_twice_and_not_over_another_table(base):
    out = hg.patch(im.base(base), lambda *_: None)
    with pytest.raises(SystemExit, match='is not stock'):
        hg.patch(out, lambda *_: None)
    with pytest.raises(SystemExit, match='vector table is not stock'):
        hg.patch(im.poked(im.base(base), 0x1000001c), lambda *_: None)
    with pytest.raises(SystemExit, match='is not stock'):
        hg.patch(im.poked(im.base(base), 0x28114da8), lambda *_: None)


def test_no_stock_code_names_the_record(base):
    """No word of the image points into the 16 KB of SRAM around the record that no segment loads, but halves of instructions."""
    e0 = im.entry0(base, 'hang_guard')
    hits = [a for p, n, dst in im.pg._segments(e0) for a in range(0, n - 3, 4)
            if 0x1008ba40 <= struct.unpack_from('<I', e0, p + a)[0] < 0x1008f800 and dst != 0x28000000]
    assert len(hits) == 1, 'the module\'s own literal'


def record(n, magic=MAGIC):
    return struct.pack('<3I', magic, n, ~(magic + n) & 0xffffffff)


@functools.lru_cache(maxsize=None)
def built(name):
    return im.entry0(name, 'hang_guard')


def fault(m4emu, name, words, clock):
    """The restart with words at RECORD and the SysTick's count at clock -> whether it reset the core, and the words it left. Both
    ways it ends in its b ., with the interrupts off and the stack untouched."""
    e0 = built(name)
    m = im.machine(m4emu, e0)
    m.map(0x40053000, 0x1000)
    m.write(RECORD, words), m.write(hg.CLOCK, struct.pack('<Q', clock))
    m.u32(RESET, 0)
    sp = 0x20000800                     # a stack that must not be used: its words are looked at
    m.write(sp - 64, b'\xa5' * 128)
    m.reg('sp', sp)
    m.uc.emu_start(hg.words(e0, hg.HARDFAULT[0], 1)[0], 0, count=1000)
    assert m.stray is None and m.reg('sp') == sp and m.read(sp - 64, 128) == b'\xa5' * 128
    assert m.read(m.reg('pc'), 2) == bytes.fromhex('fee7')
    return m.u32(RESET) == 1, m.read(RECORD, 12)


def test_the_third_early_fault_in_a_row_stops_and_the_next_power_cycle_starts_over(m4emu, base):
    words, seen = bytes(12), []
    for _ in range(4):
        reset, words = fault(m4emu, base, words, EARLY - 1)
        seen.append((reset, words))
    assert seen == [(True, record(1)), (True, record(2)), (False, record(0)), (True, record(1))]


@pytest.mark.parametrize('clock', [EARLY, 1 << 32])                  # 60 s; 11.9 h, when the low word has wrapped
def test_a_late_fault_ends_the_row(m4emu, base, clock):
    assert fault(m4emu, base, record(2), clock) == (True, record(0))


@pytest.mark.parametrize('words', [record(2, magic=MAGIC ^ 1), record(2)[:8] + bytes(4), record(3), record(0xffffffff),
                                   bytes.fromhex('a5') * 12], ids=['magic', 'check', 'three', 'huge', 'garbled'])
def test_a_record_that_does_not_agree_counts_as_none(m4emu, base, words):
    assert fault(m4emu, base, words, EARLY - 1) == (True, record(1))


def test_the_clock_is_the_systick_count(m4emu, base):
    """The stock's own SysTick handler counts at CLOCK, one a call."""
    m = im.machine(m4emu, built(base))
    m.map(0xe0001000, 0x1000)
    m.write(hg.CLOCK, struct.pack('<Q', 0xffffffff))
    m.call(hg.words(built(base), 0x1000003c, 1)[0] & ~1)
    assert struct.unpack('<Q', m.read(hg.CLOCK, 8)) == (1 << 32,)


BUILDER, MESSAGE_ALLOC, BLOCKS, MESSAGE, POOL = 0x280eb4c0, 0x280e9480, 0x280e9554, 0x29f00000, 0x29f10000


def notify(m4emu, e0, message, free=0, pool=1):
    """The notify builder of Entry 0 e0 for 100 bytes, the message allocator giving message, the blocks' search free and the pool's
    bitmap pool -> (its result, the search's calls)."""
    m, asked = im.machine(m4emu, e0), []
    m.stub(MESSAGE_ALLOC, lambda m: m.reg('r0', message))
    m.stub(BLOCKS, lambda m: (asked.append((m.reg('r0'), m.reg('r1'), m.reg('r2'))), m.reg('r0', free)))
    m.u32(hg.words(e0, hg.NOTIFY_BLOCKS + 20, 1)[0], pool)
    return m.call(BUILDER, POOL, 100, 0x280eb8f0, 0), asked


def test_no_message_is_answered_as_no_block(m4emu, base):
    """Stock searches the blocks of a null message: it takes the lock at (the word at 0x40) + 0x4004."""
    assert notify(m4emu, im.entry0(base), 0, free=-1) == (0, [(0, 100, 0)])
    assert notify(m4emu, built(base), 0) == (0, [])


@pytest.mark.parametrize('case, want', [({}, (MESSAGE, [(MESSAGE, 100, 0)])), (dict(free=-1), (0, [(MESSAGE, 100, 0)])),
                                        (dict(pool=0xffffffff), (0, []))], ids=['a block', 'none free', 'no pool'])
def test_with_a_message_the_builder_works_as_stock(m4emu, base, case, want):
    assert notify(m4emu, im.entry0(base), MESSAGE, **case) == notify(m4emu, built(base), MESSAGE, **case) == want


LOCK, UNLOCK, LINK_LOCK = 0x10089148, 0x10089168, 0x28156d20
LINK, STREAM, STREAM_CLASS, STREAM_WRITE = 0x29f00100, 0x29f00200, 0x29f00300, 0x29f00400
SOURCE, SOURCE_CLASS, SOURCE_READ, DATA = 0x29f00500, 0x29f00540, 0x29f00580, 0x29f00800
WRITERS = [i for i in range(hg.LINK_METHODS) if i not in hg.LINK_NO_WRITE]
ARGS = {0: (SOURCE, 16, 5, 6), 1: (SOURCE, 16, 5, 6, 7), 2: (5, SOURCE, 16, 6), 23: (DATA, SOURCE, 16, 5), 24: (DATA, 5),
        25: (DATA, DATA + 16, 5), 26: (5, DATA, 6), 27: (DATA, 2), 19: (5, DATA, 16), **{i: (5, 6, DATA, 16) for i in (6, 7, 10, 17)}}


def send(m4emu, e0, i, fails=False, locked=0):
    """The links' method i of Entry 0 e0 over a stream -> (its result, the lock, the writes and the unlock in order)."""
    m, log = im.machine(m4emu, e0), []
    m.stub(LOCK, lambda m: (log.append(('lock', m.reg('r0'))), m.reg('r0', locked)))
    m.stub(UNLOCK, lambda m: log.append(('unlock', m.reg('r0'))))
    for report in (0x28109ce8, 0x28109a84):             # the stock's error reports
        m.stub(report, lambda m: None)

    def write(m):
        n = m.reg('r2')
        log.append(('write', bytes(m.read(m.reg('r1'), n))))
        m.reg('r0', 0xffffffff if fails else n)
    m.stub(STREAM_WRITE, write)
    m.stub(SOURCE_READ, lambda m: m.reg('r0', m.reg('r2')))
    for at, v in ((LINK + 4, STREAM), (STREAM, STREAM_CLASS), (STREAM_CLASS + 4, STREAM_WRITE | 1), (SOURCE, SOURCE_CLASS),
                  (SOURCE_CLASS, SOURCE_READ | 1)):
        m.u32(at, v)
    m.write(DATA, bytes(range(64)))
    args = ARGS.get(i, (5, 6, 7, 8))
    for k, value in enumerate(args[3:]):
        m.u32(m4emu.STACK_TOP + 4 * k, value)
    return m.call(hg.words(e0, hg.LINK_TABLE + 4 * i, 1)[0] & ~1, LINK, *args[:3]), log


@pytest.mark.parametrize('i', WRITERS)
def test_a_message_to_a_dsp_goes_out_whole_under_the_links_lock(m4emu, base, i):
    stock_result, stock = send(m4emu, im.entry0(base), i)
    result, ours = send(m4emu, built(base), i)
    assert stock and {kind for kind, _ in stock} == {'write'}                   # stock: no lock around the message's writes
    assert result == stock_result
    assert ours == [('lock', LINK_LOCK), *stock, ('unlock', LINK_LOCK)]


def test_a_message_that_fails_lets_the_lock_go(m4emu, base):
    assert [kind for kind, _ in send(m4emu, built(base), 19, fails=True)[1]] == ['lock', 'write', 'unlock']


def test_a_lock_that_is_refused_is_not_let_go(m4emu, base):
    assert [kind for kind, _ in send(m4emu, built(base), 19, locked=0xffffffff)[1]] == ['lock', 'write', 'write', 'write']


def test_the_links_other_methods_are_stock(base):
    old, new = (hg.words(e0, hg.LINK_TABLE, hg.LINK_METHODS) for e0 in (im.entry0(base), built(base)))
    assert [i for i, (o, n) in enumerate(zip(old, new)) if o == n] == list(hg.LINK_NO_WRITE)


def test_the_batched_sends_take_the_same_lock(base):
    """The stock's own literals of it, and no word but the table refers to a method."""
    e0 = im.entry0(base)
    assert {hg.words(e0, at, 1)[0] for at in (0x1000cfd0, 0x1000dbe0, 0x1000def4, 0x1000e290)} == {LINK_LOCK}
    methods = set(hg.words(e0, hg.LINK_TABLE, hg.LINK_METHODS))
    table = range(hg.LINK_TABLE, hg.LINK_TABLE + 4 * hg.LINK_METHODS)
    assert not [dst + a for p, n, dst in im.pg._segments(e0) for a in range(0, n - 3, 4)
                if dst + a not in table and struct.unpack_from('<I', e0, p + a)[0] in methods]
