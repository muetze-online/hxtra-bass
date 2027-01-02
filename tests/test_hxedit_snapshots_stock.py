"""What the snapshot tests assume of the stock firmware, held against its own code: the HX Stomp's stock snapshot writer and parser,
write preset and the preset store run in unicorn from a build with HX_EDIT_SNAPSHOTS, on a storage and a manager of the test's.

test_hxedit_snapshots.py and test_hxedit_snapshot_files.py run the module against stand-ins (tests/data/hxedit_snapshots_*.s and
Six's parser), which have a shorter entry than stock. Here are the parts of stock those stand for: the section's head, list, tail
and keys, a list written full, what the parser refuses, and what a refused write leaves in the preset's place."""
import struct

import msgpack
import pytest

import patch_amp as pa
import patch_menu as pm
from features import hxedit_snapshots as hs, more_snapshots as ms
from firmware import built_e0, seen_modules, stock_e0
from test_hxedit_snapshot_files import LIB_PUT, LIB_PUT_NAMED, NAMES, REFUSED, preset_file
from test_hxedit_snapshots import A, B, CONTROLLERS, CUR, FLAGS, NAME, RECS, SNAP_UNNAME, SWITCHES, fields, section
from test_more_snapshots import MODS, IDS, REC

pytestmark = pytest.mark.firmware

ENV = {'HX_MORE_SNAPSHOTS': '1', 'HX_EDIT_SNAPSHOTS': '1'}
FREE = 0x28600000                           # the test's own data: SDRAM no segment of the image fills
STREAM, REQUEST, DATA, FS, VT, IN_USE = (FREE + i * 0x10000 for i in range(6))
NAME_AT = REQUEST + 0x100                   # a request's name, which the next request writes over
MGR, SECTION, OUT = FREE + 0x60000, FREE + 0x70000, FREE + 0x80000
SRAM = (0x20000000, 0x40000)
OPEN, FS_READ, FILE_ABORT = 0x28daaad8, 0x28daa268, 0x28daa3f0
AT_SECTOR, SHUT = 0x28da4378, 0x28da43ec    # the file system's open at a sector and close, under the store
LOCK_INIT, LOCK_TAKE = 0x100034b0, 0x100034bc
STORE_OF, FILE_ID, NAME_SET, STORE_OF2, DELETE_RAW, SAME_SETLIST = (0x28df1ae8, 0x28df0624, 0x28df0204, 0x28df1af0, 0x28daa608,
                                                                    0x28df17a8)
MGR_LOCK = (0x28e24c00, 0x28e24bb0)
ERROR_TEXT, REPLY = 0x28e160f0, 0x28e15e6c
BLOCKS, SECTOR, FIRST = 0x200, 0x200, 0x1ef53       # the Presets store: sectors a file, and the first (docs/research/m4/presets.md)
SIZE = (BLOCKS * SECTOR - 0x18) // 2
FILE = 3


@pytest.fixture(scope='module')
def image():
    """(Entry 0 of a build with the feature, its modules)."""
    with seen_modules() as modules:
        return built_e0(ENV), modules


class Stock:
    """An Entry 0 in unicorn, its code runnable where the image has it."""

    def __init__(self, m4emu, image):
        e0, self.modules = image
        self.m = m = m4emu.M4(b'', FREE)
        m.map(*SRAM)
        m.map(0x10080000, 0x2000)
        for hdr, _, size, va, end in pa._parse_e0_segments(e0):
            m.write(va, e0[end - size:end])
            if va in (0x100000f0, 0x28d8fa80):
                m.load(va, e0[end - size:end])

    def at(self, sym):
        return self.modules[hs.MODULE][sym]


