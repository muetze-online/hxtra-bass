"""tools/features/hxedit_snapshots.py and src/m4/hxedit_snapshots.s: the module run in unicorn with More Snapshots' (the Manager of
tests/test_more_snapshots.py), a stand-in for the stock snapshot writer that writes through the stream it is given
(tests/data/hxedit_snapshots_writer.s) and one for the stock parser that fills the records as stock does, without a limit: the read of
six snapshots from either bank, the write back of six into both banks and what a longer or a broken list does, the dialect of the
editor's commands and notifies, and the firmware it builds."""
import struct

import msgpack
import pytest
import unicorn

import patch_menu as pm
import usb_commands
from features import hxedit_snapshots as hs, more_snapshots as ms
from firmware import branch_target, built, chain_at
from test_more_snapshots import (BUFFER, COLOUR, CONTROLLERS, CROSSING, CUR, DSP_LOCK, DSP_UNLOCK, ENGINE, HEADER, IDS, LOCK, MGR, MODS,
                                 NAME, OPEN, PRESET, REC, RECS, RENAMED, SAVING, SELECTED_EV, SERIALIZE, STREAM, SWITCHES, VALID,
                                 BEGIN_EV, Manager, bank_b_file, d_let_go, load_file_with_bank_b, module_of,
                                 record)                                                    # noqa: F401 (d_let_go)

SIX_AT = 0x28e78000                         # the module, past More Snapshots' and the preset file engine
STOCK_PARSE, SERIAL6, SETBUF = 0x28900000, 0x28910000, 0x28920000      # stand-ins: the parser past its chain, a serializer, 0x28df2038
EVENT_DATA = 0x28930000
FLAGS, MARKED, SIX = 0x72c, 14, 17
REQ, DIALECT, NEST, BUMPED = 0, 1, 2, 3     # in six_data
GET_STOCK, NO_PARAMS, SET_FIRST, SET_DEFERRED, USB_REGISTER = 0x28e1c55c, 0x28e19204, 0x28e19208, 0x28e1c188, 0x28e165f0
SNAP_UNNAME, STRNCPY, UI_CALLS = 0x28de38c8, 0x28daadb0, (0x28d9615c, 0x28d961dc, 0x28d9625c)
POST = 0x28d99820                           # (event, data): an editor event, as the Manager's _post
EVENT_NEW, EVENT_SEND, EVENTS, EVENT_DONE = 0x28d93884, 0x28d93918, 0x281caa28, 0x28d996bd  # POST past its check of the count
EVENT, FAILED_EV, HELD = EVENT_DATA + 0x1000, 0x44118, 10
TAIL = b'\x0c\x91\xa2hi'                    # what follows the snapshots in a set edit buffer: stock's key 12, none of ours


def enc(v):
    return bytes([v]) if v < 0x80 else bytes([0xcc, v])


def flag(v):
    return b'\xc3' if v else b'\xc2'


def rec(pattern, name, valid=1, renamed=0, colour=0):
    """A record: a pattern of its own, and the fields the stand-ins write and read."""
    r = bytearray([pattern]) * REC
    r[VALID], r[RENAMED], r[COLOUR] = valid, renamed, colour
    r[NAME:NAME + 11] = name.ljust(11, b'\0')
    return bytes(r)


def fields(r):
    return r[0], bool(r[VALID]), r[NAME:NAME + 10].split(b'\0')[0], bool(r[RENAMED]), r[COLOUR]


def entry(r):
    """A record as the writer stand-in writes it."""
    p, valid, name, renamed, colour = fields(r)
    return b'\x85\x00' + flag(valid) + b'\x03' + enc(p) + b'\x04' + bytes([0xa0 | len(name)]) + name + b'\x0e' + flag(renamed) \
        + b'\x0c' + enc(colour)


def section(cur, entries, switches=0, controllers=0, flags=(0,) * 20, count=None):
    """The snapshot section's value, as the writer stand-in writes it for three entries."""
    count = bytes([0x90 | len(entries)]) if count is None else count
    return b'\x86\x06' + enc(cur) + b'\x07' + enc(switches) + b'\x08' + enc(controllers) + b'\x09\x14\x0a' + count \
        + b''.join(entries) + b'\x0d\xdc\x00\x14' + b''.join(flag(f) for f in flags)


A = [rec(0x11, b'Intro', renamed=1), rec(0xa2, b'Verse', renamed=1, colour=0x85), rec(0x23, b'SNAPSHOT 3', valid=0)]
B = [rec(0xb4, b'Chorus', renamed=1, colour=3), rec(0x35, b'SNAPSHOT 5'), rec(0xc6, b'Solo 6', renamed=1, colour=0x90)]


