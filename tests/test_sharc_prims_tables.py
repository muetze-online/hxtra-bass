"""tools/sharc_prims.py: the registry's two tables and the graphs that name their rows (HX_STOMP_HXF, HELIX_FLOOR_HXF)."""
import os

import pytest

import kit_patch_amp as kp
import patch_amp
import sharc_prims
import visa_dis

UNITS = {                                        # stock image, database, the second table's first row, its ids in use
    'stomp': ('HX_STOMP_HXF', kp.STOMP_DB, 194, 77),
    'floor': ('HELIX_FLOOR_HXF', kp.FLOOR_DB, 202, 76),
}


def test_embedded():
    graph = [19, *[0] * 17, 2, 0, 0, 0, 0x14, *[0] * 6, 0, 0, 1, 0x5e, *[0] * 6]
    blob = [3, *[0] * 5, 12, len(graph), *[0] * 4, *graph]
    assert sharc_prims.embedded(blob) == {0x14, 0x5e}
    blob[12 + 19 + 2] = 7
    with pytest.raises(SystemExit):
        sharc_prims.embedded(blob)


@pytest.mark.firmware
@pytest.mark.parametrize('unit', UNITS)
def test_the_second_table_is_in_use(unit):
    env, db, first, n = UNITS[unit]
    if not os.environ.get(env):
        pytest.skip(f'{env} is not set')
    data = patch_amp.load_l6ia_from_any(os.environ[env])[0]
    e = patch_amp.l6ia.parse(data)[2]
    dm = visa_dis.parse_entry2(data[e['payload_off']: e['payload_off'] + e['payload_len']]).dm
    rows = [(dm[a], dm[a + 1]) for a in range(0x200000, 0x200000 + 8 * (first + 88), 8)]
    one, two = {i for i, _ in rows[:first]}, {i for i, _ in rows[first:]}
    kit, used = kp.stock_prims_in_use(data, db), sharc_prims.in_use(data, db)
    assert len(two) == 88 and not one & two
    assert not two & kit and len(two & used) == n    # the kit's count sees none of them
    assert one & used == one & kit                   # and misses none of the first table
    if unit == 'floor':                              # the 24 with their init code in the run once taken for dead
        run = {i for i, init in rows if 0x18314e <= init < 0x183788}
        assert len(run) == 24 and run <= used
