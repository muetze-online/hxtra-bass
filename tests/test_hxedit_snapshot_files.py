"""src/m4/hxedit_snapshots.s's preset files, run in unicorn as tests/test_hxedit_snapshots.py runs the rest of the module, with
stand-ins for the librarian's read preset and write preset (tests/data/hxedit_snapshots_librarian.s) and Python files behind the
handle: a file read with the feature's command lists six snapshots, from More Snapshots' key, from the feature's own or as three
unused ones; a file written with it is stored with a list of three and entries 4-6 under the feature's key, or refused; a load
reads that key into bank B; and the librarian's own commands pass their files as they are."""
import struct

import msgpack
import pytest

import patch_menu as pm
import usb_commands
from features import hxedit_snapshots as hs, more_snapshots as ms
from firmware import branch_target, built
from test_hxedit_snapshots import A, B, HEADER, NAME, STREAM, USB_REGISTER, Six, entry, fields, rec, section
from test_more_snapshots import ENGINE, IDS, MGR, MODS, OPEN, REC, head, module_of

LIB, HANDLE, H_POS = hs.LIB_STATE, hs.LIB_STATE + 0xc, 0x44
LIB_GET, LIB_PUT, LIB_PUT_NAMED = 0x28e1af24, 0x28e1a8d8, 0x28e19d78
GET_CHECK, PUT_CHECK, PUT_NAMED_CHECK = 0x28e17398, 0x28e17578, 0x28e177bc
STORE, DATA, SEND, CLOSE, ABORT, PARSED = 0x28940000, 0x28950000, 0x28960000, 0x28960010, 0x28960020, 0x28970000
START = 0x40                                # where the handle's reads start, in the storage
REFUSED = -0x2e & 0xffffffff
S_MODE, S_SERVE, S_STAGED, FILE_MAX = 0, 1, 16, 0x5000 - 4       # in sf_data
OTHER = ((7, b'\x01'), (0, b'\xa3abc'), (1, b'\x92\x01\x02'), (3, b'\xc0'), (4, b'\xda\x00\x04wxyz'), (2, b'\x00'), (5, b'\xc3'),
         (6, b'\xcb' + bytes(8)))            # the file's other keys, in the order stock writes them
NAMES = b'\x0c\x92\xa3abc\xc0'              # stock's key 12
E = [entry(r) for r in A + B]
UNUSED = [rec(0, b'SNAPSHOT %d' % n, valid=0) for n in (4, 5, 6)]


def pairs(tail):
    unpacker = msgpack.Unpacker(raw=True)
    unpacker.feed(tail)
    return len(list(unpacker)) // 2


def stock_end(tail):
    """How much of tail is stock's: its key 12, when tail starts with it."""
    if tail[:1] != b'\x0c':
        return 0
    unpacker = msgpack.Unpacker(raw=True)
    unpacker.feed(tail[1:])
    unpacker.skip()
    return 1 + unpacker.tell()


def preset_file(value, tail=b'', keys=None, end=None):
    """A preset file as the unit lays one out: "l6-helix", twelve offsets, the map with eight stand-in keys and the snapshot
    section, then tail, stock's key 12 and the features' keys, which the map counts (keys, else as many as tail holds). The
    last offset is where stock's own bytes end and the features' keys start (seen on a unit: the loader reads its section 10
    from there to the file's end), unless end gives another."""
    parts = [bytes([k]) + v for k, v in OTHER]
    body = bytes([0x80 | 9 + (pairs(tail) if keys is None else keys)]) + b''.join(parts)
    starts = [62 + sum(map(len, parts[:i])) for i in range(len(parts))]
    snaps = 61 + len(body)
    after = snaps + 1 + len(value)
    toc = [61] + starts[1:] + [62, snaps, after, after + stock_end(tail) if end is None else end]
    return b'\xa9l6-helix\0\xda\x00\x30' + struct.pack('<12I', *toc) + body + b'\x0a' + value + tail


def bank_key(records, mark=0):
    """More Snapshots' key: bank B's records, and the mark of a save in bank B."""
    return head(mark) + b''.join(records)


