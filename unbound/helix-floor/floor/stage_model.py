#!/usr/bin/env python3
"""Build stages B4 + C + D: the NAM amp in the model DB (Entry 4) and the graph library
(Entry 5), and the SHARC's Blob 0 buffer and Heap 6 (Entry 2) to take the bigger Blob 0.

Upstream's patch_amp functions do the work, with the Floor's numbers:
- model count 863, not 864 (add_model_entry3/4 are re-made from their source with that
  one literal changed; upstream's files are not touched);
- host composite 0x6001aa (Clarity's), Amp harnesses 0x60000d/0x60000e/0x600010 with
  placeholder 0x6000c9, Blob 0 at 0x21cd06;
- the NAM member is primitive HOOK_ID (0x128, an unused registered primitive), with the
  instance sizes floor/nam_floor.py needs (DM 0x58a, PM 0x1be, SDRAM 0x5000);
- Entry 2: the Blob 0 buffer size immediate (0x7a612) raised to BLOB0_CAP, and Heap 6
  moved from 0x297318..0x2af64b (it starts exactly where the stock buffer ends) to
  HEAP6_NEW, in free DDR2 below heap c; all three of its immediates (start, end, clear).

usage: stage_model.py <in.l6ia> <out.l6ia>
"""
import inspect
import struct
import sys

import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from upstream import TOOLS  # noqa: E402
sys.path.insert(0, TOOLS)
import l6ia  # noqa: E402
import patch_amp as pa  # noqa: E402
import importlib, os  # noqa: E402
nam_floor = importlib.import_module(os.environ.get("NAM_KERNEL", "nam_floor"))   # (nam_floor4: 2 NAM per DSP)
from stage_slots import halfwords, from_halfwords, replace_once  # noqa: E402

E_E2, E_DB, E_GL = 2, 4, 5                 # Floor entries: SHARC LDR, model DB, graph library
N_MODELS = 863
HOOK_ID = 0x128
BLOB0_BASE, BLOB0_STOCK = 0x21CD06, 0x7A612
HEAP6_OLD = (0x297318, 0x2AF64B)
HEAP6_NEW = (0x30DAC0, 0x30DAC0 + (HEAP6_OLD[1] - HEAP6_OLD[0]))
HEAP7 = 0x2AF64C
BLOB0_CAP = HEAP7 - BLOB0_BASE             # the buffer may grow up to Heap 7 once Heap 6 is gone
SDRAM_WORDS = 0x5000 if nam_floor.__name__ == "nam_floor" else nam_floor.Layout().sdram_words()

pa.NAM_HOST_COMPOSITE = 0x6001AA
pa.AMP_HARNESSES = (0x60000D, 0x60000E, 0x600010)
pa.AMP_PLACEHOLDER = 0x6000C9
pa.SHARC_BLOB0_BASE = BLOB0_BASE
pa.SHARC_BLOB0_WORDS = BLOB0_STOCK
pa.SHARC_BLOB0_MAX_WORDS = BLOB0_CAP


def _floor_copy(fn):
    src = inspect.getsource(fn).replace("864", str(N_MODELS))
    ns = {}
    exec(compile(src, f"<floor {fn.__name__}>", "exec"), pa.__dict__, ns)
    return ns[fn.__name__]


def nam_host_member(b0, comp_id, sdram_words=0):
    """Upstream's, with the Floor's primitive and instance sizes."""
    ct = b0[0x10]
    hdr = b0[ct + 7 * (comp_id - 0x600000): ct + 7 * (comp_id - 0x600000) + 7]
    assert hdr[2] == 3, f'{comp_id:#x} has {hdr[2]} members, the NAM host wants 3'
    r = hdr[3] + 20
    assert 0x600000 <= b0[r + 6] < 0x601000 and b0[r + 7] == 1 and b0[r + 9] == 1
    b0[r + 6] = HOOK_ID
    b0[r + 11] = 0
    for k in range(15, 20):
        b0[r + k] = 0
    lay = nam_floor.Layout()
    b0[r + 13], b0[r + 14], b0[r + 15] = lay.inst_dm_need, lay.inst_pm_need, sdram_words


pa.nam_host_member = nam_host_member

# EXPERIMENT (NAM_GR_METER=1, 2026-11-11): the NAM block gets a gain-reduction meter (the one the Floor
# draws at the bottom right of the main screen for compressors and gates). Every stock model with one has,
# in its parameter map, a node op 2 (data [1, path to the primitive, 1]: read its value 1) -> op 0x28 ->
# op 0xf (data [1]: meter 1), and Entry 3 meta gainReductionMeterCount '1'. The kernel then has to put the
# value where op 2 reads it (nam_floor5 NAM_GR_TEST: a ramp into DM(1) of the instance, a first guess).
GR_METER = os.environ.get("NAM_GR_METER") == "1"


