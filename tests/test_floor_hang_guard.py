"""floor_overlay feature hang_guard (tools/patch_floor_hang_guard.py, src/m4/floor/floor_hang_guard.s) on both Floor bases, built
through floor_overlay: the vector table, and the restart in the emulator, entered through the HardFault vector.
Not covered: a real fault, the reset itself and whether the record's words come through it (a unit)."""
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
    nothing else in Entry 0 changes but the table's reserved word, which keeps the first eight's sum."""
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
    assert im.changed(a, b) == [[hg.STACK_MOV + 2, hg.STACK_MOV + 3], [hg.STACK_LIT, hg.STACK_LIT + 4]]    # beyond segment 0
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
