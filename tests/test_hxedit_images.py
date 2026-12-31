"""tools/hxedit_patch.py against the real HX Edit and real builds: upstream HXtra (wisemandenny) as well as LoXtra.

The patcher must take every knob from the image, with nothing special for this fork, so that a copy patched for an upstream
build fits it as well. These tests need files that are not in the repository and are skipped without them:

  HX_STOMP_HXF        the stock HX Stomp 3.80.0 file
  HX_EDIT_APP         an unpatched HX Edit (3.82), e.g. /Applications/HX Edit.app; only read, never changed
  HELIX_FLOOR_HXF     the stock Helix Floor 3.80.0 file
  HXTRA_FLOOR_BASE    HX Unbound Floor's base (floor_overlay.BASES)
  HXTRA_FLOOR_HXF     a Floor build to test in place of the two made here, one on each base with every feature it takes
  HXTRA_TEST_IMAGES   built images, separated by the path separator (:), e.g. an upstream build and a bass build

Each image is patched into a copy of HX Edit's catalog files in a temporary folder (not signed), then checked."""
import json
import os
import shutil

import pytest

import floor_images as fi
import hxedit_patch as hp

pytestmark = pytest.mark.firmware

FILES = ('Helix.sym', 'HelixModelDefs.bin', 'HX_ModelCatalog.bin', 'HX_ModelCatalog.json', 'HelixControls.json')
IMAGES = [p for p in os.environ.get('HXTRA_TEST_IMAGES', '').split(os.pathsep) if p]


def _need(var):
    path = os.environ.get(var)
    if not path:
        pytest.skip(f'{var} is not set')
    if not os.path.exists(path):
        pytest.fail(f'{var}: {path} does not exist')
    return path


@pytest.fixture(params=IMAGES or [None], ids=lambda p: os.path.basename(p) if p else 'no-image')
def image(request):
    if request.param is None:
        pytest.skip('HXTRA_TEST_IMAGES is not set')
    if not os.path.exists(request.param):
        pytest.fail(f'HXTRA_TEST_IMAGES: {request.param} does not exist')
    return request.param


@pytest.fixture(scope='module', params=['stock', 'unbound'])
def floor_image(request, tmp_path_factory):
    """HXTRA_FLOOR_HXF, or a Floor build from floor_overlay on each base."""
    if os.environ.get('HXTRA_FLOOR_HXF'):
        if request.param == 'unbound':
            pytest.skip('HXTRA_FLOOR_HXF is the one image')
        return _need('HXTRA_FLOOR_HXF')
    if fi.base(request.param) is None:
        pytest.skip(f'{fi.VARS[request.param]} not set or no clang')
    path = str(tmp_path_factory.mktemp('floor') / f'{request.param}.hxf')
    fi.built(os.environ[fi.VARS[request.param]], path, fi.every(request.param))
    return path


@pytest.fixture
def stock():
    return _need('HX_STOMP_HXF')


@pytest.fixture
def hxedit():
    return _need('HX_EDIT_APP')


@pytest.fixture
def copy(tmp_path, hxedit):
    """A folder shaped like an app with a copy of HX Edit's catalog files: what the patcher reads and writes."""
    res = tmp_path / 'HX Edit copy.app' / 'Contents' / 'Resources'
    res.mkdir(parents=True)
    for n in FILES:
        shutil.copy2(os.path.join(hp.resources(hxedit), n), res / n)
    return tmp_path / 'HX Edit copy.app'


def symbols(app):
    """Helix.sym's symbols in preset ID order (an .hlx names a block by the symbol at its preset ID)."""
    with open(os.path.join(hp.resources(str(app)), 'Helix.sym'), encoding='utf-8') as f:
        return [e['symbol'] for e in json.load(f)]


def patched(copy, image, stock):
    plan = hp.patch_app(str(copy), image, stock, sign=False, log=lambda *a: None)
    assert plan is not None
    return plan


def test_every_added_knob_is_patched(copy, image, stock):
    """Each model the image gives knobs is patched (no skip), and each model only the image has is added or shown
    on its donor, so HX Edit keeps every value a block of the image holds."""
    sm, im, pids = hp.plan_inputs(stock, image)
    plan = patched(copy, image, stock)
    added = hp.added_knobs(sm, im)
    added.pop(None, None)
    assert not set(added) & set(plan['skipped']), plan['skipped']
    assert set(added) <= set(plan['models'])
    stock_names = {m['name'] for m in sm}
    only_image = {m['name'] for m in im if m['name'] not in stock_names and m['name'] in pids[1]}
    unplaced = only_image - set(plan['add']) - set(plan['relabel'])
    assert not unplaced, f'models only the image has that HX Edit would drop: {sorted(unplaced)}'