class Six:
    """More Snapshots' Manager with the module beside it, hooked as the build hooks it."""

    def __init__(self, m4emu, **kw):
        self.mgr = mgr = Manager(m4emu, **kw)
        self.m = m = mgr.m
        code, self.sym = m4emu.assemble(hs.MODULE, MODS, IDS, inc={'six.inc': hs.six_inc(lambda s: mgr.at + mgr.sym[s])})
        m.load(SIX_AT, code)
        writer, wsym = m4emu.assemble('tests/data/hxedit_snapshots_writer.s', MODS, IDS)
        assert wsym['writer'] == 0
        m.load(hs.WRITER, writer)
        a = pm.Asm(GET_STOCK)               # get edit buffer: D, its call of the serializer (the module's, 0x28e1c5b2), D let go
        a.h(0xb510)                         # push {r4,lr}
        a.bl(PRESET)
        a.bl(DSP_LOCK)
        a.movw_movt(0, STREAM)
        a.movw_movt(1, HEADER)
        a.bl(self.at('six_serialize'))
        a.h(0x4604)                         # mov r4,r0
        a.bl(PRESET)
        a.bl(DSP_UNLOCK)
        a.h(0x4620, 0xbd10)                 # mov r0,r4; pop {r4,pc}
        m.load(GET_STOCK, a.bytes())
        a = pm.Asm(SERIAL6)                 # the serializer past its chain: its call of the writer (the module's, 0x28deaf36)
        a.h(0xb510, 0x4601)                 # push {r4,lr}; mov r1,r0
        a.movw_movt(0, MGR)
        a.h(0x2200)                         # movs r2,#0
        a.bl(self.at('six_write'))
        a.h(0x2005, 0xbd10)                 # movs r0,#5; pop {r4,pc}
        m.load(SERIAL6, a.bytes())
        m.load(SERIALIZE, pm.chain_cave(SERIALIZE, SERIAL6, [mgr.at + mgr.sym['snaps_saving']], [mgr.at + mgr.sym['snaps_saved']]))
        self.parses, self.nests, self.fail = [], [], None   # each parse's data and NEST then; the parse to fail, by its turn
        m.stub(STOCK_PARSE, self._parse)
        m.load(ms.PARSE, pm.chain_cave(ms.PARSE, STOCK_PARSE, [mgr.at + mgr.sym['snaps_loaded'], self.at('six_parse')], []))
        a = pm.Asm(SETBUF)                  # set edit buffer (0x28df2038) with r0 bytes at BUFFER: D, the engine's call of the parser
        a.h(0xb570, 0x4605)                 # push {r4,r5,r6,lr}; mov r5,r0
        a.bl(PRESET)
        a.bl(DSP_LOCK)
        a.bl(mgr.at + mgr.sym['snaps_buffer_start'])
        a.movw_movt(0, MGR)
        a.movw_movt(1, BUFFER)
        a.h(0x462a, 0x2300)                 # mov r2,r5; movs r3,#0
        a.bl(ENGINE + mgr.esym['pk_buffer'])
        a.h(0x4604)                         # mov r4,r0
        a.bl(mgr.at + mgr.sym['snaps_buffer_end'])
        a.bl(PRESET)
        a.bl(DSP_UNLOCK)
        a.h(0x4620, 0xbd70)                 # mov r0,r4; pop {r4,r5,r6,pc}
        m.load(SETBUF, a.bytes())
        self.log = []
        m.stub(hs.RENAME, self._rename)
        m.stub(SNAP_UNNAME, lambda m: (self.log.append(('unname', m.reg('r1'))), m.write(record(m.reg('r1')) + RENAMED, b'\0')))
        for fn in UI_CALLS:
            m.stub(fn)
        m.stub(POST, lambda m: mgr._post(m, m.reg('r0'), bool(m.reg('r1')), 'recall'))
        m.stub(STRNCPY, lambda m: m.write(m.reg('r0'), m.read(m.reg('r1'), 64).split(b'\0')[0][:m.reg('r2')].ljust(m.reg('r2'), b'\0')))
        m.stub(hs.COLOUR_SET, lambda m: (self.log.append(('colour', m.reg('r0'), m.reg('r1'), m.reg('r2'))),
                                         m.u8(m.reg('r0') + RECS + REC * m.reg('r1') + COLOUR, m.reg('r2'))))
        for i in range(3):
            m.write(record(i), A[i])

    def at(self, sym):
        return SIX_AT + self.sym[sym]

    def call(self, sym, *args):
        return self.m.call(self.at(sym), *args)

    def data(self, i, value=None):
        if value is None:
            return self.m.read(self.at('six_data') + i, 1)[0]
        self.m.u8(self.at('six_data') + i, value)

    def _rename(self, m):
        i, text = m.reg('r1'), m.read(m.reg('r2'), 16).split(b'\0')[0]
        self.log.append(('rename', m.reg('r0'), i, text))
        m.write(record(i) + RENAMED, b'\1')
        m.write(record(i) + NAME, text[:10].ljust(11, b'\0'))

    def _parse(self, m):
        """The stock parser (manager, data from the section's key byte, length, flag): the defaults, then what the map gives,
        entry k into record k whatever k is; -3 for a key it does not know (stock's own: test_hxedit_snapshots_stock.py)."""
        mgr, raw = m.reg('r0'), m.read(m.reg('r1'), m.reg('r2'))
        assert mgr == MGR
        self.parses.append(raw)
        self.nests.append(self.data(NEST))
        m.write(mgr + FLAGS, b'\1' * 20)
        m.write(mgr + CONTROLLERS, bytes(3))
        for k in range(3):
            m.write(mgr + RECS + REC * k, rec(0, b'SNAPSHOT %d' % (k + 1), valid=0))
        result = self._fill(m, mgr, raw)
        if self.fail == len(self.parses):
            result = -3
        m.reg('r0', result)

    def _fill(self, m, mgr, raw):
        unpacker = msgpack.Unpacker(raw=True, strict_map_key=False)
        unpacker.feed(raw[1:])
        try:
            top = unpacker.unpack()
        except Exception:
            return -1
        for key, value in top.items():
            if key in (6, 7, 8):
                m.u8(mgr + {6: CUR, 7: SWITCHES, 8: CONTROLLERS}[key], value)
            elif key == 10:
                assert len(value) <= 3, 'a list of more than three reached the parser: it writes past the records'
                for k, e in enumerate(value):
                    r = mgr + RECS + REC * k
                    for ek, ev in e.items():
                        if ek == 4:
                            m.write(r + NAME, ev[:10].ljust(11, b'\0'))
                        elif ek in (0, 3, 0xc, 0xe):
                            m.u8(r + {0: VALID, 3: 0, 0xc: COLOUR, 0xe: RENAMED}[ek], int(ev))
                        else:
                            return -3
            elif key == 13:
                m.write(mgr + FLAGS, bytes(int(f) for f in value))
            elif key != 9:
                return -3
        return 0

    def bank_b(self, live=False, cur=0):
        """The preset with bank B, read from its file; live: crossed there, on its snapshot cur."""
        load_file_with_bank_b(self.mgr, b''.join(B))
        for i in range(3):
            self.m.write(record(i), A[i])
        if live:
            self.mgr.go(cur)
            self.mgr.press(cur)
            assert self.mgr.bank_b_live() and self.mgr.cur() == cur
        self.mgr.selects.clear()
        return self

    def shadow(self):
        at = self.mgr.at + self.mgr.sym['snaps_shadow']
        return [self.m.read(at + REC * i, REC) for i in range(3)]

    def banks(self):
        """(bank A, bank B): each record's fields."""
        live, other = [self.mgr.rec(i) for i in range(3)], self.shadow()
        a, b = (other, live) if self.mgr.bank_b_live() else (live, other)
        return [fields(r) for r in a], [fields(r) for r in b]

    def read(self, six=True):
        """Get edit buffer through the patched HX Edit's command, or stock's -> the bytes written."""
        del self.mgr.written[:]
        assert self.m.call(self.at('six_get') if six else GET_STOCK, STREAM, HEADER) == 5, "the serializer's result"
        assert self.data(REQ) == 0 and self.mgr.data(SIX) == 0 and self.data(DIALECT) == int(six)
        return b''.join(self.mgr.written)

    def write(self, value, tail=TAIL):
        """Set edit buffer with this snapshot section -> the buffer after."""
        data = b'\x0a' + value + tail
        self.m.write(BUFFER, data + b'\xee' * 8)
        del self.parses[:], self.nests[:]
        self.result = self.m.call(SETBUF, len(data))
        return self.m.read(BUFFER, len(data))


