"""tools/floor_overlay.py on both pinned Floor bases (stock: HELIX_FLOOR_HXF; Unbound: HXTRA_FLOOR_BASE): with no
feature the output is the base with seven stereo blocks fixed (tools/patch_stereo_links.py) and USB (tools/patch_usb_fix.py), all else byte for byte. Gegenproben: another file as base (the base with one byte more) is
refused; a feature that changes one byte of Entry 0 gives a valid image with another MD5, that byte and Entry 0's image
CRC changed; a feature that grows Entry 2 one word past its partition is refused by the partition guard and no file is
written; an unknown feature name is refused. Budget (tools/floor_budget.py): a feature with DSP code of DI Blend's size
is built on the stock base and refused on the Unbound base before anything is written; two features that fit alone
but not together are refused. test_dist_mix: the first real feature, on each base; on the stock base Entry 2 changes
in exactly the six Blob 0 buffer and Heap 6 words, and the measured growth stays within floor_budget.NEEDS.
Not covered: what it does on the unit (muetze's device test). Each case runs for the bases whose variable is set.
Checked 2026-12-13: 16 passed with both set."""
import hashlib
import json
import os
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import floor_budget as fb  # noqa: E402
import floor_overlay as fo  # noqa: E402
import hxf  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import l6ia  # noqa: E402
import partition_guard as pg  # noqa: E402
import patch_dist as pd  # noqa: E402
import patch_floor_gate as pfg  # noqa: E402
import patch_floor_mirror as pm  # noqa: E402
from floor_images import start  # noqa: E402

pytestmark = pytest.mark.firmware
VARS = {"stock": "HELIX_FLOOR_HXF", "unbound": "HXTRA_FLOOR_BASE"}


def need(name):
    p = os.environ.get(VARS[name])
    if not p or not os.path.exists(p):
        pytest.skip(f"{VARS[name]} not set")
    return p


@pytest.fixture(params=list(VARS))
def base(request):
    return request.param, need(request.param)


def run(monkeypatch, src, out, features=None):
    monkeypatch.setattr(sys, "argv", ["floor_overlay.py", src, "-o", str(out), "--features", ",".join(features or [])])
    fo.main()


def md5(p):
    return hashlib.md5(open(p, "rb").read()).hexdigest()