def test_patched_copy_fits(copy, image, stock):
    patched(copy, image, stock)
    assert hp.check(str(copy), image, stock) == []
    assert hp.patch_app(str(copy), image, stock, sign=False, log=lambda *a: None) is None    # a second run changes nothing


def test_hlx_symbols_stay_stock(copy, image, stock, hxedit):
    """Exports name blocks as stock HX Edit does: Helix.sym keeps every stock symbol at its preset ID; only a preset
    ID the image gives a new model (the Metronome) gets that model's symbol. So .hlx files go both ways between
    the patched copy and stock HX Edit, and between upstream and bass builds."""
    before = symbols(hxedit)
    plan = patched(copy, image, stock)
    after = symbols(copy)
    assert len(after) == len(before)
    changed = {i: (b, a) for i, (b, a) in enumerate(zip(before, after)) if a != b}
    assert set(changed) == {a['pid'] for a in plan['add'].values()}, changed
    for name, a in plan['add'].items():
        want = hp.EXCHANGE[name][0] + 'Mono' if name in hp.EXCHANGE else hp.new_model_symbol(name)
        assert changed[a['pid']] == (a['replaces'], want)


def test_installed_hx_edit_untouched(copy, image, stock, hxedit):
    res = hp.resources(hxedit)
    before = {n: hp.md5(os.path.join(res, n)) for n in FILES}
    patched(copy, image, stock)
    assert {n: hp.md5(os.path.join(res, n)) for n in FILES} == before


def loads(app):
    """{(defs id, key): load in %} of an app's HelixModelDefs.bin."""
    cat = hp.Catalog(hp.resources(str(app)))
    return {(did, k): d[hp.z(k)] for did, d in cat.defs_by_id.items() for k in ('load', 'load_stereo') if hp.z(k) in d}


def test_dsp_load_follows_the_image(copy, image, stock, hxedit):
    """HX Edit counts DSP from its loads; the patched copy's loads differ from stock HX Edit's exactly by what the
    image's Table 1 adds per model (moved by the difference, a model the image adds at its cost), nothing else moves."""
    before = loads(hxedit)
    plan = patched(copy, image, stock)
    after = loads(copy)
    sc, ic = hp.dsp_costs(stock), hp.dsp_costs(image)
    cat = hp.Catalog(hp.resources(hxedit))
    entries = hp.sym_entries(cat)
    added = {a['pid'] for a in plan['add'].values()}
    want = {}
    for pid, cost in ic.items():
        if sc.get(pid) == cost or pid in added or pid >= len(entries):
            continue
        did, key = hp.load_key(cat, entries[pid][0])
        if (did, key) in before:
            want[(did, key)] = round(before[(did, key)] + (cost - sc[pid]) / 100, 2)
    moved = {k: round(v, 2) for k, v in after.items() if k in before and abs(v - before[k]) > 1e-6}
    assert moved == want
    for a in plan['add'].values():
        assert round(after[(a['did'], 'load')], 2) == round(ic[a['pid']] / 100, 2)


def test_nam_has_an_entry_of_its_own(copy, image, stock, hxedit):
    """NAM A2 Lite on the Stomp: the Floor's id and knob keys (EXCHANGE), a mono effect; Xenomorph Fuzz's definition stays
    HX Edit's own, its Mono variant leaves the browser."""
    plan = patched(copy, image, stock)
    if not plan['gone']:
        pytest.skip('the image puts no model on a stock preset id')
    assert hp.check(str(copy), image, stock) == []
    orig, cat = hp.Catalog(hp.resources(hxedit)), hp.Catalog(hp.resources(str(copy)))
    for name, r in plan['gone'].items():
        did = plan['add'][name]['did']
        assert cat.defs_by_id[r['did']] == orig.defs_by_id[r['did']]
        assert [s for s, _ in cat.json_occ(r['did'])] == [s for s, _ in cat.bin_occ(r['did'])] == ['Stereo']
        assert [s for s, _ in cat.json_occ(did)] == [s for s, _ in cat.bin_occ(did)] == ['NAM']
        assert cat.def_names(did) == plan['add'][name]['names'] + ['@enabled']


def nam_knobs(tmp_path, hxedit, image, stock):
    """{knob key: (min, max)} of NAM A2 Lite in a copy for IMAGE, or a skip."""
    app = tmp_path / 'x.app'
    res = app / 'Contents' / 'Resources'
    res.mkdir(parents=True)
    for n in FILES:
        shutil.copy2(os.path.join(hp.resources(hxedit), n), res / n)
    patched(app, image, stock)
    cat = hp.Catalog(str(res))
    if 'HD2_AmpNAMLite' not in cat.defs_by_id:
        pytest.skip('this build has no NAM')
    return {hp.s_(q[hp.z('symbolicID')]): (q[hp.z('min')], q[hp.z('max')]) for q in cat.def_params('HD2_AmpNAMLite')}


