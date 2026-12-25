"""build.py's NAM steps in Entry 0 (NAM_EQ, tools/patch_amp.py): remove-model, move-folder and ir-title --knob. The first two run on a
synthetic Entry 0, the title code in unicorn with the firmware around it stubbed; the firmware tests run them as the build does."""
import os
import struct

import pytest

import m4cache
import patch_amp as pa
import patch_transient_shaper as ts
from firmware import reader

STOMP, XL = 0x28d8fa80, 0x28d92230              # segment 6's address, which tells the units apart
NAM, MODEL_KNOB = 555, 6                        # build.py's NAM_EQ: the preset ID, and the knob whose IR names the title
OTHER = 361                                     # Autoswell: a block that is not NAM

# ---- the title code (ir-title --knob)

PRESET, SLOT, CONTEXT, CAVE = 0x28700000, 0x37, 0x28654320, 0x28600000
VALUE = 17                                      # sp+17: the stock parameter read's value


class Title:
    """The --knob code of a unit in the emulator, every way out of it stubbed: which one it takes, and with what."""

    def __init__(self, m4emu, unit):
        self.X, self.K = pa.IR_TITLE[unit], pa.IR_TITLE_KNOB[unit]
        code, self.a, self.b = pa.ir_title_knob_cave(CAVE, self.X, self.K, [NAM], MODEL_KNOB)
        self.m = m4emu.M4(code, CAVE)
        self.regs = {'r4': PRESET, 'r5': 0, f'r{self.K["SUB"]}': 0, f'r{self.K["SLOT"]}': SLOT}
        self.stack = m4emu.STACK_TOP
        self.exits = {'AFTER_READ': self.K['AFTER_READ'], 'EMPTY': self.K['EMPTY'], 'B_REDRAW': self.K['B_REDRAW'],
                      'IR_CONT': self.X.IR_CONT, 'NON_IR': self.X.NON_IR, 'B_RET': self.X.B_RET, 'B_IR': self.X.B_IR}
        assert len(set(self.exits.values())) == len(self.exits)
        for name, at in self.exits.items():
            self.m.stub(at, lambda m, name=name: self.leave(m, name, m4emu.RETURN))
        self.m.stub(self.K['CTX_FN'], lambda m: m.reg('r0', CONTEXT))
        self.m.stub(self.K['PARAM_FN'], self.read_parameter)

    def leave(self, m, name, home):
        self.out = name, m.reg('r0'), struct.unpack('<I', m.read(m.reg('sp') + VALUE, 4))[0]
        m.reg('lr', home | 1)                   # an exit is a branch: the stub returns to the test

    def read_parameter(self, m):
        query, value = m.reg('r2'), m.reg('r3')
        self.asked = m.reg('r0'), m.reg('r1'), m.u32(query), m.u32(query + 4), m.read(query + 8, 1)[0]
        assert value + 1 == m.reg('sp') + VALUE
        m.write(value + 1, struct.pack('<f', self.model))

    def block(self, preset_id, category):
        self.m.write(PRESET, b'\0' + struct.pack('<I', preset_id) + bytes(7) + bytes([category, 0]))

    def title(self, model=1.0, preset_id=NAM, category=2, at=None):
        """The paint path's way out for a block with its Model at `model`: (which, r0, the value at sp+17)."""
        self.model, self.asked, self.out = model, None, None
        self.block(preset_id, category)
        self.m.call(at or self.a, regs=self.regs)
        return self.out

    def redraw(self, knob, preset_id=NAM, category=2, at=None):
        """The knob path's way out when `knob` turns."""
        self.out = None
        self.block(preset_id, category)
        self.m.u32(self.stack + 0x6c, knob)
        self.m.call(at or self.b, regs={'r5': PRESET})
        return self.out[0]


units = pytest.mark.parametrize('unit', [STOMP, XL], ids=['stomp', 'xl'])


