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
from firmware import built_e0, seen_modules
from test_hxedit_snapshot_files import LIB_PUT, NAMES, REFUSED, preset_file
from test_hxedit_snapshots import A, B, CONTROLLERS, CUR, FLAGS, NAME, RECS, SWITCHES, fields
from test_more_snapshots import MODS, IDS, REC

pytestmark = pytest.mark.firmware

ENV = {'HX_MORE_SNAPSHOTS': '1', 'HX_EDIT_SNAPSHOTS': '1'}
FREE = 0x28600000                           # the test's own data: SDRAM no segment of the image fills
STREAM, REQUEST, DATA, FS, VT, IN_USE = (FREE + i * 0x10000 for i in range(6))
MGR, SECTION, OUT = FREE + 0x60000, FREE + 0x70000, FREE + 0x80000
SRAM = (0x20000000, 0x40000)
OPEN, FS_READ, FILE_ABORT = 0x28daaad8, 0x28daa268, 0x28daa3f0
AT_SECTOR, SHUT = 0x28da4378, 0x28da43ec    # the file system's open at a sector and close, under the store
LOCK_INIT, LOCK_TAKE = 0x100034b0, 0x100034bc
STORE_OF, FILE_ID, NAME_SET, STORE_OF2, DELETE_RAW, SAME_SETLIST = (0x28df1ae8, 0x28df0624, 0x28df0204, 0x28df1af0, 0x28daa608,
                                                                    0x28df17a8)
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
    """The build's Entry 0 in unicorn, its code runnable where the image has it."""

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
        m.stub(FILE_ID, lambda m: m.reg('r0', FILE))
        m.stub(DELETE_RAW, lambda m: m.reg('r0', 0))
        m.stub(SAME_SETLIST, lambda m: m.reg('r0', 1))
        m.stub(NAME_SET, lambda m: self.names.append((m.reg('r0'), m.reg('r1'))))
        m.stub(ERROR_TEXT, lambda m: m.reg('r0', 0))
        m.stub(REPLY, lambda m: self.replies.append(m.reg('r2')))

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

    def put(self, file, command='sf_put', chunk=0x190):
        """Write preset, a request per chunk -> the last request's result."""
        del self.writes[:], self.names[:], self.replies[:]
        self.m.write(REQUEST, struct.pack('<I2x2xI4xBB2xHH', 0, 7, 0, FILE, len(file), 0))
        for i in range(0, len(file), chunk):
            part = file[i:i + chunk]
            self.m.write(DATA, part)
            self.m.u32(STREAM + 0x20, DATA)
            self.m.u32(STREAM + 0x0c, len(part) + (0 if i else 0x170))
            result = self.m.call(LIB_PUT if command == 'stock' else self.at(command), STREAM, REQUEST)
            if result:
                break
        return result

    def get(self):
        """The preset in the place, read with the store's own open and read; '' for none."""
        handle = FREE + 0x90000
        self.m.write(handle, bytes(0x60))
        self.m.u32(STREAM + 0x100, 0)
        self.m.reg('sp', 0)
        fn = self._open_call()
        assert self.m.call(fn, FS, FILE, 0, handle) < 0x80000000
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


def test_a_refused_write_with_a_name_has_named_the_preset(store):
    """Stock sets the name in the preset list right after it opened the place, before any byte: a refusal comes too late for it, as
    does an error of the storage without the feature."""
    assert store.put(of_three(1)) == 0
    assert store.put(next(refusals())[1], 'sf_put_named') == REFUSED and len(store.names) == 1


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
