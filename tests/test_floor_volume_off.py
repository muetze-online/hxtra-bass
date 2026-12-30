"""floor_overlay feature volume_off (tools/patch_floor_volume_off.py) on both pinned Floor bases: the only bytes it changes, Volume Knob
Controls' values and texts read by the firmware's own code (unicorn), and what the DSP's parameter map makes of each value.
Gegenproben: the five stock values as in the stock image; the stock has no text for the sixth.
Not covered: the DSP itself, the unit, what a stock firmware does with a saved 6."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_floor_phones import VARS, changed, check_setting, pair, params_changed, text_of, writers_of  # noqa: E402
import patch_floor_volume_off as vo  # noqa: E402
from floor_images import poked  # noqa: E402
from test_floor_mirror import machine  # noqa: E402

pytestmark = pytest.mark.firmware
TEXTS = [b'Multi', b'1/4" + XLR', b'1/4"', b'XLR', b'Digital', b'Off']


@pytest.fixture(scope='module', params=VARS)
def images(request):
    return pair(request.param, ['volume_off'])


def test_only_a_text_and_a_range(images):
    _, a, b = images
    assert changed(a, b) == [0, 4]
    diff = [k for k, (x, y) in enumerate(zip(a.e0, b.e0, strict=True)) if x != y and k >= 0xc]      # 8..0xb: the checksum
    assert bytes(b.e0[diff[0]:diff[-1] + 1]) == b'Off' and len(diff) == 3
    assert sum(x != y for x, y in zip(a.e4, b.e4, strict=True)) == 1
    assert params_changed(a, b) == [(vo.APP, vo.NAME, 5, 6)]


@pytest.mark.parametrize('row', range(len(vo.TEXTS_STOCK)))
def test_another_list_is_refused(images, row):
    with pytest.raises(SystemExit, match='the list at 0x2809a020 is not stock'):
        vo.patch(poked(images[1].data, vo.TEXTS + vo.ROW * row))


def test_another_range_is_refused(images):
    """Its maximum is Off's already: setting_max, which the Phones block's Phones Monitor goes through too."""
    with pytest.raises(SystemExit, match='masterVolSelect is not the stock one: type 2, 1..6'):
        vo.setting_max(images[2].e4, vo.APP, vo.NAME, vo.OFF - 1, vo.OFF)


def test_values(m4emu, images):
    check_setting(m4emu, images, vo.SETTING, TEXTS)
    assert text_of(machine(m4emu, images[1].e0), vo.SETTING, vo.OFF) == b'', 'the stock'


def test_off_is_every_output_unnamed(images):
    """The switches the setting drives, one each for the knob on 1/4", XLR and Digital: on for some stock values and off for others;
    with Off all are off, the state an output has in the stock when the setting names another."""
    w = writers_of(images[2], vo.APP, vo.NAME)
    on = {v: {c for c, f in w.items() if f(v)} for v in range(1, 7)}
    assert len(w) == 3 and [len(on[v]) for v in range(1, 7)] == [3, 2, 1, 1, 1, 0]
    assert on[2] == on[3] | on[4] and not on[5] & on[2] and on[1] == on[2] | on[5]
