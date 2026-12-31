"""floor_overlay feature edit_keep (tools/patch_floor_edit_keep.py, src/m4/floor/floor_edit_keep.s) on both Floor bases, as
tests/test_edit_keep.py on the Stomp: what it notes of the edit buffer's blocks before HX Edit's whole-preset write, and what it
puts into a block's record as the loader applies it.
The built image's own Entry 0 runs in the emulator, entered at the stock's call of the rebuild's function: its jump, the module, the
stock function's rest. In place of the parse that runs inside it (0x28106a24), a small loop calls the record's apply for each
record, through its jump and the module, to the stock function's ninth byte, where it returns. The block model is stubbed.
The preset written is a real one (tools/hx_ctl.py encode_preset): the module reads its models with the stock's own parser.
Gegenproben: without the rebuild a record stays as it is; the stock images apply a short record short.
Not covered: HX Edit's write on the unit (muetze's test). Checked 2026-12-30."""
import re
import struct

import pytest

import floor_images as fi
import hx_ctl
import m4asm
import patch_floor_edit_keep as ek
from floor_images import machine

pytestmark = pytest.mark.firmware
CASES = [('stock', 'edit_keep'), ('stock', 'click,dsp_meter,inst_level,long_press,save_fix,blocks_off,edit_keep'),
         ('stock', 'di_blend,fx_gate,gate_sidechain,gr,edit_keep'),       # DI Blend's jump at the record's apply before ours
         ('unbound', 'edit_keep'), ('unbound', 'click,dsp_meter,inst_level,long_press,save_fix,blocks_off,edit_keep')]
CONTEXT, BLOCK_INFO, PARAM_READ, MEMSET = 0x28114a1c, 0x28148ccc, 0x2814a834, 0x28155f34
PARSE, LOCK, UNLOCK, MODEL_GET = 0x28106a24, 0x2813e63c, 0x281474dc, 0x281474c0
LOOP_AT, RECORDS, KINDPATH, COUNT, MODEL = 0x29f00000, 0x29f10000, 0x29f08000, 0x29f08010, 0x29f09000
ONE_PATH, THE_PATH = 0x28091eac, 0x28091e88
STREAM = 0x29f40000
SIZE = 0x122
RECORDS_A_PATH, EFFECT, LOOPER, EMPTY = 20, 6, 7, 8
FLOAT, BOOL = 3, 1
FX_LOOP, NOISE_GATE, NO_BLOCK = 141, 123, 0xffffffff
EQU = dict(re.findall(r'^\.equ (\w+), (\d+)', open(ek.SRC).read(), re.M))
FIRST, MOST, NOTES = int(EQU['FIRST']), int(EQU['MOST']), int(EQU['NOTES'])
LOOP_SRC = f'''.syntax unified
.thumb
.thumb_func
loop:
    push {{r4-r6, lr}}
    ldr r4, ={RECORDS:#x}
    ldr r5, ={COUNT:#x}
    ldr r5, [r5]
1:  cbz r5, 2f
    ldr r0, ={MODEL:#x}
    ldr r1, ={KINDPATH:#x}
    mov r2, r4
    ldr r3, ={ek.APPLY | 1:#x}
    blx r3
    add r4, r4, #{SIZE:#x}
    subs r5, #1
    b 1b
2:  movs r0, #0x55
    pop {{r4-r6, pc}}
.ltorg
'''


def value(v):
    """A record's value: {u8 type, u32 value}."""
    return bytes([BOOL]) + struct.pack('<I', v) if isinstance(v, bool) else bytes([FLOAT]) + struct.pack('<f', v)


def values(*vs):
    return [value(v) for v in vs]


def record(pid, first, vals, kind=6):
    body = b''.join(vals)
    raw = bytes([kind]) + bytes(5) + struct.pack('<I', pid & 0xffffffff) + bytes(6) + bytes([len(vals), first]) + body
    return raw + b'\xee' * (SIZE - len(raw))


def section(path, blocks, raw=False):
    """A path of a written preset, blocks: [(record's kind, preset ID)] behind its input; raw: as the records themselves."""
    blocks = [(0, None), *blocks]
    blocks += [(EMPTY, None)] * (RECORDS_A_PATH - len(blocks))
    if raw:
        return (bytes([path]) + b''.join(record(-1 if pid is None else pid, 0, [], kind) for kind, pid in blocks)).decode('latin-1')
    return {21: path, 22: [{19: kind, 20: None if pid is None else {9: 1, 10: True, 24: {25: pid}}} for kind, pid in blocks]}


