"""floor_overlay feature store_repair (tools/patch_floor_store_repair.py, src/m4/floor/floor_store_repair.s) on the stock Floor base
(HELIX_FLOOR_HXF), alone and beside the features with settings.

The built image's own store code runs in the emulator: open, write, close, size, check and read of a file. Stubbed: the sector
reads and writes (test_floor_inst_level.Flash), the locks, the log.
Gegenprobe: in the stock image the same open in the middle of a write destroys the start of the preset, and its repair takes the
store's first file.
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
STORE, FLAGS, HANDLE, OTHER, BUF = 0x29f10000, 0x29f11000, 0x29f12000, 0x29f13000, 0x29f14000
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


class Flash(ti.Flash):
    """after_read: what another task does while the store waits for a read."""
    after_read = None

    def read(self, m, at):
        super().read(m, at)
        if self.after_read:
            self.after_read(m)


class Store:
    """The emulated M4 with one store of FILES files: the first and FILE written twice, so both their copies are in use."""

    def __init__(self, m4emu, e0):
        self.m, self.flash = machine(m4emu, e0), Flash(fill=0)
        m = self.m
        self.flash.on(m)
        for fn in (0x1008910c, 0x10089148, 0x10089168, 0x28109ce8):
            m.stub(fn, lambda m: m.reg('r0', 0))
        m.write(STORE, struct.pack('<9I', FILES, STRIDE, START, START + FILES * STRIDE, COPY_SIZE, 0, 0, FLAGS, FLAGS + 0x100))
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


@pytest.mark.parametrize('piece', [2, 3])
def test_stock_loses_the_start(m4emu, images, piece):
    """The stock image: every byte written before the open is the first file's, the rest the new preset's."""
    s = Store(m4emu, images[''])
    s.write(FILE, NEW, {piece: lambda: s.m.call(SIZE, STORE, FILE)})
    got, cut = s.read(FILE), piece * PIECES
    assert len(got) == len(NEW) and got[cut:] == NEW[cut:] and got[:cut] == FIRST[:cut] != NEW[:cut]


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


def test_only_the_open_changes(images):
    """The store's code but for the two jumps and the one instruction is stock."""
    import patch_floor_mirror as fm
    import patch_floor_store_repair as sr
    lo, n = 0x28111000, 0x2000
    a, b = (e[fm.offset(e, lo, n):][:n] for e in (images[''], images['store_repair']))
    sites = [(va, 8) for va, *_ in sr.JUMPS] + [(sr.SOURCE[0], 2)]
    assert {lo + i for i in range(n) if a[i] != b[i]} <= {va + i for va, k in sites for i in range(k)}
