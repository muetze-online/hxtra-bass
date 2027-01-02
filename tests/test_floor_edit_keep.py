"""floor_overlay feature edit_keep (tools/patch_floor_edit_keep.py, src/m4/floor/floor_edit_keep.s) on both Floor bases, as
tests/test_edit_keep.py on the Stomp: what it notes of the edit buffer's blocks before HX Edit's whole-preset write, and what it
puts into a block's record as the loader applies it.
The built image's own Entry 0 runs in the emulator, entered at the stock's call of the rebuild's function: its jump, the module, the
stock function's rest. The preset written is a real one (tools/hx_ctl.py encode_preset), and it is loaded as the stock does it
(0x280fdeb4): path 2 first, each path's records parsed by the stock's own 0x280fde28 into the stock's buffer. In place of the load of
those records (0x28137f30), a small loop calls the record's apply for each, at the cell the stock names for its place, through its
jump and the module, to the stock function's ninth byte, where it returns. With TWICE it applies a second row's record at its
column's first-row cell too, as the stock can (0x28144bc0). The block model is stubbed.
Gegenproben: the module that gave the notes as the records came mixed up the twins on two paths; without the rebuild a record stays as it is; the stock images apply a short record short.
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
PATH_LOAD, RECORDS_LOAD, OFFSETS, CELL_OF = 0x280fde28, 0x28137f30, 0x280fdaa4, 0x2813e2e4
LOOP_AT, LOAD_AT, MODEL, ORDER, TWICE, LIVE = 0x29f00000, 0x29f00400, 0x29f09000, 0x29f09100, 0x29f09200, 0x29f09300
ONE_PATH, THE_PATH = 0x28091eac, 0x28091e88
STREAM = 0x29f40000
SIZE = 0x122
RECORDS_A_PATH, EFFECT, LOOPER, EMPTY = 20, 6, 7, 8
FLOAT, BOOL = 3, 1
FX_LOOP, NOISE_GATE, NO_BLOCK = 141, 123, 0xffffffff
EQU = dict(re.findall(r'^\.equ (\w+), (\d+)', open(ek.SRC).read(), re.M))
FIRST, MOST, NOTES = int(EQU['FIRST']), int(EQU['MOST']), int(EQU['NOTES'])
PARSE_SRC = f'''.syntax unified
.thumb
.thumb_func
parse:                              @ (stream, size)
    push {{r4-r7, lr}}
    sub sp, #0x34
    mov r4, r0
    adds r0, #10
    mov r2, sp
    ldr r3, ={OFFSETS | 1:#x}
    blx r3
    ldr r3, ={ONE_PATH | 1:#x}
    blx r3
    movs r5, #1                     @ path 2, then path 1
    cbz r0, 1f
    movs r5, #0                     @ one path: the first, where the unit plays
1:  add r1, sp, r5, lsl #2
    ldrd r0, r1, [r1, #4]
    cbz r0, 2f
    subs r1, r1, r0
    adds r0, r4
    mov r2, r5
    ldr r6, ={LIVE:#x}
    ldr r6, [r6]
    orrs r2, r6
    ldr r3, ={PATH_LOAD | 1:#x}
    blx r3
2:  subs r5, #1
    bpl 1b
    movs r0, #0x55
    add sp, #0x34
    pop {{r4-r7, pc}}
.ltorg
'''
LOAD_SRC = f'''.syntax unified
.thumb
.thumb_func
load:                               @ (model, path, buffer, size)
    push {{r4-r8, lr}}
    sub sp, #8
    mov r4, r1
    adds r5, r2, #1
    movs r6, #0
1:  ldr r7, ={ORDER:#x}
    ldrb r7, [r7, r6]               @ the record's place
    movs r0, #{RECORDS_A_PATH}
    mla r0, r4, r0, r7
    mov r1, sp
    ldr r3, ={CELL_OF | 1:#x}
    blx r3
    movw r3, #{SIZE}
    mla r8, r7, r3, r5
    ldrb r0, [sp]
    cmp r0, #{EFFECT}
    bne 2f
    ldrb.w r0, [r8]
    cmp r0, #{EMPTY}
    beq 2f
    bl 3f
    ldr r0, ={TWICE:#x}
    ldr r0, [r0]
    cbz r0, 2f
    ldr r0, [sp, #4]
    tst r0, #8
    beq 2f
    subs r0, #8
    str r0, [sp, #4]
    bl 3f
2:  adds r6, #1
    cmp r6, #{RECORDS_A_PATH}
    blo 1b
    movs r0, #0
    add sp, #8
    pop {{r4-r8, pc}}
3:  mov r1, sp
    push {{r4, lr}}
    ldr r0, ={MODEL:#x}
    mov r2, r8
    ldr r3, ={ek.APPLY | 1:#x}
    blx r3
    pop {{r4, pc}}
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


PLACES = [*range(1, 9), *range(11, 19)]                  # of a path's records, the effects'


def entry(raw):
    """A record as the preset holds it."""
    kind, pid, n, first = raw[0], struct.unpack_from('<i', raw, 6)[0], raw[0x10], raw[0x11]
    vals = [raw[0x12 + 5 * i: 0x17 + 5 * i] for i in range(n)]
    vals = [bool(v[1]) if v[0] == BOOL else struct.unpack_from('<f', v, 1)[0] for v in vals]
    if kind == LOOPER:
        return {19: kind, 20: {8: pid, 9: 22, 10: False, 7: {2: 4, 3: 4, 4: [0.0, 0.0, 20.0, 20000.0]}}}
    return {19: kind, 20: None if kind == EMPTY else {24: {23: False, 25: pid, 26: -1}, 9: 1, 10: True, 11: {2: n, 3: first, 4: vals},
                                                      12: {2: 0, 3: 0, 4: []}}}


def placed(blocks):
    """A path's twenty records with these in the effects' places, in order; None leaves one empty."""
    out = [record(-1, 0, [], EMPTY)] * RECORDS_A_PATH
    for place, raw in zip(PLACES, blocks):
        out[place] = raw or out[place]
    return out


def section(path, blocks, raw=False):
    """A path of a written preset; raw: as the records themselves."""
    if raw:
        return (bytes([path]) + b''.join(placed(blocks))).decode('latin-1')
    return {21: path, 22: [entry(r) for r in placed(blocks)]}


def preset(first, second=(), magic='l6-helix\0'):
    return hx_ctl.encode_preset(magic, {0: section(0, first), 1: section(1, second)})


class Unit:
    """The emulated M4; blocks: {position: (preset ID, its first list's values)}, the edit buffer before the write; with a third
    item, the values the read gives past that list (a synced block's, docs/research/features/edit-keep.md)."""

    def __init__(self, m4emu, e0, tmp_path, blocks):
        self.m, self.blocks, self.seen, self.one_path = machine(m4emu, e0), blocks, [], None
        self.counts = {}                # {position: the info's count}, where it is not the list's
        m = self.m
        for at, text in ((LOOP_AT, PARSE_SRC), (LOAD_AT, LOAD_SRC)):
            src = tmp_path / f'{at:x}.s'
            src.write_text(text)
            m.load(at, m4asm.assemble_module(str(src))[0])
        m.write(ORDER, bytes(range(RECORDS_A_PATH)))
        m.stub(CONTEXT, lambda m: m.reg('r0', 0x1234))
        m.stub(BLOCK_INFO, self.info)
        m.stub(PARAM_READ, self.param)
        m.stub(ONE_PATH, lambda m: m.reg('r0', int(self.one_path is not None)))
        m.stub(THE_PATH, lambda m: m.reg('r0', self.one_path or 0))
        for fn in (LOCK, UNLOCK, MODEL_GET):
            m.stub(fn)
        m.stub(PARSE, code=bytes.fromhex('5ff800f0') + struct.pack('<I', LOOP_AT | 1))
        m.stub(RECORDS_LOAD, self.loads, code=bytes.fromhex('5ff800f0') + struct.pack('<I', LOAD_AT | 1))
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

    def loads(self, m):
        """A path's records, as the stock's parser left them."""
        self.parsed[m.reg('r1')] = m.read(m.reg('r2') + 1, RECORDS_A_PATH * SIZE)
        self.at = m.reg('r2') + 1, m.reg('r1')

    def applied(self, m):
        assert m.reg('r0') == MODEL, "the stock function gets its caller's arguments"
        at, path = self.at
        place, off = divmod(m.reg('r2') - at, SIZE)
        cell = m.u32(m.reg('r1') + 4)
        assert not off and m.read(m.reg('r1'), 1)[0] == EFFECT and cell >> 4 == path
        self.seen.append((path, place, cell & 15, m.read(m.reg('r2'), SIZE)))

    def write(self, first, second=(), armed=True, stream=None, own=True, twice=False, order=None):
        """HX Edit's write of a preset with these records on its two paths -> {(path, which of its records): (count, first list's
        count, values)}, as the stock applies them last; stream: the preset, where it is not made
        of them; own: the stock parses it into a buffer of its own, so the preset stays as it is."""
        m = self.m
        stream = stream or preset(first, second)
        m.write(STREAM, stream)
        m.write(ORDER, bytes(order or range(RECORDS_A_PATH)))
        m.u32(TWICE, int(twice))
        m.u32(LIVE, self.one_path or 0)
        self.seen.clear()
        self.parsed = {}
        assert m.call(ek.REBUILD if armed else LOOP_AT, STREAM, len(stream)) == 0x55, "the stock function's result comes back"
        assert not own or m.read(STREAM, len(stream)) == stream
        out = {}
        for path, place, cell, raw in self.seen:
            was, n = self.parsed[path][place * SIZE:][:SIZE], raw[0x10]
            assert raw[:0x10] == was[:0x10], "the record's head is kept"
            assert raw[0x12 + 5 * n:] == was[0x12 + 5 * n:], 'nothing past the values is written'
            got = n, raw[0x11], [raw[0x12 + 5 * i: 0x17 + 5 * i] for i in range(n)]
            assert out.setdefault((path, PLACES.index(place)), got) == got, 'applied again it is the same'
        return out

    def one(self, *records, **how):
        """write() of a preset with the records on path 1 -> what each got, in order."""
        return [got for _, got in sorted(self.write(records, **how).items())]


LOOP = values(0.0, 0.0, 1.0, True, -37.0, 0.3)          # Send, Return, Mix, Gate, Thresh, Decay; Trails is its second list
GATE = values(-41.0, 0.25, 0.0, True)                   # Threshold, Decay, Level, Input SC
TRAILS = values(False)
SHORT = values(-41.0, 0.25, 0.0)
BLOCKS = {1: (FX_LOOP, LOOP), 2: (NOISE_GATE, GATE)}
SHORT_LOOP = values(0.0, 0.0, 1.0)
OTHER_MODEL = 122
NOTHING, LOOPERS = None, lambda pid=504: record(pid, 0, [], LOOPER)


def gate(vals=SHORT, pid=NOISE_GATE):
    return record(pid, 3, vals)


def loop(vals=SHORT_LOOP, second=TRAILS):
    return record(FX_LOOP, 3, vals + second)


GOT_LOOP = (7, 6, LOOP + TRAILS)
GOT_GATE, LEFT_GATE, LEFT_LOOP = (4, 4, GATE), (3, 3, SHORT), (4, 3, SHORT_LOOP + TRAILS)


@pytest.fixture(params=CASES, ids=lambda c: f'{c[0]}-{c[1].count(",") + 1}')
def unit(request, m4emu, tmp_path):
    return lambda blocks: Unit(m4emu, fi.entry0(*request.param), tmp_path, blocks)


def test_the_added_knobs_come_back(unit):
    """FX Loop: the gate's knobs go before its second list; Noise Gate: Input SC. A record with every knob stays as it is."""
    u = unit(BLOCKS)
    assert u.one(gate(), loop(second=values(True))) == [GOT_GATE, (7, 6, LOOP + values(True))]
    full = values(-6.0, 0.5, 1.0, False)
    assert u.one(loop(), record(NOISE_GATE, 4, full)) == [GOT_LOOP, (4, 4, full)]


OTHER = record(OTHER_MODEL, 3, SHORT)


@pytest.mark.parametrize('first, second', [
    ([OTHER, gate()], []), ([gate()], []), ([], [gate()]), ([loop(), gate(), OTHER], []), ([loop(), gate()], [gate()]),
    ([gate(), gate()], []), ([loop(), gate(pid=0x10000 + NOISE_GATE)], []), ([LOOPERS(FX_LOOP), LOOPERS(NOISE_GATE), LOOPERS(9)], [])],
    ids=['another model', 'one less', 'one less, path 2', 'one more', 'one twice', 'one for the other', 'a larger ID', 'no effect'])
def test_another_preset_takes_nothing(unit, first, second):
    """A preset with other blocks written whole, one of them of a noted model with bit-identical stock values: it keeps its own."""
    u = unit(BLOCKS)
    assert len(u.write(first, second)) == len(first) + len(second)
    assert all(raw == u.parsed[path][place * SIZE:][:SIZE] for path, place, _, raw in u.seen)
    assert u.one(loop(), gate()) == [GOT_LOOP, GOT_GATE], 'the next write is told apart anew'


@pytest.mark.parametrize('first, second', [([gate(), loop()], []), ([loop()], [gate()]), ([gate()], [loop()]), ([], [loop(), gate()]),
                                           ([NOTHING] * 15 + [gate()], [NOTHING] * 15 + [loop()])])
@pytest.mark.parametrize('twice', [False, True])
def test_the_blocks_may_be_anywhere(unit, first, second, twice):
    """A block dragged to another place or to the other path: the preset's models are the same."""
    got = unit(BLOCKS).write(first, second, twice=twice)
    assert sorted(got.values()) == sorted([GOT_GATE, GOT_LOOP])


SECOND_GATE = values(-41.0, 0.25, 0.0, False)           # the stock values of GATE, another Input SC


@pytest.mark.parametrize('order', [range(RECORDS_A_PATH), range(RECORDS_A_PATH - 1, -1, -1)], ids=['up', 'down'])
@pytest.mark.parametrize('twice', [False, True])
@pytest.mark.parametrize('a, b', [(1, 21), (1, 11), (21, 31), (3, 5), (18, 38), (11, 21)])
def test_twins_keep_their_own(unit, a, b, twice, order):
    """Two blocks of one model with the same stock values and their own added ones (hxtra #488): on two paths, on a path's two rows, in
    one row. The stock loads path 2 first, and may apply a second row's record at the first row's cell too."""
    def half(path):
        return [gate() if path * 20 + place in (a, b) else NOTHING for place in PLACES]
    for one, other in ((GATE, SECOND_GATE), (SECOND_GATE, GATE)):
        u = unit({a: (NOISE_GATE, one), b: (NOISE_GATE, other)})
        got = u.write(half(0), half(1), twice=twice, order=order)
        assert [got[p // 20, PLACES.index(p % 20)] for p in (a, b)] == [(4, 4, one), (4, 4, other)]


def test_a_third_twin_changed_in_the_write_takes_no_note(unit):
    """The gate whose stock knob HX Edit changed has no note; its column's twin above and the one after it keep theirs."""
    u = unit({1: (NOISE_GATE, GATE), 11: (NOISE_GATE, GATE), 21: (NOISE_GATE, SECOND_GATE)})
    new = values(-12.0, 0.25, 0.0)
    got = u.write([NOTHING] * 8 + [gate(new)], [gate(), gate()], twice=True)
    assert got == {(0, 8): (3, 3, new), (1, 0): GOT_GATE, (1, 1): GOT_GATE}


def test_a_looper_does_not_count(unit):
    """Its record has another form; noted or not, the effects decide."""
    both = [loop(), gate(), LOOPERS()]
    at = {25: (460, values(1.0))}
    for blocks, keeps in ((BLOCKS, True), (BLOCKS | at, True), (BLOCKS | at | {26: (461, values(1.0))}, False)):
        assert unit(blocks).one(*both)[:2] == ([GOT_LOOP, GOT_GATE] if keeps else [LEFT_LOOP, LEFT_GATE])


def test_the_records_themselves_in_the_preset(unit):
    """The stock takes a path as its records' bytes too. It changes them where they are, in the preset."""
    def raw(*records):
        stream = hx_ctl.encode_preset('l6-helix\0', {0: 0, 1: section(1, [])})
        body = b'\xda\x16\xa9' + section(0, records, raw=True).encode('latin-1')
        at = stream.index(b'\0\0', 61) + 1                # section 0's value
        grown = struct.pack('<12I', *(w + (len(body) - 1 if i > 1 else 0) for i, w in enumerate(struct.unpack_from('<12I', stream, 13))))
        return stream[:13] + grown + stream[61:at] + body + stream[at + 1:]
    u = unit(BLOCKS)
    assert u.one(stream=raw(gate(), loop()), own=False) == [GOT_GATE, GOT_LOOP]
    assert u.one(stream=raw(gate(), OTHER), own=False) == [LEFT_GATE, LEFT_GATE]


def test_a_preset_it_cannot_read_takes_nothing(unit):
    u = unit(BLOCKS)
    assert u.write([loop(), gate()], stream=preset([loop(), gate()], magic='l6-helix')) in ({}, {(0, 0): LEFT_LOOP, (0, 1): LEFT_GATE})
    got = u.write([], stream=hx_ctl.encode_preset('l6-helix\0', {0: 'no path', 1: section(1, [loop(), gate()])}))
    assert got == {(1, 0): LEFT_LOOP, (1, 1): LEFT_GATE}


@pytest.mark.parametrize('live', [0, 1])
def test_with_one_path_a_preset(unit, live):
    """Preset Spillover: a preset is its first path, on whichever the unit plays; what the other still has is another preset's."""
    here, there = 20 * live + 1, 21 - 20 * live
    u = unit({here: (NOISE_GATE, GATE), there: (FX_LOOP, LOOP)})
    u.one_path = live
    assert u.write([gate()], [OTHER]) == {(live, 0): GOT_GATE}
    assert u.write([gate(), loop()]) == {(live, 0): LEFT_GATE, (live, 1): LEFT_LOOP}


@pytest.mark.parametrize('name', ['stock', 'unbound'])
def test_the_stock_applies_the_short_record(m4emu, tmp_path, name):
    e0 = fi.entry0(name)
    m = machine(m4emu, e0)
    assert m.read(ek.APPLY, 8) == ek.JUMPS[1][1] and m.read(ek.REBUILD, 8) == ek.JUMPS[0][1]
    assert Unit(m4emu, e0, tmp_path, BLOCKS).one(loop(), gate()) == [LEFT_LOOP, LEFT_GATE]


def test_a_record_no_note_holds_is_left_alone(unit):
    """Its stock values are not the noted ones: another block's, or changed in the write. The other gate has its own note still."""
    u = unit(BLOCKS | {21: (NOISE_GATE, GATE)})
    other, wrong = values(-12.0, 0.25, 0.0), values(-6.0, 0.0, 1.0)
    assert u.one(gate(other), loop(wrong), gate()) == [(3, 3, other), (4, 3, wrong + TRAILS), GOT_GATE]


def test_nothing_without_the_whole_preset_write(unit):
    """A preset load applies its records through the same function: before a write and after one they stay as they are."""
    u = unit(BLOCKS)
    assert u.one(loop(), gate(), armed=False) == [LEFT_LOOP, LEFT_GATE]
    assert u.one(loop(), gate()) == [GOT_LOOP, GOT_GATE]
    assert u.one(loop(), gate(), armed=False) == [LEFT_LOOP, LEFT_GATE]


def test_every_position_of_both_paths_is_noted(unit):
    """32 blocks of one model, each with its own values, written back in the other order: each keeps its own added knob."""
    positions = [p + 10 * row for row in range(4) for p in range(1, 9)]
    blocks = {p: (NOISE_GATE, values(-float(p), 0.25, 0.0, p % 2 == 1) + values(float(p))) for p in positions}
    u = unit(blocks)
    back = [gate(blocks[p][1][:3]) for p in reversed(positions)]
    got = [v for _, v in sorted(u.write(back[:16], back[16:]).items())]
    assert [r[1] for r in u.m.calls(BLOCK_INFO)] == positions and len(positions) == NOTES
    assert got == [(5, 5, blocks[p][1]) for p in reversed(positions)]


def test_a_second_write_notes_the_blocks_again(unit):
    u = unit(BLOCKS)
    assert u.one(loop(), gate()) == [GOT_LOOP, GOT_GATE]
    quiet = values(-9.0, 0.1, 0.0)
    u.blocks = {35: (NOISE_GATE, quiet + values(False))}
    assert u.one(gate(quiet)) == [(4, 4, quiet + values(False))]
    assert u.one(loop(), gate(quiet)) == [LEFT_LOOP, (3, 3, quiet)]


DELAY = values(0.375, 0.48, True, 0.28, 0.2, 0.0, 1.0, 0.272, 0.1, 3.0, 5.0, True)     # a delay's twelve; Trails is its second list
DELAY_ID = 86


def test_a_read_that_goes_on_past_the_first_list_is_not_noted(unit):
    """The unit's own preset written back whole: a delay's thirteenth value read must not make its record's twelve look short, or
    the loader drops the whole preset over the value put in. A block beside it still gets its added knobs."""
    u = unit({3: (DELAY_ID, DELAY, values(False)), 24: (FX_LOOP, LOOP, TRAILS)})
    theirs = DELAY + values(False)
    assert u.one(record(DELAY_ID, 12, theirs), loop(second=values(True))) == [
        (13, 12, theirs), (7, 6, LOOP + values(True))]
    assert len(u.m.calls(PARAM_READ)) == 12 + 6, 'as many reads as the infos count'


def test_a_read_that_fails_before_the_infos_count_ends_the_note(unit):
    u = unit({1: (NOISE_GATE, GATE)})
    u.counts[1] = 9
    assert u.one(gate()) == [GOT_GATE]
    assert len(u.m.calls(PARAM_READ)) == 5


@pytest.mark.parametrize('extra, grows', [(MOST - FIRST, True), (MOST - FIRST + 1, False)])
def test_a_record_grows_to_its_most_values_and_no_further(unit, extra, grows):
    """The note holds FIRST values of a longer list; the record's values end where its second model's begin."""
    assert 0x12 + 5 * MOST == 0x99
    long = values(*[float(i) for i in range(FIRST + 6)])
    u = unit({38: (NOISE_GATE, long)})
    second = values(*[100.0 + i for i in range(extra)])
    want = (MOST, FIRST, long[:FIRST] + second) if grows else (3 + extra, 3, long[:3] + second)
    assert u.one(record(NOISE_GATE, 3, long[:3] + second)) == [want]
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