# ---- the preset store ----
class Store(Stock):
    """Write preset on a storage of files 0..FILE, each two heads {length, count, seal} and two copies, all zeros at first."""

    def __init__(self, m4emu, image):
        super().__init__(m4emu, image)
        m = self.m
        self.disk, self.start, self.pos, self.writes, self.fail, self.names, self.replies = bytearray(BLOCKS * SECTOR * (FILE + 1)), {}, {}, [], None, [], []
        for i, fn in enumerate((self._read, self._write, self._seek, lambda m: m.reg('r0', 0))):
            m.stub(VT + 0x100 + 0x10 * i, fn)
            m.u32(VT + 4 * i, VT + 0x100 + 0x10 * i | 1)
        m.u32(FS + 4, BLOCKS)
        m.u32(FS + 8, FIRST)
        m.u32(FS + 0x10, SIZE)
        for i in range(2):
            m.u32(FS + 0x1c + 4 * i, IN_USE + 0x800 * i)
        m.stub(AT_SECTOR, self._open)
        m.stub(SHUT, lambda m: m.reg('r0', 0))
        m.stub(LOCK_INIT, lambda m: m.reg('r0', 0))
        m.stub(LOCK_TAKE, lambda m: m.reg('r0', 0))
        for fn in (STORE_OF, STORE_OF2):
            m.stub(fn, lambda m: m.reg('r0', FS))
        m.stub(FILE_ID, lambda m: m.reg('r0', m.read(m.reg('r0') + 4, 1)[0]))
        m.stub(DELETE_RAW, lambda m: m.reg('r0', 0))
        m.stub(SAME_SETLIST, lambda m: m.reg('r0', 1))
        m.stub(NAME_SET, self._name)
        m.stub(ERROR_TEXT, lambda m: m.reg('r0', 0))
        m.stub(REPLY, lambda m: self.replies.append(m.reg('r2')))

    def _name(self, m):
        """The preset list's name of a place: (setlist, place, the name up to its zero, the writes before it)."""
        self.names.append((m.reg('r0'), m.reg('r1'), m.read(m.reg('r2'), 40).split(b'\0')[0], len(self.writes)))

    def _open(self, m):
        m.u32(m.reg('r0'), VT)
        self.start[m.reg('r0')] = self.pos[m.reg('r0')] = (m.reg('r3') - FIRST) * SECTOR
        m.reg('r0', 0)

    def _seek(self, m):
        self.pos[m.reg('r0')] = self.start[m.reg('r0')] + m.reg('r1')
        m.reg('r0', 0)

    def _read(self, m):
        h, n = m.reg('r0'), m.reg('r2')
        m.write(m.reg('r1'), self.disk[self.pos[h]:self.pos[h] + n])
        self.pos[h] += n
        m.reg('r0', n)

    def _write(self, m):
        h, n = m.reg('r0'), m.reg('r2')
        if self.fail == len(self.writes):
            return m.reg('r0', -5)
        self.writes.append((self.pos[h], n))
        self.disk[self.pos[h]:self.pos[h] + n] = m.read(m.reg('r1'), n)
        self.pos[h] += n
        m.reg('r0', n)

    def put(self, file, command='sf_put', chunk=0x190, name=b'Named\0', place=FILE, requests=None):
        """Write preset, a request per chunk -> the last request's result. The name is the first request's alone. REQUESTS: no more
        than these, as a transfer that breaks off."""
        del self.writes[:], self.names[:], self.replies[:]
        self.m.write(REQUEST, struct.pack('<I2x2xI4xBB2xHH', NAME_AT, 7, 0, place, len(file), 0))
        self.m.write(NAME_AT, name)
        for i in range(0, len(file), chunk)[:requests]:
            part = file[i:i + chunk]
            self.m.write(DATA, part)
            self.m.u32(STREAM + 0x20, DATA)
            self.m.u32(STREAM + 0x0c, len(part) + (0 if i else 0x170))
            result = self.m.call(STOCK.get(command) or self.at(command), STREAM, REQUEST)
            self.m.write(NAME_AT, b'\xee' * 64)
            if result:
                break
        return result

    def name_waits(self):
        return self.m.read((self.at('sf_data') & ~1) + 2, 1)[0]

    def get(self, place=FILE):
        """The preset in the place, read with the store's own open and read; '' for none."""
        handle = FREE + 0x90000
        self.m.write(handle, bytes(0x60))
        self.m.u32(STREAM + 0x100, 0)
        self.m.reg('sp', 0)
        fn = self._open_call()
        assert self.m.call(fn, FS, place, 0, handle) < 0x80000000
        n = self.m.u32(handle + 0x30)
        out = b''
        while len(out) < n:
            got = self.m.call(FS_READ, handle, DATA, min(0x200, n - len(out)))
            assert 0 < got <= 0x200
            out += self.m.read(DATA, got)
        self.m.call(FILE_ABORT, handle)
        return out

    def _open_call(self):
        """The store's open takes its fifth argument, 0, from the stack: through a small caller."""
        a = pm.Asm(FREE + 0xa0000)
        a.h(0xb51f, 0x2400, 0x9400)         # push {r0-r4,lr}; movs r4,#0; str r4,[sp]
        a.bl(OPEN)
        a.h(0xb004, 0xbd10)                 # add sp,#16; pop {r4,pc}
        self.m.load(FREE + 0xa0000, a.bytes())
        return FREE + 0xa0000

    def locked(self):
        """What an open for a write holds: the copies' marks of a file in use, and the store's count of files open for one."""
        return [self.m.read(IN_USE + 0x800 * i + FILE, 1)[0] for i in range(2)], self.m.u32(FS + 0x78)