def filler(n):
    """Another feature's key, of n bytes."""
    return bytes([0x70, 0xc5]) + struct.pack('>H', n) + bytes(n)


def our_key(entries, opens=0, magic=b'HX6E', version=1, count=None):
    data = magic + bytes([version, opens, 0, 0]) + b'\x0a\x81\x0a' + bytes([0x90 | len(entries) if count is None else count]) \
        + b''.join(entries)
    return bytes([hs.FILE_KEY, 0xc5]) + struct.pack('>H', len(data)) + data


class Files(Six):
    """Six with the librarian's stand-ins at stock's addresses, the preset file engine with both features' keys, and a file."""

    def __init__(self, m4emu, **kw):
        super().__init__(m4emu, **kw)
        m, mgr = self.m, self.mgr
        keys = {ms.FILE_KEY: ('more_snapshots', mgr.at + mgr.sym['snaps_key_write'], mgr.at + mgr.sym['snaps_key_found']),
                hs.FILE_KEY: ('hxedit_snapshots', self.at('sf_key_write'), self.at('sf_key_found'))}
        engine, esym = m4emu.assemble('src/m4/preset_keys.s', MODS, IDS, inc={'preset_keys.inc': pm.preset_keys_inc(keys)})
        assert esym['pk_buffer'] == mgr.esym['pk_buffer'], "Six's set edit buffer calls it by its address"
        mgr.esym = esym
        m.load(ENGINE, engine)
        names = {'SF_LENGTH': self.at('sf_length'), 'SF_READ': self.at('sf_read'), 'SF_WRITE': self.at('sf_write'), 'SEND': SEND,
                 'CLOSE': CLOSE, 'ABORT': ABORT}
        code, lsym = m4emu.assemble('tests/data/hxedit_snapshots_librarian.s', MODS, IDS,
                                    inc={'lib.inc': ''.join(f'.equ {n}, {v | 1:#x}\n' for n, v in names.items())})
        for at, fn in ((LIB_GET, 'get'), (LIB_PUT, 'put'), (LIB_PUT_NAMED, 'put')):
            m.load(at - lsym[fn], code)
        self.file, self.limit, self.fail_read, self.fail_write = b'', 0x1000, None, None
        self.reads, self.sent, self.stored, self.events, self.modes = [], [], [], [], []
        m.stub(hs.FILE_LENGTH, self._length)
        m.stub(hs.FILE_READ, self._read)
        m.stub(hs.FILE_WRITE, self._write)
        m.stub(SEND, lambda m: self.sent.append(m.read(m.reg('r0'), m.reg('r1'))))
        m.stub(CLOSE, lambda m: self.events.append('close'))
        m.stub(ABORT, lambda m: self.events.append('abort'))
        m.u32(LIB + 4, STORE)
        m.u32(STORE + 0x10, 0x5000)

    def var(self, i, n=1):
        return int.from_bytes(self.m.read(self.at('sf_data') + i, n), 'little')

    def _length(self, m):
        assert m.reg('r0') == HANDLE
        self.modes.append(self.var(S_MODE))
        m.reg('r0', len(self.file))

    def _read(self, m):
        """(handle, to, n) -> the bytes read from the handle's position on, limit at most at a time; negative for fail_read."""
        assert m.reg('r0') == HANDLE
        pos = m.u32(HANDLE + H_POS) - START
        if self.fail_read == len(self.reads):
            self.reads.append(None)
            return m.reg('r0', -0xca)
        n = min(m.reg('r2'), self.limit, len(self.file) - pos)
        m.write(m.reg('r1'), self.file[pos:pos + n])
        m.u32(HANDLE + H_POS, START + pos + n)
        self.reads.append(n)
        m.reg('r0', n)

    def _write(self, m):
        assert m.reg('r0') == HANDLE
        if self.fail_write == len(self.stored):
            return m.reg('r0', -0xd2)
        self.stored.append(m.read(m.reg('r1'), m.reg('r2')))
        m.reg('r0', 0)

    def get(self, file, six=True, limit=0x1000):
        """Read preset with the feature's command, or the librarian's own -> the bytes sent."""
        self.file, self.limit = file, limit
        del self.sent[:], self.reads[:], self.modes[:]
        self.m.u32(HANDLE + H_POS, START)
        self.m.call(self.at('sf_get') if six else LIB_GET, STREAM, HEADER)
        assert self.modes == [int(six)] and (self.var(S_MODE), self.var(S_SERVE)) == (0, 0)
        assert all(len(s) <= 0x200 for s in self.sent)
        return b''.join(self.sent)

    def put(self, file, command='sf_put', chunk=0x190):
        """Write preset, a request per chunk -> (the bytes stored, the last request's result)."""
        fn = self.at(command) if isinstance(command, str) else command
        self.m.u8(LIB, 0)
        del self.stored[:], self.events[:]
        for i in range(0, len(file), chunk):
            part = file[i:i + chunk]
            self.m.write(DATA, part)
            self.m.u32(STREAM + 0x20, len(file))
            result = self.m.call(fn, STREAM, DATA, len(part))
            assert self.var(S_MODE) == 0
            if result:
                break
        return b''.join(self.stored), result

    def load(self, file):
        """A preset load: section 10 through the engine, then the parser's chain with the snapshot section -> its result."""
        toc = struct.unpack_from('<12I', file, 13)
        self.mgr.section = file[toc[11]:]              # the loader's section 10 (0x28def9a8): from the last offset on
        self.mgr.read_section()
        data = file[toc[9]:toc[10]]
        self.m.write(PARSED, data)
        del self.parses[:], self.nests[:]
        return self.m.call(ms.PARSE, MGR, PARSED, len(data), 0)


