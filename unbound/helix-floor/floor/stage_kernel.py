#!/usr/bin/env python3
"""Build stages B2 + B3: the NAM kernel (floor/nam_floor.py, Floor layout and addresses) into
the SHARC boot stream (Entry 2), and the unused primitive HOOK_ID pointed at it.

As upstream's patch_amp patch: every .section pm becomes an INIT_L48 block and every
.section dm an INIT_L32 block, inserted before FINAL_INIT; the primitive's registry record
gets primitive 0x822's handlers (the Floor's copies) and the kernel's entry. Differences:
the record's instance sizes are the kernel's Floor needs (the same numbers stage_model puts
in the graph member), and every section is checked to lie in a region the 13-block layout
freed (or the DDR2 run past Heap 6's new place). Entry 2's size is checked against the
Floor's eMMC slot (sector 0x8007 to Entry 4's 0x880a, less the sub-header sector).

FN6c (NAM_KERNEL=nam_full2_floor with NAM_FN6C=1; C1 / C2): the kernel's build() asserts the switch
set (nam_full2_floor.fn6c_diff); here FN6b's kernel (every switch off) is staged beside it and the LDR stream must keep
its length and differ in exactly fn6c_diff's Entry 2 boot words, with the Blob 0 tables run unchanged. One "FN6c:" line
goes to the log before the "kernel:" line; without NAM_FN6C the output is FN6b's, byte for byte.

NAM_LITE_POOL=1 (every builder mix without NAM Full: build_floor2.py --mix): the Lite kernel in Entry 2 (the A2 Lite;
with NAM_PEDAL / NAM_LAYERS the Pedal and the Lite 16 / Lite 14 blocks too) reads its capture from the Lite pool, not
the User IR slots. The same kernel is built again with the IR slots, and the two Entry 2 streams must differ in exactly
n_chk's two instructions, `R1 = IR_FLAG` and `R2 = IR_TOP` (pool_entry2_check), with the model tables (Blob 0) equal.
One "Lite pool:" line goes to the log. NAM Full's kernel is not checked here: its Lite kernels are in Entry 5's images.

usage: stage_kernel.py <in.l6ia> <out.l6ia> [--no-check]
"""
import struct
import sys

import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from upstream import TOOLS  # noqa: E402
sys.path.insert(0, TOOLS)
import l6ia  # noqa: E402
import patch_amp as pa  # noqa: E402
import sasm  # noqa: E402
import importlib, os  # noqa: E402
nam_floor = importlib.import_module(os.environ.get("NAM_KERNEL", "nam_floor"))   # (nam_floor4: 2 NAM per DSP)
import nam_lite  # noqa: E402
from stage_model import HOOK_ID, BLOB0_BASE, BLOB0_CAP  # noqa: E402

HOOK_REC = 0x200088                       # the registry record of primitive 0x128
STOCK_HOOK_REC = [0x128, 0x60C266, 0x0, 0x60C2B1, 0x60C1F5, 0x8CF39, 0x9, 0x4]
H822 = [0x61343A, 0x0, 0x61349E, 0x613387]   # primitive 0x822's init, -, f3, parameter handlers
REGIONS = {k: v for k, v in getattr(nam_floor, "REGIONS3", getattr(nam_floor, "REGIONS", {})).items() if k != "RX"}
E2_MAX = 0x400 * 512                # Entry 2's partition: 0x400 sectors (the app's partition table 0x28116124)
NF = getattr(nam_floor, "nf", nam_floor)   # nam_floor itself: the Lite capture's addresses (NAM_LITE_POOL)
LDR_NW = {5: lambda c: ((c + 1) & ~1) * 3 // 2, 4: lambda c: c, 3: lambda c: (c + 1) // 2,
          6: lambda c: c * 2, 0: lambda c: 384, 10: lambda c: c, 9: lambda c: c}   # payload words per block tag


def pool_kernel():
    """The Lite-pool check runs: NAM_LITE_POOL reached the kernel, and it is not NAM Full's (Entry 5 holds its Lites)."""
    return NF.LITE_POOL and not nam_floor.__name__.startswith("nam_full")