@units
def test_the_title_reads_the_model_knob(m4emu, unit):
    t = Title(m4emu, unit)
    for model, slot in ((1.0, 1), (4.0, 4), (4.9, 4), (127.5, 127), (128.0, 128), (128.9, 128)):
        assert t.title(model) == ('AFTER_READ', slot, slot), model
        # of this block's slot, what the stock branch asks for IR Single's: {-2, knob}, and the low half
        assert t.asked == (CONTEXT, SLOT, 0xfffffffe, MODEL_KNOB, 0)


@units
def test_a_model_outside_the_ir_slots_shows_empty(m4emu, unit):
    t = Title(m4emu, unit)
    for model in (0.0, 0.6, 129.0, 1000.0, 2.0 ** 24, 1e30, -1.0, -0.5, float('inf'), float('nan')):
        assert t.title(model)[0] == 'EMPTY', model


@units
def test_other_blocks_keep_the_stock_title(m4emu, unit):
    t = Title(m4emu, unit)
    assert t.title(preset_id=OTHER)[0] == 'NON_IR' and t.asked is None
    assert t.title(category=15, preset_id=OTHER)[0] == 'IR_CONT' and t.asked is None


@units
def test_the_model_knob_alone_redraws_the_title(m4emu, unit):
    t = Title(m4emu, unit)
    assert [t.redraw(k) for k in range(10)] == ['B_REDRAW' if k == MODEL_KNOB else 'B_RET' for k in range(10)]
    assert t.redraw(MODEL_KNOB, preset_id=OTHER) == 'B_RET'
    assert t.redraw(0, category=15, preset_id=OTHER) == 'B_IR'


# ---- remove-model and move-folder on a synthetic Entry 0: tables as the firmware has them, in one segment

BASE = 0x28001000
TAB1, LISTS, PTRS, CNTS, FOLDERS, NAMES = (BASE + at for at in (0x100, 0x400, 0x1000, 0x1200, 0x1400, 0x1500))
ROWS = [(0x10 + k, pid, k, 0) for k, pid in enumerate((100, NAM, 102, 103))]       # name index, preset ID
HIDDEN = (0x20, 104, 4, 0)                                                          # in no browser list
CONTENT = {4: [100, NAM, 102], 8: [103], 9: [NAM, 100], 10: [102], 49: [103]}       # browser list 4 * category + folder: preset IDs
COUNTS = {1: 1, 2: 3, 12: 2}                                                        # folders of a category; 12 has 0 empty
FOLDER = {4: b'Mono', 8: b'Mono', 9: b'Stereo', 10: b'NAM', 48: b'Guitar', 49: b'Bass'}


def device():
    code = lambda k: BASE + 4 * k
    return pa.types.SimpleNamespace(NAME='synthetic', TAB1_BASE_PTRS=(code(0),), TAB1_END_PTR=code(1), TAB1_CNT_INSN=code(2),
                                    TAB1_CNT_M1_INSNS=(code(3), code(4)), BLIST_PTR_TAB=PTRS, BLIST_CNT_TAB=CNTS,
                                    SUBCAT_CNT=FOLDERS, SUBCAT_NAMES=NAMES)


def item(pid):
    index = next(r[0] for r in ROWS if r[1] == pid)
    return struct.pack('<IIiH', 1, index, -1, pid) + f'Model {pid}'.encode().ljust(34, b'\0')


@pytest.fixture
def e0(monkeypatch):
    monkeypatch.setitem(pa.E0_DEVICES, BASE, device())
    mem = bytearray(0x2000)

    def put(va, data):
        mem[va - BASE:va - BASE + len(data)] = data
    rows = [*ROWS, HIDDEN]
    put(BASE, struct.pack('<2I', TAB1, TAB1 + 12 * len(rows)))
    for k, n in ((2, len(rows)), (3, len(rows) - 1), (4, len(rows) - 1)):
        put(BASE + 4 * k, pa._encode_thumb_movw(k, n))
    put(TAB1, b''.join(struct.pack('<IHHI', *r) for r in rows))
    at = LISTS
    for slot, pids in CONTENT.items():
        put(PTRS + 4 * slot, struct.pack('<I', at))
        put(CNTS + 4 * slot, struct.pack('<I', len(pids)))
        put(at, b''.join(map(item, pids)))
        at += 48 * len(pids)
    for cat, n in COUNTS.items():
        put(FOLDERS + 4 * cat, struct.pack('<I', n))
    for slot, name in FOLDER.items():
        put(NAMES + 26 * slot, name)
    out = bytearray(0x34)
    for k in range(7):
        data, dst = (bytes(mem), BASE) if k == 6 else (bytes(4), 0x1000 * (k + 1))
        out += struct.pack('<3I', len(data), dst, len(out) + 12 + len(data)) + data
    struct.pack_into('<5I', out, 0, 0x230b0c5e, len(out), 0, 2, 7)
    return bytes(pa.l6ia.fix_internal_crcs(bytes(out)))


