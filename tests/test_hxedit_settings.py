"""tools/hxedit_settings.py and the window src/hxedit/settings_window.m of a patched HX Edit.

The window runs on a unit made of a file (hxedit_settings_unit.m) with settings made up here, so its tests need no Line 6 file, only
the Mac's compiler. The catalog comes from an image: from HX_STOMP_HXF and HX_STOMP_XL_HXF, stock and with this tree's HXtra settings
built in, and from the files in HXTRA_TEST_IMAGES; the load command goes into the program of HX_EDIT_APP (read only) as well as into one made up here."""
import base64
import json
import os
import shutil
import struct
import subprocess
import sys

import pytest

import hxedit_patch
import hxedit_settings as hs
import setting_ids

HERE = os.path.dirname(os.path.abspath(__file__))
ONE = 1 << 24
IMAGES = [p for p in os.environ.get('HXTRA_TEST_IMAGES', '').split(os.pathsep) if p]
mac = pytest.mark.skipif(sys.platform != 'darwin' or not shutil.which('clang'), reason='needs the Mac\'s compiler')


# ---------------------------------------------------------------- settings and a catalog of our own
def item(sid, name, kind, low, high, default, choices=None, **more):
    out = dict(id=sid, name=name, type=kind, min=low, max=high, default=default, **more)
    out.update({'unit': ''} if kind == 'float' else {'choices': [[v, str(v)] for v in (choices or range(low, high + 1))]})
    return out


def packed(name, cid, first, bits, xor=0, choices=None):
    return hs._packed(name, cid, first, bits, xor, [[v, str(v)] for v in (choices or range(1 << bits))])


def a_catalog(floats):
    return dict(device='Test', device_id=1, floats=floats, image='this.hxf', containers={'105': 0, '114': 5},
                float_or_int=[105, 110, 114] if floats else [], pages=[
        dict(title='Stock', items=[item(150, 'Pad', 'bool', 0, 1, 0), item(190, 'Trim', 'float', -60.0, 18.0, 0.0),
                                   item(20, 'Channel', 'int', 0, 300, 0), item(33, 'Tuning', 'int', -300, 300, 0)]),
        dict(title='HXtra', items=[packed('A', 105, 0, 4), packed('B', 105, 4, 6, 0, range(-30, 31)), packed('C', 114, 0, 3, 5)])])


def number(v):
    if isinstance(v, bool):
        return b'\xc3' if v else b'\xc2'
    if isinstance(v, float):
        return b'\xca' + struct.pack('>f', v)
    if 0 <= v < 128:
        return bytes([v])
    if v < 0:
        return struct.pack('>b', v) if v >= -32 else b'\xd2' + struct.pack('>i', v)
    return b'\xcc' + bytes([v]) if v < 256 else b'\xcd' + struct.pack('>H', v) if v < 1 << 16 else b'\xce' + struct.pack('>I', v)


def pack(stores):
    """The unit's answer to 0x55: {store: [{ID: value}, ...]}."""
    out = bytes([0x80 | len(stores)])
    for store, settings in stores.items():
        out += bytes([store, 0xdc]) + struct.pack('>H', len(settings))
        for sid, value in settings.items():
            out += b'\x81' + number(sid) + number(value)
    return out


def a_unit(**containers):
    main = {i: 0 for i in range(137)}
    main.update({15: 120.0, 33: -200, 20: 3, 105: 1.0, 114: 1.0, **{int(k[1:]): v for k, v in containers.items()}})
    return {0: {150: False, 157: -3.5}, 1: {190: 1.5}, 2: main, 3: {0: 1.0, 105: 4}, 4: {}}


@pytest.fixture(scope='module')
def program(tmp_path_factory):
    out = str(tmp_path_factory.mktemp('unit') / 'unit')
    subprocess.run(['clang', '-fobjc-arc', '-framework', 'Cocoa', '-o', out, os.path.join(HERE, 'hxedit_settings_unit.m')], check=True)
    return out


@pytest.fixture
def window(program, tmp_path):
    def run(stores, *commands, floats=True, catalog=None):
        (tmp_path / 'catalog.json').write_text(json.dumps(catalog or a_catalog(floats)))
        (tmp_path / 'unit.bin').write_bytes(stores if isinstance(stores, bytes) else pack(stores))
        r = subprocess.run([program, *(str(tmp_path / n) for n in ('catalog.json', 'unit.bin', 'copies'))], input='\n'.join(commands) + '\n',
                           capture_output=True, text=True, check=True, timeout=60)
        out = [json.loads(line) for line in r.stdout.splitlines()]
        for o in out:
            o['unit'] = base64.b64decode(o['unit'])
            assert o['early'] == 0, 'the unit was asked while it took over a change'
            assert o['loose'] == 0, 'the page took an entry while the unit took over a change, and lost it'
        return out
    run.copies = tmp_path / 'copies'
    return run


def with_value(stores, store, sid, value):
    return pack({k: {**v, sid: value} if k == store else v for k, v in stores.items()})


# ---------------------------------------------------------------- the window
@mac
def test_only_loxtras_names_are_teal(window):
    cat = a_catalog(True)
    got, = window(a_unit(), 'set 1 0 1', catalog=cat)
    assert sorted(got['teal']) == ['A', 'B', 'C', 'Teal: added by LoXtra']
    got, = window(a_unit(), 'set 0 0 1', catalog=cat)
    assert got['teal'] == ['Teal: added by LoXtra']


@mac
def test_no_mark_without_settings_of_loxtras(window):
    cat = a_catalog(True)
    cat['pages'] = cat['pages'][:1]
    got, = window(a_unit(), 'set 0 0 1', catalog=cat)
    assert got['teal'] == []


@mac
@pytest.mark.parametrize('page, row, value, store, sid, stored', [
    (0, 0, 1, 0, 150, True), (0, 1, -12.5, 1, 190, -12.5), (0, 2, 300, 2, 20, 300), (0, 3, -7, 2, 33, -7), (0, 3, -300, 2, 33, -300)])
def test_own_setting_goes_in_its_type_and_alone(window, page, row, value, store, sid, stored):
    stores = a_unit()
    got, = window(stores, f'set {page} {row} {value}')
    assert [w[:2] for w in got['writes']] == ['19'] and not got['alert'] and got['status'].endswith(' is set.')
    assert got['values'][row] == value
    want = with_value(stores, store, sid, stored)
    # an integer may come in a longer form of MessagePack: compare as values with types
    assert unpack(got['unit']) == unpack(want)


def unpack(data):
    """[(store, ID, type, value)] with hxedit's own reader's rules, in Python."""
    out, at = [], 1

    def value(at):
        t = data[at]
        if t < 0x80:
            return int, t, at + 1
        if t >= 0xe0:
            return int, t - 256, at + 1
        if t in (0xc2, 0xc3):
            return bool, t == 0xc3, at + 1
        code = {0xca: '>f', 0xcc: '>B', 0xcd: '>H', 0xce: '>I', 0xd2: '>i'}[t]
        return float if t == 0xca else int, struct.unpack_from(code, data, at + 1)[0], at + 1 + struct.calcsize(code)
    for _ in range(data[0] & 15):
        store, count = data[at], struct.unpack_from('>H', data, at + 2)[0]
        at += 4
        for _ in range(count):
            _, sid, at = value(at + 1)
            kind, v, at = value(at)
            out.append((store, sid, kind, v))
    assert at == len(data)
    return out