def slots_twin(base):
    """The same kernel with the Lite capture in the stock User IR slots (NAM_LITE_POOL off): nam_floor.build's
    (asm, lay) at tables_base `base`. The switch is restored after."""
    nm = nam_floor.nm
    held = NF.LITE_POOL, nm.IR_FLAG, nm.IR_TOP
    NF.LITE_POOL, nm.IR_FLAG, nm.IR_TOP = False, NF.FLOOR_IR_FLAG, NF.FLOOR_IR_TOP
    try:
        return nam_floor.build(tables_base=base)
    finally:
        NF.LITE_POOL, nm.IR_FLAG, nm.IR_TOP = held


def pool_entry2_check(pool, slots):
    """pool, slots: Entry 2 (raw payload bytes) with the Lite kernel built for the Lite pool and for the User IR slots.
    They must have the same LDR blocks (tags, counts, addresses) and equal words but in INIT_L48 code, where exactly two
    instructions differ: n_chk's `R1 = IR_FLAG` and `R2 = IR_TOP`, the IR slots' in `slots`, the pool's in `pool`
    (nam_floor.lite_words). Instructions are compared, not stream words: an instruction is 6 bytes, so one can straddle
    two words. Raises AssertionError naming the first differing word otherwise."""
    assert len(pool) == len(slots), f"Entry 2: {len(pool):#x} bytes with the pool, {len(slots):#x} with the IR slots"
    wp, ws = (struct.unpack('<%dI' % (len(x) // 4), x) for x in (pool, slots))
    want = dict(zip(NF.lite_words(False), NF.lite_words(True)))   # IR-slot instruction -> pool instruction
    names = dict(zip(NF.lite_words(False), ("R1 = IR_FLAG", "R2 = IR_TOP")))
    found = {}

    def same(lo, hi, what):
        k = next((k for k in range(lo, hi) if wp[k] != ws[k]), None)
        assert k is None, f"Entry 2 word {k} ({what}): {wp[k]:#010x} with the pool, {ws[k]:#010x} with the IR slots"

    same(0, min(384, len(wp)), "header")
    i = 384
    while i + 3 <= len(wp):
        same(i, i + 3, "block header")
        tag, cnt, addr = ws[i:i + 3]
        if tag == 0:                                   # FINAL_INIT: the rest of the stream
            same(i, len(wp), "FINAL_INIT and after")
            break
        n = LDR_NW.get(tag, lambda c: 0)(cnt)
        assert i + 3 + n <= len(wp), f"Entry 2 word {i}: block {tag} runs past the end"
        if tag == 5:
            ip, is_ = (struct.pack('<%dI' % n, *w[i + 3:i + 3 + n]) for w in (wp, ws))
            for j in range(cnt):
                a, b = (int.from_bytes(x[6 * j:6 * j + 6], 'little') for x in (ip, is_))
                if a == b:
                    continue
                assert want.get(b) == a and b not in found, \
                    f"Entry 2 word {i + 3 + 6 * j // 4} (PM {addr + j:#x}): {a:#014x} with the pool, {b:#014x} with " \
                    f"the IR slots, not n_chk's {' / '.join(names.values())} moved to the pool"
                found[b] = addr + j
        else:
            same(i + 3, i + 3 + n, f"block {tag} at {addr:#x}")
        i += 3 + n
    else:
        same(i, len(wp), "after the last block")
    assert sorted(found) == sorted(want), \
        f"n_chk's instructions moved to the pool: {[names[b] for b in found] or 'none'}, want both"


def registry_record(w):
    NW = {5: lambda c: ((c + 1) & ~1) * 3 // 2, 4: lambda c: c, 3: lambda c: (c + 1) // 2,
          6: lambda c: c * 2, 0: lambda c: 384, 10: lambda c: c, 9: lambda c: c}
    i = 384
    while i + 3 <= len(w):
        tag, cnt, addr = w[i:i + 3]
        if tag == 0:
            break
        if tag == 4 and addr <= HOOK_REC < addr + cnt:
            k = i + 3 + HOOK_REC - addr
            return list(w[k:k + 8])
        i += 3 + NW.get(tag, lambda c: 0)(cnt)
    return None


def blob0_tail(e5):
    """(Blob 0 length in words, its directory index pairs): Entry 5 after stage_model."""
    w = list(struct.unpack('<%dI' % (len(e5) // 4), e5))
    ln, off = w[w[3]], w[w[3] + 1]
    return w, ln, off


def append_to_blob0(e5, words):
    """Entry 5 with `words` appended to Blob 0; every blob stored after Blob 0 moves up."""
    w, ln, off = blob0_tail(e5)
    n, d, nb = len(words), w[3], w[2]
    end = off + ln
    pairs = [(w[d + 2 * k], w[d + 2 * k + 1]) for k in range(nb)]
    assert d < off, "the directory is not before Blob 0"
    out = w[:end] + list(words) + w[end:]
    for k, (l, o) in enumerate(pairs):
        if k == 0:
            out[d] = l + n
        elif o >= end:
            out[d + 2 * k + 1] = o + n
    out[5] = len(out)
    return struct.pack('<%dI' % len(out), *out)


def ldr_dm(addr, words):
    """INIT_L32 blocks, with every run of 8 or more zero words as a ZERO_LDATA (tag 1)
    block (no payload), as stock Entry 2 does 90 times."""
    out, k, n = [], 0, len(words)
    while k < n:
        if words[k] == 0:
            j = k
            while j < n and words[j] == 0:
                j += 1
            if j - k >= 8:
                out += [1, j - k, addr + k]
                k = j
                continue
        j = k
        while j < n and not (words[j] == 0 and j + 8 <= n and not any(words[j:j + 8])):
            j += 1
        out += pa.pack_init_l32(addr + k, words[k:j])
        k = j
    return out


def stage_secs(secs, base, ddr2_to):
    """(the LDR blocks for Entry 2, PM instructions, DM words, {DM address: word} of the read-only tables run
    [base, ddr2_to) for Blob 0): every .section pm an INIT_L48 block, every other .section dm INIT_L32 / ZERO_LDATA
    blocks, each checked to lie in a freed region."""
    ldr, n_pm, n_dm, tail = [], 0, 0, {}
    for s in secs:
        if s.kind == "pm":
            if s.addr >= nam_floor.nm.NW3:          # Block 3 (both views from 0xE0000)
                nw0 = nam_floor.nm.NW3 + (s.addr - nam_floor.nm.NW3) * 3 // 2
            else:                                   # Block 0: 48-bit words from 0x8C000 = normal word 0x92000
                assert 0x8C000 <= s.addr < 0x94000, f"code at PM {s.addr:#x}"
                nw0 = 0x92000 + (s.addr - 0x8C000) * 3 // 2
            nw1 = nw0 + (nam_floor.nf.nw(len(s.words)) if hasattr(nam_floor, "nf") else nam_floor.nw(len(s.words)))
            assert any(a <= nw0 and nw1 <= b for a, b in REGIONS.values()), f"code at PM {s.addr:#x}"
            ldr += pa.pack_init_l48(s.addr, s.words)
            n_pm += len(s.words)
        elif s.kind == "dm" and base <= s.addr < ddr2_to:
            assert s.addr + len(s.words) <= ddr2_to
            for k, x in enumerate(s.words):
                tail[s.addr + k] = x
        elif s.kind == "dm":
            assert any(a <= s.addr and s.addr + len(s.words) <= b for a, b in REGIONS.values()),                 f"data at {s.addr:#x}"
            ldr += ldr_dm(s.addr, s.words)
            n_dm += len(s.words)
    assert sorted(tail) == list(range(base, ddr2_to)), "the tables are not one run after Blob 0"
    return ldr, n_pm, n_dm, tail


def fn6c_line(secs, ldr, base, lay, asm=None):
    """FN6c (nam_full2_floor under NAM_FN6C=1; its build() asserted the switch set): FN6b's kernel (every switch off)
    staged the same way; the LDR stream keeps its length and differs in exactly as many words as fn6c_diff's Entry 2
    boot words (lay.fn6c["diff_nw"]); the model table's run is FN6b's. With the cap (NAM_AFB: fn_cap after FN6b's
    KCODE) the KCODE block alone is longer: its count word and its payload's new words, every other block's words
    compared in place. asm: the kernel's text, for whether EP0's release decode is in it (fn6c_tone.REL_NEW; the
    build ties it to AFB's C_SELM). Prints one FN6c line for the build log."""
    f = lay.fn6c
    bsecs, _ = sasm.assemble(nam_floor.kernel_src(base, {}), "nam_floor.asm")
    bldr, _, _, btail = stage_secs(bsecs, base, lay.ddr2_to)
    _, _, _, tail = stage_secs(secs, base, lay.ddr2_to)
    if f.get("cap"):
        kc = [s for s in secs if s.kind == "pm"][0]
        bkc = [s for s in bsecs if s.kind == "pm"][0]
        ka, kb = pa.pack_init_l48(bkc.addr, list(bkc.words)), pa.pack_init_l48(kc.addr, list(kc.words))
        assert kc.addr == bkc.addr and len(kc.words) == len(bkc.words) + len(f["cap"]) and len(kb) > len(ka)
        i = next(k for k in range(len(bldr)) if bldr[k:k + len(ka)] == ka)
        assert ldr[i:i + len(kb)] == kb and ldr[:i] == bldr[:i], "FN6c: Entry 2 differs before KCODE's block"
        hd = [k for k in range(3) if ka[k] != kb[k]]
        assert len(hd) == 1, f"FN6c: KCODE's block header differs at {hd}, not its count alone"
        nd = sum(1 for x, y in zip(kb[3:], ka[3:]) if x != y) + len(kb) - len(ka) + \
            sum(1 for x, y in zip(ldr[i + len(kb):], bldr[i + len(ka):]) if x != y)
        assert len(ldr) - len(bldr) == len(kb) - len(ka), "FN6c: Entry 2 grew by more than KCODE's block"
    else:
        assert len(bldr) == len(ldr), "FN6c: Entry 2's kernel blocks changed length against FN6b's"
        nd = sum(1 for x, y in zip(ldr, bldr) if x != y)
    assert nd == len(f["diff_nw"]), f"FN6c: {nd} LDR words differ from FN6b's, fn6c_diff says {len(f['diff_nw'])}"
    assert tail == btail, "FN6c: the model table's words (Blob 0) changed"
    on = [k for k, v in f["switches"].items() if v]
    parts = [f"switches {', '.join(f['env']) or 'none'}",
             f"model_base {f['model_base']:#x}" if f["model_base"] is not None else "model_base = tables_base"]
    if f["eq_tab"] is not None:
        parts.append(f"EQ_TAB {f['eq_tab']:#x}")
    if f["tone_pm"] is not None:
        parts.append(f"ep_tone {f['tone_pm']:#x}, KCODE2 pad {f['kcode2_pad']}")
    parts.append(f"EP0 room {f['ep0_room']}")
    parts.append("words differing from FN6b's kernel: " +
                 (", ".join(f"{n} {len(v)}" for n, v in f["diff_pm"].items()) or "none") +
                 (f" (MODEL_* sites {', '.join(hex(a) for a in f['model_sites'])})" if f["model_sites"] else ""))
    parts.append(f"Entry 2 boot words {nd}" + ("" if on else " (FN6b's kernel byte for byte)"))
    if asm is not None:
        import fn6c_tone
        parts.append(f"EP0 release decode {'on' if fn6c_tone.REL_NEW in asm else 'off'}")
    print("FN6c: " + "; ".join(parts))


def main():
    src, out = sys.argv[1], sys.argv[2]
    data, _ = pa.load_l6ia_from_any(src)
    ents = l6ia.parse(data)
    e5 = pa.get_entry_swapped(data, 5)
    _, b0_len, _ = blob0_tail(e5)
    base = BLOB0_BASE + b0_len                     # the read-only tables follow Blob 0 in its buffer
    asm, lay = nam_floor.build(tables_base=base)
    if "RX" in getattr(nam_floor, "REGIONS3", {}):
        assert lay.rg.spare()["RX"] == nam_floor.REGIONS3["RX"][1] - nam_floor.REGIONS3["RX"][0], "kernel spills past the freed regions"
    assert lay.ddr2_to <= BLOB0_BASE + BLOB0_CAP, "the tables do not fit Blob 0's buffer"
    if os.environ.get("NAM_MAX_STEADY"):                 # (the channel-0 kernel is slower: its own limit)
        nam_floor.nm.MAX_STEADY = int(os.environ["NAM_MAX_STEADY"])
    if "--no-check" not in sys.argv and not os.environ.get("NAM_DIAG"):
        casm, clay = nam_floor.build(tables_base=base, inst_bounds=nam_floor.RIG_BOUNDS)
        nam_floor.nm.REP = clay.rep
        if hasattr(nam_floor, "check_bounds"):
            print("bounds guard:", nam_floor.check_bounds(casm, clay))
        ok, res, _ = nam_floor.check(casm, clay, nam_lite.placeholder())
        assert ok, f"KernelCheck failed: {res}"
        print(f"KernelCheck (Floor layout, rig bounds): PASS, steady mean {res['steady_mean']:.0f} instructions")
    e2 = data[ents[2]['payload_off']: ents[2]['payload_off'] + ents[2]['payload_len']]
    w = struct.unpack('<%dI' % (len(e2) // 4), e2)
    assert registry_record(w) == STOCK_HOOK_REC, f"primitive 0x128's record is not the stock one: {registry_record(w)}"
    secs, syms = sasm.assemble(asm, "nam_floor.asm")
    entry = getattr(nam_floor, "registry_entry", lambda y: y["CUSTOM_AMP_ENTRY"])(syms)   # (FN6a: ISLAND, C2)
    ldr, n_pm, n_dm, tail = stage_secs(secs, base, lay.ddr2_to)
    if getattr(nam_floor, "FN6C", False):
        fn6c_line(secs, ldr, base, lay, asm)
    new5 = append_to_blob0(e5, [tail[a] for a in range(base, lay.ddr2_to)])
    w5, l5, o5 = blob0_tail(new5)
    err = pa.sharc_blob0_check(list(w5[o5: o5 + l5]), BLOB0_CAP)
    assert err is None, err
    rec = [HOOK_ID, H822[0], H822[1], H822[2], H822[3], entry, lay.inst_dm_need, lay.inst_pm_need]
    ldr += pa.pack_init_l32(HOOK_REC, rec)
    w2 = list(w)
    fin = None
    i = 384
    NW = {5: lambda c: ((c + 1) & ~1) * 3 // 2, 4: lambda c: c, 3: lambda c: (c + 1) // 2,
          6: lambda c: c * 2, 0: lambda c: 384, 10: lambda c: c, 9: lambda c: c}
    while i + 3 <= len(w2):
        tag, cnt, addr = w2[i:i + 3]
        if tag == 0:
            fin = i
            break
        i += 3 + NW.get(tag, lambda c: 0)(cnt)
    assert fin is not None
    w2 = w2[:fin] + ldr + w2[fin:]
    new_e2 = struct.pack('<%dI' % len(w2), *w2)
    assert len(new_e2) <= E2_MAX, f"Entry 2 {len(new_e2):#x} bytes > its partition's {E2_MAX:#x}"
    assert registry_record(w2[:fin] + w2[fin + len(ldr):]) == STOCK_HOOK_REC
    if pool_kernel():                        # the same kernel with the IR slots: only n_chk's two instructions differ
        tasm, tlay = slots_twin(base)
        tsecs, tsyms = sasm.assemble(tasm, "nam_floor.asm")
        tldr, _, _, ttail = stage_secs(tsecs, base, tlay.ddr2_to)
        tentry = getattr(nam_floor, "registry_entry", lambda y: y["CUSTOM_AMP_ENTRY"])(tsyms)
        tldr += pa.pack_init_l32(HOOK_REC, [HOOK_ID, H822[0], H822[1], H822[2], H822[3], tentry, tlay.inst_dm_need,
                                            tlay.inst_pm_need])
        tw = list(w[:fin]) + tldr + list(w[fin:])
        pool_entry2_check(new_e2, struct.pack('<%dI' % len(tw), *tw))
        assert ttail == tail, "Lite pool: the model tables (Blob 0) differ from the IR-slot kernel's"
        print(f"Lite pool: n_chk reads R1 = {NF.FLOOR_POOL_FLAG:#x}, R2 = {NF.FLOOR_POOL_TOP:#x} (IR slots "
              f"{NF.FLOOR_IR_FLAG:#x}, {NF.FLOOR_IR_TOP:#x}); Entry 2 is the IR-slot kernel's but for those two "
              f"instructions, Blob 0's tables equal")
    img, _, _ = l6ia.rebuild_archive(data, {2: l6ia.swap32(new_e2), 5: new5})
    open(out, "wb").write(img)
    print(f"kernel: {n_pm} instructions, {n_dm} data words in Entry 2 (zero runs as ZERO_LDATA); entry {entry:#x}")
    print(f"read-only tables: {lay.ddr2_to - base} words after Blob 0 at {base:#x}..{lay.ddr2_to:#x} "
          f"(Blob 0 {b0_len:#x} -> {l5:#x} words, cap {BLOB0_CAP:#x}, relocation check OK)")
    print(f"primitive {HOOK_ID:#x} @ {HOOK_REC:#x} -> {[hex(x) for x in rec]}")
    print(f"Entry 2: {len(e2):#x} -> {len(new_e2):#x} bytes of its partition's {E2_MAX:#x} "
          f"({E2_MAX - len(new_e2)} spare)")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
