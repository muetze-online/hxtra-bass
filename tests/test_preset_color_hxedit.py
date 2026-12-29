"""This Preset in the preset's Variax tunings, for HX Edit's .hlx files (src/m4/preset_color_hxedit.s): the module in unicorn, and the
hooks a build puts it on."""
import struct

import pytest

import features
import patch_menu as pm
import setting_ids
from features import more_snapshots as ms, preset_color as pc
from firmware import branch_target, built, chain_at, without_gr

MODS = features.load()
IDS = setting_ids.by_name()
THIS_ID = IDS['preset_color.this']
MOD, GET_VALUE, VIRT_SET = 0x28e60000, 0x28e1f844, 0x28700400
RECORDS = pm.VIRTUAL_ADDRESSES['RECORDS']
CUSTOM, STRINGS = 49, range(50, 56)
PLAIN = (0,) * 6
_code = {}


def tuning(v):
    return (v, -v) * 3


class Unit:
    def __init__(self, m4emu):
        if 'code' not in _code:
            _code['code'] = m4emu.assemble(pc.HXEDIT_MODULE, MODS, IDS, virt_set=VIRT_SET, inc=pc.HXEDIT_INC)
        code, self.sym = _code['code']
        self.m = m4emu.M4(code, MOD)
        self.this = 0
        self.m.stub(GET_VALUE, self._get)
        self.m.stub(VIRT_SET, self._set)
        for i in range(137):
            self.m.write(RECORDS + 40 * i, struct.pack('<10i', 0, i, 2, 1000 + i, *([-1] * 6)))
        self.set(1, PLAIN)

    def _get(self, m):
        assert m.reg('r0') == THIS_ID
        m.write(m.reg('r1'), struct.pack('<II', 0, self.this))
        m.reg('r0', 0)

    def _set(self, m):
        assert m.reg('r0') == THIS_ID
        self.this = m.reg('r1')
        m.reg('r0', 0)

    def set(self, custom, strings):
        for i, v in zip((CUSTOM, *STRINGS), (custom, *strings)):
            self.m.write(RECORDS + 40 * i + 8, struct.pack('<ii', 1 if i == CUSTOM else 2, v))

    def get(self):
        value = lambda i: struct.unpack('<i', self.m.read(RECORDS + 40 * i + 12, 4))[0]
        return value(CUSTOM), tuple(value(i) for i in STRINGS)

    def records(self):
        return bytes(self.m.read(RECORDS, 40 * 137))

    def call(self, name):
        self.m.call(MOD + self.sym[name])


@pytest.fixture
def unit(m4emu):
    return Unit(m4emu)


@pytest.mark.parametrize('custom', (0, 1))
@pytest.mark.parametrize('this', range(1, 11))
def test_a_colour_goes_into_the_tunings_and_comes_back_from_an_import(unit, this, custom):
    unit.this = this
    unit.set(custom, PLAIN)
    before = unit.records()
    unit.call('tuning_save')
    assert unit.get() == (0, tuning(this if custom else -this)), 'Custom Tuning goes off, the sign keeps what it was'
    assert all(-12 <= v <= 12 for v in unit.get()[1]), "HX Edit's range"
    written = unit.records()
    changed = {i // 40 for i in range(len(before)) if before[i] != written[i]}
    assert changed <= {CUSTOM, *STRINGS}
    unit.this = 0                               # a load of the imported file: no key 0x65, its settings give the tunings
    unit.call('tuning_load_start')
    assert unit.get() == (custom, PLAIN)
    unit.set(0, tuning(this if custom else -this))
    unit.call('tuning_loaded')
    assert unit.this == this
    unit.this = 0                               # This Preset back to None: the preset as it was before the colour
    unit.call('tuning_save')
    assert unit.records() == before


def test_a_changed_colour_replaces_the_one_in_the_tunings(unit):
    for custom, sign in ((1, 1), (0, -1)):
        unit.this = 3
        unit.set(custom, PLAIN)
        unit.call('tuning_save')
        unit.this = 10
        unit.call('tuning_save')
        assert unit.get() == (0, tuning(10 * sign))


@pytest.mark.parametrize('custom', (0, 1))
@pytest.mark.parametrize('strings', [PLAIN, (-1,) * 6, (-2, 0, 0, 0, 0, 0), (0, 0, 0, 0, 0, -2), (5, -5, 5, -5, 5, 5), tuning(11),
                                     tuning(12), tuning(-11)])
def test_a_preset_without_a_colour_stays_as_it_is(unit, custom, strings):
    unit.set(custom, strings)
    before = unit.records()
    for name in ('tuning_load_start', 'tuning_loaded', 'tuning_save'):
        unit.call(name)
    assert unit.records() == before and unit.this == 0


@pytest.mark.parametrize('strings', [(-1,) * 6, (-2, 0, 0, 0, 0, 0), (0, 0, 0, 0, 0, -2), tuning(11)])
def test_the_users_tunings_stay_under_a_colour(unit, strings):
    unit.this = 4
    unit.set(1, strings)
    unit.call('tuning_save')
    assert unit.get() == (1, strings)


def test_key_0x65_goes_before_the_tunings(unit):
    unit.this = 7
    unit.set(0, tuning(2))
    unit.call('tuning_loaded')
    assert unit.this == 7


def test_the_preset_before_leaves_no_colour(unit):
    """A file without tunings leaves the records as they are, so the load takes the last preset's colour out of them first."""
    unit.set(0, tuning(6))
    unit.call('tuning_load_start')
    unit.call('tuning_loaded')
    assert unit.this == 0 and unit.get() == (1, PLAIN)


def test_an_edit_buffer_without_our_keys_keeps_this_preset(m4emu):
    """HX Edit's set edit buffer (move, paste, undo) reaches the finders as KEEP: the preset stays the same one."""
    code, sym = m4emu.assemble(pc.MODULE, MODS, IDS, virt_set=VIRT_SET)
    m = m4emu.M4(code, MOD)
    m.stub(VIRT_SET)
    m.call(MOD + sym['preset_key_found'], 0xfffffffe, 0, 0)
    assert not m.calls(VIRT_SET)


@pytest.mark.firmware
def test_the_build_hooks_the_serializers_and_the_settings_read(m4emu):
    assert pc.SERIALIZERS == ms.SERIALIZERS
    read, on = built({'HX_PRESET_COLOR': '1'}, without_gr())
    assert 'preset_color' in on
    (save,), after = chain_at(read, *(pc.SERIALIZERS[0][0], 'entry', pc.SERIALIZERS[0][1]))
    assert not after and chain_at(read, pc.SERIALIZERS[1][0], 'entry', pc.SERIALIZERS[1][1]) == ([save], [])
    (start,), (loaded,) = chain_at(read, pc.SETTINGS_READ, 'entry', pc.SETTINGS_READ_STOCK)
    sym = Unit(m4emu).sym
    assert (start - save, loaded - save) == (sym['tuning_load_start'] - sym['tuning_save'], sym['tuning_loaded'] - sym['tuning_save'])
    for site in (0x28deb96a, 0x28deb9c0):
        assert branch_target(site, read(site, 4)) == pc.SETTINGS_READ, "the section loop's two reads"