@pytest.fixture
def files(m4emu):
    return Files(m4emu)


def test_the_ledger_gives_the_feature_its_file_commands():
    assert (hs.CMD_FILE_GET, hs.CMD_FILE_PUT, hs.CMD_FILE_PUT_NAMED) == usb_commands.of('hxedit_snapshots')[2:] == (0x1f, 0x20, 0x26)
    assert hs.FILE_KEY not in (ms.FILE_KEY, 12) and 12 < hs.FILE_KEY < 0x80


def test_the_file_commands_are_registered_at_boot(files):
    """Each as the librarian's own: its parameter check, and its handler in the same place."""
    seen = []
    files.m.stub(USB_REGISTER, lambda m: seen.append((m.reg('r0'), struct.unpack('<3I', m.read(m.reg('r1'), 12)))))
    files.call('six_register')
    assert seen[2:] == [(hs.CMD_FILE_GET, (GET_CHECK | 1, files.at('sf_get') | 1, 0)),
                        (hs.CMD_FILE_PUT, (PUT_CHECK | 1, 0, files.at('sf_put') | 1)),
                        (hs.CMD_FILE_PUT_NAMED, (PUT_NAMED_CHECK | 1, 0, files.at('sf_put_named') | 1))]


# ---- the read ----
@pytest.mark.parametrize('mark', [0, 1])
@pytest.mark.parametrize('names', [b'', NAMES])
@pytest.mark.parametrize('limit', [0x1000, 0x1c0])
def test_a_read_lists_bank_b_from_more_snapshots_key(files, mark, names, limit):
    """The unit's own file: bank A's three in the list, bank B's records in More Snapshots' key. The stock writer writes the
    entries of 4..6 from those records and the offsets after them move. The current snapshot stays the one of bank A, also in a
    file saved in bank B: that save wrote the blocks with bank A live, and HX Edit takes the current snapshot's values from the
    blocks, so 4..6 named there would get bank A's."""
    tail = names + bank_key(B, mark)
    out = files.get(preset_file(section(1, E[:3]), tail), limit=limit)
    assert out == preset_file(section(1, E), tail)
    assert sum(files.reads) == len(files.file) and files.m.u32(HANDLE + H_POS) == START
    assert [fields(r) for r in files.shadow()] != [fields(r) for r in B], 'the preset loaded is another: its bank B is not touched'


