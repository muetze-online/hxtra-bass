#!/usr/bin/env python3
"""Tuner Trails also when path 1 feeds path 2 (env NAM_TUNER_TRAILS=1). Issue #84.

Stock: opening the tuner (0x280dfcxx, tunerInspView / appDspTuner) reads Global Setting 133 (Tuner > Trails) into its
[sp,#0xc] (0x280dfd2c..0x280dfd30) and, for DSP 0 then DSP 1, always calls 0x281474e0(ctx, dsp, 1) (0x280dfd3e: mute the
DSP's input, let its blocks ring out), then, when Trails is off, also 0x28147590(ctx, dsp, 1) (0x280dfe2a: mute
everything). That works while the signal stays on one DSP. When path 1's
output goes to path 2, DSP 1's input *is* path 1's output, trails and all, so muting DSP 1's input cuts the trails anyway
(measured on a Floor: complete silence on tuner open with Trails on, a stereo preset and a one-reverb preset routed to
Path 2A alike).

The fix: the first 8 bytes of 0x281474e0 jump to a wrapper that returns 0 without muting when all of these hold, and
otherwise replays the 8 bytes and goes on:
  - dsp == 1 and the caller is the tuner's open (lr 0x280dfd43; the routine's six other callers are left alone),
  - the caller's Trails value is not 0 ([sp,#0x14] after the wrapper's push {r4,r5}: with Trails off every call runs as
    stock, so DSP 1 still gets both mutes),
  - the DSP manager pointer *(0x284e5758) is not 0 (checked before it is used),
  - path 1's output A or B goes to path 2 (destination 2 Path 2A, 3 Path 2B, 4 Path 2A+B),
  - both of path 2's own inputs are None, so nothing new can come in there (the guitar stays muted, as the tuner's mute
    setting asks; DSP 0's input mute still runs).
The routing is read where the stock keeps it, the per-DSP state *(*(0x284e5758) + 0x505c) + dsp * 0xb424 (the table
0x281474e0 itself indexes): input A source +0x2d, input B source +0x17d, output A destination +0x2cd, output B
destination +0x41d (found by RAM diffs on the unit while the edit buffer's routing changed). The wrapper is position
independent (PC-relative literals only) and must sit on a word boundary.

Live-tested in RAM on a Floor (2026-12-19): the stereo preset and a one-reverb preset routed to Path 2A keep their trails
with notes played while tuning muted; with an input on path 2B, or the guitar straight into path 2A, the stock mute
runs. (That trial ran the first, 92-byte wrapper, with Trails on; the Trails and null checks came after review and are
emulator-tested only.)
"""
import os
import struct
import sys

ENABLED = os.environ.get("NAM_TUNER_TRAILS") == "1"

SITE = 0x281474E0                                    # the Trails-on input mute (ctx, dsp, 1)
STOCK = bytes.fromhex("f0b583b004460f46")            # push {r4-r7,lr}; sub sp,#12; mov r4,r0; mov r7,r1
TUNER_RET = 0x280DFD43                               # lr after the tuner's bl 0x281474e0 at 0x280dfd3e
DSPMGR = 0x284E5758                                  # *: the DSP manager; +0x505c the per-DSP state table
IN_A, IN_B, OUT_A, OUT_B, STRIDE = 0x2D, 0x17D, 0x2CD, 0x41D, 0xB424
TO_PATH2 = (2, 3, 4)                                 # output destinations Path 2A, Path 2B, Path 2A+B

TRAILS_SP = 0x14                                     # the caller's [sp,#0xc] (Trails) after the wrapper's push {r4,r5}

# The wrapper (100 bytes), assembled from:
#     cmp r1,#1; bne orig; push {r4,r5}; ldr r4,=TUNER_RET; cmp lr,r4; bne pop_orig
#     ldr r5,[sp,#TRAILS_SP]; cbz r5,pop_orig                                        @ Trails off: stock
#     ldr r4,=DSPMGR; ldr r4,[r4]; cbz r4,pop_orig; add.w r4,r4,#0x5000; ldr r4,[r4,#0x5c]   @ DSP 0's state
#     ldrb.w r5,[r4,#OUT_A]; subs r5,#2; cmp r5,#2; bls feeds
#     ldrb.w r5,[r4,#OUT_B]; subs r5,#2; cmp r5,#2; bhi pop_orig
# feeds: movw r5,#STRIDE; add r4,r5                                                  @ DSP 1's state
#     ldrb.w r5,[r4,#IN_A]; cbnz r5,pop_orig; ldrb.w r5,[r4,#IN_B]; cbnz r5,pop_orig
#     pop {r4,r5}; movs r0,#0; bx lr
# pop_orig: pop {r4,r5}
# orig: push {r4-r7,lr}; sub sp,#12; mov r4,r0; mov r7,r1; (align) ldr.w pc,[pc,#0]; .word SITE+8|1
#     literals: TUNER_RET, DSPMGR
CODE = bytes.fromhex(
    "012922d130b4154ca6451dd1059dddb1134c2468c4b104f5a044e46d94f8cd52"
    "023d022d04d994f81d54023d022d0bd84bf224452c4494f82d502db994f87d51"
    "15b930bc0020704730bcf0b583b004460f4600bfdff800f0e974142843fd0d28"
    "58574e28")
assert len(CODE) == 100
assert CODE[0x0C:0x0E] == bytes.fromhex("059d")                    # ldr r5,[sp,#0x14]: TRAILS_SP
assert CODE[0x4A:0x52] == STOCK                                   # the replayed 8 bytes
assert struct.unpack_from("<I", CODE, 0x58)[0] == SITE + 8 | 1    # where it rejoins
assert struct.unpack_from("<2I", CODE, 0x5C) == (TUNER_RET, DSPMGR)


def site_patch(wrap):
    """The 8 bytes at SITE: ldr.w pc,[pc,#0]; .word wrap|1 (SITE is word aligned: the literal is at SITE+4)."""
    assert wrap % 4 == 0
    return struct.pack("<HHI", 0xF8DF, 0xF000, wrap | 1)


def apply(im, wrap):
    """Write the jump at SITE into image `im` (rd/wr; the build puts CODE at `wrap`); refuses when SITE is not stock."""
    got = im.rd(SITE, len(STOCK))
    assert got == STOCK, f"tuner trails site {SITE:#x} is not stock: {got.hex()}"
    im.wr(SITE, site_patch(wrap))
    return f"tuner trails fix: wrapper {wrap:#x} ({len(CODE)} B), site {SITE:#x}"


def main():
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    for i in Cs(CS_ARCH_ARM, CS_MODE_THUMB).disasm(CODE[:0x4C], 0):
        print("  %#04x %s %s" % (i.address, i.mnemonic, i.op_str))
    print(len(CODE), "bytes")


if __name__ == "__main__":
    sys.exit(main())