@mac
def test_virtual_setting_changes_its_bits_only(window):
    stores = a_unit(c105=0x3f5, c114=5)
    got = window(stores, 'set 1 0 9', 'set 1 1 -30', 'set 1 2 0', 'set 1 2 4')
    assert all([w[:2] for w in g['writes']] == ['19'] and not g['alert'] for g in got)
    assert unpack(got[0]['unit']) == unpack(with_value(stores, 2, 105, 0x3f9))
    assert dict((s, v) for st, s, _, v in unpack(got[1]['unit']) if st == 2)[105] == (-30 & 63) << 4 | 9
    assert unpack(got[2]['unit']) == unpack(got[1]['unit'])                                 # 114 holds 5: C is 0 already
    assert (2, 114, int, 1 | ONE) in unpack(got[3]['unit'])                                 # 1 alone would read as unset
    assert got[3]['values'] == [9, -30, 4]


@mac
def test_record_without_hxtra_values_starts_at_the_defaults(window):
    got = window(a_unit(), 'show 1 /dev/null', 'set 1 2 3')
    assert got[0]['values'] == [0, 0, 0]
    assert (2, 114, int, 6) in unpack(got[1]['unit']) and (2, 105, float, 1.0) in unpack(got[1]['unit'])


@mac
def test_floor_sends_the_record_itself(window):
    stores = a_unit(c105=0x3f5, c114=5)
    got, = window(stores, 'set 1 0 9', floats=False)
    assert [w[:10] for w in got['writes']] == ['19:8276cd0'] and got['unit'] and (2, 105, int, 0x3f9) in unpack(got['unit'])


@mac
def test_first_change_saves_what_was_there(window):
    stores = a_unit()
    window(stores, 'set 0 0 1', 'set 0 2 7')
    copy, = os.listdir(window.copies)
    assert base64.b64decode(json.loads((window.copies / copy).read_text())['settings']) == pack(stores)


@mac
def test_a_record_of_another_form_is_not_read_as_a_shorter_list(window):
    """A store cut short at a bad record would compare equal on both sides of a restore, its settings silently left out."""
    data = pack(a_unit())
    record = b'\x81' + number(190) + number(1.5)
    assert data.count(record) == 1
    got, = window(data.replace(record, b'\x92' + record[1:]), 'refresh')
    assert set(got['values']) == {None} and not got['writes']


@mac
def test_says_when_another_setting_changed(window):
    got, = window(a_unit(), 'spoil 40', 'set 0 2 7')
    assert got['alert'].startswith('Other settings changed too') and ' 40 ' in got['alert']


@mac
def test_refused_write_is_said(window):
    got = window(a_unit(c105=0), 'refuse -116', 'set 1 0 3', 'refuse -21', 'set 0 2 7')
    assert 'still starting up' in got[0]['status'] and got[0]['values'][0] == 0
    assert 'error -21' in got[1]['status'] and got[1]['values'][2] == 3


@mac
def test_says_when_the_unit_went_to_another_preset(window, tmp_path):
    f = tmp_path / 'all.hxglobals'
    got = window(a_unit(), f'save {f}', 'preset 5', 'set 0 2 7', 'preset 9', f'restore {f}', 'set 0 2 8')
    assert [g['status'].endswith('The unit went to another preset.') for g in got[1:]] == [True, True, False]
    assert not any(g['alert'] for g in got)


@mac
def test_waits_for_a_unit_that_was_lost(window, tmp_path):
    stores, f = a_unit(), tmp_path / 'all.hxglobals'
    got = window(stores, f'save {f}', 'lose 3', 'set 0 1 9', 'set 0 2 7', 'lose 2', f'restore {f}', 'lose 99', 'set 0 2 7')
    assert got[1]['status'].endswith(' is set.') and got[3]['unit'] == pack(stores) and got[3]['status'].startswith('Restored: every setting')
    assert len(got[3]['writes']) == 2 and got[4]['status'] == 'No unit connected.'


@mac
@pytest.mark.parametrize('ask', ['refresh', 'set 0 2 9'])
def test_a_unit_that_never_said_it_was_done_is_asked_by_the_user_only(window, ask):
    """HX Edit waited 5 s for the unit's word on a change: it may still be at it, and 0x55 then hangs an HX Stomp. So the window
    reads nothing back, not when it comes to the front either; Refresh waits first (the fixture counts a question too early)."""
    late, front, later, asked, after = window(a_unit(), 'refuse -28', 'set 0 2 7', 'front', 'wait 3', 'refresh', ask)
    assert 'has not said that it is done' in late['status'] and late['values'] == [None] * 4
    assert late['reads'] == front['reads'] == later['reads'] == 1, 'the one before the change'
    assert asked['reads'] == 2 and asked['values'][2] == 3 and after['reads'] > 2


@mac
def test_a_restore_that_ends_late_reads_nothing_back(window, tmp_path):
    f = tmp_path / 'all.hxglobals'
    saved, changed, late, front, asked = window(a_unit(), f'save {f}', 'set 0 2 7', 'refuse -28', f'restore {f}', 'front', 'refresh')
    assert late['alert'].startswith('Not everything restored') and late['reads'] == front['reads'] == changed['reads'] + 1
    assert 'has not said' in late['status'] and asked['reads'] == front['reads'] + 1 and asked['values'][2] == 7


@mac
def test_the_window_in_front_reads_after_a_rest(window):
    """The user comes from a change in HX Edit's Preferences or at the unit: the window waits as after one of its own."""
    front, soon, read = window(a_unit(), 'touch', 'front', 'wait 0.3', 'wait 1.5')
    assert (front['reads'], soon['reads'], read['reads']) == (0, 0, 1)
    changed, = window(a_unit(), 'touch', 'front', 'set 0 2 7')[1:]                           # a click before that waits too
    assert changed['status'].endswith(' is set.') and changed['values'][2] == 7


@mac
def test_the_window_that_goes_behind_reads_nothing(window):
    """The user goes on to HX Edit's Preferences: a read still to come would meet the change made there."""
    front, back, later = window(a_unit(), 'front', 'back', 'wait 2')
    assert later['reads'] == 0


@mac
def test_the_page_is_locked_while_the_unit_takes_over_a_change(window, tmp_path):
    """An entry made meanwhile would be lost without a word; afterwards the page can be used again, also another one the user went to."""
    free, same, other = window(a_unit(), 'wait 0', 'set 0 2 7', 'turn 1', 'set 0 2 8')
    assert (free['usable'], same['usable'], other['usable']) == (4, 4, 3)
    assert other['status'] == 'Channel is set.' and len(other['values']) == 3
    refused, = window(a_unit(), 'refuse -21', 'set 0 2 7')
    assert refused['usable'] == 4
    saved = tmp_path / 'saved'
    *_, restored = window(a_unit(), f'save {saved}', 'set 0 2 7', f'restore {saved}')
    assert restored['usable'] == 4


@mac
def test_a_page_that_rests_before_a_read_can_be_used_after_it(window, tmp_path):
    """The file is refused after the pause and nothing draws the page anew."""
    saved = tmp_path / 'saved'
    window(a_unit(), f'save {saved}')
    with_one_less = a_unit()
    del with_one_less[2][136]
    *_, last = window(with_one_less, 'set 0 2 7', 'touch', 'front', f'restore {saved}')
    assert last['alert'].startswith('Nothing restored') and last['usable'] == 4


@mac
def test_a_read_by_itself_keeps_what_the_last_change_came_to(window):
    got = window(a_unit(), 'set 0 2 7', 'front', 'wait 2')
    assert got[2]['reads'] == got[0]['reads'] + 1 and got[2]['status'] == got[0]['status'] == 'Channel is set.'


@mac
def test_no_unit(window):
    got = window(a_unit(), 'off', 'set 0 2 7')
    assert all(g['status'] == 'No unit connected.' and g['values'] == [None] * 4 and not g['writes'] for g in got)