def preset(first, second=(), magic='l6-helix\0'):
    return hx_ctl.encode_preset(magic, {0: section(0, first), 1: section(1, second)})


class Unit:
    """The emulated M4; blocks: {position: (preset ID, its first list's values)}, the edit buffer before the write; with a third
    item, the values the read gives past that list (a synced block's, docs/research/features/edit-keep.md)."""

    def __init__(self, m4emu, e0, tmp_path, blocks):
        self.m, self.blocks, self.seen, self.one_path = machine(m4emu, e0), blocks, [], None
        self.counts = {}                # {position: the info's count}, where it is not the list's
        m = self.m
        src = tmp_path / 'loop.s'
        src.write_text(LOOP_SRC)
        m.load(LOOP_AT, m4asm.assemble_module(str(src))[0])
        m.stub(CONTEXT, lambda m: m.reg('r0', 0x1234))
        m.stub(BLOCK_INFO, self.info)
        m.stub(PARAM_READ, self.param)
        m.stub(ONE_PATH, lambda m: m.reg('r0', int(self.one_path is not None)))
        m.stub(THE_PATH, lambda m: m.reg('r0', self.one_path or 0))
        for fn in (LOCK, UNLOCK, MODEL_GET):
            m.stub(fn)
        m.stub(PARSE, code=bytes.fromhex('5ff800f0') + struct.pack('<I', LOOP_AT | 1))
        # the apply's rest: vpop {d8}; pop.w {r4-r11, pc}
        m.stub(ek.APPLY + 8, self.applied, code=bytes.fromhex('bdec028b bde8f08f'))

    def info(self, m):
        """As the firmware's: 0 at an empty position too, with the model -1."""
        block = self.blocks.get(m.reg('r1'), (NO_BLOCK,))
        m.write(m.reg('r2') + 1, struct.pack('<I', block[0]))
        if len(block) > 1:              # the first list's count, as a preset holds it
            m.write(m.reg('r2') + 0x1c, struct.pack('<I', self.counts.get(m.reg('r1'), len(block[1]))))
        m.reg('r0', 0)

    def param(self, m):
        request = m.reg('r2')
        assert m.u32(request) == 0xfffffffe and m.read(request + 8, 1) == b'\0', 'a parameter by its index, in the first list'
        assert m.stack_args(2) == [0, 0]
        assert m.reg('r1') in self.blocks, 'an empty position has no values to read'
        vals, index = [v for part in self.blocks[m.reg('r1')][1:] for v in part], m.u32(request + 4)
        if index >= len(vals):
            return m.reg('r0', -3)
        m.write(m.reg('r3'), vals[index])
        m.reg('r0', 0)

    def applied(self, m):
        assert (m.reg('r0'), m.reg('r1')) == (MODEL, KINDPATH), "the stock function gets its caller's arguments"
        self.seen.append(m.read(m.reg('r2'), SIZE))

    def write(self, *records, armed=True, stream=None):
        """HX Edit's write of a preset with these records -> [(count, first list's count, values)] as the stock applies them.
        stream: the preset, else one with the records' blocks, up to 16 on path 1 and the rest on path 2."""
        m = self.m
        blocks = [(raw[0], struct.unpack_from('<I', raw, 6)[0]) for raw in records]
        stream = stream or preset(blocks[:16], blocks[16:])
        m.write(STREAM, stream)
        m.write(RECORDS, b''.join(records))
        m.u32(COUNT, len(records))
        self.seen.clear()
        assert m.call(ek.REBUILD if armed else LOOP_AT, STREAM, len(stream)) == 0x55, "the stock function's result comes back"
        assert len(self.seen) == len(records) and m.read(STREAM, len(stream)) == stream
        out = []
        for raw, was in zip(self.seen, records):
            n = raw[0x10]
            assert raw[:0x10] == was[:0x10], "the record's head is kept"
            assert raw[0x12 + 5 * n:] == was[0x12 + 5 * n:], 'nothing past the values is written'
            out.append((n, raw[0x11], [raw[0x12 + 5 * i: 0x17 + 5 * i] for i in range(n)]))
        return out


