#!/usr/bin/env python3
"""Build stage E: the main program (Entry 0 only; its identical copy, Entry 1, stays stock).

- seg0 (local SRAM, 0x10000000 + 0x11870) grows into the cave from 0x10011870 (no code
  names it, no stack or heap there: floor-port-findings.md; the bootloader's view of a
  bigger seg0 needs the hardware test). The cave holds, in order: the guard HOOK
  (floor/arm_guards.py, fixed at 0x10011870), then the relocated tables. With NAM_TABLES_SDRAM=1 the tables
  go to SDRAM instead, into seg2's unused copy of Entry 2 (TABLES_HOME), and the cave keeps their bytes as zeros, so
  every later module keeps its address. With NAM_STORE_CMD=1 and without NAM Full (stage_store.py) that hole also holds
  the captures store (its modules from the hole's start) and the rooms of the editor info module, the IR filter and
  the settings module (from its end), so none of them goes after segment 1.
- The stock budget check 0x28135070 jumps to HOOK (8 bytes).
- As upstream's add_model_entry0, with the Floor's addresses (no Table 2 "+5" pointer on
  the Floor): Table 1 + the NAM row (a free preset id), Table 2 + the NAM row (short name,
  8 parameters), every browser list holding Clarity relocated with a NAM item, and a new
  folder "NAM" under Amp (category 12) with one item.

usage: stage_main.py <in.l6ia> <out.l6ia>
"""
import collections
import hashlib
import importlib
import json
import struct
import sys

import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from upstream import TOOLS  # noqa: E402
sys.path.insert(0, TOOLS)
import l6ia  # noqa: E402
import patch_amp as pa  # noqa: E402
import arm_guards  # noqa: E402
import ir_title  # noqa: E402
import screen_mirror  # noqa: E402
import dsp_meter  # noqa: E402
import focus_emmc  # noqa: E402
import block_look  # noqa: E402
import clk_stop  # noqa: E402
import tuner_trails  # noqa: E402
import unbound_info  # noqa: E402
import ir_filter  # noqa: E402
import version_knob_settings  # noqa: E402,F401  (the version knob's lock: settings.loaded_features finds it)
import settings  # noqa: E402
import nam_pedal  # noqa: E402
import nam_cost  # noqa: E402
import bridge_port  # noqa: E402
import metro_settings  # noqa: E402
METRO = metro_settings.ENABLED               # METRONOME=1: the metronome (stage_metro.py) and its settings
import browse_settings  # noqa: E402,F401  (its page, in a build with browsing; found by the import)
E_MAIN, E_COPY, E_DB = 0, 1, 4
E_PICTURES, E_PIXELS = 8, 9                          # the picture index and pixel store
TAB1_BASE_PTRS = (0x28134D70, 0x28134DBC, 0x28134DD4, 0x28134EC8, 0x28134F80)
TAB1_END_PTR = 0x28134DB8
TAB1_CNT_INSN = 0x28134DC0
TAB1_CNT_M1_INSNS = (0x28134DA8, 0x28134E32, 0x28134EDA)
TAB2_BASE_PTR, TAB2_CNT_INSN = 0x280E027C, 0x280E01DC
BLIST_PTR_TAB, BLIST_CNT_TAB = 0x28134220, 0x28134350
SUBCAT_CNT, SUBCAT_NAMES = 0x28134480, 0x281344CC
CAVE, CAVE_END = 0x10011870, 0x10020000
# Segment 1's tail (local SRAM bank 2, focus_emmc.VA .. focus_emmc.END) is shared with Look A (stage_look.py), which puts
# its parts at LOOK_A .. RESERVE after the build and refuses a build whose segment 1 runs into them. A module that would
# end past LOOK_A goes to RESERVE instead (the 4 KB Look A leaves free, up to focus_emmc.END), and the bytes between stay
# zero: Look A writes its parts there (tests/test_floor_settings.py checks these against Look A's own)
LOOK_A, RESERVE = 0x1008CD00, 0x10091000
SEG0 = (0x10000000, 0x11870)
# NAM_TABLES_SDRAM=1: seg2 (SDRAM, loaded with the program) starts with a byte-identical copy of stock Entry 2 that no
# code reads (FINDINGS.md, "Where the relocated tables go"). The tables go there, clear of its first 4 KB.
TABLES_SDRAM = os.environ.get("NAM_TABLES_SDRAM") == "1"
TABLES_HOME, E2_COPY, E2_COPY_MD5 = 0x28001000, (0x28000000, 0x2807BDC0), "3d5ce0e0d159af36378595518a7f793d"
# 2026-11-06: 2700 (~30%) was too low: the Floor meter reads ~37% a NAM call (55K of ~150K cycles),
# plus ~1% graph overhead (Stomp). Upstream calibrated ~100 units a 1% real, the 9,000 cap at ~95.7%
# real, and saw an overloaded DSP hang the UI/USB while audio plays on (the freezes seen on the test unit).
# 3800 refuses 2 NAMs on one path (7,600 + the ~1,500 an empty preset counts > 9,000), as the unit
# needs, and admits ~3,700 units of effects beside one. Floor calibration still to measure.
DSP_COST = int(os.environ.get("NAM_DSP_COST", nam_cost.default("NAM_DSP_COST", os.environ)))   # 11-07: measured ~35% a call on the unit (meter 52.8K of ~150K cycles)
NAME, DISPLAY, SHORT, FOLDER = 'HD2_AmpNAMLite', 'NAM A2 Lite', 'NAM A2 Lite', (12, 'NAM')
# NAM_FULL=1: NAM Full's part of this stage (NAM_DISPLAY, the record-reset guard and the budget pre-hook in the cave, the
# FN6a layout NAM_FN6A, and the ARM modules after the lock) is stage_full.py, loaded only then
FULL = os.environ.get("NAM_FULL") == "1"
sf = importlib.import_module("stage_full") if FULL else None
assert FULL or not [k for k in ("NAM_FULL_COST", "NAM_FN6A", "NAM_FN6B") if os.environ.get(k) == "1"], \
    "NAM_FULL_COST=1, NAM_FN6A=1 and NAM_FN6B=1 need NAM_FULL=1"
# NAM Full's models (Lite, Full, the engine; with every NAM block, stage_full.fn_all_blocks, also NAM Pedal and NAM Lite
# 16 / 14: six): the extras and the title differ
FN6A = bool(sf and sf.FN6A)
# NAM_STORE_LITE=1 (both profiles: fn_profile.LITE; not with NAM_FN_FULL_ONLY): the store also holds Lite / Pedal captures, so
# the title module (nam_title_lite) names every block it serves and ir_title's caves take no preset id of their own, and the
# IR / NAM slot filter is the lite variant (stage_full.lite_filter_build: stage_full.filter_ktab()'s blocks, each
# stepping its own kind)
# (without NAM Full: the store's builds, stage_store, always the lite store: its title module in the tables' hole, the
# lite filter for the build's own NAM blocks)
LITE = os.environ.get("NAM_STORE_LITE") == "1"
assert not LITE or FN6A or (not FULL and os.environ.get("NAM_STORE_CMD") == "1"), \
    "NAM_STORE_LITE=1 needs NAM Full's models (NAM_FULL=1 and NAM_FN6A=1; six with every NAM block) or, without NAM Full, " \
    "the store (NAM_STORE_CMD=1)"
assert not (FULL and not FN6A and ir_filter.ENABLED), \
    "NAM_IR_FILTER=1 with NAM_FULL=1 needs NAM_FN6A=1: without it the main NAM row is the Full block, which is never filtered"
