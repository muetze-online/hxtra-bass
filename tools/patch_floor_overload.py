#!/usr/bin/env python3
"""patch_floor_overload.py - Overload Guard on the Helix Floor (floor_overlay feature overload_guard; the HX Stomp's
tools/patch_overload.py): past 100 % load a DSP's audio task gives a block away now and then, so the tasks under it, the link to the M4
among them, keep running, and the Home screen says "DSP Overload! Sound may glitch" for 2 s. Stock, an overloaded DSP of the Floor
leaves screen and USB hanging until the unit is switched off.

  Entry 2  src/sharc/floor_overload_guard.asm, entered from the audio task's wait (HOOK), on both DSPs. Stock base: under the Input
           Sidechain's place in Block 3. Beside NAM: over dead stock code in DDR2 (floor_sharc.DEAD), its five data words on chip
  Entry 0  src/m4/floor/floor_overload.s behind segment 0 (patch_floor_mirror.add_code), entered through two literals (LITERALS):
           the DSP streams' receive callback, which reads the DSPs' counts, and the short message's tick, which shows the notice

No setting, as on the HX Stomp. Nothing else enters either, so it goes at any place among the features.
Checked 2026-12-24: tests/test_floor_overload.py (both emulators, on the built images of both bases). Not yet run on a unit."""
import hashlib
import os
import struct

import block3
import e2_compact
import floor_sharc
import kit_patch_amp as kp
import l6ia
import m4asm
import patch_amp as pa
import patch_floor_sidechain
import visa_dis
from patch_floor_mirror import add_code, offset

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASM = os.path.join(ROOT, 'src', 'sharc', 'floor_overload_guard.asm')
SRC = os.path.join(ROOT, 'src', 'm4', 'floor', 'floor_overload.s')
NAME = 'overload_guard'

# Device block: Helix Floor 3.80.0, Entry 2
BLOCK3 = patch_floor_sidechain.BLOCK3
HOOK, HOOK_STOCK = 0x177d34, (0x0008, 0xebe3)       # the audio task's CJUMP 0x8ebe3 (DB) at VISA 0x177d33: its target's two parcels
CODE = (                                        # stock code it relies on: VISA address, parcels, the start of the SHA-256, what
    (0x177d30, 13, '0071616d8e5ad24f', "the audio task's wait"),
    (0x174bc9, 44, '594d8f08c439a01c', "the link port's packet release"),
)
WAIT = (0x8ebe3, 33, 'f211d9c9400bbe53')            # the stock wait, 48-bit code, likewise
# Entry 0
LITERALS = (                                    # a function pointer's address, its stock value, our entry, the word that goes on, what
    (0x100031e4, 0x10002c7d, 'ov_frame', 'ov_next_frame', "the DSP streams' receive callback"),
    (0x280ce554, 0x280cc74d, 'ov_tick', 'ov_next_tick', "the short message's tick"),
)
STOCK = (                                       # what the module calls or reads, by its bytes
    (0x280cc74c, '044a13681bb1013b02d013607047', "the short message's tick"),
    (0x280cc760, 'dc971b28', '... its count'),
    (0x280cd23c, 'dc971b28', "the short message's count"),
    (0x280cd234, 'cc8a1b28', '... its texts'),
)


def dsp_asm(dm, pm):
    return open(ASM).read().replace('AY_DM_BASE', f'{dm:#x}').replace('AY_PM_BASE', f'{pm:#x}')


def assembled(dm, pm):
    return pa.sasm.assemble(dsp_asm(dm, pm), 'floor_overload_guard.asm')


def dsp_size():
    """(data words, instructions)"""
    secs, _ = assembled(BLOCK3[0], block3.pm_at(BLOCK3[0]))
    return tuple(sum(len(s.words) for s in secs if s.kind == k) for k in ('dm', 'pm'))


def place(nam=False):
    """(DM base, code address): in Block 3 right under the Input Sidechain's data, from an even address, or beside NAM."""
    if nam:
        return floor_sharc.SLOTS[NAME].dm, floor_sharc.DEAD[NAME][0][0]
    n_dm, n_pm = dsp_size()
    pm = (block3.pm_at(patch_floor_sidechain.place()[0]) - n_pm) & ~1
    return block3.nw(pm) - n_dm, pm


def cost():
    """The Block 3 words it takes (floor_budget.NEEDS): from its data up to the Input Sidechain's."""
    return patch_floor_sidechain.place()[0] - place()[0]


