"""tools/features/inst_level.py and src/m4/inst_level.s: the virtual settings engine and the module run together in unicorn on fake
container records: each instrument's own field, the level that follows the picked instrument, the sum with a preset's Guitar Pad
level and its limit, 0 dB for every source but the instrument input, a send that fails, and the firmware it builds."""
import struct

import pytest

import features
import patch_amp as pa
import patch_menu as pm
import setting_ids
from features import inst_level as il
from firmware import branch_target, built_e0, reader, stock_e0

MODS = features.load()
IDS = setting_ids.by_name()
INST, LEVEL, PAD = IDS['inst_level.instrument'], IDS['inst_level.level'], il.PAD_ID
LIMITS_INIT = 0x28e1ead4           # (record of a main-store setting): its type, min, max and default, at boot and in a reset
MOD, ENGINE = 0x28e60000, 0x28e64000
RECORDS, MUTEX_LOCK, MUTEX_UNLOCK = 0x2845ee9c, 0x28e24c00, 0x28e24bb0
STOCKS = {'get': 0x28701000, 'limits': 0x28701100, 'label': 0x28701200, 'globals': 0x28701300, 'one': 0x28701400}
CTX, APP, INSTANCE, PARAMS = 0x28710000, 0x28711000, 0x28712000, 0x28713000
VIEW, IO_LEVEL = 0x28714000, 0x28715000
MAIN, RETURN_LR, USB56 = 1, 2, 6
ZERO = il.LEVEL_DB.index(0)
_code = {}


class Unit:
    """The engine and the module, as a build links them; get_value answers virtual IDs through the engine and the pad's record."""

    def __init__(self, m4emu):
        virt = [(INST, il.SETTINGS[0]), (LEVEL, il.SETTINGS[1])]
        if not _code:
            _code['engine'] = m4emu.assemble(il.VIRTUAL_MODULE, MODS, IDS, inc={
                'virtual.inc': pm.virtual_inc(virt, setting_ids.packing(), STOCKS)})
            table = ENGINE + _code['engine'][1]['table']
            _code['module'] = m4emu.assemble(il.MODULE, MODS, IDS, inc={'inst_level.inc': il.inst_inc(table + 8, IO_LEVEL)})
        (engine, self.esym), (code, self.sym) = _code['engine'], _code['module']
        self.m = m4emu.M4(code, MOD)
        self.m.load(ENGINE, engine)
        self.pad, self.sent, self.fail, self.painted = 0, [], False, []
        # GET_VALUE jumps to the engine as the owned hook does; the pad's ID, a stock one, comes out of the engine to its stock
        self.m.load(pm.GET_VALUE, pm.thumb_bw(pm.GET_VALUE, ENGINE + self.esym['virt_get']))
        self.m.stub(STOCKS['get'], self.stock_get)
        self.m.stub(MUTEX_LOCK)
        self.m.stub(MUTEX_UNLOCK)
        self.m.stub(il.PARAM_FIND, self.find)
        self.m.stub(il.PARAM_SEND, self.send)
        self.m.stub(il.CHANGED, self.repaint)
        self.m.stub(il.SETTINGS_CTX, lambda m: m.reg('r0', CTX))
        self.m.stub(il.SETTER, self.set_again)
        self.m.write(CTX + 0xc, struct.pack('<I', PARAMS - 4))
        self.m.write(APP + 0xac8, struct.pack('<I', INSTANCE))
        for cid in setting_ids.CONTAINERS:
            self.record(cid, 3, 0x3f800000)         # as a unit that never stored one: the stock float 1.0

    def record(self, cid, kind, value):
        self.m.write(RECORDS + 40 * cid + 8, struct.pack('<II', kind, value))

    def stock_get(self, m):
        assert m.reg('r0') == PAD
        m.write(m.reg('r1'), struct.pack('<II', 2, self.pad))
        m.reg('r0', 0)

    def find(self, m):
        assert (m.reg('r0'), m.reg('r1')) == (PARAMS, INSTANCE)
        m.write(m.reg('r3'), struct.pack('<I', 0x500 + m.reg('r2')))
        m.reg('r0', 0)

    def send(self, m):
        assert (m.reg('r0'), m.reg('r1')) == (PARAMS, INSTANCE)
        kind, db = struct.unpack('<Bxxxf', m.read(m.reg('r3'), 8))
        assert kind == 3
        if not self.fail:
            self.sent.append((m.reg('r2') - 0x500 - 4192, db))
        m.reg('r0', -1 if self.fail else 0)

    def set_again(self, m):
        assert (m.reg('r0'), m.reg('r1'), m.reg('r3')) == (CTX, PAD, 8)
        self.again = struct.unpack('<BxxxI', m.read(m.reg('r2'), 8))

    def repaint(self, m):
        self.painted.append((m.reg('r0'), m.reg('r1')))

    def call(self, name, *args):
        self.sent.clear()
        self.m.call(MOD + self.sym[name], *args)
        return list(self.sent)

    def select(self, path, source):
        return self.call('il_select', CTX, APP, path, source)

    def store(self, pid, value):
        self.m.call(ENGINE + self.esym['virt_set'], pid, value)

    def value(self, pid):
        self.m.call(pm.GET_VALUE, pid, VIEW)
        return struct.unpack('<I', self.m.read(VIEW + 4, 4))[0]

    def pick(self, n):
        self.store(INST, n)
        return self.call('il_changed', VIEW, INST)

    def level(self, db):
        self.store(LEVEL, il.LEVEL_DB.index(db))
        return self.call('il_changed', VIEW, LEVEL)