def table1(e0):
    read = reader(e0)
    base, end = struct.unpack('<2I', read(BASE, 8))
    counts = [pa._decode_thumb_movw(read(BASE + 4 * k, 4)) for k in (2, 3, 4)]
    n = counts[0][1]
    assert end == base + 12 * n and counts == [(2, n), (3, n - 1), (4, n - 1)]     # registers kept, all four agree
    return [struct.unpack('<IHHI', read(base + 12 * k, 12)) for k in range(n)]


def lists(e0):
    return {slot: [i[2] for i in found] for slot, found in ts.items(e0).items()}


def folders(e0):
    """{category: its folders' names}, and that no name stands past a category's count."""
    read, out = reader(e0), {}
    for cat in range(19):
        n, = struct.unpack('<I', read(FOLDERS + 4 * cat, 4))
        names = [read(NAMES + 104 * cat + 26 * k, 26).rstrip(b'\0') for k in range(4)]
        assert not any(names[n:])
        if n:
            out[cat] = names[:n]
    return out


def crc_right(e0):
    return struct.unpack_from('<I', e0, 8)[0] == pa.zlib.crc32(e0[0x34:])


def test_the_synthetic_entry(e0):
    assert table1(e0) == [*ROWS, HIDDEN] and lists(e0) == CONTENT and crc_right(e0)
    assert folders(e0) == {1: [b'Mono'], 2: [b'Mono', b'Stereo', b'NAM'], 12: [b'Guitar', b'Bass']}


def test_remove_model_takes_the_row_and_the_browser_items(e0):
    new, removed = pa.remove_model_entry0(e0, NAM)
    assert removed == 2 and len(new) == len(e0) and crc_right(new)
    assert table1(new) == [r for r in [*ROWS, HIDDEN] if r[1] != NAM]
    assert lists(new) == {slot: [p for p in pids if p != NAM] for slot, pids in CONTENT.items()}
    assert all(i[3] == f'Model {i[2]}'.encode() for found in ts.items(new).values() for i in found)     # whole items moved up
    assert folders(new) == folders(e0)
    read = reader(new)
    assert read(TAB1 + 12 * 4, 12) == bytes(12) and read(LISTS + 48 * 2, 48) == bytes(48)      # nothing left behind the end


def test_remove_model_of_a_model_no_list_shows(e0):
    new, removed = pa.remove_model_entry0(e0, 104)
    assert removed == 0 and table1(new) == ROWS and lists(new) == CONTENT


def test_remove_model_refuses(e0):
    with pytest.raises(SystemExit, match='999 is in Table 1 0 times'):
        pa.remove_model_entry0(e0, 999)
    with pytest.raises(SystemExit, match='browser list 8 would be empty'):
        pa.remove_model_entry0(e0, 103)
    with pytest.raises(SystemExit, match='0 times'):
        pa.remove_model_entry0(pa.remove_model_entry0(e0, NAM)[0], NAM)