# ---- typed and picked on the page: field N is the number of item N, pick N CHOICE the pop-up button of item N. Page 0 has Pad, Trim
# (-60 to 18, 1.5 on the unit), Channel (0 to 300) and Tuning (-300 to 300)
def trim(got):
    """What the unit has as Trim, and what its field shows."""
    return dict((s, v) for store, s, _, v in unpack(got['unit']) if store == 1)[190], got['rows'][-1]


@mac
@pytest.mark.parametrize('text, value', [('-3,5', -3.5), ('-3.5', -3.5), (' 12', 12), ('-60', -60), ('18', 18), ('+.25', .25), ('1e1', 10), ('1.56', 1.56)])
@pytest.mark.parametrize('end', ['enter', 'leave'])
def test_a_number_typed_goes_to_the_unit_once(window, text, value, end):
    got = window(a_unit(), 'field 1', f'keys {text}', end, 'leave')
    assert not got[1]['writes'] and [w[:13] for w in got[2]['writes']] == ['19:8276cd00be'] and not got[3]['writes']
    assert trim(got[3]) == (struct.unpack('>f', struct.pack('>f', value))[0], f'{value:.1f}') and got[3]['status'] == 'Trim is set.'
    assert not any(g['alert'] for g in got) and got[3]['reads'] == 2
    assert trim(got[2]) == trim(got[3])                          # done with Enter already: nothing half typed is left


@mac
@pytest.mark.parametrize('text', ['18.1', '-60.1', '999', 'x', '3x', '1,2,3', '1 2', '-', ' ', '1.5', '1,50', '1.54'])
@pytest.mark.parametrize('end', ['enter', 'leave'])
def test_a_number_that_does_not_fit_or_changes_nothing_is_not_sent(window, text, end):
    """The field shows the unit's value again, as a number beyond the range or none at all is not on the unit."""
    got = window(a_unit(), 'field 1', f'keys {text}', end, 'leave')
    assert not any(g['writes'] for g in got) and trim(got[3]) == (1.5, '1.5') and got[3]['reads'] == 0


def with_low_cut():
    """Trim as a Helix Floor has Mic In Low Cut: 19.9 is Off."""
    cat = a_catalog(True)
    cat['pages'][0]['items'][1].update(min=19.899999618530273, max=400.0, default=19.899999618530273, unit='Hz', low_text='Off')
    return cat


@mac
@pytest.mark.parametrize('before, text, value, shown', [
    (19.9, '20', 20, '20'), (19.9, '82.5', 82.5, '82.5'), (100.0, 'off', 19.9, 'Off'), (100.0, ' OFF', 19.9, 'Off'), (100.0, '19,9', 19.9, 'Off'),
    (19.9, 'Off', None, 'Off'), (19.9, 'o', None, 'Off'), (19.9, '19', None, 'Off'), (100.0, 'of', None, '100'), (100.0, '401', None, '100')])
def test_a_minimum_with_a_text_is_shown_and_typed_as_it(window, before, text, value, shown):
    unit = a_unit()
    unit[1][190] = before
    first, _, got, left = window(unit, 'field 1', f'keys {text}', 'enter', 'leave', catalog=with_low_cut())
    assert first['rows'][-1] == ('Off' if before == 19.9 else '100')
    assert len(got['writes']) == (value is not None) and not left['writes'] and not got['alert']
    assert trim(left) == (pytest.approx(before if value is None else value), shown)


@mac
def test_lists_and_numbers_are_equally_wide_on_every_page(window):
    cat = with_names()
    cat['pages'][1]['items'][0]['choices'][1][1] = 'A text that is longer than any other'
    got = window(a_unit(), 'refresh', 'name 0 WWWWWWWW', 'show 1 /dev/null', 'show 2 /dev/null', catalog=cat)
    widths = [w for g in got for w in g['widths']]
    assert len(widths) == 3 + 3 + 4 + 3 and len(set(widths)) == 1 and widths[0] > 200


@mac
@pytest.mark.parametrize('item, choice, sid, value', [(0, 1, 150, True), (2, 0, 20, 0), (2, 300, 20, 300), (3, 0, 33, -300), (3, 293, 33, -7)])
def test_what_is_picked_goes_to_the_unit(window, item, choice, sid, value):
    """The choices stand in the catalog's order, which is not their value."""
    got, = window(a_unit(), f'pick {item} {choice}')
    assert len(got['writes']) == 1 and not got['alert'] and (sid, value) in [(s, v) for _, s, _, v in unpack(got['unit'])]
    assert got['values'][item] == value


@mac
@pytest.mark.parametrize('before', [(), ('pick 2 8',)], ids=['first', 'later'])
def test_a_number_half_typed_stays_while_another_setting_changes(window, before):
    """The page is drawn anew for the safety copy and after the change. A field that goes while it is typed in sends its action: the
    number was written in the middle of the other change, which then said that other settings had changed too. Later it was lost."""
    *_, picked, more, done = window(a_unit(), *before, 'field 1', 'keys -1', 'pick 2 7', 'keys 2.5', 'enter')
    assert [w[:12] for w in picked['writes']] == ['19:8276cd001'] and picked['status'] == 'Channel is set.' and not picked['alert']
    assert trim(picked) == (1.5, '-1') and picked['typing'] == [1, '-1']
    assert more['typing'] == [1, '-12.5'] and trim(done) == (-12.5, '-12.5') and len(done['writes']) == 1


@mac
def test_refresh_leaves_a_number_half_typed(window):
    """It was sent, and the page showed the value from before."""
    *_, got, done = window(a_unit(), 'field 1', 'keys 9', 'refresh', 'leave')
    assert not got['writes'] and got['typing'] == [1, '9'] and trim(done) == (9, '9.0')


@mac
def test_a_restore_leaves_a_number_half_typed(window, tmp_path):
    f = tmp_path / 'all.hxglobals'
    *_, got, done = window(a_unit(), f'save {f}', 'pick 2 7', 'field 1', 'keys 9', f'restore {f}', 'leave')
    assert [w[:12] for w in got['writes']] == ['19:8276cd001'] and not got['alert'] and got['status'].startswith('Restored: every setting')
    assert got['typing'] == [1, '9'] and trim(done) == (9, '9.0')


@mac
def test_a_field_with_the_cursor_only_takes_the_new_value(window, tmp_path):
    """The user clicked in it and typed nothing: its old text is no entry, and would undo the restore when the cursor leaves."""
    f = tmp_path / 'all.hxglobals'
    *_, got, done = window(a_unit(), f'save {f}', 'set 0 1 9', 'field 1', f'restore {f}', 'leave')
    assert got['typing'] == [1, '1.5'] and not done['writes'] and trim(done) == (1.5, '1.5')
    window(a_unit(), f'save {f}', catalog=with_names())
    *_, got, _, done = window(a_unit(), 'name 1 Jazz', 'tab 1', f'restore {f}', 'tab 9', 'settle', catalog=with_names())
    assert got['typing'] == [1, 'Inst 2'] and not done['writes'] and done['names'] == NAMES


@mac
def test_a_number_half_typed_goes_with_its_page_or_unit(window):
    *_, other, back = window(a_unit(), 'field 1', 'keys 9', 'show 1 /dev/null', 'show 0 /dev/null')
    assert not other['writes'] and not back['writes'] and trim(back) == (1.5, '1.5') and not back['typing']
    *_, off, left = window(a_unit(), 'field 1', 'keys 9', 'off', 'leave')
    assert off['rows'][-1] is None and not off['typing'] and not left['writes']


# ---- the instruments' names
NAMES = [f'Inst {n}' for n in range(1, 8)]