@pytest.fixture
def six(m4emu):
    return Six(m4emu)


def test_the_ledger_gives_the_feature_its_two_commands():
    assert (hs.CMD_GET, hs.CMD_SET) == usb_commands.of('hxedit_snapshots')[:2] == (0x13, 0x1d)
    assert 'hxedit_snapshots' not in usb_commands.by_feature()


def test_both_commands_are_registered_at_boot(six):
    seen = []
    six.m.stub(USB_REGISTER, lambda m: seen.append((m.reg('r0'), struct.unpack('<3I', m.read(m.reg('r1'), 12)))))
    six.call('six_register')
    assert seen[:2] == [(hs.CMD_GET, (NO_PARAMS | 1, six.at('six_get') | 1, 0)), (hs.CMD_SET, (SET_FIRST | 1, 0, SET_DEFERRED | 1))]


# ---- the read ----
def test_a_stock_read_still_gives_three_and_flips_for_it(six):
    """0x16 with bank B live: bank A's three, as before, through the flip, and the dialect is stock's from then."""
    six.bank_b(live=True, cur=1)
    six.data(DIALECT, 1)
    out = six.read(six=False)
    assert out == section(1, [entry(r) for r in A], flags=six.m.read(MGR + FLAGS, 20))
    assert len(six.mgr.selects) == 2, 'the flip to bank A and back'
    assert six.mgr.bank_b_live() and six.mgr.cur() == 1


@pytest.mark.parametrize('cur', [0, 2])
def test_a_read_of_six_from_bank_a(six, cur):
    six.bank_b()
    six.mgr.go(cur)
    six.m.write(MGR + FLAGS, bytes([1, 0] * 10))
    live = [six.mgr.rec(i) for i in range(3)]       # snapshot 3 was never marked valid: the select filled it from the old one
    out = six.read()
    assert out == section(cur, [entry(r) for r in live + B], flags=(1, 0) * 10, count=b'\x96')
    assert six.mgr.selects == [] and not six.mgr.bank_b_live() and six.mgr.cur() == cur
    assert six.banks() == ([fields(r) for r in live], [fields(r) for r in B])