@pytest.fixture
def unit(m4emu):
    return Unit(m4emu)


def test_settings_and_fields():
    inst, level = il.SETTINGS[:2]
    assert len(inst.values) == 7 and inst.default == 0
    assert (level.values[0], level.values[ZERO], level.values[-1]) == (b'-15.0dB', b'0.0dB', b'+15.0dB')
    fields = il.level_fields()
    assert len(set(fields)) == 7 and all(setting_ids.CONTAINERS.start <= c < setting_ids.CONTAINERS.stop for c, _ in fields)
    assert all(b + 6 <= 24 for _, b in fields), 'bits 0..23 only, as every virtual field'
    assert setting_ids.virtual_problems() == []


def test_a_field_over_another_is_found():
    bad = ((114, 6, 6, 'x', ''),)
    assert any('0xf8' in s for s in setting_ids.virtual_problems(fields=bad))


def test_a_unit_that_never_stored_it_sends_0_db(unit):
    assert unit.select(0, MAIN) == [(0, 0.0)] and unit.select(1, 0) == [(1, 0.0)]


def test_each_instrument_keeps_its_own_level(unit):
    unit.select(0, MAIN)
    levels = (-15.0, -6.5, 0.5, 15.0, 3.0, -0.5, 9.5)
    for n, db in enumerate(levels):
        unit.pick(n)
        assert unit.value(LEVEL) == ZERO, 'untouched so far'
        assert (0, db) in unit.level(db)
    for n, db in enumerate(levels):
        unit.pick(n)
        assert il.LEVEL_DB[unit.value(LEVEL)] == db
        assert unit.select(0, MAIN) == [(0, db)]


def test_a_preset_from_hx_edit_sets_its_pad_again(unit):
    unit.record(PAD, 2, 27)
    unit.call('il_loaded')
    assert unit.again == (2, 27)


def test_fields_leave_the_other_settings_bits_alone(unit):
    for cid in (105, 106, 114):
        unit.record(cid, 2, {105: 0xff, 106: 0xfff, 114: 0x3}[cid])
    for n in range(7):
        unit.pick(n)
        unit.level(15.0)
    for cid, low in ((105, 0xff), (106, 0xfff), (114, 0x3)):
        kind, value = struct.unpack('<II', unit.m.read(RECORDS + 40 * cid + 8, 8))
        assert kind == 2 and value & low == low and value >> 24 == 0


def test_picking_repaints_the_level(unit):
    unit.select(0, MAIN)
    unit.pick(3)
    assert unit.painted == [(VIEW, LEVEL)]