def test_move_folder_moves_the_last_folder(e0):
    new, sub = pa.move_folder_entry0(e0, 'NAM', 2, 12)
    assert sub == 2 and len(new) == len(e0) and crc_right(new)
    assert folders(new) == {1: [b'Mono'], 2: [b'Mono', b'Stereo'], 12: [b'Guitar', b'Bass', b'NAM']}
    want = dict(CONTENT)
    want[4 * 12 + 2] = want.pop(10)
    assert lists(new) == want and table1(new) == table1(e0)
    read = reader(new)
    assert read(PTRS + 4 * 10, 4) == read(CNTS + 4 * 10, 4) == bytes(4)


def test_move_folder_refuses(e0):
    with pytest.raises(SystemExit, match="last folder of category 2 is not 'Stereo'"):
        pa.move_folder_entry0(e0, 'Stereo', 2, 12)
    full = bytearray(e0)
    segs = pa._parse_e0_segments(e0)
    struct.pack_into('<I', full, pa._e0_vaddr_to_foff(segs, FOLDERS + 4 * 12), 4)
    with pytest.raises(SystemExit, match='category 12 has no free folder'):
        pa.move_folder_entry0(bytes(full), 'NAM', 2, 12)


# ---- as the build runs them

@pytest.fixture(scope='module', params=[('HX_STOMP_HXF', m4cache.UNIT, STOMP), ('HX_STOMP_XL_HXF', m4cache.XL_UNIT, XL)],
                ids=['stomp', 'xl'])
def built(request):
    """(the stock Entry 0, that with build.py's NAM steps, segment 6's address)"""
    var, unit, seg6 = request.param
    if not os.environ.get(var):
        pytest.skip(f'{var} is not set')
    data = m4cache.image(os.environ[var], True, unit)
    return pa.get_entry_swapped(pa.load_l6ia_from_any(os.environ[var])[0], 0), pa.get_entry_swapped(data, 0), seg6


@pytest.mark.firmware
def test_nam_takes_xenomorph_fuzz_monos_place(built):
    old, new, seg6 = built
    before, after = ts.items(old), ts.items(new)
    where = lambda found: {slot: [i[3] for i in its if i[2] == NAM] for slot, its in found.items() if any(i[2] == NAM for i in its)}
    assert where(after) == {4 * 12 + 2: [b'NAM A2 Lite']}
    assert list(where(before).values()) == [[b'Xenomorph Fuzz']]
    assert {s: [i for i in its if i[2] != NAM] for s, its in before.items()} == {s: its for s, its in after.items() if s != 4 * 12 + 2}
    A, read, stock = pa.E0_DEVICES[seg6], reader(new), reader(old)
    count = lambda r, cat: struct.unpack('<I', r(A.SUBCAT_CNT + 4 * cat, 4))[0]
    assert [count(read, c) - count(stock, c) for c in range(19)] == [int(c == 12) for c in range(19)]
    assert read(A.SUBCAT_NAMES + 104 * 12 + 26 * 2, 26).rstrip(b'\0') == b'NAM'
    rows = lambda e0: ts._E0(e0, pa).table1()
    assert set(rows(new)) == set(rows(old)) and {p for p in rows(new) if rows(new)[p] != rows(old)[p]} == {NAM}


@pytest.mark.firmware
def test_the_title_hooks_reach_the_knob_code(m4emu, built):
    """From the two places in the stock code the build changes, on its own Entry 0."""
    _, new, seg6 = built
    t = Title(m4emu, seg6)
    segs = pa._parse_e0_segments(new)
    _, poff, slen, dst, _ = segs[6]
    t.m.load(dst, new[poff:poff + slen])
    stubs = pa.IR_TITLE_KNOB[seg6]
    for at in (*t.exits.values(), stubs['CTX_FN'], stubs['PARAM_FN']):
        t.m.write(at, m4emu.BX_LR)
    assert t.title(4.9, at=t.X.SITE_A) == ('AFTER_READ', 4, 4)
    assert t.title(129.0, at=t.X.SITE_A)[0] == 'EMPTY'
    assert t.title(preset_id=OTHER, at=t.X.SITE_A)[0] == 'NON_IR'
    assert t.redraw(MODEL_KNOB, at=t.X.SITE_B) == 'B_REDRAW' and t.redraw(0, at=t.X.SITE_B) == 'B_RET'
