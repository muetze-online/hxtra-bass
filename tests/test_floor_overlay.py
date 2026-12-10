"""tools/floor_overlay.py on the pinned HX Unbound Floor base (HXTRA_FLOOR_BASE): with no feature the output is the
base byte for byte. Gegenproben: another file as base (the stock Floor file) is refused; a feature that changes one
byte of Entry 0 gives a valid image with another MD5, that byte and Entry 0's image CRC changed; a feature that grows Entry 2 one
word past its partition is refused by the partition guard and no file is written; an unknown feature name is refused.
test_dist_mix: the first real feature. Not covered: what it does on the unit (muetze's device test). Needs
HXTRA_FLOOR_BASE; HELIX_FLOOR_HXF for the wrong-base case. Checked 2026-12-10: 6 passed."""
import hashlib
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import floor_overlay as fo  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import l6ia  # noqa: E402
import partition_guard as pg  # noqa: E402

pytestmark = pytest.mark.firmware


def base():
    p = os.environ.get("HXTRA_FLOOR_BASE")
    if not p or not os.path.exists(p):
        pytest.skip("HXTRA_FLOOR_BASE not set")
    return p


def run(monkeypatch, src, out, features=None):
    monkeypatch.setattr(sys, "argv", ["floor_overlay.py", src, "-o", str(out), "--features", ",".join(features or [])])
    fo.main()


def md5(p):
    return hashlib.md5(open(p, "rb").read()).hexdigest()


def test_no_feature_is_the_base(monkeypatch, tmp_path):
    out = tmp_path / "out.hxf"
    run(monkeypatch, base(), out)
    assert md5(out) == fo.BASE["md5"] == md5(base())


def test_refuses_another_base(monkeypatch, tmp_path):
    stock = os.environ.get("HELIX_FLOOR_HXF")
    if not stock:
        pytest.skip("HELIX_FLOOR_HXF not set")
    with pytest.raises(SystemExit, match="not the pinned"):
        run(monkeypatch, stock, tmp_path / "out.hxf")


def test_feature_changes_one_byte(monkeypatch, tmp_path):
    def poke(data):
        e0 = bytearray(kp.get_entry_swapped(data, 0))
        e0[-1] ^= 0xFF                                  # the last byte: no code, only the effect on the image
        return l6ia.rebuild_archive(data, {0: bytes(e0)})[0]
    monkeypatch.setattr(fo, "FEATURES", {"poke": poke})
    out = tmp_path / "out.hxf"
    run(monkeypatch, base(), out, ["poke"])
    assert md5(out) != fo.BASE["md5"]
    a, b = kp.get_entry_swapped(kp.load_l6ia_from_any(str(out))[0], 0), kp.get_entry_swapped(kp.load_l6ia_from_any(base())[0], 0)
    diff = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
    assert len(a) == len(b) and [i for i in diff if not 8 <= i < 12] == [len(a) - 1]   # + the image CRC at 8..11
    assert any(8 <= i < 12 for i in diff)


def test_partition_guard_refuses(monkeypatch, tmp_path):
    def grow(data):
        lim = pg.floor_table(kp.get_entry_swapped(data, 0))[2][1] * 512
        e2 = kp.get_entry_swapped(data, 2)
        return l6ia.rebuild_archive(data, {2: e2 + bytes(lim + 4 - len(e2))})[0]
    monkeypatch.setattr(fo, "FEATURES", {"grow": grow})
    out = tmp_path / "out.hxf"
    with pytest.raises(SystemExit, match="PARTITION GUARD: Entry 2 "):
        run(monkeypatch, base(), out, ["grow"])
    assert not out.exists() and not Path(str(out) + ".l6ia").exists()


def test_unknown_feature(monkeypatch, tmp_path):
    with pytest.raises(SystemExit, match="unknown feature"):
        run(monkeypatch, base(), tmp_path / "out.hxf", ["nope"])


def test_dist_mix(monkeypatch, tmp_path):
    """Feature dist_mix on the base: every mono distortion the Stomp build changes gets its three knobs (Obsidian 7000 two; Entry 4, the
    Floor's model metadata), Table 2 counts + as many and Table 1 cost + patch_dist.COST, read through the Floor's own table
    literals; Entry 2 stays the base's (Unbound enlarged the Blob 0 buffer already), Blob 0 stays under its cap.
    Gegenprobe: the base itself has none of it (the knob names are not there). Copying to and from the Stomp (same ids,
    knobs, ranges, map expressions) is checked against a Stomp build, outside the tests (Firmware/Entwicklungsweg
    Floor.md, 7c)."""
    import struct
    import patch_dist as pd
    out = tmp_path / "out.hxf"
    run(monkeypatch, base(), out, ["dist_mix"])
    a, b = kp.load_l6ia_from_any(base())[0], kp.load_l6ia_from_any(str(out))[0]
    assert pd.device(a)["name"] == pd.device(b)["name"] == "Helix Floor"
    assert kp.get_entry_swapped(a, 2) == kp.get_entry_swapped(b, 2)
    ia, ib = (kp.parse_entry3_full(kp.get_entry_swapped(x, 4)) for x in (a, b))
    e0a, e0b = kp.get_entry_swapped(a, 0), kp.get_entry_swapped(b, 0)

    def rows(e0, ni):
        fo, t1, n1, t2, n2 = pd.e0_tables(e0)
        c = [struct.unpack_from("<I", e0, fo(t1 + 12 * i + 8))[0] for i in range(n1)
             if struct.unpack_from("<I", e0, fo(t1 + 12 * i))[0] == ni]
        k = [struct.unpack_from("<3I", e0, fo(t2 + 44 * i + 24, 12)) for i in range(n2)
             if struct.unpack_from("<I", e0, fo(t2 + 44 * i))[0] == ni]
        return c, k
    names = [n for n in pd.candidates(ia, pd.table1_names(e0a)) if n not in pd.SKIP]
    assert len(names) == 58
    for n in names:
        ma, mb = kp.find_model(ia, n), kp.find_model(ib, n)
        k = len(pd.XOVER_KNOBS) if n in pd.XOVER and n not in pd.XOVER_MIX else len(pd.ALL_KNOBS)   # Obsidian: 2
        assert len(mb["params"]) == len(ma["params"]) + k, n
        added = {p["name"] for p in mb["params"]} - {p["name"] for p in ma["params"]}
        assert len(added) == k, (n, added)                          # Freq, Mode, Mix (or Blend): new to the base
        (ca, ka), (cb, kb) = rows(e0a, ma["words"][2]), rows(e0b, mb["words"][2])
        assert cb == [ca[0] + pd.COST] and [tuple(x + k for x in ka[0])] == kb, n
    e5 = kp.get_entry_swapped(b, 5)
    b0 = pd.eb.blob(struct.unpack("<%dI" % (len(e5) // 4), e5), 0)
    assert len(b0) <= pd.FLOOR_BLOB0_SIZE
