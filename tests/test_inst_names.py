"""src/m4/inst_names.s: the names of Instrument Level's instruments, run in unicorn with a fake editor and settings store: a press on
Active Instr. opens the stock editor with the picked name, Save and Cancel, the empty name, and the records the Globals file keeps them in."""
import struct

import pytest

import features
import patch_menu as pm
import setting_ids
import usb_commands
from features import inst_level as il

MODS = features.load()
IDS = setting_ids.by_name()
INST, LEVEL, NONE = IDS['inst_level.instrument'], IDS['inst_level.level'], 0x17e       # NONE: an empty slot
MOD, NAMES, CHAR_SET = 0x28e60000, 0x28710000, 0x28711000
KEY_STOCK, CURSOR_STOCK, CLICK_STOCK = 0x28701000, 0x28701100, 0x28701200
VIEW, EDITOR, PANEL, EVENT = 0x28714000, 0x28715000, 0x28716000, 0x28717000
FIRST = pm.VIRTUAL_ADDRESSES['RECORDS'] + 40 * setting_ids.INST_NAMES.start + 8
STREAM, REQUEST, BYTES = 0x28718000, 0x28719000, 0x2871a001
FIRST_ID = setting_ids.INST_NAMES.start
SAVE, CANCEL, PRESS = 2, 0, 1
STOCK_FLOAT = struct.pack('<If', 3, 1.0)


class Unit:
    def __init__(self, m4emu):
        code, self.sym = m4emu.assemble(il.NAMES_MODULE, MODS, IDS, inc={
            'usb.inc': usb_commands.inc('inst_level'), 'inst_names.inc': il.names_inc(NAMES, CHAR_SET, CLICK_STOCK, KEY_STOCK, CURSOR_STOCK)})
        self.m = m4emu.M4(code, MOD)
        self.slots, self.picked, self.shown, self.texts, self.stock = [INST, LEVEL, NONE], 0, [], {}, []
        self.m.write(CHAR_SET, il.CHAR_SET)
        self.m.write(NAMES, b''.join(pm.padded(v) for v in il.SETTINGS[0].values))
        self.m.stub(il.SLOT_ID, lambda m: m.reg('r0', self.slots[m.reg('r1')]))
        self.m.stub(il.EDITOR, lambda m: m.reg('r0', EDITOR))
        self.m.stub(il.SET_TEXT, self.text)
        self.m.stub(il.SHOW_VIEW, lambda m: self.shown.append(('view', m.reg('r0'))))
        self.m.stub(il.SHOW_PANEL, lambda m: self.shown.append(('panel', m.reg('r0'))))
        self.m.stub(pm.GET_VALUE, self.get)
        self.m.stub(KEY_STOCK, lambda m: self.stock.append(('key', m.reg('r0'), m.reg('r1'))))
        self.m.stub(CURSOR_STOCK, lambda m: self.stock.append(('cursor', m.reg('r1'))))
        self.m.stub(CLICK_STOCK, lambda m: self.stock.append(('click', m.reg('r0'), m.reg('r1'))))
        self.sent = []
        self.m.stub(il.SEND, self.send)
        self.m.write(PANEL, struct.pack('<I', EDITOR))
        self.stock_records()

    def stock_records(self):
        for i in range(len(setting_ids.INST_NAMES)):
            self.m.write(FIRST + 40 * i, STOCK_FLOAT)

    def records(self):
        return [self.m.read(FIRST + 40 * i, 8) for i in range(len(setting_ids.INST_NAMES))]

    def get(self, m):
        assert m.reg('r0') == INST
        m.write(m.reg('r1'), struct.pack('<II', 2, self.picked))
        m.reg('r0', 0)

    def text(self, m):
        self.texts[m.reg('r0') - EDITOR] = m.read(m.reg('r1'), m.reg('r2')).decode()

    def call(self, name, *args):
        self.m.call(MOD + self.sym[name], *args)

    def name(self, n):
        return self.m.read(NAMES + 20 * n, 20).split(b'\0')[0].decode()

    def names(self):
        return [self.name(n) for n in range(7)]

    def key(self, button, kind=PRESS, page=0):
        self.m.write(EVENT, bytes((0, button, 0, 0)) + struct.pack('<I', kind))
        self.m.write(PANEL + 10, bytes((page,)))
        self.call('in_key', EVENT, PANEL)

    def rename(self, n, name):
        self.picked = n
        self.call('in_click', VIEW, 0)
        self.m.write(EDITOR + 0x624, name.encode().ljust(16, b'\0'))
        self.key(SAVE)

    def send(self, m):
        n, = m.stack_args(1)
        self.sent.append((m.reg('r0'), m.reg('r1'), m.reg('r2'), m.read(m.reg('r3'), n)))
        m.reg('r0', 0)

    def usb(self, params, seq=7):
        """The command with PARAMS, MessagePack at an odd address behind the request's head: its result and the names it replies."""
        self.sent.clear()
        blob = b'\x83\x66\x07\x64\x4f\x65' + params
        self.m.write(BYTES, blob + b'\x55' * 16)
        self.m.write(REQUEST, struct.pack('<IIIH', BYTES, len(blob), 6, seq))
        r = self.m.call(MOD + self.sym['nu_cmd'], STREAM, REQUEST)
        if r:
            assert not self.sent
            return r - (1 << 32)
        (stream, got, status, data), = self.sent
        assert (stream, got, status, data[:3]) == (STREAM, seq, 0, b'\xda\x00\x38') and len(data) == 59
        return [data[i:i + 8].rstrip(b'\0').decode() for i in range(3, 59, 8)]

    def unsaved(self, value=None):
        at = pm.VIRTUAL_ADDRESSES['DIRTY']
        return self.m.write(at, bytes((value,))) if value is not None else self.m.read(at, 1)[0]