def with_names():
    cat = a_catalog(True)
    cat['pages'].insert(0, dict(title='Instrument', items=[
        {**packed('Active Instr.', 114, 0, 3, 0, range(7)), 'choices': [[n, t] for n, t in enumerate(NAMES)]},
        packed('Inst 1 Level', 105, 0, 4), packed('Inst 2 Level', 105, 4, 4)]))
    cat['names'] = hs._names(cat['pages'], hs.layouts()['stomp'])
    return cat


@mac
def test_the_page_says_how_long_a_name_may_be(window):
    """Once, above the names, and on no other page; the page still fits in the window."""
    names, other = window(a_unit(), 'refresh', 'show 1 /dev/null', catalog=with_names())
    assert names['labels'].count('Names: up to 8 characters') == 1 and names['fits']
    assert not any('characters' in t for t in other['labels'])


@mac
def test_the_page_shows_the_instruments_names(window):
    first, got = window(a_unit(c105=0x12), 'refresh', 'name 0 P-Bass', catalog=with_names())
    assert first['rows'] == ['Inst 6', '2', 'Inst 1', '1', 'Inst 2'] and first['names'] == NAMES and not first['writes']
    assert got['rows'] == ['Inst 6', '2', 'P-Bass', '1', 'Inst 2'] and got['names'] == ['P-Bass'] + NAMES[1:]


@mac
def test_a_name_goes_to_the_unit_and_is_read_back(window):
    """The HX Stomp keeps the names in records of the same store: that these change is no other setting's change."""
    got = window(a_unit(), 'name 5 WMWMWMWM', 'name 5 WMWMWMWM', 'name 5  A /b', 'name 5 ', catalog=with_names())
    assert got[0]['writes'] == ['2c:8105cf574d574d574d574d'] and got[0]['status'] == 'Instrument 6 is WMWMWMWM.'
    assert not got[1]['writes'] and got[2]['names'][5] in (' A /b', 'A /b') and not any(g['alert'] for g in got)
    assert got[3]['writes'] == ['2c:8105cf2020202020202020'] and got[3]['status'] == 'Instrument 6 is Inst 6.' and got[3]['names'] == NAMES


@mac
@pytest.mark.parametrize('name', ['123456789', 'Kölsch', 'a*b', 'a\tb'])
def test_a_name_the_unit_cannot_show_is_not_sent(window, name):
    got, = window(a_unit(), f'name 1 {name}', catalog=with_names())
    assert not got['writes'] and got['names'] == NAMES


@mac
def test_names_typed_one_after_the_other_all_arrive(window):
    """The unit takes a second for each and the page is drawn anew after it: what is typed meanwhile stays, and nothing half typed is sent."""
    got = window(a_unit(c105=0x12), 'refresh', 'tab 0', 'keys P-Bass', 'tab 1', 'keys Ja', 'settle', 'keys zz', 'tab 0', 'keys Fretless', 'tab 1',
                 'tab 9', 'settle', catalog=with_names())
    assert got[5]['typing'] == [1, 'Ja'] and got[5]['names'] == ['P-Bass'] + NAMES[1:]
    assert got[6]['typing'] == [1, 'Jazz'] and got[7]['typing'] == [0, 'P-Bass'] and got[-1]['typing'] == []
    assert got[-1]['names'] == ['Fretless', 'Jazz'] + NAMES[2:] and got[-1]['rows'][2:] == ['Fretless', '1', 'Jazz']
    assert [w[:4] for g in got for w in g['writes']] == ['2c:8'] * 3 and not any(g['alert'] for g in got)


@mac
def test_a_name_refused_drops_those_that_wait(window):
    got = window(a_unit(c105=0x12), 'refresh', 'refuse -21', 'tab 0', 'keys A', 'tab 1', 'keys B', 'tab 9', 'settle', catalog=with_names())
    assert got[-1]['names'] == NAMES and got[-1]['rows'][2] == 'Inst 1' and 'Instrument' not in got[-1]['status']


OFFLINE, DEVICE, LATE, START, REFUSED = -20000, -19999, -28, -116, -21      # the window's and the unit's errors


@mac
def test_names_the_unit_gives_too_late_leave_it_alone(window):
    """It may still be at the question, as after a change it never confirmed: the fixture counts one asked too early."""
    late, front, asked = window(a_unit(), f'unnamed {LATE} 1', 'refresh', 'front', 'refresh', catalog=with_names())
    assert 'has not said that it is done' in late['status'] and late['values'] == [None] * 3 and late['reads'] == front['reads'] == 1
    assert asked['names'] == NAMES and asked['status'] == 'A change is on the unit at once.'


@mac
def test_names_lost_with_the_unit_are_asked_for_again(window):
    """It went between the settings and the names. After a change the window waits for it, as it does for the settings."""
    gone, back = window(a_unit(), f'unnamed {OFFLINE} 1', 'refresh', 'refresh', catalog=with_names())
    assert gone['status'] == 'No unit connected.' and not gone['tip'] and back['names'] == NAMES
    got, = window(a_unit(), f'unnamed {OFFLINE} 1', 'set 1 0 1', catalog=with_names())
    assert got['status'] == 'No unit connected.' and not got['writes']
    got, = window(a_unit(), 'lose 3', 'set 1 0 1', catalog=with_names())
    assert got['status'] == 'Pad is set.' and got['names'] == NAMES
    got, = window(a_unit(), f'unnamed {DEVICE} 1', 'refresh', catalog=with_names())
    assert got['status'].startswith('The connected unit is not the Test')


@mac
def test_why_the_names_are_missing_is_said(window):
    """Only a unit that refuses the command has an older firmware. The settings are there either way."""
    shown, old, starting, broken, again = window(a_unit(), 'refresh', f'unnamed {REFUSED} 1', 'refresh', f'unnamed {START} 1', 'refresh',
                                                 'unnamed -5 1', 'refresh', 'refresh', catalog=with_names())
    assert not shown['tip'] and not again['tip'] and again['names'] == NAMES
    assert old['tip'] == "The unit's firmware does not give its names: it is older than this copy."
    assert 'still starting up' in starting['tip'] and 'older' not in starting['tip'] and broken['tip'].endswith('(error -5).')
    for got in (old, starting, broken):
        assert got['names'] == [] and got['rows'][2::2] == [None, None] and None not in got['values'] and got['status'].startswith('A change is')


@mac
def test_a_backup_holds_the_names(window, tmp_path):
    f, stores = tmp_path / 'all.hxglobals', a_unit(c105=3)
    got = window(stores, 'name 1 Jazz', 'name 2 x', f'save {f}', 'name 1 Other', 'name 2 ', 'name 3 New', f'restore {f}', catalog=with_names())
    assert json.loads(f.read_text())['names'] == ['Inst 1', 'Jazz', 'x'] + NAMES[3:]
    assert got[-1]['names'] == ['Inst 1', 'Jazz', 'x'] + NAMES[3:] and len(got[-1]['writes']) == 3
    assert got[-1]['status'].startswith('Restored: every setting') and not got[-1]['alert'] and 'names' not in got[-1]['status']


@mac
def test_a_backup_from_before_the_first_name_fits(window, tmp_path):
    """The HX Stomp's records of the names are floats until a name is given, then numbers."""
    f, cat = tmp_path / 'all.hxglobals', with_names()
    stores = a_unit(**{f'c{i}': 1.0 for i in range(33, 45)})
    window(stores, f'save {f}', catalog=cat)
    got, = window(a_unit(**{f'c{i}': 77 for i in range(33, 45)}, c20=9), f'restore {f}', catalog=cat)
    assert got['status'].startswith('Restored: every setting') and [w[:10] for w in got['writes']] == ['19:8276cd0']