LOOP = values(0.0, 0.0, 1.0, True, -37.0, 0.3)          # Send, Return, Mix, Gate, Thresh, Decay; Trails is its second list
GATE = values(-41.0, 0.25, 0.0, True)                   # Threshold, Decay, Level, Input SC
TRAILS = values(False)
SHORT = values(-41.0, 0.25, 0.0)
BLOCKS = {1: (FX_LOOP, LOOP), 2: (NOISE_GATE, GATE)}
SHORT_LOOP = values(0.0, 0.0, 1.0)
SAME = preset([(EFFECT, FX_LOOP), (EFFECT, NOISE_GATE)])
OTHER_MODEL = 122


@pytest.fixture(params=CASES, ids=lambda c: f'{c[0]}-{c[1].count(",") + 1}')
def unit(request, m4emu, tmp_path):
    return lambda blocks: Unit(m4emu, fi.entry0(*request.param), tmp_path, blocks)


def test_the_added_knobs_come_back(unit):
    """FX Loop: the gate's knobs go before its second list; Noise Gate: Input SC. A record with every knob stays as it is."""
    u = unit(BLOCKS)
    assert u.write(record(NOISE_GATE, 3, SHORT), record(FX_LOOP, 3, values(0.0, 0.0, 1.0) + values(True))) == [
        (4, 4, GATE), (7, 6, LOOP + values(True))]
    full = values(-6.0, 0.5, 1.0, False)
    assert u.write(record(NOISE_GATE, 4, full), stream=SAME) == [(4, 4, full)]


def looks(u, stream):
    """Whether a preset written gives the Noise Gate's record its added knob."""
    (n, first, vals), = u.write(record(NOISE_GATE, 3, SHORT), stream=stream)
    assert (n, first, vals) in ((3, 3, SHORT), (4, 4, GATE))
    return n == 4


@pytest.mark.parametrize('first, second', [
    ([(EFFECT, OTHER_MODEL), (EFFECT, NOISE_GATE)], []), ([(EFFECT, NOISE_GATE)], []), ([], [(EFFECT, NOISE_GATE)]),
    ([(EFFECT, FX_LOOP), (EFFECT, NOISE_GATE), (EFFECT, OTHER_MODEL)], []), ([(EFFECT, FX_LOOP), (EFFECT, NOISE_GATE)], [(EFFECT, NOISE_GATE)]),
    ([(EFFECT, NOISE_GATE)] * 2, []), ([(EFFECT, FX_LOOP), (EFFECT, 0x10000 + NOISE_GATE)], []),
    ([(LOOPER, FX_LOOP), (LOOPER, NOISE_GATE), (LOOPER, 9)], [])],
    ids=['another model', 'one less', 'one less, path 2', 'one more', 'one twice', 'one for the other', 'a larger ID', 'no effect'])
def test_another_preset_takes_nothing(unit, first, second):
    """A preset with other blocks written whole, one of them of a noted model with bit-identical stock values: it keeps its own."""
    u = unit(BLOCKS)
    assert not looks(u, preset(first, second))
    assert looks(u, SAME), 'the next write is told apart anew'


@pytest.mark.parametrize('first, second', [([NOISE_GATE, FX_LOOP], []), ([FX_LOOP], [NOISE_GATE]), ([NOISE_GATE], [FX_LOOP]), ([], [FX_LOOP, NOISE_GATE])])
def test_the_blocks_may_be_anywhere(unit, first, second):
    """A block dragged to another place or to the other path: the preset's models are the same."""
    assert looks(unit(BLOCKS), preset(*([(EFFECT, pid) for pid in path] for path in (first, second))))


def test_a_looper_does_not_count(unit):
    """Its record has another form; noted or not, the effects decide."""
    both = [(EFFECT, FX_LOOP), (EFFECT, NOISE_GATE), (LOOPER, None)]
    assert looks(unit(BLOCKS), preset(both)) and looks(unit(BLOCKS | {25: (460, values(1.0))}), preset(both))
    assert not looks(unit(BLOCKS | {25: (460, values(1.0)), 26: (461, values(1.0))}), preset(both))


