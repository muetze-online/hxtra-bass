"""Tests of hxedit_patch on a small made-up catalog in HX Edit's file formats (no Line 6 data)."""
import ast
import json
import os
import plistlib
import re
import shlex
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import msgpack
import pytest

import hxedit_patch as hp
import hxedit_rows as hr


def f32(x):
    return struct.unpack('<f', struct.pack('<f', x))[0]


def ibits(n):
    """An int or bool knob's value as Entry 3 keeps it: the bits of a float32."""
    return struct.unpack('<f', struct.pack('<I', n))[0]


def knob(name, t=3, lo=0.0, hi=1.0, de=0.5, **meta):
    if t in (1, 2):
        lo, hi, de = ibits(int(lo)), ibits(int(hi)), ibits(int(de))
    return {'name': name, 'type': t, 'slot': 0, 'min': f32(lo), 'max': f32(hi), 'default': f32(de),
            'displayName': meta.get('displayName', ''), 'meta': meta}


def model(name, params, sidx=1):
    return {'name': name, 'model_id': sidx, 'words': [0, 0, sidx], 'params': params}


DB = dict(displayType='db')
HZ = dict(displayType='hz', valueMinString='Off')
FX = {'displayType': 'list', '0': 'Full', '1': 'Xover', 'displayName': 'Mode'}
GAIN = lambda: knob('Gain', displayType='knob')
LEVEL = lambda: knob('Level', lo=-60, hi=6, de=0, **DB)

STOCK = [
    model('HD2_FooMono', [GAIN(), LEVEL()]),
    model('HD2_FooStereo', [GAIN(), LEVEL()]),
    model('HD2_BarMono', [GAIN(), knob('Smart', de=0.5)]),
    model('HD2_BazMono', [GAIN()]),
    model('HD2_BazStereo', [GAIN()]),
    model('HD2_QuxMono', [GAIN()]),
]
NEW = lambda: [knob('Frequency', lo=19.9, hi=1000, de=19.9, **HZ), knob('Wet Level', lo=-60, hi=9, de=0, **DB),
               knob('Mode', t=2, lo=0, hi=1, de=0, **FX)]
IMAGE = [
    model('HD2_FooMono', [GAIN(), LEVEL()] + NEW()),         # extended, mono only
    model('HD2_FooStereo', [GAIN(), LEVEL()]),
    model('HD2_BarMono', [GAIN()] + NEW() + [knob('Smart', de=0.5)]),   # new knobs before a hidden last one
    model('HD2_BazMono', [GAIN()]),
    model('HD2_BazStereo', [GAIN(), knob('Gate', t=1, lo=0, hi=0, de=0, false='Off', true='On')]),  # stereo only; Entry 3 keeps an on/off knob's max as 0
    model('HD2_QuxMono', [GAIN(), knob('Level', lo=-60, hi=6, de=0, **DB)]),  # name clash with HX Edit's knob
    model('HD2_NewOne', [GAIN()]),
]

SYM = [('HD2_FooMono', ['Gain', 'Level']), ('HD2_FooStereo', ['Gain', 'Level']), ('HD2_BarMono', ['Gain', 'Smart']),
       ('HD2_BazMono', ['Gain']), ('HD2_BazStereo', ['Gain']), ('HD2_QuxMono', ['Gain_X']), ('HD2_Other', ['A'])]


PAD_LABELS, REQUIRE_STOCK = hp.pad_labels, hp.require_stock           # fake_firmware replaces them
DEVICE_NAME = hp.device_name                                          # this one too


def z(s):
    return s.encode() + b'\0'


def zd(d):
    return {z(k): (z(v) if isinstance(v, str) else v) for k, v in d.items()}


def pdef(sid, name, dt, lo=0.0, hi=1.0, de=0.5, vt=1):
    return zd({'name': name, 'min': lo, 'valueType': vt, 'symbolicID': sid, 'displayType': dt, 'default': de, 'max': hi})


EN = zd({'symbolicID': '@enabled', 'name': 'Enabled', 'valueType': 2, 'max': True, 'default': True, 'min': False})
DEFS = [
    zd({'name': 'Foo', 'symbolicID': 'HD2_Foo', 'load': 1.5}) | {z('params'): [
        pdef('Gain', 'Gain', 'generic_knob'), pdef('Level', 'Level', 'volume', -60.0, 6.0, 0.0), EN]},
    zd({'name': 'Bar', 'symbolicID': 'HD2_Bar'}) | {z('params'): [pdef('Gain', 'Gain', 'generic_knob'), EN]},
    zd({'name': 'Baz', 'symbolicID': 'HD2_Baz'}) | {z('params'): [pdef('Gain', 'Gain', 'generic_knob'), EN]},
    zd({'name': 'Qux', 'symbolicID': 'HD2_Qux'}) | {z('params'): [pdef('Gain_X', 'Gain', 'generic_knob'),
                                                                  pdef('Level', 'Level', 'volume'), EN]},
]
CAT = {'categories': [{'name': 'Distortion', 'subcategories': [
    {'name': 'Mono', 'models': [{'id': 'HD2_Foo', 'name': 'Foo', 'image': 'f.png', 'params': [{'Gain': None}, {'Level': 'Lvl'}]},
                                {'id': 'HD2_Bar', 'name': 'Bar', 'image': 'b.png', 'params': [{'Gain': None}]},
                                {'id': 'HD2_Baz', 'name': 'Baz', 'image': 'z.png', 'params': [{'Gain': None}]}]},
    {'name': 'Stereo', 'models': [{'id': 'HD2_Foo', 'name': 'Foo', 'image': 'f.png', 'params': [{'Gain': None}, {'Level': 'Lvl'}]},
                                  {'id': 'HD2_Baz', 'name': 'Baz', 'image': 'z.png', 'params': [{'Gain': None}]}]}]}]}
CONTROLS = {'generic_knob': {'format': '%.1f'}, 'volume': {'format': '%+.1f'},
            'mod_low_cut': {'format': [{'lowerBound': 0.0, 'upperBound': 20.0, 'format': 'Off'}]},
            'off_on': {'isDiscrete': True, 'controlType': 'segmented', 'format': ['Off', 'On']}}


def sym_text(entries):
    return '[\n' + ',\n'.join('\t{\n\t\t"symbol": %s,\n\t\t"parameters": [ %s ]\n\t}' % (
        json.dumps(s), ', '.join(json.dumps(n) for n in p)) for s, p in entries) + '\n]\n'


def cat_json_text(cat):
    """HX_ModelCatalog.json in HX Edit's layout: one { "knob": label } per line."""
    def model_text(m, ind):
        if 'params' not in m:                       # a stub: shows the entry of another subcategory
            return ind + '{ ' + ', '.join(f'{json.dumps(k)}: {json.dumps(v)}' for k, v in m.items()) + ' }'
        params = ',\n'.join(ind + '    { %s: %s }' % (json.dumps(k), json.dumps(v)) for e in m['params'] for k, v in e.items())
        return (ind + '{\n' + ind + '  "id": %s,\n' % json.dumps(m['id']) + ind + '  "name": %s,\n' % json.dumps(m['name'])
                + ind + '  "image": %s,\n' % json.dumps(m['image']) + ind + '  "params": [\n' + params + '\n'
                + ind + '  ]\n' + ind + '}')
    out = '{\n  "categories": [\n'
    cats = []
    for c in cat['categories']:
        subs = ',\n'.join('        {\n          "name": %s,\n%s          "models": [\n%s\n          ]\n        }' % (
            json.dumps(s['name']), '          "id": %d,\n' % s['id'] if 'id' in s else '',
            ',\n'.join(model_text(m, '            ') for m in s['models'])) for s in c['subcategories'])
        cats.append('    {\n      "name": %s,\n      "subcategories": [\n%s\n      ]\n    }' % (json.dumps(c['name']), subs))
    return out + ',\n'.join(cats) + '\n  ]\n}\n'


def zcat(o):
    if isinstance(o, dict):
        return {z(k): (None if v is None else z(v) if isinstance(v, str) else zcat(v)) for k, v in o.items()}
    if isinstance(o, list):
        return [zcat(v) for v in o]
    return o


@pytest.fixture
def app(tmp_path):
    a = tmp_path / 'HX Edit copy.app'
    r = a / 'Contents' / 'Resources'
    r.mkdir(parents=True)
    (r / 'Helix.sym').write_text(sym_text(SYM))
    (r / 'HelixModelDefs.bin').write_bytes(hp.pack(DEFS))
    (r / 'HX_ModelCatalog.bin').write_bytes(hp.pack(zcat(CAT)))
    (r / 'HX_ModelCatalog.json').write_text(cat_json_text(CAT))
    assert json.loads((r / 'HX_ModelCatalog.json').read_text()) == CAT
    (r / 'HelixControls.json').write_text(json.dumps(CONTROLS, indent=2) + '\n')
    for n in ('stock.hxf', 'image.hxf', 'other.hxf'):
        (tmp_path / n).write_bytes(n.encode())
    return a


@pytest.fixture(autouse=True)
def fake_firmware(monkeypatch):
    other = [m if m['name'] != 'HD2_FooMono' else model('HD2_FooMono', [GAIN(), LEVEL(), NEW()[0]]) for m in IMAGE]
    table = {'stock.hxf': STOCK, 'image.hxf': IMAGE, 'other.hxf': other}
    monkeypatch.setattr(hp, 'e3_models', lambda p: table[os.path.basename(str(p))])
    # preset ids: the stock models at Helix.sym 0..5, the image's new model at 6 (HD2_Other's place)
    pids = {m['name']: i for i, m in enumerate(STOCK)} | {'HD2_NewOne': 6}
    monkeypatch.setattr(hp, 'model_pids', lambda hxf, models: {m['name']: pids[m['name']] for m in models})
    monkeypatch.setattr(hp, 'dsp_costs', lambda hxf: {})          # no DSP costs: loads stay (test_dsp_load sets them)
    monkeypatch.setattr(hp, 'device_name', lambda hxf: 'HX Stomp')     # the stub images are no firmware
    monkeypatch.setattr(hp, 'require_stock', lambda hxf: None)
    monkeypatch.setattr(hp, 'keeps_names', lambda hxf: False)     # no Instrument Level (tests/test_hxedit_globals.py)
    monkeypatch.setattr(hp, 'browser_pids', lambda hxf: set())    # no browser lists: nothing to show (test_unhide sets them)
    monkeypatch.setattr(hp, 'pad_labels', lambda hxf: None)       # no Instrument Level (test_guitar_pad sets it)
    monkeypatch.setattr(hp, 'takes_rows', lambda hxf: False)      # no More Blocks (tests/test_hxedit_rows.py)
    monkeypatch.setattr(hp, 'keeps_names', lambda hxf: False)     # no Instrument Level (tests/test_hxedit_globals.py)
    monkeypatch.setattr(hp, 'takes_six', lambda hxf: False)       # no HX Edit snapshots (tests/test_hxedit_snaps.py)


def files(app):
    r = app / 'Contents' / 'Resources'
    return {p.name: p.read_bytes() for p in r.iterdir()}


def patch(app, image='image.hxf', labels='own', shared='model'):
    d = app.parent
    return hp.patch_app(str(app), str(d / image), str(d / 'stock.hxf'), labels, sign=False, log=lambda *a: None,
                        shared=shared)


def test_round_trip_byte_equal():
    raw = hp.pack(DEFS)
    assert hp.pack(hp.unpack(raw)) == raw
    raw = msgpack.packb(zcat(CAT), use_bin_type=False, use_single_float=True)
    assert hp.pack(hp.unpack(raw)) == raw


def test_unknown_msgpack_form_refused():
    raw = msgpack.packb([1.5], use_single_float=False)       # a float64 HX Edit's files do not use
    with pytest.raises(hp.PatchError):
        hp.unpack(raw)


def test_added_knobs_keeps_stock_order():
    add = hp.added_knobs(STOCK, IMAGE)
    assert add[None] == ['HD2_NewOne']
    assert add['HD2_BarMono'][2] == [1, 2, 3]                # before Smart
    assert 'HD2_FooStereo' not in add
    with pytest.raises(hp.PatchError):
        hp.added_knobs(STOCK, [model('HD2_FooMono', [LEVEL(), GAIN()])])


def test_patch(app):
    before = files(app)
    plan = patch(app)
    after = files(app)
    cat = hp.Catalog(str(app / 'Contents' / 'Resources'))
    # Helix.sym: the mono variant names the image's values in its order, the stereo one stays, nothing else moves
    assert cat.sym['HD2_FooMono'] == ['Gain', 'Level', 'Frequency', 'Wet Level', 'Mode']
    assert cat.sym['HD2_FooStereo'] == ['Gain', 'Level']
    assert cat.sym['HD2_BarMono'] == ['Gain', 'Frequency', 'Wet Level', 'Mode', 'Smart']
    assert cat.sym['HD2_BazStereo'] == ['Gain', 'Gate']
    old, new = before['Helix.sym'].decode().split('\n'), after['Helix.sym'].decode().split('\n')
    assert len(old) == len(new) and sum(a != b for a, b in zip(old, new)) == 3
    # HelixModelDefs.bin: the knobs before @enabled, typed as HX Edit keeps them
    names = cat.def_names('HD2_Foo')
    assert names == ['Gain', 'Level', 'Frequency', 'Wet Level', 'Mode', '@enabled']
    p = {hp.s_(d[z('symbolicID')]): {hp.s_(k): hp.s_(v) for k, v in d.items()} for d in cat.def_params('HD2_Foo')}
    assert p['Frequency']['displayType'] == 'generic_knob'      # no stock knob described alike: a float knob
    assert p['Wet Level']['displayType'] == 'volume'                     # learned from stock Level (dB)
    assert p['Mode'] == {'name': 'Mode', 'min': 0, 'valueType': 0, 'symbolicID': 'Mode',
                         'displayType': 'hxtra_full_xover', 'default': 0, 'max': 1}
    assert p['Frequency']['default'] == f32(19.9)
    assert cat.def_names('HD2_Bar') == ['Gain', 'Frequency', 'Wet Level', 'Mode', '@enabled']
    gate = {hp.s_(k): hp.s_(v) for k, v in cat.def_params('HD2_Baz')[1].items()}
    assert gate['stereo-only'] is True and gate['valueType'] == 2 and gate['displayType'] == 'off_on'
    assert gate['min'] is False and gate['max'] is True and gate['default'] is False   # else HX Edit shows only 'Off'
    # the edit view: the Mono occurrence of Foo lists the new knobs, the Stereo one does not
    occ = {sub: [hp.s_(next(iter(e))) for e in m[z('params')]] for sub, m in cat.bin_occ('HD2_Foo')}
    assert occ == {'Mono': ['Gain', 'Level', 'Frequency', 'Wet Level', 'Mode'], 'Stereo': ['Gain', 'Level']}
    occ = {sub: [next(iter(e)) for e in m['params']] for sub, m in cat.json_occ('HD2_Foo')}
    assert occ == {'Mono': ['Gain', 'Level', 'Frequency', 'Wet Level', 'Mode'], 'Stereo': ['Gain', 'Level']}
    occ = {sub: [next(iter(e)) for e in m['params']] for sub, m in cat.json_occ('HD2_Baz')}
    assert occ == {'Mono': ['Gain'], 'Stereo': ['Gain', 'Gate']}
    assert cat.json_occ('HD2_Foo')[0][1]['params'][1] == {'Level': 'Lvl'}          # labels kept
    # the json keeps its layout: only lines of patched models are added or changed
    old, new = before['HX_ModelCatalog.json'].decode(), after['HX_ModelCatalog.json'].decode()
    assert new.count('\n') == old.count('\n') + 7            # Foo mono 3 knobs, Bar 3, Baz stereo 1
    # own display type for Full/Xover, stock file otherwise unchanged
    hc = json.loads(after['HelixControls.json'])
    assert hc['hxtra_full_xover'] == {'isDiscrete': True, 'controlType': 'segmented', 'format': ['Full', 'Xover']}
    assert {k: v for k, v in hc.items() if k in CONTROLS} == CONTROLS
    assert after['HelixControls.json'].startswith(before['HelixControls.json'].rstrip()[:-1].rstrip())
    # skipped: a name clash (Qux), a model HX Edit lacks
    assert 'HD2_QuxMono' in plan['skipped'] and plan['new_models'] == ['HD2_NewOne']
    assert cat.sym['HD2_QuxMono'] == ['Gain_X']
    bad = hp.check(str(app), str(app.parent / 'image.hxf'), str(app.parent / 'stock.hxf'))
    assert len(bad) == 2 and bad[0].startswith('HD2_QuxMono')        # the skipped model stays a misfit, and so does the
    assert bad[1].startswith('HD2_NewOne: the image has it at preset id 6') and 'HD2_Other' in bad[1]     # unknown one