def test_only_the_instrument_input_gets_it(unit):
    unit.level(6.0)
    for source in (0, RETURN_LR, 4, USB56, 7, 8, 11, 14, 15, 16):
        assert unit.select(0, source) == [(0, 0.0)]
    assert unit.select(0, MAIN) == [(0, 6.0)] and unit.select(1, USB56) == [(1, 0.0)]
    assert unit.level(3.0) == [(0, 3.0), (1, 0.0)]


def test_other_paths_are_left_alone(unit):
    assert unit.select(2, MAIN) == []


@pytest.mark.parametrize('pad, db', ((0, 0), (1, 0), (2, 0), (3, -12), (26, -0.5), (27, 0.5), (50, 12), (51, 0), (200, 0)))
def test_a_presets_guitar_pad_level(unit, pad, db):
    unit.select(0, MAIN)
    unit.level(1.0)
    unit.pad = pad
    assert unit.call('il_stored', PAD, pad) == ([(0, 1.0 + db), (1, 0.0)] if db else [])


def test_the_io_meters_get_path_as_gain(unit):
    """Float gain and tenths of a dB, for path A alone: the I/O Meters read the input before the level."""
    def shown():
        return struct.unpack('<fi', unit.m.read(IO_LEVEL, 8))
    unit.select(0, MAIN)
    unit.select(1, USB56)
    assert shown() == (1.0, 0)
    for db in (-15.0, -0.5, 0.0, 0.5, 6.0, 15.0):
        unit.level(db)
        gain, tenths = shown()
        assert gain == pytest.approx(10 ** (db / 20), rel=1e-5) and tenths == round(10 * db)
    unit.select(1, MAIN)
    unit.select(0, USB56)
    assert shown() == (1.0, 0), 'USB takes no level, whatever path B does'


def test_the_sum_stops_at_20_db(unit):
    unit.select(0, MAIN)
    unit.level(15.0)
    unit.pad = 50
    assert unit.call('il_stored', PAD, 50) == [(0, 20.0), (1, 0.0)]
    unit.level(-15.0)
    unit.pad = 3
    assert unit.call('il_stored', PAD, 3)[0] == (0, -27.0)


def test_other_stores_and_repaints_send_nothing(unit):
    unit.select(0, MAIN)
    assert unit.call('il_stored', 0x1f, 1) == [] and unit.call('il_changed', VIEW, 0x9c) == []
    assert unit.call('il_page', VIEW) == [], 'nothing changed'


def test_a_click_or_reset_is_sent(unit):
    unit.select(0, MAIN)
    unit.level(4.0)
    unit.store(LEVEL, ZERO)
    unit.call('il_page_before', VIEW)
    assert unit.call('il_page', VIEW) == [(0, 0.0), (1, 0.0)]
    unit.level(4.0)
    for cid in setting_ids.CONTAINERS:
        unit.record(cid, 3, 0x3f800000)
    assert unit.call('il_reset') == [(0, 0.0), (1, 0.0)]


def test_hx_edits_restore_brings_the_levels_and_the_instrument(unit):
    """It sends the containers as floats and sets the Guitar Pad again before they are ints: the level goes out after it."""
    unit.select(0, MAIN)
    levels = (1.5, -15.0, 15.0, 0.5, -2.0, 7.0, -8.5)
    for n, db in enumerate(levels):
        unit.pick(n)
        unit.level(db)
    unit.pick(4)
    backup = {cid: struct.unpack('<II', unit.m.read(RECORDS + 40 * cid + 8, 8)) for cid in setting_ids.CONTAINERS}
    for n in range(7):
        unit.pick(n)
        unit.level(9.0)

    def upload(m):
        for cid, (kind, value) in backup.items():
            word = struct.unpack('<I', struct.pack('<f', value))[0] if kind == 2 else value
            unit.record(cid, 3, word)
        m.reg('r0', 0)
    unit.m.stub(STOCKS['globals'], upload)
    unit.m.call(ENGINE + unit.esym['virt_globals'], 0x28e7a000, 704, 5)
    assert unit.call('il_restored') == [(0, -2.0), (1, 0.0)] and unit.value(INST) == 4
    for n, db in enumerate(levels):
        unit.pick(n)
        assert il.LEVEL_DB[unit.value(LEVEL)] == db