@pytest.mark.parametrize('cur', [0, 1, 2])
def test_a_read_of_six_from_bank_b_does_not_flip(six, cur):
    """The current snapshot is 3..5, the entries are in the order 1..6, and no select runs: nothing is heard."""
    six.bank_b(live=True, cur=cur)
    live, other = [six.mgr.rec(i) for i in range(3)], six.shadow()
    out = six.read()
    assert out == section(cur + 3, [entry(r) for r in other + live], flags=six.m.read(MGR + FLAGS, 20), count=b'\x96')
    assert [fields(r) for r in live] == [fields(r) for r in B] and six.shadow() == other
    assert [fields(r) for r in other[:2]] == [fields(r) for r in A[:2]]
    assert six.mgr.selects == [] and six.mgr.bank_b_live() and six.mgr.cur() == cur and six.mgr.data(SAVING) == 0


def test_a_read_of_six_with_values_above_0x7f_in_the_head(six):
    """The head grows with each of its three values, in the live manager and in what the shadow's stand-in manager reads there."""
    six.bank_b()
    six.m.u8(MGR + SWITCHES, 0x80)
    six.m.u8(MGR + CONTROLLERS, 0xff)
    staged = six.mgr.at + six.mgr.sym['snaps_shadow'] + 3 * REC         # where the shadow as a manager has its counts and CUR
    six.m.write(staged + CONTROLLERS - RECS - 3 * REC, bytes([0x90, 0x7f, 0xa0]))
    assert six.read() == section(0, [entry(r) for r in A + B], 0x80, 0xff, six.m.read(MGR + FLAGS, 20), count=b'\x96')


def test_a_removal_while_the_waiting_bank_is_matched_keeps_its_mark(six):
    """The blank bank B's match clears the marks, which are kept over it: one set by the task that had the manager's lock just before
    is among them."""
    six.mgr.data(MARKED, 5)
    six.m.stub(LOCK, lambda m: six.mgr.data(MARKED, six.mgr.data(MARKED) | 8))
    six.read()
    assert six.mgr.data(MARKED) == 13


def test_a_read_of_six_without_bank_b_lists_three_unused_snapshots(six):
    six.mgr.data(MARKED, 5)
    out = six.read()
    blank = [rec(0, b'SNAPSHOT %d' % n, valid=0) for n in (4, 5, 6)]
    assert out == section(0, [entry(r) for r in A + blank], flags=six.m.read(MGR + FLAGS, 20), count=b'\x96')
    assert six.mgr.inits == [b'SNAPSHOT 4', b'SNAPSHOT 5', b'SNAPSHOT 6']
    assert six.mgr.data(1) == 0 and six.mgr.data(0) == 0 and six.mgr.data(MARKED) == 5, 'still no bank B'


# ---- the write back ----
@pytest.mark.parametrize('live', [False, True], ids=['from bank A', 'from bank B'])
@pytest.mark.parametrize('cur', range(6))
def test_six_written_back_fill_both_banks(six, live, cur):
    """Entries 4..6 are parsed first, as a section of their own, into bank B; the parser then gets the list cut to three, the
    current snapshot in its bank, and what followed the list right behind it. The preset opens on the current snapshot's bank."""
    six.bank_b(live=live, cur=1)
    a = [rec(0x41, b'One', renamed=1), rec(0x92, b'Two', valid=0, colour=0x81), rec(0x43, b'Three', renamed=1)]
    b = [rec(0x54, b'Four', renamed=1), rec(0x85, b'SNAPSHOT 5', colour=2), rec(0x56, b'Six', renamed=1)]
    flags = (0, 1) * 10
    value = section(cur, [entry(r) for r in a + b], 2, 0x81, flags)
    after = six.write(value)
    three = section(cur % 3, [entry(r) for r in a], 2, 0x81, flags)
    assert six.parses[0][:4] == b'\x0a\x81\x0a\x93' and six.parses[0][4:] == b''.join(entry(r) for r in b)
    assert six.parses[1][:1 + len(three)] == b'\x0a' + three and len(six.parses) == 2
    assert after[:1 + len(three)] == b'\x0a' + three and after[1 + len(value):] == TAIL, 'what follows the section stays put'
    assert six.result == 0 and six.nests == [1, 0] and six.data(NEST) == 0
    assert six.banks() == ([fields(r) for r in a], [fields(r) for r in b])
    assert (six.mgr.bank_b_live(), six.mgr.cur()) == (cur > 2, cur % 3) and six.mgr.data(1) == 1 and six.mgr.data(OPEN) == 0
    assert six.m.read(MGR + FLAGS, 20) == bytes(flags) and six.m.read(MGR + CONTROLLERS, 2) == bytes([0x81, 2])


def test_what_a_read_of_six_gave_written_back_changes_nothing(six):
    six.bank_b(live=True, cur=2)
    before = six.banks()
    six.write(six.read())
    assert six.banks() == before and before[1] == [fields(r) for r in B] and before[0][:2] == [fields(r) for r in A[:2]]
    assert six.mgr.bank_b_live() and six.mgr.cur() == 2


def test_a_preset_without_bank_b_stays_without_one(six):
    """Its read lists 4..6 unused; written back so, bank A is as it was and the preset has no bank B."""
    six.write(six.read())
    assert six.mgr.data(1) == 0 and six.mgr.data(0) == 0 and not six.mgr.bank_b_live()
    assert [fields(six.mgr.rec(i)) for i in range(3)] == [fields(r) for r in A]