STOCK = {'stock': LIB_PUT, 'stock named': LIB_PUT_NAMED}        # the librarian's own 5 and 8, past the feature's commands


@pytest.fixture
def store(m4emu, image):
    return Store(m4emu, image)


def of_three(n):
    """A preset of three snapshots, n its own."""
    return preset_file(short_section(n % 3, 3, n), NAMES)


def short_section(cur, count, n):
    entries = [b'\x82\x00\xc3\x04\xa3P%d%d' % (n, i) for i in range(count)]
    return b'\x82\x06' + bytes([cur, 10, 0x90 | count]) + b''.join(entries)


def refusals():
    """Files sf_write refuses: at the first request, or at the last, when the whole file is there."""
    yield 'too long', preset_file(short_section(0, 3, 9), b'\x70\xc5\x50\x00' + bytes(0x5000)), 1
    yield 'a list of four', preset_file(short_section(0, 4, 9), NAMES + b'\x70\xc5\x03\x00' + bytes(0x300)), 3


@pytest.mark.parametrize('command', ['sf_put', 'sf_put_named'])
@pytest.mark.parametrize('file, requests', [r[1:] for r in refusals()], ids=[r[0] for r in refusals()])
def test_a_refused_write_leaves_the_preset_in_its_place(store, command, file, requests):
    """The place is open for the write by then, but stock marks the copy it writes to as void with the first byte only: not one
    byte reaches the storage, the preset there is still the newest, and the place is free for the next write."""
    for n in (1, 2):
        assert store.put(of_three(n)) == 0 and store.get() == of_three(n)
    before = bytes(store.disk)
    assert store.put(file, command) == REFUSED and store.replies == [0xff]
    assert store.writes == [] and store.disk == before
    assert store.locked() == ([0, 0], 0) and store.get() == of_three(2)
    assert store.put(of_three(3), command) == 0 and store.get() == of_three(3)


@pytest.mark.parametrize('file', [r[1] for r in refusals()], ids=[r[0] for r in refusals()])
def test_a_refused_write_with_a_name_leaves_the_name(store, file):
    """Stock sets the name in the preset list right after it opened the place, before any byte, where a refusal at the file's
    last request would come too late: for the feature's command the name waits for the file. The next write has no name from it."""
    assert store.put(of_three(1)) == 0
    assert store.put(file, 'sf_put_named') == REFUSED and store.names == []
    assert store.put(of_three(2)) == 0 and store.names == [] and store.get() == of_three(2)


@pytest.mark.parametrize('name, listed', [(b'Named\0', b'Named'), (bytes(range(0x41, 0x60)) + b'{|}', bytes(range(0x41, 0x60)))],
                         ids=['a name', 'a fixstr of 31 without its zero'])