# NAM_PEDAL=1 (nam_pedal.py): a second model, 'NAM Pedal', beside the NAM block (stage_model adds both). Its
# cost measured on the unit (2026-11-18, meter build, cycles a call): 9,888 median / 12,448 worst against a NAM block's 47,272 /
# 56,656 at cost 3250, so 680-710 by ratio; 750 leaves a margin.
PEDAL = nam_pedal.PEDAL
PEDAL_NAME, PEDAL_DISPLAY, PEDAL_COST, PEDAL_PID = 'HD2_AmpNAMPedal', 'NAM Pedal', int(os.environ.get("NAM_PEDAL_COST", nam_cost.DEFAULTS["NAM_PEDAL_COST"])), 768
# NAM_LAYERS=1 (nam_floor5.LAYER_PATCHES, stage_model adds them): the NAM Lite n blocks, with helix-lt-nam's symbols and
# preset ids (lt_port.py --layers; the editor's catalog, nam_catalog.NAM_LAYER_MODELS, already has them).
# The NAM Lite n blocks' costs are measured on the unit (2026-11-29, meter v4 image 88762000, nam_floor5m with
# NAM_LAYERS, one NAM block on the owner's Floor, one capture's Original / Light / Lighter versions on one preset):
# cycles a call, median of 5 s each: NAM A2 Lite + full capture 47,430 (31.6% of the 150,000-cycle block, twice, as
# PROFILE2_PAIR's 47,168 on 2026-11-11), NAM Lite 16 + 16 layers 40,665 (0.857), NAM Lite 14 + 14 layers 37,340
# (0.787). Each cost is 3250 x its ratio, rounded up to 25: 2786 -> 2800, 2559 -> 2575. (The simulator said 0.83 / 0.77:
# the per-call work outside the layers, waits included, does not shrink with them.) NAM_LITE16_COST / NAM_LITE14_COST
# override them. (A full capture costs 0.6% more with the layer checks: within NAM A2 Lite's margin.)
# Every default cost here comes from nam_cost.DEFAULTS, the same numbers the build guard checks.
LAYERS = os.environ.get("NAM_LAYERS") == "1"
LITE_MODELS = (('HD2_AmpNAMLite16', 'NAM Lite 16', 516, int(os.environ.get("NAM_LITE16_COST", nam_cost.DEFAULTS["NAM_LITE16_COST"]))),
               ('HD2_AmpNAMLite14', 'NAM Lite 14', 572, int(os.environ.get("NAM_LITE14_COST", nam_cost.DEFAULTS["NAM_LITE14_COST"]))))
# the models beside NAM A2 Lite, in stage_model's order: (internal name, display name, preset id, DSP cost[, only in the NAM
# folder, Table 2 display count]). Their preset ids are fixed (the editor's catalog and saved presets name them) and must
# be Thumb-2 immediates.
EXTRAS = ([(PEDAL_NAME, PEDAL_DISPLAY, PEDAL_PID, PEDAL_COST)] if PEDAL else []) + (list(LITE_MODELS) if LAYERS else [])
E555 = bool(os.environ.get("NAM_555"))     # EXPERIMENT build/EXPERIMENT-555: preset id 555, a Distortion-type item
XENO, XENO_PID = 'HD2_DistXenomorphFuzzMono', 555
# 555 variants (stock never pairs browser btype 1 with Table 2 class 2/3; hybrid did, and the unit dropped it):
#   hybrid: Xenomorph's item (btype 1) + Clarity's Table 2 row (category 16, class 2)   [failed 11-07]
#   amp:    Clarity's items (btype 17/18/33) + Clarity's row: the 380 build on preset id 555
#   fx:     Xenomorph's item + Xenomorph's row (category 4, class 0) + its model DB record (stage_model)
V555 = os.environ.get("NAM_555_VARIANT", "hybrid")
assert V555 in ("hybrid", "amp", "fx"), V555
if sf:
    DISPLAY, EXTRAS = sf.configure(PEDAL, LAYERS, E555, DSP_COST, DISPLAY, NAME, EXTRAS)
    SHORT = DISPLAY
    sf.check_mix(TABLES_SDRAM)
    # NAM Full with every NAM block is the lite store's build: the plain IR / NAM slot filter and ir_title know the NAM
    # A2 Lite only beside NAM Full, and the Lite kernels of the other blocks read the pool the lite store's feed fills
    assert not (FN6A and sf.fn_all_blocks() and not LITE), \
        ("NAM Full with every NAM block (fn1_arm_facts.FN_ALL_BLOCKS) needs NAM_STORE_LITE=1 (the lite profile): "
         "without the lite store the build is the three-model one")
# NAM_STORE_CMD=1 without NAM_FULL: the captures store in the tables' hole, with the rooms of the info module, the IR
# filter and the settings module there (stage_store.py, loaded only then; NAM Full's store is stage_full's, after the lock)
ss = importlib.import_module("stage_store") if not FULL and os.environ.get("NAM_STORE_CMD") == "1" else None
if ss:
    ss.switches(TABLES_SDRAM)
    assert unbound_info.ENABLED and not E555, "the store needs the editor info module (its ui_more registers 0x13)"


def pool_check(env=None):
    """Without NAM Full, NAM_LITE_POOL only with the store (build_e0 checks it; a stage that only imports this module
    in another stage's environment is not a build): the Lite kernels would read a pool no feed fills."""
    env = os.environ if env is None else env
    assert FULL or ss or env.get("NAM_LITE_POOL") != "1", \
        "NAM_LITE_POOL=1 needs the captures store (NAM_STORE_CMD=1 with NAM_STORE_LITE=1): the Lite kernels would read a pool no feed fills"


def segments(e0):
    magic, size, icrc, ver, nsegs = struct.unpack_from('<5I', e0, 0)
    assert magic == 0x230B0C5E and size == len(e0), (hex(magic), size, len(e0))
    segs, off = [], 0x34
    for _ in range(nsegs):
        slen, dst, nxt = struct.unpack_from('<3I', e0, off)
        assert nxt == off + 12 + slen
        segs.append([off, off + 12, slen, dst, nxt])
        off = nxt
    return segs


class Image:
    def __init__(self, e0):
        self.b = bytearray(e0)
        self.segs = segments(self.b)

    def fo(self, va, n=4):
        for _, p, l, d, _ in self.segs:
            if d <= va and va + n <= d + l:
                return p + va - d
        raise SystemExit(f"{va:#x} not mapped")

    def rd(self, va, n):
        return bytes(self.b[self.fo(va, n): self.fo(va, n) + n])

    def wr(self, va, data):
        f = self.fo(va, len(data))
        self.b[f: f + len(data)] = data

    def u32(self, va):
        return struct.unpack('<I', self.rd(va, 4))[0]