@pytest.mark.parametrize('opens', [0, 1])
@pytest.mark.parametrize('names', [b'', NAMES])
def test_a_read_lists_the_entries_of_the_features_key(files, opens, names):
    """A file the copy wrote: entries 4..6 as it sent them, back in the list."""
    tail = names + our_key(E[3:], opens)
    assert files.get(preset_file(section(2, E[:3]), tail)) == preset_file(section(2 + 3 * opens, E), tail)


def test_more_snapshots_key_goes_before_the_features(files):
    tail = our_key([entry(r) for r in UNUSED], 1) + bank_key(B)
    assert files.get(preset_file(section(0, E[:3]), tail)) == preset_file(section(0, E), tail)


@pytest.mark.parametrize('tail', [b'', NAMES, NAMES + bytes([0x64, 0xc5, 0x07, 0x27]) + b'HX6B\1\0\0\0' + bytes(3 * REC - 1),
                                  head()[:4] + b'HX6C' + bytes(4 + 3 * REC), our_key(E[3:], magic=b'HX6F'),
                                  our_key(E[3:], version=2), our_key(E[3:5]), our_key(E[3:], count=0x94)])
def test_a_read_without_either_key_lists_three_unused_snapshots(files, tail):
    """A stock preset, or keys that are not whole: 4..6 with their default names and no sound, written from records made under
    D, as the record defaults want it."""
    files.mgr.inits.clear()
    assert files.get(preset_file(section(2, E[:3]), tail)) == preset_file(section(2, E[:3] + [entry(r) for r in UNUSED]), tail)
    assert files.mgr.inits == [b'SNAPSHOT 4', b'SNAPSHOT 5', b'SNAPSHOT 6']
    assert files.mgr.d_depth == 0, 'D let go'


@pytest.mark.parametrize('file', [
    b'', b'\xa9l6-helix\0', preset_file(section(0, E[:2])), preset_file(section(0, E[:4])),
    preset_file(section(0, E[:3], count=b'\xdc\x00\x03')), b'\xa8' + preset_file(section(0, E[:3]))[1:],
    preset_file(section(0, E[:3]))[:-30], preset_file(section(0, E[:3])).replace(b'\x0a\x86', b'\x0b\x86'),
    preset_file(section(0, E[:3]), filler(FILE_MAX - 10 - len(preset_file(section(0, E[:3]), filler(0)))))])
def test_a_file_that_is_not_one_with_a_list_of_three_goes_out_as_it_is(files, file):
    """No file, another list, a broken one, or one that would outgrow the buffer: stock's bytes, read again from the start."""
    assert files.get(file) == file
    assert files.m.u32(HANDLE + H_POS) == START + len(file)


def test_a_file_longer_than_the_buffer_is_not_read_twice(files):
    file = preset_file(section(0, E[:3]), filler(0x5000))
    assert files.get(file) == file and sum(files.reads) == len(file)


@pytest.mark.parametrize('fail', [0, 2])
def test_a_read_that_fails_leaves_the_file_to_stock(files, fail):
    """The handle's position goes back, and stock's reads meet the error or not, as without the feature."""
    files.fail_read = fail
    file = preset_file(section(1, E[:3]), bank_key(B))
    assert files.get(file, limit=0x300) == file
    assert files.reads[fail] is None