def e2_words(data):
    e = l6ia.parse(data)[2]
    raw = data[e["payload_off"]: e["payload_off"] + e["payload_len"]]
    return struct.unpack("<%dI" % (len(raw) // 4), raw)


def test_no_feature_is_the_base(monkeypatch, tmp_path, base):
    name, path = base
    out = tmp_path / "out.hxf"
    run(monkeypatch, path, out)
    assert fo.BASES[name]["md5"] == md5(path)
    # the stereo links (tests/test_stereo_links.py: only Entry 5, seven blobs) and the USB fix (tests/test_usb_fix.py: only the audio core)
    assert kp.load_l6ia_from_any(str(out))[0] == start(path) != kp.load_l6ia_from_any(path)[0]


def test_refuses_another_base(monkeypatch, tmp_path, base):
    other = tmp_path / "other.hxf"
    other.write_bytes(open(base[1], "rb").read() + b"\0")
    with pytest.raises(SystemExit, match="not a pinned Floor base"):
        run(monkeypatch, str(other), tmp_path / "out.hxf")


def test_feature_changes_one_byte(monkeypatch, tmp_path, base):
    name, path = base

    def poke(data):
        e0 = bytearray(kp.get_entry_swapped(data, 0))
        e0[-1] ^= 0xFF                                  # the last byte: no code, only the effect on the image
        return l6ia.rebuild_archive(data, {0: bytes(e0)})[0]
    monkeypatch.setattr(fo, "FEATURES", {"poke": poke})
    out = tmp_path / "out.hxf"
    run(monkeypatch, path, out, ["poke"])
    assert md5(out) != fo.BASES[name]["md5"]
    a, b = kp.get_entry_swapped(kp.load_l6ia_from_any(str(out))[0], 0), kp.get_entry_swapped(start(path), 0)
    diff = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
    assert len(a) == len(b) and [i for i in diff if not 8 <= i < 12] == [len(a) - 1]   # + the image CRC at 8..11
    assert any(8 <= i < 12 for i in diff)


def test_container_length_follows_the_payload(monkeypatch, tmp_path, base):
    """A grown image's one dinf names the whole payload: with the base's shorter length Line 6 Updater stopped with an
    error three times (2026-12-14)."""
    def grow(data):
        return l6ia.rebuild_archive(data, {2: kp.get_entry_swapped(data, 2) + bytes(64)})[0]
    monkeypatch.setattr(fo, "FEATURES", {"grow": grow})
    out = tmp_path / "out.hxf"
    run(monkeypatch, base[1], out, ["grow"])
    n = len(kp.load_l6ia_from_any(str(out))[0])
    assert n > len(kp.load_l6ia_from_any(base[1])[0])
    chunks = {c: b for c, _, _, b in hxf._chunks(out.read_bytes())}
    assert struct.unpack(">4I", chunks[b"dinf"][:16])[::2] == (0, 0) and struct.unpack(">I", chunks[b"dinf"][12:16])[0] == n
    assert struct.unpack(">I", chunks[b"HEAD"][16:20])[0] == n


def test_partition_guard_refuses(monkeypatch, tmp_path, base):
    def grow(data):
        lim = pg.floor_table(kp.get_entry_swapped(data, 0))[2][1] * 512
        e2 = kp.get_entry_swapped(data, 2)
        return l6ia.rebuild_archive(data, {2: e2 + bytes(lim + 4 - len(e2))})[0]
    monkeypatch.setattr(fo, "FEATURES", {"grow": grow})
    out = tmp_path / "out.hxf"
    with pytest.raises(SystemExit, match="PARTITION GUARD: Entry 2 "):
        run(monkeypatch, base[1], out, ["grow"])
    assert not out.exists() and not Path(str(out) + ".l6ia").exists()


def test_value_guard_refuses(monkeypatch, tmp_path, base):
    """A block with a count we did not plan stops the build before it packs (tools/value_guard.py)."""
    from test_value_guard import with_count
    monkeypatch.setattr(fo, "FEATURES", {"one_more": lambda d: with_count(d, 1, 1)})
    out = tmp_path / "out.hxf"
    with pytest.raises(SystemExit, match="VALUE GUARD: preset ID 1 "):
        run(monkeypatch, base[1], out, ["one_more"])
    assert not out.exists() and not Path(str(out) + ".l6ia").exists()


def test_unknown_feature(monkeypatch, tmp_path, base):
    with pytest.raises(SystemExit, match="unknown feature"):
        run(monkeypatch, base[1], tmp_path / "out.hxf", ["nope"])


def test_budget_dsp_feature(monkeypatch, tmp_path, base):
    """A feature with 297 W of DSP code (DI Blend's on the Stomp): built on the stock base (3 430 W free), refused on
    the Unbound base (36 W) before the feature runs."""
    name, path = base
    ran = []
    monkeypatch.setattr(fo, "FEATURES", {"dsp": lambda d: ran.append(1) or d})
    monkeypatch.setitem(fb.NEEDS, "dsp", dict(block3=297))
    out = tmp_path / "out.hxf"
    if name == "stock":
        run(monkeypatch, path, out, ["dsp"])
        assert ran and kp.load_l6ia_from_any(str(out))[0] == start(path)
    else:
        with pytest.raises(SystemExit, match=r"BUDGET \(unbound base\): block3: 297 W wanted \(dsp 297\), 36 W free"):
            run(monkeypatch, path, out, ["dsp"])
        assert not ran and not out.exists()


def test_budget_sums(monkeypatch, tmp_path):
    """Two features that fit the stock base's Block 3 alone (2 000 W each of 3 430) are refused together."""
    path = need("stock")
    monkeypatch.setattr(fo, "FEATURES", {"a": lambda d: d, "b": lambda d: d})
    monkeypatch.setitem(fb.NEEDS, "a", dict(block3=2000))
    monkeypatch.setitem(fb.NEEDS, "b", dict(block3=2000))
    room = fb.free(kp.load_l6ia_from_any(path)[0], fo.BASES["stock"])
    assert room["block3"] == 3430 and not fb.check(room, ["a"]) and not fb.check(room, ["b"])
    with pytest.raises(SystemExit, match=r"block3: 4000 W wanted \(a 2000, b 2000\), 3430 W free"):
        run(monkeypatch, path, tmp_path / "out.hxf", ["a", "b"])


def test_floor_expand_blob0():
    """floor_expand_blob0: stock words -> enlarged (changed), enlarged -> the same (unchanged), a mix -> refused."""
    stock = need("stock")
    raw = struct.pack("<%dI" % len(w := e2_words(kp.load_l6ia_from_any(stock)[0])), *w)
    big, changed = pd.floor_expand_blob0(raw)
    assert changed and pd.floor_expand_blob0(big) == (big, False)
    mixed = bytearray(raw)
    struct.pack_into("<I", mixed, 4 * 43531, pd.FLOOR_E2[43531][1])
    with pytest.raises(SystemExit, match="neither"):
        pd.floor_expand_blob0(bytes(mixed))


def state_words(data):
    """{model: word 1 of each of its state records} of the image's Entry 4."""
    e = kp.get_entry_swapped(data, 4)
    return {m["name"]: [struct.unpack_from("<I", e, m["words"][10] + 20 * k + 4)[0] for k in range(m["words"][6])]
            for m in kp.parse_entry3_full(e)["models"]}


def test_dist_mix(monkeypatch, tmp_path, base):
    """Feature dist_mix on the base: every mono distortion the Stomp build changes gets its three knobs (Obsidian 7000 two; Entry 4, the
    Floor's model metadata), Table 2 counts + as many and Table 1 cost + patch_dist.COST, read through the Floor's own table
    literals; Entry 2: the Unbound base's as it is (enlarged already), the stock base's in exactly the six FLOOR_E2 words;
    Blob 0 stays under its cap; Blob 0, Entry 4 and Entry 5 grow by no more than floor_budget.NEEDS.
    Gegenprobe: the base itself has none of it (the knob names are not there). Copying to and from the Stomp (same ids,
    knobs, ranges, map expressions) is checked against a Stomp build, outside the tests (Firmware/Entwicklungsweg
    Floor.md, 7c)."""
    name, path = base
    out = tmp_path / "out.hxf"
    run(monkeypatch, path, out, ["dist_mix"])
    a, b = start(path), kp.load_l6ia_from_any(str(out))[0]
    assert pd.device(a)["name"] == pd.device(b)["name"] == "Helix Floor"
    wa, wb = e2_words(a), e2_words(b)
    assert len(wa) == len(wb)
    diff = {i: wb[i] for i in range(len(wa)) if wa[i] != wb[i]}
    assert diff == ({} if name == "unbound" else {i: v[1] for i, v in pd.FLOOR_E2.items()})
    ia, ib = (kp.parse_entry3_full(kp.get_entry_swapped(x, 4)) for x in (a, b))
    e0a, e0b = kp.get_entry_swapped(a, 0), kp.get_entry_swapped(b, 0)

    def rows(e0, ni):
        fo_, t1, n1, t2, n2 = pd.e0_tables(e0)
        c = [struct.unpack_from("<I", e0, fo_(t1 + 12 * i + 8))[0] for i in range(n1)
             if struct.unpack_from("<I", e0, fo_(t1 + 12 * i))[0] == ni]
        k = [struct.unpack_from("<3I", e0, fo_(t2 + 44 * i + 24, 12)) for i in range(n2)
             if struct.unpack_from("<I", e0, fo_(t2 + 44 * i))[0] == ni]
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
    b0 = [pd.eb.blob(struct.unpack("<%dI" % (len(e) // 4), e), 0)
          for e in (kp.get_entry_swapped(x, 5) for x in (a, b))]
    assert len(b0[1]) <= pd.FLOOR_BLOB0_SIZE
    nd = fb.NEEDS["dist_mix"]
    assert len(b0[1]) - len(b0[0]) <= nd["blob0"]
    assert len(kp.get_entry_swapped(b, 4)) - len(kp.get_entry_swapped(a, 4)) <= nd["meta"]
    assert len(kp.get_entry_swapped(b, 5)) - len(kp.get_entry_swapped(a, 5)) <= nd["db"]


WITH = {"auto_gain": ["dist_mix"], "menu": ["tuner"], "label_color": ["tuner"], "virtual": ["virtual_test"], "blocks_off": ["click"]}     # what a feature needs before it


def used(d):
    """The M4 cave's bytes taken in the image d: the hole's on the Unbound base (counted down, only differences mean anything), segment
    0's length on the stock base."""
    e0 = kp.get_entry_swapped(d, 0)
    free = pm.hole(e0)
    return -free[1] if free else kp._parse_e0_segments(e0)[0][2]


@pytest.mark.parametrize("base", ["stock", "unbound"])
@pytest.mark.parametrize("feature", [n for n in fo.FEATURES])
def test_m4_needs(feature, base):
    """Each feature built alone (with what it needs, WITH) takes no more of the M4 cave than floor_budget.NEEDS counts for it and
    what it needs, on the stock base what segment 0 of Entry 0 grows by, on the Unbound base what it takes of the hole: a module
    that NEEDS leaves out is caught (dsp_meter's 1 988 B were, 2026-12-21; nam_title's, on the Unbound base only, 2026-12-30)."""
    if (feature, base) == ("screen_mirror", "unbound"):
        pytest.skip("the base has its own mirror")
    data = kp.load_l6ia_from_any(need(base))[0]
    names = WITH.get(feature, []) + [feature]
    grown = used(fo.overlay(data, names)) - used(data)
    counted = sum(fb.NEEDS.get(n, {}).get("m4", 0) for n in fo.with_menu(names))
    assert grown <= counted, f"{feature}: {grown} B on the {base} base, NEEDS {counted} B"


HOLE_FEATURES = ["phones", "midi_block", "dist_mix", "auto_gain", "dsp_meter", "dsp_browser", "inst_level", "virtual_test", "edit_keep"]          # those with M4 code by add_code (and menu, virtual with them)


def test_unbound_hole():
    """On the Unbound base the modules lie in the zeros inside segment 0 (patch_floor_mirror.HOLE, the pin's m4), one under the
    other from the top down: Entry 0 keeps its length, and every other byte of segment 0 is the base's."""
    data = kp.load_l6ia_from_any(need("unbound"))[0]
    a, b = (kp.get_entry_swapped(d, 0) for d in (data, fo.overlay(data, HOLE_FEATURES)))
    lo, hi = pm.HOLE
    assert pm.hole(a) == (lo, hi) and hi - lo == fo.BASES["unbound"]["m4"] and len(a) == len(b)
    at, end = pm.offset(b, lo, hi - lo), 0x34 + 12 + kp._parse_e0_segments(a)[0][2]
    taken = hi - pm.hole(b)[1]
    assert 0 < taken <= sum(fb.NEEDS.get(n, {}).get("m4", 0) for n in fo.with_menu(HOLE_FEATURES))
    assert a[0x40:at + hi - lo - taken] == b[0x40:at + hi - lo - taken] and a[at + hi - lo:end] == b[at + hi - lo:end]
    assert pm.hole(kp.get_entry_swapped(kp.load_l6ia_from_any(need("stock"))[0], 0)) is None


def test_the_stock_base_is_never_taken_for_unbounds():
    """Segment 0 of the stock base grows by what is appended, up to the hole's end and no further: grown past it, hole()
    took it for the Unbound base's and looked for free room in the middle of the modules already there."""
    e0 = kp.get_entry_swapped(kp.load_l6ia_from_any(need("stock"))[0], 0)
    room = pm.HOLE[1] - pm.SEG0 - struct.unpack_from("<I", e0, 0x34)[0]
    assert room == fo.BASES["stock"]["m4"]
    with pytest.raises(SystemExit, match="run past"):
        pm.add_code(e0, b"\x01" * (room + 4))
    out, va = pm.add_code(e0, b"\x01" * room)
    assert va + room == pm.HOLE[1] and pm.hole(out) is None
    with pytest.raises(SystemExit, match="run past"):
        pm.add_code(out, b"\x01" * 4)


def test_hole_refusals():
    """A module that starts with a zero word (the next one would go over it) and one larger than what is free."""
    e0 = kp.get_entry_swapped(kp.load_l6ia_from_any(need("unbound"))[0], 0)
    with pytest.raises(SystemExit, match="zero word"):
        pm.add_code(e0, bytes(4) + b"\x01" * 4)
    with pytest.raises(SystemExit, match="run past"):
        pm.add_code(e0, b"\x01" * (fo.BASES["unbound"]["m4"] + 4))
    out, va = pm.add_code(e0, b"\x01" * 5 + bytes(9))              # its own trailing zeros are kept
    out, below = pm.add_code(out, b"\x02" * 6)
    assert va == pm.HOLE[1] - 16 and below == va - 8


def test_all_on_unbound(monkeypatch, tmp_path):
    """Every feature the Unbound base has room for, together, through main: budget, integrity check, partition guard."""
    names = [n for n in fo.FEATURES if n != "screen_mirror"]      # the base has its own mirror
    out = tmp_path / "out.hxf"
    took = {}                                                     # the M4 cave's bytes of the two that grow with every setting

    def measured(name):
        build = fo.FEATURES[name]

        def patch(data, *a):
            done = build(data, *a)
            took[name] = used(done) - used(data)
            return done
        monkeypatch.setitem(fo.FEATURES, name, patch)
    measured("virtual")
    measured("menu")
    run(monkeypatch, need("unbound"), out, names)
    for name, size in took.items():                               # with every setting there is
        assert 0 < size <= fb.NEEDS[name]["m4"], (name, size)
    assert len(took) == 2
    a, b = start(need("unbound")), kp.load_l6ia_from_any(str(out))[0]
    room = fb.free(a, fo.BASES["unbound"])
    assert not fb.check(room, ["gr"]) and not fb.check(room, names)
    names = fo.with_menu(names)
    needs = fb.needs_on(room)                                      # with NAM: NAM_NEEDS' Entry 2
    for r, i in (("entry2", 2), ("meta", 4), ("db", 5)):
        counted = sum(needs.get(n, {}).get(r, 0) for n in names) - fb.shared(r, names, room["strings_back"])
        assert len(kp.get_entry_swapped(b, i)) - len(kp.get_entry_swapped(a, i)) <= counted, r
    assert 0 < used(b) - used(a) <= sum(needs.get(n, {}).get("m4", 0) for n in names)
    wa, wb = state_words(a), state_words(b)
    assert all(wb[n][:len(v)] == v for n, v in wa.items())          # the base's records as they are (its NAM block's eight: the Stomp's word)
    new = [w for n, v in wb.items() for w in v[len(wa.get(n, ())):]]
    assert len(new) > 250 and set(new) == {pfg.STATE_TAG}           # the features' records: the Floor's word


def test_all_on_stock(monkeypatch, tmp_path):
    """Every feature together on the stock base: no two take the same place (edit_keep and di_blend share a function's entry).
    Every state record of Entry 4 carries the Floor's word, as all 7 077 of the stock image do: also those of the models
    and knobs the features add (click, phones, midi_block, dist_mix, di_blend, the gates, gr), which the helpers shared with
    the HX Stomp write with the Stomp's word."""
    out = tmp_path / "out.hxf"
    run(monkeypatch, need("stock"), out, list(fo.FEATURES))
    a, b = (state_words(kp.load_l6ia_from_any(str(x))[0]) for x in (need("stock"), out))
    count = lambda w: sum(len(v) for v in w.values())  # noqa: E731
    assert count(a) == 7077 and count(b) > count(a) + 250
    assert {w for v in a.values() for w in v} == {pfg.STATE_TAG} == {w for v in b.values() for w in v}


def test_strings_back():
    """The bytes the first feature with strings gives back in Entry 4: none on the stock base (it copies the section), on the
    Unbound base what gr's build shrinks by but for its own growth; a second one gives nothing more, and dist_mix, which adds
    no strings, gives none."""
    stock, unbound = (kp.load_l6ia_from_any(need(n))[0] for n in ("stock", "unbound"))
    back = fb.strings_back(kp.get_entry_swapped(unbound, 4))
    assert fb.strings_back(kp.get_entry_swapped(stock, 4)) == 0 and back == 105_472
    built = kp.get_entry_swapped(fo.overlay(unbound, ["gr"]), 4)
    grown = len(built) - len(kp.get_entry_swapped(unbound, 4))
    need_gr = fb.NEEDS["gr"]["meta"] - fb.shared("meta", ["gr"], back)
    assert fb.strings_back(built) == 0 and need_gr - 1_024 < grown <= need_gr < 0
    assert fb.shared("meta", ["gr"]) == 0 and fb.shared("meta", ["dist_mix"], back) == 0
    assert fb.shared("meta", ["gr", "fx_gate"], back) == fb.shared("meta", ["gr"], back) + 105_104


def test_budget_mirror(monkeypatch, tmp_path, base):
    """screen_mirror: the stock base's budget passes it, the Unbound base's refuses it before any change (the base has its
    own mirror: BASES mirror 0)."""
    name, path = base
    room = fb.free(kp.load_l6ia_from_any(path)[0], fo.BASES[name])
    bad = fb.check(room, ["screen_mirror"])
    if name == "stock":
        assert not bad
    else:
        assert bad == ["mirror: 1 x wanted (screen_mirror 1), 0 x free"]
        with pytest.raises(SystemExit, match=r"BUDGET \(unbound base\): mirror"):
            run(monkeypatch, path, tmp_path / "out.hxf", ["screen_mirror"])


def test_live_json_of_the_unbound_base(monkeypatch, tmp_path):
    """On the Unbound base the base's own mirror addresses go to <out>.live.json (BASES live), with no feature too."""
    out = tmp_path / "out.hxf"
    run(monkeypatch, need("unbound"), out, [])
    live = json.load(open(str(out) + ".live.json"))
    assert (live["mirror"], live["fm_ptr"], live["hxf_md5"]) == ("0x1001f208", "0x1001f5ec", md5(out))