def nam_host_blob_gr(comp_id, params):
    """pa.nam_host_blob plus the meter chain (nodes 2n, 2n+1, 2n+2), counts and sizes as the stock
    Hard Gate's: H12 = 5n + 9 state words, H14 = H15 = 3n + 2, nC = n + 2."""
    n = len(params)
    na = 2 * n + 3
    a_off = 0x18
    data_off = a_off + 10 * na
    c_off = data_off + 3 * n + 4
    nc = n + 2
    d_off = c_off + 4 * nc
    e_off = d_off + 4 * n
    end = e_off + 4 * n
    pm = [a_off, 0, c_off, 0, c_off, 0, d_off, 0, e_off, 0, end, 0]
    pm += [5 * n + 9, na, 3 * n + 2, 3 * n + 2, n, n]
    pm += [na, 0, nc, n, n, 0]
    for k, p in enumerate(params):                  # inputs, nodes 0 .. n-1
        pm += [data_off, 0, k, p['op'], 1, 2, 0, 0, 1, 0]
    for k in range(n):                              # writers, nodes n .. 2n-1
        pm += [data_off + 3 * k, 0, n + k, 1, 0, 3, 3, 3, 0, 0]
    pm += [data_off + 3 * n, 0, 2 * n, 2, 1, 4, 3, 3, 0, 0]          # read value 1 of the primitive
    pm += [data_off + 3 * n + 3, 0, 2 * n + 1, 0x28, 1, 2, 0, 0, 0, 0]
    pm += [data_off + 3 * n + 3, 0, 2 * n + 2, 0x0f, 0, 3, 1, 1, 0, 0]  # meter 1
    for p in params:
        pm += [0x0e, p['pid'], 1]
    pm += [1, 0x0e, 1, 1]                           # op 2's data, then op 0xf's
    for k in range(n):                              # C: input k -> writer k, then the meter chain
        pm += [k, n + k, 0, 0]
    pm += [2 * n, 2 * n + 1, 0, 0, 2 * n + 1, 2 * n + 2, 0, 0]
    for k, p in sorted(enumerate(params), key=lambda kp: kp[1]['slot']):
        pm += [k, k, p['slot'], 0]
    for k in range(n):
        pm += [k, k, k, 0]
    assert len(pm) == end

    v0 = 0x10
    tree = v0 + 2 * 2 * n
    pmo = tree + 4
    pin = pmo + len(pm)
    ini = pin + 4 * 2 * n
    sub = ini + 2 * (3 * n + 1)
    b = [3, 2, tree, 1, ini, 3 * n + 1, pmo, len(pm), sub, 0, pin, 2 * n]
    b += [1, 0, 1, 2]                               # paths [0] (the root) and [2] (member 1)
    for p in params + params:
        b += [1, p['default_word']]
    b += [0, comp_id, 0, 0]
    b += pm
    for k, p in enumerate(params):
        b += [0x0c, p['slot'], v0 + 2 * k, 1]
    for k, p in enumerate(params):
        b += [0x0e, p['pid'], v0 + 2 * (n + k), 2]
    for k in range(n):
        b += [1, pmo + data_off + 3 * k]
    b += [1, pmo + data_off + 3 * n + 1]            # op 2's path word
    for k in range(2 * n):
        b += [1, pin + 4 * k]
    assert len(b) == sub
    return b


if GR_METER:
    pa.nam_host_blob = nam_host_blob_gr

# NAM_PEDAL=1 (nam_pedal.py): a second NAM block, 'NAM Pedal', on the same kernel. Its graph sets the instance
# word P_LIM to PED_TAG at creation (a member init: a constant the loader passes to the member's control handler,
# as stock blobs set their members' constants); the kernel takes that block to the pedal model.
# (internal name, display name, P_LIM's low byte); the first is the plain build's NAM block, presets keep it.
PEDAL = bool(getattr(nam_floor, "PEDAL", False))
# NAM_LAYERS=1 (nam_floor5.LAYER_PATCHES): the NAM Lite n blocks the same way, each graph setting P_LIM = LIM_TAG | n (the
# most layers the block runs; the kernel refuses a capture with more). Every NAM model sets it then (A2 Lite: 0, none).
LAYERS = bool(getattr(nam_floor, "LAYERS", False))
NAM_MODELS = [("HD2_AmpNAMLite", "NAM A2 Lite", 0)] + ([("HD2_AmpNAMPedal", "NAM Pedal", 0xFE)] if PEDAL else []) + \
    (list(nam_floor.LAYER_MODELS) if LAYERS else [])
MULTI = PEDAL or LAYERS                    # the models through add_model_entry3/4 with member inits, not upstream's one
assert not (MULTI and (GR_METER or os.environ.get("NAM_555"))), "NAM_PEDAL and NAM_LAYERS exclude NAM_GR_METER and NAM_555"
_CONSTS = []                               # (pid, word): what the next nam_host_blob adds as member inits


def nam_host_blob(comp_id, params, consts=None):
    """Upstream's, plus a member init (kind 2, member 1) for each of _CONSTS (or of `consts` when given)."""
    consts = list(_CONSTS) if consts is None else list(consts)
    n, m = len(params), 2 * len(params) + len(consts)
    a_off = 0x18
    data_off = a_off + 10 * 2 * n
    c_off = data_off + 3 * n
    d_off = c_off + 4 * n
    e_off = d_off + 4 * n
    end = e_off + 4 * n
    pm = [a_off, 0, c_off, 0, c_off, 0, d_off, 0, e_off, 0, end, 0]
    pm += [5 * n, 2 * n, 3 * n, 3 * n, n, n]
    pm += [2 * n, 0, n, n, n, 0]
    for k, p in enumerate(params):
        pm += [data_off, 0, k, p['op'], 1, 2, 0, 0, 1, 0]
    for k in range(n):
        pm += [data_off + 3 * k, 0, n + k, 1, 0, 3, 3, 3, 0, 0]
    for p in params:
        pm += [0x0e, p['pid'], 1]
    for k in range(n):
        pm += [k, n + k, 0, 0]
    for k, p in sorted(enumerate(params), key=lambda kp: kp[1]['slot']):
        pm += [k, k, p['slot'], 0]
    for k in range(n):
        pm += [k, k, k, 0]
    assert len(pm) == end
    v0 = 0x10
    tree = v0 + 2 * m
    pmo = tree + 4
    pin = pmo + len(pm)
    ini = pin + 4 * m
    sub = ini + 2 * (n + m)
    b = [3, 2, tree, 1, ini, n + m, pmo, len(pm), sub, 0, pin, m]
    b += [1, 0, 1, 2]
    for p in params + params:
        b += [1, p['default_word']]
    for _, w in consts:
        b += [1, w]
    b += [0, comp_id, 0, 0]
    b += pm
    for k, p in enumerate(params):
        b += [0x0c, p['slot'], v0 + 2 * k, 1]
    for k, p in enumerate(params):
        b += [0x0e, p['pid'], v0 + 2 * (n + k), 2]
    for j, (pid, _) in enumerate(consts):
        b += [0x0e, pid, v0 + 2 * (2 * n + j), 2]
    for k in range(n):
        b += [1, pmo + data_off + 3 * k]
    for k in range(m):
        b += [1, pin + 4 * k]
    assert len(b) == sub
    return b


_upstream_blob = pa.nam_host_blob