@mac
def test_a_backup_without_names_leaves_them_and_one_with_names_says_what_it_could_not(window, tmp_path):
    plain, full = tmp_path / 'plain.hxglobals', tmp_path / 'full.hxglobals'
    window(a_unit(), f'save {plain}')
    assert 'names' not in json.loads(plain.read_text())
    got = window(a_unit(), 'name 0 Jazz', f'save {full}', f'restore {plain}', 'nameless', f'restore {full}', catalog=with_names())
    assert got[2]['names'][0] == 'Jazz' and not got[2]['writes'] and "names" not in got[2]['status']
    assert got[3]['rows'][2::2] == [None, None]
    assert got[4]['status'].endswith("The instruments' names are not as in the file.")


@mac
def test_restore_brings_back_every_setting(window, tmp_path):
    stores, f = a_unit(c105=0x3f5), tmp_path / 'all.hxglobals'
    got = window(stores, f'save {f}', 'set 0 1 9', 'set 1 0 2', 'set 0 3 5', f'restore {f}')
    assert got[-1]['unit'] == pack(stores) != got[-2]['unit']
    assert [w[:2] for w in got[-1]['writes']] == ['19'] * 3 and got[-1]['status'].startswith('Restored: every setting')


@mac
def test_restore_of_a_record_without_hxtra_values_writes_the_defaults(window, tmp_path):
    f = tmp_path / 'all.hxglobals'
    got = window(a_unit(), f'save {f}', 'set 1 2 3', f'restore {f}')
    assert (2, 114, int, 5) in unpack(got[-1]['unit']) and not got[-1]['alert'] and got[-1]['values'] == [0, 0, 0]


@mac
@pytest.mark.parametrize('held', [0.0, 0.5, -3.0, 2.0, float(ONE)])
def test_a_record_that_is_no_int_holds_no_bits(window, tmp_path, held):
    """The unit reads such a record as unset, whatever it holds (value in src/m4/virtual_settings.s, test_virtual_settings.py's
    test_get_reads_defaults_while_the_container_is_unset); only HX Edit's upload makes an int of a whole float, and that record
    is an int from then on. So the window shows the defaults, and a restore of such a file leaves the defaults on the unit."""
    got, = window(a_unit(c114=held), 'show 1 /dev/null')
    assert got['values'] == [0, 0, 0]
    f = tmp_path / 'all.hxglobals'
    f.write_text(json.dumps({'format': 'hxtra global settings 1', 'device': 'Test',
                             'settings': base64.b64encode(pack(a_unit(c114=held))).decode()}))
    got = window(a_unit(c114=5), f'restore {f}', 'show 1 /dev/null')
    assert not got[0]['writes'] and (2, 114, int, 5) in unpack(got[0]['unit']) and got[1]['values'] == [0, 0, 0]


@mac
def test_a_change_leaves_the_others_of_a_record_that_is_no_int_unset(window):
    """The unit read A and B of such a record as their defaults. A change of A does not set B to what the float would hold as bits."""
    got, = window(a_unit(c105=float(0x35)), 'set 1 0 9')
    assert (2, 105, int, 9) in unpack(got['unit']) and got['values'] == [9, 0, 0]


def backup(stores, **more):
    return json.dumps({'format': 'hxtra global settings 1', 'device': 'Test', 'settings': base64.b64encode(pack(stores)).decode(), **more})


@mac
def test_restore_takes_an_int_for_a_float_in_the_units_records_only(window, tmp_path):
    """Which records may be either comes from the catalog, also for one no setting of this build lies in."""
    f = tmp_path / 'all.hxglobals'
    f.write_text(backup(a_unit(c110=7)))
    got, = window(a_unit(c110=1.0), f'restore {f}')
    assert (2, 110, int, 7) in unpack(got['unit']) and not got['alert']
    f.write_text(backup(a_unit(c106=7)))
    got, = window(a_unit(c106=1.0), f'restore {f}')
    assert 'Setting 106' in got['alert'] and not got['writes']
    f.write_text(backup(a_unit(c105=5, c114=5, c110=7)))
    got, = window(a_unit(c105=5, c114=5, c110=1.0), f'restore {f}', floats=False)
    assert 'Setting 110' in got['alert'] and not got['writes']


@mac
def test_restore_says_the_file_is_from_another_build(window, tmp_path):
    stores, f = a_unit(c105=0x3f5), tmp_path / 'all.hxglobals'
    f.write_text(backup(stores, image='older.hxf'))
    got, = window(stores, f'restore {f}')
    assert got['status'].startswith('Restored') and got['status'].endswith('The file is from another build (older.hxf).')
    f.write_text(backup({**stores, 0: {**stores[0], 150: True}}, image='older.hxf'))
    got, = window(stores, 'refuse -21', f'restore {f}')
    assert got['alert'].endswith(': 150. The file is from another build (older.hxf).')
    for same in ({'image': 'this.hxf'}, {'image': ''}, {'image': 3}, {}):
        f.write_text(backup(stores, **same))
        got, = window(stores, f'restore {f}')
        assert got['status'].startswith('Restored') and 'another build' not in got['status']


@mac
def test_restore_takes_a_rounded_float_for_the_same(window, tmp_path):
    stores, f = a_unit(), tmp_path / 'all.hxglobals'
    stores[1][190] = 0.029996931552886963                                                   # as an HX Stomp gave them, before and after
    got = window(stores, f'save {f}')
    stores[1][190] = 0.029996871948242188
    got, = window(stores, f'restore {f}')
    assert got['status'].startswith('Restored: every setting') and not got['alert'] and not got['writes']
    stores[1][190] = 0.0301
    got, = window(stores, f'restore {f}')
    assert [w[:8] for w in got['writes']] == ['19:8276c'] and got['status'].startswith('Restored: every setting')


@mac
def test_restore_names_what_the_unit_refuses_and_sends_the_rest(window, tmp_path):
    stores, f = a_unit(c105=0x3f5), tmp_path / 'all.hxglobals'
    f.write_text(json.dumps({'format': 'hxtra global settings 1', 'device': 'Test',
                             'settings': base64.b64encode(with_value({**stores, 0: {**stores[0], 150: True}}, 2, 105, 3)).decode()}))
    got, = window(stores, 'old', f'restore {f}')
    assert got['alert'].startswith('Restored, but not all') and got['alert'].endswith(': 105') and got['values'][0] == 1


@mac
def test_restore_says_which_stores_it_does_not_write(window, tmp_path):
    """0x19 names a setting by its ID alone, which is one of stores 0 to 2. What differs in another store is not sent, so it is no
    setting the unit kept from the restore: the window names it with its store, as its ID is another setting's in stores 0 to 2."""
    stores, f = a_unit(c105=0x3f5), tmp_path / 'all.hxglobals'
    saved = {**stores, 0: {**stores[0], 150: True}, 3: {0: 1.0, 105: 9}}
    f.write_text(json.dumps({'format': 'hxtra global settings 1', 'device': 'Test', 'settings': base64.b64encode(pack(saved)).decode()}))
    got, = window(stores, f'restore {f}')
    assert len(got['writes']) == 1 and unpack(got['unit']) == unpack(pack({**saved, 3: stores[3]}))
    assert not got['alert'] and got['status'].startswith('Restored') and got['status'].endswith('Not restored: 105 in store 3.')
    got, = window(stores, 'old', 'refuse -21', f'restore {f}')                              # a setting the unit refused is still an alert
    assert got['alert'].startswith('Restored, but not all') and got['alert'].endswith(': 150. Not restored: 105 in store 3.')


@mac
def test_restore_stops_when_the_unit_goes(window, tmp_path):
    f = tmp_path / 'all.hxglobals'
    got = window(a_unit(), f'save {f}', 'set 0 0 1', 'set 0 2 7', 'refuse -28', f'restore {f}')
    assert got[-1]['alert'].startswith('Not everything restored') and len(got[-1]['writes']) == 1