def test_knob_labels(app, monkeypatch):
    """The edit view shows a new knob's display name (it showed the symbol: "DIBlend"), and HX Edit's own label where
    the image has no display name; null only where the symbol is the name. check finds a copy without the labels."""
    new = [knob('DIBlend', displayName='DI Blend'), knob('DryThru'), knob('Mix', displayName='Mix'), knob('Freq')]
    image = [model('HD2_FooMono', [GAIN(), LEVEL()] + new)] + STOCK[1:]
    monkeypatch.setattr(hp, 'e3_models', lambda p: {'stock.hxf': STOCK}.get(os.path.basename(str(p)), image))
    r = app / 'Contents' / 'Resources'
    old = files(app)
    patch(app)
    cat = hp.Catalog(str(r))
    want = [{'DIBlend': 'DI Blend'}, {'DryThru': 'Dry Thru'}, {'Mix': None}, {'Freq': None}]
    assert cat.json_occ('HD2_Foo')[0][1]['params'][2:] == want
    assert cat.bin_occ('HD2_Foo')[0][1][z('params')][2:] == zcat(want)
    names = {hp.s_(d[z('symbolicID')]): hp.s_(d[z('name')]) for d in cat.def_params('HD2_Foo')}
    assert (names['DIBlend'], names['DryThru'], names['Mix'], names['Freq']) == ('DI Blend', 'Dry Thru', 'Mix', 'Freq')
    args = str(app), str(app.parent / 'image.hxf'), str(app.parent / 'stock.hxf')
    assert hp.check(*args) == []
    # a copy as patched before: no labels
    text = (r / 'HX_ModelCatalog.json').read_text()
    assert '"DIBlend": "DI Blend"' in text and '"DIBlend"' not in old['HX_ModelCatalog.json'].decode()
    (r / 'HX_ModelCatalog.json').write_text(text.replace('"DIBlend": "DI Blend"', '"DIBlend": null'))
    bad = hp.check(*args)
    assert len(bad) == 1 and 'knob labels' in bad[0] and '(json, Mono)' in bad[0] and 'DryThru' not in bad[0]


def test_check_finds_unpatched(app):
    bad = hp.check(str(app), str(app.parent / 'image.hxf'), str(app.parent / 'stock.hxf'))
    assert any('HD2_FooMono' in b for b in bad) and any('edit view lacks' in b for b in bad)


def test_idempotent(app):
    patch(app)
    once = files(app)
    assert patch(app) is None
    assert files(app) == once
    with pytest.raises(hp.PatchError):
        patch(app, 'other.hxf')                              # another build: start from a fresh copy
    with pytest.raises(hp.PatchError):
        patch(app, labels='stock')


def test_labels_stock(app):
    patch(app, labels='stock')
    cat = hp.Catalog(str(app / 'Contents' / 'Resources'))
    mode = next(d for d in cat.def_params('HD2_Foo') if hp.s_(d[z('symbolicID')]) == 'Mode')
    assert hp.s_(mode[z('displayType')]) == 'off_on'
    assert 'hxtra_full_xover' not in cat.controls


def test_sym_count_mismatch_skipped(app):
    r = app / 'Contents' / 'Resources' / 'Helix.sym'
    r.write_text(sym_text([(s, p + ['Extra'] if s == 'HD2_FooMono' else p) for s, p in SYM]))
    plan = patch(app)
    assert 'positions unclear' in plan['skipped']['HD2_FooMono']
    assert 'HD2_FooMono' not in plan['sym']


def unlist_smart(app):
    """HX Edit lists HD2_BarMono without the firmware's last param, as the Floor's Output block without PeakEventPeriodMs."""
    r = app / 'Contents' / 'Resources' / 'Helix.sym'
    r.write_text(sym_text([(s, ['Gain'] if s == 'HD2_BarMono' else p) for s, p in SYM]))


def test_unlisted_last_param(app):
    unlist_smart(app)
    assert any('HD2_BarMono' in b for b in hp.check(str(app), 'image.hxf', 'stock.hxf'))
    plan = patch(app)
    assert 'HD2_BarMono' not in plan['skipped']
    assert plan['sym']['HD2_BarMono'] == ['Gain', 'Frequency', 'Wet Level', 'Mode']
    assert hp.Catalog(hp.resources(str(app))).def_names('HD2_Bar') == ['Gain', 'Frequency', 'Wet Level', 'Mode', '@enabled']
    assert not any('HD2_Bar' in b for b in hp.check(str(app), 'image.hxf', 'stock.hxf'))


def test_check_finds_a_knob_the_image_lacks(app, monkeypatch):
    """The copy of a build with the knob against a build without it: HX Edit's list is as long as stock's by chance."""
    unlist_smart(app)
    one = [model('HD2_BarMono', [GAIN(), NEW()[0], knob('Smart', de=0.5)]) if m['name'] == 'HD2_BarMono' else m for m in IMAGE]
    without = [next(s for s in STOCK if s['name'] == 'HD2_BarMono') if m['name'] == 'HD2_BarMono' else m for m in IMAGE]
    table = {'stock.hxf': STOCK, 'image.hxf': one, 'other.hxf': without}
    monkeypatch.setattr(hp, 'e3_models', lambda p: table[os.path.basename(str(p))])
    patch(app)
    assert not any('HD2_BarMono' in b for b in hp.check(str(app), 'image.hxf', 'stock.hxf'))
    assert any('HD2_BarMono' in b and 'Frequency' in b for b in hp.check(str(app), 'other.hxf', 'stock.hxf'))


def test_unlisted_params_only_where_the_places_are_clear():
    n = lambda *names: [{'name': x} for x in names]
    sp = n('pan', 'gain', 'select', 'Peak')
    ip = n('pan', 'gain', 'DIBlend', 'select', 'Peak')
    assert hp.as_listed(sp, ip, [2], ['pan', 'gain', 'select']) == (sp[:3], ip[:4], [2])
    assert hp.as_listed(sp, ip, [2], ['pan', 'gain', 'select', 'Peak']) == (sp, ip, [2])       # all listed
    assert hp.as_listed(sp, ip, [2], ['pan', 'level', 'select']) == (sp, ip, [2])              # other names
    assert hp.as_listed(sp, ip, [2], ['gain', 'select', 'Peak']) == (sp, ip, [2])              # not the last one missing
    late = n('pan', 'gain', 'select', 'Peak', 'DIBlend')
    assert hp.as_listed(sp, late, [4], ['pan', 'gain', 'select']) == (sp, late, [4])           # new knob behind it


def test_display_type_off_at_minimum():
    # Hold Sustain's levels: dB with "Off" at -60, which no stock knob's Entry 3 says; the type of a plain dB knob
    # (volume), not generic_knob (HX Edit showed -3 dB as -30.0)
    learned = {(0, (3, 'db', None, None)): {'volume': 5, 'generic_knob': 1}}
    p = knob('FXLevel', lo=-60, hi=6, de=-6, displayType='db', valueMinString='Off')
    assert hp.display_type(p, learned, None, 'own', {}) == 'volume'
    assert hp.display_type(knob('F', lo=19.9, hi=1000, de=19.9, **HZ), learned, None, 'own', {}) == 'generic_knob'


def test_display_type_tenths_in_ms():
    # DI Delay: 0..20 ms as tenths with the " ms" units; an own type in ms, whatever was learned for tenths
    learned = {(0, (3, 'tenths', hp.MS_UNITS, None)): {'tenths_no_units': 3}}
    new = {}
    p = knob('Dly', lo=0, hi=20, de=0, displayType='tenths', units=hp.MS_UNITS)
    assert hp.display_type(p, learned, None, 'own', new) == hp.TENTHS_MS_TYPE
    assert new[hp.TENTHS_MS_TYPE]['formatUnits'] == '%.1f ms' and new[hp.TENTHS_MS_TYPE]['dspToDisplayScale'] == 1


def test_probe_cases_typed():
    cases = {n: (v, s) for n, v, s in hp.probe_cases(STOCK, IMAGE, all_models=True)}
    v, s = cases['HD2_FooMono']
    assert v[-1] == 0 and type(v[-1]) is int and type(v[2]) is float and len(s) == 2
    assert cases['HD2_BazStereo'][0][-1] is False
    assert [hp.fmt_value(x) for x in (True, 3, 0.5, f32(19.9))] == ['true', '3', '0.5', repr(f32(19.9))]
    one = hp.probe_cases(STOCK, IMAGE)
    assert {n for n, _, _ in one} >= {'HD2_FooMono', 'HD2_BarMono', 'HD2_BazStereo'}


def test_probe_cases_prefer():
    import copy
    image = copy.deepcopy(IMAGE)
    twin = copy.deepcopy(next(m for m in image if m['name'] == 'HD2_FooMono'))
    twin['name'] = 'HD2_FooTwinMono'
    stock = copy.deepcopy(STOCK) + [copy.deepcopy(next(m for m in STOCK if m['name'] == 'HD2_FooMono'))]
    stock[-1]['name'] = 'HD2_FooTwinMono'
    image.append(twin)
    names = lambda cases: {n for n, _, _ in cases}
    assert 'HD2_FooMono' in names(hp.probe_cases(stock, image))
    picked = names(hp.probe_cases(stock, image, prefer=lambda n: n == 'HD2_FooTwinMono'))
    assert 'HD2_FooTwinMono' in picked and 'HD2_FooMono' not in picked
    assert names(hp.probe_cases(stock, image, prefer=lambda n: False)) == names(hp.probe_cases(stock, image))


def test_block_values_and_count():
    m = {'params': [{'name': 'a'}, {'name': 'b'}, {'name': 'Smart'}], 'meta': {'presetParamCount': '2'}}
    assert hp.preset_count(m) == 2 and hp.preset_count({'params': [1, 2, 3]}) == 3
    stock = {'params': [{'name': 'a'}, {'name': 'b'}]}
    img = {'params': [{'name': 'a'}, {'name': 'b'}, {'name': 'c'}]}
    assert hp.block_values([1.0, 2.0, 3.0], stock, [0.0, 0.0, False], img) == [1.0, 2.0, 3.0, False]
    assert hp.block_values([1.0, 2.0, 3.0], stock, None, img) == [1.0, 2.0, 3.0]


def test_block_values_drops_hidden_slot():
    stock = {'params': [{'name': 'a', 'slot': 2}, {'name': 'Smart', 'slot': 10000}]}
    img = {'params': [{'name': 'a', 'slot': 2}, {'name': 'F', 'slot': 7}, {'name': 'Smart', 'slot': 10000}]}
    assert hp.block_values([0.5, 250.0, 1.0], stock, None, img) == [0.5, 250.0]
    assert hp.block_values([0.5, 1.0], stock, None) == [0.5]


def test_added_knobs_leaves_out_a_new_hidden_one():
    """The Floor's AutoState (slot 10001) is no value of a block: a copy that counted it would send one value too many."""
    smart, state = knob('Smart') | {'slot': 10000}, knob('AutoState') | {'slot': 10001}
    stock = [model('A', [GAIN(), smart]), model('B', [GAIN()]), model('C', [GAIN()])]
    mix = knob('Mix') | {'slot': 7}
    add = hp.added_knobs(stock, [model('A', [GAIN(), mix, smart, state]), model('B', [GAIN(), mix, state]),
                                 model('C', [GAIN(), state])])
    assert {n: ([p['name'] for p in v[1]], v[2]) for n, v in add.items() if n} == {
        'A': (['Gain', 'Mix', 'Smart'], [1]), 'B': (['Gain', 'Mix'], [1])}


NEW_ONE = [knob('Time', lo=0, hi=8, de=0.5, displayType='time', sync='1', coupledIndex='3'),
           knob('Accent', t=2, lo=1, hi=3, de=1, displayType='list', **{'1': 'Off', '2': '2', '3': '3'}),
           knob('SyncSelect1', t=2, lo=1, hi=2, de=1, displayType='list', **{'1': '1/1', '2': '1/2'}),
           knob('TempoSync1', t=1, lo=0, hi=0, de=1)]
LIKE_DEF = zd({'name': 'Like', 'symbolicID': 'HD2_Like', 'category': 8, 'load': 2.5}) | {z('params'): [
    pdef('SyncSelect1', 'Note Sync', 'sync_note', 1, 2, 1, vt=0), pdef('TempoSync1', 'Tempo Sync', 'off_on', False, True, False, vt=2), EN]}
LIKE_CAT = {'id': 'HD2_Like', 'name': 'Like', 'image': 'like.png',
            'params': [[{'TempoSync1': None}, {'SyncSelect1': 'Note Sync'}, {'Speed': None}]]}


@pytest.fixture
def new_app(app, monkeypatch):
    """The copy with a stock model to lend its look (HD2_Like) and an image whose HD2_NewOne is a synced model."""
    r = app / 'Contents' / 'Resources'
    cat = json.loads(json.dumps(CAT))
    cat['categories'][0]['subcategories'][0]['models'].append({k: v for k, v in LIKE_CAT.items() if k != 'params'} | {'params': []})
    text = cat_json_text(cat).replace('"params": [\n\n', '"params": [\n')
    cat['categories'][0]['subcategories'][0]['models'][-1] = LIKE_CAT
    text = text.replace('"image": "like.png",\n              "params": [\n              ]',
                        '"image": "like.png",\n              "params": [\n                [ { "TempoSync1": null }, '
                        '{ "SyncSelect1": "Note Sync" }, { "Speed": null } ]\n              ]')
    assert json.loads(text) == cat, text
    (r / 'HX_ModelCatalog.json').write_text(text)
    (r / 'HX_ModelCatalog.bin').write_bytes(hp.pack(zcat(cat)))
    (r / 'HelixModelDefs.bin').write_bytes(hp.pack(DEFS + [LIKE_DEF]))
    image = [m for m in IMAGE if m['name'] != 'HD2_NewOne'] + [model('HD2_NewOneMono', NEW_ONE)]
    monkeypatch.setattr(hp, 'e3_models', lambda p: {'stock.hxf': STOCK}.get(os.path.basename(str(p)), image))
    pids = {m['name']: i for i, m in enumerate(STOCK)} | {'HD2_NewOneMono': 6}
    monkeypatch.setattr(hp, 'model_pids', lambda hxf, models: {m['name']: pids[m['name']] for m in models})
    monkeypatch.setattr(hp, 'NEW_MODEL_PLACES', {'HD2_NewOneMono': ('Distortion', 'Mono', 'HD2_Like')})
    return app