def test_nothing_is_sent_before_the_app_is_there(unit):
    assert unit.level(4.0) == []
    assert unit.select(0, MAIN) == [(0, 4.0)]


def test_a_failed_send_is_tried_again(unit):
    unit.select(0, MAIN)
    unit.fail = True
    assert unit.level(4.0) == []
    unit.fail = False
    assert unit.call('il_page', VIEW) == [(0, 4.0), (1, 0.0)]


@pytest.mark.firmware
def test_the_build_hooks_its_places_beside_di_blend():
    """With DI Blend, which owns the preset load's end, and alone."""
    for flags in ({il.FLAG: '1'}, {il.FLAG: '1', 'HX_DI_BLEND': '1', 'HX_USB_MONITOR': '1', 'HX_VOLUME_OFF': '1'}):
        e0 = built_e0(flags)
        read = reader(e0)
        for fn in (il.SELECT, il.STORE, il.CHANGED, il.PAGE, il.RESET_CALL, il.CLICK, il.KEY, il.CURSOR, il.SAVE_CALL, il.LOAD_CALL,
                   il.UPLOAD_TAKEN_CALL, il.UPLOAD_REPLY_CALL):
            assert branch_target(fn, read(fn, 4)) > 0x28e3f000, f'{fn:#x}'


def test_the_guitar_pads_choices():
    (pid, pad), = il.WIDENS
    assert pid == PAD and len(pad.values) == 51 and pad.default == 0
    assert pad.values[:4] == (b'Global', b'Off', b'On', b'-12.0dB') and pad.values[26:28] == (b'-0.5dB', b'+0.5dB')
    assert pad.values[50] == b'+12.0dB' and all(len(v) < 9 for v in pad.values), 'the Input block copies nine bytes'


def test_the_choices_and_the_gain_agree(unit):
    for value, text in enumerate(il.WIDENS[0][1].values):
        unit.pad = value
        db = float(text[:-2]) if text.endswith(b'dB') else 0.0
        unit.call('il_reset')
        assert unit.select(0, MAIN) == [(0, db)], text


@pytest.mark.firmware
def test_the_built_firmware_answers_the_pads_limits_and_text(m4emu):
    """The limits getter's record and the value text of ID 0x86, run from the built Entry 0; another stock ID's are the stock ones."""
    record, out = VIEW, VIEW + 0x100
    for e0, most in ((stock_e0(), 2), (built_e0({il.FLAG: '1'}), 50)):
        read = reader(e0)
        segs = [(dst, read(dst, n)) for _, _, n, dst, _ in pa._parse_e0_segments(e0) if n and 0x28000000 <= dst < 0x29000000]
        m = m4emu.M4(segs[0][1], segs[0][0])
        for dst, code in segs[1:]:
            m.load(dst, code)
        copy = lambda m: m.write(m.reg('r0'), m.read(m.reg('r1'), m.reg('r2')))
        m.stub(pm.STRCPY, copy)
        limits = {}
        for pid in (PAD, 0x1f, 0x82, 0x83):
            m.write(record, struct.pack('<II', 0, pid) + bytes(0x20))
            m.call(LIMITS_INIT, record)
            limits[pid] = [struct.unpack('<BxxxI', m.read(record + at, 8)) for at in (0x10, 0x18, 0x20)]
        assert limits[PAD] == [(2, 0), (2, most), (2, 0)]
        texts = []
        for value in range(most + 1):
            m.write(record, struct.pack('<II', 2, value))
            m.write(out, bytes(20))
            m.call(pm.TEXT_FN, PAD, record, out, 9)
            texts.append(m.read(out, 20).split(b'\0')[0])
        assert texts[:3] == [b'Global', b'Off', b'On'] and (most == 2 or tuple(texts) == il.WIDENS[0][1].values)
        rest = {pid: v for pid, v in limits.items() if pid != PAD}
        assert most == 2 or rest == stock_limits
        stock_limits = rest