@pytest.mark.parametrize('field', ['valid', 'renamed', 'colour'])
def test_a_used_snapshot_of_4_to_6_written_back_gives_the_preset_a_bank_b(six, field):
    blank = [rec(0, b'SNAPSHOT %d' % n, valid=0) for n in (4, 5, 6)]
    blank[1] = rec(0, b'SNAPSHOT 5', **{'valid': 0, field: 1})
    six.write(section(1, [entry(r) for r in A + blank]))
    assert six.mgr.data(1) == 1 and not six.mgr.bank_b_live() and six.mgr.cur() == 1
    assert six.banks()[1] == [fields(r) for r in blank]


@pytest.mark.parametrize('n', [4, 5, 7, 9, 15])
def test_a_list_of_another_length_fills_what_it_has(six, n):
    """Four or five: the rest of bank B is unused; more than six: the ones past six are dropped."""
    six.bank_b()
    more = [rec(0x60 + i, b'N%d' % i, renamed=1) for i in range(4, n + 1)]
    value = section(1, [entry(r) for r in A + more], flags=(1,) * 20)
    after = six.write(value)
    three = section(1, [entry(r) for r in A], flags=(1,) * 20)
    assert after[:1 + len(three)] == b'\x0a' + three and after[1 + len(value):] == TAIL
    assert six.parses[0][:4] == bytes([0x0a, 0x81, 0x0a, 0x90 | min(n - 3, 3)])
    blank = [rec(0, b'SNAPSHOT %d' % k, valid=0) for k in (4, 5, 6)]
    assert six.banks()[1] == [fields(r) for r in (more + blank[len(more):])[:3]]
    assert not six.mgr.bank_b_live() and six.mgr.cur() == 1 and six.mgr.data(1) == 1


def test_an_unused_one_of_4_to_6_gets_bank_a_s_sound_when_the_preset_opens_there(six):
    """As a first press of 4..6 does it: the cross gives a snapshot never used the sound of the one above it."""
    six.bank_b()
    value = section(4, [entry(r) for r in A + [rec(0x64, b'N4', renamed=1)]])
    six.write(value)
    assert six.mgr.bank_b_live() and six.mgr.cur() == 1
    assert six.banks()[1][0] == fields(rec(0x64, b'N4', renamed=1))
    assert six.banks()[1][1] == (A[1][0], True, b'SNAPSHOT 5', False, 0)


def test_a_list_with_a_16_bit_count_is_cut_the_same(six):
    six.bank_b()
    value = section(5, [entry(r) for r in A + B], count=b'\xdc\x00\x06')
    after = six.write(value)
    three = section(2, [entry(r) for r in A], count=b'\xdc\x00\x03')
    assert after[:1 + len(three)] == b'\x0a' + three and six.banks()[1] == [fields(r) for r in B]


@pytest.mark.parametrize('value', [section(0, [entry(r) for r in A]), section(2, [entry(r) for r in A[:2]]), section(1, [])])
def test_a_list_of_three_or_fewer_is_left_alone(six, value):
    """The stock editor's write back: byte for byte as it came, one parse, bank B kept (More Snapshots' own)."""
    six.bank_b()
    assert six.write(value) == b'\x0a' + value + TAIL
    assert len(six.parses) == 1 and six.banks()[1] == [fields(r) for r in B]


def test_entries_4_to_6_the_parser_refuses_leave_bank_b_and_are_cut(six):
    """The parse of 4..6 fails: bank B stays the preset's, and the parser still gets a list of three."""
    six.bank_b()
    six.fail = 1
    value = section(4, [entry(r) for r in A + [rec(0x77, b'x')] * 3])
    after = six.write(value)
    three = section(4, [entry(r) for r in A])
    assert after[:1 + len(three)] == b'\x0a' + three and len(six.parses) == 2
    assert six.banks()[1] == [fields(r) for r in B] and six.mgr.data(1) == 1 and not six.mgr.bank_b_live()


@pytest.mark.parametrize('count, cut', [(b'\x96', b'\x93'), (b'\xdc\x00\x09', b'\xdc\x00\x03'), (b'\xdc\x01\x04', b'\xdc\x00\x03'),
                                        (b'\x9f', b'\x93'), (b'\xdc\x00\x10', b'\xdc\x00\x03'), (b'\xdc\x00\xff', b'\xdc\x00\x03')])
def test_a_broken_list_longer_than_three_never_reaches_the_parser_as_it_is(six, count, cut):
    """A list that claims more entries than the data holds, or a count above 255 whose low byte the parser would take: the count
    becomes three, so the parser reads three entries at most and stops at what follows (the stand-in refuses a longer list)."""
    six.bank_b()
    value = section(0, [entry(r) for r in A], count=count)
    after = six.write(value)
    at = 1 + value.index(count)
    assert after[at:at + len(cut)] == cut and after[:at] == (b'\x0a' + value)[:at]
    assert len(six.parses) == 1 and six.banks()[1] == [fields(r) for r in B]


def test_a_broken_list_of_three_is_left_to_the_parser(six):
    value = section(0, [entry(r) for r in A])[:-30]
    assert six.write(value, tail=b'') == b'\x0a' + value


