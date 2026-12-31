"""The stock firmware's own table code, run in unicorn on the stock image and on our build: the model tables
our build patches (Entry 0 Table 1 and Table 2: remove-model, add-fx-model, the metronome's add-model) must
read back through the firmware exactly as the firmware reads its own. Catches a wrong preset ID, a lost or
extra row (count) and a changed stock row before a RAM start (Stomp) or a flash (Floor). Not covered: Table 1's
end pointer and the browser lists (these functions don't read them).

Floor: FLOOR below (init 0x28134d84, lookup 0x28134e30 returning the DSP cost, field 3; Table 2 reader 0x280e01d4);
tests/test_floor_click.py runs it on the Floor build with the Metronome (kit_patch_amp's Floor branch).

Needs the stock .hxf (HX_STOMP_HXF, as tests/test_firmware.py) and unicorn. The build takes about a minute;
HXTRA_BUILT_HXF points at a built image instead, with the code cave's map patch_menu wrote
(HX_MODULE_MAP) beside it as <name>.cave.json or at HXTRA_BUILT_MAP; the fixture gives that map (or None) fourth. Idea after hx-unbound-floor's tests/test_floor_tables_sdram.py.

The firmware functions (HX Stomp 3.80.0, found by matching them to the Helix Floor's, whose addresses
helix-floor/docs/FINDINGS.md gives): the table init (sorts Table 1 by name index, fills the reverse map),
the DSP cost getter (binary search on Table 1: name index -> status, cost) and Table 2's row reader."""
import json
import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import patch_amp as pa  # noqa: E402

pytestmark = pytest.mark.firmware

DEVICE = {
    "HX_STOMP_HXF": dict(init=0x28e01c20, look=0x28e01ca0, field=1, t2=0x28de8f28,
                         maps=((0x10000000, 0x100000), (0x20000000, 0x10000), (0x28000000, 0x1000000))),
}
# The Helix Floor 3.80.0 (FINDINGS.md, "Where the relocated tables go"): its lookup returns the row's DSP cost.
# patch_amp doesn't build for it yet, so only its stock image is checked (test_floor_stock_reads_back).
FLOOR = dict(init=0x28134d84, look=0x28134e30, field=3, t2=0x280e01d4, tab1_ptrs=(0x28134d70, 0x28134db8),
             maps=((0x10000000, 0x100000), (0x20000000, 0x10000), (0x28000000, 0x2000000)))
FLAGS = dict(HX_BPM="1", HX_BREATHING_LINE="1", HX_CC_TAP="1", HX_CLICK="1", HX_DSP_METER="1", HX_FX_GATE="1",
             HX_GATE_SC="1", HX_GR="1", HX_LABEL_COLOR="1", HX_LONG_PRESS="1", HX_MORE_SNAPSHOTS="1",
             HX_NAM_SLOTS="2", HX_PRESET_COLOR="1", HX_TAP_COLOR="1", HX_TUNER="1", HX_USB_MONITOR="1",
             HX_DIST_XOVER="1")       # the full build (Wissen: "Kombination A")
RET, OUT, SP = 0x2000f000, 0x2000e000, 0x2000d000


def entry0(hxf):
    l6, _ = pa.load_l6ia_from_any(str(hxf))
    return pa.get_entry_swapped(l6, 0)


def segments(e0):
    """[(file offset, length, address)] of Entry 0's segments, any count (Stomp 7, Floor 4)."""
    out, off = [], 0x34
    for _ in range(struct.unpack_from("<I", e0, 16)[0]):
        n, dst, nxt = struct.unpack_from("<3I", e0, off)
        out.append((off + 12, n, dst))
        off = nxt
    return out


def table1(e0, dev=None):
    """Table 1 as built: [(name index, preset id, ?, dsp cost)], read statically."""
    if dev and "tab1_ptrs" in dev:          # the literals the init loads Table 1's start and end from: a build
        segs = segments(e0)                  # that moves Table 1 (Unbound: into SRAM, one row more) moves them too
        lit = lambda va: struct.unpack_from("<I", e0, next(p + va - d for p, n, d in segs if d <= va < d + n))[0]  # noqa: E731
        base, end = (lit(a) for a in dev["tab1_ptrs"])
        cnt = (end - base) // 12
        at = next(p + base - d for p, n, d in segs if d <= base < d + n)
        return [struct.unpack_from("<IHHI", e0, at + 12 * i) for i in range(cnt)]
    segs = pa._parse_e0_segments(e0)
    A = pa.e0_device(segs)
    fo = lambda va, n=4: pa._e0_vaddr_to_foff(segs, va, n)  # noqa: E731
    base = struct.unpack_from("<I", e0, fo(A.TAB1_BASE_PTRS[0]))[0]
    cnt = pa._decode_thumb_movw(bytes(e0[fo(A.TAB1_CNT_INSN):fo(A.TAB1_CNT_INSN) + 4]))[1]
    return [struct.unpack_from("<IHHI", e0, fo(base + 12 * i, 12)) for i in range(cnt)]


