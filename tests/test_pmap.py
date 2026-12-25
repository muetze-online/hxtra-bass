"""tools/sharc/pmap.py: the map ops it evaluates, and what it reads from the stock file (docs/research/sharc/model-blobs.md)."""
import functools
import json
import math
import os
import struct

import pytest

import pmap


def knob(slot):
    return {'knob': 1, 'slot': slot}


def node(op, ins, data=None, table=None):
    e = {'op': hex(op), 'ins': {str(k): v for k, v in ins.items()}}
    if data is not None:
        e['data'] = data
    if table is not None:
        e['table'] = table
    return e


def test_curve_is_linear_between_its_nine_points():
    e = node(0x3, {0: knob(1)}, table=[0, 1, 2, 3, 4, 5, 6, 7, 16])
    assert pmap.evaluate(e, {1: 0.0}) == 0
    assert pmap.evaluate(e, {1: 0.5}) == 4
    assert pmap.evaluate(e, {1: 15 / 16}) == pytest.approx(11.5)
    assert pmap.evaluate(e, {1: 2.0}) == 16          # clamped to 0..1


def test_arithmetic_hot_variant_keeps_port_1_in_its_one_data_word():
    assert pmap.evaluate(node(0x14, {0: knob(1)}, data=[0, -1.0]), {1: 3.0}) == 2.0    # a + b
    assert pmap.evaluate(node(0x1d, {0: knob(1)}, data=[2.0]), {1: 3.0}) == 6.0        # hot a * b


def test_selects_and_conversions():
    sel = node(0x36, {0: knob(1)}, data=[10, 20, 30, 40])
    assert [pmap.evaluate(sel, {1: v}) for v in (0, 1, 3, 9)] == [10, 20, 40, 40]
    assert pmap.evaluate(node(0x27, {0: knob(1)}), {1: -20.0}) == pytest.approx(0.1)
    assert pmap.evaluate(node(0x27, {0: knob(1)}), {1: -120.0}) == 0.0
    assert pmap.evaluate(node(0x28, {0: knob(1)}), {1: 0.0}) == -120.0
    assert [pmap.evaluate(node(0x4e, {0: knob(1)}), {1: v}) for v in (0, 1, 2)] == [1, 0, 0]   # NOT


def test_an_op_it_does_not_model_gives_none():
    assert pmap.evaluate(node(0x17, {0: knob(1)}), {1: 0.5}) is None


def test_a_select_clamps_its_index_at_both_ends():
    for op, n in ((0x35, 4), (0x36, 4), (0x37, 8), (0x38, 8)):
        sel = node(op, {0: knob(1)}, data=[10 * (k + 1) for k in range(n)])
        assert [pmap.evaluate(sel, {1: v}) for v in (-2, -1, 0, n - 1, n)] == [10, 10, 10, 10 * n, 10 * n], hex(op)


def test_two_way_select_division_by_zero_and_the_two_knob_table():
    sel = node(0x2a, {0: knob(1)}, data=[5, 7])
    assert [pmap.evaluate(sel, {1: v}) for v in (0, 1)] == [5, 7]
    assert pmap.evaluate(node(0x46, {0: knob(1)}, data=[0.0]), {1: 1.0}) is None
    t = node(0x6, {0: knob(1), 1: knob(2)}, table=[0, 1, 2, 10, 11, 12, 20, 21, 22])     # x + 10 y
    assert pmap.evaluate(t, {1: 0.25, 2: 0.75}) == pytest.approx(0.5 + 15)


def word(x):
    """A float's or an integer's 32-bit word."""
    return struct.unpack('<I', struct.pack('<f' if isinstance(x, float) else '<i', x))[0]


def test_a_word_is_read_as_a_float_or_a_signed_integer():
    for x in (0.25, -14.0, 1e-6, -1e-6, -1e-9, 1.2e-10, 20100.0):
        v = pmap.fv(word(x))
        assert isinstance(v, float) and v == pytest.approx(x, rel=1e-6), x
    assert pmap.fv(0x80000000) == 0 and isinstance(pmap.fv(0x80000000), float)           # -0.0
    for n in (0, 1, 3, 201, 0x6000d7, -1, -12):
        v = pmap.fv(word(n))
        assert isinstance(v, int) and v == n