# ---- the dialect ----
def test_recall_takes_0_to_5_in_the_dialect(six):
    six.bank_b()
    six.read()
    assert six.call('six_recall', MGR, 4) == 1 and six.mgr.at_snapshot() == 5
    assert six.call('six_recall', MGR, 5) == 1 and six.mgr.at_snapshot() == 6
    assert six.call('six_recall', MGR, 0) == 1 and six.mgr.at_snapshot() == 1
    six.mgr.selects.clear()
    assert six.call('six_recall', MGR, 6) == (-0x2e) & 0xffffffff and six.mgr.selects[0][0] == 6, 'past the six: stock select'


def test_recall_posts_nothing_of_its_own(six):
    """What select posts is select's, also under the module's D (six_post)."""
    six.bank_b(live=True, cur=0)
    six.read(six=False)
    six.mgr.posts.clear()
    six.call('six_recall', MGR, 2)
    six.read()
    six.call('six_recall', MGR, 4)
    six.call('six_recall', MGR, 6)
    assert [p for p in six.mgr.posts if p[3] == 'recall'] == []


def queue(six, free=True):
    """Stand-ins for the editor's event queue: 0x28d93884 hands out an event (or none), 0x28d93918 queues it -> what they saw."""
    log = []

    def new(m):
        sp = m.reg('sp')
        log.append(('new', m.reg('r0'), m.reg('r1'), m.reg('r2'), m.reg('r3'), m.u32(sp), m.u32(sp + 4)))
        m.reg('r0', EVENT if free else 0)

    def send(m):
        log.append(('send', m.reg('r0'), m.reg('r1'), m.u32(EVENT + 0x30)))
        m.reg('r0', 7)
    six.m.write(EVENT, bytes(0x48))
    six.m.stub(EVENT_NEW, new)
    six.m.stub(EVENT_SEND, send)
    return log


@pytest.mark.parametrize('event', [BEGIN_EV, FAILED_EV])
def test_a_select_under_the_module_s_d_still_posts_that_the_snapshot_will_change(six, event):
    """Select's first post (0x44113, HX Edit's notify 42) is dropped with its others while stock's count is up, as it is around a
    select under the module's D (a footswitch's, MIDI CC 69's, the editor's recall of 0..5). HX Edit, patched or not, then takes
    the select's changes for changes of the preset, reads the preset anew and forgets its copied snapshot: Paste Snapshot was
    greyed after every such change of snapshot (seen on a unit). The posts without data go out all the same, as an event of the
    editor's queue made the way 0x28d99820 makes it; so does the one of select's error exit."""
    log = queue(six)
    six.mgr.count(1)
    six.mgr.data(HELD, 1)
    six.mgr.posts.clear()
    assert six.call('six_post', event, 0) == 7, "the queue's result"
    assert log == [('new', EVENTS, 0, 0, 0, EVENT_DONE, event), ('send', EVENTS, EVENT, event)]
    assert six.mgr.posts == [] and six.mgr.dropped == [], 'not through 0x28d99820 as well'
    six.mgr.data(HELD, 0)


def test_no_free_event_is_the_poster_s_own_error(six):
    log = queue(six, free=False)
    six.mgr.count(1)
    six.mgr.data(HELD, 1)
    assert six.call('six_post', BEGIN_EV, 0) == (-0x13) & 0xffffffff and [e[0] for e in log] == ['new']
    six.mgr.data(HELD, 0)


@pytest.mark.parametrize('count, held, saving', [(2, 1, 0), (1, 0, 0), (1, 1, 1), (3, 2, 1)],
                         ids=['the count was up before', "not the module's D", "a serializer's flip", 'all of them'])
def test_what_stock_holds_back_stays_held_back(six, count, held, saving):
    """A load has the count up before the module's select puts it up once more; a count up without the module's D is stock's
    own; and the editor is not told of a serializer's flips to bank A and back."""
    log = queue(six)
    six.mgr.count(count)
    six.mgr.data(HELD, held)
    six.mgr.data(SAVING, saving)
    six.mgr.posts.clear()
    assert six.call('six_post', BEGIN_EV, 0) == 0
    assert log == [] and six.mgr.posts == []
    six.mgr.data(HELD, 0)
    six.mgr.data(SAVING, 0)


def test_with_the_count_down_the_post_is_stock_s(six):
    log = queue(six)
    six.mgr.posts.clear()
    six.call('six_post', BEGIN_EV, 0)
    assert log == [] and [p[0] for p in six.mgr.posts] == [BEGIN_EV]


def test_recall_is_stock_without_the_dialect(six):
    """A stock HX Edit's 0..2 are the live bank's, as before."""
    six.bank_b(live=True, cur=0)
    six.read(six=False)
    six.call('six_recall', MGR, 2)
    assert six.mgr.at_snapshot() == 6


def test_recall_of_4_to_6_makes_bank_b_as_cc_69_does(six):
    six.read()
    six.call('six_recall', MGR, 3)
    assert six.mgr.at_snapshot() == 4 and six.mgr.data(1) == 1


@pytest.mark.parametrize('live', [False, True], ids=['bank A live', 'bank B live'])
@pytest.mark.parametrize('n', range(6))
def test_rename_takes_0_to_5_in_the_dialect(six, live, n):
    six.bank_b(live=live)
    six.read()
    six.m.write(EVENT_DATA, b'New name\0')
    six.call('six_rename', MGR, n, EVENT_DATA)
    a, b = six.banks()
    assert (a + b)[n][2:4] == (b'New name', True)
    assert [f for k, f in enumerate(a + b) if k != n] == [fields(r) for k, r in enumerate(A + B) if k != n]
    assert bool(six.log) == ((n > 2) == live), 'the live bank through the stock rename'


