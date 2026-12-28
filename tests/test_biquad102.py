"""tools/sharc/biquad102.py and tools/hx_freqresp_expect.py: the EQ coefficients from the stock code and the
computed curves of tools/freqresp/eq.json, as far as they can be checked without a measurement."""
import functools
import json
import os

import numpy as np
import pytest

import biquad102
import hx_freqresp_expect as hfe

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASES = os.path.join(ROOT, 'tools', 'freqresp', 'eq.json')

pytestmark = pytest.mark.firmware


def hxf():
    path = os.environ.get('HX_STOMP_HXF')
    if not path:
        pytest.skip('HX_STOMP_HXF is not set')
    return path


@functools.lru_cache(maxsize=None)
def computed():
    fr = np.array(hfe.grid())
    band = (fr >= 30) & (fr <= 16000)
    return {k: np.array(v)[band] for k, v in hfe.expected(json.load(open(CASES)), hxf(), list(fr)).items()}


def test_every_case_of_the_case_file_has_a_curve():
    exp = computed()
    names = [c['name'] for c in json.load(open(CASES))['cases']]
    blocks = [n for n in exp if '|' not in n]
    assert blocks == [n for n in names if not n.startswith('dry')] and len(blocks) == 20      # dry, dry_end: no block
    assert all(np.all(np.isfinite(v)) for v in exp.values())


def test_a_flat_eq_is_flat_and_a_12_db_shelf_reaches_12_db():
    # the cut members of Simple EQ switched off (docs/research/sharc/cores/filters.md)
    exp = computed()
    assert np.max(np.abs(exp['seq_flat|off-2378'])) < 0.001
    assert np.max(exp['seq_low12|off-2378']) == pytest.approx(12.0, abs=0.02)
    assert np.max(exp['seq_high12|off-2378']) == pytest.approx(12.0, abs=0.02)
    assert np.argmax(exp['seq_low12|off-2378']) < np.argmax(exp['seq_high12|off-2378'])
    assert np.max(np.abs(exp['lhc_off'])) < 0.001


def test_a_2nd_order_low_pass_from_the_stock_code():
    # type 3: unity at DC, -3 dB at f for Q 0.707, 12 dB/oct well above it
    b, a = biquad102.coefs(3, 1000.0, 0.0, 0.707, hxf())
    h = [biquad102.db(x) for x in biquad102.response(b, a, (1.0, 1000.0, 8000.0, 16000.0))]
    assert h[0] == pytest.approx(0.0, abs=1e-3)
    assert h[1] == pytest.approx(-3.01, abs=0.02)
    assert h[2] - h[3] > 11


def test_every_type_gives_a_stable_filter():
    for t in range(1, biquad102.TYPES):
        for f in (30.0, 1000.0, 15000.0):
            _, a = biquad102.coefs(t, f, 6.0, 0.707, hxf())
            poles = np.roots(a)
            assert np.all(np.abs(poles) < 1), (t, f)