def test_the_librarians_own_read_gives_the_file_as_it_is(files):
    file = preset_file(section(1, E[:3]), NAMES + bank_key(B, 1))
    assert files.get(file, six=False) == file
    assert files.reads == [0x200] * (len(file) // 0x200) + [len(file) % 0x200], "stock's reads, of the handle"


# ---- the write ----
@pytest.mark.parametrize('cur, opens', [(0, 0), (2, 0), (3, 1), (5, 1)])
@pytest.mark.parametrize('names', [b'', NAMES])
@pytest.mark.parametrize('chunk', [0x190, 0x5000, 61])
@pytest.mark.parametrize('command', ['sf_put', 'sf_put_named'])
def test_a_write_of_six_is_stored_with_three_and_the_rest_under_the_features_key(files, cur, opens, names, chunk, command):
    """The list is cut to the three stock has room for, the current snapshot named within its bank, and entries 4..6 follow the
    file's last key as they came, with one key more in the map and the offsets moved."""
    stored, result = files.put(preset_file(section(cur, E), names), command, chunk)
    assert result == 0 and files.events == ['close']
    assert stored == preset_file(section(cur % 3, E[:3]), names + our_key(E[3:], opens))
    assert all(len(s) <= 0x200 for s in files.stored)


@pytest.mark.parametrize('names', [b'', NAMES])
def test_a_write_of_six_with_4_to_6_unused_is_stored_as_a_preset_of_three(files, names):
    """A preset without bank B stays one: no key, the file as a stock HX Edit would have sent it."""
    stored, result = files.put(preset_file(section(1, E[:3] + [entry(r) for r in UNUSED]), names))
    assert result == 0 and stored == preset_file(section(1, E[:3]), names)


@pytest.mark.parametrize('used', [rec(0, b'SNAPSHOT 5'), rec(0, b'Mine', valid=0, renamed=1), rec(0, b'SNAPSHOT 5', valid=0, colour=4),
                                  rec(0, b'SNAPSHOT 5', valid=0, colour=0x85)])
def test_a_sound_a_name_or_a_colour_in_4_to_6_keeps_them(files, used):
    rest = [entry(UNUSED[0]), entry(used), entry(UNUSED[2])]
    stored, result = files.put(preset_file(section(0, E[:3] + rest)))
    assert result == 0 and stored == preset_file(section(0, E[:3]), our_key(rest))


def test_the_current_snapshot_in_an_unused_4_to_6_keeps_them(files):
    rest = [entry(r) for r in UNUSED]
    stored, result = files.put(preset_file(section(4, E[:3] + rest)))
    assert result == 0 and stored == preset_file(section(1, E[:3]), our_key(rest, 1))


@pytest.mark.parametrize('n', [0, 1, 3])
def test_a_write_of_three_at_most_is_stored_as_it_came(files, n):
    file = preset_file(section(0, E[:n]), NAMES + bank_key(B))
    assert files.put(file) == (file, 0) and files.events == ['close']


def refused():
    """Files with a list the feature cannot cut to three; the last is one byte longer than the buffer takes."""
    six = section(0, E)
    yield 'four', preset_file(section(0, E[:4]))
    yield 'five', preset_file(section(0, E[:5]))
    yield 'seven', preset_file(section(0, E + E[:1]))
    yield 'a list of 16 and more', preset_file(section(0, E, count=b'\xdc\x00\x06'))
    yield 'no file', b'\xa8' + preset_file(six)[1:]
    yield 'no section where the offsets have it', preset_file(six).replace(b'\x0a\x86', b'\x0b\x86')
    yield 'a section that ends early', preset_file(six)[:-30]
    yield 'a current snapshot past the six', preset_file(section(6, E))
    yield 'a current snapshot of two bytes', preset_file(section(0x80, E))
    yield 'a map that is full', preset_file(six, keys=6)
    yield 'a last offset before the list', preset_file(six, end=5)
    yield 'a last offset past the file', preset_file(six, end=len(preset_file(six)) + 1)
    file = bytearray(preset_file(six))
    toc = struct.unpack_from('<12I', file, 13)
    struct.pack_into('<I', file, 13 + 4, toc[10] - 30)
    yield 'an offset into the entries that go', bytes(file)
    yield 'more than the buffer holds', preset_file(six, filler(FILE_MAX - 15 - len(preset_file(six, filler(0)))))


def long_entries(n):
    """Bank B's three entries in n bytes: the first with a name longer than the unit keeps, a str16."""
    pad = n - sum(map(len, E[3:])) - 2
    name = B[0][NAME:NAME + 10].split(b'\0')[0]
    head, rest = E[3].split(bytes([0xa0 | len(name)]) + name)
    size = len(name) + pad
    out = [head + b'\xda' + struct.pack('>H', size) + name + bytes(size - len(name)) + rest, *E[4:]]
    assert sum(map(len, out)) == n
    return out


@pytest.mark.parametrize('n', [3059, 3060, 3061, 3072])
def test_whatever_a_write_stores_under_the_key_a_load_takes(files, n):
    """The key is 12 bytes longer than the entries, and 3072 bytes of entries are the most a write takes: with them too the preset
    comes back with bank B, by a load and by HX Edit's read, and is not stored with a key that nothing reads."""
    rest = long_entries(n)
    stored, result = files.put(preset_file(section(4, E[:3] + rest), NAMES))
    assert result == 0 and stored == preset_file(section(1, E[:3]), NAMES + our_key(rest, 1))
    assert files.load(stored) == 0
    assert [fields(r) for r in files.shadow()] == [fields(r) for r in B] and files.mgr.data(1) == 1
    assert files.get(stored) == preset_file(section(4, E[:3] + rest), NAMES + our_key(rest, 1))


def test_a_write_with_longer_entries_is_refused(files):
    assert files.put(preset_file(section(0, E[:3] + long_entries(3073)))) == (b'', REFUSED) and files.events == ['abort']


@pytest.mark.parametrize('what, file', list(refused()), ids=[w for w, _ in refused()])
def test_a_write_the_feature_cannot_cut_is_refused(files, what, file):
    """Nothing of it reaches the storage, so no file there lists more than three."""
    stored, result = files.put(file)
    assert (stored, result) == (b'', REFUSED) and files.events == ['abort']


def test_a_write_longer_than_the_storage_takes_with_its_key_is_refused(files):
    file = preset_file(section(0, E))
    files.m.u32(STORE + 0x10, len(file) + 15)
    assert files.put(file) == (b'', REFUSED)
    files.m.u32(STORE + 0x10, len(file) + 16)
    assert files.put(file)[1] == 0


def test_a_write_that_fails_in_the_storage_gives_its_error(files):
    files.fail_write = 1
    stored, result = files.put(preset_file(section(0, E), NAMES + filler(0x200)))
    assert result == -0xd2 & 0xffffffff and files.events == ['abort'] and len(stored) == 0x200


def test_a_write_begun_anew_starts_its_file_anew(files):
    """A transfer the host gave up leaves its bytes in the buffer; the next file's first request does not add to them."""
    file = preset_file(section(4, E))
    files.m.write(DATA, file[:0x80])
    files.m.u32(STREAM + 0x20, len(file))
    assert files.call('sf_put', STREAM, DATA, 0x80) == 0 and files.stored == []
    stored, result = files.put(file)
    assert result == 0 and stored == preset_file(section(1, E[:3]), our_key(E[3:], 1))


@pytest.mark.parametrize('command', [LIB_PUT, LIB_PUT_NAMED])
def test_the_librarians_own_writes_store_their_bytes_as_they_come(files, command):
    """Request by request, as without the feature: a stock HX Edit sends three, and nothing is held back for it."""
    file = preset_file(section(0, E[:3]), NAMES + bank_key(B))
    stored, result = files.put(file, command, 0x190)
    assert (stored, result) == (file, 0)
    assert [len(s) for s in files.stored] == [0x190] * (len(file) // 0x190) + [len(file) % 0x190]


# ---- the load ----
@pytest.mark.parametrize('opens', [0, 1])
@pytest.mark.parametrize('names', [b'', NAMES])
def test_a_load_reads_the_features_key_into_bank_b(files, opens, names):
    """Entries 4..6 go through the parser as a section of their own, before the file's three: bank B in the shadow, bank A in the
    manager, and the preset opens in the bank the key names."""
    assert files.load(preset_file(section(1, E[:3]), names + our_key(E[3:], opens))) == 0
    assert files.parses == [b'\x0a\x81\x0a\x93' + b''.join(E[3:]), b'\x0a' + section(1, E[:3])] and files.nests == [1, 0]
    assert [fields(files.mgr.rec(i)) for i in range(3)] == [fields(r) for r in A]
    assert [fields(r) for r in files.shadow()] == [fields(r) for r in B]
    assert (files.mgr.data(1), files.mgr.data(OPEN)) == (1, opens) and files.var(S_STAGED, 4) == 0


def test_a_load_of_unused_entries_under_the_key_leaves_the_preset_without_bank_b(files):
    assert files.load(preset_file(section(1, E[:3]), our_key([entry(r) for r in UNUSED]))) == 0
    assert (files.mgr.data(1), files.mgr.data(OPEN)) == (0, 0)


def test_a_load_takes_more_snapshots_key_before_the_features(files):
    """The unit's own save writes bank B there: a file with both has the newer bank B in More Snapshots' key."""
    other = [entry(rec(0x77, b'Old %d' % i, renamed=1)) for i in range(3)]
    assert files.load(preset_file(section(0, E[:3]), our_key(other, 1) + bank_key(B))) == 0
    assert len(files.parses) == 1 and files.mgr.data(1) == 1
    assert [fields(r) for r in files.shadow()] == [fields(r) for r in B]


@pytest.mark.parametrize('key', [our_key(E[3:], magic=b'HX6F'), our_key(E[3:], version=2), our_key(E[3:5]), our_key(E + E[:1]),
                                 our_key(E[3:], count=0x94), our_key(E[3:])[:8]])
def test_a_load_passes_a_key_that_is_not_whole(files, key):
    """Another magic or version, or a list that is not three: never to the parser, which has room for three."""
    file = preset_file(section(0, E[:3]), key, 1)
    assert files.load(file) == 0 and len(files.parses) == 1 and files.mgr.data(1) == 0


def test_the_key_of_one_file_is_not_read_into_the_next(files):
    files.mgr.section = our_key(E[3:], 1)
    files.mgr.read_section()
    assert files.var(S_STAGED, 4)
    assert files.load(preset_file(section(0, E[:3]), NAMES)) == 0
    assert len(files.parses) == 1 and files.mgr.data(1) == 0


def test_a_list_of_fewer_than_three_leaves_the_key(files):
    assert files.load(preset_file(section(0, E[:2]), our_key(E[3:]))) == 0
    assert len(files.parses) == 1 and files.mgr.data(1) == 0


def test_entries_the_parser_refuses_leave_the_preset_without_bank_b(files):
    files.fail = 1
    assert files.load(preset_file(section(0, E[:3]), our_key(E[3:], 1))) == 0
    assert files.nests == [1, 0] and (files.mgr.data(1), files.mgr.data(OPEN)) == (0, 0)


def test_the_unit_never_writes_the_features_key(files):
    assert files.call('sf_key_write', STREAM) == 0 and files.mgr.written == []


# ---- there and back ----
@pytest.mark.parametrize('mark', [0, 1])
def test_a_file_read_and_written_back_loads_with_the_same_six(files, mark):
    """The unit's file with bank B, read by the copy, written back by it and loaded: both banks as they were. One saved in bank
    B comes back on bank A's snapshot of the same number, the one its blocks were written for."""
    assert files.get(preset_file(section(2, E[:3]), NAMES + bank_key(B, mark))) == preset_file(section(2, E), NAMES + bank_key(B, mark))
    stored, result = files.put(preset_file(section(2, E), NAMES))      # as HX Edit sends it: without the key it does not know
    assert result == 0
    assert files.get(stored) == preset_file(section(2, E), NAMES + our_key(E[3:]))
    assert files.load(stored) == 0
    assert [fields(files.mgr.rec(i)) for i in range(3)] == [fields(r) for r in A]
    assert [fields(r) for r in files.shadow()] == [fields(r) for r in B]
    assert (files.mgr.data(1), files.mgr.data(OPEN), files.mgr.cur()) == (1, 0, 2)


@pytest.mark.parametrize('cur', [3, 5])
def test_a_file_hx_edit_wrote_on_4_to_6_is_read_with_that_snapshot(files, cur):
    """HX Edit's own file with its current snapshot in bank B has bank B's values in its blocks: read again, it names 4..6."""
    stored, result = files.put(preset_file(section(cur, E), NAMES))
    assert result == 0 and files.get(stored) == preset_file(section(cur, E), NAMES + our_key(E[3:], 1))


@pytest.mark.parametrize('names', [b'', NAMES])
@pytest.mark.parametrize('stale', [bank_key(B, 1), our_key(E[:3], 1), our_key(E[:3]) + filler(40) + bank_key(B) + filler(7)])
@pytest.mark.parametrize('used', [True, False])
def test_a_write_of_six_drops_the_keys_with_a_bank_b_that_came_with_it(files, names, stale, used):
    """A file read with six still has the key its bank B came from, and HX Edit sends it back as it is for a copy or a new name:
    the list has those snapshots, so More Snapshots' key and ours go, other features' keys stay, and ours follows them anew."""
    b = E[3:] if used else [entry(r) for r in UNUSED]
    others = filler(40) + filler(7) if filler(40) in stale else b''
    stored, result = files.put(preset_file(section(1, E[:3] + b), names + stale))
    assert result == 0
    assert stored == preset_file(section(1, E[:3]), names + others + (our_key(b) if used else b''))


@pytest.mark.parametrize('tail', [bank_key(B, 1), our_key(E[3:], 1), NAMES + filler(9) + our_key(E[3:])])
def test_a_file_read_and_written_back_as_it_is_does_not_grow(files, tail):
    """HX Edit's copy of a preset: the bytes of the read, written to another place. Again and again, the file keeps its length."""
    file = preset_file(section(2, E[:3]), tail)
    six = files.get(file)
    stored, result = files.put(six)
    assert result == 0 and files.get(stored) == files.get(files.put(files.get(stored))[0])
    assert len(files.put(files.get(stored))[0]) == len(stored) and files.load(stored) == 0
    assert [fields(r) for r in files.shadow()] == [fields(r) for r in B]


@pytest.mark.parametrize('command, ours, stock', [('sf_get', 0x1f, 4), ('sf_put', 0x20, 5), ('sf_put_named', 0x26, 8)])
def test_stocks_handler_runs_with_its_own_number_in_the_stream(files, command, ours, stock):
    """Stock sends the word that a write is done as the librarian's note (1) for a command below 0x14 only, else as the
    editor's (0x14), and HX Edit's librarian waits for the first: seen on a unit, an import ended with a timeout."""
    files.m.u32(STREAM + 0x18, ours)
    file = preset_file(section(0, E[:3]))
    if command == 'sf_get':
        files.get(file)
    else:
        files.put(file, command)
    assert (files.m.u32(STREAM + 0x1c), files.m.u32(STREAM + 0x18)) == (stock, ours)


# ---- the build ----
@pytest.mark.firmware
def test_build_hooks_the_librarian_for_six(m4emu):
    read, on = built({'HX_MORE_SNAPSHOTS': '1', 'HX_EDIT_SNAPSHOTS': '1'})
    _, msym = m4emu.assemble(ms.MODULE, MODS, IDS, inc={'usb.inc': usb_commands.inc('more_snapshots')})
    snaps = module_of(read, msym)
    code, sym = m4emu.assemble(hs.MODULE, MODS, IDS, inc={'six.inc': hs.six_inc(lambda s: snaps + msym[s])})
    module = branch_target(hs.WRITER_CALL, read(hs.WRITER_CALL, 4)) - sym['six_write']
    hooks = ((hs.LENGTH_CALL, 'sf_length'), (hs.READ_CALL, 'sf_read'), *((site, 'sf_write') for site in hs.WRITE_CALLS),
             (hs.NAME_CALL, 'sf_name'))
    assert [branch_target(s, read(s, 4)) for s, _ in hooks] == [module + sym[h] for _, h in hooks]
    assert read(module + sym['sf_data'], 64) == bytes(64)


@pytest.mark.firmware
def test_a_build_without_the_feature_keeps_the_librarians_calls():
    read, on = built({'HX_MORE_SNAPSHOTS': '1'})
    assert 'hxedit_snapshots' not in on
    for site, target in ((hs.LENGTH_CALL, hs.FILE_LENGTH), (hs.READ_CALL, hs.FILE_READ), *((s, hs.FILE_WRITE) for s in hs.WRITE_CALLS),
                         (hs.NAME_CALL, hs.NAME_SET)):
        assert branch_target(site, read(site, 4)) == target