def test_the_records_themselves_in_the_preset(unit):
    """The stock takes a path as its records' bytes too."""
    def raw(*pids):
        stream = hx_ctl.encode_preset('l6-helix\0', {0: 0, 1: section(1, [])})
        body = b'\xda\x16\xa9' + section(0, [(EFFECT, pid) for pid in pids], raw=True).encode('latin-1')
        at = stream.index(b'\0\0', 61) + 1                # section 0's value
        grown = struct.pack('<12I', *(w + (len(body) - 1 if i > 1 else 0) for i, w in enumerate(struct.unpack_from('<12I', stream, 13))))
        return stream[:13] + grown + stream[61:at] + body + stream[at + 1:]
    u = unit(BLOCKS)
    assert looks(u, raw(NOISE_GATE, FX_LOOP)) and not looks(u, raw(NOISE_GATE, OTHER_MODEL))


def test_a_preset_it_cannot_read_takes_nothing(unit):
    u = unit(BLOCKS)
    assert not looks(u, preset([(EFFECT, FX_LOOP), (EFFECT, NOISE_GATE)], magic='l6-helix'))
    assert not looks(u, hx_ctl.encode_preset('l6-helix\0', {0: 'no path', 1: section(1, [])}))


@pytest.mark.parametrize('live', [0, 1])
def test_with_one_path_a_preset(unit, live):
    """Preset Spillover: a preset is its first path, on whichever the unit plays; what the other still has is another preset's."""
    here, there = 20 * live + 1, 21 - 20 * live
    u = unit({here: (NOISE_GATE, GATE), there: (FX_LOOP, LOOP)})
    u.one_path = live
    assert looks(u, preset([(EFFECT, NOISE_GATE)], [(EFFECT, OTHER_MODEL)]))
    assert not looks(u, preset([(EFFECT, NOISE_GATE), (EFFECT, FX_LOOP)]))
    assert u.write(record(FX_LOOP, 3, SHORT_LOOP), stream=preset([(EFFECT, NOISE_GATE)])) == [(3, 3, SHORT_LOOP)]


@pytest.mark.parametrize('name', ['stock', 'unbound'])
def test_the_stock_applies_the_short_record(m4emu, tmp_path, name):
    e0 = fi.entry0(name)
    m = machine(m4emu, e0)
    assert m.read(ek.APPLY, 8) == ek.JUMPS[1][1] and m.read(ek.REBUILD, 8) == ek.JUMPS[0][1]
    u = Unit(m4emu, e0, tmp_path, BLOCKS)
    assert u.write(record(NOISE_GATE, 3, SHORT)) == [(3, 3, SHORT)]


def test_a_record_no_note_holds_is_left_alone(unit):
    u = unit(BLOCKS)
    other, wrong = values(-12.0, 0.25, 0.0), values(-6.0, 0.0, 1.0) + TRAILS
    assert u.write(record(NOISE_GATE, 3, other), record(FX_LOOP, 3, wrong), record(NOISE_GATE, 3, SHORT, kind=1),
                   record(122, 3, SHORT), record(-1, 3, SHORT), record(0x10000 + NOISE_GATE, 3, SHORT),
                   record(NOISE_GATE, 3, SHORT), record(NOISE_GATE, 3, SHORT), stream=SAME) == [
        (3, 3, other), (4, 3, wrong)] + [(3, 3, SHORT)] * 4 + [(4, 4, GATE), (3, 3, SHORT)], 'a noted block serves one record'


def test_nothing_without_the_whole_preset_write(unit):
    """A preset load applies its records through the same function: before a write and after one they stay as they are."""
    u = unit(BLOCKS)
    assert u.write(record(NOISE_GATE, 3, SHORT), armed=False) == [(3, 3, SHORT)]
    assert u.write(record(FX_LOOP, 3, SHORT_LOOP + TRAILS), stream=SAME) == [(7, 6, LOOP + TRAILS)]
    assert u.write(record(NOISE_GATE, 3, SHORT), armed=False) == [(3, 3, SHORT)]