def test_rename_of_4_to_6_gives_a_preset_without_bank_b_one(six):
    six.read()
    six.mgr.inits.clear()
    six.m.write(EVENT_DATA, b'Outro\0')
    six.call('six_rename', MGR, 5, EVENT_DATA)
    assert six.mgr.data(1) == 1 and six.mgr.inits == [b'SNAPSHOT 4', b'SNAPSHOT 5', b'SNAPSHOT 6']
    assert [f[1:4] for f in six.banks()[1]] == [(False, b'SNAPSHOT 4', False), (False, b'SNAPSHOT 5', False), (False, b'Outro', True)]


def test_rename_and_colour_are_stock_without_the_dialect(six):
    six.bank_b(live=True)
    six.m.write(EVENT_DATA, b'Name\0')
    six.call('six_rename', MGR, 1, EVENT_DATA)
    six.call('six_colour', MGR, 2, 7)
    six.call('six_rename', MGR, 9, EVENT_DATA)
    assert six.log == [('rename', MGR, 1, b'Name'), ('colour', MGR, 2, 7), ('rename', MGR, 9, b'Name')]


@pytest.mark.parametrize('live', [False, True], ids=['bank A live', 'bank B live'])
@pytest.mark.parametrize('n', range(6))
def test_colour_takes_0_to_5_in_the_dialect(six, live, n):
    six.bank_b(live=live)
    six.read()
    six.call('six_colour', MGR, n, 6)
    a, b = six.banks()
    assert (a + b)[n][4] == 6
    assert [f for k, f in enumerate(a + b) if k != n] == [fields(r) for k, r in enumerate(A + B) if k != n]
    assert six.log == ([('colour', MGR, n % 3, 6)] if (n > 2) == live else []), 'the live bank through the stock setter, which posts'


def test_colour_of_4_to_6_gives_a_preset_without_bank_b_one(six):
    six.read()
    six.call('six_colour', MGR, 3, 4)
    assert six.mgr.data(1) == 1 and six.banks()[1][0][4] == 4 and six.log == []


@pytest.mark.parametrize('bank, crossing, saving, dialect, add', [
    (0, 0, 0, 1, 0), (1, 0, 0, 1, 3), (0, 1, 0, 1, 3), (1, 1, 0, 1, 0), (0, 0, 1, 1, 3), (1, 1, 1, 1, 3), (1, 0, 0, 0, 0)])
def test_the_notify_names_the_current_snapshot_0_to_5_in_the_dialect(six, bank, crossing, saving, dialect, add):
    """Bank B is live too during a cross's select from bank A, before byte 0 flips, and through a save's flip to bank A."""
    six.data(DIALECT, dialect)
    for i, v in ((0, bank), (CROSSING, crossing), (SAVING, saving)):
        six.mgr.data(i, v)
    six.m.u8(MGR + CUR, 2)
    assert six.call('six_notify_cur', MGR) == 2 + add
    for i in (0, CROSSING, SAVING):
        six.mgr.data(i, 0)


@pytest.mark.parametrize('live', [0, 1])
@pytest.mark.parametrize('bank, dialect, index, sent', [(1, 1, 0, 3), (1, 1, 2, 5), (0, 1, 1, 1), (1, 0, 1, 1), (1, 1, 3, 3)])
def test_a_notify_with_a_snapshot_in_its_data_names_it_0_to_5_for_its_writer(six, live, bank, dialect, index, sent):
    """By the bank in the event, whichever is live when the notify goes out."""
    six.data(DIALECT, dialect)
    six.mgr.data(0, live)
    six.m.write(EVENT_DATA, bytes([index, bank, 0x55]))
    six.call('six_notify_index', STREAM, 0x44114, EVENT_DATA)
    assert six.m.read(EVENT_DATA, 3) == bytes([sent, bank, 0x55])
    six.call('six_notify_indexed', STREAM, 0x44114, EVENT_DATA)
    assert six.m.read(EVENT_DATA, 3) == bytes([index, bank, 0x55]) and six.data(BUMPED) == 0
    six.call('six_notify_index', STREAM, 0x44114, 0)
    six.call('six_notify_indexed', STREAM, 0x44114, 0)
    six.mgr.data(0, 0)


@pytest.mark.parametrize('live, crossing, bank', [(0, 0, 0), (1, 0, 1), (0, 1, 1), (1, 1, 0)])
def test_an_event_of_a_name_or_colour_carries_the_bank_the_manager_has(six, live, crossing, bank):
    six.mgr.data(0, live)
    six.mgr.data(CROSSING, crossing)
    told = []
    six.m.stub(POST, lambda m: told.append((m.reg('r0'), m.read(m.reg('r1'), 0x40), m.reg('sp') % 8)))
    six.m.write(EVENT_DATA, b'\2' + b'\xee' * 0x3f)
    six.call('six_told', 0x44119, EVENT_DATA)
    assert told == [(0x44119, bytes([2, bank]) + bytes(0x3e), 0)], "nothing of the caller's stack goes along"
    six.mgr.data(0, 0)
    six.mgr.data(CROSSING, 0)


