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
        assert changed[a['pid']] == (a['replaces'], name)


def test_installed_hx_edit_untouched(copy, image, stock, hxedit):
    res = hp.resources(hxedit)
    before = {n: hp.md5(os.path.join(res, n)) for n in FILES}
    patched(copy, image, stock)
    assert {n: hp.md5(os.path.join(res, n)) for n in FILES} == before