DEFAULTS = [f'Inst {n + 1}' for n in range(7)]


@pytest.fixture
def unit(m4emu):
    return Unit(m4emu)


def test_a_press_on_active_instr_opens_the_editor_with_the_picked_name(unit):
    unit.picked = 3
    unit.call('in_click', VIEW, 0)
    assert unit.shown == [('view', 4), ('panel', 6)]
    assert unit.m.read(EDITOR + 0x24, 1)[0] == 4 and unit.m.read(EDITOR + 0x28, 4) == struct.pack('<I', 3)
    assert unit.m.read(EDITOR + 0x624, 16) == b'Inst 4  ' + bytes(8) == unit.m.read(EDITOR + 0x38, 16)
    assert unit.texts[0x4c] == 'Rename Instrument'
    assert ''.join(unit.texts[0xa4 + 0x30 * i] for i in range(16)) == 'Inst 4  '
    assert not unit.stock, 'the stock press would go back to Inst 1'


@pytest.mark.parametrize('slot', (1, 2))
def test_the_other_slots_keep_the_stock_press(unit, slot):
    unit.call('in_click', VIEW, slot)
    assert not unit.shown and not unit.texts and unit.stock == [('click', VIEW, slot)]


def test_save_takes_the_name_and_goes_back(unit):
    unit.rename(2, 'P-Bass  ')
    assert unit.names() == DEFAULTS[:2] + ['P-Bass'] + DEFAULTS[3:]
    assert unit.shown[2:] == [('view', 3), ('panel', 9)] and unit.unsaved() == 1 and not unit.stock


def test_a_full_name_and_what_is_past_it(unit):
    unit.rename(6, 'Jazz V #too long')
    assert unit.name(6) == 'Jazz V #' and unit.names()[:6] == DEFAULTS[:6]


def test_an_empty_name_is_the_default_again(unit):
    unit.rename(6, 'Fretless')
    unit.rename(6, '        ')
    assert unit.names() == DEFAULTS


def test_cancel_keeps_the_name(unit):
    unit.call('in_click', VIEW, 0)
    unit.m.write(EDITOR + 0x624, b'X')
    unit.key(CANCEL)
    assert unit.names() == DEFAULTS and unit.shown[2:] == [('view', 3), ('panel', 9)] and unit.unsaved() == 0


@pytest.mark.parametrize('mode, button, kind, page', ((3, SAVE, 1, 0), (3, CANCEL, 1, 0), (4, SAVE, 2, 0), (4, 1, 1, 0), (4, SAVE, 1, 1),
                                                      (4, CANCEL, 1, 1)))
def test_the_rest_of_the_editor_is_the_stock_one(unit, mode, button, kind, page):
    unit.m.write(EDITOR + 0x24, bytes((mode,)))
    unit.key(button, kind, page)
    assert unit.stock == [('key', EVENT, PANEL)] and not unit.shown and unit.names() == DEFAULTS