def param(slot, name, typ, lo, hi, dflt, **labels):
    """An Entry 3 parameter as kit_patch_amp reads it: every word a float, an integer knob's too."""
    f = lambda x: struct.unpack('<f', struct.pack('<I', word(x)))[0]
    return {'slot': slot, 'name': name, 'displayName': '', 'type': typ, 'min': f(lo), 'max': f(hi), 'default': f(dflt),
            'meta': {k.replace('m', '-').lstrip('_'): v for k, v in labels.items()}}


class MadeUp:
    """One made-up model without a firmware file: a composite with one member of type 0x80, and a map of
    `nodes`, id -> (op, data words, table words, {port: source id}); op 'in' is the input of slot = data,
    op 1 writes pid = data of the member. inits: pid -> word, the blob's init records of the member."""

    def __init__(self, nodes, params, inits=None):
        b = [0] * 12
        def put(words):
            b.extend(words)
            return len(b) - len(words)
        path = put([1, 1])
        kid = put([1, 0xffffffff, 0, 0])
        b[2] = put([0, 0x600001, kid, 1])
        vals = [(pid, put([0, w])) for pid, w in (inits or {}).items()]
        b[10] = put([x for pid, off in vals for x in (path, pid, off, 1)])
        b[11] = len(vals)
        pm, A, B, C, D = [0] * 24, [], [], [], []
        def pput(words):
            pm.extend(words)
            return len(pm) - len(words)
        for i, (op, data, table, src) in nodes.items():
            words = [] if op == 'in' else [path, data, 1] if op == 1 else data
            A += [pput(words), 0, i, 0 if op == 'in' else op, 0, 0, len(words), len(words), int(op == 'in'), 0]
            if table:
                B += [pput(table), 0, i, 0, len(table), 0]
            if op == 'in':
                D += [i, 0, data, 0]
            C += [x for port, s in src.items() for x in (s, i, 0, port)]
        for k, (t, size) in enumerate(((A, 10), (B, 6), (C, 4), (D, 4), ([], 4), ([0] * 8, 8))):
            pm[2 * k], pm[18 + k] = pput(t), len(t) // size
        b[6], b[7] = len(b), len(pm)
        self.b = b + pm
        self.m = {'name': 'MadeUp', 'displayName': 'Made Up', 'model_id': 1, 'blob_index': 1, 'params': params}

    def blob(self, i):
        return self.b

    def comp(self, cid):
        return {'members': [{'type_id': 0x80, 'flags': 0, 'init_params': [], 'in_off': 0, 'n_in': 0, 'out_off': 0, 'n_out': 0}]}

    b0 = ()

    def report(self):
        return pmap.model_report(self, self.m)


def test_switches_and_lists_keep_their_integer_default_and_range():
    # Entry 3 holds them as integers; read as floats they are denormals (0.0 once rounded) or, below 0, NaN
    r = MadeUp({}, [param(0, 'Switch', 1, 0, 0, 1), param(1, 'List', 2, 1, 8, 4), param(2, 'Pitch', 2, -24, 24, -12),
                    param(3, 'Gain', 3, 0.0, 1.0, 0.3)]).report()
    got = [(p['min'], p['max'], p['default']) for p in r['params']]
    assert got == [(0, 0, 1), (1, 8, 4), (-24, 24, -12), (0.0, 1.0, 0.3)]
    assert all(isinstance(v, int) for row in got[:3] for v in row)


def test_a_sweep_holds_the_other_switches_and_lists_at_their_defaults():
    # pid 1 = Gain + (Switch ? 100 : 0) + the list's entry of 10, 20, 30, 40
    nodes = {1: ('in', 0, [], {}), 2: ('in', 1, [], {}), 3: ('in', 2, [], {}),
             4: (0x2a, [word(0.0), word(100.0)], [], {0: 1}), 5: (0x36, [word(x) for x in (10.0, 20.0, 30.0, 40.0)], [], {0: 2}),
             6: (0x14, [], [], {0: 4, 1: 5}), 7: (0x14, [], [], {0: 6, 1: 3}), 8: (1, 1, [], {0: 7})}
    r = MadeUp(nodes, [param(0, 'Switch', 1, 0, 0, 1), param(1, 'List', 2, 0, 3, 2), param(2, 'Gain', 3, 0.0, 1.0, 0.5)]).report()
    s = {k['knob']: k['writes'][0]['values'] for k in pmap.sweep(r)}
    assert s['Gain'] == [130.0, 130.25, 130.5, 130.75, 131.0]
    assert s['Switch'] == [30.5, 130.5]
    assert s['List'] == [110.5, 120.5, 130.5, 140.5]