def test_a_write_with_a_name_names_the_preset_once_its_file_is_taken(store, name, listed):
    """Once, by the name of the first request, which is gone by the last, and before the file's first byte as in stock."""
    file = of_three(1)
    assert len(file) > 0x40 and store.put(file, 'sf_put_named', chunk=0x40, name=name) == 0
    assert store.names == [(0, FILE, listed, 0)] and store.writes and store.get() == file


@pytest.mark.parametrize('taken', [False, True])
def test_a_write_with_a_name_that_broke_off_names_nothing_later(store, taken):
    """HX Edit gone after the first request. Stock's state has no end for that: the next write's first request goes on with the old
    one, in its place. What comes of the two is refused, or by chance (TAKEN) a file; the name is not set with it, and the write
    after that is whole, in its own place."""
    assert store.put(of_three(1)) == 0
    old, at = of_three(2), 0x40
    assert store.put(old, 'sf_put_named', chunk=at, requests=1) == 0 and store.name_waits() == 1
    result = store.put(old[at:] if taken else of_three(3), place=2, requests=1)
    assert result == (0 if taken else REFUSED) and store.names == [] and store.name_waits() == 0
    assert store.get() == (old if taken else of_three(1))
    assert store.put(of_three(4), place=2) == 0 and store.names == [] and store.get(2) == of_three(4)
    assert store.put(of_three(5), 'sf_put_named') == 0 and store.names == [(0, FILE, b'Named', 0)] and store.get() == of_three(5)


def test_the_librarians_own_write_with_a_name_names_the_preset_as_stock_does(store):
    """At the first request, whatever becomes of the file: stock's 8 is not the feature's."""
    assert store.put(of_three(1), 'stock named') == 0 and store.names == [(0, FILE, b'Named', 0)]
    store.fail = 1
    assert store.put(of_three(2), 'stock named') == -5 & 0xffffffff and store.names == [(0, FILE, b'Named', 0)]
    store.fail = None


@pytest.mark.parametrize('saves', [2, 3])
def test_a_storage_that_fails_midway_is_stocks_own_risk(store, saves):
    """Why a refusal has to come before the first byte. After an error between the bytes, or a loss of power, the next open mends the
    void copy from the other one, but reads that at the store's first file, not at its own (0x28daaa0c, no `base + blk * id`). With
    two copies of the same count it then takes the first: the preset, if that was the good one, else what file 0 holds."""
    store.disk[:BLOCKS * SECTOR] = b'Z' * (BLOCKS * SECTOR)
    for n in range(saves):
        assert store.put(of_three(n), 'stock') == 0
    store.fail = 1
    assert store.put(of_three(9), 'stock') == -5 & 0xffffffff and store.replies == [0xff]
    store.fail = None
    good = of_three(saves - 1)
    assert store.get() == (good if saves == 2 else b'Z' * len(good))


# ---- the snapshot writer and the parser ----
VALUES = [(0, bytes(4)), (1, b'\1\0\0\0'), (2, struct.pack('<i', -5)), (2, struct.pack('<i', 300)), (2, struct.pack('<i', -70000)),
          (3, struct.pack('<f', 0.3))]      # a controller's value and its type, as the unit holds them: none, on, whole, float


def real(r, values=VALUES):
    """The record r with 64 controllers the stock writer has a form for, where a pattern would name a type there is not."""
    r = bytearray(r)
    for i in range(64):
        kind, value = values[i % len(values)]
        r[0x28 + 7 * i:0x2f + 7 * i] = bytes([i, kind]) + value + bytes([i & 1])
    return bytes(r)