@pytest.mark.parametrize('mode, place, want', ((4, 7, 7), (4, 8, 7), (4, 15, 7), (4, 0, 0), (1, 15, 15), (3, 9, 9)))
def test_the_cursor_stays_in_the_name(unit, mode, place, want):
    unit.m.write(EDITOR + 0x24, bytes((mode,)))
    unit.call('in_cursor', EDITOR, place)
    assert unit.stock == [('cursor', want)]


NEW = ['P-Bass', 'Jazz V', 'Fretless', 'a', "z/,'\"9", 'Inst 6', 'B C  D']


def test_the_names_survive_a_power_cycle(unit, m4emu):
    for n, name in enumerate(NEW):
        unit.rename(n, name)
    unit.call('in_save')
    assert unit.names() == NEW
    assert all(struct.unpack('<I', r[:4]) == (2,) for r in unit.records())
    again = Unit(m4emu)
    for i, r in enumerate(unit.records()):
        again.m.write(FIRST + 40 * i, r)
    again.call('in_loaded')
    assert again.names() == NEW


def test_a_unit_without_names_keeps_the_stock_records(unit):
    unit.call('in_loaded')
    unit.call('in_save')
    assert unit.names() == DEFAULTS and unit.records() == [STOCK_FLOAT] * 12


@pytest.mark.parametrize('record', range(12))
@pytest.mark.parametrize('damage', (lambda k, v: (3, v), lambda k, v: (k, v ^ 1), lambda k, v: (k, 0xffffffff), lambda k, v: (k, v + 81)))
def test_damaged_records_are_the_default_names(unit, m4emu, record, damage):
    unit.rename(0, 'Precisio')
    for n in range(1, 7):
        unit.rename(n, NEW[n])
    unit.call('in_save')
    again = Unit(m4emu)
    for i, r in enumerate(unit.records()):
        kind, value = struct.unpack('<II', r)
        again.m.write(FIRST + 40 * i, struct.pack('<II', *(damage(kind, value) if i == record else (kind, value))))
    again.call('in_loaded')
    assert again.names() == DEFAULTS


def test_a_save_writes_the_names_over_what_a_preset_left(unit):
    unit.rename(1, 'Jazz')
    unit.call('in_save')
    good = unit.records()
    unit.stock_records()
    unit.call('in_save')
    assert unit.records() == good and unit.name(1) == 'Jazz'


def interrupted(unit, m4emu, name, args, symbol, by):
    """A call of the module's function name(*args) in which another task's by() runs where it first reaches symbol."""
    m, at = unit.m, MOD + (unit.sym[symbol] & ~1)
    for r, v in zip(('r0', 'r1', 'sp', 'lr'), (*args, 0, 0)[:2] + (m4emu.STACK_TOP, m4emu.RETURN | 1)):
        m.reg(r, v)
    hook = m.uc.hook_add(m4emu.unicorn.UC_HOOK_CODE, lambda uc, *_: uc.emu_stop(), begin=at, end=at)
    m.uc.emu_start(MOD + unit.sym[name] | 1, m4emu.RETURN, count=m4emu.STEPS)
    m.uc.hook_del(hook)
    assert m.reg('pc') == at, f'{name} did not reach {symbol}'
    context, stack = m.uc.context_save(), m.read(m4emu.STACK_TOP - 0x400, 0x400)
    by()
    m.write(m4emu.STACK_TOP - 0x400, stack)
    m.uc.context_restore(context)
    m.uc.emu_start(at | 1, m4emu.RETURN, count=m4emu.STEPS)
    assert m.stray is None and m.reg('pc') == m4emu.RETURN


def saved(unit, m4emu):
    """The names a unit started with this one's records has."""
    again = Unit(m4emu)
    for i, r in enumerate(unit.records()):
        again.m.write(FIRST + 40 * i, r)
    again.call('in_loaded')
    return again.names()


@pytest.mark.parametrize('edited_before', (False, True))
def test_a_save_in_the_middle_of_a_rename_keeps_the_new_name(unit, m4emu, edited_before):
    """The save worker runs between nu_put's mark and its text: it writes the old name and takes the mark back, and the save after
    it read the old name over the new one."""
    unit.rename(1, 'Jazz')
    if not edited_before:
        unit.call('in_save')
    unit.m.write(BYTES, b'Other   ')
    interrupted(unit, m4emu, 'nu_put', (1, BYTES), 'put_name', lambda: unit.call('in_save'))
    assert unit.name(1) == 'Other'
    unit.call('in_save')
    assert unit.name(1) == 'Other' and saved(unit, m4emu)[1] == 'Other'


