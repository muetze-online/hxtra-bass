"""floor_overlay feature transient_shaper (tools/patch_transient_shaper.py on kit_patch_amp's Floor branch) on both pinned
Floor bases (stock: HELIX_FLOOR_HXF; Unbound: HXTRA_FLOOR_BASE), alone and after click: the two Dynamics lists hold the
Transient Shaper after their stock items, every other list unchanged, only Entry 0 changes, the lists lie in the tables'
home (A.TABLE_HOME), not past segment 6. Not covered: the unit's browser and preset load (device test)."""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import floor_overlay as fo  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import l6ia  # noqa: E402
import patch_transient_shaper as ts  # noqa: E402

pytestmark = pytest.mark.firmware
VARS = {"stock": "HELIX_FLOOR_HXF", "unbound": "HXTRA_FLOOR_BASE"}


def base(name):
    p = os.environ.get(VARS[name])
    if not p or not os.path.exists(p):
        pytest.skip(f"{VARS[name]} not set")
    return kp.load_l6ia_from_any(p)[0]


def e0(data):
    return kp.get_entry_swapped(data, 0)


@pytest.mark.parametrize("name,before", [("stock", ()), ("stock", ("click",)), ("unbound", ())])
def test_lists(name, before):
    data = fo.overlay(base(name), list(before))
    new = fo.overlay(base(name), list(before) + ["transient_shaper"])
    old, got = ts.items(e0(data), amp=kp), ts.items(e0(new), amp=kp)
    assert set(got) == set(old)
    for slot in old:
        assert got[slot][:len(old[slot])] == old[slot]
    assert [x[2:] for s in (12, 13) for x in got[s][len(old[s]):]] == [(586, b"Transient Shaper"), (587, b"Transient Shaper")]
    assert all(x[0] == 1 for s in (12, 13) for x in got[s][len(old[s]):])
    a, b = l6ia.parse(data), l6ia.parse(new)
    assert [i for i, (x, y) in enumerate(zip(a, b)) if data[x["payload_off"]:x["payload_off"] + x["payload_len"]]
            != new[y["payload_off"]:y["payload_off"] + y["payload_len"]]] == [0]
    segs = kp._parse_e0_segments(e0(new))
    A = kp.e0_device(segs)
    _, lo, hi, _ = A.TABLE_HOME
    for s in (12, 13):
        p = int.from_bytes(e0(new)[kp._e0_vaddr_to_foff(segs, A.BLIST_PTR_TAB + 4 * s):][:4], "little")
        assert lo <= p < hi
    assert len(e0(new)) == len(e0(data))                 # no segment grows
