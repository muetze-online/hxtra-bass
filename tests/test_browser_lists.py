"""The model browser's lists, read by the stock firmware's own getters in unicorn on the stock image and on our build:
every item the browser can show must name a model Table 1 has, with that model's preset ID, and the build must change
the lists by exactly its own models (NAM A2 Lite and the metronome in, Xenomorph Fuzz out), each in one folder the
browser shows. Catches a stale or lost item, a wrong preset ID, a model in no folder or in two, and a folder past
its category's folder count, before a RAM start (Stomp) or a flash (Floor). Not covered: the item's display name and
type beyond being kept for stock models, and the order the browser sorts by.

The getters (HX Stomp 3.80.0, found from the literals of patch_amp's BLIST_PTR_TAB and BLIST_CNT_TAB, 2026-12-06):
0x28e01308 (category, folder) -> the folder's item count; 0x28e01204 (category, folder, k, out) -> a pointer to item
k (48 bytes) in *out (Floor: 0x28126dc4, 0x28126c70); the folder count of each category is the u32[19] at SUBCAT_CNT, which the browser's
selection code 0x28e01a28 reads directly (Floor 0x28134480). An item: type u32, name index u32 (Table 1), cab name index i32 (-1 for
none), u16 preset ID (of the model, or with a cab of the cab), name from byte 14.

Counter-checks (2026-12-06): the build with the metronome's item pointing at an unknown name index (0x7fff), and with
NAM's item given preset ID 554, fails both tests; with category 18's folder count set back to the stock 2 (the
metronome's folder hidden), test_every_item_is_a_model still passes and test_build_changes_only_its_own_items fails.
Needs HX_STOMP_HXF (and the build, or HXTRA_BUILT_HXF) as tests/test_firmware_tables.py."""
import struct
from collections import Counter

import pytest

from test_firmware_tables import FLOOR, entry0, floor_images, images, segments, table1  # noqa: F401 (images is the fixture)

pytestmark = pytest.mark.firmware

STOMP = dict(count=0x28e01308, item=0x28e01204, folders=0x28e3e26c,
             maps=((0x10000000, 0x100000), (0x20000000, 0x10000), (0x28000000, 0x1000000)))
# The Helix Floor 3.80.0 (m4map, both getters checked in its pseudocode 2026-12-06; its item getter also logs a null)
FLOOR_LISTS = dict(count=0x28126dc4, item=0x28126c70, folders=0x28134480, maps=FLOOR["maps"])
CATEGORIES, FOLDERS = 19, 4
RET, OUT, SP = 0x2000f000, 0x2000e000, 0x2000d000
XENOMORPH, NAM, METRONOME = 0x5ed, 0x1086, 0x108c          # name indices (Table 1)


def browser(e0, dev=STOMP):
    """{(category, folder): [48-byte item]} of every folder the browser shows, read through the firmware's getters."""
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP, \
        UC_ARM_REG_LR
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    for base, size in dev["maps"]:
        mu.mem_map(base, size)
    for p, n, d in segments(e0):
        mu.mem_write(d, bytes(e0[p:p + n]))
    mu.mem_write(RET, b"\x00\xbf\x00\xbf")

    def call(fn, *args):
        for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            mu.reg_write(reg, v)
        mu.reg_write(UC_ARM_REG_SP, SP)
        mu.reg_write(UC_ARM_REG_LR, RET | 1)
        mu.emu_start(fn | 1, RET, count=100_000)
        return mu.reg_read(UC_ARM_REG_R0)

    out = {}
    for cat in range(CATEGORIES):
        folders = struct.unpack("<I", bytes(mu.mem_read(dev["folders"] + 4 * cat, 4)))[0]
        assert folders <= FOLDERS, (cat, folders)
        for sub in range(folders):
            items = []
            for k in range(call(dev["count"], cat, sub)):
                assert call(dev["item"], cat, sub, k, OUT) == 0, (cat, sub, k)
                at = struct.unpack("<I", bytes(mu.mem_read(OUT, 4)))[0]
                items.append(bytes(mu.mem_read(at, 48)))
            out[cat, sub] = items
    return out


def fields(item):
    """(type, name index, cab name index, preset ID, name)."""
    t, ni, cab, pid = struct.unpack_from("<IIiH", item)
    return t, ni, cab, pid, item[14:40].split(b"\0")[0]


def check_items(e0, dev=STOMP, rows=None):
    """Every item the browser shows names a Table 1 model (and cab) with its preset ID; no model twice without a cab."""
    pid = {r[0]: r[1] for r in rows or table1(e0)}
    lists = browser(e0, dev)
    items = [fields(it) for v in lists.values() for it in v]
    assert len(items) > 1000, len(items)
    bad = [(hex(ni), cab, p, name) for _, ni, cab, p, name in items
           if ni not in pid or (cab != -1 and cab not in pid) or p != pid.get(ni if cab == -1 else cab)]
    assert not bad, bad[:10]
    twice = [hex(ni) for ni, n in Counter(ni for _, ni, cab, _, _ in items if cab == -1).items() if n > 1]
    assert not twice, twice


def test_every_item_is_a_model(images):  # noqa: F811
    """Every item names a Table 1 model (and cab) and carries its preset ID, no model shows twice without a cab; on the
    stock image as well, as the reference."""
    for e0 in images[:2]:
        check_items(e0)


@pytest.mark.parametrize("var", floor_images() or [pytest.param("HELIX_FLOOR_HXF", marks=pytest.mark.skip("no Floor image"))])
def test_floor_stock_browser(var):
    """The same check on a Helix Floor image (HELIX_FLOOR_HXF, HXTRA_FLOOR_HXF), through its own getters: every item
    names a Table 1 model with its preset ID (Table 1 read through the init's literals, as test_floor_stock_reads_back).
    Checked 2026-12-07: stock and the Unbound base pass (its NAM A2 Lite items carry ID 380)."""
    import os
    floor = os.environ[var]
    pytest.importorskip("unicorn")
    e0 = entry0(floor)
    check_items(e0, FLOOR_LISTS, table1(e0, FLOOR))


def test_build_changes_only_its_own_items(images):  # noqa: F811
    """The build's browser is the stock one without Xenomorph Fuzz, plus NAM A2 Lite (preset ID 555, the one it frees)
    and the metronome (181), each in exactly one folder the browser shows; every other item is byte for byte the
    stock one, in the same folder."""
    stock, built = browser(images[0]), browser(images[1])
    st = Counter((key, it) for key, v in stock.items() for it in v)
    bu = Counter((key, it) for key, v in built.items() for it in v)
    gone, new = st - bu, bu - st
    assert {fields(it)[1] for _, it in gone} == {XENOMORPH} and sum(gone.values()) == 1, \
        [(key, fields(it)) for key, it in gone]
    got = sorted((fields(it)[1], fields(it)[3]) for _, it in new.elements())
    assert got == [(NAM, 555), (METRONOME, 181)], [(key, fields(it)) for key, it in new]