def test_nam_moves_between_stomp_and_floor(tmp_path, hxedit, image, stock, floor_image):
    """One id in both copies; of the knobs, seven under one key with the same range (Model: the Floor's 1..128 lie in the
    Stomp's 0..1000), the others under keys the other unit does not have, so HX Edit leaves them out."""
    a = nam_knobs(tmp_path / 'stomp', hxedit, image, stock)
    b = nam_knobs(tmp_path / 'floor', hxedit, floor_image, _need('HELIX_FLOOR_HXF'))
    both = {k for k in a if k in b and k[0] != '@'}
    assert both == {'Index', 'Drive', 'Bass', 'Mid', 'Treble', 'ChVol', 'Polarity'}
    assert set(a) - both == {'MidFreq', 'Q', 'HighCut', '@enabled'}
    assert set(b) - both == {'Presence', '@enabled', '@bypassvolume'}
    assert all(a[k] == b[k] for k in both - {'Index'})          # False == 0, True == 1
    assert a['Index'][0] <= b['Index'][0] and b['Index'][1] <= a['Index'][1]


def test_keep_xenomorph(copy, image, stock, hxedit):
    """--keep-xenomorph: the donor's definition and catalog entries stay HX Edit's own, the copy fits the image."""
    plan = hp.patch_app(str(copy), image, stock, sign=False, log=lambda *a: None, shared='keep')
    if not plan['kept']:
        pytest.skip('the image puts no model on a stock preset id')
    assert plan['relabel'] == {}
    assert hp.check(str(copy), image, stock) == []
    orig, after = hp.Catalog(hp.resources(hxedit)), hp.Catalog(hp.resources(str(copy)))
    for name, donor in plan['kept'].items():
        did = orig.defs_id(donor)
        assert hp.def_types(after, did) == hp.def_types(orig, did)
        assert after.json_occ(did) == orig.json_occ(did) and after.bin_occ(did) == orig.bin_occ(did)


# ---------------------------------------------------------------- Helix Floor (floor_overlay builds)

# preset ids of the models a Floor build may add
FLOOR_NEW = {'HD2_AmpNAMLite': 380, 'HD2_ClickMetronomeMono': 381, 'HD2_Phone': 605, 'HD2_Midi': 518}


def test_floor_copy_holds_the_builds_features(copy, floor_image):
    """A Floor build (floor_overlay) patched from the stock Floor (HELIX_FLOOR_HXF): the copy gets the
    build's knobs, models and DSP loads and nothing of the Stomp, no Metronome on preset ID 181 (the Floor's output
    block), no donor relabel on 555. A Stomp stock against a Floor build is refused: a copy patched for the Stomp drops
    every block the Floor is sent (HX Edit bass.5 on the Floor, 2026-12-11)."""
    image, stock = floor_image, _need('HELIX_FLOOR_HXF')
    assert hp.device_name(image) == hp.device_name(stock) == 'Helix Floor'
    before = symbols(copy)
    plan = patched(copy, image, stock)
    assert not plan['relabel'] and not plan['new_models'] and not plan['skipped'], plan
    names = {m['name'] for m in hp.e3_models(image)}
    assert {n: a['pid'] for n, a in plan['add'].items()} == {n: p for n, p in FLOOR_NEW.items() if n in names}
    assert all(p in {a['pid'] for a in plan['add'].values()} for p, (a, b) in enumerate(zip(before, symbols(copy))) if a != b)
    assert hp.check(str(copy), image, stock) == []
    stomp = os.environ.get('HX_STOMP_HXF')
    if stomp:
        with pytest.raises(hp.PatchError):
            hp.plan_inputs(stomp, image)