class Snaps(Stock):
    """Stock's own Entry 0 with a manager of the test's: records A, or others."""

    def __init__(self, m4emu, records=A, cur=1, switches=0x85, controllers=0x90, real=real):
        super().__init__(m4emu, (stock_e0(), {}))
        self.out = []
        self.m.stub(OUT, lambda m: self.out.append(m.read(m.reg('r1'), m.reg('r2'))))
        for fn in MGR_LOCK:
            self.m.stub(fn, lambda m: m.reg('r0', 0))
        self.m.write(MGR, b'\xee' * 0x1000)
        for i, r in enumerate(records):
            self.m.write(MGR + RECS + REC * i, real(r))
        self.flags = [1, 0, 0, 1] * 5
        self.m.write(MGR + FLAGS, bytes(self.flags))
        for at, value in ((CUR, cur), (SWITCHES, switches), (CONTROLLERS, controllers)):
            self.m.u8(MGR + at, value)

    def write(self):
        """The section's value as the serializer has it written: flag 0."""
        del self.out[:]
        self.m.write(STREAM, struct.pack('<2I', 0, OUT | 1))
        self.m.call(hs.WRITER, MGR, STREAM, 0)
        return b''.join(self.out)

    def parse(self, value):
        """The parser on the section, from its key byte on -> its result, signed: 0 or more for one it took."""
        self.m.write(SECTION, b'\x0a' + value + b'\xc1' * 16)
        result = self.m.call(ms.PARSE, MGR, SECTION, 1 + len(value), 0)
        return result - (1 << 32 if result >> 31 else 0)

    def rec(self, i):
        return self.m.read(MGR + RECS + REC * i, REC)


def split(value):
    """(head, [three entries], tail) of a section the stock writer wrote."""
    unpacker = msgpack.Unpacker(raw=True, strict_map_key=False)
    at = value.index(b'\x0a\x93') + 2
    unpacker.feed(value[at:])
    ends = [0]
    for _ in range(3):
        unpacker.skip()
        ends.append(unpacker.tell())
    return value[:at], [value[at + a:at + b] for a, b in zip(ends, ends[1:])], value[at + ends[3]:]


def mine(r):
    """The fields of a record both stock's entry and the stand-in's have: valid, name, renamed, colour."""
    return fields(r)[1:]


@pytest.mark.parametrize('records', [A, B])
def test_stocks_writer_writes_the_head_the_list_and_the_tail_of_the_stand_in(m4emu, records):
    """The bytes the module cuts and moves: the same map of six keys in the same order, always three entries, and 24 bytes after
    them. An entry has stock's keys 1, 2, 3 and 5 besides; the four sf_used and the parser's stand-in read are the
    same, but that stock writes a name with its closing 0."""
    snaps = Snaps(m4emu, records)
    value = snaps.write()
    head, entries, tail = split(value)
    assert head + tail == section(1, [], 0x85, 0x90, snaps.flags, count=b'\x93')
    for r, e in zip(records, entries):
        got = msgpack.unpackb(e, raw=True, strict_map_key=False)
        assert list(got) == [0, 1, 2, 3, 4, 0xe, 5, 0xc]
        valid, name, renamed, colour = mine(r)
        assert (got[0], got[4], got[0xe], got[0xc]) == (valid, name + b'\0', renamed, colour)
        assert [len(got[k]) for k in (1, 2, 3)] == [11, 64, 20]


def test_three_entries_of_stocks_longest_form_fit_the_modules_buffer(m4emu):
    """OUT_SIZE takes what the writer writes for bank B, with every number in its longest form and full names."""
    longest = bytearray(b'\xff' * REC)
    longest[NAME:NAME + 11] = b'SNAPSHOT10\0'
    longest = real(longest, [(2, struct.pack('<i', -70000))])
    value = Snaps(m4emu, [longest] * 3, 0xff, 0xff, 0xff, real=bytes).write()
    assert max(map(len, split(value)[1])) > 800 and len(value) <= 0xc00


def test_stocks_parser_reads_back_what_its_writer_wrote(m4emu):
    snaps = Snaps(m4emu)
    value = snaps.write()
    other = Snaps(m4emu, B, 0, 0, 0)
    assert other.parse(value) >= 0
    assert [mine(other.rec(i)) for i in range(3)] == [mine(r) for r in A]
    assert other.write() == value and other.m.read(MGR + 0x744, 0x40) == b'\xee' * 0x40


