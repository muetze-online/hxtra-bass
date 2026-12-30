"""Built Helix Floor images for the tests of features that go on both bases (tools/floor_overlay.py BASES): Entry 0 per base and
choice of features, each built once per run."""
import functools
import os
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'tools'))
import floor_overlay as fo  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import l6ia  # noqa: E402
import m4asm  # noqa: E402
import patch_floor_update_screen as update  # noqa: E402
from patch_floor_mirror import offset  # noqa: E402

VARS = {'stock': 'HELIX_FLOOR_HXF', 'unbound': 'HXTRA_FLOOR_BASE'}


@functools.lru_cache(maxsize=None)
def base(name):
    path = os.environ.get(VARS[name])
    if not path or not os.path.exists(path) or not os.path.exists(m4asm.CLANG):
        return None
    return kp.load_l6ia_from_any(path)[0]


def every(name):
    """Every feature the base called name takes, a,b."""
    return ','.join(f for f in fo.FEATURES if (f, name) != ('screen_mirror', 'unbound'))        # the Unbound base has its own mirror


@functools.lru_cache(maxsize=None)
def entry0(name, features=''):
    """Entry 0 of the base called name with the features (a,b), laid over by floor_overlay; skips without the base's file."""
    data = base(name)
    if data is None:
        pytest.skip(f'{VARS[name]} not set or no clang')
    return bytes(kp.get_entry_swapped(fo.overlay(data, features.split(',')) if features else data, 0))


def built(stock, path, names):
    """Entry 0 of the image tools/floor_overlay.py writes to path from the file stock with the features names (a,b), run as from
    the command line."""
    argv, sys.argv = sys.argv, ['floor_overlay.py', stock, '-o', path, '--features', names]
    try:
        fo.main()
    finally:
        sys.argv = argv
    return kp.get_entry_swapped(kp.load_l6ia_from_any(path)[0], 0)


def rgb555(rgb):
    """The display's colour of 0xRRGGBB."""
    return (rgb >> 19 & 31) << 10 | (rgb >> 11 & 31) << 5 | (rgb >> 3 & 31)


def read(e0, va, n):
    at = offset(e0, va, n)
    return bytes(e0[at:at + n])


def home_paint(e0):
    """The Home view's first paint of ours, behind the check of update_screen where the image has it."""
    paint, = struct.unpack('<I', read(e0, update.PAINT_LIT, 4))
    code, sym = m4asm.assemble_module(update.SRC)
    at = paint - 1 - sym['us_home']
    if paint != update.PAINT and read(e0, at, sym['us_else']) == bytes(code[:sym['us_else']]):
        paint, = struct.unpack('<I', read(e0, at + sym['us_else'], 4))
    return paint


def poked(data, va):
    """The image data with one bit of Entry 0's byte at va turned: what a patcher has to refuse where it counts on the stock's bytes."""
    e0 = bytearray(kp.get_entry_swapped(data, 0))
    e0[offset(e0, va, 1)] ^= 1
    return l6ia.rebuild_archive(data, {0: bytes(e0)})[0]


def target(e0, site):
    """The target of the bl at site."""
    h1, h2 = struct.unpack('<2H', read(e0, site, 4))
    assert h1 & 0xf800 == 0xf000 and h2 & 0xd000 == 0xd000, f'{site:#x} is no bl'
    s, j1, j2 = h1 >> 10 & 1, h2 >> 13 & 1, h2 >> 11 & 1
    off = s << 24 | (~(j1 ^ s) & 1) << 23 | (~(j2 ^ s) & 1) << 22 | (h1 & 0x3ff) << 12 | (h2 & 0x7ff) << 1
    return site + 4 + off - (s << 25)


def changed(a, b, end=0x28000000):
    """The addresses from end up (the app's, not segment 0's) at which Entry 0 b differs from a, as [start, end) runs of up to 8
    equal bytes between."""
    out = []
    for _, _, n, dst, _ in kp._parse_e0_segments(a):
        if dst < end:
            continue
        x, y = read(a, dst, n), read(b, dst, n)
        if x == y:
            continue
        for i in (i for i in range(n) if x[i] != y[i]):
            if out and dst + i - out[-1][1] <= 8:
                out[-1][1] = dst + i + 1
            else:
                out.append([dst + i, dst + i + 1])
    return out