def test_new_model(new_app):
    before = files(new_app)
    plan = patch(new_app)
    after = files(new_app)
    cat = hp.Catalog(str(new_app / 'Contents' / 'Resources'))
    assert plan['new_models'] == [] and 'HD2_NewOneMono' in plan['add']
    # Helix.sym: entry 6 (was HD2_Other) is the new model, one line pair changed, the list as long as before
    sym = json.loads(after['Helix.sym'])
    assert sym[6] == {'symbol': 'HD2_NewOneMono', 'parameters': ['Time', 'Accent', 'SyncSelect1', 'TempoSync1']}
    assert len(sym) == len(json.loads(before['Helix.sym'])) and 'HD2_Other' not in cat.sym
    # a definition under the name without Mono, mono only, the like model's category and load, @enabled last
    assert cat.defs_id('HD2_NewOneMono') == 'HD2_NewOne'
    d = {hp.s_(k): v for k, v in cat.defs_by_id['HD2_NewOne'].items()}
    assert (d['mono'], d['stereo'], d['category'], hp.s_(d['name'])) == (True, False, 8, 'HD2_NewOne')
    p = {hp.s_(x[z('symbolicID')]): {hp.s_(k): hp.s_(v) for k, v in x.items()} for x in d['params']}
    assert list(p) == ['Time', 'Accent', 'SyncSelect1', 'TempoSync1', '@enabled']
    assert p['SyncSelect1']['name'] == 'Note Sync' and p['SyncSelect1']['displayType'] == 'sync_note'
    assert p['Accent']['displayType'] == 'hxtra_off_2_3' and (p['Accent']['min'], p['Accent']['max']) == (1, 3)
    assert json.loads(after['HelixControls.json'])['hxtra_off_2_3']['format'] == ['Off', '2', '3']
    # the browser: the synced pair grouped with Time, the like model's picture, in both catalog files
    want = {'id': 'HD2_NewOne', 'name': 'HD2_NewOne', 'image': 'like.png',
            'params': [[{'TempoSync1': None}, {'SyncSelect1': 'Note Sync'}, {'Time': None}], {'Accent': None}]}
    assert cat.json_occ('HD2_NewOne')[0][1] == want
    assert cat.bin_occ('HD2_NewOne')[0][1] == zcat(want)
    bad = hp.check(str(new_app), str(new_app.parent / 'image.hxf'), str(new_app.parent / 'stock.hxf'))
    assert bad and all(b.startswith('HD2_QuxMono') for b in bad)     # only the skipped name clash
    assert json.loads(after['hxtra-knobs.json'])['added']['HD2_NewOneMono']['replaces'] == 'HD2_Other'



def test_new_model_knob_labels(new_app, monkeypatch):
    """An added model's knobs too: display names, and the like model's labels for the knobs both have."""
    params = [dict(p, displayName={'Accent': 'First Beat', 'TempoSync1': 'TSync1'}.get(p['name'], '')) for p in NEW_ONE]
    image = [m for m in IMAGE if m['name'] != 'HD2_NewOne'] + [model('HD2_NewOneMono', params)]
    monkeypatch.setattr(hp, 'e3_models', lambda p: {'stock.hxf': STOCK}.get(os.path.basename(str(p)), image))
    patch(new_app)
    r = new_app / 'Contents' / 'Resources'
    want = [[{'TempoSync1': None}, {'SyncSelect1': 'Note Sync'}, {'Time': None}], {'Accent': 'First Beat'}]
    cat = hp.Catalog(str(r))
    assert cat.json_occ('HD2_NewOne')[0][1]['params'] == want
    assert cat.bin_occ('HD2_NewOne')[0][1][z('params')] == zcat(want)
    args = str(new_app), str(new_app.parent / 'image.hxf'), str(new_app.parent / 'stock.hxf')
    assert all(b.startswith('HD2_QuxMono') for b in hp.check(*args))
    text = (r / 'HX_ModelCatalog.json').read_text()
    (r / 'HX_ModelCatalog.json').write_text(text.replace('"Accent": "First Beat"', '"Accent": null'))
    assert any('HD2_NewOne (json, Mono): knob labels' in b for b in hp.check(*args))


def test_new_model_bare_name_gets_mono(new_app, monkeypatch):
    """An image model without Mono/Stereo (upstream's HD2_Midi): Helix.sym gets name + Mono, so HX Edit finds the
    symbol again from the definition id it writes to .hlx files and sends knob changes (on the unit 2026-12-12)."""
    image = [m for m in IMAGE if m['name'] != 'HD2_NewOne'] + [model('HD2_NewOne', NEW_ONE)]
    monkeypatch.setattr(hp, 'e3_models', lambda p: {'stock.hxf': STOCK}.get(os.path.basename(str(p)), image))
    pids = {m['name']: i for i, m in enumerate(STOCK)} | {'HD2_NewOne': 6}
    monkeypatch.setattr(hp, 'model_pids', lambda hxf, models: {m['name']: pids[m['name']] for m in models})
    monkeypatch.setattr(hp, 'NEW_MODEL_PLACES', {'HD2_NewOne': ('Distortion', 'Mono', 'HD2_Like')})
    assert hp.check(str(new_app), str(new_app.parent / 'image.hxf'), str(new_app.parent / 'stock.hxf'))
    plan = patch(new_app)
    assert 'HD2_NewOne' in plan['add']
    cat = hp.Catalog(str(new_app / 'Contents' / 'Resources'))
    assert json.loads(files(new_app)['Helix.sym'])[6]['symbol'] == 'HD2_NewOneMono'
    assert 'HD2_NewOne' not in cat.sym and cat.defs_id('HD2_NewOneMono') == 'HD2_NewOne'
    bad = hp.check(str(new_app), str(new_app.parent / 'image.hxf'), str(new_app.parent / 'stock.hxf'))
    assert not any(b.startswith('HD2_NewOne') for b in bad), bad


def test_new_amp(app, monkeypatch):
    """An amp only the image has (the Floor's NAM A2 Lite): as HX Edit's amps, the bare symbol, no mono or stereo flag, both
    @ params, its own knob labels, and a browser list Amp > NAM made with the next id in both catalog files."""
    r = app / 'Contents' / 'Resources'
    amp = {'id': 'HD2_AmpOld', 'name': 'Old', 'image': 'old.png', 'params': [{'Drive': None}, {'ChVol': 'Ch Vol'}]}
    cat = json.loads(json.dumps(CAT))
    cat['categories'].append({'name': 'Amp', 'subcategories': [{'name': 'Guitar', 'id': 1, 'models': [amp]},
                                                               {'name': 'Bass', 'id': 2, 'models': [amp | {'id': 'HD2_AmpLow'}]}]})
    (r / 'HX_ModelCatalog.json').write_text(cat_json_text(cat))
    (r / 'HX_ModelCatalog.bin').write_bytes(hp.pack(zcat(cat)))
    bypass = pdef('@bypassvolume', 'Bypass Volume', 'generic_knob', de=1.0)
    old = zd({'name': 'Old', 'symbolicID': 'HD2_AmpOld', 'category': 1, 'load': 27.5, 'cablink': 'HD2_Cab'}) | {
        z('params'): [pdef('Drive', 'Drive', 'generic_knob'), pdef('ChVol', 'Ch Vol', 'generic_knob'), EN, bypass]}
    (r / 'HelixModelDefs.bin').write_bytes(hp.pack(DEFS + [old]))
    knobs = [knob('Index', t=2, lo=1, hi=128, de=1, displayType='dynamicList', displayName='Model'),
             knob('Drive', displayType='knob', displayName='Input'), knob('ChVol', displayType='knob', displayName='Ch Vol')]
    image = [m for m in IMAGE if m['name'] != 'HD2_NewOne'] + [model('HD2_AmpNew', knobs)]
    monkeypatch.setattr(hp, 'e3_models', lambda p: {'stock.hxf': STOCK}.get(os.path.basename(str(p)), image))
    pids = {m['name']: i for i, m in enumerate(STOCK)} | {'HD2_AmpNew': 6}
    monkeypatch.setattr(hp, 'model_pids', lambda hxf, models: {m['name']: pids[m['name']] for m in models})
    monkeypatch.setattr(hp, 'NEW_MODEL_PLACES', {'HD2_AmpNew': ('Amp', 'NAM', 'HD2_AmpOld')})
    monkeypatch.setattr(hp, 'dsp_costs', lambda hxf: {} if os.path.basename(str(hxf)) == 'stock.hxf' else {6: 3250})
    before = (r / 'HX_ModelCatalog.json').read_text()
    assert patch(app)['add']['HD2_AmpNew']['sid'] == 3
    cat = hp.Catalog(str(r))
    assert json.loads(cat.sym_text)[6] == {'symbol': 'HD2_AmpNew', 'parameters': ['Index', 'Drive', 'ChVol']}
    d = {hp.s_(k): hp.s_(v) for k, v in cat.defs_by_id['HD2_AmpNew'].items() if k != z('params')}
    assert d == {'name': 'HD2_AmpNew', 'symbolicID': 'HD2_AmpNew', 'category': 1, 'load': 32.5}
    assert cat.def_names('HD2_AmpNew') == ['Index', 'Drive', 'ChVol', '@enabled', '@bypassvolume']
    q = {hp.s_(p[z('symbolicID')]): {hp.s_(k): hp.s_(v) for k, v in p.items()} for p in cat.def_params('HD2_AmpNew')}
    assert (q['Index']['name'], q['Index']['displayType'], q['Index']['min'], q['Index']['max']) == ('Model', 'ir_select', 1, 128)
    assert q['Drive']['name'] == 'Input'
    want = {'name': 'NAM', 'id': 3, 'models': [{'id': 'HD2_AmpNew', 'name': 'HD2_AmpNew', 'image': 'old.png',
            'params': [{'Index': 'Model'}, {'Drive': 'Input'}, {'ChVol': 'Ch Vol'}]}]}
    assert cat.cat_json['categories'][1]['subcategories'][2] == want
    assert cat.cat_bin[z('categories')][1][z('subcategories')][2] == zcat(want)
    assert cat_json_text(cat.cat_json) == cat.cat_text != before                      # laid out as the rest
    bad = hp.check(str(app), str(app.parent / 'image.hxf'), str(app.parent / 'stock.hxf'))
    assert bad and all(b.startswith('HD2_QuxMono') for b in bad), bad


def test_new_model_on_stock_id_refused(new_app, monkeypatch):
    monkeypatch.setattr(hp, 'model_pids', lambda hxf, models: {m['name']: (5 if m['name'] == 'HD2_NewOneMono' else i)
                                                               for i, m in enumerate(models)})
    plan = patch(new_app)
    assert 'stock model' in plan['skipped']['HD2_NewOneMono'] and not plan['add']
    assert hp.Catalog(str(new_app / 'Contents' / 'Resources')).json_occ('HD2_NewOne') == []


def test_check_finds_missing_new_model(new_app):
    bad = hp.check(str(new_app), str(new_app.parent / 'image.hxf'), str(new_app.parent / 'stock.hxf'))
    assert any('HD2_NewOneMono: Helix.sym[6]' in b for b in bad) and any('block browser' in b for b in bad)


# A model only the image has, on a stock model's preset id with its value types (upstream's NAM A2 Lite on
# Xenomorph Fuzz Mono): HD2_Nam on HD2_DonMono's id 7. The image keeps HD2_DonMono in Entry 3 but gives it no id.
DON = lambda: [knob('Gain'), knob('Clip', t=2, lo=0, hi=1, de=0, **{'0': 'Soft', '1': 'Hard'}), knob('MinF', lo=0, hi=6000, de=0)]
NAM = lambda hi=1000: [knob('Drive', displayName='Input'), knob('Pol', t=2, lo=0, hi=1, de=0, displayName='Polarity'),
                       knob('Model', lo=0, hi=hi, de=0)]
DON_DEF = zd({'name': 'Don', 'symbolicID': 'HD2_Don'}) | {z('params'): [
    pdef('Gain', 'Gain', 'generic_knob'), pdef('Clip', 'Clipping', 'soft_hard', 0, 1, 0, vt=0),
    pdef('MinF', 'Min Freq', 'hz', 0.0, 6000.0, 0.0), EN]}
DON_CAT = {'id': 'HD2_Don', 'name': 'Don', 'image': 'd.png', 'params': [{'Gain': None}, {'Clip': None}, {'MinF': 'Min Freq'}]}


@pytest.fixture
def donor_app(app, monkeypatch):
    return make_donor_app(app, monkeypatch, stub=True)


def make_donor_app(app, monkeypatch, stub):
    r = app / 'Contents' / 'Resources'
    cat = json.loads(json.dumps(CAT))
    mono, stereo = cat['categories'][0]['subcategories']
    mono['id'], stereo['id'] = 4, 5
    mono['models'].append(DON_CAT)
    stereo['models'].append({'id': 'HD2_Don', 'use_subcategory': 4} if stub else DON_CAT)
    (r / 'HX_ModelCatalog.json').write_text(cat_json_text(cat))
    assert json.loads((r / 'HX_ModelCatalog.json').read_text()) == cat
    (r / 'HX_ModelCatalog.bin').write_bytes(hp.pack(zcat(cat)))
    (r / 'HelixModelDefs.bin').write_bytes(hp.pack(DEFS + [DON_DEF]))
    (r / 'Helix.sym').write_text(sym_text(SYM + [('HD2_DonMono', ['Gain', 'Clip', 'MinF']),
                                                 ('HD2_DonStereo', ['Gain', 'Clip', 'MinF'])]))
    set_donor_image(monkeypatch, NAM())
    return app


def set_donor_image(monkeypatch, nam_params, on='HD2_DonMono'):
    stock = STOCK + [model('HD2_DonMono', DON()), model('HD2_DonStereo', DON())]
    nam = model('HD2_Nam', nam_params) | {'displayName': 'NAM Lite'}
    image = IMAGE + [model('HD2_DonMono', DON()), model('HD2_DonStereo', DON()), nam]
    monkeypatch.setattr(hp, 'e3_models', lambda p: stock if os.path.basename(str(p)) == 'stock.hxf' else image)
    spids = {m['name']: i for i, m in enumerate(STOCK)} | {'HD2_DonMono': 7, 'HD2_DonStereo': 8}
    ipids = {m['name']: i for i, m in enumerate(STOCK)} | {'HD2_NewOne': 6, 'HD2_DonMono': 7, 'HD2_DonStereo': 8}
    ipids['HD2_Nam'] = ipids.pop(on)
    monkeypatch.setattr(hp, 'model_pids', lambda hxf, models: {
        m['name']: p for m in models
        if (p := (spids if models is stock or [x['name'] for x in models] == [x['name'] for x in stock] else ipids)
            .get(m['name'])) is not None})


def test_donor_relabel(donor_app):
    before = files(donor_app)
    plan = patch(donor_app)
    after = files(donor_app)
    r = plan['relabel']['HD2_Nam']
    assert (r['pid'], r['symbol'], r['sub'], r['name'], r['warn']) == (7, 'HD2_DonMono', 'Mono', 'NAM Lite', [])
    assert 'HD2_Nam' not in plan['new_models'] and 'HD2_Nam' not in plan['skipped']
    cat = hp.Catalog(str(donor_app / 'Contents' / 'Resources'))
    relabeled = DON_CAT | {'name': 'NAM Lite', 'params': [{'Gain': 'Input'}, {'Clip': 'Polarity'}, {'MinF': 'Model'}]}
    want = [('Mono', relabeled), ('Stereo', DON_CAT)]           # the stereo stub became a copy of the original
    assert cat.json_occ('HD2_Don') == want
    assert cat.bin_occ('HD2_Don') == [(s, zcat(m)) for s, m in want]
    # keys, types and ranges stay the donor's: Helix.sym and the definition untouched
    assert json.loads(after['Helix.sym'])[7:9] == json.loads(before['Helix.sym'])[7:9]
    assert cat.defs_by_id['HD2_Don'] == DON_DEF
    # the text: only the donor's lines changed (besides the knob additions of the other models)
    import difflib
    gone = [ln[2:].strip() for ln in difflib.ndiff(before['HX_ModelCatalog.json'].decode().split('\n'),
                                                    after['HX_ModelCatalog.json'].decode().split('\n')) if ln[:2] == '- ']
    knob_additions = ('{ "Level": "Lvl" }', '{ "Gain": null }')       # last lines that got a comma (Foo, Bar, Baz)
    assert [g for g in gone if g not in knob_additions] == ['"name": "Don",', '{ "Gain": null },', '{ "Clip": null },', '{ "MinF": "Min Freq" }',
                    '{ "id": "HD2_Don", "use_subcategory": 4 }'], gone
    note = json.loads(after['hxtra-knobs.json'])['relabeled']['HD2_Nam']
    assert (note['preset_id'], note['shown_on'], note['name'], note['copies']) == (7, 'HD2_DonMono', 'NAM Lite', 1)
    bad = hp.check(str(donor_app), str(donor_app.parent / 'image.hxf'), str(donor_app.parent / 'stock.hxf'))
    assert not any('HD2_Nam' in b for b in bad), bad
    assert patch(donor_app) is None                             # idempotent