@mac
def test_older_hxtra_refuses_its_own_settings(window):
    stores = a_unit(c105=0x3f5)
    got, = window(stores, 'old', 'set 1 0 9')
    assert 'A newer LoXtra' in got['status'] and got['unit'] == pack(stores) and got['values'][0] == 5


@mac
@pytest.mark.parametrize('spoilt, why', [
    (lambda s: with_value(s, 2, 15, 120), 'Setting 15'), (lambda s: with_value(s, 0, 150, 0), 'Setting 150'),
    (lambda s: pack({**s, 1: {}}), 'another number'), (lambda s: pack(s)[:-1], 'no Global Settings'), (lambda s: b'', 'no Global Settings')])
def test_restore_refuses_what_would_reset_the_unit(window, tmp_path, spoilt, why):
    f = tmp_path / 'bad.hxglobals'
    f.write_text(json.dumps({'format': 'hxtra global settings 1', 'device': 'Test', 'settings': base64.b64encode(spoilt(a_unit())).decode()}))
    got, = window(a_unit(), f'restore {f}')
    assert got['alert'].startswith('Nothing restored') and why in got['alert'] and not got['writes']


@mac
def test_restore_refuses_other_files(window, tmp_path):
    f, g = tmp_path / 'other.hxglobals', tmp_path / 'text'
    f.write_text(json.dumps({'format': 'hxtra global settings 1', 'device': 'Other', 'settings': ''}))
    g.write_text('[1]')
    got = window(a_unit(), f'restore {f}', f'restore {g}')
    assert 'another unit' in got[0]['alert'] and 'no file of this window' in got[1]['alert'] and not got[0]['writes'] + got[1]['writes']


@mac
@pytest.mark.parametrize('before, after', [
    (['Show Librarian', '-', 'Command Center'], ['Global EQ', '-', 'Minimize', 'Zoom']),     # most units
    (['Show Librarian', '-', 'Command Center'], ['-', 'Minimize', 'Zoom']),
    (['Show Librarian', '-'], ['Global EQ', '-', 'Minimize', 'Zoom']),                       # a menu bar without Command Center
    (['Show Librarian', '-', 'Minimize', 'Zoom'], [])])
def test_the_menu_item_stands_below_command_center_once(window, before, after):
    got = window(a_unit(), 'menu ' + '|'.join(before + after))[0]['menu']
    assert [t for t in got if t in before + after + ['Global Settings…']] == before + ['Global Settings…'] + after


@mac
def test_library_builds_for_both_codes(tmp_path):
    out = str(tmp_path / hs.LIBRARY)
    hs.build(out)
    assert set(subprocess.run(['lipo', '-archs', out], capture_output=True, text=True).stdout.split()) == {'arm64', 'x86_64'}


# ---------------------------------------------------------------- the load command
KNOWN = next(iter(hs.PROGRAMS))


def a_program(room=400, uuid=KNOWN):
    """A Mach-O with one segment of one section and the UUID its linker gave it, ROOM bytes behind the load commands."""
    size = 72 + 80 + 24 * bool(uuid)
    first = 32 + size + room
    seg = struct.pack('<2I16s4Q4I', 0x19, 72 + 80, b'__TEXT', 0, 4096, 0, 4096, 5, 5, 1, 0)
    sec = struct.pack('<16s16s2Q8I', b'__text', b'__TEXT', first, 8, first, 0, 0, 0, 0, 0, 0, 0)
    ident = struct.pack('<2I', 0x1b, 24) + bytes.fromhex(uuid.replace('-', '')) if uuid else b''
    return (struct.pack('<8I', 0xfeedfacf, 0x0100000c, 0, 2, 1 + bool(uuid), size, 0, 0) + seg + sec + ident).ljust(first, b'\0') + b'code' * 2


def test_load_command_is_added_once():
    data = a_program()
    new = hs.add_load(data)
    assert len(new) == len(data) and hs.add_load(new) == new and new[-8:] == b'code' * 2
    at, cmd, size = hs.loads(new)[-1]
    assert cmd == 0xc and size % 8 == 0 and new[at + 24:].split(b'\0')[0] == hs.LOAD.encode() and hs._loaded(new, 0) and not hs._loaded(data, 0)


def test_no_room_leaves_the_program():
    with pytest.raises(hs.SettingsError, match='no room'):
        hs.add_load(a_program(room=40))


def test_copy_without_a_window_says_why(tmp_path):
    """hxedit_patch: a copy whose program this does not know, or made elsewhere than on a Mac, is made without the window."""
    app = tmp_path / 'A.app'
    (app / 'Contents' / 'Resources').mkdir(parents=True)
    (app / 'Contents' / 'Resources' / 'HelixModelDefs.bin').write_bytes(b'')
    assert 'program is not here' in hxedit_patch.patch_settings(str(app), 'image.hxf') or sys.platform != 'darwin'
    win = tmp_path / 'win'
    (win / 'res').mkdir(parents=True)
    (win / 'res' / 'HelixModelDefs.bin').write_bytes(b'')
    assert 'on a Mac' in hxedit_patch.patch_settings(str(win), 'image.hxf')


@pytest.mark.parametrize('ready', [True, False])
def test_the_setup_page_brings_the_library(copy, monkeypatch, tmp_path, ready):
    """In the browser there is no compiler: the copy gets the library the page has, or is left as it was."""
    app, program, res = copy
    monkeypatch.undo()
    monkeypatch.setattr(hs, 'catalog', lambda image: a_catalog(True))
    monkeypatch.setattr(sys, 'platform', 'emscripten')
    monkeypatch.setattr(hs, 'READY', str(tmp_path / 'ready'))
    if ready:
        (tmp_path / 'ready').write_bytes(b'from the page')
    before = files(app)
    told = hxedit_patch.patch_settings(app, 'image.hxf')
    after = files(app)
    if ready:
        assert told == 'shown' and after['Contents/MacOS/' + hs.LIBRARY] == b'from the page' and hs.installed(program, res)
    else:
        assert told == 'this page comes without the library for it' and after == before


# ---------------------------------------------------------------- the window put into a copy
@pytest.fixture
def copy(tmp_path, monkeypatch):
    """(app, program, resources) of a made-up copy, with a catalog of our own and a stand-in for the compiled library."""
    app = tmp_path / 'A.app'
    res, macos = app / 'Contents' / 'Resources', app / 'Contents' / 'MacOS'
    res.mkdir(parents=True)
    macos.mkdir()
    (res / 'HelixModelDefs.bin').write_bytes(b'')
    program = hxedit_patch.program(str(app))
    with open(program, 'wb') as f:
        f.write(a_program())
    monkeypatch.setattr(hs, 'catalog', lambda image: a_catalog(True))
    monkeypatch.setattr(hs, 'build', lambda out: open(out, 'wb').write(b'library'))
    monkeypatch.setattr(sys, 'platform', 'darwin')
    return str(app), program, str(res)


def files(app):
    return {os.path.relpath(os.path.join(d, f), app): open(os.path.join(d, f), 'rb').read() for d, _, fs in os.walk(app) for f in fs}


def test_install_puts_three_files_in_and_a_second_time_changes_nothing(copy):
    app, program, res = copy
    before = files(app)
    assert not hs.installed(program, res)
    assert hxedit_patch.patch_settings(app, 'image.hxf') == 'shown' and hs.installed(program, res)
    after = files(app)
    macos = os.path.relpath(os.path.dirname(program), app)
    assert set(after) - set(before) == {os.path.join(macos, hs.LIBRARY), os.path.join('Contents', 'Resources', hs.CATALOG)}
    assert json.loads(after[os.path.join('Contents', 'Resources', hs.CATALOG)]) == a_catalog(True)
    assert after[os.path.relpath(program, app)] == hs.add_load(a_program())
    assert hxedit_patch.patch_settings(app, 'image.hxf') == 'shown' and files(app) == after