def test_a_rename_in_the_middle_of_a_save_keeps_the_new_name(unit, m4emu):
    """The other way round: the save worker has read the old names from the records when the rename comes, and then wrote them over
    the new one."""
    unit.rename(1, 'Jazz')
    unit.call('in_save')
    unit.m.write(BYTES, b'Other   ')
    interrupted(unit, m4emu, 'in_save', (), 'check', lambda: unit.call('nu_put', 1, BYTES))
    assert unit.name(1) == 'Other'
    unit.call('in_save')
    assert unit.name(1) == 'Other' and saved(unit, m4emu)[1] == 'Other'


def test_a_save_writes_the_texts_with_interrupts_off(unit, m4emu):
    """No rename can come between the look at the mark and the last text; the interrupts are as before afterwards."""
    unit.rename(1, 'Jazz')
    unit.call('in_save')
    at, seen = MOD + unit.sym['put_name'] & ~1, []
    primask = m4emu.A.UC_ARM_REG_PRIMASK
    hook = unit.m.uc.hook_add(m4emu.unicorn.UC_HOOK_CODE, lambda uc, *_: seen.append(uc.reg_read(primask)), begin=at, end=at)
    for mask in (0, 1):
        seen.clear()
        unit.m.uc.reg_write(primask, mask)
        unit.call('in_save')
        assert seen == [1] * 7 and unit.m.uc.reg_read(primask) == mask
    unit.m.uc.reg_write(primask, 0)
    unit.m.uc.hook_del(hook)


def test_a_restored_backup_brings_its_names(unit):
    unit.rename(1, 'Jazz')
    unit.call('in_save')
    backup = unit.records()
    unit.rename(1, 'Other')
    unit.call('in_save')
    for i, r in enumerate(backup):
        unit.m.write(FIRST + 40 * i, r)
    unit.call('in_save')
    assert unit.name(1) == 'Jazz'


def test_a_restore_shows_its_names_at_once(unit):
    """The write's end takes them over: with a rename not saved yet, and with no save after it."""
    unit.rename(1, 'Jazz')
    unit.call('in_save')
    backup = unit.records()
    unit.rename(1, 'Other')
    for i, r in enumerate(backup):
        unit.m.write(FIRST + 40 * i, r)
    unit.call('in_restored')
    assert unit.name(1) == 'Jazz'
    unit.call('in_save')
    assert unit.name(1) == 'Jazz' and unit.records() == backup


def test_a_write_without_a_set_of_names_leaves_the_rename_to_be_saved(unit):
    unit.rename(1, 'Other')
    unit.call('in_restored')
    unit.call('in_save')
    assert unit.name(1) == 'Other' and unit.records() != [STOCK_FLOAT] * 12


def test_a_restore_from_hx_edit_leaves_the_units_names(unit):
    """HX Edit sends records 33 and 38 as a bool and 35 and 36 as a float, the others as they were (measured, inst-level.md)."""
    unit.rename(1, 'Jazz')
    unit.call('in_save')
    backup = unit.records()
    unit.rename(1, 'Other')
    unit.call('in_save')
    own = unit.records()
    for i, r in enumerate(backup):
        if FIRST_ID + i in (33, 38):
            r = struct.pack('<II', 1, 1)
        elif FIRST_ID + i in (35, 36):
            r = struct.pack('<If', 3, struct.unpack('<i', r[4:])[0])
        unit.m.write(FIRST + 40 * i, r)
    unit.call('in_save')
    assert unit.name(1) == 'Other' and unit.records() == own


def test_the_reset_brings_the_default_names(unit):
    unit.rename(1, 'Jazz')
    unit.call('in_save')
    unit.stock_records()
    unit.call('in_reset')
    unit.call('in_save')
    assert unit.names() == DEFAULTS and unit.records() == [STOCK_FLOAT] * 12


def test_the_records_are_no_containers_and_no_preset_settings():
    ids = set(setting_ids.INST_NAMES)
    assert len(ids) == 12 and not ids & set(setting_ids.CONTAINERS) and not ids & {i for i, *_ in setting_ids.IDS}
    assert max(ids) < 45, '45..56 are saved in every preset'