def test_floor_nam_as_an_amp(copy, floor_image):
    """The Floor's NAM A2 Lite in the copy has the form of HX Edit's own amps, not the mono form of the effects."""
    image, stock = floor_image, _need('HELIX_FLOOR_HXF')
    if 'HD2_AmpNAMLite' not in {m['name'] for m in hp.e3_models(image)}:
        pytest.skip('this build has no NAM')
    patched(copy, image, stock)
    cat = hp.Catalog(hp.resources(str(copy)))
    s, z = hp.s_, hp.z
    d, like = cat.defs_by_id['HD2_AmpNAMLite'], cat.defs_by_id['HD2_AmpBritPlexiBrt']
    assert set(map(s, d)) == set(map(s, like)) - {'cablink', 'ircablink'} and d[z('category')] == like[z('category')]
    assert cat.def_names('HD2_AmpNAMLite') == cat.sym['HD2_AmpNAMLite'] + ['@enabled', '@bypassvolume']
    q = {s(p[z('symbolicID')]): p for p in d[z('params')]}
    assert (q['Index'][z('min')], q['Index'][z('max')], q['Index'][z('default')], q['Index'][z('valueType')]) == (1, 128, 1, 0)
    kind = s(q['Index'][z('displayType')])
    assert cat.controls[kind].get('isDiscrete'), 'HX Edit leaves out an int knob whose type is not discrete'
    assert s(q['Drive'][z('name')]) == 'Input' and s(q['Polarity'][z('displayType')]) == 'polarity'
    assert abs(d[z('load')] - hp.dsp_costs(image)[380] / 100) < 1e-4
    for o, binary in ((cat.cat_json, False), (cat.cat_bin, True)):
        amp = hp._subcategories(o, 'Amp', binary)
        K = z if binary else (lambda k: k)
        assert [(s(x[K('name')]), x[K('id')]) for x in amp] == [('Guitar', 1), ('Bass', 2), ('NAM', 3)]
        assert [s(m[K('id')]) for m in amp[2][K('models')]] == ['HD2_AmpNAMLite']


def test_floor_guitar_pad(copy, floor_image):
    """The Guitar Pad's levels found in a Floor build with Instrument Level are the module's own, one text a value."""
    import patch_floor_inst_level as il
    image, stock = floor_image, _need('HELIX_FLOOR_HXF')
    assert hp.pad_labels(stock) is None
    sites = {va: entry for va, _, entry, _, _ in il.JUMPS}
    assert [sites[va] for va in hp.FLOOR_PAD_JUMPS] == ['il_select', 'il_text']
    labels = hp.pad_labels(image)
    if labels is None:
        pytest.skip('this build has no Instrument Level')
    assert len(labels) == il.PAD_TOP + 1 and labels[:4] == ['Global', 'Off', 'On', '-12.0 dB'] and labels[-1] == '+12.0 dB'
    assert patched(copy, image, stock)['pad'] == labels


def test_changed_base_as_stock_refused(copy):
    """A Floor build measured against the changed base it sits on (Unbound's) hid the base's NAM: refused by the base
    alone, whatever the image."""
    image = base = _need('HXTRA_FLOOR_BASE')
    with pytest.raises(hp.PatchError, match='not a 3.80.0 file from Line 6'):
        hp.patch_app(str(copy), image, base, sign=False, log=lambda *a: None)
    with pytest.raises(hp.PatchError, match='not a 3.80.0 file from Line 6'):
        hp.check(str(copy), image, base)


@pytest.mark.parametrize('crlf', [False, True], ids=['lf', 'crlf'])
def test_windows_copy_patched_as_the_mac_copy(copy, image, stock, tmp_path, crlf):
    """HX Edit on Windows is a folder: HX Edit.exe next to res/ with the same catalog files. Patched for the same image,
    res/ ends up byte for byte as the Mac copy's Resources (with CRLF text files: the same, line endings kept)."""
    text = ('Helix.sym', 'HX_ModelCatalog.json', 'HelixControls.json')
    win = tmp_path / 'HX Edit'
    (win / 'res').mkdir(parents=True)
    for n in FILES:
        data = (copy / 'Contents' / 'Resources' / n).read_bytes()
        (win / 'res' / n).write_bytes(data.replace(b'\n', b'\r\n') if crlf and n in text else data)
    (win / 'HX Edit.exe').write_bytes(b'')
    mac_plan = patched(copy, image, stock)
    win_plan = hp.patch_app(str(win), image, stock, sign=False, log=lambda *a: None)
    assert win_plan['models'] == mac_plan['models']
    for n in FILES:
        mac = (copy / 'Contents' / 'Resources' / n).read_bytes()
        assert (win / 'res' / n).read_bytes() == (mac.replace(b'\n', b'\r\n') if crlf and n in text else mac), n
    assert hp.check(str(win), image, stock) == []


def test_floor_factory_blocks():
    """The Floor's factory presets give the probe its block kinds (their entry is not the Stomp's)."""
    stock = _need('HELIX_FLOOR_HXF')
    pid = hp.model_pids(stock, hp.e3_models(stock))
    got = hp.factory_blocks(stock, {pid['HD2_AmpBritPlexiBrt'], pid['HD2_CompressorDeluxeCompMono']})
    assert {k for k, _ in got.values()} <= {1, 17, 18} and len(got) == 2