def positions(*a, **labels):
    return pmap.sweep(MadeUp({}, [param(0, 'List', 2, *a, **labels)]).report())[0]['positions']


def test_a_list_is_swept_over_its_range():
    assert positions(1, 8, 4) == list(range(1, 9))                                       # no labels
    assert positions(0, 1, 0) == [0, 1]
    assert positions(-2, 1, 0, m2='a', m1='b', _0='c', _1='d') == [-2, -1, 0, 1]          # labelled below 0
    assert positions(0, 1, 1, _0='Normal', _1='Higher', _2='Mid') == [0, 1]              # a label the range leaves out
    assert positions(0, 2400, 1200) == [0, 600, 1200, 1800, 2400]                        # too long to list: the five steps


def test_a_list_keeps_its_labels_below_zero():
    r = MadeUp({}, [param(0, 'Shift', 2, -1, 0, 0, m1='-1 oct', _0='0')]).report()
    assert r['params'][0]['list'] == {'-1': '-1 oct', '0': '0'}


def test_tables_and_init_records_are_read_like_data_words():
    nodes = {1: ('in', 0, [], {}), 2: (0x3, [], [word(x) for x in (-1e-9, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0)], {0: 1}),
             3: (1, 1, [], {0: 2})}
    r = MadeUp(nodes, [param(0, 'Gain', 3, 0.0, 1.0, 0.5)], inits={2: word(-1), 3: 0x80000000}).report()
    assert pmap.sweep(r)[0]['writes'][0]['values'] == [0.0, 0.0, 0.0, 0.0, 1.0]
    assert r['chain'][0]['init'] == {2: -1, 3: 0.0}


def test_no_model_and_no_category_is_an_error(capsys):
    with pytest.raises(SystemExit) as e:
        pmap.main(['--hxf', 'unused.hxf'])
    assert e.value.code == 2 and 'MODEL' in capsys.readouterr().err


@functools.lru_cache(maxsize=None)
def firmware():
    path = os.environ.get('HX_STOMP_HXF')
    if not path:
        pytest.skip('HX_STOMP_HXF is not set')
    return pmap.Firmware(path)


def sweep_of(name):
    fw = firmware()
    r = pmap.model_report(fw, pmap.kp.find_model(fw.e3, name))
    return {(k['knob'], tuple(w['path']), w['pid']): w['values'] for k in pmap.sweep(r) for w in k['writes']}


@pytest.mark.firmware
def test_teemah_knobs_reach_their_members():
    # docs/research/sharc/cores/teemah.md, "Parameter map and blob init"
    s = sweep_of('Teemah')
    assert s[('Level', (6,), 1)] == [-60.0, -21.0, -6.0, 3.0, 9.0]
    assert s[('TrebleCut', (4,), 2)] == [10610.0, 4775.0, 1600.0, 671.0, 309.0]
    assert s[('Gain', (3, 6), 1)][0] == 0.0 and s[('Gain', (3, 6), 1)][-1] == 48.75   # through the drive's nested map
    assert s[('Clipping', (3, 7), 3)] == [-11.1, -11.1, -17.4]    # Clipping == 2 ? -17.4 : -11.1
    assert s[('Clipping', (3, 7), 5)] == [-17.4, -11.1, -17.4]    # NOT (Clipping == 1) ? -17.4 : -11.1


@pytest.mark.firmware
def test_every_mono_distortion_and_eq_resolves():
    # model_report asserts one nested map (non-zero table F row) per composite member with a node-tree entry
    fw = firmware()
    ms = [m for m in fw.e3['models'] if m['meta'].get('category') in ('distortion', 'eq')
          and m['meta'].get('subcategory') == 'mono']
    assert len(ms) == 69
    for m in ms:
        pmap.model_report(fw, m)