def test_stocks_parser_takes_a_section_of_entries_alone(m4emu):
    """How the module hands bank B's entries to it: a map with the list and nothing else. The rest gets its defaults,
    but the first Snapshot Bypass flag: stock closes a name one byte past its record, which only the file's own key 13 sets right.
    So the module has these parsed before the file's section, never after."""
    snaps = Snaps(m4emu, B)
    entries = split(snaps.write())[1]
    other = Snaps(m4emu, A)
    assert other.parse(b'\x81\x0a\x93' + b''.join(entries)) >= 0
    assert [mine(other.rec(i)) for i in range(3)] == [mine(r) for r in B]
    assert other.m.read(MGR + FLAGS, 20) == b'\0' + b'\1' * 19 and other.m.read(MGR + CONTROLLERS, 3) == bytes(3)
    assert other.parse(snaps.write()) >= 0 and list(other.m.read(MGR + FLAGS, 20)) == snaps.flags


def test_a_list_of_fewer_leaves_the_others_their_defaults(m4emu):
    snaps = Snaps(m4emu)
    head, entries, tail = split(snaps.write())
    assert snaps.parse(head[:-1] + b'\x91' + entries[1] + tail) >= 0
    assert [mine(snaps.rec(i)) for i in range(3)] == [mine(A[1]), (False, b'SNAPSHOT 2', False, 0), (False, b'SNAPSHOT 3', False, 0)]


def test_stocks_parser_writes_a_fourth_entry_past_the_records(m4emu):
    """Why no list of more than three may reach it, in a preset file or from the module."""
    snaps = Snaps(m4emu)
    head, entries, tail = split(snaps.write())
    snaps.parse(head[:-1] + b'\x94' + b''.join(entries) + entries[0] + tail)
    assert snaps.m.read(MGR + RECS + 3 * REC + NAME, 5) == b'Intro'


@pytest.mark.parametrize('where', ['section', 'entry'])
def test_stocks_parser_refuses_a_key_it_does_not_know(m4emu, where):
    """-3, as the stand-in: the module's error for a set edit buffer, and why no list of six goes out under a key of its own."""
    snaps = Snaps(m4emu)
    head, entries, tail = split(snaps.write())
    if where == 'section':
        value = b'\x87' + head[1:] + b''.join(entries) + tail + b'\x20\x00'
    else:
        value = head + b'\x89' + entries[0][1:] + b'\x20\x00' + b''.join(entries[1:]) + tail
    assert snaps.parse(value) == -3


# ---- the notifies of a name and a colour ----
class Notify(Stock):
    """Stock's rename, default name and colour setter post their event, whose data waits in EVENTS as the pool copies it (0x40 bytes),
    until tell() has the event's notify writer, as the build hooks it, write it."""

    def __init__(self, m4emu, image):
        super().__init__(m4emu, image)
        m = self.m
        self.events = []
        m.stub(hs.POST, lambda m: self.events.append((m.reg('r0'), m.read(m.reg('r1'), 0x40))))
        for fn in MGR_LOCK:
            m.stub(fn)
        m.stub(0x28d960a4, lambda m: m.reg('r0', MGR))      # the manager's getter
        m.stub(OUT, lambda m: self.out.append(m.read(m.reg('r1'), m.reg('r2'))))
        snaps, six = self.modules[ms.MODULE], self.modules[hs.MODULE]
        self.data, self.shadow, self.six = snaps['snaps_data'] & ~1, snaps['snaps_shadow'] & ~1, six['six_data'] & ~1
        m.u8(self.six + 1, 1)                               # DIALECT
        for b, at in enumerate((MGR + RECS, self.shadow)):
            for i in range(3):
                m.write(at + REC * i, bytes(REC))
                m.write(at + REC * i + NAME, b'%c%d\0' % (b'AB'[b], i))
                m.u8(at + REC * i + 0x254, 0x10 * (b + 1) + i)
        m.write(MGR + RECS + 3 * REC, b'\x7f' * 0x180)       # what follows the three

    def cross(self):
        a, b = self.m.read(MGR + RECS, 3 * REC), self.m.read(self.shadow, 3 * REC)
        self.m.write(MGR + RECS, b)
        self.m.write(self.shadow, a)
        self.m.u8(self.data, 1 - self.m.read(self.data, 1)[0])

    def tell(self):
        """The oldest event's notify: {0x5c: the snapshot, 0x6d: its name or 0x42: its colour}."""
        event, data = self.events.pop(0)
        self.out = []
        self.m.write(STREAM, struct.pack('<2I', 0, OUT | 1))
        self.m.write(DATA, data)
        literal, _ = hs.NOTIFY_INDEXED[{0x44114: 0, 0x4411b: 1, 0x44119: 2}[event]]
        assert self.m.call(self.m.u32(literal) & ~1, STREAM, event, DATA) == 0
        assert self.m.read(DATA, 0x40) == data
        return msgpack.unpackb(b''.join(self.out), strict_map_key=False)


