"""tools/partition_guard.py: no entry past its flash partition. Stock images and the full build pass; every Gegenprobe
grows one entry by a byte past its limit and the guard must refuse it (Stomp Entries 0, 2, 3, 4; Floor Entries 2 and 5
through the table in Entry 0). Not covered: a limit that is too generous (Stomp Entry 2: 0x400 sectors is the Floor's
value, not measured on a Stomp) and Stomp entries without any limit (only listed when they grow past stock).
Needs HX_STOMP_HXF; HELIX_FLOOR_HXF for the Floor cases, HXTRA_BUILT_HXF (as tests/test_firmware_tables.py) for the build."""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import kit_patch_amp as kp  # noqa: E402
import l6ia  # noqa: E402
import partition_guard as pg  # noqa: E402

pytestmark = pytest.mark.firmware


def load(var):
    path = os.environ.get(var)
    if not path or not os.path.exists(path):
        pytest.skip(f"{var} not set")
    return kp.load_l6ia_from_any(path)[0]


def grow(img, idx, to):
    """The image with entry idx padded to `to` bytes (swapped form, as rebuild_archive takes it)."""
    sw = bytearray(kp.get_entry_swapped(img, idx))
    sw += bytes(to - len(sw))
    return l6ia.rebuild_archive(img, {idx: bytes(sw)})[0]


def test_stomp_stock_passes():
    stock = load("HX_STOMP_HXF")
    bad, lines = pg.check(stock, stock)
    assert not bad and len(lines) == len(l6ia.parse(stock))


@pytest.mark.parametrize("idx", sorted(pg.STOMP_LIMITS))
def test_stomp_refuses_one_byte_too_many(idx):
    stock = load("HX_STOMP_HXF")
    lim = pg.STOMP_LIMITS[idx]
    ok, _ = pg.check(grow(stock, idx, lim), stock)
    bad, _ = pg.check(grow(stock, idx, lim + 4), stock)       # the archive keeps whole words
    assert not ok and len(bad) == 1 and f"Entry {idx} " in bad[0]


def test_built_image_passes():
    built, stock = load("HXTRA_BUILT_HXF"), load("HX_STOMP_HXF")
    bad, lines = pg.check(built, stock)
    assert not bad
    assert any("[!]" in x for x in lines)         # Entries 7 and 8 grow on purpose and are listed


def test_floor_table_and_gegenprobe():
    floor = load("HELIX_FLOOR_HXF")
    table = pg.floor_table(kp.get_entry_swapped(floor, 0))
    assert len(table) == 16 and table[3] == (0x880a, 0x80) and table[5][1] == 0x7bf8
    assert not pg.check(floor)[0]
    for idx in (2, 5):
        lim = table[idx][1] * 512
        assert not pg.check(grow(floor, idx, lim))[0]
        bad, _ = pg.check(grow(floor, idx, lim + 4))
        assert len(bad) == 1 and f"Entry {idx} " in bad[0]
