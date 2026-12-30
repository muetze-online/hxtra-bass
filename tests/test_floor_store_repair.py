"""floor_overlay feature store_repair (tools/patch_floor_store_repair.py, src/m4/floor/floor_store_repair.s) on the stock Floor base
(HELIX_FLOOR_HXF), alone and beside the features with settings.

The built image's own store code and the sector file code under it run in the emulator: open, write, close, size, check and read
of a file, with the store's shared buffer of 8 sectors as on the unit. Stubbed: the eMMC's sector reads and writes and the pool of
sector buffers (Disk), the locks, the log.
Gegenprobe: in the stock image a read of another file in the middle of a write puts that file's sectors into the new preset, an
open of the same file loses its start, and a repair takes the store's first file.
Not covered: the tasks' real timing, HX Edit, the flash itself (muetze's test).
Checked 2026-12-23."""
import os
import struct

import pytest

import test_floor_inst_level as ti
from test_floor_inst_level import fo, kp, m4asm, machine

pytestmark = pytest.mark.firmware
CASES = ('store_repair', 'store_repair,' + ti.ALL)
OPEN, WRITE, CLOSE, READ, SIZE, CHECK = 0x281125dc, 0x28112498, 0x28112290, 0x28112338, 0x281128b8, 0x28112918
STORE, FLAGS, HANDLE, OTHER, BUF, SHARED, POOL = (0x29f10000 + 0x1000 * i for i in (0, 1, 2, 3, 4, 6, 8))
FILES, STRIDE, START, COPY_SIZE = 8, 0x200, 0x1000, 0x1fff4     # the preset store's layout, fewer files
WRITERS = STORE + 0x78
FILE = 5
PIECES = 1024