@pytest.mark.parametrize('bank', [0, 1])
@pytest.mark.parametrize('crosses', [0, 1])
def test_a_notify_tells_the_snapshot_named_or_coloured_though_the_bank_changed_since(m4emu, image, bank, crosses):
    n = Notify(m4emu, image)
    if bank:
        n.cross()
    n.m.write(SECTION, b'Bridge\0')
    n.m.call(hs.RENAME, MGR, 1, SECTION)
    n.m.call(hs.COLOUR_SET, MGR, 2, 0x45)
    n.m.call(SNAP_UNNAME, MGR, 0)
    if crosses:
        n.cross()
    assert n.tell() == {0x5c: 3 * bank + 1, 0x6d: 'Bridge\0'}
    assert n.tell() == {0x5c: 3 * bank + 2, 0x42: 0x45}
    told = n.tell()
    assert told[0x5c] == 3 * bank and told[0x6d].startswith('SNAPSHOT')


def test_two_notifies_waiting_from_different_banks_keep_theirs(m4emu, image):
    n = Notify(m4emu, image)
    n.m.call(hs.COLOUR_SET, MGR, 1, 0x21)
    n.cross()
    n.m.call(hs.COLOUR_SET, MGR, 1, 0x22)
    assert [n.tell(), n.tell()] == [{0x5c: 1, 0x42: 0x21}, {0x5c: 4, 0x42: 0x22}]


def test_stocks_footswitch_entries_past_the_count_are_free(m4emu, image):
    """Key 0x0d, no slot's: in a default record all eleven, and after a removal the one the others moved up from. What lets a bank
    take the live bank's entries past the count."""
    s = Stock(m4emu, image)
    m, at = s.m, [MGR + RECS + REC * i for i in range(3)]
    for fn in MGR_LOCK:
        m.stub(fn)
    m.stub(0x28d92a98)
    m.stub(0x28e04044)
    m.write(SECTION, b'SNAPSHOT 1\0')
    m.write(MGR, bytes(0x9b0))
    for a in at:
        m.write(a, b'\xee' * REC)
        m.call(0x28de14b4, MGR, a, SECTION)
        assert [m.read(a + 0x1e8 + 9 * k, 1)[0] for k in range(11)] == [13] * 11
        for k, slot in enumerate((6, 7, 8)):
            m.write(a + 0x1e8 + 9 * k, bytes([slot]) + bytes([0x50 + k]) * 8)
    m.u8(MGR + SWITCHES, 3)
    m.call(ms.REMOVE, MGR, 7)
    assert m.read(MGR + SWITCHES, 1)[0] == 2
    assert [[m.read(a + 0x1e8 + 9 * k, 1)[0] for k in range(11)] for a in at] == [[6, 8] + [13] * 9] * 3
    assert int.from_bytes(m.read((s.modules[ms.MODULE]['snaps_data'] & ~1) + 14, 2), 'little') == 1 << 7, 'the mark for the other bank'