# --- the names from the computer (src/m4/inst_names_usb.inc) ---

READ = b'\x81\x7f\x00'


def named(n, name):
    return b'\x81' + bytes((n, 0xcf)) + name.encode().ljust(8)


def test_the_command_is_registered_at_boot(unit):
    table = []
    unit.m.stub(usb_commands.REGISTER, lambda m: table.append((m.reg('r0'), struct.unpack('<3I', m.read(m.reg('r1'), 12)))))
    unit.call('nu_register')
    assert table == [(0x2c, (MOD + unit.sym['nu_cmd'] | 1, il.NO_PARAMS | 1, 0))]


def test_the_computer_reads_and_sets_the_names(unit):
    unit.rename(6, 'Fretless')
    unit.unsaved(0)
    assert unit.usb(READ) == DEFAULTS[:6] + ['Fretless'] and not unit.unsaved()
    for n, name in enumerate(('Jazz', 'P-Bass', 'A B  C', 'x', 'WMWMWMWM', '/', ' a')):
        unit.unsaved(0)
        names = unit.usb(named(n, name))
        assert names == unit.names() and names[n] == name and unit.unsaved()
    assert unit.usb(named(1, '')) == ['Jazz', 'Inst 2', 'A B  C', 'x', 'WMWMWMWM', '/', ' a']
    assert unit.usb(b'\x81\x00\x00')[0] == 'Inst 1'


def test_a_name_from_the_computer_survives_a_power_cycle(unit, m4emu):
    unit.usb(named(4, 'Jazz 5'))
    unit.call('in_save')
    after = Unit(m4emu)
    for i, r in enumerate(unit.records()):
        after.m.write(FIRST + 40 * i, r)
    after.call('in_loaded')
    assert after.usb(READ) == DEFAULTS[:4] + ['Jazz 5'] + DEFAULTS[5:]


def test_a_character_the_units_editor_lacks_is_a_blank(unit, m4emu):
    """The records keep the editor's 81 characters only: any other would be on the page until the next start, and a blank from then on."""
    for c in range(0x100):
        name = bytes((0x41, c, 0x42, 0x20, 0x20, 0x20, 0x20, c))
        got = unit.usb(b'\x81\x03\xcf' + name)[3]
        assert got == ''.join(chr(b) if b in il.CHAR_SET else ' ' for b in name).rstrip(' ') == unit.name(3), hex(c)
    assert unit.usb(b'\x81\x03\xcf' + b'*' * 8) == DEFAULTS and unit.unsaved()
    got = unit.usb(b'\x81\x03\xcfK\xf6l*;[~_')
    unit.call('in_save')
    after = Unit(m4emu)
    for i, r in enumerate(unit.records()):
        after.m.write(FIRST + 40 * i, r)
    after.call('in_loaded')
    assert after.usb(READ) == got == DEFAULTS[:3] + ['K l    _'] + DEFAULTS[4:]


@pytest.mark.parametrize('key', (b'\x02', b'\xcc\x02', b'\xcd\x00\x02', b'\xce\0\0\0\x02', b'\xcf' + bytes(7) + b'\x02', b'\xd3' + bytes(7) + b'\x02'))
@pytest.mark.parametrize('kind', (b'\xcf', b'\xd3'))
def test_the_numbers_may_have_any_width(unit, key, kind):
    assert unit.usb(b'\x81' + key + kind + b'Jazz    ')[2] == 'Jazz'


@pytest.mark.parametrize('key', (b'\x07', b'\x7f', b'\xcc\xff', b'\xcd\xff\xff', b'\xcf\0\0\0\x01\0\0\0\x02'))
def test_any_other_instrument_only_reads(unit, key):
    assert unit.usb(b'\x81' + key + b'\xcfJazz    ') == DEFAULTS and not unit.unsaved()


@pytest.mark.parametrize('params', (b'', b'\xc0', b'\x80', b'\x82\x01\x01\x02\x02', b'\x81', b'\x81\x01', b'\x81\xff\xcfJazz    ', b'\x81\x01\xcfJazz   ',
                                    b'\x81\x01\xa4Jazz', b'\x81\xcd\x00', b'\x81\x01\xca\0\0\0\0', b'\x81\x01\xc0'))
def test_a_parameter_of_another_form_is_refused(unit, params):
    assert unit.usb(params) == -3 and unit.names() == DEFAULTS and not unit.unsaved()