def emulate(e0, dev):
    """Run the firmware's table code on this Entry 0 -> ({name index: (status, cost)}, {name index: Table 2 row})."""
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_SP, UC_ARM_REG_LR
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    for base, size in dev["maps"]:
        mu.mem_map(base, size)
    for p, n, d in segments(e0):
        mu.mem_write(d, bytes(e0[p:p + n]))
    mu.mem_write(RET, b"\x00\xbf\x00\xbf")

    def call(fn, *args):
        for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1), args):
            mu.reg_write(reg, v)
        mu.reg_write(UC_ARM_REG_SP, SP)
        mu.reg_write(UC_ARM_REG_LR, RET | 1)
        mu.emu_start(fn | 1, RET, count=5_000_000)
        return mu.reg_read(UC_ARM_REG_R0)

    call(dev["init"])
    cost, t2 = {}, {}
    for ni in sorted({r[0] for r in table1(e0, dev)}):
        mu.mem_write(OUT, bytes(64))
        rc = call(dev["look"], ni, OUT)
        cost[ni] = (rc, struct.unpack("<I", bytes(mu.mem_read(OUT, 4)))[0])
        mu.mem_write(OUT, bytes(64))
        call(dev["t2"], ni, OUT)
        t2[ni] = bytes(mu.mem_read(OUT, 64))
    return cost, t2


@pytest.fixture(scope="module", params=list(DEVICE))
def images(request, tmp_path_factory):
    stock = os.environ.get(request.param)
    if not stock:
        pytest.skip(f"{request.param} is not set")
    pytest.importorskip("unicorn")
    built = os.environ.get("HXTRA_BUILT_HXF")
    if built:
        cave = Path(os.environ.get("HXTRA_BUILT_MAP") or Path(built).with_suffix(".cave.json"))
    else:
        built = tmp_path_factory.mktemp("built") / "out.hxf"
        cave = built.with_suffix(".cave.json")
        r = subprocess.run([sys.executable, str(ROOT / "build.py"), stock, "-o", str(built), "--no-check",
                            "--work", str(built.parent / "work")],     # several workers build this fixture at once
                           capture_output=True, text=True, cwd=ROOT,
                           env={**os.environ, **FLAGS, "HX_MODULE_MAP": str(cave)})
        assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    return entry0(stock), entry0(built), DEVICE[request.param], json.loads(cave.read_text()) if cave.exists() else None


def test_every_model_is_found(images):
    """The row lookup finds every Table 1 row of the build (the binary search needs the sort the init makes)
    and returns that row's word (DEVICE field); on the stock image as well, as the reference."""
    for e0 in images[:2]:
        rows = table1(e0)
        cost, _ = emulate(e0, images[2])
        bad = [(hex(r[0]), r[1], cost[r[0]]) for r in rows if cost[r[0]] != (0, r[images[2]["field"]])]
        assert not bad, bad[:10]


def test_build_changes_only_its_own_models(images):
    """Stock models the build keeps read back from Table 1 exactly as on the stock image, and from Table 2 too
    except for their knob count (words 2 and 4), which features raise (Distortion Crossover: 6 -> 9); the build's
    own models (new name indices: NAM A2 Lite, the metronome) are found."""
    stock, built, dev, _ = images
    rs, rb = table1(stock), table1(built)
    cs, ts = emulate(stock, dev)
    cb, tb = emulate(built, dev)
    gone = {r[0] for r in rs} - {r[0] for r in rb}
    new = {r[0] for r in rb} - {r[0] for r in rs}
    assert len(gone) == 1 and len(new) == 2, (gone, new)        # NAM replaces Xenomorph Fuzz Mono; + NAM, metronome
    kept = {r[0] for r in rs} & {r[0] for r in rb}
    changed = [hex(ni) for ni in kept if cs[ni] != cb[ni]]
    assert not changed, changed[:10]
    for ni in kept:
        a, b = struct.unpack("<16I", ts[ni]), struct.unpack("<16I", tb[ni])
        other = [k for k in range(16) if a[k] != b[k] and k not in (2, 4)]
        assert not other and b[2] >= a[2] and b[4] >= a[4], (hex(ni), a, b)
    assert all(cb[ni][0] == 0 for ni in new)
    assert {cb[ni][1] for ni in new} == {555, 181}               # build.py's NAM and patch_click.PRESET_ID


def floor_images():
    """The Floor images to check: the stock one (HELIX_FLOOR_HXF) and, when set, a Floor build (HXTRA_FLOOR_HXF: the
    pinned Unbound base or tools/floor_overlay.py's output on it)."""
    return [v for v in ("HELIX_FLOOR_HXF", "HXTRA_FLOOR_HXF") if os.environ.get(v)]


@pytest.mark.parametrize("var", floor_images() or [pytest.param("HELIX_FLOOR_HXF", marks=pytest.mark.skip("no Floor image"))])
def test_floor_stock_reads_back(var):
    """The same harness on a Helix Floor image: every Table 1 row is found with its DSP cost, through the firmware's
    own init and lookup. Table 1 is read where the init's literals point (stock 0x2813520c, 823 rows; the Unbound base
    moves it to SRAM 0x100119a4 with 824, its NAM row preset ID 380). Checked 2026-12-07: stock and the base pass."""
    floor = os.environ[var]
    pytest.importorskip("unicorn")
    e0 = entry0(floor)
    rows = table1(e0, FLOOR)
    cost, t2 = emulate(e0, FLOOR)
    bad = [(hex(r[0]), cost[r[0]], r[3]) for r in rows if cost[r[0]] != (0, r[3])]
    assert not bad, bad[:10]
    assert sum(1 for b in t2.values() if any(b)) >= len(rows) // 2
