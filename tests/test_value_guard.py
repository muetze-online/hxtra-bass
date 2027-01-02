"""tools/value_guard.py: every block keeps its number of values, apart from the knobs we add on purpose. The rules run on
made-up counts; with the stock files also the reader, each unit against itself, and a Gegenprobe in the image's own
Table 2 that the guard must refuse. Not covered: two values that swapped places (only the number is compared).
Needs HX_STOMP_HXF, HX_STOMP_XL_HXF, HELIX_FLOOR_HXF for the image cases; HXTRA_BUILT_HXF for the full build."""
import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import kit_patch_amp as kp  # noqa: E402
import l6ia  # noqa: E402
import value_guard as vg  # noqa: E402

UNITS = {"HX Stomp": "HX_STOMP_HXF", "HX Stomp XL": "HX_STOMP_XL_HXF", "Helix Floor": "HELIX_FLOOR_HXF"}


def load(var):
    path = os.environ.get(var)
    if not path or not os.path.exists(path):
        pytest.skip(f"{var} not set")
    return kp.load_l6ia_from_any(path)[0]


# ---- the rules

def test_our_knobs_pass_all_or_none():
    for unit, added in vg.ADDED.items():
        base = {pid: 7 for pid in added}
        assert vg.problems(unit, base, base) == ([], [])
        for pick in (min, max):
            assert vg.problems(unit, {p: 7 + pick(n) for p, n in added.items()}, base) == ([], [])


@pytest.mark.parametrize("unit", UNITS)
def test_any_other_number_is_refused(unit):
    pid, (n,) = next(iter(vg.ADDED[unit].items()))
    for values in (6, 7 + n - 1, 7 + n + 1):
        bad, _ = vg.problems(unit, {pid: values}, {pid: 7})
        assert len(bad) == 1 and f"preset ID {pid} has {values} values, expected 7 or {7 + n}" in bad[0]
    bad, _ = vg.problems(unit, {1: 8}, {1: 7})                    # a stock block we do not touch
    assert bad == ["preset ID 1 has 8 values, expected 7"]


def test_a_number_between_two_allowed_ones_is_refused():
    assert vg.problems("HX Stomp", {517: 5}, {517: 3}) == vg.problems("HX Stomp", {517: 6}, {517: 3}) == ([], [])
    for values in (4, 7):
        assert vg.problems("HX Stomp", {517: values}, {517: 3})[0] == [
            f"preset ID 517 has {values} values, expected 3 or 5 or 6"]


def test_a_lost_model_is_refused_and_a_new_one_listed():
    assert vg.problems("HX Stomp", {}, {1: 7})[0] == ["preset ID 1 is gone (it had 7 values)"]
    bad, notes = vg.problems("HX Stomp", {9999: 4}, {})
    assert not bad and len(notes) == 1 and "9999" in notes[0] and "[!]" in notes[0]


@pytest.mark.parametrize("unit", UNITS)
def test_our_own_blocks_have_one_number(unit):
    for pid, (name, n) in vg.OWN[unit].items():
        assert vg.problems(unit, {pid: n}, {}) == ([], [])
        bad, _ = vg.problems(unit, {pid: n + 1}, {})
        assert bad == [f"preset ID {pid} ({name}) has {n + 1} values, expected {n}"]


# ---- the images

def with_count(img, pid, by):
    """The image with one more or fewer values for preset ID pid, written into its own Table 2."""
    e0 = bytearray(kp.get_entry_swapped(img, 0))
    segs = kp._parse_e0_segments(bytes(e0))
    dev = kp.e0_device(segs)

    def at(addr):
        return kp._e0_vaddr_to_foff(segs, addr)

    def table(ptr, insn):
        return at(struct.unpack_from("<I", e0, at(ptr))[0]), kp._decode_thumb_movw(bytes(e0[at(insn):at(insn) + 4]))[1]
    t1, n1 = table(dev.TAB1_BASE_PTRS[0], dev.TAB1_CNT_INSN)
    t2, n2 = table(dev.TAB2_BASE_PTR, dev.TAB2_CNT_INSN)
    name = next(struct.unpack_from("<I", e0, t1 + 12 * i)[0] for i in range(n1)
                if struct.unpack_from("<H", e0, t1 + 12 * i + 4)[0] == pid)
    row = next(t2 + 44 * i for i in range(n2) if struct.unpack_from("<I", e0, t2 + 44 * i)[0] == name)
    struct.pack_into("<I", e0, row + 0x20, struct.unpack_from("<I", e0, row + 0x20)[0] + by)
    return l6ia.rebuild_archive(img, {0: bytes(e0)})[0]


@pytest.mark.firmware
@pytest.mark.parametrize("unit", UNITS)
def test_stock_passes_and_a_changed_count_does_not(unit):
    stock = load(UNITS[unit])
    name, now = vg.counts(kp.get_entry_swapped(stock, 0))
    assert name == unit and len(now) > 800 and not vg.check(stock, stock)[0]
    assert set(vg.ADDED[unit]) <= set(now)
    pid = next(p for p in sorted(now) if p not in vg.ADDED[unit] and p not in vg.OWN[unit])
    for by in (1, -1):
        bad, _ = vg.check(with_count(stock, pid, by), stock)
        assert bad == [f"preset ID {pid} has {now[pid] + by} values, expected {now[pid]}"]
    pid, (n,) = next(iter(vg.ADDED[unit].items()))
    assert not vg.check(with_count(stock, pid, n), stock)[0]
    assert vg.check(with_count(stock, pid, n + 1), stock)[0]


@pytest.mark.firmware
def test_another_units_base_is_refused():
    bad, _ = vg.check(load("HX_STOMP_HXF"), load("HELIX_FLOOR_HXF"))
    assert bad == ["the image is for the HX Stomp, its base for the Helix Floor"]


@pytest.mark.firmware
def test_the_command_exits_with_the_reason(tmp_path):
    stock = load("HX_STOMP_HXF")
    _, now = vg.counts(kp.get_entry_swapped(stock, 0))
    pid = next(p for p in sorted(now) if p not in vg.ADDED["HX Stomp"] and p not in vg.OWN["HX Stomp"])
    (tmp_path / "stock").write_bytes(stock)
    (tmp_path / "bad").write_bytes(with_count(stock, pid, 1))
    for name, code in (("stock", 0), ("bad", 1)):
        r = subprocess.run([sys.executable, str(ROOT / "tools/value_guard.py"), str(tmp_path / name),
                            "--stock", str(tmp_path / "stock")], capture_output=True, text=True)
        assert r.returncode == code and ("VALUE GUARD" in r.stderr) == bool(code)


@pytest.mark.firmware
def test_built_image_passes():
    built, stock = load("HXTRA_BUILT_HXF"), load("HX_STOMP_HXF")
    bad, lines = vg.check(built, stock)
    assert not bad and not any("[!]" in x for x in lines)