def check(e2):
    """Fails unless the audio task's wait and what the guard calls are the stock's."""
    img = visa_dis.parse_entry2(e2)

    def sha(mem, at, n, size):
        return hashlib.sha256(b''.join(mem.get(a, 0).to_bytes(size, 'little') for a in range(at, at + n))).hexdigest()[:16]
    if (img.sw.get(HOOK), img.sw.get(HOOK + 1)) != HOOK_STOCK:
        raise SystemExit(f'patch_floor_overload.py: VISA {HOOK:#x} does not call the stock wait (patched already?)')
    for at, n, want, what in CODE:
        if sha(img.sw, at, n, 2) != want:
            raise SystemExit(f'patch_floor_overload.py: VISA {at:#x} ({what}) is not stock')
    if sha(img.pm, *WAIT[:2], 6) != WAIT[2]:
        raise SystemExit(f'patch_floor_overload.py: PM {WAIT[0]:#x} is not the stock wait')


def patch_dsp(l6ia_bytes, log=print):
    """Entry 2 with the guard, and the audio task's wait calling it."""
    e2 = floor_sharc.entry2(l6ia_bytes)
    check(e2)
    nam = floor_sharc.nam(e2)
    dm, pm = place(nam)
    secs, syms = assembled(dm, pm)
    if nam:
        e2, ldr = floor_sharc.install(e2, NAME, [s for s in secs if s.kind == 'dm'])
        e2 = floor_sharc.over_dead(e2, NAME, [s for s in secs if s.kind == 'pm'])
    else:
        lo, hi = dm, dm + cost()
        assert lo >= BLOCK3[0]
        for tag, cnt, addr, _ in e2_compact.blocks(e2)[1]:
            a, b = (block3.nw(addr & ~1), block3.nw((addr + cnt + 1) & ~1)) if tag in (2, 5) else (addr, addr + cnt)
            if 0xe0000 <= addr < BLOCK3[1] and a < hi and b > lo:
                raise SystemExit(f'patch_floor_overload.py: Block 3 {a:#x}..{b:#x} (LDR tag {tag}) overlaps {lo:#x}..{hi:#x}')
        ldr = [x for sec in secs for x in floor_sharc.pack(sec)]
    ldr += [3, 2, HOOK, syms['AY_WAIT']]            # tag 3: the even parcel in the high half (visa_dis.parse_entry2)
    log(f"[+] Helix Floor: Overload Guard, {dsp_size()[1]} instructions at {pm:#x}{' in DDR2' if nam else ''}, data at DM {dm:#x}; "
        f"the audio task's wait (VISA {HOOK - 1:#x}) calls it")
    return l6ia.rebuild_archive(l6ia_bytes, {2: l6ia.swap32(pa.inject_sharc_ldr_blocks(e2, ldr))})[0]


def patch(l6ia_bytes, log=print):
    """The feature: DSP code and notice."""
    e0 = kp.get_entry_swapped(l6ia_bytes, 0)

    def word(va):
        return struct.unpack_from('<I', e0, offset(e0, va, 4))[0]
    for va, want, what in STOCK:
        at, n = offset(e0, va, len(want) // 2), len(want) // 2
        if e0[at:at + n].hex() != want:
            raise SystemExit(f'patch_floor_overload.py: {va:#x} ({what}) is not stock: {e0[at:at + n].hex()}')
    l6ia_bytes = patch_dsp(l6ia_bytes, log)
    code, sym = m4asm.assemble_module(SRC)
    code = bytearray(code)
    for va, stock, _, goes_on, what in LITERALS:
        got = word(va)
        if got != stock and not 0x10011870 <= got < 0x1001ff84:       # another feature's entry behind segment 0 goes after ours
            raise SystemExit(f'patch_floor_overload.py: {va:#x} ({what}) is {got:#x}, not {stock:#x}')
        assert code[sym[goes_on]:sym[goes_on] + 4] == bytes(4)
        struct.pack_into('<I', code, sym[goes_on], got)
    e0, va = add_code(e0, bytes(code))
    e0 = bytearray(e0)
    for at, _, entry, _, _ in LITERALS:
        struct.pack_into('<I', e0, offset(e0, at, 4), va + sym[entry] | 1)
    log(f'[+] Helix Floor: Overload Guard, {len(code)} B of M4 code at {va:#x}')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