def test_every_position_of_both_paths_is_noted(unit):
    """32 blocks of one model, each with its own values, written back in the other order: each keeps its own added knob."""
    positions = [p + 10 * row for row in range(4) for p in range(1, 9)]
    blocks = {p: (NOISE_GATE, values(-float(p), 0.25, 0.0, p % 2 == 1) + values(float(p))) for p in positions}
    u = unit(blocks)
    got = u.write(*(record(NOISE_GATE, 3, blocks[p][1][:3]) for p in reversed(positions)))
    assert [r[1] for r in u.m.calls(BLOCK_INFO)] == positions and len(positions) == NOTES
    assert got == [(5, 5, blocks[p][1]) for p in reversed(positions)]


def test_a_second_write_notes_the_blocks_again(unit):
    u = unit(BLOCKS)
    u.write(record(NOISE_GATE, 3, SHORT), stream=SAME)
    u.blocks = {35: (NOISE_GATE, values(-9.0, 0.1, 0.0, False))}
    theirs = SHORT_LOOP + TRAILS
    assert u.write(record(NOISE_GATE, 3, values(-9.0, 0.1, 0.0)), record(FX_LOOP, 3, theirs), stream=preset([(EFFECT, NOISE_GATE)])) == [
        (4, 4, values(-9.0, 0.1, 0.0, False)), (4, 3, theirs)]


DELAY = values(0.375, 0.48, True, 0.28, 0.2, 0.0, 1.0, 0.272, 0.1, 3.0, 5.0, True)     # a delay's twelve; Trails is its second list
DELAY_ID = 86


def test_a_read_that_goes_on_past_the_first_list_is_not_noted(unit):
    """The unit's own preset written back whole: a delay's thirteenth value read must not make its record's twelve look short, or
    the loader drops the whole preset over the value put in. A block beside it still gets its added knobs."""
    u = unit({3: (DELAY_ID, DELAY, values(False)), 24: (FX_LOOP, LOOP, TRAILS)})
    theirs = DELAY + values(False)
    assert u.write(record(DELAY_ID, 12, theirs), record(FX_LOOP, 3, SHORT_LOOP + values(True))) == [
        (13, 12, theirs), (7, 6, LOOP + values(True))]
    assert len(u.m.calls(PARAM_READ)) == 12 + 6, 'as many reads as the infos count'


def test_a_read_that_fails_before_the_infos_count_ends_the_note(unit):
    u = unit({1: (NOISE_GATE, GATE)})
    u.counts[1] = 9
    assert u.write(record(NOISE_GATE, 3, SHORT)) == [(4, 4, GATE)]
    assert len(u.m.calls(PARAM_READ)) == 5


@pytest.mark.parametrize('extra, grows', [(MOST - FIRST, True), (MOST - FIRST + 1, False)])
def test_a_record_grows_to_its_most_values_and_no_further(unit, extra, grows):
    """The note holds FIRST values of a longer list; the record's values end where its second model's begin."""
    assert 0x12 + 5 * MOST == 0x99
    long = values(*[float(i) for i in range(FIRST + 6)])
    u = unit({38: (NOISE_GATE, long)})
    second = values(*[100.0 + i for i in range(extra)])
    want = (MOST, FIRST, long[:FIRST] + second) if grows else (3 + extra, 3, long[:3] + second)
    assert u.write(record(NOISE_GATE, 3, long[:3] + second)) == [want]
    assert len(u.m.calls(PARAM_READ)) == FIRST


def test_di_blend_still_gets_every_record():
    """Both features jump at the record's apply: ours is the function's, and it goes on to DI Blend's entry."""
    alone, both = fi.entry0('stock', 'di_blend'), fi.entry0('stock', 'di_blend,edit_keep')
    theirs, ours = fi.read(alone, ek.APPLY, 8), fi.read(both, ek.APPLY, 8)
    assert theirs[:4] == ours[:4] == bytes.fromhex('5ff800f0') and theirs[4:] != ours[4:]
    start = struct.unpack('<I', ours[4:])[0] & ~1
    assert theirs[4:] in fi.read(both, start, 0x400)


@pytest.mark.parametrize('name', ['stock', 'unbound'])
def test_only_the_two_entries_change(name):
    a, b = fi.entry0(name), fi.entry0(name, 'edit_keep')
    runs = fi.changed(a, b)
    assert len(runs) == 2 and all(any(fn <= lo and hi <= fn + 8 for fn, _, _ in ek.JUMPS) for lo, hi in runs), runs
    assert fi.target(b, ek.REBUILD_CALL) == ek.REBUILD
