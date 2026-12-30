#!/usr/bin/env python3
"""patch_floor_store_repair.py - presets written by HX Edit arrive whole on the Helix Floor (floor_overlay feature
store_repair). A fix of the stock firmware's preset store, on both bases.

Every file open in a store works in the store's one buffer of 8 sectors, but keeps its own note of which sectors are in it. When
another task opens a file between two pieces of a write (HX Edit's Import and Paste send a preset in 1 KB pieces), the buffer
gets that file's sectors and the write goes on in them: what the buffer held of the new preset is lost, it does not load and comes
up empty under its name. Here each open file has a buffer of its own, one sector of the pool the sector file code has for that,
and an open that fails gives its own back (its callers do not close such a file).

A store file has two copies, each with a header (size, sequence, check); a write spoils the header of the older copy, fills that
copy piece by piece and writes its header last. Opening a file (0x28111dac, also for its size or check alone) repairs a bad
header at once: it copies the good copy over the bad one. When another task opens the file that is just being written, the repair
  1. takes the half-written copy for a broken one and writes over what is already there;
  2. reads the good copy from the store's first file, not from the file it repairs (r6 + 8, the store's start).
Here an open while the store has a writer repairs nothing and takes the good copy (src/m4/floor/floor_store_repair.s), and a
repair reads its own file (r5 + 4, the sector the handle was opened at).

M4 only: one module behind Entry 0's segment 0 (patch_floor_mirror.add_code), three jumps and one instruction.
Checked 2026-12-24: tests/test_floor_store_repair.py (emulator, on the built image) and on a unit: without the fix the
footswitch display reads other presets between two pieces and spoils the start, with it Paste and Import arrive whole.
The buffer given back after a failed open: 2026-12-30, emulator only."""
import os

import kit_patch_amp as kp
import l6ia
import m4asm
from patch_floor_mirror import add_code, jump, offset

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'm4', 'floor', 'floor_store_repair.s')

# Device block: Helix Floor 3.80.0, Entry 0
JUMPS = (                                       # site, its stock bytes, our entry
    (0x28111dac, '2de9f0478469adf5', 'sr_open'),
    (0x28111dc0, '2246002c40f0b080', 'sr_start'),
    (0x28111e80, '0c223946404644f0', 'sr_repair'),
)
SOURCE = (0x28111eb0, 'b368', '6b68')           # ldr r3, [r6, #8] -> ldr r3, [r5, #4]
STOCK = (                                       # what the module relies on, by its first bytes
    (0x28111db4, '087d', "the end of the opening's frame"),
    (0x28111dc8, '21462846', 'the choice of a buffer of the pool'),
    (0x28111de0, '28469847', "the headers' read"),
    (0x28111e88, '0dfb2b682146', "the end of the repair's header copy and what follows"),
    (0x28111f6c, '0024e9e7', 'its return of 0'),
)


def patch(l6ia_bytes, log=print):
    """The image with the fix in Entry 0."""
    e0 = kp.get_entry_swapped(l6ia_bytes, 0)
    for va, want, what in STOCK + JUMPS + ((*SOURCE[:2], "the repair's source"),):
        at = offset(e0, va, len(want) // 2)
        got = bytes(e0[at:at + len(want) // 2]).hex()
        if got != want:
            raise SystemExit(f'patch_floor_store_repair.py: {va:#x} ({what}) is not stock: {got}')
    code, sym = m4asm.assemble_module(SRC)
    out, base = add_code(bytes(e0), bytes(code))
    e0 = bytearray(out)
    for va, new in [(va, jump(base + sym[name])) for va, _, name in JUMPS] + [(SOURCE[0], bytes.fromhex(SOURCE[2]))]:
        at = offset(e0, va, len(new))
        e0[at:at + len(new)] = new
    log(f'[+] Helix Floor: a buffer for each open store file, no repair of one being written, {len(code)} B of M4 code at {base:#x}')
    return l6ia.rebuild_archive(l6ia_bytes, {0: bytes(e0)})[0]