def tables(im, src_ni, new_ni, n_params, xeno_ni=None, extras=()):
    """The new Table 1, Table 2 and browser lists (upstream add_model_entry0's steps 1-3). extras: (name index, display
    name, preset id, DSP cost[, folder only, Table 2 display count]) of each model beside NAM A2 Lite (EXTRAS'), after it
    in each table and list; a folder-only model's item is in the NAM folder only, after every other item there (NAM
    Full's engine: stage_full.hide_engine)."""
    log = []
    tab1 = im.u32(TAB1_BASE_PTRS[0])
    assert all(im.u32(p) == tab1 for p in TAB1_BASE_PTRS)
    rd_cnt, n1 = pa._decode_thumb_movw(im.rd(TAB1_CNT_INSN, 4))
    assert n1 == 823 and im.u32(TAB1_END_PTR) == tab1 + 12 * n1
    for a in TAB1_CNT_M1_INSNS:
        assert pa._decode_thumb_movw(im.rd(a, 4))[1] == n1 - 1
    t1 = bytearray(im.rd(tab1, 12 * n1))
    rows = [struct.unpack_from('<IHHI', t1, 12 * i) for i in range(n1)]
    assert new_ni not in [r[0] for r in rows]
    src = next(r for r in rows if r[0] == src_ni)
    free = sorted(set(range(1, 833)) - {r[1] for r in rows})
    pid = free[0]
    if E555:                                  # Xenomorph Fuzz Mono's row leaves Table 1 (its code stays)
        assert xeno_ni is not None and (xeno_ni, XENO_PID) in [(r[0], r[1]) for r in rows], "no Xenomorph row on 555"
        t1 = bytearray(b"".join(t1[12 * i: 12 * i + 12] for i, r in enumerate(rows) if r[1] != XENO_PID))
        pid = XENO_PID
        n1 -= 1
    t1 += struct.pack('<IHHI', new_ni, pid, 0, DSP_COST)
    pids = [pid]
    for xni, xdisp, xpid, xcost, *_ in extras:    # NAM Pedal 768, NAM Lite 16 516: fixed preset ids (Thumb-2 immediates)
        assert not E555
        # the editor's catalog and saved presets assume these ids: no fallback to another id (NAM Full's 383 / 517 are
        # not Thumb-2 immediates; nothing in its code names them as one: the route / lock load them as literals)
        assert xpid in free and xpid != pid and (FN6A or pa._thumb_modimm(xpid) is not None), f"preset id {xpid} is not free on this firmware (free: {free[:12]}...)"
        t1 += struct.pack('<IHHI', xni, xpid, 0, xcost)
        pids.append(xpid)
        n1 += 1
        log.append(f"Table 1: {xdisp} preset id {xpid}, DSP cost {xcost}")
    log.append(f"Table 1: {n1} -> {n1 + 1} rows; NAM preset id {pid} (free: {free[:8]}...), DSP cost {DSP_COST} "
               f"(Clarity {src[3]})")
    tab2 = im.u32(TAB2_BASE_PTR)
    rd2, n2 = pa._decode_thumb_movw(im.rd(TAB2_CNT_INSN, 4))
    assert n2 == 823
    t2 = bytearray(im.rd(tab2, 44 * n2))
    row_ni = xeno_ni if E555 and V555 == "fx" else src_ni
    row = bytearray(next(t2[44 * i: 44 * i + 44] for i in range(n2) if struct.unpack_from('<I', t2, 44 * i)[0] == row_ni))
    struct.pack_into('<I', row, 0, new_ni)
    row[4:20] = SHORT.encode('latin1')[:16].ljust(16, b'\0')
    counts = struct.unpack_from('<3I', row, 24)
    assert len(set(counts)) == 1
    struct.pack_into('<3I', row, 24, n_params, n_params, n_params)
    t2 += row
    n2x = 1
    for xni, xdisp, _, _, *xo in extras:
        prow = bytearray(row)
        struct.pack_into('<I', prow, 0, xni)
        prow[4:20] = xdisp.encode('latin1')[:16].ljust(16, b'\0')
        if len(xo) > 1 and xo[1] is not None:              # knobs shown (Table 2 +24), e.g. 1: Model
            struct.pack_into('<I', prow, 24, xo[1])
        t2 += prow
        n2x += 1
    log.append(f"Table 2: {n2} -> {n2 + n2x} rows (row from model {row_ni}: category {row[21]}, class {row[22]})")
    dname = DISPLAY.encode('latin1')[:25].ljust(26, b'\0')
    lists, folder_item = [], None
    for idx in range(pa.E0_BLIST_SLOTS):
        lp, lc = im.u32(BLIST_PTR_TAB + 4 * idx), im.u32(BLIST_CNT_TAB + 4 * idx)
        if not lp or not lc:
            continue
        raw = bytearray(im.rd(lp, 48 * lc))
        item = None
        for k in range(lc):
            bt, mi, ci, u12 = struct.unpack_from('<IIiH', raw, 48 * k)
            if E555 and mi == xeno_ni:
                item = bytearray(raw[48 * k: 48 * k + 48])
                struct.pack_into('<IIiH', item, 0, bt, new_ni, ci, pid if ci == -1 else u12)
                item[14:40] = dname
                struct.pack_into('<2I', item, 40, 1, 0)
                if folder_item is None and ci == -1 and V555 != "amp":
                    folder_item = bytes(item)
                lists.append((idx, lc - 1, bytes(raw[:48 * k] + raw[48 * k + 48:])))
                log.append(f"browser list ({idx // 4},{idx % 4}): Xenomorph item removed, {lc} -> {lc - 1} items" +
                           ("" if V555 == "amp" else f"; btype {bt} kept for the NAM item"))
                item = None
                break
            if (not E555 or V555 == "amp") and mi == src_ni:
                item = bytearray(raw[48 * k: 48 * k + 48])
                struct.pack_into('<IIiH', item, 0, bt, new_ni, ci, pid if ci == -1 else u12)
                item[14:40] = dname
                struct.pack_into('<2I', item, 40, 1, 0)
                last = b''                            # (a folder-only model's item: after every other item)
                for j, (xni, xdisp, _, _, *xo) in enumerate(extras):    # each extra model's item beside it (its own
                    if xo and xo[0] and idx // 4 != FOLDER[0]:     # model and preset id); folder only: the NAM folder
                        continue
                    pitem = bytearray(item[:48])
                    struct.pack_into('<IIiH', pitem, 0, bt, xni, ci, pids[1 + j] if ci == -1 else u12)
                    pitem[14:40] = xdisp.encode('latin1')[:25].ljust(26, b'\0')
                    if xo and xo[0]:
                        last += pitem
                    else:
                        item += pitem
                item += last
                break
        if item is None:
            continue
        nit = len(item) // 48
        if idx // 4 == FOLDER[0]:
            if folder_item is None and ci == -1:
                folder_item = bytes(item)
        else:
            lists.append((idx, lc + nit, bytes(raw + item)))
            log.append(f"browser list ({idx // 4},{idx % 4}): {lc} -> {lc + nit} items")
    cat, fname = FOLDER
    nsub = im.u32(SUBCAT_CNT + 4 * cat)
    fb = fname.encode('latin1')[:25].ljust(26, b'\0')
    assert nsub < 4 and not im.u32(BLIST_PTR_TAB + 4 * (4 * cat + nsub))
    assert not any(im.rd(SUBCAT_NAMES + 104 * cat + 26 * nsub, 26))
    assert folder_item is not None
    lists.append((4 * cat + nsub, len(folder_item) // 48, folder_item))
    log.append(f"new folder '{fname}' = subcategory {nsub} of category {cat}, {len(folder_item) // 48} item(s)")
    return pids, (rd_cnt, n1 + 1, bytes(t1)), (rd2, n2 + n2x, bytes(t2)), lists, (cat, nsub, fb), log


def rename(im, names):
    """Real-gear names (names/names_map.csv via NAM_NAMES) in place in the stock Table 2 rows (16-byte short
    name) and browser items (26-byte name): {name index: name}. Text only; ids, presets and code unchanged."""
    tab2 = im.u32(TAB2_BASE_PTR)
    n2 = pa._decode_thumb_movw(im.rd(TAB2_CNT_INSN, 4))[1]
    t2 = it = 0
    for i in range(n2):
        ni = im.u32(tab2 + 44 * i)
        if ni in names:
            im.wr(tab2 + 44 * i + 4, names[ni].encode('ascii')[:16].ljust(16, b'\0'))
            t2 += 1
    for idx in range(pa.E0_BLIST_SLOTS):
        lp, lc = im.u32(BLIST_PTR_TAB + 4 * idx), im.u32(BLIST_CNT_TAB + 4 * idx)
        for k in range(lc if lp else 0):
            ni = im.u32(lp + 48 * k + 4)
            if ni in names:
                im.wr(lp + 48 * k + 14, names[ni].encode('ascii')[:25].ljust(26, b'\0'))
                it += 1
    return f"real names: {t2} Table 2 rows, {it} browser items renamed ({len(names)} models)"


def cost_labels(im, t1, t2, lists):
    """EXPERIMENT (NAM_COST_LABELS=1, 2026-11-11): names end with the model's DSP cost as a share of one
    DSP's 9,000-unit budget (Table 1), e.g. "Some Drive (10%)". On the unit the browser item name (26
    bytes) is what a block in the path shows, the Table 2 short name (16 bytes) what the add-block
    catalog shows, so both get it, each name cut to fit its field."""
    cost = {struct.unpack_from('<I', t1, i)[0]: struct.unpack_from('<I', t1, i + 8)[0] for i in range(0, len(t1), 12)}
    for i in range(0, len(t2), 44):                    # the fixed path blocks (inputs, mixer, output) keep their names
        if t2[i + 22] in (9, 10) and bytes(t2[i + 4: i + 20]).split(b'\x00')[0] in (b"A", b"B", b"Mixer", b"OUTPUT"):
            cost.pop(struct.unpack_from('<I', t2, i)[0], None)

    def fit(name, room):
        """name in room chars; a short last word (a variant: Brt, Nrm, Jump, Lead, Ch1) is kept, the rest cut."""
        if len(name) <= room:
            return name
        w = name.split()
        if len(w) >= 2 and len(w[-1]) <= 4:
            return " ".join(w[:-1])[:room - len(w[-1]) - 1].rstrip() + " " + w[-1]
        return name[:room].rstrip()

    def put(raw, at, size, ni):
        c = cost.get(ni)
        if not c:
            return 0
        name = bytes(raw[at: at + size]).split(b'\x00')[0].decode('latin1')
        suf = f" ({max(1, round(c / 90))}%)"
        room = size - 1 if size > 16 else size          # (a browser name keeps its NUL; Table 2's 16 may fill)
        raw[at: at + size] = (fit(name, room - len(suf)) + suf).encode('latin1').ljust(size, b'\x00')
        return 1

    def label(raw, k):
        return put(raw, 48 * k + 14, 26, struct.unpack_from('<I', raw, 48 * k + 4)[0])
    n2 = sum(put(t2, i + 4, 16, struct.unpack_from('<I', t2, i)[0]) for i in range(0, len(t2), 44))
    n, done = 0, set()
    for j, (idx, cnt, raw) in enumerate(lists):
        done.add(idx)
        raw = bytearray(raw)
        n += sum(label(raw, k) for k in range(cnt))
        lists[j] = (idx, cnt, bytes(raw))
    for idx in range(pa.E0_BLIST_SLOTS):
        lp, lc = im.u32(BLIST_PTR_TAB + 4 * idx), im.u32(BLIST_CNT_TAB + 4 * idx)
        if idx in done or not lp or not lc:
            continue
        raw = bytearray(im.rd(lp, 48 * lc))
        n += sum(label(raw, k) for k in range(lc))
        im.wr(lp, bytes(raw))
    return f"cost labels: {n} browser items, {n2} Table 2 rows"


def sdram_tables(im, cave, a1, a2, la):
    """Move the tables just laid out in the cave (from a1 to the cave's end) to TABLES_HOME, in the same layout, and
    leave zeros in their place. Returns the new a1, a2, la and the hole (start, end, MD5 of the Entry 2 copy as built,
    the tables' bytes: the hole's size, but with NAM Full and every NAM block, whose hole is cut at stage_full.HOLE_END)."""
    copy = im.rd(E2_COPY[0], E2_COPY[1] - E2_COPY[0])
    assert hashlib.md5(copy).hexdigest() == E2_COPY_MD5, "seg2 does not start with 3.80.0's unused copy of Entry 2"
    lo, hi = a1, CAVE + len(cave)
    blob = bytes(cave[lo - CAVE:hi - CAVE])
    assert TABLES_HOME + len(blob) <= E2_COPY[1]
    im.wr(TABLES_HOME, blob)
    cave[lo - CAVE:hi - CAVE] = bytes(hi - lo)
    if sf and FN6A:                                    # NAM Full: the hole's end is stage_full's (every NAM block: the
        hi = sf.hole_end(hi)                           # three-model end, so the title and the meter stay where they were)
        del cave[hi - CAVE:]
    at = TABLES_HOME - E2_COPY[0]
    built = hashlib.md5(copy[:at] + blob + copy[at + len(blob):]).hexdigest()
    return (TABLES_HOME, TABLES_HOME + a2 - lo, [(i, c, TABLES_HOME + va - lo) for i, c, va in la],
            (lo, hi, built, len(blob)))


def filter_pids(pids, extras):
    """NAM_IR_FILTER's ids: (the NAM capture blocks' preset ids, the NAM Pedal block's id or 0). pids: tables()' (the NAM
    model's, then each extra's); extras: build_e0's. NAM Full (NAM_FN6A): the NAM A2 Lite only. Full and the engine are
    never filtered by the slot classes: Full picks its model from the store, not from knob 1's slots of one kind, and
    the engine has no slots. (With the store title, the FN6c step lets the Full's knob step through the store's filled
    numbers instead: ir_filter's if_full / if_sb, stage_full.filter_full_words.) NAM Full with every NAM block
    (fn1_arm_facts.fn_all_blocks()) is the lite store's build only, whose filter is the lite variant: its blocks are
    stage_full.filter_ktab()'s, not this list."""
    if FN6A:
        return [pids[0]], 0
    return ([pids[0]] + [pids[1 + j] for j, x in enumerate(extras) if x[1] != PEDAL_DISPLAY],
            next((pids[1 + j] for j, x in enumerate(extras) if x[1] == PEDAL_DISPLAY), 0))


# build_e0's places, read by name (verify, live_addresses, main, scripts/firmware_map.py): Table 1 / Table 2 / the lists,
# the IR title (its caves and code), the screen mirror, the DSP meter, the Focus View reader, the clock-stop wrappers, the
# info module, the IR filter (each (address, code, ...) or None), the tables' hole (NAM_TABLES_SDRAM), NAM Full's cave
# items (stage_full.cave_items: the guard, PRE, the hole's allocator), the settings module (settings.py) and, without
# NAM Full, the store's hole allocator and placement (stage_store: sh, st; None otherwise) and the block-look module
# (block_look.py: (address, code) or None)
Addrs = collections.namedtuple("Addrs", "a1 a2 la ca cb tcode mirror meter fe ck ui filt hole fx sett sh st blk metro tt",
                               defaults=(None, None, None, None))


def build_e0(e0, src_ni, new_ni, n_params, xeno_ni=None, names=None, extras=()):
    pool_check()
    im = Image(e0)
    name_log = rename(im, names) if names else None
    assert (im.segs[0][3], im.segs[0][2]) == SEG0, "seg0 is not the stock one"
    pids, (rd1, c1, t1), (rd2, c2, t2), lists, (cat, nsub, fb), log = tables(im, src_ni, new_ni, n_params, xeno_ni, extras)
    pid = pids[0]
    if name_log:
        log.append(name_log)
    if os.environ.get("NAM_COST_LABELS") == "1":
        t2 = bytearray(t2)
        log.append(cost_labels(im, t1, t2, lists))
        t2 = bytes(t2)
    hook = arm_guards.build().assemble()
    assert arm_guards.CAVE == CAVE
    cave = bytearray(hook)
    cave += bytes((-len(cave)) & 3)

    def put(data):
        nonlocal cave
        va = CAVE + len(cave)
        cave += data
        cave += bytes((-len(cave)) & 3)
        return va

    a1, a2 = put(t1), put(t2)
    la = [(idx, cnt, put(raw)) for idx, cnt, raw in lists]
    hole = None
    if TABLES_SDRAM:                                   # NAM_TABLES_SDRAM=1: the tables in SDRAM, a hole of zeros here
        a1, a2, la, hole = sdram_tables(im, cave, a1, a2, la)
    ublocks = [(pids[0], DSP_COST)] + [(pids[1 + j], x[3]) for j, x in enumerate(extras)]   # the info module's blocks
    sh = st = None
    if ss:                                             # the store (no NAM Full): its hole's rooms, its modules from the start
        sh = ss.new_hole(hole[1], ublocks)
        st = ss.place(sh, *unbound_info.unpack_table(unbound_info.table(ublocks)))
        ss.write(cave, st)
    metro = None
    if METRO and not FN6A:                             # the metronome without NAM Full: its room in the tables' hole (the
        import stage_metro                             # store's next free word, else the hole's start), which
        size = stage_metro.room_size()                 # stage_metro fills after Look A (NAM Full: stage_full's tail)
        at = sh.take("metro", size) if sh else hole[0]
        assert hole and hole[0] <= at and at + size <= hole[1], f"the metronome's room {at:#x} ({size} B) is not in the hole"
        metro = dict(at=at, size=size)
        if st:                                         # the store's boot hook's target and its two calls, which the
            e = st["entries"]                          # metronome's boot stub makes before mc_init
            metro.update(nc_init=e["nc_init"], afb_init=e["host_init"], afb_boot=e["host_boot"])
    title_base = CAVE + len(cave)
    # 555 amp: Model is knob 6, a float (ir_title knob_pids); hybrid/fx: the item is an effect, not CAT_AMP: no title
    tpids = pids[:1] if FN6A else pids                 # (NAM Full: the NAM A2 Lite's id only)
    tcode, ca, cb = (ir_title.build(title_base, [], [pid], 6) if E555 and V555 == "amp" else
                     ir_title.build(title_base, [] if E555 or LITE else tpids))
    if st:                                             # the store's title module takes the caves' two exit words
        tcode = ss.title_words(title_base, tcode, st)
    put(tcode)
    mirror = None
    if screen_mirror.ENABLED:                          # NAM_SCREEN_MIRROR=1: editor command 0x52 (screen_mirror.py)
        mcode, msyms = screen_mirror.load()
        # NAM_PEDAL: the cave is full (the pedal's rows need ~210 bytes): the mirror module (position-independent;
        # only the trampoline at REGALL names it) goes after segment 1's bytes instead, behind the Focus View reader
        # and the clock-stop wrappers
        mirror = (None if extras else put(mcode), mcode, msyms)
    if sf:                                             # NAM Full: the meter at Look A's prebuilt place (none without it)
        put(sf.meter_pad(CAVE + len(cave), dsp_meter.ENABLED))
    elif ss:                                           # the store's builds: the same pin (stage_store.meter_pin)
        put(ss.meter_pin(CAVE + len(cave), dsp_meter.ENABLED, bool(extras)))
    meter = None
    if dsp_meter.ENABLED:                              # NAM_DSP_METER=1: block costs on the home view (dsp_meter.py)
        dcode, dsyms = dsp_meter.load()
        meter = (put(dcode), dcode, dsyms)
    ck = None
    if clk_stop.ENABLED:                               # NAM_CLK_STOP=1: Transparent also on the MIDI clock stop (clk_stop.py)
        # no room left in the seg0 cave beside the mirror and the meter: the wrappers go after segment 1's bytes
        # (local SRAM bank 2, where the Focus View reader also lives), behind the reader when there is one
        cbase = focus_emmc.VA + (((len(focus_emmc.load()) + 3) & ~3) if focus_emmc.ENABLED else 0)
        ccode, cwrap = clk_stop.build(cbase)
        assert cbase + len(ccode) <= focus_emmc.END, "clock-stop wrappers do not fit after segment 1"
        ck = (cbase, ccode, cwrap)
    # NAM_PEDAL: the cave is full (the pedal's table rows need ~210 bytes), so the screen mirror module (position-independent;
    # only the trampoline at REGALL names it) goes after segment 1's bytes: behind the Focus View reader and the clock-stop
    # wrappers, ahead of the info module
    tail_end = (ck[0] + ((len(ck[1]) + 3) & ~3) if ck else
                focus_emmc.VA + (((len(focus_emmc.load()) + 3) & ~3) if focus_emmc.ENABLED else 0))
    if mirror and mirror[0] is None:
        assert tail_end + len(mirror[1]) <= focus_emmc.END, "the mirror module does not fit after segment 1"
        mirror = (tail_end, mirror[1], mirror[2])
        tail_end += (len(mirror[1]) + 3) & ~3
    ui = None
    if unbound_info.ENABLED:                           # NAM_UNBOUND_INFO=1: editor command 0x4f, which firmware this is
        # after segment 1 too (the seg0 cave is full with the mirror and the meter), behind the reader and the wrappers;
        # NAM Full: in its room in the tables' hole (stage_full.put_info), never after segment 1 (Look A's header)
        # the store's builds (no NAM Full): its FN6c variant in its room in the tables' hole (stage_store.info_module)
        ubase = sf.info_place(hole) if FN6A else sh.at("info") if sh else tail_end
        mregall = (mirror[0] + mirror[2]["fm_regall"]) if mirror else None
        ucode = unbound_info.build(ubase, ublocks, mregall)
        if FN6A:
            uput = sf.put_info(cave, hole, ucode)      # (the write is outside the assert: it runs under python -O)
            assert uput == ubase
        elif sh:
            ucode = ss.info_module(ubase, ss.info_room(ublocks), mregall and mregall | 1, st)
            ss.into(cave, ubase, ucode)
        else:                                          # behind the others, or (no room below Look A's place) in the
            if ubase + len(ucode) > LOOK_A:            # reserve above it, as the settings module
                ubase = max(ubase, RESERVE)
                ucode = unbound_info.build(ubase, ublocks, mregall)
            assert ubase + len(ucode) <= focus_emmc.END, "the unbound info module does not fit after segment 1"
        ui = (ubase, ucode, ublocks)
    # the next free word after segment 1's appended code (NAM Full: the info module is in the tables' hole, not there)
    tail_next = ui[0] + ((len(ui[1]) + 3) & ~3) if ui and ui[0] >= focus_emmc.VA else tail_end
    filt = None
    if ir_filter.ENABLED:                              # NAM_IR_FILTER=1: knob 1 keeps to slots of the block's kind (ir_filter.py)
        assert not E555, "NAM_IR_FILTER is for the NAM blocks whose Model is knob 1 (not the 555 experiment)"
        nam_pids, pedal_pid = filter_pids(pids, extras)
        if ss:                                         # the store's builds: the lite filter for the build's own blocks
            fcode, fsyms = ss.filter_build(pids)
        else:
            fcode, fsyms = sf.lite_filter_build() if LITE else ir_filter.build(nam_pids, pedal_pid)
        if FN6A:                                       # NAM Full: the hole's last bytes, never after segment 1 (Look A's 20 B)
            filt = (sf.put_filter(cave, hole, fcode), fcode, fsyms)
        elif sh:                                       # the store's builds: the hole's last bytes, as NAM Full's
            ss.into(cave, sh.at("filter"), fcode)
            filt = (sh.at("filter"), fcode, fsyms)
        elif CAVE + len(cave) + len(fcode) <= CAVE_END:
            filt = (put(fcode), fcode, fsyms)
        else:                                          # the cave is full (NAM_PEDAL): after segment 1, behind the info module
            fbase = tail_next
            assert fbase + len(fcode) <= focus_emmc.END, "the IR filter does not fit after segment 1"
            filt = (fbase, fcode, fsyms)
            tail_next = fbase + ((len(fcode) + 3) & ~3)
    fx = sf.cave_items(cave, put, new_ni, extras, pids, hole) if sf else None   # NAM Full: the guard, PRE
    sett = None
    feats = settings.loaded_features()                 # every imported feature module that declares SETTINGS
    decl = settings.collect(feats)                     # the build's table entries (settings.py; () without settings)
    assert bool(decl) == settings.has_module(), "the info module's variant does not match the settings module"
    if decl:                                           # (after NAM Full's block: FN's modules are placed first; NAM Full:
                                                       # in the tables' hole, else #38's rule: cave, segment 1, reserve)
        view = im                                      # (the other features' patches touch no slot or page table the placement reads)
        placement = settings.place(view, decl)
        counts = [len(settings.table(view, c)) // settings.PER_PAGE for c in settings.CATEGORIES]
        ub = settings.unbound_pages(feats, decl)       # the Unbound category: a page per feature, in GROUPS order
        text_next = 0                                  # (no feature keeps its own value text)
        size = len(settings.build(decl, text_next, ub, 0, counts, placement)[0])   # (the module holds pointers to itself)
        sbase = sf.settings_place(fx, size) if sf else ss.settings_room(sh, size) if sh else None
        if sbase is not None:                          # NAM Full / the store: its room in the tables' hole, below the info
            scode, ssyms = settings.build(decl, text_next, ub, sbase, counts, placement)   # module's
            assert len(scode) == size
            if sf:
                sput = sf.put_settings(cave, fx, sbase, scode)   # (the write is outside the assert: it runs under -O)
                assert sput == sbase
            else:
                ss.into(cave, sbase, scode)
        elif CAVE + len(cave) + size <= CAVE_END:
            sbase = CAVE + len(cave)
            scode, ssyms = settings.build(decl, text_next, ub, sbase, counts, placement)
            sput = put(scode)                              # (the write is outside the assert: it runs under python -O)
            assert sput == sbase
        elif metro:                                    # the cave is full, the metronome in the tables' hole: behind it
            sbase = metro["at"] + ((metro["size"] + 3) & ~3)
            assert sbase + size <= hole[1], "the settings module does not fit in the tables' hole behind the metronome"
            scode, ssyms = settings.build(decl, text_next, ub, sbase, counts, placement)
            o = sbase - CAVE
            assert len(scode) == size and not any(cave[o:o + size]), f"{sbase:#x} is not zeros in the hole"
            cave[o:o + size] = scode
        else:                                          # the cave is full: after segment 1, behind the others,
            sbase = tail_next if tail_next + size <= LOOK_A else max(tail_next, RESERVE)   # or above Look A's place
            scode, ssyms = settings.build(decl, text_next, ub, sbase, counts, placement)
            assert sbase + len(scode) <= focus_emmc.END, "the settings module does not fit after segment 1"
            tail_next = sbase + ((len(scode) + 3) & ~3)
        sett = (sbase, scode, ssyms, decl, placement)
    blk = None
    if block_look.ENABLED:                             # per-block looks (block_look.py): the cave when it has room, else
        blen = len(block_look.load()[0])               # after segment 1, behind every other module there (stage_look
        if CAVE + len(cave) + blen <= CAVE_END:        # refuses Look A when segment 1 then runs into its place)
            bbase = put(bytes(blen))
            cave[bbase - CAVE:bbase - CAVE + blen] = block_look.build(bbase)
        else:
            bbase = tail_next
            assert bbase + blen <= focus_emmc.END, "the block-look module does not fit after segment 1"
            tail_next = bbase + ((blen + 3) & ~3)
        blk = (bbase, block_look.build(bbase))
    tt = None
    if tuner_trails.ENABLED:                           # NAM_TUNER_TRAILS=1: Tuner Trails when path 1 feeds path 2 (tuner_trails.py)
        tlen = len(tuner_trails.CODE)                  # (position independent, word aligned: the cave when it has room, else
        cpad = (-(CAVE + len(cave))) & 3               # after segment 1 behind every other module, or above Look A's place)
        if CAVE + len(cave) + cpad + tlen <= CAVE_END:
            put(bytes(cpad))
            tt = put(tuner_trails.CODE)
        else:
            tt = tail_next if tail_next + tlen <= LOOK_A else max(tail_next, RESERVE)
            assert tt + tlen <= focus_emmc.END, "the tuner trails wrapper does not fit after segment 1"
            tail_next = tt + ((tlen + 3) & ~3)
    assert CAVE + len(cave) <= CAVE_END, f"cave {len(cave)} bytes, room {CAVE_END - CAVE}"
    fe = None
    if focus_emmc.ENABLED:                             # NAM_EMMC_ART=1: Focus View's pictures from the eMMC store
        assert meter, "NAM_EMMC_ART needs NAM_DSP_METER"
        mpatch, focus_fill = focus_emmc.patches(meter[0], meter[1])
        pre_ret = focus_emmc.pre_ret(meter[0], meter[1])     # before the module is patched: it finds dm_paint's stock-paint call
        dpatched = bytearray(meter[1])
        for off, jb in mpatch.items():
            cave[meter[0] - CAVE + off:meter[0] - CAVE + off + len(jb)] = jb
            dpatched[off:off + len(jb)] = jb
        meter = (meter[0], bytes(dpatched), meter[2])   # verify() reads the module back with the patches in
        fcode = focus_emmc.load()
        if blk:                                        # (fe_bg's bl fe_stored and fe_img's movw at fe_nonam: to the block module)
            fcode = block_look.patched_focus(fcode, blk[0])
        fe = (focus_emmc.with_literals(fcode, meter[0] + meter[2]["dm_cfg"], focus_fill,
                                       pre_ret),
              [(meter[0] + off, jb) for off, jb in mpatch.items()])
    # pointers and counts (all in seg2: the file offsets don't move with seg0's growth... they do,
    # so everything is written before the cave is spliced in)
    for p in TAB1_BASE_PTRS:
        im.wr(p, struct.pack('<I', a1))
    im.wr(TAB1_END_PTR, struct.pack('<I', a1 + len(t1)))
    im.wr(TAB1_CNT_INSN, pa._encode_thumb_movw(rd1, c1))
    for a in TAB1_CNT_M1_INSNS:
        im.wr(a, pa._encode_thumb_movw(pa._decode_thumb_movw(im.rd(a, 4))[0], c1 - 1))
    im.wr(TAB2_BASE_PTR, struct.pack('<I', a2))
    im.wr(TAB2_CNT_INSN, pa._encode_thumb_movw(rd2, c2))
    for idx, cnt, va in la:
        im.wr(BLIST_PTR_TAB + 4 * idx, struct.pack('<I', va))
        im.wr(BLIST_CNT_TAB + 4 * idx, struct.pack('<I', cnt))
    im.wr(SUBCAT_CNT + 4 * cat, struct.pack('<I', nsub + 1))
    im.wr(SUBCAT_NAMES + 104 * cat + 26 * nsub, fb)
    stock_check = im.rd(arm_guards.TRAMP, 16)
    assert stock_check[:4] == bytes.fromhex("42f22830"), f"0x28135070 is not the stock budget check: {stock_check.hex()}"
    im.wr(arm_guards.TRAMP, arm_guards.tramp_bytes())
    if fx:
        sf.patch_sites(im, fx)
    if st:                                             # the store's boot hook (stage_store.patch_boot)
        ss.patch_boot(im, st)
    for va, want in ir_title.STOCK.items():
        assert im.rd(va, len(want)) == want, f"title site {va:#x} is not stock: {im.rd(va, len(want)).hex()}"
    assert im.rd(ir_title.RELAY, 8) == ir_title.RELAY_BEFORE, "the relay's 8 bytes are not the old check's tail"
    for va, b in ir_title.site_patches(ca, cb).items():
        im.wr(va, b)
    if mirror:
        log.append(screen_mirror.apply(im, mirror[0], mirror[2]))
    if meter:
        log.append(dsp_meter.apply(im, meter[0], meter[2]))
    if ck:
        for va, want in clk_stop.STOCK.items():
            assert im.rd(va, len(want)) == want, f"clock-stop site {va:#x} is not stock: {im.rd(va, len(want)).hex()}"
        for va, b in clk_stop.site_patches(ck[2]).items():
            im.wr(va, b)
        log.append(f"clock-stop Transparent fix: wrappers {ck[0]:#x} ({len(ck[1])} B), {len(clk_stop.SITES)} sites")
    if tt is not None:
        log.append(tuner_trails.apply(im, tt))
    if ui:                                             # after the mirror: its trampoline is replaced, fm_regall still runs
        line = unbound_info.apply(im, ui[0], ui[2], mirror)
        if st:                                         # (the store's FN6c variant: its table is the store's, logged below)
            line = line.split(", table ")[0] + ", the FN6c variant (ui_more nc_register, ui_tabp the store's table)"
        log.append(line)
    if filt:
        log.append(ir_filter.apply(im, filt[0], filt[2]))
    if sett:
        log.append(settings.apply(im, sett[0], sett[2], sett[3], sett[4]))
    if bridge_port.ENABLED:                            # NAM_BRIDGE_PORT=1: a second editor port, 0x03F1 (bridge_port.py)
        log.append(bridge_port.apply(im))              # (in seg2's DSP-program copy, clear of NAM_TABLES_SDRAM's tables)
        if hole:                                       # the copy as built now holds the module too
            hole = (hole[0], hole[1], hashlib.md5(im.rd(E2_COPY[0], E2_COPY[1] - E2_COPY[0])).hexdigest(), *hole[3:])
    # splice the cave after seg0's bytes and move every later segment
    b, segs = im.b, im.segs
    h0, p0, l0, d0, n0 = segs[0]
    out = bytearray(b[:n0]) + cave + b[n0:]
    delta = len(cave)
    struct.pack_into('<3I', out, h0, l0 + delta, d0, n0 + delta)
    for h, p, l, d, n in segs[1:]:
        struct.pack_into('<3I', out, h + delta, l, d, n + delta)
    struct.pack_into('<I', out, 4, len(out))
    # (NAM_PEDAL: the mirror module after segment 1; NAM Full's models, NAM_FN6A: wherever it was placed)
    mtail = bool(mirror and (mirror[0] >= focus_emmc.VA if FN6A else PEDAL))
    ftail = bool(filt and filt[0] >= focus_emmc.VA)    # (the IR filter after segment 1 when the cave is full)
    utail = bool(ui and ui[0] >= focus_emmc.VA)        # (the info module after segment 1; NAM Full: in the tables' hole)
    stail = bool(sett and sett[0] >= focus_emmc.VA)    # (the settings module too)
    btail = bool(blk and blk[0] >= focus_emmc.VA)      # (the block-look module after segment 1 when the cave is full)
    ttail = tt is not None and tt >= focus_emmc.VA     # (the tuner trails wrapper too)
    if fe or ck or utail or mtail or ftail or stail or btail or ttail:   # code after segment 1's bytes: the Focus View reader, the clock-stop wrappers, the mirror, the info, the filter, the settings, the block looks
        tail = (fe[0] + bytes((-len(fe[0])) & 3)) if fe else b""
        if ck:
            assert focus_emmc.VA + len(tail) == ck[0], "clock-stop wrappers are not where the sites point"
            tail += ck[1] + bytes((-len(ck[1])) & 3)
        if mtail:
            assert focus_emmc.VA + len(tail) == mirror[0], "the mirror module is not where its trampoline points"
            tail += mirror[1] + bytes((-len(mirror[1])) & 3)
        if utail:
            tail += bytes(ui[0] - focus_emmc.VA - len(tail))       # (the zeros up to the reserve, when it is there)
            assert focus_emmc.VA + len(tail) == ui[0], "the unbound info module is not where the trampoline points"
            tail += ui[1]
        if ftail:
            tail += bytes((-len(tail)) & 3)
            assert focus_emmc.VA + len(tail) == filt[0], "the IR filter is not where its patches point"
            tail += filt[1]
        if stail:
            tail += bytes(sett[0] - focus_emmc.VA - len(tail))     # (word alignment, or the zeros up to the reserve)
            assert focus_emmc.VA + len(tail) == sett[0], "the settings module is not where its patches point"
            tail += sett[1]
        if btail:
            tail += bytes(blk[0] - focus_emmc.VA - len(tail))      # (word alignment)
            assert focus_emmc.VA + len(tail) == blk[0], "the block-look module is not where the Focus module points"
            tail += blk[1]
        if ttail:
            tail += bytes(tt - focus_emmc.VA - len(tail))       # (word alignment, or the zeros up to the reserve)
            assert focus_emmc.VA + len(tail) == tt, "the tuner trails wrapper is not where its site points"
            tail += tuner_trails.CODE
        out = bytearray(focus_emmc.append_to_seg1(bytes(out), segments, tail))
        if fe:
            log.append(f"Focus View from the eMMC store: {len(fe[0])} B at {focus_emmc.VA:#x} (after segment 1); "
                       "focus_img -> fe_img, the end of dm_paint -> bl fe_hook (the block icons)")
        if ck:
            log.append(f"clock-stop wrappers appended after segment 1 at {ck[0]:#x} ({len(ck[1])} B)")
        if utail:
            log.append(f"unbound info appended after segment 1 at {ui[0]:#x} ({len(ui[1])} B)"
                       + (" in the reserve above Look A's place" if ui[0] >= RESERVE else ""))
        if ftail:
            log.append(f"IR filter appended after segment 1 at {filt[0]:#x} ({len(filt[1])} B)")
        if stail:
            log.append(f"settings module appended after segment 1 at {sett[0]:#x} ({len(sett[1])} B)"
                       + (" in the reserve above Look A's place" if sett[0] >= RESERVE else ""))
    if tt is not None:
        log.append(f"tuner trails wrapper at {tt:#x} ({len(tuner_trails.CODE)} B, "
                   + ("after segment 1" + (" in the reserve above Look A's place" if tt >= RESERVE else "") if ttail
                      else "seg0 cave") + ")")
    if blk:
        log.append(f"block looks: {len(blk[1])} B at {blk[0]:#x} ({'after segment 1' if btail else 'seg0 cave'}); "
                   "fe_bg -> fe_choose, fe_img's picture -> fe_pick")
    out = l6ia.fix_internal_crcs(bytes(out))
    log.append(f"seg0 {l0:#x} -> {l0 + delta:#x} bytes (cave {CAVE:#x}..{CAVE + delta:#x}, "
               f"{CAVE_END - CAVE - delta} bytes left); Entry 0 {len(e0):#x} -> {len(out):#x}")
    log.append(f"guards: HOOK {len(hook)} bytes at {CAVE:#x}; 0x28135070 -> ldr.w pc, [pc] ; .word {CAVE | 1:#x}")
    log.append(f"IR-name title: caves {ca:#x} / {cb:#x} ({len(tcode)} B); sites {ir_title.SITE_A:#x}, "
               f"{ir_title.SITE_B:#x} (via relay {ir_title.RELAY:#x}) for preset ids {[] if LITE else tpids}")
    log.append(f"tables at Table 1 {a1:#x}, Table 2 {a2:#x}, lists " + ", ".join(f"({i // 4},{i % 4}) {v:#x}" for i, _, v in la)
               + (f" (SDRAM, the Entry 2 copy); cave hole {hole[0]:#x}..{hole[1]:#x} ({hole[1] - hole[0]} B) free"
                  if hole else ""))
    if fx:
        log += sf.log_lines(fx, mtail)
    if st:
        log += ss.log_lines(sh, st)
    if sett and metro and not st and hole[0] <= sett[0] < hole[1]:
        log.append(f"settings module in the tables' hole at {sett[0]:#x} ({len(sett[1])} B, behind the metronome's room); "
                   f"{hole[1] - sett[0] - len(sett[1])} B of the hole free after it")
    if sett and fx and fx.hole and sett[0] == fx.hole.at("settings"):
        log.append(f"settings module in the tables' hole at {sett[0]:#x} ({len(sett[1])} B, below the info module's "
                   f"room); {fx.hole.free()} B of the hole free between FN's seg0 block and it")
    return out, pid, log, Addrs(a1, a2, la, ca, cb, tcode, mirror, meter, fe, ck, ui, filt, hole, fx, sett, sh, st, blk, metro, tt)


def verify(e0, src_ni, new_ni, addrs, xeno_ni=None, extras=()):
    """Read the result back: segments chain, pointers and counts, the new rows, and the guard
    code in the cave run through the guard tests' interpreter."""
    nx = len(extras)
    n_t1 = 823 if E555 else 824 + nx
    ours = [new_ni] + [x[0] for x in extras]            # NAM A2 Lite's and the extra models' name indexes, in order
    im = Image(e0)
    a1, a2, la, ca, cb, tcode = addrs.a1, addrs.a2, addrs.la, addrs.ca, addrs.cb, addrs.tcode
    mirror, meter, fe, ck, ui, filt = addrs.mirror, addrs.meter, addrs.fe, addrs.ck, addrs.ui, addrs.filt
    hole, fx, sett, blk = addrs.hole, addrs.fx, addrs.sett, addrs.blk
    if hole:                                           # NAM_TABLES_SDRAM: the tables inside the Entry 2 copy, zeros in the cave
        n = hole[1] - hole[0]
        cut = bool(sf and FN6A and sf.fn_all_blocks())     # NAM Full with every NAM block: the hole ends at HOLE_END
        assert (n < hole[3] and hole[1] == sf.HOLE_END) if cut and n != hole[3] else n == hole[3], \
            f"the hole ({n} B) is not the tables' span ({hole[3]} B)"
        assert all(TABLES_HOME <= va < TABLES_HOME + hole[3] for va in [a1, a2] + [va for _, _, va in la])
        if sf and FN6A:                                    # the image's readers see the same hole as this build
            sf.check_hole_read_back(im, hole)
        # zeros but in the rooms the hole's allocator handed out (NAM Full: stage_full.hole_rooms, fn_hole.Hole.used):
        # the guard, PRE, the route block's place, the settings module's, the info module's and the IR filter's rooms
        # (the store without NAM Full: its modules from the hole's start and the same three rooms, stage_store)
        # (the metronome without either: its own room, zeros until stage_metro, and the settings module behind it)
        rooms = sf.hole_rooms(fx) if fx else addrs.sh.used() if addrs.sh else []
        if addrs.metro and not rooms:
            m = addrs.metro
            rooms = [("metro", m["at"], m["at"] + m["size"])]
            if sett and hole[0] <= sett[0] < hole[1]:
                rooms.append(("settings", sett[0], sett[0] + len(sett[1])))
        assert all(hole[0] <= lo < hi <= hole[1] for _, lo, hi in rooms) and \
            all(a[2] <= b[1] for a, b in zip(rooms, rooms[1:])), f"the hole's rooms {rooms} are not disjoint inside it"
        items = {"guard": fx and fx.guard, "pre": fx and fx.pre, "info": ui, "filter": filt, "settings": sett,
                 **{n: (va, b) for n, va, b in (addrs.st["parts"] if addrs.st else [])}}
        for name, lo, hi in rooms:                     # each module at its room's start, zeros after it (the route
            item = items.get(name)                     # block's place: all zeros, part R writes it)
            if item:
                assert lo == item[0] and item[0] + len(item[1]) <= hi, f"{name} {item[0]:#x}+{len(item[1])} is not in its room"
                lo = item[0] + len(item[1])
            assert not any(im.rd(lo, hi - lo)), f"the hole's room {name} is not zeros after its module"
        at = hole[0]
        for _, lo, hi in rooms + [(None, hole[1], hole[1])]:
            assert not any(im.rd(at, lo - at)), "the cave hole is not zeros"
            at = hi
        assert hashlib.md5(im.rd(E2_COPY[0], E2_COPY[1] - E2_COPY[0])).hexdigest() == hole[2], "the Entry 2 copy"
    if sett:
        sbase, scode, ssyms, decl, placement = sett
        assert im.rd(sbase, len(scode)) == scode, "settings module"
        for va, b in settings.patches(sbase, ssyms, decl, placement).items():
            assert im.rd(va, len(b)) == b, f"settings patch at {va:#x}"
        assert im.u32(sbase + ssyms["fs_next"]) == 0, "the settings module's value text goes on to the stock code"
    if bridge_port.ENABLED:
        bridge_port.verify(im)
    if filt:
        assert im.rd(filt[0], len(filt[1])) == filt[1], "IR filter module"
        for va, b in ir_filter.site_patches(filt[0], filt[2]).items():
            assert im.rd(va, len(b)) == b, f"IR filter patch at {va:#x}"
    if fx:
        sf.verify(im, fx)                              # NAM Full: the guard and PRE as built
    if addrs.st:
        ss.verify(im, addrs.st)                        # the store's modules and its boot hook
    if fe:
        assert im.rd(focus_emmc.VA, len(fe[0])) == fe[0], "Focus View eMMC reader"
        assert all(im.rd(va, len(b)) == b for va, b in fe[1]), "Focus View eMMC reader's patches in the DSP meter"
    if blk:
        assert fe, "the block-look module without the Focus View reader"
        assert im.rd(blk[0], len(blk[1])) == blk[1], "block-look module"
        for off, b in block_look.patches(blk[0]).items():
            assert im.rd(focus_emmc.VA + off, 4) == b, f"Focus module site {off:#x} not pointed at the block-look module"
    for va, b in ir_title.site_patches(ca, cb).items():
        assert im.rd(va, len(b)) == b
    assert im.rd(ca, len(tcode)) == tcode
    if mirror:
        mva, mcode, msyms = mirror
        assert im.rd(mva, len(mcode)) == mcode
        if not ui:                                     # with the info module its trampoline sits there and calls fm_regall
            assert im.rd(screen_mirror.REGALL, 8) == screen_mirror.tramp(mva + msyms["fm_regall"])
    if ui:
        usyms = unbound_info.load()[1]
        assert im.rd(ui[0], len(ui[1])) == ui[1], "unbound info module"
        assert im.rd(unbound_info.REGALL, 8) == unbound_info.tramp(ui[0] + usyms["ui_regall"]), "unbound info trampoline"
    if meter:
        dva, dcode, dsyms = meter
        assert im.rd(dva, len(dcode)) == dcode
        for va, want in dsp_meter.patches(dva, dsyms).items():
            assert im.rd(va, len(want)) == want, f"DSP meter patch at {va:#x}"
    if ck:
        assert im.rd(ck[0], len(ck[1])) == ck[1], "clock-stop wrappers"
        for va, b in clk_stop.site_patches(ck[2]).items():
            assert im.rd(va, len(b)) == b, f"clock-stop site {va:#x}"
    if addrs.tt is not None:
        assert im.rd(addrs.tt, len(tuner_trails.CODE)) == tuner_trails.CODE, "tuner trails wrapper"
        assert im.rd(tuner_trails.SITE, 8) == tuner_trails.site_patch(addrs.tt), "tuner trails site"
    assert all(im.u32(p) == a1 for p in TAB1_BASE_PTRS)
    assert pa._decode_thumb_movw(im.rd(TAB1_CNT_INSN, 4))[1] == n_t1 and im.u32(TAB1_END_PTR) == a1 + 12 * n_t1
    assert im.u32(TAB2_BASE_PTR) == a2 and pa._decode_thumb_movw(im.rd(TAB2_CNT_INSN, 4))[1] == 824 + nx
    assert [struct.unpack_from('<I', im.rd(a1 + 12 * (n_t1 - 1 - nx + j), 12))[0] for j in range(nx + 1)] == ours
    assert [struct.unpack_from('<I', im.rd(a2 + 44 * (823 + j), 44))[0] for j in range(nx + 1)] == ours
    for idx, cnt, va in la:
        assert im.u32(BLIST_PTR_TAB + 4 * idx) == va and im.u32(BLIST_CNT_TAB + 4 * idx) == cnt
        mis = [struct.unpack_from('<I', im.rd(va + 48 * k, 48), 4)[0] for k in range(cnt)]
        if E555:                                       # (the Distortion list lost Xenomorph; NAM is in the folder)
            assert xeno_ni not in mis and (new_ni in mis or idx // 4 == 2)
        else:                                          # (an item that is in the NAM folder only is not in the other lists)
            want = [new_ni] + [x[0] for x in extras if not (len(x) > 4 and x[4])] + \
                [x[0] for x in extras if len(x) > 4 and x[4] and idx // 4 == FOLDER[0]]    # (folder-only items last)
            assert mis[-len(want):] == want, (idx, mis[-len(want):], want)
    if E555:
        pids = [struct.unpack_from('<IHHI', im.rd(a1 + 12 * i, 12))[1] for i in range(n_t1)]
        assert pids.count(XENO_PID) == 1 and pids[-1] == XENO_PID
        assert any(idx // 4 == FOLDER[0] and new_ni in [struct.unpack_from('<I', im.rd(va + 48 * k, 48), 4)[0]
                                                         for k in range(cnt)] for idx, cnt, va in la)
    if not (fx and fx.pre):                            # (NAM Full's PRE: sf.verify read its jump back)
        assert im.rd(arm_guards.TRAMP, 8) == arm_guards.tramp_bytes()
    assert im.rd(CAVE, len(arm_guards.build().assemble())) == arm_guards.build().assemble()
    return "read back: pointers, counts, new rows, trampoline and HOOK bytes as built"


def live_addresses(addrs):
    """What auto/floor_poke.py's live.json holds for this build (the build writes it beside its output, so no tool has to
    guess or keep a stale one): the mirror and meter modules' bases and the words the live tools use."""
    mirror, meter, filt, sett = addrs.mirror, addrs.meter, addrs.filt, addrs.sett
    live = {}
    if sett:                                           # the module, and its table (per ID: the value carried over an install)
        live["settings"] = hex(sett[0])
        live["fs_tab"] = hex(sett[0] + sett[2]["fs_tab"])
    if filt:
        live["ir_cls"] = hex(filt[0] + filt[2]["if_cls"])
    if mirror:
        live["mirror"] = hex(mirror[0])
        live["fm_ptr"] = hex(mirror[0] + mirror[2]["fm_ptr"])
    if meter:
        live["meter"] = hex(meter[0])
        live["dm_imgs"] = hex(meter[0] + meter[2]["dm_imgs"])
        live["dm_cfg"] = hex(meter[0] + meter[2]["dm_cfg"])
    if addrs.metro:                                    # (the key only in a flag-on build without NAM Full: stage_metro)
        live["metro_room"] = {k: hex(v) for k, v in addrs.metro.items()}
    return live


def main():
    nam_cost.check()                 # (a cost below what the block measures lets a DSP be overloaded: issue #21)
    if sf:
        sf.check_settings()
    src, out = sys.argv[1], sys.argv[2]
    data, _ = pa.load_l6ia_from_any(src)
    db = pa.parse_entry3_full(pa.get_entry_swapped(data, E_DB))
    src_ni = pa.find_model(db, 'HD2_AmpLine6Clarity')['words'][2]
    nam = pa.find_model(db, NAME)
    assert nam['name'] == NAME, "run stage_model first"
    new_ni, n_params = nam['words'][2], len(nam['params'])
    extras = []
    for xname, xdisp, xpid, xcost, *xo in EXTRAS:
        m = pa.find_model(db, xname)
        assert m['name'] == xname, f"run stage_model with the same NAM_PEDAL / NAM_LAYERS / NAM_FN6A first ({xname})"
        extras.append((m['words'][2], xdisp, xpid, xcost, *xo))
    e0 = pa.get_entry_swapped(data, E_MAIN)
    assert e0 == pa.get_entry_swapped(data, E_COPY), "Entries 0 and 1 are not identical"
    xeno_ni = pa.find_model(db, XENO)['words'][2] if E555 else None
    names = None
    if os.environ.get("NAM_NAMES"):                 # real-gear names (names/draft_names.py -> names_map.csv)
        import csv
        names = {pa.find_model(db, r['internal'])['words'][2]: r['real_name']
                 for r in csv.DictReader(open(os.environ["NAM_NAMES"], encoding='utf-8'))}
        assert all(len(v) <= 16 and v.isascii() for v in names.values())
    new0, pid, log, addrs = build_e0(e0, src_ni, new_ni, n_params, xeno_ni, names, extras)
    msg = verify(new0, src_ni, new_ni, addrs, xeno_ni, extras)
    # Entry 1 stays stock: on the Floor the app itself runs update mode ("Entered Update Mode!"),
    # so an untouched copy may be the way back if the patched one fails; it also shows which copy runs.
    entries = {E_MAIN: new0}
    sett = addrs.sett
    if sett and sett[2].get("ub_pages"):            # the Unbound category's icon, over the stock Info pictures (settings.py)
        e9 = pa.get_entry_swapped(data, E_PIXELS)
        entries[E_PIXELS] = settings.icon_patch(pa.get_entry_swapped(data, E_PICTURES), e9)
        assert len(entries[E_PIXELS]) == len(e9), "Entry 9 changed length"
        log.append(f"Unbound icon: pictures {settings.ICON_GRID[0]}, {settings.ICON_GRID[1]}, {settings.ICON_PANEL[0]} "
                   f"(the stock Info set) drawn over in place")
    img, _, _ = l6ia.rebuild_archive(data, entries)
    assert pa.get_entry_swapped(img, E_COPY) == e0, "Entry 1 changed"
    open(out, 'wb').write(img)
    for line in log + [msg]:
        print(line)
    live = live_addresses(addrs)
    if live:
        json.dump(live, open(out + ".live.json", "w"), indent=1)
        print(f"wrote {out}.live.json: {live}")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