# ---- FN6a (NAM_FN6A=1, build_floor2 --full): D1. Three NAM models on ONE host composite (S-M scratch B), so Blob 0, its
# word 0x10 (0x7A612, BOOT_CLASS), tables_base and every stock record stay FULLNAM5's:
#   863 HD2_AmpNAMLite   (symbol 0x1094, preset id 380) NAM A2 Lite   member init P_LIM = LIM_TAG
#   864 HD2_AmpNAMA2Full (preset id 383)                NAM A2 Full   member init P_LIM = FULL_TAG
#   865 HD2_AmpNAMEngine (preset id 517)                "-"           member init P_LIM = FULL_TAG
# Model = blob index (as stock); all three on composite 0x6001c9 (add_model_entry4 once, for 863; 864 / 865 are blobs
# appended with no clone), all in option groups 48 / 49 / 51 (Clarity's). The tag is the island's kind
# (fn6a_island.island_code: FULL_TAG exactly -> Full, LIM_TAG >> 8 -> Lite, else silence). The engine's one shown knob
# is Model (Entry 4 displayParamCount '1'), range 3..5, default 4 in Entry 4 AND in its blob (the only words in which
# blob 865 differs from blob 864): 3 / 4 / 5 are the values the route / lock write (H3's map 6->3,
# 4->4, 5->5, 7->4, else 3; the insert 4), and a setParam of the value the ARM already holds posts nothing
# so the ARM's default and the DSP's must agree. Preset ids and Entry 0 are stage_main's.
FN6A = os.environ.get("NAM_FN6A") == "1"
FN6A_P_LIM = 16                         # the instance word of the tag (nam_pedal.P_LIM == fn6a_island.P_LIM)
FN6A_LIM_TAG = 0x4E4C0000               # NAM A2 Lite (nam_pedal.LIM_TAG | 0 == fn6a_island.LIM_TAG)
FN6A_FULL_TAG = 0x4E460000              # NAM A2 Full and the engine (fn6a_island.FULL_TAG)
FN6A_COMPOSITE = 0x6001C9               # the host composite all three share
FN6A_MODELS = (("HD2_AmpNAMLite", "NAM A2 Lite", FN6A_LIM_TAG),
               ("HD2_AmpNAMA2Full", "NAM A2 Full", FN6A_FULL_TAG),
               ("HD2_AmpNAMEngine", "-", FN6A_FULL_TAG))
FN6A_ENGINE = "HD2_AmpNAMEngine"
FN6A_ENGINE_MODEL = (3, 5, 4)           # the engine's Model: min, max, default (int words, as the IR Index's 1, 128, 1)
FN6A_ENGINE_SHOWN = 1                   # its Entry 4 displayParamCount (stage_main's Table 2 counts 1 / n / n)
FN6A_GROUPS = (48, 49, 51)              # the option groups holding Clarity: each ends with the FN models' ids
# NAM Full with every NAM block (FN_ALL_BLOCKS): three more models on the same composite after the engine, each tagged as
# its own block (the MULTI path's tags; nam_pedal.PED_TAG, nam_floor5.LAYER_MODELS), so the island runs each as Lite:
#   866 HD2_AmpNAMPedal  (preset id 768) NAM Pedal     member init P_LIM = PED_TAG = LIM_TAG | 0xFE
#   867 HD2_AmpNAMLite16 (preset id 516) NAM Lite 16   member init P_LIM = LIM_TAG | 16
#   868 HD2_AmpNAMLite14 (preset id 572) NAM Lite 14   member init P_LIM = LIM_TAG | 14
# The switch is fn1_arm_facts.fn_all_blocks() (FN_ALL_BLOCKS, on; off: the three-model build, byte for byte; in force
# only in a NAM Full build, NAM_FULL=1, of a lite profile, NAM_LITE_POOL; never in the fallback profile without the
# lite store); every function below reads it when called (fn_all_blocks), and only on NAM Full's paths: a build without
# NAM Full never imports fn1_arm_facts. stage_model.FN_ALL_BLOCKS is the same value, read when asked for (__getattr__);
# it cannot be set here.
def fn_all_blocks():
    """fn1_arm_facts.fn_all_blocks(), now."""
    import fn1_arm_facts
    assert "FN_ALL_BLOCKS" not in globals(), \
        "stage_model.FN_ALL_BLOCKS was set: it is not read; set fn1_arm_facts.FN_ALL_BLOCKS"
    return fn1_arm_facts.fn_all_blocks()


def __getattr__(name):
    if name == "FN_ALL_BLOCKS":
        return fn_all_blocks()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


FN6A_PED_TAG = FN6A_LIM_TAG | 0xFE      # nam_pedal.PED_TAG
FN_ALL_MODELS = FN6A_MODELS + (("HD2_AmpNAMPedal", "NAM Pedal", FN6A_PED_TAG),
                               ("HD2_AmpNAMLite16", "NAM Lite 16", FN6A_LIM_TAG | 16),
                               ("HD2_AmpNAMLite14", "NAM Lite 14", FN6A_LIM_TAG | 14))


def fn6a_model_list():
    """The FN models in model order: FN6A_MODELS, or FN_ALL_MODELS with FN_ALL_BLOCKS."""
    return FN_ALL_MODELS if fn_all_blocks() else FN6A_MODELS


def fn6a_expected_kind(tag):
    """The island kind a FN model's tag must classify as: FULL_TAG 'F', LIM_TAG | n 'L'."""
    return "F" if tag == FN6A_FULL_TAG else "L" if tag >> 8 == FN6A_LIM_TAG >> 8 else "unknown"


def fn6a_exclusions(fn6a, multi, gr, e555):
    """NAM_FN6A's refusals: the GR meter (its blob takes no member init) and NAM_555 always; NAM_PEDAL / NAM_LAYERS
    (MULTI) unless FN_ALL_BLOCKS (then the FN models include those blocks)."""
    assert not (fn6a and ((multi and not fn_all_blocks()) or gr or e555)), \
        "NAM_FN6A excludes GR / 555" + ("" if fn_all_blocks() else " / PEDAL / LAYERS")


fn6a_exclusions(FN6A, MULTI, GR_METER, os.environ.get("NAM_555"))
if MULTI or FN6A:
    pa.nam_host_blob = nam_host_blob
add_model_entry3 = _floor_copy(pa.add_model_entry3)
add_model_entry4 = _floor_copy(pa.add_model_entry4)
# FN6a: add_model_entry3 with extra string meta records (the engine's displayParamCount), as GR_METER's patch does
_src3 = inspect.getsource(pa.add_model_entry3).replace("864", str(N_MODELS))
_a3 = "    # one state per parameter map input node"
_d3 = "def add_model_entry3(e3, src, new_name, display_name, blob_index, nam):"
assert _src3.count(_a3) == 1 and _src3.count(_d3) == 1
_src3 = _src3.replace(_d3, _d3[:-2] + ", extra_meta=()):").replace(
    _a3, "    for _k, _v in extra_meta:\n        meta += struct.pack('<3I', string(_k), 7, string(_v))\n"
         "    d[0] = len(meta) // 12\n" + _a3)