@pytest.mark.parametrize('crossing', [0, 1])
@pytest.mark.parametrize('live', [0, 1])
@pytest.mark.parametrize('n', range(6))
def test_a_notify_reads_the_name_and_colour_of_the_bank_it_names(six, live, crossing, n):
    """The records of the index the writer wrote, 0..5, whichever bank is live by then."""
    six.data(DIALECT, 1)
    six.mgr.data(0, live)
    six.mgr.data(CROSSING, crossing)
    here = live ^ crossing
    shadow = six.mgr.at + six.mgr.sym['snaps_shadow']
    for k in range(3):
        six.m.u8(record(k) + COLOUR, 1 + k)
        six.m.u8(shadow + REC * k + COLOUR, 4 + k)
    at = (record(0) if n // 3 == here else shadow) + REC * (n % 3)
    assert six.call('six_notify_name', MGR, n) == at + NAME
    assert six.call('six_notify_colour', MGR, n) == n % 3 + (1 if n // 3 == here else 4)
    six.data(DIALECT, 0)
    if n < 3:
        assert six.call('six_notify_name', MGR, n) == record(n) + NAME, "a stock HX Edit's three are the manager's"
    six.mgr.data(0, 0)
    six.mgr.data(CROSSING, 0)


def test_the_module_names_more_snapshots_data_as_it_lays_them_out():
    """snaps_data's bytes are named in both modules; one that moved there would be read here where it was."""
    def equs(path):
        return {w[1].rstrip(','): int(w[2], 0) for w in (line.split() for line in open(path)) if len(w) > 2 and w[0] == '.equ'
                and w[2][:1].isdigit()}
    theirs, ours = equs(ms.MODULE), equs(hs.MODULE)
    names = ('SAVING', 'RELAYOUT', 'LEDS', 'OPEN', 'MARKED', 'CROSSING', 'SIX', 'HELD')
    assert {n: ours[n] for n in names} == {n: theirs[n] for n in names}


# ---- the build ----
def test_the_feature_needs_more_snapshots():
    with pytest.raises(SystemExit, match='needs HX_MORE_SNAPSHOTS'):
        hs.apply(type('P', (), {'modules': {}, 'layout': pm.STOMP_MENU})())


@pytest.mark.firmware
def test_build_hooks_the_editor_for_six(m4emu):
    read, on = built({'HX_MORE_SNAPSHOTS': '1', 'HX_EDIT_SNAPSHOTS': '1'})
    assert {'more_snapshots', 'hxedit_snapshots'} <= set(on)
    _, msym = m4emu.assemble(ms.MODULE, MODS, IDS, inc={'usb.inc': usb_commands.inc('more_snapshots')})
    snaps = module_of(read, msym)
    code, sym = m4emu.assemble(hs.MODULE, MODS, IDS, inc={'six.inc': hs.six_inc(lambda s: snaps + msym[s])})
    module = branch_target(hs.WRITER_CALL, read(hs.WRITER_CALL, 4)) - sym['six_write']
    assert read(module, len(code)) == code
    hooks = ((hs.SERIALIZE_CALL, 'six_serialize'), (hs.RECALL_CALL, 'six_recall'), (hs.RENAME_CALL, 'six_rename'),
             (hs.COLOUR_CALL, 'six_colour'), (hs.NOTIFY_CUR_CALL, 'six_notify_cur')) + tuple((s, 'six_post') for s in hs.POST_CALLS)
    assert [branch_target(s, read(s, 4)) for s, _ in hooks] == [module + sym[h] for _, h in hooks]
    assert chain_at(read, ms.PARSE, 'entry', ms.PARSE_STOCK) == ([snaps + msym['snaps_loaded'], module + sym['six_parse']], [])
    assert chain_at(read, ms.REGISTER_ALL_CALL, 'bl', ms.REGISTER_ALL)[1][-2:] == [snaps + msym['snaps_usb_register'],
                                                                                 module + sym['six_register']]
    calls = tuple((s, 'six_told') for s in hs.TOLD_CALLS) + tuple((s, h) for s, _, h in hs.NOTIFY_READS)
    assert [branch_target(s, read(s, 4)) for s, _ in calls] == [module + sym[h] for _, h in calls]
    for literal, writer in hs.NOTIFY_INDEXED:
        assert chain_at(read, literal, 'ptr', writer) == ([module + sym['six_notify_index']], [module + sym['six_notify_indexed']])


@pytest.mark.firmware
def test_a_build_without_the_feature_keeps_the_stock_calls():
    read, on = built({'HX_MORE_SNAPSHOTS': '1'})
    assert 'hxedit_snapshots' not in on
    for site, target in ((hs.SERIALIZE_CALL, hs.SERIALIZE), (hs.WRITER_CALL, hs.WRITER), (hs.RECALL_CALL, ms.SELECT), (hs.RENAME_CALL, hs.RENAME),
                         (hs.COLOUR_CALL, hs.COLOUR_SET), (hs.NOTIFY_CUR_CALL, ms.CUR_GET)) + tuple((s, hs.POST) for s in hs.POST_CALLS + hs.TOLD_CALLS) \
            + tuple((s, fn) for s, fn, _ in hs.NOTIFY_READS):
        assert branch_target(site, read(site, 4)) == target
