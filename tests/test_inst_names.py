"""src/m4/inst_names.s: the names of Instrument Level's instruments, run in unicorn with a fake editor and settings store: a press on
Active Instr. opens the stock editor with the picked name, Save and Cancel, the empty name, and the records the Globals file keeps them in."""
import struct

import pytest

import features
import patch_menu as pm
import setting_ids
from features import inst_level as il

MODS = features.load()
IDS = setting_ids.by_name()
INST, LEVEL, NONE = IDS['inst_level.instrument'], IDS['inst_level.level'], 0x17e       # NONE: an empty slot
MOD, NAMES, CHAR_SET = 0x28e60000, 0x28710000, 0x28711000
KEY_STOCK, CURSOR_STOCK, CLICK_STOCK = 0x28701000, 0x28701100, 0x28701200
VIEW, EDITOR, PANEL, EVENT = 0x28714000, 0x28715000, 0x28716000, 0x28717000
FIRST = pm.VIRTUAL_ADDRESSES['RECORDS'] + 40 * setting_ids.INST_NAMES.start + 8
FIRST_ID = setting_ids.INST_NAMES.start
SAVE, CANCEL, PRESS = 2, 0, 1
STOCK_FLOAT = struct.pack('<If', 3, 1.0)


class Unit:
    def __init__(self, m4emu):
        code, self.sym = m4emu.assemble(il.NAMES_MODULE, MODS, IDS, inc={
            'inst_names.inc': il.names_inc(NAMES, CHAR_SET, CLICK_STOCK, KEY_STOCK, CURSOR_STOCK)})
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