@pytest.mark.firmware
def test_every_effect_model_resolves_and_sweeps():
    # every category, not only the distortions and EQs the notes were written from
    fw = firmware()
    ms = [m for m in fw.e3['models'] if m['meta'].get('category')]
    assert len(ms) == 830
    for m in ms:
        r = pmap.model_report(fw, m)
        for p in r['params']:
            assert all(math.isfinite(p[k]) for k in ('min', 'max', 'default')), (m['name'], p)
            assert p['type'] == 1 or p['min'] <= p['default'] <= p['max'], (m['name'], p)     # a switch has no range
        for k in pmap.sweep(r):
            for w in k['writes']:
                assert all(v is None or abs(v) < 1e8 for v in w['values']), (m['name'], k['knob'], w)
        json.dumps(r, allow_nan=False)


@pytest.mark.firmware
def test_a_knob_is_swept_with_the_switches_and_lists_at_their_stock_defaults():
    assert sweep_of('Sweep Echo')[('Resonance', (14,), 2)] == pytest.approx([-6.02, -3.01, 1.94, 7.96, 13.98], abs=0.01)
    fw = firmware()
    def defaults(name):
        r = pmap.model_report(fw, pmap.kp.find_model(fw.e3, name))
        return {p['disp']: p['default'] for p in r['params'] if p['type'] in (1, 2)}
    kwb = defaults('KWB')
    assert (kwb['Push Diode'], kwb['Pull Diode']) == (1, 3)
    assert defaults('Bronze Master')['Tone'] == 4


@pytest.mark.firmware
def test_a_list_is_swept_over_the_range_entry_3_gives_it():
    fw = firmware()
    def pos(name, knob):
        r = pmap.model_report(fw, pmap.kp.find_model(fw.e3, name))
        return next(k['positions'] for k in pmap.sweep(r) if k['knob'] == knob)
    assert pos('Bronze Master', 'Tone') == list(range(1, 9))
    assert min(sweep_of('Bronze Master')[('Tone', (8,), 2)]) >= 20.0      # a frequency at every position, no index -1


@pytest.mark.firmware
def test_a_composite_member_with_no_node_tree_entry_has_no_nested_map():
    # Simple Delay's 0x6000d7 (member 8) is written by nothing and runs on its init values
    s = sweep_of('Simple Delay')
    assert s[('Feedback', (4,), 2)] == [-120.0, -18.0, -12.0, -6.0, 0.0]
    assert s[('Mix', (10,), 1)] == [0.0, 0.0, 0.0, -12.0, -120.0]
    assert s[('Mix', (10,), 2)] == [-120.0, -12.0, 0.0, 0.0, 0.0]
    assert not any(p[:1] == (8,) for _, p, _ in s)


@pytest.mark.firmware
def test_a_blob_that_is_not_a_model_blob_is_refused():
    fw = firmware()
    for name in ('HelixStomp_App', 'HD2_AppTuner'):
        m = next(m for m in fw.e3['models'] if m['name'] == name)
        with pytest.raises(ValueError, match='not a model blob'):
            pmap.model_report(fw, m)


@pytest.mark.firmware
def test_nested_maps_pair_with_table_f_rows_in_tree_order():
    # 1x12 Blue Bell: member 23 comes before member 20 in the node tree, so table F's first filled
    # row is 23's map. Distance (slot 1) writes [20] pid 1, Early Reflections (slot 4) [23] pid 1;
    # paired in member order instead, Early Reflections would drive the filters inside [20].
    fw = firmware()
    m = next(m for m in fw.e3['models'] if m['name'] == 'HD2_Cab1x12BlueBell')
    r = pmap.model_report(fw, m)
    inside_20 = {k['knob'] for k in pmap.sweep(r) for w in k['writes'] if w['path'][:1] == [20]}
    assert inside_20 == {'Distance'}


@pytest.mark.firmware
def test_a_small_float_data_word_is_read_as_a_float():
    # Volume Pedal: Position -> max(x, 1e-6) -> op 0x28 (linear -> dB) -> 0x80 gain. float32(1e-6) is
    # just under 1e-6; read as an integer it gave 179 dB at every position.
    s = sweep_of('Volume Pedal')
    assert s[('Position', (2,), 1)] == pytest.approx([-120.0, -12.0412, -6.0206, -2.4988, 0.0], abs=1e-3)
    # Industrial Fuzz: max(x, -1e-6) before a min(.., 0.251); read as an integer it gave -0.169 at Compress 0
    assert sweep_of('Industrial Fuzz')[('Compress', (21,), 2)][0] == pytest.approx(0.0422, abs=1e-4)