@pytest.mark.parametrize('part', ['library', 'catalog', 'command'])
def test_a_copy_that_lacks_a_part_is_named(copy, part):
    app, program, res = copy
    with open(os.path.join(res, hxedit_patch.MARKER), 'w') as f:
        json.dump({'settings': hxedit_patch.patch_settings(app, 'image.hxf')}, f)
    assert hxedit_patch.check_settings(app) == []
    if part == 'command':
        with open(program, 'wb') as f:
            f.write(a_program())
    else:
        os.remove({'library': os.path.join(os.path.dirname(program), hs.LIBRARY), 'catalog': os.path.join(res, hs.CATALOG)}[part])
    assert 'parts are missing' in hxedit_patch.check_settings(app)[0]


def spoil(monkeypatch, program, what):
    def stop(*args):
        raise hs.SettingsError('not an image of a unit this knows')
    if what == 'the image':
        monkeypatch.setattr(hs, 'catalog', stop)
    else:
        with open(program, 'wb') as f:
            f.write({'no room': a_program(room=40), 'another version': a_program(uuid='00' * 16), 'no version': a_program(uuid=None),
                     'no program': b'#!/bin/sh'}[what])


@pytest.mark.parametrize('what, why', [('the image', 'not an image'), ('no room', 'no room'), ('another version', 'HX Edit 3.82 only'),
                                       ('no version', 'HX Edit 3.82 only'), ('no program', 'not a program')])
def test_what_stops_the_window_is_said_and_changes_nothing(copy, monkeypatch, what, why):
    """The copy is made without the window, and patch says why; so does plan, which writes nothing in any case."""
    app, program, res = copy
    spoil(monkeypatch, program, what)
    before = files(app)
    assert why in hxedit_patch.patch_settings(app, 'image.hxf') and files(app) == before and not os.listdir(os.path.dirname(program))[1:]
    assert why in hxedit_patch.patch_settings(app, 'image.hxf', write=False)


@mac
def test_a_library_that_does_not_compile_is_said_and_changes_nothing(copy, monkeypatch, tmp_path):
    app, program, res = copy
    monkeypatch.undo()
    monkeypatch.setattr(hs, 'catalog', lambda image: a_catalog(True))
    monkeypatch.setattr(hs, 'SOURCE', str(tmp_path / 'broken.m'))
    (tmp_path / 'broken.m').write_text('int main( {')
    before = files(app)
    assert 'the compiler stopped' in hxedit_patch.patch_settings(app, 'image.hxf') and files(app) == before


def test_a_disk_that_fails_before_the_program_leaves_it(copy, monkeypatch):
    """The program is written last: what fails before it leaves a copy that starts, without the window."""
    app, program, res = copy
    os.mkdir(os.path.join(res, hs.CATALOG))                     # the write of the names fails
    with pytest.raises(OSError):
        hxedit_patch.patch_settings(app, 'image.hxf')
    with open(program, 'rb') as f:
        assert f.read() == a_program()
    assert not hs.installed(program, res)


# ---------------------------------------------------------------- the catalog
class TextlessUnit:
    """A unit whose menu gives no text for its I/O settings, as a Helix Floor for some. Its tags: 50 for 1, 51 for 2, 52 for 3."""
    class layout:
        tags, label_up, spare = 0x100, False, ()

    def virtual(self, sid):
        return False

    def word(self, at):
        return 0x200 if at == 0x100 else 40 + (at - 0x200) // 4

    def text(self, sid, kind, value):
        return None

    def label(self, sid):
        return 'Some\nsetting'


def parameter(*texts):
    """An entry with one parameter record at 16, its {tag, 7, string} and the strings."""
    names = [t for _, t in texts]
    data, at = b''.join(n.encode() for n in names), 0
    heads = b''
    for n in names:
        heads += struct.pack('<3I', at, 0, len(n))
        at += len(n)
    rules = b''.join(struct.pack('<3I', tag, 7, n) for n, (tag, _) in enumerate(texts))
    first = 24
    return struct.pack('<6I', 0, 0, 0, first + len(rules), len(texts), first) + rules + struct.pack('<2I', len(names), 0) + heads + data


@pytest.mark.parametrize('kind, low, high, texts, want', [
    (hs.INT, 1, 3, [(50, 'One'), (51, 'Two'), (52, 'Three'), (hs.KIND, 'list')], {'choices': [[1, 'One'], [2, 'Two'], [3, 'Three']]}),
    (hs.INT, 1, 3, [(hs.KIND, 'list'), (52, 'Three'), (50, 'One')], {'choices': [[1, 'One'], [3, 'Three']]}),
    (hs.INT, 1, 2, [(hs.KIND, 'list')], {'choices': [[1, '1'], [2, '2']], 'untold': True}),
    (hs.FLOAT, 19.9, 400.0, [(hs.KIND, 'hz'), (hs.LOWEST, 'Off')], {'unit': 'Hz', 'low_text': 'Off'}),
    (hs.FLOAT, -60.0, 18.0, [(hs.KIND, 'db')], {'unit': 'dB'}),
    (hs.FLOAT, 0.0, 1.0, [], {'unit': '', 'untold': True})])
def test_texts_from_the_parameters_record(kind, low, high, texts, want):
    got = hs._item(TextlessUnit(), 160, {160: (kind, low, high, low, 16)}, parameter(*texts))
    assert {k: got[k] for k in ('choices', 'unit', 'low_text', 'untold') if k in got} == want and got['default'] == low


def test_stored_number_of_the_default():
    def stored(reads, default):
        return hs._stored({'reads': reads, 'default': default}, default)
    assert stored([0, 1, 2, 0], 0) == 0
    assert stored([5, 4, 7, 6, 1, 0, 5, 5], 5) == 0                      # XORed with the default
    assert stored([2, 2, 0, 1, 2, 3, 2, 2], 2) == 4                      # two added; 0, 1, 6, 7 are out of range
    assert stored([1, 0], 1) == 0


def _names(cat):
    return {i['name'] for p in cat['pages'] for i in p['items']}


def check_catalog(cat):
    """What the window relies on, for any image: each setting once, a text for each value, bits that no two settings share."""
    items = [i for p in cat['pages'] for i in p['items']]
    ids = [i['id'] for i in items if i['id']]
    assert len(items) > 30 and len(set(ids)) == len(ids) and all(p['title'] and p['items'] for p in cat['pages'])
    assert not cat['floats'] or {int(c) for c in cat['containers']} <= set(cat['float_or_int'])
    used = {}
    for i in items:
        assert i['name'] and i['type'] in ('bool', 'int', 'float') and i['min'] <= i['default'] <= i['max']
        assert (i['type'] == 'float') == ('choices' not in i)
        assert 'untold' not in i, f'{i["name"]}: no text of the unit'
        if 'field' in i:
            cid, first, bits = i['field']
            assert used.get(cid, 0) & (mask := ((1 << bits) - 1) << first) == 0, i['name']
            used[cid] = used.get(cid, 0) | mask
            values = [v for v, _ in i['choices']]
            assert [i['reads'][s] for s in i['stores']] == values and i['default'] in values and len(i['reads']) == 1 << bits
            assert i['reads'][cat['containers'][str(cid)] >> first & (1 << bits) - 1] == i['default']
        elif i['type'] != 'float':
            assert len(i['choices']) > 1 and all(t for _, t in i['choices']), i['name']
    return items


OWN_PAGE = {'tuner.activate', 'tuner.lock', 'tuner.notes', 'preset_color.this'}     # on the tuner's page and the preset's, not the menu
XL_ONLY = {'long_press.fs6_hold', 'long_press.fs7_hold', 'long_press.fs8_hold'}