def test_check_finds_unrelabeled_donor(donor_app):
    bad = hp.check(str(donor_app), str(donor_app.parent / 'image.hxf'), str(donor_app.parent / 'stock.hxf'))
    nam = [b for b in bad if b.startswith('HD2_Nam')]
    assert any('shows "Don"' in b for b in nam) and any('other list(s) point to' in b for b in nam), nam


def test_donor_types_differ_refused(donor_app, monkeypatch):
    set_donor_image(monkeypatch, [knob('Drive'), knob('Pol'), knob('Model')])   # a float where Clip is a list
    plan = patch(donor_app)
    assert not plan['relabel'] and 'value types differ' in plan['skipped']['HD2_Nam']
    assert hp.Catalog(str(donor_app / 'Contents' / 'Resources')).json_occ('HD2_Don') == [('Mono', DON_CAT)]


def test_donor_range_warned(donor_app, monkeypatch):
    set_donor_image(monkeypatch, NAM(hi=7000))
    plan = hp.make_plan(*hp.plan_inputs('stock.hxf', 'image.hxf')[:2],
                        hp.Catalog(str(donor_app / 'Contents' / 'Resources')), 'own', hp.plan_inputs('stock.hxf', 'image.hxf')[2])
    assert plan['relabel']['HD2_Nam']['warn'] == ['Model 0.0..7000.0 outside MinF 0.0..6000.0: HX Edit clamps']
    lines = []
    hp.report(plan, log=lines.append)
    assert any(ln.startswith('! HD2_Nam: Model') for ln in lines)


def test_check_finds_donor_name(donor_app):
    """Labels right but the old name: check says so."""
    patch(donor_app)
    r = donor_app / 'Contents' / 'Resources'
    text = (r / 'HX_ModelCatalog.json').read_text().replace('"name": "NAM Lite"', '"name": "Don"')
    (r / 'HX_ModelCatalog.json').write_text(text)
    bad = hp.check(str(donor_app), str(donor_app.parent / 'image.hxf'), str(donor_app.parent / 'stock.hxf'))
    assert [b for b in bad if b.startswith('HD2_Nam')] == [b for b in bad if b.startswith('HD2_Nam (json): HD2_Don shows "Don"')] != []


def test_donor_stereo_variant(app, monkeypatch):
    """The donor is the stereo variant, both lists have a full entry: only the Stereo one changes."""
    make_donor_app(app, monkeypatch, stub=False)
    set_donor_image(monkeypatch, NAM(), on='HD2_DonStereo')
    plan = patch(app)
    r = plan['relabel']['HD2_Nam']
    assert (r['pid'], r['symbol'], r['sub'], r['where']['json']['stubs']) == (8, 'HD2_DonStereo', 'Stereo', [])
    relabeled = DON_CAT | {'name': 'NAM Lite', 'params': [{'Gain': 'Input'}, {'Clip': 'Polarity'}, {'MinF': 'Model'}]}
    cat = hp.Catalog(str(app / 'Contents' / 'Resources'))
    assert cat.json_occ('HD2_Don') == [('Mono', DON_CAT), ('Stereo', relabeled)]
    assert cat.bin_occ('HD2_Don') == [('Mono', zcat(DON_CAT)), ('Stereo', zcat(relabeled))]
    bad = hp.check(str(app), str(app.parent / 'image.hxf'), str(app.parent / 'stock.hxf'))
    assert not any('HD2_Nam' in b for b in bad), bad


# the donor's definition serves both variants: by default it takes the image model's display types (HX Edit then
# shows the other variant as the image's model too); keep (--keep-xenomorph) relabels nothing; donor: copies
# patched before 2026-12-02 (relabel, donor's types)
NAM_LISTS = lambda: [knob('Drive', displayName='Input', displayType='knob'),
                     knob('Pol', t=2, lo=0, hi=1, de=0, displayName='Polarity', **{'0': 'Normal', '1': 'Inverted'}),
                     knob('Model', lo=0, hi=1000, de=0, displayType='dynamicList')]


def check_nam(app):
    return [b for b in hp.check(str(app), str(app.parent / 'image.hxf'), str(app.parent / 'stock.hxf'))
            if b.startswith('HD2_Nam')]


def test_shared_model(donor_app, monkeypatch):
    set_donor_image(monkeypatch, NAM_LISTS())
    plan = patch(donor_app, shared='model')
    r = plan['relabel']['HD2_Nam']
    assert r['types'] == {'Clip': ['soft_hard', 'hxtra_normal_inverted'], 'MinF': ['hz', 'hxtra_index']}
    assert r['shared_with'] == ['HD2_DonStereo']
    res = donor_app / 'Contents' / 'Resources'
    cat = hp.Catalog(str(res))
    assert hp.def_types(cat, 'HD2_Don') == {'Gain': 'generic_knob', 'Clip': 'hxtra_normal_inverted',
                                            'MinF': 'hxtra_index', '@enabled': None}
    assert cat.controls['hxtra_normal_inverted']['format'] == ['Normal', 'Inverted']
    assert cat.controls['hxtra_index'] == {'format': '%.0f', 'step': {'fine': 1, 'coarse': 10}}
    # keys, ranges and value types stay the donor's: .hlx files unchanged
    strip = lambda d: [{k: v for k, v in q.items() if k != z('displayType')} for q in d[z('params')]]
    assert strip(cat.defs_by_id['HD2_Don']) == strip(DON_DEF)
    note = json.loads((res / 'hxtra-knobs.json').read_text())
    assert note['shared'] == 'model' and note['relabeled']['HD2_Nam']['display_types'] == r['types']
    assert check_nam(donor_app) == []
    lines = []
    hp.report(plan, log=lines.append)
    assert any('HD2_DonStereo share(s) the definition' in ln and '"NAM Lite" too' in ln for ln in lines), lines
    assert patch(donor_app) is None                                     # idempotent
    with pytest.raises(hp.PatchError, match='shared mode model'):
        patch(donor_app, shared='keep')


def test_keep_xenomorph(donor_app, monkeypatch):
    """--keep-xenomorph: no relabel and no types, the catalog stays the donor's; DSP and knobs as without it."""
    set_donor_image(monkeypatch, NAM_LISTS())
    res = donor_app / 'Contents' / 'Resources'
    before = hp.Catalog(str(res))
    hp.main(['--stock', str(donor_app.parent / 'stock.hxf'), 'patch', str(donor_app),
                    str(donor_app.parent / 'image.hxf'), '--keep-xenomorph', '--no-sign'])
    cat = hp.Catalog(str(res))
    assert cat.defs_by_id['HD2_Don'] == DON_DEF
    assert cat.json_occ('HD2_Don') == before.json_occ('HD2_Don') and cat.bin_occ('HD2_Don') == before.bin_occ('HD2_Don')
    note = json.loads((res / 'hxtra-knobs.json').read_text())
    assert note['shared'] == 'keep' and note['relabeled'] == {} and note['kept'] == {'HD2_Nam': 'HD2_DonMono'}
    assert check_nam(donor_app) == []
    assert patch(donor_app, shared='keep') is None                      # idempotent
    lines = []
    sm, im, pids = hp.plan_inputs(str(donor_app.parent / 'stock.hxf'), str(donor_app.parent / 'image.hxf'))
    kept = hp.make_plan(sm, im, hp.Catalog(hp.resources(str(donor_app))), 'own', pids, shared='keep')
    assert kept['relabel'] == {} and kept['kept'] == {'HD2_Nam': 'HD2_DonMono'} and 'HD2_Nam' not in kept['new_models']
    hp.report(kept, log=lines.append)
    assert any(ln.startswith('= model HD2_Nam') for ln in lines) and not any('NAM Lite' in ln for ln in lines), lines


def test_check_finds_relabel_under_keep(donor_app, monkeypatch):
    """A copy whose note says keep but whose catalog shows the image's model fails the check."""
    set_donor_image(monkeypatch, NAM_LISTS())
    patch(donor_app)
    mk = donor_app / 'Contents' / 'Resources' / 'hxtra-knobs.json'
    note = json.loads(mk.read_text())
    note['shared'] = 'keep'
    mk.write_text(json.dumps(note))
    assert any('shown as "NAM Lite" although the copy keeps' in b for b in check_nam(donor_app)), check_nam(donor_app)


def test_shared_donor_keeps_types(donor_app, monkeypatch):
    """Copies patched before 2026-12-02 (mode donor): relabeled, the donor's display types."""
    set_donor_image(monkeypatch, NAM_LISTS())
    plan = patch(donor_app, shared='donor')
    assert 'types' not in plan['relabel']['HD2_Nam']
    assert hp.Catalog(str(donor_app / 'Contents' / 'Resources')).defs_by_id['HD2_Don'] == DON_DEF
    assert check_nam(donor_app) == []


def test_shared_model_with_stock_labels(donor_app, monkeypatch):
    """--labels stock: a stock list type with as many labels; no number type, so Model keeps the donor's."""
    set_donor_image(monkeypatch, NAM_LISTS())
    plan = patch(donor_app, labels='stock', shared='model')
    assert plan['relabel']['HD2_Nam']['types'] == {'Clip': ['soft_hard', 'off_on']}
    assert check_nam(donor_app) == []


def test_check_finds_shared_types_undone(donor_app, monkeypatch):
    set_donor_image(monkeypatch, NAM_LISTS())
    patch(donor_app, shared='model')
    res = donor_app / 'Contents' / 'Resources'
    defs = hp.unpack((res / 'HelixModelDefs.bin').read_bytes())
    don = next(d for d in defs if d[z('symbolicID')] == z('HD2_Don'))
    don[z('params')][1][z('displayType')] = z('soft_hard')
    (res / 'HelixModelDefs.bin').write_bytes(hp.pack(defs))
    assert any("'Clip': ('soft_hard', 'hxtra_normal_inverted')" in b for b in check_nam(donor_app)), check_nam(donor_app)


def test_patch_without_shared_in_note_is_donor(donor_app, monkeypatch):
    """A copy patched before the mode was noted counts as donor: patching it again in that mode changes nothing,
    the default (model) is refused."""
    patch(donor_app, shared='donor')
    mk = donor_app / 'Contents' / 'Resources' / 'hxtra-knobs.json'
    note = json.loads(mk.read_text())
    del note['shared']
    mk.write_text(json.dumps(note))
    assert patch(donor_app, shared='donor') is None
    with pytest.raises(hp.PatchError, match='shared mode donor'):
        patch(donor_app)


# DSP load: Table 1 costs in 1/100 %, HX Edit's load in %. HD2_Foo: load 1.5 (stock cost 150 for both variants,
# the image 250 for Mono: HXtra's extra cost) and load_stereo 2.0 (stock 200, image 240); HD2_Bar's cost changes too
# but HX Edit has no load for it; preset id 6 is HD2_NewOne's, which only the image has (not added: no place).
LOAD_DEFS = [DEFS[0] | {z('load_stereo'): 2.0}] + DEFS[1:]
STOCK_COSTS = {0: 150, 1: 200, 2: 300, 3: 100, 4: 180, 5: 100}
IMAGE_COSTS = STOCK_COSTS | {0: 250, 1: 240, 2: 320, 6: 50}


@pytest.fixture
def load_app(app, monkeypatch):
    (app / 'Contents' / 'Resources' / 'HelixModelDefs.bin').write_bytes(hp.pack(LOAD_DEFS))
    monkeypatch.setattr(hp, 'dsp_costs', lambda hxf: STOCK_COSTS if os.path.basename(str(hxf)) == 'stock.hxf' else IMAGE_COSTS)
    return app


def test_dsp_load(load_app):
    d = load_app.parent
    bad = hp.check(str(load_app), str(d / 'image.hxf'), str(d / 'stock.hxf'))
    assert any(b.startswith('HD2_FooMono: HX Edit counts 1.50 % DSP, the unit 2.50 %') for b in bad), bad
    assert any(b.startswith('HD2_FooStereo: HX Edit counts 2.00 %') for b in bad), bad
    plan = patch(load_app)
    assert plan['load'] == {'HD2_Foo': {'load': [1.5, 2.5], 'load_stereo': [2.0, 2.4]}}
    assert plan['load_skipped'] == {'HD2_BarMono': 'HX Edit counts no DSP for it',     # and nothing on HD2_Other's load
                                    'HD2_NewOne': 'HX Edit has no entry for it (it takes preset id 6 for HD2_Other)'}
    foo = hp.Catalog(str(load_app / 'Contents' / 'Resources')).defs_by_id['HD2_Foo']
    assert (foo[z('load')], foo[z('load_stereo')]) == (2.5, f32(2.4))
    assert not any('DSP' in b for b in hp.check(str(load_app), str(d / 'image.hxf'), str(d / 'stock.hxf')))
    note = json.loads(files(load_app)['hxtra-knobs.json'])
    assert note['dsp_load'] == {'HD2_Foo load': [1.5, 2.5], 'HD2_Foo load_stereo': [2.0, 2.4]}
    assert patch(load_app) is None


def test_dsp_load_moves_by_the_difference(load_app, monkeypatch):
    """HX Edit's own rounding stays: a load 0.04 above the stock cost stays 0.04 above the image's."""
    defs = [LOAD_DEFS[0] | {z('load'): 1.54}] + LOAD_DEFS[1:]
    (load_app / 'Contents' / 'Resources' / 'HelixModelDefs.bin').write_bytes(hp.pack(defs))
    assert patch(load_app)['load']['HD2_Foo']['load'] == [round(f32(1.54), 4), 2.54]


def test_unknown_model_named(app, capsys):
    """A model only the image has, without a place in the browser: check fails and says which (the Floor's NAM, 2026-12-23)."""
    d = app.parent
    hp.main(['--stock', str(d / 'stock.hxf'), 'patch', '--no-sign', str(app), str(d / 'image.hxf')])
    capsys.readouterr()
    assert hp.main(['--stock', str(d / 'stock.hxf'), 'check', str(app), str(d / 'image.hxf')]) == 1
    assert 'HD2_NewOne: the image has it at preset id 6, HX Edit has no entry for it' in capsys.readouterr().out


@pytest.mark.parametrize('stock,image', (('HX Stomp', 'Helix Floor'), ('Helix Floor', 'HX Stomp')))
def test_the_stock_of_another_unit_is_refused(new_app, monkeypatch, capsys, stock, image):
    """The Stomp's stock with a Floor build made a copy that showed the Stomp's blocks on the Floor (2026-12-11): the two
    files name their units themselves, and nothing is planned or written for a mixed pair."""
    names = {'stock.hxf': stock, 'image.hxf': image}
    monkeypatch.setattr(hp, 'device_name', lambda hxf: names[os.path.basename(str(hxf))])
    d = new_app.parent
    with pytest.raises(hp.PatchError, match=f'stock is a {stock} image, the build a {image} image: take the stock of the same unit'):
        hp.plan_inputs(str(d / 'stock.hxf'), str(d / 'image.hxf'))
    before = {p: p.read_bytes() for p in new_app.rglob('*') if p.is_file()}
    assert hp.main(['--stock', str(d / 'stock.hxf'), 'patch', '--no-sign', str(new_app), str(d / 'image.hxf')]) == 2
    assert 'take the stock of the same unit' in capsys.readouterr().err
    assert before == {p: p.read_bytes() for p in new_app.rglob('*') if p.is_file()}