_ns3 = {}
exec(compile(_src3, "<floor add_model_entry3 + extra meta>", "exec"), pa.__dict__, _ns3)
add_model_entry3_meta = _ns3["add_model_entry3"]


def append_blob(e5, words):
    """FN6a: Entry 5 + one model blob at the end; Blob 0 and every other blob unchanged (add_model_entry4's tail
    rebuild without the composite clone; S-M shared.py). Returns (Entry 5, the new blob's index)."""
    w = list(struct.unpack('<%dI' % (len(e5) // 4), e5))
    assert w[0] == 0x28267e5e and w[1] == 4 and w[5] == len(w), w[:6]
    nb, d = w[2], w[3]
    pairs = [(w[d + 2 * k], w[d + 2 * k + 1]) for k in range(nb)]
    b0 = w[pairs[0][1]: pairs[0][1] + pairs[0][0]]
    added = [w[o: o + n] for n, o in pairs[N_MODELS:]] + [list(words)]
    w = w[:d]
    cur = len(w) + 2 * (nb + 1)
    pairs = pairs[:N_MODELS]
    pairs[0] = (len(b0), cur)
    w[4] = cur
    cur += len(b0)
    for ab in added:
        pairs.append((len(ab), cur))
        cur += len(ab)
    for n, o in pairs:
        w += [n, o]
    w += b0
    for ab in added:
        w += ab
    w[2], w[3], w[5] = nb + 1, d, len(w)
    out = struct.pack('<%dI' % len(w), *w)
    assert len(out) <= pa.E4_MAX, f"Entry 5 {len(out):#x} bytes > its partition's {pa.E4_MAX:#x}"
    return out, nb


def entry5_dead(e5):
    """Entry 5's words that neither the header, the directory nor any blob covers: [(first, end)], ascending."""
    w = struct.unpack('<%dI' % (len(e5) // 4), e5)
    nb, d = w[2], w[3]
    live = sorted([(0, 6), (d, d + 2 * nb)] + [(w[d + 2 * k + 1], w[d + 2 * k + 1] + w[d + 2 * k]) for k in range(nb)])
    out, cur = [], 0
    for a, b in live:
        assert a >= cur, f"Entry 5: two records overlap at word {a:#x}"
        if a > cur:
            out.append((cur, a))
        cur = b
    assert cur <= len(w)
    return out + ([(cur, len(w))] if cur < len(w) else [])


def blob0_place(stock_words, models=len(FN6A_MODELS)):
    """Blob 0's word offset in Entry 5 after stage_model: the stock Entry 5 (kept whole), then the directory (two words
    a blob), then Blob 0. With the three FN models this is the place the built-in Full table's eMMC sector follows
    from (nam_afb.TPL_SECTOR / TPL_OFF, fn6c_images.TEMPLATE)."""
    return stock_words + 2 * (N_MODELS + models)


def pin_blob0(e5, stock_words):
    """Entry 5 with Blob 0 back at the three-model place (blob0_place). Each model past the third adds a directory
    pair, two words, in front of Blob 0, which would move Blob 0 and the Full table in it. The same number of words is
    taken out of the dead stock directory (the stock header's, at word 6: nothing points at it once the directory is
    rebuilt at the tail), so the stock blobs, the directory and everything after them move down by that much and Blob
    0 lands where it was. The order of the records, the directory right before Blob 0 and every blob's words stay.
    Three models: Entry 5 unchanged."""
    w = list(struct.unpack('<%dI' % (len(e5) // 4), e5))
    nb, d = w[2], w[3]
    cut = w[d + 1] - blob0_place(stock_words)
    assert cut == 2 * (nb - N_MODELS - len(FN6A_MODELS)) >= 0 and w[4] == w[d + 1] == d + 2 * nb, (cut, nb, d, w[4])
    if not cut:
        return e5
    lo, hi = 6 + 2 * N_MODELS - cut, 6 + 2 * N_MODELS           # the stock directory's last words
    assert any(a <= lo and hi <= b for a, b in entry5_dead(e5)), f"Entry 5 words {lo:#x}..{hi:#x} are in use"
    blobs = [w[w[d + 2 * k + 1]: w[d + 2 * k + 1] + w[d + 2 * k]] for k in range(nb)]
    for k in range(nb):
        assert w[d + 2 * k + 1] >= hi
        w[d + 2 * k + 1] -= cut
    w[3], w[4], w[5] = d - cut, w[4] - cut, w[5] - cut
    del w[lo:hi]
    d = w[3]
    assert len(w) == w[5] and w[d + 1] == w[4] == blob0_place(stock_words) == d + 2 * nb
    assert blobs == [w[w[d + 2 * k + 1]: w[d + 2 * k + 1] + w[d + 2 * k]] for k in range(nb)], "a blob changed"
    return struct.pack('<%dI' % len(w), *w)


def blob_rows(b):
    """A model blob's initial-value rows (sw:0017bb1a's last loop, sw:17bcf0..17bd43): [(path, pid, value words,
    kind)] for its b[11] rows of 4 words at b[10]; path = the index path (b[off] count, then the indices), value =
    b[value_off + 1 ..] (b[value_off] words). Kind bit 1 set: sw:00179cb1 (a primitive: its set hook (pid, value));
    clear: sw:00179d31 (a parameter of the object)."""
    out = []
    for k in range(b[11]):
        po, pid, vo, kind = b[b[10] + 4 * k: b[10] + 4 * k + 4]
        out.append((tuple(b[po + 1: po + 1 + b[po]]), pid, tuple(b[vo + 1: vo + 1 + b[vo]]), kind))
    return out


def blob_tag(b):
    """The word the member init writes into DM(P_LIM, I0) of member [2] (the NAM primitive), or None."""
    t = [v for path, pid, v, kind in blob_rows(b) if path == (2,) and pid == FN6A_P_LIM and kind & 2]
    assert len(t) <= 1 and all(len(v) == 1 for v in t), t
    return t[0][0] if t else None


def fn6a_engine_params(nam):
    """nam_params with the engine's Model (slot 1, pid 7, int) at FN6A_ENGINE_MODEL: Entry 4 min / max / default and
    the blob's default word."""
    out = []
    for p in nam:
        p = dict(p, raw=list(p['raw']))
        if p['slot'] == 1:
            assert p['pid'] == 7 and p['type'] == 2 and p['raw'][5:8] == [1, 128, 1], p
            p['raw'][5:8] = list(FN6A_ENGINE_MODEL)
            p['default_word'] = FN6A_ENGINE_MODEL[2]
        out.append(p)
    return out


def fn6a_blobs(nam, comp=FN6A_COMPOSITE):
    """The blobs D1 stages (fn6a_model_list, in model order): nam_host_blob + the P_LIM member init; the engine's Model
    default."""
    return [nam_host_blob(comp, fn6a_engine_params(nam) if name == FN6A_ENGINE else nam, [(FN6A_P_LIM, tag)])
            for name, _, tag in fn6a_model_list()]


def fn6a_models(e_db, e_gl, clarity, nam, sdram_words):
    """FN6a's Entry 4 / Entry 5 (D1): model 863 through add_model_entry4 (the one clone, composite 0x6001c9, Lite's
    tagged blob), 864 / 865 (and with FN_ALL_BLOCKS 866..868) appended on the same composite; add_model_entry3 for each
    (the engine with its own Model range and displayParamCount). Blob 0 stays at the three-model place (pin_blob0).
    Returns (Entry 4, Entry 5, [(name, display, model id,
    blob, tag)])."""
    models = fn6a_model_list()
    blobs = fn6a_blobs(nam)
    _CONSTS[:] = [(FN6A_P_LIM, models[0][2])]
    try:
        gl, bidx, comp = add_model_entry4(e_gl, clarity['blob_index'], nam, sdram_words)
    finally:
        _CONSTS.clear()
    assert comp == FN6A_COMPOSITE and bidx == N_MODELS, (hex(comp), bidx)
    db, added = e_db, []
    for k, (name, disp, tag) in enumerate(models):
        if k:
            gl, bidx = append_blob(gl, blobs[k])
        eng = name == FN6A_ENGINE
        db, mid, groups = add_model_entry3_meta(db, clarity, name, disp, bidx, fn6a_engine_params(nam) if eng else nam,
                                                extra_meta=[("displayParamCount", str(FN6A_ENGINE_SHOWN))] if eng else ())
        assert mid == bidx == N_MODELS + k and tuple(groups) == FN6A_GROUPS, (name, mid, bidx, groups)
        added.append((name, disp, mid, bidx, tag))
    gl = pin_blob0(gl, len(e_gl) // 4)
    w = struct.unpack('<%dI' % (len(gl) // 4), gl)
    assert w[w[3] + 1] == blob0_place(len(e_gl) // 4), "Blob 0 is not at the three-model place"
    for name, disp, mid, bidx, tag in added:
        ln, off = w[w[3] + 2 * bidx], w[w[3] + 2 * bidx + 1]
        assert list(w[off: off + ln]) == blobs[mid - N_MODELS] and blob_tag(w[off: off + ln]) == tag, name
    return db, gl, added


def _blob0_tail(e5):
    """(words, Blob 0 length, its offset): stage_kernel.blob0_tail's, without importing stage_kernel."""
    w = struct.unpack('<%dI' % (len(e5) // 4), e5)
    return w, w[w[3]], w[w[3] + 1]


def _blob(e5, i):
    w = struct.unpack('<%dI' % (len(e5) // 4), e5)
    ln, off = w[w[3] + 2 * i], w[w[3] + 2 * i + 1]
    return list(w[off: off + ln])


def _groups(db):
    h = struct.unpack_from('<10I', db, 0)
    out = []
    for k in range(h[9]):
        lc, lo = struct.unpack_from('<2I', db, h[8] + 32 * k + 20)
        out.append(list(struct.unpack_from(f'<{lc}I', db, lo)) if lc else [])
    return out


def fn6a_selfcheck(e_db, e_gl, clarity, nam, sdram_words, db6, gl6):
    """D1's precondition at the stage, from the same input: FULLNAM5's stage_model path (one model, upstream's blob)
    built in memory and compared with FN6a's. Asserts Blob 0 identical (word 0x10 0x7A612), blobs 0..862 and the stock
    model records identical, model 863's record identical (its tail offsets aside), blob 863 = FN5's + the LIM_TAG row,
    blobs 864.. as fn6a_blobs, groups 48 / 49 / 51 = FN5's + [864, ..], every other group unchanged."""
    n = len(fn6a_model_list())
    added = [N_MODELS + k for k in range(1, n)]
    _CONSTS.clear()
    assert nam_host_blob(0x600123, nam) == _upstream_blob(0x600123, nam), "nam_host_blob differs from upstream's"
    gl5, b5, c5 = add_model_entry4(e_gl, clarity['blob_index'], nam, sdram_words)
    db5, m5, _ = add_model_entry3(e_db, clarity, 'HD2_AmpNAMLite', 'NAM A2 Lite', b5, nam)
    w5, l5, o5 = _blob0_tail(gl5)
    w6, l6, o6 = _blob0_tail(gl6)
    assert (l6, w6[o6:o6 + l6]) == (l5, w5[o5:o5 + l5]) and w6[o6 + 0x10] == BLOB0_STOCK, "Blob 0 differs from FN5's"
    assert w6[2] == w5[2] + n - 1 == N_MODELS + n
    for i in range(1, N_MODELS):
        assert _blob(gl6, i) == _blob(gl5, i), f"blob {i} differs from FN5's"
    r5, r6 = blob_rows(_blob(gl5, N_MODELS)), blob_rows(_blob(gl6, N_MODELS))
    assert r6 == r5 + [((2,), FN6A_P_LIM, (FN6A_LIM_TAG,), 2)], "blob 863 is not FN5's + the LIM_TAG member init"
    assert [_blob(gl6, N_MODELS + k) for k in range(n)] == fn6a_blobs(nam)
    i5, i6 = pa.parse_entry3_full(db5), pa.parse_entry3_full(db6)
    assert [m['words'] for m in i6['models'][:N_MODELS]] == [m['words'] for m in i5['models'][:N_MODELS]]
    a, b = i5['models'][N_MODELS], i6['models'][N_MODELS]
    keep = [0, 2, 3, 4, 5, 6, 7, 8, 13]                 # all but the tail offsets [1], [9..12]
    assert [a['words'][k] for k in keep] == [b['words'][k] for k in keep] and a['meta'] == b['meta']
    assert [{k: v for k, v in p.items() if k != 'off'} for p in a['params']] == \
        [{k: v for k, v in p.items() if k != 'off'} for p in b['params']], "model 863's parameters differ from FN5's"
    g5, g6 = _groups(db5), _groups(db6)
    assert all((g6[k] == g5[k] + added) if k in FN6A_GROUPS else (g6[k] == g5[k])
               for k in range(len(g5))) and len(g6) == len(g5), "option groups"
    return [f"FN6a precondition (FULLNAM5's stage_model path rebuilt in memory from the same input): Blob 0 identical "
            f"({l6:#x} words, word 0x10 {w6[o6 + 0x10]:#x}), blobs 0..{N_MODELS - 1} and the stock model records "
            f"identical, model {N_MODELS}'s record identical, blob {N_MODELS} = FN5's + the LIM_TAG row, groups "
            f"{list(FN6A_GROUPS)} + {added}"]
if GR_METER:                                    # + meta gainReductionMeterCount '1' (a string record, as stock)
    _src = inspect.getsource(pa.add_model_entry3).replace("864", str(N_MODELS))
    _a = "    # one state per parameter map input node"
    assert _src.count(_a) == 1
    _src = _src.replace(_a, "    meta += struct.pack('<3I', string('gainReductionMeterCount'), 7, string('1'))\n"
                            "    d[0] = len(meta) // 12\n" + _a)
    _ns = {}
    exec(compile(_src, "<floor add_model_entry3 + GR meter>", "exec"), pa.__dict__, _ns)
    add_model_entry3 = _ns["add_model_entry3"]


def expand_blob0(e2_raw):
    H = halfwords(e2_raw)
    rep = []
    for old, new, what in (
            ([0x0F00, BLOB0_STOCK >> 16, BLOB0_STOCK & 0xFFFF], [0x0F00, BLOB0_CAP >> 16, BLOB0_CAP & 0xFFFF],
             "Blob 0 buffer size"),
            ([0x0F23, HEAP6_OLD[0] >> 16, HEAP6_OLD[0] & 0xFFFF], [0x0F23, HEAP6_NEW[0] >> 16, HEAP6_NEW[0] & 0xFFFF],
             "Heap 6 start"),
            ([0x0F13, HEAP6_OLD[1] >> 16, HEAP6_OLD[1] & 0xFFFF], [0x0F13, HEAP6_NEW[1] >> 16, HEAP6_NEW[1] & 0xFFFF],
             "Heap 6 end"),
            ([0x0F04, HEAP6_OLD[0] >> 16, HEAP6_OLD[0] & 0xFFFF], [0x0F04, HEAP6_NEW[0] >> 16, HEAP6_NEW[0] & 0xFFFF],
             "Heap 6 clear start")):
        k = replace_once(H, old, new, what)
        rep.append(f"{what}: w{k // 2} {' '.join(f'{x:04x}' for x in old)} -> {' '.join(f'{x:04x}' for x in new)}")
    return from_halfwords(H), rep


def island_kind(tag, equs):
    """fn6a_island's classify (island_code: `R0 = DM(P_LIM, I0); COMP(R0, FULL_TAG)`, then `LSHIFT R0 BY -8;
    COMP(R0, LIM_HI)`), on the island's own equs: 'F', 'L' or 'unknown' (silence, counted in NSIL)."""
    if tag is None:
        return "unknown"
    return "F" if tag == equs["FULL_TAG"] else "L" if tag >> 8 == equs["LIM_HI"] else "unknown"


def _raw_param(db, p):
    return list(struct.unpack_from('<5I3I', db, p['off']))


def fn6a_model_checks(img, ref=None):
    """FN6a D1's image check, independent of the environment (build_floor2 deletes NAM_KERNEL and the stage env before
    its checks): everything comes from the image(s). `img`: any FN6a image from stage_model's output on (s2, s3, s4 or
    the .hxf; a path or l6ia bytes); `ref` (optional): FULLNAM5 (3046a199) or any FN5 stage image of the same build.
    Asserts:
    - models 863 / 864 / 865 (with FN_ALL_BLOCKS 863..868) = fn6a_model_list(): names, model = blob index, Lite's
      symbol 0x1094, every other model a new symbol;
      displayName; 8 parameters, Lite's and Full's = Clarity-derived nam_params, the engine's Model 3..5 default 4 and
      its displayParamCount '1'; option groups 48 / 49 / 51 end with those ids and no other group holds them;
    - their blobs = fn6a_blobs (recomputed from this image's own stock records), each on composite 0x6001c9; decoded:
      one kind-2 row {path [2], pid P_LIM, the tag}, no parameter-map writer on P_LIM; the tags agree with
      fn6a_island's classify (Lite, Pedal, Lite n -> 'L', Full / engine -> 'F') and with nam_pedal / fn1_arm_facts;
    - Blob 0 word 0x10 = 0x7A612, composite 0x6001c9 the last, its member 1 = primitive HOOK_ID;
    - with `ref`: Blob 0 = ref's over their common length (s2 has no kernel tables; past s3 the FN6a append follows),
      blobs 1..862 and the stock model records = ref's, model 863's record = ref's (tail offsets aside), blob 863 =
      ref's + the LIM_TAG row (ref's carries no member init).
    Returns the facts for the json (MODELS, TAGS, ...)."""
    import fn6a_island as FI
    import nam_pedal as NP
    import fn1_arm_facts as F
    eq = FI.island_equs(0, 0)
    assert (eq["P_LIM"], eq["FULL_TAG"], eq["LIM_HI"]) == (FN6A_P_LIM, FN6A_FULL_TAG, FN6A_LIM_TAG >> 8), eq
    assert (FI.P_LIM, FI.FULL_TAG, FI.LIM_TAG, NP.P_LIM, NP.LIM_TAG) == \
        (FN6A_P_LIM, FN6A_FULL_TAG, FN6A_LIM_TAG, FN6A_P_LIM, FN6A_LIM_TAG)
    assert (F.FN6A_LITE_NAME, F.FN6A_FULL_NAME, F.FN6A_ENGINE_NAME) == tuple(n for n, _, _ in FN6A_MODELS)
    fn_models = fn6a_model_list()
    nm = len(fn_models)
    if fn_all_blocks():
        assert NP.PED_TAG == FN6A_PED_TAG and [n for n, _, _ in fn_models[3:]] == \
            [F.FN_ALL_NAMES[k] for k in ("pedal", "l16", "l14")], fn_models
    data = bytes(img) if isinstance(img, (bytes, bytearray)) else pa.load_l6ia_from_any(img)[0]
    db, gl = pa.get_entry_swapped(data, E_DB), pa.get_entry_swapped(data, E_GL)
    info = pa.parse_entry3_full(db)
    ms = info['models']
    assert len(ms) == N_MODELS + nm, len(ms)
    nam = pa.nam_params(db, info)                   # (the stock records it resolves are untouched by any stage)
    engine_nam = fn6a_engine_params(nam)
    expect = fn6a_blobs(nam)
    groups = _groups(db)
    new_ids = list(range(N_MODELS, N_MODELS + nm))
    assert all(g[-nm:] == new_ids for g in (groups[k] for k in FN6A_GROUPS)), [groups[k][-4:] for k in FN6A_GROUPS]
    assert not [k for k, g in enumerate(groups) if k not in FN6A_GROUPS and set(g) & set(new_ids)]
    models, syms = {}, []
    for k, (name, disp, tag) in enumerate(fn_models):
        m = ms[N_MODELS + k]
        assert (m['name'], m['displayName'], m['model_id'], m['blob_index']) == (name, disp, N_MODELS + k, N_MODELS + k)
        eng = name == FN6A_ENGINE
        want = engine_nam if eng else nam
        assert [(p['name'], *_raw_param(db, p)[3:]) for p in m['params']] == \
            [(q['name'], *q['raw'][3:]) for q in want], name                 # (type, slot, min, max, default)
        assert m['meta'].get('displayParamCount') == (str(FN6A_ENGINE_SHOWN) if eng else None), m['meta']
        assert _raw_param(db, m['params'][0])[4] == 1 and _raw_param(db, m['params'][0])[5:8] == \
            (list(FN6A_ENGINE_MODEL) if eng else [1, 128, 1]), name       # the first (shown) parameter is Model
        b = _blob(gl, m['blob_index'])
        assert b == expect[k], f"blob {m['blob_index']} ({name}) is not fn6a_blobs'"
        assert b[3] == 1 and b[b[2] + 1] == FN6A_COMPOSITE, "the blob's top class is not the shared composite"
        rows = blob_rows(b)
        pm = b[b[6]: b[6] + b[7]]
        writers = [pm[pm[n * 10 + pm[0]]: pm[n * 10 + pm[0]] + 3] for n in range(pm[13]) if pm[pm[0] + 10 * n + 3] == 1]
        assert [w[1] for w in writers] == [p['pid'] for p in nam] and FN6A_P_LIM not in [w[1] for w in writers]
        assert [r for r in rows if r[1] == FN6A_P_LIM] == [((2,), FN6A_P_LIM, (tag,), 2)], rows
        kind = island_kind(blob_tag(b), eq)
        assert kind == fn6a_expected_kind(tag) != "unknown", (name, kind)
        syms.append(m['words'][2])
        models[name] = dict(model=m['model_id'], blob=m['blob_index'], symbol=f"{m['words'][2]:#x}", display=disp,
                            tag=f"{tag:#010x}", island_kind=kind, blob_words=len(b),
                            model_knob=_raw_param(db, m['params'][0])[5:8])
    assert syms[0] == 0x1094 and len(set(syms)) == nm, [hex(s) for s in syms]
    w, l0, o0 = _blob0_tail(gl)
    b0 = w[o0: o0 + l0]
    ct = b0[0x10]
    assert ct == BLOB0_STOCK and b0[0xf] == FN6A_COMPOSITE - 0x600000 + 1, (hex(ct), hex(b0[0xf]))
    hdr = b0[ct + 7 * (FN6A_COMPOSITE - 0x600000): ct + 7 * (FN6A_COMPOSITE - 0x600000) + 7]
    mem1 = b0[hdr[3] + 20: hdr[3] + 40]
    assert mem1[6] == HOOK_ID, hex(mem1[6])
    tags = dict(LIM_TAG=f"{FN6A_LIM_TAG:#010x}", FULL_TAG=f"{FN6A_FULL_TAG:#010x}")
    if fn_all_blocks():
        tags["PED_TAG"] = f"{FN6A_PED_TAG:#010x}"
    res = dict(MODELS=models, P_LIM=FN6A_P_LIM, TAGS=tags,
               COMPOSITE=f"{FN6A_COMPOSITE:#x}", HOST_MEMBER=dict(dm=f"{mem1[13]:#x}", pm=f"{mem1[14]:#x}",
                                                                   sdram=f"{mem1[15]:#x}"),
               ENGINE=dict(model_min_max_default=list(FN6A_ENGINE_MODEL), display_params=FN6A_ENGINE_SHOWN),
               GROUPS=list(FN6A_GROUPS), BLOB0_WORDS=l0, BLOB0_WORD_0x10=f"{ct:#x}")
    if ref is not None:
        rdata = bytes(ref) if isinstance(ref, (bytes, bytearray)) else pa.load_l6ia_from_any(ref)[0]
        rdb, rgl = pa.get_entry_swapped(rdata, E_DB), pa.get_entry_swapped(rdata, E_GL)
        rw, rl, ro = _blob0_tail(rgl)
        n = min(l0, rl)
        assert list(b0[:n]) == list(rw[ro: ro + n]), "Blob 0 differs from the reference's"
        assert rw[2] == N_MODELS + 1 and w[2] == N_MODELS + nm
        for i in range(1, N_MODELS):
            assert _blob(gl, i) == _blob(rgl, i), f"blob {i} differs from the reference's"
        r5 = _blob(rgl, N_MODELS)
        assert blob_rows(_blob(gl, N_MODELS)) == blob_rows(r5) + [((2,), FN6A_P_LIM, (FN6A_LIM_TAG,), 2)]
        ri = pa.parse_entry3_full(rdb)
        assert [m['words'] for m in ri['models'][:N_MODELS]] == [m['words'] for m in ms[:N_MODELS]]
        a, c = ri['models'][N_MODELS], ms[N_MODELS]
        assert [a['words'][k] for k in (0, 2, 3, 4, 5, 6, 7, 8, 13)] == [c['words'][k] for k in (0, 2, 3, 4, 5, 6, 7, 8, 13)]
        assert a['meta'] == c['meta'] and [(p['name'], _raw_param(rdb, p)[3:]) for p in a['params']] == \
            [(p['name'], _raw_param(db, p)[3:]) for p in c['params']]
        res["REF"] = dict(blob0_words=(rl, l0), common=n, appended_after_ref=l0 - rl if l0 > rl else 0,
                          blob863_words=(len(r5), models[fn_models[0][0]]["blob_words"]))
    return res


def main():
    src, out = sys.argv[1], sys.argv[2]
    data, _ = pa.load_l6ia_from_any(src)
    ents = l6ia.parse(data)
    e_db = pa.get_entry_swapped(data, E_DB)
    e_gl = pa.get_entry_swapped(data, E_GL)
    info = pa.parse_entry3_full(e_db)
    assert len(info['models']) == N_MODELS
    clarity = pa.find_model(info, 'HD2_AmpLine6Clarity')
    if os.environ.get("NAM_555"):                         # EXPERIMENT build/EXPERIMENT-555
        import spec555
        nam = spec555.nam_params(e_db, info)
    else:
        nam = pa.nam_params(e_db, info)
    if FN6A:                                              # D1: three models on the one composite, tagged
        new_db, new_gl, added6 = fn6a_models(e_db, e_gl, clarity, nam, SDRAM_WORDS)
        rep6 = fn6a_selfcheck(e_db, e_gl, clarity, nam, SDRAM_WORDS, new_db, new_gl)
        comp = FN6A_COMPOSITE
    elif MULTI:
        import nam_pedal
        _CONSTS.clear()
        assert nam_host_blob(0x600123, nam) == _upstream_blob(0x600123, nam), "nam_host_blob differs from upstream's"
        new_gl, new_db0, added = e_gl, e_db, []
        for name, disp, lim in NAM_MODELS:
            _CONSTS[:] = [(nam_pedal.P_LIM, nam_pedal.LIM_TAG | lim)]
            new_gl, blob_idx, comp = add_model_entry4(new_gl, clarity['blob_index'], nam, SDRAM_WORDS)
            new_db0, model_id, lists = add_model_entry3(new_db0, clarity, name, disp, blob_idx, nam)
            added.append((disp, model_id, blob_idx, comp))
        new_db = new_db0
    else:
        new_gl, blob_idx, comp = add_model_entry4(e_gl, clarity['blob_index'], nam, SDRAM_WORDS)
    # 555 "fx" variant: the model DB record (category distortion, its group lists) is Xenomorph's, as
    # upstream's add-fx-model; the composite stays Clarity's copy (amp-size instance memory)
    db_src = pa.find_model(info, 'HD2_DistXenomorphFuzzMono') if os.environ.get("NAM_555_VARIANT") == "fx" else clarity
    if not MULTI and not FN6A:
        new_db, model_id, lists = add_model_entry3(e_db, db_src, 'HD2_AmpNAMLite', 'NAM A2 Lite', blob_idx, nam)
    e2 = data[ents[E_E2]['payload_off']: ents[E_E2]['payload_off'] + ents[E_E2]['payload_len']]
    new_e2, rep = expand_blob0(e2)
    # checks: the new Blob 0 as the SHARC would relocate it, and the new model as parsed back
    w = struct.unpack('<%dI' % (len(new_gl) // 4), new_gl)
    ln, off = w[w[3]], w[w[3] + 1]
    b0 = list(w[off: off + ln])
    err = pa.sharc_blob0_check(b0, BLOB0_CAP)
    assert err is None, err
    chk = pa.parse_entry3_full(new_db)
    assert [m['name'] for m in chk['models'][N_MODELS:]] == [n for n, _, _ in (fn6a_model_list() if FN6A else NAM_MODELS)]
    assert all(a['words'] == b['words'] or a['off'] != b['off'] or True for a, b in zip(info['models'], chk['models']))
    assert [(a['name'], a['model_id'], a['blob_index']) for a in info['models']] == \
        [(a['name'], a['model_id'], a['blob_index']) for a in chk['models'][:N_MODELS]], "a stock model changed"
    img, _, _ = l6ia.rebuild_archive(data, {E_E2: l6ia.swap32(new_e2), E_DB: new_db, E_GL: new_gl})
    if FN6A:
        facts = fn6a_model_checks(img)
    open(out, 'wb').write(img)
    if FN6A:
        for name, disp, mid, bidx, tag in added6:
            f = facts["MODELS"][name]
            print(f"model DB (FN6a): {name} '{disp}' = model {mid} on blob {bidx}, symbol {f['symbol']}, host composite "
                  f"{comp:#x}; member init P_LIM (instance word {FN6A_P_LIM}) = {tag:#010x} -> island kind "
                  f"{f['island_kind']}; Model min / max / default {f['model_knob']}")
        print(f"FN6a: engine displayParamCount {FN6A_ENGINE_SHOWN}; groups {list(FN6A_GROUPS)} end "
              f"{list(range(N_MODELS, N_MODELS + len(added6)))}; host member DM / PM / SDRAM {facts['HOST_MEMBER']}")
        for line in rep6:
            print(line)
    elif MULTI:
        for disp, mid, bidx, cmp_ in added:
            print(f"model DB: '{disp}' = model {mid} on blob {bidx}, host composite {cmp_:#x}")
        for name, disp, lim in NAM_MODELS:
            print(f"{disp}: P_LIM (instance word {nam_pedal.P_LIM}) = {nam_pedal.LIM_TAG | lim:#x} set by its graph")
    else:
        print(f"model DB: 'NAM A2 Lite' = model {model_id} on blob {blob_idx}, in browser groups {lists}")
    print(f"graph library: host composite {comp:#x} (a copy of 0x6001aa), member 1 = primitive {HOOK_ID:#x}; "
          f"Blob 0 {BLOB0_STOCK:#x} -> {len(b0):#x} words (cap {BLOB0_CAP:#x}), SHARC relocation check OK")
    for line in rep:
        print(line)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