def built_catalog(unit):
    """(the catalog of the stock menu with every setting this tree has for the unit, the settings by setting_ids' name)."""
    import features
    import firmware
    import patch_menu as pm
    entry = {'stomp': firmware.stock_entry, 'xl': firmware.stock_xl_entry}[unit]
    kind = {'stomp': 'SETTINGS', 'xl': 'XL_SETTINGS'}[unit]
    mods = [m for m in features.load() if getattr(m, kind, ())]
    env = {flag: '1' for m in mods for flag in features.flags(m)}
    if unit == 'stomp':
        e0 = firmware.built_e0(env)
    else:
        e0 = pm.menu_entries(entry, None, env, None, layout=pm.XL_MENU)[0][0]
    return hs.catalog_of(bytes(e0), bytes(entry(3)), hs.layouts()[unit]), \
        {f'{features.name(m)}.{s.key}': s for m in mods for s in getattr(m, kind)}


@pytest.mark.firmware
@pytest.mark.parametrize('unit', ['stomp', 'xl'])
def test_catalog_of_a_menu_with_every_setting(unit):
    """Built here, so it runs wherever the stock file is: the bits found by trying are those of setting_ids, and each setting the
    features add to the menu is there with its choices and its default."""
    cat, settings = built_catalog(unit)
    items = [i for i in check_catalog(cat) if 'field' in i]
    ids = {vid: name for vid, _, _, _, name, _ in setting_ids.VIRTUAL if name}
    assert {ids[i['id']] for i in items if i['id']} == {n for n in settings if n in ids.values()} - OWN_PAGE - (XL_ONLY if unit == 'stomp' else set())
    want = setting_ids.packing()
    for i in items:
        if i['id']:
            setting = settings[ids[i['id']]]
            assert tuple(i['field']) == tuple(want[i['id']]), i['name']
            assert i['default'] == setting.default, i['name']
            assert i['choices'] == [[n, v.decode()] for n, v in enumerate(setting.values) if v is not None], i['name']
    assert all(i['ours'] for i in items)                                 # a field is a virtual setting or a packed one
    assert not any(i.get('ours') for i in check_catalog(cat) if 'field' not in i)
    levels = {i['name']: tuple(i['field']) for i in items if not i['id']}
    assert levels == ({f'Inst {name[-1]} Level': (cid, bit, bits) for cid, bit, bits, name, _ in setting_ids.FIELDS} if unit == 'stomp' else {})


@pytest.mark.firmware
def test_catalog_of_images():
    """The same for the images of HXTRA_TEST_IMAGES, the Floor's among them, which this tree does not build here."""
    if not IMAGES:
        pytest.skip('HXTRA_TEST_IMAGES is not set')
    want, seen, stomps = setting_ids.packing(), 0, 0
    for path in IMAGES:
        cat = hs.catalog(path)
        items = check_catalog(cat)
        if cat['floats']:
            stomps += 1
            for i in items:
                if 'field' in i and i['id']:
                    assert tuple(i['field']) == tuple(want[i['id']]), i['name']
                    seen += 1
            if 'Inst 1 Level' in _names(cat):
                assert {f'Inst {n} Level' for n in range(1, 8)} <= _names(cat)
    assert seen or not stomps


@pytest.mark.firmware
def test_catalog_of_stock():
    path = os.environ.get('HX_STOMP_HXF')
    if not path:
        pytest.skip('HX_STOMP_HXF is not set')
    cat = hs.catalog(path)
    assert not [i for i in check_catalog(cat) if 'field' in i or i.get('ours')] and cat['device'] == 'HX Stomp' and cat['containers'] == {}


LEVELS = [f'Inst {n} Level' for n in range(1, 8)]


@pytest.mark.parametrize('unit', ['stomp', 'floor'])
def test_the_names_command_is_found_in_its_code(unit, m4emu):
    import features
    import patch_floor_inst_level
    import usb_commands
    from features import inst_level as il
    if unit == 'floor':
        code = patch_floor_inst_level.assemble()[0]
    else:
        code = m4emu.assemble(il.NAMES_MODULE, features.load(), setting_ids.by_name(), inc={'usb.inc': usb_commands.inc('inst_level'),
                                                           'inst_names.inc': il.names_inc(0, 0, 0, 0, 0)})[0]
    assert len(hs.NAMES_CODE.findall(b'\x07' * 9 + code + b'\x07' * 9)) == 1


def test_floor_spare_settings_are_the_menus():
    import patch_floor_menu
    assert hs.FLOOR.spare == patch_floor_menu.SPARE


def test_packed_settings_are_loxtras():
    assert hs._packed('Inst 1 Level', 120, 0, 6, 1, [[v, str(v)] for v in range(-30, 31)])['ours']


def test_floor_instruments_stand_where_their_records_do():
    rest = [item(sid, f'S{sid}', 'int', 0, 3, 0) for sid in (1, 233)]
    records = [item(63, 'Active Instr.', 'int', 0, 3, 0), item(120, 'Instr. Level', 'int', 0, 3, 0)]
    assert [i['name'] for i in hs._floor_instruments([rest[0], *records, rest[1]])] == ['S1', 'Active Instrument', *LEVELS, 'S233']
    assert hs._floor_instruments(rest) == rest


@pytest.mark.firmware
@pytest.mark.parametrize('unit, names', [('stomp', ['Active Instr.', *LEVELS, 'Auto-Gain Dist Mix']),
                                         ('floor', ['Active Instrument', *LEVELS, 'Dist Mix Auto-Gain'])])
def test_instrument_page_in_the_units_order(unit, names):
    """The window's page with the instruments, from a menu built here with every setting: the unit has Auto-Gain last."""
    if unit == 'stomp':
        import features
        import firmware
        env = {flag: '1' for m in features.load() if getattr(m, 'SETTINGS', ()) for flag in features.flags(m)}
        e0, params = firmware.built_e0(env), firmware.stock_entry(3)
    else:
        import floor_images
        import kit_patch_amp
        e0 = floor_images.entry0('stock', floor_images.every('stock'))
        params = kit_patch_amp.get_entry_swapped(floor_images.base('stock'), hs.FLOOR.params)
    cat = hs.catalog_of(bytes(e0), bytes(params), hs.layouts()[unit])
    check_catalog(cat)
    page, = [p for p in cat['pages'] if any(i['name'] == LEVELS[0] for i in p['items'])]
    assert [i['name'] for i in page['items']] == names
    assert cat['names'] == {'command': 0x2c, 'count': 7, 'characters': hs.NAME_CHARACTERS, 'records': list(range(33, 45)) if unit == 'stomp' else []}
    assert [i.get('instrument') for i in page['items']] == [None, *range(7), None] and page['items'][0]['instruments']


@pytest.mark.firmware
def test_load_command_in_hx_edit():
    app = os.environ.get('HX_EDIT_APP')
    if not app:
        pytest.skip('HX_EDIT_APP is not set')
    import hxedit_globals
    import hxedit_rows
    import hxedit_snaps
    with open(hxedit_patch.program(app), 'rb') as f:
        data = f.read()
    hs.known(data)
    new = hs.add_load(data)
    hs.known(new)
    slices = hxedit_globals._slices(new)
    assert set(slices) == {'arm64', 'x86_64'} and all(hs._loaded(new, s) for s, _, _ in slices.values())
    assert hxedit_globals.state(new) == hxedit_globals.state(data)
    assert hxedit_rows.patch(new)[2] == hxedit_rows.patch(data)[2]
    assert hxedit_snaps.state(new) == hxedit_snaps.state(data)     # the load command leaves room for the snapshots' code