def preset(seed, size):
    return b'\xa9l6-helix\0' + bytes((seed * 31 + i * 7 + i // 256) & 0xff for i in range(size - 10))


FIRST, OLD, NEW = preset(1, 7200), preset(2, 6729), preset(3, 7076)


@pytest.fixture(scope='module')
def images():
    """{features: Entry 0}, stock under ''"""
    stock = os.environ.get('HELIX_FLOOR_HXF')
    if not stock or not os.path.exists(stock) or not os.path.exists(m4asm.CLANG):
        pytest.skip('HELIX_FLOOR_HXF not set or no clang')
    data = kp.load_l6ia_from_any(stock)[0]
    return {'': kp.get_entry_swapped(data, 0),
            **{names: kp.get_entry_swapped(fo.overlay(data, names.split(',')), 0) for names in CASES}}


class Disk:
    """The eMMC and the pool of sector buffers under the sector file code. after_read: what another task does while the store
    waits for a read; .fails: reads until one fails; .free, .most: the pool's buffers left, and at most out."""
    READ, WRITE, GET, PUT, SIZE = 0x1000504c, 0x10005194, 0x10004a5c, 0x10004a88, 0x200

    def __init__(self):
        self.bytes, self.written, self.after_read, self.free, self.most = {}, set(), None, [POOL + i * 0x200 for i in range(10)], 0
        self.fails = 0

    def on(self, m):
        m.stub(self.READ, self.read)
        m.stub(self.WRITE, self.write)
        m.stub(self.GET, self.get)
        m.stub(self.PUT, lambda m: self.free.append(m.reg('r0')))
        m.stub(0x10004a68, lambda m: m.reg('r0', int(POOL <= m.reg('r0') < POOL + 10 * 0x200)))

    def get(self, m):
        m.reg('r0', self.free.pop(0) if self.free else 0)
        self.most = max(self.most, 10 - len(self.free))

    def read(self, m):
        to, at, n = m.reg('r0'), m.reg('r1') * 0x200, m.reg('r2') * 0x200
        if self.fails:
            self.fails -= 1
            if not self.fails:
                return m.reg('r0', -5)
        m.write(to, bytes(self.bytes.get(at + i, 0) for i in range(n)))
        if self.after_read:
            self.after_read(m)
        m.reg('r0', n)

    def write(self, m):
        data, sector, n = m.reg('r0'), m.reg('r1'), m.reg('r2')
        for i, b in enumerate(m.read(data, n * 0x200)):
            self.bytes[sector * 0x200 + i] = b
        self.written |= set(range(sector, sector + n))
        m.reg('r0', n * 0x200)


class Store:
    """The emulated M4 with one store of FILES files: the first and FILE written twice, so both their copies are in use."""

    def __init__(self, m4emu, e0):
        self.m, self.flash = machine(m4emu, e0), Disk()
        m = self.m
        self.flash.on(m)
        for fn in (0x1008910c, 0x10089148, 0x10089168, 0x28109ce8):
            m.stub(fn, lambda m: m.reg('r0', 0))
        m.write(STORE, struct.pack('<9I', FILES, STRIDE, START, START + FILES * STRIDE, COPY_SIZE, SHARED, 3, FLAGS, FLAGS + 0x100))
        for data, file in ((FIRST, 0), (FIRST, 0), (OLD, FILE), (OLD, FILE)):
            self.write(file, data)
            assert m.u32(WRITERS) == 0

    def ok(self, fn, *args):
        r = self.m.call(fn, *args)
        assert r < 0x80000000, (hex(fn), r - (1 << 32))
        return r

    def write(self, file, data, between=None):
        """As HX Edit's preset arrives, in pieces; between: {piece: what another task does before it}."""
        self.ok(OPEN, STORE, file, 1, HANDLE)
        for k, i in enumerate(range(0, len(data), PIECES)):
            if k in (between or {}):
                between[k]()
            self.m.write(BUF, data[i:i + PIECES])
            self.ok(WRITE, HANDLE, BUF, len(data[i:i + PIECES]))
        self.ok(CLOSE, HANDLE)

    def read(self, file):
        self.ok(OPEN, STORE, file, 0, OTHER)
        out, size = b'', self.m.u32(OTHER + 0x30)
        while len(out) < size:
            n = self.ok(READ, OTHER, BUF + 0x1000, 0x200)
            assert n
            out += self.m.read(BUF + 0x1000, n)
        self.ok(CLOSE, OTHER)
        return out

    def header(self, file, copy):
        return (START + file * STRIDE) * 0x200 + 12 * copy

    def body(self, file, copy):
        at = (START + file * STRIDE) * 0x200 + 0x18 + copy * COPY_SIZE
        return bytes(self.flash.bytes.get(at + i, 0) for i in range(0x2000))


@pytest.mark.parametrize('names', CASES)
@pytest.mark.parametrize('piece', [1, 2, 3, 6])
@pytest.mark.parametrize('how', ['size', 'check', 'read'])
def test_an_open_during_a_write(m4emu, images, names, piece, how):
    """Another task's open in the middle of a write gets the old preset and leaves the new one whole."""
    s, seen = Store(m4emu, images[names]), []
    look = {'size': lambda: s.ok(SIZE, STORE, FILE), 'check': lambda: s.m.call(CHECK, STORE, FILE), 'read': lambda: s.read(FILE)}[how]
    old = look()
    assert how == 'check' or old == (OLD if how == 'read' else len(OLD))
    s.write(FILE, NEW, {piece: lambda: seen.append(look())})
    assert seen == [old] and s.read(FILE) == NEW and s.read(0) == FIRST


@pytest.mark.parametrize('names', CASES)
@pytest.mark.parametrize('piece', [1, 2, 3, 6])
@pytest.mark.parametrize('how', ['size', 'check', 'read'])
def test_another_file_opened_during_a_write(m4emu, images, names, piece, how):
    """Reading another preset between two pieces leaves the one being written, and the one read, whole."""
    s, seen = Store(m4emu, images[names]), []
    look = {'size': lambda: s.ok(SIZE, STORE, 0), 'check': lambda: s.m.call(CHECK, STORE, 0), 'read': lambda: s.read(0)}[how]
    old = look()
    s.write(FILE, NEW, {piece: lambda: seen.append(look())})
    assert seen == [old] and s.read(FILE) == NEW and s.read(0) == FIRST and len(s.flash.free) == 10


@pytest.mark.parametrize('piece', [2, 3])
def test_stock_mixes_two_files(m4emu, images, piece):
    """The stock image: what was in the shared buffer when the other file was read is lost, the length and the rest are right."""
    s = Store(m4emu, images[''])
    s.write(FILE, NEW, {piece: lambda: s.read(0)})
    got, cut = s.read(FILE), piece * PIECES
    assert len(got) == len(NEW) and got[cut:] == NEW[cut:] and got[:cut] != NEW[:cut] and got[:10] != NEW[:10]


@pytest.mark.parametrize('names', CASES)
def test_two_files_written_at_once(m4emu, images, names):
    s = Store(m4emu, images[names])
    s.ok(OPEN, STORE, 1, 1, OTHER)

    def other(i):
        s.m.write(BUF, FIRST[i:i + PIECES])
        s.ok(WRITE, OTHER, BUF, len(FIRST[i:i + PIECES]))
    s.write(FILE, NEW, {k: lambda k=k: other(k * PIECES) for k in range(7)})
    other(7 * PIECES)
    s.ok(CLOSE, OTHER)
    assert s.read(FILE) == NEW and s.read(1) == FIRST and s.flash.most <= 4 and len(s.flash.free) == 10


@pytest.mark.parametrize('piece', [2, 3])
def test_stock_loses_the_start(m4emu, images, piece):
    """The stock image: what was written before the open of the same file is lost to its repair, the rest is right."""
    s = Store(m4emu, images[''])
    s.write(FILE, NEW, {piece: lambda: s.m.call(SIZE, STORE, FILE)})
    got, cut = s.read(FILE), piece * PIECES
    assert len(got) == len(NEW) and got[cut:] == NEW[cut:] and got[:cut] != NEW[:cut] and got[:10] != NEW[:10]


@pytest.mark.parametrize('names', CASES)
@pytest.mark.parametrize('copy', [0, 1])
def test_a_broken_copy_is_still_repaired(m4emu, images, names, copy):
    """Without a writer a bad header (a power cut) is repaired as in stock, but from the file's own good copy."""
    for image, source in ((names, NEW), ('', FIRST)):
        s = Store(m4emu, images[image])
        s.write(FILE, NEW)
        s.write(FILE, NEW)
        for i in range(12):
            s.flash.bytes[s.header(FILE, copy) + i] = 0x5a
        at = (START + FILE * STRIDE) * 0x200 + 0x18 + copy * COPY_SIZE
        for i in range(len(NEW)):
            s.flash.bytes[at + i] = 0
        assert s.ok(SIZE, STORE, FILE) == len(NEW)
        assert s.body(FILE, copy)[:len(NEW)] == source[:len(NEW)]
        if image:
            assert s.read(FILE) == NEW


@pytest.mark.parametrize('names', CASES)
def test_a_write_that_ends_during_the_open(m4emu, images, names):
    """The writer ends between the open's look at the headers and its repair: the count from the open's start holds it off."""
    s = Store(m4emu, images[names])
    s.ok(OPEN, STORE, FILE, 1, HANDLE)
    s.m.write(BUF, NEW[:PIECES])
    s.ok(WRITE, HANDLE, BUF, PIECES)
    assert s.m.u32(WRITERS) == 1
    s.flash.written.clear()
    s.flash.after_read = lambda m: m.u32(WRITERS, 0)     # the headers are read first; then the count goes, as at the writer's end
    assert s.m.call(SIZE, STORE, FILE) == len(OLD) and s.m.u32(WRITERS) == 0 and not s.flash.written


OPENS = {'size': lambda s: s.m.call(SIZE, STORE, FILE), 'check': lambda s: s.m.call(CHECK, STORE, FILE),
         'read': lambda s: s.m.call(OPEN, STORE, FILE, 0, OTHER), 'write': lambda s: s.m.call(OPEN, STORE, FILE, 1, OTHER)}


def spoil(s, copy):
    for i in range(12):
        s.flash.bytes[s.header(FILE, copy) + i] = 0x5a


@pytest.mark.parametrize('names', CASES)
@pytest.mark.parametrize('how', OPENS)
@pytest.mark.parametrize('broken', [None, 0, 1])
def test_a_failed_open_gives_its_buffer_back(m4emu, images, names, how, broken):
    """The k-th read of an open fails, for every k until it goes through, with both copies good or one to repair: the error comes
    back, a good copy's header stays (the stock repair writes the bad one's with its first sector), the pool has all its buffers,
    and the file opens after it. But for the second read of a repair: the stock repair opens the file a second time with a buffer
    of the pool and keeps that when this open fails, with our code or without."""
    s, failed, good = Store(m4emu, images[names]), 0, [c for c in (0, 1) if c != broken]
    for k in range(1, 80):
        if broken is not None:
            spoil(s, broken)
        s.flash.fails, before = k, [bytes(s.flash.bytes[s.header(FILE, c) + i] for i in range(12)) for c in good]
        r = OPENS[how](s)
        if s.flash.fails:                       # it needed fewer reads
            s.flash.fails = 0
            break
        assert r >= 0x80000000, k
        failed += 1
        assert len(s.flash.free) == 10 - (k == 2 and broken is not None) and s.m.u32(WRITERS) == 0, k
        s.flash.free = [POOL + i * 0x200 for i in range(10)]
        assert before == [bytes(s.flash.bytes[s.header(FILE, c) + i] for i in range(12)) for c in good], k
    else:
        pytest.fail('no open went through')
    assert failed >= (1 if broken is None else 3)
    if how in ('read', 'write'):
        s.m.call(CLOSE, OTHER)
    s.write(FILE, NEW)
    assert s.read(FILE) == NEW and len(s.flash.free) == 10


@pytest.mark.parametrize('names', CASES)
def test_failed_opens_do_not_use_up_the_pool(m4emu, images, names):
    s = Store(m4emu, images[names])
    for _ in range(12):
        s.flash.fails = 1
        assert s.m.call(SIZE, STORE, FILE) >= 0x80000000
    assert s.ok(SIZE, STORE, FILE) == len(OLD)
    left, s.flash.free = s.flash.free, []       # the pool is empty: the open fails, and gives nothing back
    assert s.m.call(SIZE, STORE, FILE) >= 0x80000000 and not s.flash.free
    s.flash.free = left
    assert s.ok(SIZE, STORE, FILE) == len(OLD) and len(s.flash.free) == 10


def test_the_stock_repair_keeps_a_buffer(m4emu, images):
    """The one buffer our code leaves out of the pool is lost in the stock image as well: at the repair's own open."""
    lost = []
    for k in range(1, 6):
        s = Store(m4emu, images[''])
        spoil(s, 0)
        s.flash.fails = k
        assert s.m.call(SIZE, STORE, FILE) >= 0x80000000
        lost.append(10 - len(s.flash.free))
    assert lost == [0, 1, 0, 0, 0]


def test_only_the_open_changes(images):
    """The store's code but for the three jumps and the one instruction is stock."""
    import patch_floor_mirror as fm
    import patch_floor_store_repair as sr
    lo, n = 0x28111000, 0x2000
    a, b = (e[fm.offset(e, lo, n):][:n] for e in (images[''], images['store_repair']))
    sites = [(va, 8) for va, *_ in sr.JUMPS] + [(sr.SOURCE[0], 2)]
    assert {lo + i for i in range(n) if a[i] != b[i]} <= {va + i for va, k in sites for i in range(k)}
