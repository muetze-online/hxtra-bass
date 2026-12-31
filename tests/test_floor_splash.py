"""floor_overlay feature splash (tools/patch_floor_splash.py) on the stock Floor base (HELIX_FLOOR_HXF), alone and with every other
feature, built through floor_overlay's main.

The text: the template holds ours, NUL-padded, the boot code's literal still names it, the four digit stores are nops and nothing
else of the boot code changed; a text of another length, one too long and one not ASCII. The picture: Helix_Splash is
tools/splash_loxtra_floor.png, black at its top and bottom edge, with the logo's white and blue as red-green-blue from the top bit; every
other byte of Entry 9 as before.
Not covered: the boot on a unit (muetze's test: the picture and the line under it during the boot)."""
import struct
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
for d in ('tools', 'tools/sharc'):
    sys.path.insert(0, str(ROOT / d))
from floor_images import archives, read as rd  # noqa: E402
import floor_overlay as fo  # noqa: E402
import image_store  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import patch_floor_splash as fs  # noqa: E402
import patch_splash as ps  # noqa: E402

pytestmark = pytest.mark.firmware
ALL = ','.join(fo.FEATURES)
CASES = ('splash', ALL)
BOOT = (0x28115300, 0x28115500)                 # the boot code around the text


@pytest.fixture(scope='module')
def images(tmp_path_factory):
    """{features: the L6IA}, stock under ''"""
    return archives(tmp_path_factory, CASES)


def picture(l6ia_bytes):
    e8, e9 = kp.get_entry_swapped(l6ia_bytes, fs.E_INDEX), kp.get_entry_swapped(l6ia_bytes, fs.E_PIXELS)
    img = image_store.image(e8, e9, fs.PICTURE)
    return img, e9, fs.decode(e9[img.offset:img.offset + img.length])


@pytest.mark.parametrize('names', CASES)
def test_text(images, names):
    stock, e0 = kp.get_entry_swapped(images[''], 0), kp.get_entry_swapped(images[names], 0)
    assert rd(e0, fs.TEMPLATE, 24) == fs.TEXT.encode().ljust(24, b'\0')
    assert struct.unpack('<I', rd(e0, fs.TEMPLATE_LIT, 4))[0] == fs.TEMPLATE
    old, new = rd(stock, BOOT[0], BOOT[1] - BOOT[0]), rd(e0, BOOT[0], BOOT[1] - BOOT[0])
    changed = {BOOT[0] + i for i in range(len(old)) if old[i] != new[i]}
    assert changed == {va + i for va in fs.DIGITS for i in range(4)}
    for va in fs.DIGITS:
        assert rd(e0, va, 4) == fs.NOP_W


def test_text_choices(images):
    stock = images['']
    e0 = kp.get_entry_swapped(fs.patch(stock, log=lambda *a: None, text='Image I'), 0)
    assert rd(e0, fs.TEMPLATE, 24) == b'Image I'.ljust(24, b'\0')
    for bad in ('x' * 24, 'Größe', ''):
        with pytest.raises(SystemExit):
            fs.text_bytes(bad)
    assert len(fs.text_bytes('x' * 23)) == 24


@pytest.mark.parametrize('names', CASES)
def test_picture(images, names):
    s_img, s_e9, _ = picture(images[''])
    img, e9, new = picture(images[names])
    assert (img.offset, img.length) == (s_img.offset, s_img.length)
    if names == 'splash':                       # alone: no other byte of Entry 9 changes (menu draws its icon there)
        assert e9[:img.offset] == s_e9[:img.offset] and e9[img.offset + img.length:] == s_e9[img.offset + img.length:]
    w, h, rows = ps.read_png(fs.OURS)
    assert (w, h) == (fs.W, fs.H) and new.shape == (h, w, 3)
    assert np.abs(new * 255 / 31 - np.array(rows)).max() <= 255 / 31 / 2 + 1e-6
    assert not new[0].any() and not new[-1].any()           # the boot screen is black above the text
    colours = {tuple(int(v) for v in c) for c in new.reshape(-1, 3)}
    assert {(31, 31, 31), (0, 18, 28)} <= colours           # white and #0097e4


def test_stock_refused(images):
    """A second splash on a built image: the template and the picture are no longer stock."""
    with pytest.raises(SystemExit):
        fs.patch(images['splash'], log=lambda *a: None)