@pytest.mark.parametrize('why', ('unit', 'base'))
def test_check_and_probe_refuse_what_patch_refuses(new_app, monkeypatch, why):
    """HX_STOMP_HXF is the default stock: a probe of a Floor build without --stock tried the two units' differences on the Floor. And
    a base with changes of its own hides them, in all three. Refused before anything is sent."""
    d = new_app.parent
    image, stock, sent = str(d / 'image.hxf'), str(d / 'stock.hxf'), []
    if why == 'unit':
        monkeypatch.setattr(hp, 'device_name', lambda hxf: {'stock.hxf': 'HX Stomp', 'image.hxf': 'Helix Floor'}[os.path.basename(str(hxf))])
    else:
        monkeypatch.setattr(hp, 'require_stock', REQUIRE_STOCK)         # the stub file is not Line 6's
    monkeypatch.setattr(hp.subprocess, 'run', lambda *a, **k: sent.append(a))
    match = 'the same unit' if why == 'unit' else 'not a 3.80.0 file from Line 6'
    for run in (lambda: hp.plan_inputs(stock, image), lambda: hp.check(str(new_app), image, stock),
                lambda: hp.probe(image, stock, log=lambda *a: None, hx_ctl='/nonexistent')):
        with pytest.raises(hp.PatchError, match=match):
            run()
    assert not sent


def _entry0(code_at):
    """A made-up Entry 0: the header and seven empty segments, the last one at code_at."""
    e0, off = bytearray(0x34), 0x34
    for dst in [0] * 6 + [code_at]:
        off += 12
        e0 += struct.pack('<3I', 0, dst, off)
    struct.pack_into('<5I', e0, 0, 0x230b0c5e, len(e0), 0, 2, 7)
    return e0


@pytest.mark.parametrize('unit', ('HX Stomp XL', 'HX Effects'))
def test_the_stock_of_the_xl_or_hx_effects_is_not_the_stomps(tmp_path, monkeypatch, unit):
    """Both passed for the HX Stomp's. A stock file is the unit its MD5 names, an XL build is known by its Entry 0."""
    kp = hp._fw()
    files = {n: tmp_path / f'{n}.hxf' for n in ('stock', 'stomp', 'xl')}
    for n, p in files.items():
        p.write_bytes(n.encode())
    builds = {str(files['stomp']): _entry0(0x28d8fa80), str(files['xl']): _entry0(0x28d92230)}
    monkeypatch.setattr(kp, 'load_l6ia_from_any', lambda p: (str(p), None))
    monkeypatch.setattr(kp, 'get_entry_swapped', lambda l6, i: builds[l6])
    monkeypatch.setattr(hp, 'device_name', DEVICE_NAME)
    monkeypatch.setattr(hp, 'require_stock', lambda hxf: None)         # the stub file is not Line 6's
    monkeypatch.setitem(hp.STOCK_MD5, hp.md5(files['stock']), unit)
    assert [hp.device_name(files[n]) for n in ('stomp', 'xl')] == ['HX Stomp', 'HX Stomp XL']
    with pytest.raises(hp.PatchError, match=f'stock is a {unit} image, the build a HX Stomp image'):
        hp.require_pair(files['stock'], files['stomp'])
    if unit == 'HX Stomp XL':                                          # the XL's stock goes with an XL build
        hp.require_pair(files['stock'], files['xl'])


def test_only_line_6s_file_is_stock(tmp_path):
    p = tmp_path / 'base.hxf'
    p.write_bytes(b'a base with changes of its own')
    with pytest.raises(hp.PatchError, match='base.hxf is not a 3.80.0 file from Line 6'):
        REQUIRE_STOCK(str(p))


def test_dsp_load_of_new_model(new_app, monkeypatch):
    monkeypatch.setattr(hp, 'dsp_costs', lambda hxf: STOCK_COSTS if os.path.basename(str(hxf)) == 'stock.hxf'
                        else STOCK_COSTS | {6: 50})
    plan = patch(new_app)
    assert plan['load']['HD2_NewOne'] == {'load': [None, 0.5]}           # new: its cost, not the like model's load
    assert hp.Catalog(str(new_app / 'Contents' / 'Resources')).defs_by_id['HD2_NewOne'][z('load')] == 0.5


def test_load_key():
    """A variant takes load or load_stereo by its suffix; a model of its own that is stereo only has load_stereo."""
    defs = [zd({'name': 'L', 'symbolicID': 'HD2_Loop12', 'load_stereo': 1.7}) | {z('params'): [EN]},
            zd({'name': 'B', 'symbolicID': 'HD2_Baz', 'load_stereo': 1.0}) | {z('params'): [EN]},
            zd({'name': 'F', 'symbolicID': 'HD2_Foo', 'load': 1.0, 'load_stereo': 2.0}) | {z('params'): [EN]}]
    cat = hp.Catalog.__new__(hp.Catalog)
    cat.defs_by_id = {hp.s_(d[z('symbolicID')]): d for d in defs}
    assert hp.load_key(cat, 'HD2_Loop12') == ('HD2_Loop12', 'load_stereo')
    assert hp.load_key(cat, 'HD2_BazMono') == ('HD2_Baz', 'load')            # none: plan_loads skips it
    assert hp.load_key(cat, 'HD2_BazStereo') == ('HD2_Baz', 'load_stereo')
    assert hp.load_key(cat, 'HD2_FooMono') == ('HD2_Foo', 'load')
    assert hp.load_key(cat, 'HD2_Foo') == ('HD2_Foo', 'load')
    assert hp.load_key(cat, 'HD2_Nope') == (None, None)


# The copy's name and icon: Info.plist, the app menu in MainMenu.nib (a keyed archive), the icon file.
INFO = {'CFBundleName': 'HX Edit', 'CFBundleIdentifier': 'com.example.edit', 'CFBundleIconFile': 'AppIcon',
        'CFBundleIconName': 'AppIcon', 'LSMultipleInstancesProhibited': True}
NIB_STRINGS = ['$null', 'HX Edit', 'About HX Edit', 'Hide HX Edit', 'Quit HX Edit', 'HX Edit Online Help', 'Edit']


def branded_app(app, monkeypatch, icon_ok=True):
    import plistlib
    (app / 'Contents' / 'Info.plist').write_bytes(plistlib.dumps(INFO))
    (app / 'Contents' / 'Resources' / 'Base.lproj').mkdir()
    nib = {'$archiver': 'NSKeyedArchiver', '$version': 100000, '$top': {'root': plistlib.UID(1)}, '$objects': NIB_STRINGS}
    (app / 'Contents' / 'Resources' / 'Base.lproj' / 'MainMenu.nib').write_bytes(plistlib.dumps(nib, fmt=plistlib.FMT_BINARY))

    def icon(a, icns, label=hp.ICON_LABEL):
        if not icon_ok:
            raise OSError('no osascript')
        open(icns, 'wb').write(b'icns')
    monkeypatch.setattr(hp, 'make_icon', icon)
    return app


def test_brand(app, monkeypatch):
    import plistlib
    branded_app(app, monkeypatch)
    d = app.parent
    assert any('called HX Edit' in b for b in hp.check(str(app), str(d / 'image.hxf'), str(d / 'stock.hxf')))
    patch(app)
    r = app / 'Contents' / 'Resources'
    info = plistlib.loads((app / 'Contents' / 'Info.plist').read_bytes())
    assert info == {k: v for k, v in INFO.items() if k != 'CFBundleIconName'} | {
        'CFBundleName': 'LoXtra Edit Stomp', 'CFBundleDisplayName': 'LoXtra Edit Stomp', 'CFBundleIconFile': 'LoXtraEdit'}
    assert info['CFBundleIdentifier'] == INFO['CFBundleIdentifier']          # never both running at once
    assert (r / 'LoXtraEdit.icns').read_bytes() == b'icns'
    nib = plistlib.loads((r / 'Base.lproj' / 'MainMenu.nib').read_bytes())
    assert nib['$objects'] == ['$null', 'LoXtra Edit Stomp', 'About LoXtra Edit Stomp', 'Hide LoXtra Edit Stomp',
                               'Quit LoXtra Edit Stomp', 'HX Edit Online Help', 'Edit']
    assert json.loads((r / 'hxtra-knobs.json').read_text())['branded'] == [
        'icon LoXtraEdit.icns', 'Info.plist LoXtra Edit Stomp', 'MainMenu.nib 4 menu items']
    assert not any('called' in b for b in hp.check(str(app), str(d / 'image.hxf'), str(d / 'stock.hxf')))


def test_brand_without_icon_keeps_hx_edits(app, monkeypatch):
    import plistlib
    branded_app(app, monkeypatch, icon_ok=False)
    hp.patch_app(str(app), str(app.parent / 'image.hxf'), str(app.parent / 'stock.hxf'), sign=False,
                 log=lambda *a: None, name='My Edit')
    info = plistlib.loads((app / 'Contents' / 'Info.plist').read_bytes())
    assert (info['CFBundleName'], info['CFBundleIconFile'], info['CFBundleIconName']) == ('My Edit', 'AppIcon', 'AppIcon')


def test_brand_icon_later(app, monkeypatch):
    # The setup page (web/firmware-worker.js) patches in Pyodide, which can't draw the icon: its installer draws it on the Mac.
    import plistlib
    branded_app(app, monkeypatch, icon_ok=False)                  # make_icon would raise: it must not be called
    hp.patch_app(str(app), str(app.parent / 'image.hxf'), str(app.parent / 'stock.hxf'), sign=False,
                 log=lambda *a: None, icon='later')
    r = app / 'Contents' / 'Resources'
    info = plistlib.loads((app / 'Contents' / 'Info.plist').read_bytes())
    assert info['CFBundleIconFile'] == 'LoXtraEdit' and 'CFBundleIconName' not in info
    assert not (r / 'LoXtraEdit.icns').exists()
    assert json.loads((r / 'hxtra-knobs.json').read_text())['branded'][0] == 'icon LoXtraEdit.icns (made by the installer)'


# A donor model the unit lists elsewhere (DONOR_PLACES): upstream's NAM on Xenomorph Fuzz Mono, under Amp > NAM.
AMP1 = {'id': 'HD2_Amp1', 'name': 'Amp1', 'image': 'a.png', 'params': [{'Drive': None}]}
RELABELED = DON_CAT | {'name': 'NAM Lite', 'params': [{'Gain': 'Input'}, {'Clip': 'Polarity'}, {'MinF': 'Model'}]}


def moved_app(app, monkeypatch, nam_sub=None, don_first=False):
    r = app / 'Contents' / 'Resources'
    cat = json.loads(json.dumps(CAT))
    mono, stereo = cat['categories'][0]['subcategories']
    mono['id'], stereo['id'] = 4, 5
    mono['models'].insert(0 if don_first else len(mono['models']), DON_CAT)
    stereo['models'].append({'id': 'HD2_Don', 'use_subcategory': 4})
    subs = [{'name': 'Guitar', 'id': 1, 'models': [AMP1]}] + ([{'name': 'NAM', 'id': 7, 'models': [nam_sub]}] if nam_sub else [])
    cat['categories'].append({'name': 'Amp', 'subcategories': subs})
    (r / 'HX_ModelCatalog.json').write_text(cat_json_text(cat))
    assert json.loads((r / 'HX_ModelCatalog.json').read_text()) == cat
    (r / 'HX_ModelCatalog.bin').write_bytes(hp.pack(zcat(cat)))
    (r / 'HelixModelDefs.bin').write_bytes(hp.pack(DEFS + [DON_DEF]))
    (r / 'Helix.sym').write_text(sym_text(SYM + [('HD2_DonMono', ['Gain', 'Clip', 'MinF']),
                                                 ('HD2_DonStereo', ['Gain', 'Clip', 'MinF'])]))
    set_donor_image(monkeypatch, NAM())
    monkeypatch.setattr(hp, 'DONOR_PLACES', {'HD2_Nam': ('Amp', 'NAM')})
    return app


@pytest.mark.parametrize('don_first', [False, True])
def test_donor_moved(app, monkeypatch, don_first):
    moved_app(app, monkeypatch, don_first=don_first)
    d = app.parent
    chk = lambda: [b for b in hp.check(str(app), str(d / 'image.hxf'), str(d / 'stock.hxf')) if b.startswith('HD2_Nam')]
    assert any('0 entries of HD2_Don in Amp > NAM' in b for b in chk())
    plan = patch(app)
    assert plan['relabel']['HD2_Nam']['place'] == ('Amp', 'NAM', 2)          # a new subcategory: next free id
    cat = hp.Catalog(str(app / 'Contents' / 'Resources'))
    want = [('Stereo', DON_CAT), ('NAM', RELABELED)]       # gone from Mono; the stereo stub became the original
    assert cat.json_occ('HD2_Don') == want
    assert cat.bin_occ('HD2_Don') == [(s, zcat(m)) for s, m in want]
    amp = cat.cat_json['categories'][-1]['subcategories']
    assert amp == [{'name': 'Guitar', 'id': 1, 'models': [AMP1]}, {'name': 'NAM', 'id': 2, 'models': [RELABELED]}]
    assert [m['id'] for m in cat.cat_json['categories'][0]['subcategories'][0]['models']] == ['HD2_Foo', 'HD2_Bar', 'HD2_Baz']
    assert cat.defs_by_id['HD2_Don'] == DON_DEF                                # .hlx files unchanged
    assert chk() == []
    assert patch(app) is None


def test_donor_moved_into_existing_subcategory(app, monkeypatch):
    other = {'id': 'HD2_Other', 'name': 'Other', 'image': 'o.png', 'params': [{'A': None}]}
    moved_app(app, monkeypatch, nam_sub=other)
    plan = patch(app)
    assert plan['relabel']['HD2_Nam']['place'] == ('Amp', 'NAM', 7)
    cat = hp.Catalog(str(app / 'Contents' / 'Resources'))
    assert cat.cat_json['categories'][-1]['subcategories'][1] == {'name': 'NAM', 'id': 7, 'models': [other, RELABELED]}
    assert cat.bin_occ('HD2_Don') == [(s, zcat(m)) for s, m in cat.json_occ('HD2_Don')]
    assert cat.cat_bin[z('categories')][-1][z('subcategories')][1] == zcat({'name': 'NAM', 'id': 7, 'models': [other, RELABELED]})


def test_check_finds_donor_left_in_place(app, monkeypatch):
    """A copy patched before the move (the entry relabeled in Distortion > Mono) does not fit."""
    moved_app(app, monkeypatch)
    monkeypatch.setattr(hp, 'DONOR_PLACES', {})
    patch(app)
    monkeypatch.setattr(hp, 'DONOR_PLACES', {'HD2_Nam': ('Amp', 'NAM')})
    d = app.parent
    bad = [b for b in hp.check(str(app), str(d / 'image.hxf'), str(d / 'stock.hxf')) if b.startswith('HD2_Nam')]
    assert any('0 entries of HD2_Don in Amp > NAM' in b for b in bad), bad


# Windows: HX Edit is a folder, HX Edit.exe next to res/ with the same catalog files (C:\Program Files (x86)\Line6\HX Edit).
TEXT_FILES = ('Helix.sym', 'HX_ModelCatalog.json', 'HelixControls.json')


def win_copy(app, name='HX Edit', crlf=False, uninstaller=False):
    """The made-up catalog of APP laid out as Windows installs HX Edit (text files with CRLF if CRLF)."""
    w = app.parent / name
    (w / 'res').mkdir(parents=True)
    for p in (app / 'Contents' / 'Resources').iterdir():
        if p.is_file():
            data = p.read_bytes()
            (w / 'res' / p.name).write_bytes(data.replace(b'\n', b'\r\n') if crlf and p.name in TEXT_FILES else data)
    (w / 'HX Edit.exe').write_bytes(b'MZ exe')
    if uninstaller:
        (w / 'HX Edit Uninstaller.exe').write_bytes(b'MZ uninstaller')
    return w


