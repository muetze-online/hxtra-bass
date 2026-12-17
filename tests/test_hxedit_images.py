"""tools/hxedit_patch.py against the real HX Edit and real builds: upstream HXtra (wisemandenny) as well as HXtra bass.

The patcher must take every knob from the image, with nothing special for this fork, so that a copy patched for an upstream
build fits it as well. These tests need files that are not in the repository and are skipped without them:

  HX_STOMP_HXF        the stock HX Stomp 3.80.0 file
  HX_EDIT_APP         an unpatched HX Edit (3.82), e.g. /Applications/HX Edit.app; only read, never changed
  HXTRA_TEST_IMAGES   built images, separated by the path separator (:), e.g. an upstream build and a bass build

Each image is patched into a copy of HX Edit's catalog files in a temporary folder (not signed), then checked."""
import json
import os
import shutil

import pytest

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
        assert changed[a['pid']] == (a['replaces'], hp.new_model_symbol(name))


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


def test_shared_model(copy, image, stock):
    """Default: the donor's definition (Xenomorph Fuzz, both variants) takes the display types of the model the image
    puts on its preset id (NAM A2 Lite: Polarity, Q, Model); the copy fits the image, keys and ranges unchanged."""
    before = hp.Catalog(hp.resources(str(copy)))
    plan = hp.patch_app(str(copy), image, stock, sign=False, log=lambda *a: None)
    if not plan['relabel']:
        pytest.skip('the image puts no model on a stock preset id')
    assert hp.check(str(copy), image, stock) == []
    after = hp.Catalog(hp.resources(str(copy)))
    for r in plan['relabel'].values():
        assert r['types'], r
        have = hp.def_types(after, r['did'])
        assert all(have[k] == new for k, (old, new) in r['types'].items())
        strip = lambda cat: [{k: v for k, v in q.items() if k != hp.z('displayType')} for q in cat.def_params(r['did'])]
        assert strip(after) == strip(before)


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

def test_floor_copy_holds_only_the_builds_features(copy):
    """A Floor build (HXTRA_FLOOR_HXF, floor_overlay) patched against the base it was built on (HXTRA_FLOOR_BASE_HXF,
    stock or Unbound base): the copy gets the build's knobs and DSP loads and nothing of the Stomp, no Metronome on
    preset ID 181 (the Floor's output block), no donor relabel on 555. A Stomp stock against a Floor build is refused:
    a copy patched for the Stomp drops every block the Floor is sent (HX Edit bass.5 on the Floor, 2026-12-11)."""
    image, base = _need('HXTRA_FLOOR_HXF'), _need('HXTRA_FLOOR_BASE_HXF')
    assert hp.device_name(image) == hp.device_name(base) == 'Helix Floor'
    before = symbols(copy)
    plan = patched(copy, image, base)
    assert not plan['add'] and not plan['relabel'], (plan['add'], plan['relabel'])
    assert plan['models'] and all(n.startswith(('HD2_Dist', 'HD2_DM4', 'KillerZ', 'Line6Bronze')) or n == 'HD2_AppDSPFlowOutput'
                                  for n in plan['models'])
    assert not plan['skipped'], plan['skipped']
    assert symbols(copy) == before
    assert hp.check(str(copy), image, base) == []
    stomp = os.environ.get('HX_STOMP_HXF')
    if stomp:
        with pytest.raises(hp.PatchError):
            hp.plan_inputs(stomp, image)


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