def res_files(w):
    return {p.name: p.read_bytes() for p in (w / 'res').iterdir() if p.name != hp.MARKER}


def test_layout(app):
    w = win_copy(app)
    assert (hp.layout(str(app)), hp.layout(str(w))) == ('mac', 'win')
    assert hp.resources(str(w)) == str(w / 'res')
    with pytest.raises(hp.PatchError):
        hp.layout(str(app.parent))


def test_win_patch_equals_mac(app):
    w = win_copy(app)
    patch(app)
    patch(w)
    mac = {n: b for n, b in files(app).items() if n != hp.MARKER}
    assert res_files(w) == mac
    assert (w / 'HX Edit.exe').read_bytes() == b'MZ exe'                     # no More Blocks: never touched
    d = app.parent
    same = lambda a: [b.replace(str(a), '<app>') for b in hp.check(str(a), str(d / 'image.hxf'), str(d / 'stock.hxf'))]
    assert same(w) == same(app)                                              # check finds on Windows what it finds on the Mac
    assert patch(w) is None                                                  # idempotent as on the Mac


def test_win_on_the_setup_page(app):
    """The setup page's patch and check of a Windows copy, HX Edit.exe in it, with only the files the page loads (SOURCES)."""
    root, d = Path(hp.__file__).resolve().parent.parent, app.parent
    worker = (root / 'web' / 'firmware-worker.js').read_text()
    page = d / 'repo'
    for p in re.findall(r'"([^"]+)"', worker.split('var SOURCES')[1].split('];')[0]):
        (page / p).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(root / p, page / p)
    lines = worker.split('var HXEDIT = [')[1].split('].join("\\n");')[0]
    code = '\n'.join(ast.literal_eval('[' + lines + ']')).replace('/repo', page.as_posix())
    pids = {m['name']: i for i, m in enumerate(STOCK)} | {'HD2_NewOne': 6}
    code += f"""
models = {{'stock.hxf': {STOCK!r}, 'image.hxf': {IMAGE!r}}}
H.e3_models = lambda p: models[os.path.basename(p)]
H.model_pids = lambda hxf, ms: {{m['name']: {pids!r}[m['name']] for m in ms}}
H.device_name, H.require_stock = lambda hxf: 'HX Stomp', lambda hxf: None
H.dsp_costs, H.browser_pids, H.pad_labels = lambda hxf: {{}}, lambda hxf: set(), lambda hxf: None
H.takes_rows = H.keeps_names = lambda hxf: True
H.takes_six = lambda hxf: False
print(hxedit({str(win_copy(app))!r}, {str(d / 'image.hxf')!r}, {str(d / 'stock.hxf')!r}, 'model'))
"""
    r = subprocess.run([sys.executable, '-I', '-c', code], cwd=d, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    res = json.loads(r.stdout)
    assert res['layout'] == 'win' and 'res/HelixModelDefs.bin' in res['changed']
    assert 'HX Edit.exe' not in res['changed'] and 'not a program this knows' in res['report'] + str(res['problems'])


def test_win_crlf_kept(app):
    w = win_copy(app, crlf=True)
    before = res_files(w)
    patch(app)
    patch(w)
    for n, b in files(app).items():
        if n == hp.MARKER:
            continue
        assert res_files(w)[n] == (b.replace(b'\n', b'\r\n') if n in TEXT_FILES else b), n
    assert b'\n' not in res_files(w)['Helix.sym'].replace(b'\r\n', b'')     # no bare LF slipped in
    assert res_files(w)['Helix.sym'] != before['Helix.sym']
    d = app.parent
    same = lambda a: [b.replace(str(a), '<app>') for b in hp.check(str(a), str(d / 'image.hxf'), str(d / 'stock.hxf'))]
    assert same(w) == same(app)                                              # check finds on Windows what it finds on the Mac


def test_mixed_line_endings_refused(app):
    w = win_copy(app)
    sym = w / 'res' / 'Helix.sym'
    sym.write_bytes(sym.read_bytes().replace(b'\n', b'\r\n', 1))
    with pytest.raises(hp.PatchError, match='mixed line endings'):
        hp.Catalog(str(w / 'res'))


def test_win_installed_refused(app):
    inst = win_copy(app, uninstaller=True)
    d = app.parent
    assert hp.installed(str(inst))
    assert any('installed HX Edit' in b for b in hp.check(str(inst), str(d / 'image.hxf'), str(d / 'stock.hxf')))
    assert hp.main(['--stock', str(d / 'stock.hxf'), 'patch', str(inst), str(d / 'image.hxf')]) == 2
    assert not (inst / 'res' / hp.MARKER).exists()
    copy = d / 'LoXtra Edit'
    assert hp.main(['--stock', str(d / 'stock.hxf'), 'patch', str(copy), str(d / 'image.hxf'), '--from', str(inst)]) == 0
    assert not (copy / 'HX Edit Uninstaller.exe').exists() and not hp.installed(str(copy))
    assert (copy / 'res' / hp.MARKER).exists() and not (inst / 'res' / hp.MARKER).exists()
    assert hp.main(['--stock', str(d / 'stock.hxf'), 'patch', str(copy), str(d / 'image.hxf'), '--from', str(inst)]) == 2


def test_win_never_signed(app, monkeypatch):
    w = win_copy(app)
    monkeypatch.setattr(hp.sys, 'platform', 'darwin')
    monkeypatch.setattr(hp, 'brand_win', lambda *a, **k: [])
    monkeypatch.setattr(hp.subprocess, 'run', lambda *a, **k: pytest.fail(f'ran {a[0]}'))
    hp.patch_app(str(w), str(app.parent / 'image.hxf'), str(app.parent / 'stock.hxf'), sign=True, log=lambda *a: None)


def test_win_brand_elsewhere_leaves_it_out(app, monkeypatch):
    w = win_copy(app)
    monkeypatch.setattr(hp.sys, 'platform', 'darwin')
    log = []
    hp.patch_app(str(w), str(app.parent / 'image.hxf'), str(app.parent / 'stock.hxf'), sign=False, log=log.append)
    assert json.loads((w / 'res' / hp.MARKER).read_text())['branded'] == []
    assert any('made on Windows' in m for m in log)
    assert sorted(p.name for p in w.iterdir()) == ['HX Edit.exe', 'res']


@pytest.mark.parametrize('icon_ok', [True, False])
def test_win_brand(app, monkeypatch, icon_ok):
    w = win_copy(app)
    appdata = app.parent / 'AppData'
    monkeypatch.setattr(hp.sys, 'platform', 'win32')
    monkeypatch.setenv('APPDATA', str(appdata))
    made = []

    def icon(exe, ico, label=hp.ICON_LABEL):
        assert (exe, label) == (str(w / 'HX Edit.exe'), 'LoXtra')
        if not icon_ok:
            raise OSError('no powershell')
        open(ico, 'wb').write(b'ico')
    monkeypatch.setattr(hp, 'make_icon_win', icon)
    monkeypatch.setattr(hp, 'make_shortcut', lambda lnk, exe, ico, name: made.append((lnk, exe, ico, name)))
    hp.patch_app(str(w), str(app.parent / 'image.hxf'), str(app.parent / 'stock.hxf'), sign=True, log=lambda *a: None)
    start = str(appdata / 'Microsoft' / 'Windows' / 'Start Menu' / 'Programs' / 'LoXtra Edit Stomp.lnk')
    ico = str(w / 'LoXtraEdit.ico') if icon_ok else str(w / 'HX Edit.exe')
    assert made == [(str(w / 'LoXtra Edit Stomp.lnk'), str(w / 'HX Edit.exe'), ico, 'LoXtra Edit Stomp'),
                    (start, str(w / 'HX Edit.exe'), ico, 'LoXtra Edit Stomp')]
    branded = json.loads((w / 'res' / hp.MARKER).read_text())['branded']
    assert branded == (['icon LoXtraEdit.ico'] if icon_ok else []) + [f'shortcut {m[0]}' for m in made]
    assert (w / 'HX Edit.exe').read_bytes() == b'MZ exe'


def test_win_brand_icon_later(app, monkeypatch):
    w = win_copy(app)
    monkeypatch.setattr(hp.sys, 'platform', 'win32')
    monkeypatch.setattr(hp, 'make_icon_win', lambda *a: pytest.fail('icon made'))
    monkeypatch.setattr(hp, 'make_shortcut', lambda *a: pytest.fail('shortcut made'))
    hp.patch_app(str(w), str(app.parent / 'image.hxf'), str(app.parent / 'stock.hxf'), sign=False,
                 log=lambda *a: None, icon='later')
    assert json.loads((w / 'res' / hp.MARKER).read_text())['branded'] == [
        'icon LoXtraEdit.ico and shortcut LoXtra Edit Stomp.lnk (made by the installer)']


@pytest.mark.parametrize('device, name', [('HX Stomp', 'LoXtra Edit Stomp'), ('HX Stomp XL', 'LoXtra Edit Stomp XL'),
                                          ('Helix Floor', 'LoXtra Edit Floor'), ('HX Effects', 'LoXtra Edit HX Effects')])
def test_copy_name(monkeypatch, device, name):
    """A copy fits one unit: its name says which, so that two lie side by side."""
    monkeypatch.setattr(hp, 'device_name', lambda image: device)
    assert hp.copy_name('image.hxf') == name


def test_unhide(app, monkeypatch):
    """A model HX Edit's catalog hides and the image lists, stock not (the Transient Shaper): both catalog files lose its
    "hidden", in every occurrence, and nothing else changes; check() finds a copy that still hides it."""
    r = app / 'Contents' / 'Resources'
    cat = json.loads(json.dumps(CAT))
    for sub in cat['categories'][0]['subcategories']:
        for m in sub['models']:
            if m['id'] == 'HD2_Baz':
                m['hidden'] = True
    text = cat_json_text(cat).replace('"image": "z.png",\n', '"image": "z.png",\n              "hidden": true,\n')
    assert text.count('"hidden": true') == 2
    (r / 'HX_ModelCatalog.json').write_text(text)
    (r / 'HX_ModelCatalog.bin').write_bytes(hp.pack(zcat(cat)))
    assert json.loads(text) == cat
    listed = {'stock.hxf': {0, 1, 2, 5}, 'image.hxf': {0, 1, 2, 3, 4, 5}}     # 3, 4: HD2_BazMono and HD2_BazStereo
    monkeypatch.setattr(hp, 'browser_pids', lambda hxf: listed[os.path.basename(str(hxf))])
    bad = hp.check(str(app), str(app.parent / 'image.hxf'), str(app.parent / 'stock.hxf'))
    assert any('HD2_Baz: the image lists it' in b for b in bad)
    plan = patch(app)
    assert plan['unhide'] == {'HD2_Baz': [3, 4]}
    after = files(app)
    new = after['HX_ModelCatalog.json'].decode()
    assert '"hidden"' not in new and new.count('\n') == text.count('\n') + 7 - 2       # Foo, Bar, Baz's knobs (test_patch)
    occ = hp.Catalog(str(r)).bin_occ('HD2_Baz')
    assert len(occ) == 2 and not any(z('hidden') in m for _, m in occ)
    assert json.loads((r / 'hxtra-knobs.json').read_text())['unhidden'] == {'HD2_Baz': [3, 4]}
    assert not any('hides it' in b for b in hp.check(str(app), str(app.parent / 'image.hxf'), str(app.parent / 'stock.hxf')))


def test_unhide_leaves_models_stock_lists(app, monkeypatch):
    monkeypatch.setattr(hp, 'browser_pids', lambda hxf: {3, 4})       # listed by stock as well: HX Edit's choice stays
    assert patch(app)['unhide'] == {}


def test_a_run_that_breaks_off_leaves_a_copy_that_says_so(app, monkeypatch):
    """Half patched, the copy takes no second run for a finished one, whichever image it is for, and check names it."""
    def breaks(*a, **k):
        raise OSError('disk full')
    with monkeypatch.context() as m:
        m.setattr(hp, 'patch_rows', breaks)
        with pytest.raises(OSError):
            patch(app)
    marker = json.loads((app / 'Contents' / 'Resources' / hp.MARKER).read_text())
    assert marker['unfinished'] is True
    with pytest.raises(hp.PatchError, match='half patched'):
        patch(app)
    assert any('half patched' in b for b in hp.check(str(app), str(app.parent / 'image.hxf'), str(app.parent / 'stock.hxf')))


def test_a_finished_copy_is_not_unfinished(app):
    patch(app)
    assert 'unfinished' not in json.loads((app / 'Contents' / 'Resources' / hp.MARKER).read_text())


def test_a_copy_that_could_not_be_signed_is_no_finished_one(app, monkeypatch):
    """The note is written before the signing, which seals it. When the signing fails, a second run does not take the copy for
    patched with nothing left to do."""
    def run(cmd, **k):
        if cmd[0] == 'codesign':
            raise subprocess.CalledProcessError(1, cmd)
        return subprocess.CompletedProcess(cmd, 0)
    d = app.parent
    with monkeypatch.context() as m:
        m.setattr(hp.sys, 'platform', 'darwin')
        m.setattr(hp.subprocess, 'run', run)
        with pytest.raises(subprocess.CalledProcessError):
            hp.patch_app(str(app), str(d / 'image.hxf'), str(d / 'stock.hxf'), sign=True, log=lambda *a: None)
    assert json.loads((app / 'Contents' / 'Resources' / hp.MARKER).read_text())['unfinished'] is True
    with pytest.raises(hp.PatchError, match='half patched'):
        patch(app)


def problems(app):
    return hp.check(str(app), str(app.parent / 'image.hxf'), str(app.parent / 'stock.hxf'))


@pytest.mark.parametrize('cut', ('', '{"image": "im', '[1]', '\udcff'))
def test_a_note_that_cannot_be_read_is_a_half_patched_copy(app, cut):
    patch(app)
    mk = app / 'Contents' / 'Resources' / hp.MARKER
    mk.write_bytes(cut.encode('utf-8', 'surrogateescape'))
    with pytest.raises(hp.PatchError, match='half patched'):
        patch(app)
    assert ['half patched' in b for b in problems(app)] == [True]
    assert hp.check_names(str(app), 'image') == hp.check_settings(str(app)) == []


def test_a_run_that_breaks_off_in_the_note_leaves_the_one_before(app, monkeypatch):
    """The finished note cannot be written (disk full): the copy still says 'unfinished'."""
    real = hr.replace_file

    def full(path, data):
        if path.endswith(hp.MARKER) and b'unfinished' not in data:
            raise OSError('disk full')
        real(path, data)
    with monkeypatch.context() as m:
        m.setattr(hr, 'replace_file', full)
        with pytest.raises(OSError):
            patch(app)
    with pytest.raises(hp.PatchError, match='half patched'):
        patch(app)


def test_every_file_of_the_copy_is_replaced_whole(app, monkeypatch, request):
    """No part of the patch writes into a file of the copy: each file, opened before the part that changes it, still reads the old
    bytes at the end. The parts themselves are stand-ins, each puts a mark of its own on the program."""
    import hxedit_globals
    import hxedit_irnames
    import hxedit_settings
    import hxedit_snaps
    program, res = app / hp.PROGRAM, app / 'Contents' / 'Resources'
    program.parent.mkdir()
    program.write_bytes(b'program')
    (res / 'Base.lproj').mkdir()
    (res / 'Base.lproj' / 'MainMenu.nib').write_bytes(plistlib.dumps({'$objects': ['HX Edit', 'Quit HX Edit']}, fmt=plistlib.FMT_BINARY))
    (app / 'Contents' / 'Info.plist').write_bytes(plistlib.dumps({'CFBundleName': 'HX Edit'}))
    for f in ('takes_rows', 'keeps_names', 'takes_six'):
        monkeypatch.setattr(hp, f, lambda image: True)
    monkeypatch.setattr(hp, 'snaps_untried', lambda *a: None)
    monkeypatch.setattr(hp.sys, 'platform', 'darwin')
    monkeypatch.setattr(hr, 'patch', lambda data: (data + b' rows', 1, {'arm64': None}))
    monkeypatch.setattr(hxedit_globals, 'patch', lambda data: (data + b' names', {'arm64': None}))
    monkeypatch.setattr(hxedit_irnames, 'plan_names', lambda plan, *a: plan.update(slot_names='program'))
    monkeypatch.setattr(hxedit_irnames, 'patch', lambda data: data + b' slots')
    monkeypatch.setattr(hxedit_settings, 'prepared', lambda path: open(path, 'rb').read() + b' window')
    monkeypatch.setattr(hxedit_settings, 'catalog', lambda image: {})
    monkeypatch.setattr(hxedit_settings, 'build', lambda out: open(out, 'wb').close())
    monkeypatch.setattr(hxedit_snaps, 'patch', lambda data: (data + b' six', {'arm64': None}))
    monkeypatch.setattr(hxedit_snaps, 'menu', lambda data: (data, None))
    monkeypatch.setattr(hp, 'make_icon', lambda app, out, *a: open(out, 'wb').close())
    held = []

    def hold():
        for path in sorted(p for p in app.rglob('*') if p.is_file()):
            f = open(path, 'rb')
            request.addfinalizer(f.close)
            held.append((path, f, path.read_bytes()))
    hold()
    for where, name in ((hp, 'patch_rows'), (hp, 'patch_names'), (hxedit_irnames, 'write'), (hp, 'patch_settings'), (hp, 'patch_snaps'),
                        (hp, 'brand_app')):
        monkeypatch.setattr(where, name, lambda *a, part=getattr(where, name), **k: (hold(), part(*a, **k))[1])
    patch(app)
    assert program.read_bytes() == b'program rows names slots window six'
    changed = {path.relative_to(app / 'Contents').as_posix() for path, _, old in held if path.read_bytes() != old}
    assert changed >= {'MacOS/HX Edit', 'Info.plist'} | {f'Resources/{n}' for n in (
        hp.MARKER, 'Base.lproj/MainMenu.nib', 'Helix.sym', 'HelixModelDefs.bin', 'HX_ModelCatalog.bin', 'HX_ModelCatalog.json')}
    assert [path.name for path, f, old in held if f.read() != old] == []


@pytest.mark.skipif(sys.platform != 'darwin' or not shutil.which('clang'), reason='needs codesign and a compiler')
def test_a_run_killed_before_the_signature_leaves_no_finished_copy(app, monkeypatch):
    """With the Mac's codesign: the finished note lies in the copy before the signature that seals it, so it counts only with
    one that holds. What a killed run leaves is the copy as it is when codesign starts."""
    d = app.parent
    (app / 'Contents' / 'MacOS').mkdir()
    (d / 'main.c').write_text('int main(void) { return 0; }')
    subprocess.run(['clang', '-o', str(app / hp.PROGRAM), str(d / 'main.c')], check=True)
    (app / 'Contents' / 'Info.plist').write_bytes(plistlib.dumps(
        {'CFBundleName': 'HX Edit', 'CFBundleExecutable': 'HX Edit', 'CFBundleIdentifier': 'test.copy', 'CFBundlePackageType': 'APPL'}))
    subprocess.run(['codesign', '--force', '--deep', '-s', '-', str(app)], check=True, capture_output=True)
    monkeypatch.setattr(hp, 'make_icon', lambda app, out, *a: open(out, 'wb').close())
    killed, real = d / 'killed.app', subprocess.run

    def run(cmd, **k):
        if cmd[:2] == ['codesign', '--force']:
            shutil.copytree(app, killed)
        return real(cmd, **k)
    sign = lambda a: hp.patch_app(str(a), str(d / 'image.hxf'), str(d / 'stock.hxf'), log=lambda *x: None)
    with monkeypatch.context() as m:
        m.setattr(hp.subprocess, 'run', run)
        assert sign(app)
    assert sign(app) is None and not any('half patched' in b for b in problems(app))          # finished: nothing to do
    assert 'unfinished' not in json.loads((killed / 'Contents' / 'Resources' / hp.MARKER).read_text())
    with pytest.raises(hp.PatchError, match='half patched.*signature'):
        sign(killed)
    assert ['signature' in b for b in problems(killed)] == [True]
    with open(app / 'Contents' / 'Resources' / 'Helix.sym', 'a') as f:                         # changed after the signing
        f.write('\n')
    with pytest.raises(hp.PatchError, match='was changed since'):
        sign(app)


def test_check_names_a_half_patched_copy_whose_catalog_is_cut(app, monkeypatch):
    """A half patched copy's catalog files may be anything (until 2027-01-01 a run that broke off in one left it cut): check
    still says what the copy is."""
    def breaks(*a, **k):
        raise OSError('disk full')
    with monkeypatch.context() as m:
        m.setattr(hp, 'patch_rows', breaks)
        with pytest.raises(OSError):
            patch(app)
    defs = app / 'Contents' / 'Resources' / 'HelixModelDefs.bin'
    defs.write_bytes(defs.read_bytes()[:len(defs.read_bytes()) // 2])
    assert any('half patched' in b for b in hp.check(str(app), str(app.parent / 'image.hxf'), str(app.parent / 'stock.hxf')))


def test_rows_noted(app, monkeypatch):
    """An image that takes both block rows: the state is noted, and a copy from before that is told to be made anew."""
    monkeypatch.setattr(hp, 'takes_rows', lambda hxf: True)
    plan = patch(app)
    marker = app / 'Contents' / 'Resources' / hp.MARKER
    old = json.loads(marker.read_text())
    assert old['rows'] == plan['rows'] and 'the program is not here' in plan['rows']
    del old['rows']
    marker.write_text(json.dumps(old))
    log = []
    assert hp.patch_app(str(app), str(app.parent / 'image.hxf'), str(app.parent / 'stock.hxf'), sign=False, log=log.append) is None
    assert any('make a new copy' in l for l in log)


# a unit for probe(): hx_ctl's get-preset and load-preset on a JSON file. `knows` values at most in the Output
# entry (more: the whole preset is dropped); a stored entry is filled up with the unit's defaults. FAKE_DROPS: every
# preset is dropped.
FAKE_CTL = '''
import json, os, shutil, sys
a, unit = sys.argv[1:], os.environ['FAKE_UNIT']
open(unit + '.pid', 'w').write(a[a.index('--pid') + 1] if '--pid' in a else 'a Stomp')
if 'get-preset' in a:
    shutil.copy(unit, a[a.index('-o') + 1])
elif 'writes' in a:
    print('0 preset writes since the unit started, ' + os.environ.get('FAKE_WRITES', 'limit 70, 70 left'))
elif os.environ.get('FAKE_FAILS'):
    sys.exit('error: the unit is gone')
else:
    d, full = json.load(open(a[-1])), json.loads(os.environ['FAKE_DEFAULTS'])
    open(os.environ['FAKE_LOG'], 'a').write(json.dumps(d['preset']['0']['22']) + '\\n')
    if os.environ.get('FAKE_DROPS'):
        sys.exit(shutil.copy(os.environ['FAKE_EMPTY'], unit) and 0)
    e = d['preset']['0']['22'][9]['20']['7']
    if len(e['4']) > len(full):
        d['preset']['0']['22'] = json.load(open(os.environ['FAKE_EMPTY']))['preset']['0']['22']
        e = d['preset']['0']['22'][9]['20']['7']
    keep = [] if os.environ.get('FAKE_IGNORE') else e['4']
    e['4'] = keep + full[len(keep):]
    e['2'] = e['3'] = len(full)
    knows = int(os.environ.get('FAKE_KNOWS', 99))                    # values a block may have, else it is dropped
    for b in d['preset']['0']['22']:
        if b['19'] == 6 and len(b['20']['11']['4']) > knows:
            b.update({'19': 8, '20': None})
    json.dump(d, open(unit, 'w'))
'''


def _output_models():
    stock = {'name': hp.OUTPUT_MODEL, 'words': [0, 0, 1], 'meta': {'presetParamCount': '2'},
             'params': [knob('pan', lo=0, hi=1, de=0.5), knob('gain', lo=-120, hi=20, de=0),
                        knob('select', 2, 0, 9, 0)]}
    image = dict(stock, meta={'presetParamCount': '5'},
                 params=stock['params'] + [knob('DIBlend', lo=-120, hi=12, de=-120), knob('DIDelay', lo=0, hi=20, de=0)])
    return stock, image


def _probe_output(monkeypatch, tmp_path, defaults, device='HX Stomp', **env):
    stock, image = _output_models()
    monkeypatch.setattr(hp, 'device_name', lambda p: device)
    monkeypatch.setattr(hp, 'require_stock', lambda p: None)
    monkeypatch.setattr(hp, 'e3_models', lambda p: [image if p == 'image' else stock])
    monkeypatch.setattr(hp, 'preset_ids', lambda p: {1: 517})
    monkeypatch.setattr(hp, 'factory_blocks', lambda s, pids: {})
    bl = [{'19': 8, '20': None} for _ in range(20)]
    bl[9] = {'19': 1, '20': {'6': 1, '7': {'2': 2, '3': 2, '4': [0.5, 0.0]}}}
    (tmp_path / 'empty.json').write_text(json.dumps({'magic': 'l6-helix\0', 'preset': {'0': {'22': bl}}}))
    bl[3] = {'19': 6, '20': {'24': {'23': False, '25': 260, '26': -1}, '9': 1, '10': True,
                             '11': {'2': 1, '3': 1, '4': [0.0]}, '12': {'2': 0, '3': 0, '4': []}}}
    (tmp_path / 'unit.json').write_text(json.dumps({'magic': 'l6-helix\0', 'preset': {'0': {'22': bl}}}))
    (tmp_path / 'ctl.py').write_text(FAKE_CTL)
    for k, v in dict(UNIT=tmp_path / 'unit.json', EMPTY=tmp_path / 'empty.json', LOG=tmp_path / 'log',
                     DEFAULTS=json.dumps(defaults), **env).items():
        monkeypatch.setenv('FAKE_' + k, str(v))
    lines = []
    res = hp.probe('image', 'stock', log=lines.append, hx_ctl=str(tmp_path / 'ctl.py'))
    return res, lines, [json.loads(s) for s in (tmp_path / 'log').read_text().splitlines()], bl


def test_block_kinds_go_by_the_stock_category_of_a_preset_id():
    """NAM A2 Lite (555) has the category amp in the image and is an effect on a stock distortion's preset ID."""
    known = {1: 17, 2: 1, 3: 8, 4: 1}
    cats = {1: 'amp', 2: 'distortion', 3: 'delay', 4: 'delay', 5: 'delay', 555: 'amp', 900: 'distortion'}
    kinds = hp.block_kinds(cats, {1: 'amp', 2: 'distortion', 3: 'delay', 4: 'delay', 5: 'delay', 555: 'distortion'}, known)
    assert kinds == known | {555: 1, 900: 1}        # 5: the delays have two kinds


def test_probe_writes_the_output_in_its_own_place(monkeypatch, tmp_path):
    res, lines, sent, before = _probe_output(monkeypatch, tmp_path, [0.5, 0.0, 0, -120.0, 0.0])
    assert res == [(hp.OUTPUT_MODEL, 517, 5, True)] and 'accepted' in lines[-1]
    assert len(sent) == 1
    assert sent[0][9] == {'19': 1, '20': {'6': 1, '7': {'2': 5, '3': 5, '4': [0.5, 0.0, 0, -87.0, 5.0]}}}
    assert [e for i, e in enumerate(sent[0]) if i != 9] == [e for i, e in enumerate(before) if i != 9]


def test_probe_output_on_stock_firmware_is_refused(monkeypatch, tmp_path):
    res, lines, sent, _ = _probe_output(monkeypatch, tmp_path, [0.5, 0.0])
    assert res[0][3] is False and 'without these knobs' in lines[-1]
    assert sent[1][9]['20']['7'] == {'2': 2, '3': 2, '4': [0.5, 0.0]}


@pytest.mark.parametrize('device, unit', [('HX Stomp', 'a Stomp'), ('Helix Floor', '0x4248')])
def test_probe_writes_to_the_images_own_unit(monkeypatch, tmp_path, device, unit):
    """With both units on USB hx_ctl takes the Stomp: a Floor image's probe has to name the Floor."""
    _probe_output(monkeypatch, tmp_path, [0.5, 0.0, 0, -120.0, 0.0], device=device)
    assert (tmp_path / 'unit.json.pid').read_text() == unit


def test_probe_refuses_a_preset_with_path_b(monkeypatch, tmp_path):
    stock, image = _output_models()
    monkeypatch.setattr(hp, 'device_name', lambda p: 'HX Stomp')
    monkeypatch.setattr(hp, 'require_stock', lambda p: None)
    monkeypatch.setattr(hp, 'e3_models', lambda p: [image if p == 'image' else stock])
    monkeypatch.setattr(hp, 'preset_ids', lambda p: {1: 517})
    monkeypatch.setattr(hp, 'factory_blocks', lambda s, pids: {})
    bl = [{'19': 8, '20': None} for _ in range(20)]
    bl[11] = {'19': 6, '20': {'24': {'23': False, '25': 260, '26': -1}, '9': 1, '10': True,
                              '11': {'2': 1, '3': 1, '4': [0.0]}, '12': {'2': 0, '3': 0, '4': []}}}
    (tmp_path / 'unit.json').write_text(json.dumps({'magic': 'l6-helix\0', 'preset': {'0': {'21': 1, '22': bl}}}))
    (tmp_path / 'ctl.py').write_text(FAKE_CTL)
    monkeypatch.setenv('FAKE_UNIT', str(tmp_path / 'unit.json'))
    monkeypatch.setenv('FAKE_LOG', str(tmp_path / 'log'))
    with pytest.raises(hp.PatchError, match='select an empty preset'):
        hp.probe('image', 'stock', log=print, hx_ctl=str(tmp_path / 'ctl.py'))
    assert not (tmp_path / 'log').exists()          # nothing written


def test_probe_output_defaults_do_not_pass_for_an_ignored_entry(monkeypatch, tmp_path):
    res, _, _, _ = _probe_output(monkeypatch, tmp_path, [0.5, 0.0, 0, -120.0, 0.0], IGNORE='1')
    assert res[0][3] is False


@pytest.fixture
def forty(monkeypatch, tmp_path):
    """40 patched block models in an empty preset; forty(drops, ...) runs the command line's probe --all on them and returns
    (exit status, probe()'s results, preset writes)."""
    n = 40
    stock = [{'name': f'M{i:02d}', 'words': [0, 0, i], 'meta': {}, 'params': [knob('drive', lo=0, hi=1, de=0.5)]} for i in range(n)]
    image = [dict(m, params=m['params'] + [knob('mix', lo=0, hi=1, de=1.0)]) for m in stock]
    monkeypatch.setattr(hp, 'e3_models', lambda p: image if p == 'image' else stock)
    monkeypatch.setattr(hp, 'preset_ids', lambda p: {i: 100 + i for i in range(n)})
    monkeypatch.setattr(hp, 'factory_blocks', lambda s, pids: {100 + i: (1, [0.5]) for i in range(n)})
    bl = [{'19': 8, '20': None} for _ in range(20)]
    bl[9] = {'19': 1, '20': {'6': 1, '7': {'2': 2, '3': 2, '4': [0.5, 0.0]}}}
    empty = json.dumps({'magic': 'l6-helix\0', 'preset': {'0': {'22': bl}}})
    (tmp_path / 'empty.json').write_text(empty)
    (tmp_path / 'ctl.py').write_text(FAKE_CTL)
    real, log = hp.probe, tmp_path / 'log'
    for k, v in dict(UNIT=tmp_path / 'unit.json', EMPTY=tmp_path / 'empty.json', LOG=log, DEFAULTS='[0.5, 0.0]').items():
        monkeypatch.setenv('FAKE_' + k, str(v))

    def run(drops, *args):
        (tmp_path / 'unit.json').write_text(empty)
        log.write_text('')
        monkeypatch.setenv('FAKE_DROPS', '1' if drops else '')
        got = []
        monkeypatch.setattr(hp, 'probe', lambda *a, **kw: got.extend(real(*a, hx_ctl=str(tmp_path / 'ctl.py'), **kw)) or got)
        status = hp.main(['--stock', 'stock', 'probe', 'image', '--all', *args])
        return status, got, len(log.read_text().splitlines())
    return run


def _sent_blocks(tmp_path):
    return [json.loads(s)[3]['20'] for s in (tmp_path / 'log').read_text().splitlines()]


def test_probe_accepts_blocks_and_sends_their_count(forty, tmp_path):
    """Key 3 of a block's values is the image's knob count, not the stock one."""
    status, res, writes = forty(False)
    assert (status, writes) == (0, 40) and all(r[3] is True for r in res)
    assert {(b['11']['2'], b['11']['3'], len(b['11']['4'])) for b in _sent_blocks(tmp_path)} == {(2, 2, 2)}


def test_probe_tells_a_build_without_the_knobs_from_a_wrong_block(forty, monkeypatch, capsys):
    monkeypatch.setenv('FAKE_KNOWS', '1')
    status, res, writes = forty(False, '--max-writes', '4')
    assert status == 1 and [r[3] for r in res[:2]] == [False] * 2 and writes == 4
    assert capsys.readouterr().out.count('stock knobs accepted: the unit runs a build without these knobs') == 2
    monkeypatch.setenv('FAKE_KNOWS', '0')
    status, res, writes = forty(False, '--max-writes', '4')
    assert status == 1 and capsys.readouterr().out.count('stock knobs dropped too: model id or block kind wrong') == 2


def test_probe_reports_an_unknown_kind_as_not_tested(forty, monkeypatch, capsys):
    monkeypatch.setattr(hp, 'factory_blocks', lambda s, pids: {})
    status, res, writes = forty(False)
    assert (status, writes) == (4, 0) and all(r[3] is None for r in res)     # 4, not 1: nothing was dropped
    assert '0 of 40 accepted, 40 not tested' in capsys.readouterr().out
    status, res, writes = forty(False, '--kind', '103=1')
    assert (status, writes) == (4, 1) and [r[0] for r in res if r[3]] == ['M03']
    status, res, writes = forty(True, '--kind', '103=1')                    # a dropped block weighs more
    assert (status, writes) == (1, 2) and [r[0] for r in res if r[3] is False] == ['M03']


def test_probe_reports_an_untested_block_before_the_limit(forty, monkeypatch, capsys):
    """Both at once: status 4, and the command that goes on from the limit is still printed."""
    kinds = hp.block_kinds
    monkeypatch.setattr(hp, 'block_kinds', lambda *a: {p: k for p, k in kinds(*a).items() if p != 100})     # M00's kind unknown
    status, res, writes = forty(False, '--max-writes', '4')
    assert status == 4 and res[0][3] is None and [r[3] for r in res[1:4]] == [True] * 3
    assert isinstance(res[-1][3], hp.NotReached) and '--from-case' in capsys.readouterr().out


def test_probe_stops_when_a_write_fails(forty, monkeypatch, capsys):
    """It read the old buffer and called the block dropped."""
    monkeypatch.setenv('FAKE_FAILS', '1')
    status, res, writes = forty(False)
    assert (status, res) == (2, [])
    assert 'load-preset failed: error: the unit is gone' in capsys.readouterr().err


def test_probe_counts_the_writes_before_it(forty, monkeypatch, capsys):
    monkeypatch.setenv('FAKE_WRITES', 'limit 70, 5 left')
    status, res, writes = forty(False)
    assert (status, writes) == (3, 4) and 'at most 5 in this run' in capsys.readouterr().out
    monkeypatch.setenv('FAKE_WRITES', 'limit 70, 1 left')
    assert forty(False)[0] == 2 and 'Restart the unit' in capsys.readouterr().err
    monkeypatch.setenv('FAKE_WRITES', 'no limit')
    assert forty(False)[::2] == (0, 40)
    monkeypatch.setenv('FAKE_WRITES', 'remaining: 5')            # not as this reads it: not taken for no limit
    assert forty(False)[::2] == (2, 0) and "cannot read" in capsys.readouterr().err


def test_probe_stops_at_the_write_limit_and_reports_the_rest_as_not_tested(forty, capsys):
    status, res, writes = forty(True)
    assert writes == 60 == hp.MAX_WRITES and status == 1
    assert [r[0] for r in res] == [f'M{i:02d}' for i in range(40)]
    assert [r[3] for r in res[:30]] == [False] * 30 and [r[3].case for r in res[30:]] == list(range(31, 41))
    assert not any(r[3] for r in res)
    out = capsys.readouterr().out
    assert out.startswith('cases 1 to 40 of 40: up to 80 preset writes, at most 60 in this run\n')
    assert out.count('DROPPED') == 30 and 'cases 31 to 40: not tested, limit reached (60 of 60 preset writes)' in out
    assert '0 of 40 accepted, 10 not tested, limit reached: do not use this patch' in out and '--from-case 31' in out


def test_probe_starts_no_case_whose_second_write_may_not_fit(forty):
    status, res, writes = forty(True, '--max-writes', '7')
    assert writes == 6 and [r[3] for r in res[:3]] == [False] * 3 and res[3][3].case == 4


def test_probes_portions_cover_every_case_once(forty, capsys):
    tested, args, runs = [], ['--max-writes', '15'], []
    while True:
        status, res, writes = forty(False, *args)
        assert writes <= 15
        runs.append(status)
        tested += [r[0] for r in res if r[3] is True]
        out = capsys.readouterr().out
        if status != 3:
            break
        assert 'do not use' not in out
        command = shlex.split(out.splitlines()[-1])
        assert command[:1] == ['python3'] and command[2:7] == ['--stock', 'stock', 'probe', 'image', '--slot']
        args = command[command.index('--max-writes'):]              # as the output says
    assert runs == [3, 3, 0] and tested == [f'M{i:02d}' for i in range(40)]
    assert 'cases before case' in out


def test_probe_refuses_a_case_or_a_limit_that_can_not_be(forty, capsys):
    for args in (('--from-case', '41'), ('--from-case', '0'), ('--max-writes', '1')):
        status, res, writes = forty(False, *args)
        assert (status, res, writes) == (2, [], 0)
    assert 'no case 41: this image has 40' in capsys.readouterr().err


# ---------------------------------------------------------------- a preset's Guitar Pad in dB (Instrument Level)

PAD = ['Global', 'Off', 'On', '-12.0 dB', '-11.5 dB', '+12.0 dB']


@pytest.fixture
def pad_app(app):
    r = app / 'Contents' / 'Resources'
    (r / 'HelixModelDefs.bin').write_bytes(hp.pack(DEFS + [zd({'name': 'Global', 'symbolicID': '@global_params'}) | {
        z('params'): [pdef('@guitarinputZ', 'Guitar In-Z', 'guitar_input_z', 0, 8, 0, 0),
                      pdef('@guitarpad', 'Guitar Pad', 'guitar_pad', 0, 2, 0, 0)]}]))
    (r / 'HelixControls.json').write_text(json.dumps(
        {'guitar_pad': {'isDiscrete': True, 'controlType': 'segmented', 'format': PAD[:3]}} | CONTROLS, indent=2) + '\n')
    return app


def test_guitar_pad(pad_app, monkeypatch):
    stock_pad = {'max': 2, 'format': PAD[:3]}

    def pad():
        cat = hp.Catalog(str(pad_app / 'Contents' / 'Resources'))
        return {'max': hp.pad_def(cat)[z('max')], 'format': cat.controls['guitar_pad']['format']}
    image, stock = str(pad_app.parent / 'image.hxf'), str(pad_app.parent / 'stock.hxf')
    monkeypatch.setattr(hp, 'pad_labels', lambda hxf: PAD if hxf == image else None)
    assert pad() == stock_pad
    assert any(b.startswith('Guitar Pad') for b in hp.check(str(pad_app), image, stock))
    before = files(pad_app)
    plan = patch(pad_app)
    assert plan['pad'] == PAD and pad() == {'max': 5, 'format': PAD}
    assert not any(b.startswith('Guitar Pad') for b in hp.check(str(pad_app), image, stock))
    hc = json.loads(files(pad_app)['HelixControls.json'])
    assert hc['guitar_pad'] == {'isDiscrete': True, 'format': PAD}              # a list: six segments do not fit
    assert {k: hc[k] for k in CONTROLS} == CONTROLS and 'hxtra_full_xover' in hc
    old = hp.unpack(before['HelixModelDefs.bin'])[-1][z('params')]
    new = hp.unpack(files(pad_app)['HelixModelDefs.bin'])[-1][z('params')]
    assert new == [old[0], old[1] | {z('max'): 5}]


def test_guitar_pad_stays_stock(pad_app):
    plan = patch(pad_app)
    assert 'pad' not in plan
    assert json.loads(files(pad_app)['HelixControls.json'])['guitar_pad']['format'] == PAD[:3]


def test_guitar_pad_in_another_form_skipped(pad_app, monkeypatch):
    r = pad_app / 'Contents' / 'Resources' / 'HelixControls.json'
    r.write_text(r.read_text().replace('"On"', '"Yes"', 1))
    monkeypatch.setattr(hp, 'pad_labels', lambda hxf: PAD)
    assert 'Guitar Pad' in patch(pad_app)['skipped']


def test_pad_labels(monkeypatch):
    """Read from the value texts an image keeps, up to the end of the rising levels."""
    import types
    from features import inst_level
    texts = inst_level.WIDENS[0][1].values
    table = b''.join(t.ljust(hp.PAD_TEXT_LEN, b'\0') for t in texts)
    head = b''.join(t.ljust(hp.PAD_TEXT_LEN, b'\0') for t in texts[:3])
    after = b''.join(inst_level.db_text(db).ljust(hp.PAD_TEXT_LEN, b'\0') for db in inst_level.LEVEL_DB)
    e0 = {'with': b'\1' * 7 + after + head + b'\1' + table + after, 'stock': b'\1' + head + b'\1' * 99}
    monkeypatch.setattr(hp, '_fw', lambda: types.SimpleNamespace(load_l6ia_from_any=lambda p: (p, None),
                                                                 get_entry_swapped=lambda l6, n: e0[l6]))
    monkeypatch.setattr(hp, 'pad_labels', PAD_LABELS)
    got = hp.pad_labels('with')
    assert len(got) == 51 and got[:4] == PAD[:4] and got[-1] == '+12.0 dB' and '+0.0 dB' not in got
    assert hp.pad_labels('stock') is None


# A donor model that is another unit's too (EXCHANGE): an entry of its own under that unit's id and knob keys.
def exchange_app(app, monkeypatch, stub=True):
    make_donor_app(app, monkeypatch, stub)
    r = app / 'Contents' / 'Resources'
    cat = json.loads((r / 'HX_ModelCatalog.json').read_text())
    cat['categories'].append({'name': 'Amp', 'id': 9, 'subcategories': [{'name': 'Guitar', 'id': 1, 'models': [
        {'id': 'HD2_Amp1', 'name': 'Amp1', 'image': 'a.png', 'params': [{'Drive': None}]}]}]})
    (r / 'HX_ModelCatalog.json').write_text(cat_json_text(cat))
    (r / 'HX_ModelCatalog.bin').write_bytes(hp.pack(zcat(cat)))
    set_donor_image(monkeypatch, NAM_LISTS())
    monkeypatch.setattr(hp, 'DONOR_PLACES', {'HD2_Nam': ('Amp', 'NAM')})
    monkeypatch.setattr(hp, 'EXCHANGE', {'HD2_Nam': ('HD2_AmpNam', {'Pol': 'Polarity', 'Model': 'Index'})})
    return app


@pytest.mark.parametrize('stub', [True, False])
def test_exchange(app, monkeypatch, stub):
    exchange_app(app, monkeypatch, stub)
    plan = patch(app)
    assert not plan['relabel'] and 'HD2_Nam' not in plan['skipped'] and plan['add']['HD2_Nam']['replaces'] == 'HD2_DonMono'
    cat = hp.Catalog(hp.resources(str(app)))
    assert hp.sym_entries(cat)[7] == ('HD2_AmpNamMono', ['Drive', 'Polarity', 'Index'])
    assert cat.defs_by_id['HD2_Don'] == DON_DEF
    assert cat.json_occ('HD2_Don') == [('Stereo', DON_CAT)] and cat.bin_occ('HD2_Don') == [('Stereo', zcat(DON_CAT))]
    want = {'id': 'HD2_AmpNam', 'name': 'NAM Lite', 'image': 'd.png',
            'params': [{'Drive': 'Input'}, {'Polarity': None}, {'Index': 'Model'}]}
    assert cat.json_occ('HD2_AmpNam') == [('NAM', want)] and cat.bin_occ('HD2_AmpNam') == [('NAM', zcat(want))]
    d = cat.defs_by_id['HD2_AmpNam']
    assert d[z('mono')] is True and d[z('stereo')] is False and cat.def_names('HD2_AmpNam')[-1] == '@enabled'
    assert hp.def_types(cat, 'HD2_AmpNam')['Index'] == 'hxtra_index'
    assert check_nam(app) == [] and patch(app) is None


def test_exchange_kept_and_older_copies(app, monkeypatch):
    """--keep-xenomorph makes no such entry; a copy from before it is told to be made anew."""
    exchange_app(app, monkeypatch)
    ex = hp.EXCHANGE
    monkeypatch.setattr(hp, 'EXCHANGE', {})
    patch(app)
    assert check_nam(app) == []
    monkeypatch.setattr(hp, 'EXCHANGE', ex)
    assert ['make a new copy' in b for b in check_nam(app)] == [True]


def test_exchange_keep(app, monkeypatch):
    exchange_app(app, monkeypatch)
    plan = patch(app, shared='keep')
    assert plan['kept'] == {'HD2_Nam': 'HD2_DonMono'} and 'HD2_Nam' not in plan['add'] and not plan['gone']
    assert check_nam(app) == []


def test_check_finds_the_donor_back(app, monkeypatch):
    exchange_app(app, monkeypatch)
    patch(app)
    r = app / 'Contents' / 'Resources'
    cat = json.loads((r / 'HX_ModelCatalog.json').read_text())
    cat['categories'][0]['subcategories'][0]['models'].append(DON_CAT)
    (r / 'HX_ModelCatalog.json').write_text(json.dumps(cat))
    assert any('still listed' in b for b in check_nam(app)), check_nam(app)


def test_exchange_model_shows_names(app, monkeypatch, tmp_path):
    """Model as a float knob of the entry gets the names of the slots where the program can take it, else its number."""
    import hxedit_irnames as hi
    exchange_app(app, monkeypatch)
    prog = tmp_path / 'prog'
    prog.write_bytes(b'x')
    for ok in (True, False):
        def change(data):
            if not ok:
                raise hi.RowsError('unknown')
            return b'y'
        monkeypatch.setattr(hi, 'patch', change)
        im = hp.plan_inputs('stock.hxf', 'image.hxf')
        plan = hp.make_plan(*im[:2], hp.Catalog(hp.resources(str(app))), 'own', im[2])
        hi.plan_names(plan, im[1], str(prog), hp.INDEX_TYPE)
        e = next(e for e in plan['add']['HD2_Nam']['def']['params'] if e['symbolicID'] == 'Index')
        assert (e['displayType'], plan['slot_names']) == ((hi.IR_SELECT, 'program') if ok else (hp.INDEX_TYPE, 'unknown'))
