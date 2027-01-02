#!/usr/bin/env python3
"""patch_usb_fix.py - two faults of the stock firmware's USB, fixed (in every build: build.py, web/firmware-worker.js,
tools/floor_overlay.py; HX Stomp, HX Stomp XL and Helix Floor).

    patch_usb_fix.py <in .hxf|.l6ia> <out .hxf|.l6ia> [--donor <stock .hxf>]

Both are in the audio core's program, the segment of Entry 0 at 0x20000000 (a Cortex-M0: USB and I2S):
  The stall  USB stops for about 5 s while an editor is connected. The USB interrupt reports a control request again when another
             USB interrupt comes before the control task has read it. The task answers twice, and waits for the second answer to be
             fetched, which nobody does. Fix: a request counts only while the controller still holds it (ENDPTSETUPSTAT bit 0),
             in the request reader, rewritten in its place, and in the two checks for "one more request".
  The click  USB playback clicks while an editor is connected. The I2S interrupt has one word's time (2.6 us) before the hardware
             sends a word of its own, and the USB interrupt keeps it out for longer. Fix: two words more in the queue (7.8 us), and
             the USB interrupt lets it in between two packets: 44 bytes in an empty stretch, four calls to them.
Entry 0 keeps its size; no DSP memory is used. Each place must hold stock's bytes or the fix's, or the step refuses.

Found, fixed and measured on a Helix Floor by einkahumor: HX Unbound Floor pull request 143 and the branch hx-unbound-for-all
(helix-floor/models/usb_fix.py, GPL-3.0), whose bytes these are; wisemandenny/hxtra issue 535 is the same fault on the HX Stomp.
tests/test_usb_fix.py runs the audio core's code of all three units in an emulator, stock and fixed.
"""
import argparse
import hashlib
import struct

import kit_patch_amp as kp
import l6ia
import partition_guard

M0 = 0x20000000


def h(*halfwords):
    return struct.pack(f'<{len(halfwords)}H', *halfwords)


def reader(usb, end, flag, clear):
    """The request reader (r0: the controller's state, r2: where the 8 bytes go) and, behind it, `pending`: r3 and Z say whether one
    more request waits; r0 stays. usb, end: the two literal loads, which depend on the length; flag: r3 = the task's flag;
    clear: the flag = r3."""
    return h(
        0xB530,             # push {r4, r5, lr}
        usb,                # ldr r4, =USB
        0x6EE3,             # ldr r3, [r4, #0x6c]       ENDPTSETUPSTAT
        0x07DD,             # lsls r5, r3, #31          a request waiting on endpoint 0?
        0xD015,             # beq none
        0x66E3,             # str r3, [r4, #0x6c]       from here on as stock: clear it, wait until it is clear
        0x6EE3,             # clear: ldr r3, [r4, #0x6c]
        0x2B00,             # cmp r3, #0
        0xD1FC,             # bne clear
        0x21A6, 0x0049,     # movs r1, #0xa6; lsls r1, r1, #1
        0x5840,             # ldr r0, [r0, r1]          the queue heads (+0x14c); endpoint 0's
        0x2580, 0x01AD,     # movs r5, #0x80; lsls r5, r5, #6       the tripwire (0x2000): goes off when a new request comes
        0x6823,             # copy: ldr r3, [r4]
        0x432B,             # orrs r3, r5
        0x6023,             # str r3, [r4]
        0x6A83, 0x6013,     # ldr r3, [r0, #0x28]; str r3, [r2]
        0x6AC3, 0x6053,     # ldr r3, [r0, #0x2c]; str r3, [r2, #4]
        0x6823,             # ldr r3, [r4]
        0x422B,             # tst r3, r5
        0xD0F5,             # beq copy
        0x43AB,             # bics r3, r5
        0x6023,             # str r3, [r4]
        0xBD30,             # pop {r4, r5, pc}
        0xBC30,             # none: pop {r4, r5}        nothing to read: answer nothing
        0xB001,             # add sp, #4                (the return address)
        end,                # ldr r3, =the task's end   ("one more?", wait for the next event)
        0x4718,             # bx r3
        *flag,              # pending: ldrb r3, [flag]
        0x2B00,             # cmp r3, #0
        0xD004 + len(clear) - 1,        # beq out
        0x4902 + len(clear) - 1,        # ldr r1, =USB
        0x6EC9,             # ldr r1, [r1, #0x6c]
        0x2301,             # movs r3, #1
        0x400B,             # ands r3, r1
        *clear,             # strb r3, [flag]           a second report of a request already read is dropped
        0x4770)             # out: bx lr


PENDING = 0x3E              # its place in the reader
USB = 0x40006140            # USB0 USBCMD
NOP = h(0x46C0)

# the click's three pieces; what each replaces at its call is in it
LET_IN = h(0xB662, 0xF3BF, 0x8F6F, 0xB672)                              # cpsie i; isb; cpsid i: what waits with a higher priority runs
DONE = h(0x005B, 0x50D1) + LET_IN + h(0x4770)                           # lsls r3, r3, #1; str r1, [r2, r3] (stock's); bx lr
AGAIN = LET_IN + h(0x22A2, 0x23A4, 0x4770)                              # movs r2, #0xa2; movs r3, #0xa4 (stock's); bx lr
MARK = h(0x2000, 0x1F3B, 0x6018, 0x6018, 0x6018,                        # movs r0, #0; subs r3, r7, #4 (I2S TXFIFO); 3 x str r0, [r3]
         0x6162, 0x68E3, 0x4770)                                        # str r2, [r4, #0x14]; ldr r3, [r4, #0xc] (stock's); bx lr

FLOOR = dict(read=0x2000137C, size=100, sha='decf7f5561cf24c9', end=0x200019E2, checks=(0x200019BA, 0x200019EC),
             flag=h(0x782B, 0x2B00),                                    # ldrb r3, [r5]; cmp r3, #0
             body=reader(0x4C13, 0x4B06, (0x782B,), (0x702B,)),
             code=0x20000140, done=(0x20001696, 0x20001700), again=0x200015B4, mark=0x20004716)
STOMP = dict(read=0x200029A8, size=96, sha='4593a32d6eb2cfab', end=0x20001404, checks=(0x200013D4, 0x2000140E),  # the XL's too
             flag=h(0x465B, 0x781B),                                    # mov r3, fp; ldrb r3, [r3]  (cmp follows)
             body=reader(0x4C14, 0x4B07, (0x465B, 0x781B), (0x4659, 0x700B)),
             code=0x20005BC0, done=(0x20002CBA, 0x20002D0C), again=0x20002BDA, mark=0x20000BF2)
CORES = {0x4248: FLOOR, 0x4246: STOMP, 0x4253: STOMP}                   # by the USB product ID


def bl(at, to):
    off = to - (at + 4)
    s, i1, i2 = off >> 24 & 1, off >> 23 & 1, off >> 22 & 1
    return h(0xF000 | s << 10 | off >> 12 & 0x3FF, 0xD000 | (1 ^ i1 ^ s) << 13 | (1 ^ i2 ^ s) << 11 | off >> 1 & 0x7FF)


def stall_places(c):
    """[(address, new bytes, stock's bytes or the start of their sha256)]"""
    body = c['body'] + NOP * (len(c['body']) // 2 % 2) + struct.pack('<2I', USB, c['end'] | 1)
    body += NOP * ((c['size'] - len(body)) // 2)
    return [(c['read'], body, c['sha'])] + [(at, bl(at, c['read'] + PENDING), c['flag']) for at in c['checks']]


def click_places(c):
    done, again = c['code'], c['code'] + len(DONE)
    mark, code = again + len(AGAIN), DONE + AGAIN + MARK
    return [(c['code'], code, bytes(len(code))),
            *((at, bl(at, done), h(0x005B, 0x50D1)) for at in c['done']),           # USB interrupt: a packet from or to the computer
            (c['again'], bl(c['again'], again), h(0x22A2, 0x23A4)),                 # "any more work?"
            (c['mark'], bl(c['mark'], mark), h(0x68E3, 0x6162))]                    # I2S interrupt: the first frame mark


def core(e0):
    """(offset in Entry 0, length) of the audio core's program."""
    return next((at, n) for at, n, dst in partition_guard._segments(e0) if dst == M0)


def places_of(e0):
    at, n = core(e0)
    head = bytes.fromhex('12010002ef020140410e')                                    # the USB device descriptor up to Line 6's vendor ID
    d = e0.find(head, at, at + n)
    product = struct.unpack_from('<H', e0, d + len(head))[0] if d >= 0 else 0
    if product not in CORES:
        raise SystemExit(f'patch_usb_fix: no HX Stomp, HX Stomp XL or Helix Floor 3.80.0 (USB product {product:#x})')
    return CORES[product]


def patch_entry0(e0, stall=True, click=True):
    """(Entry 0 with the fixes, how many places changed)"""
    c, (start, _), out, count = places_of(e0), core(e0), bytearray(e0), 0
    for at, new, was in (stall_places(c) if stall else []) + (click_places(c) if click else []):
        o = start + at - M0
        now = bytes(out[o:o + len(new)])
        if now == new:
            continue
        if not (hashlib.sha256(now).hexdigest().startswith(was) if isinstance(was, str) else now == was):
            raise SystemExit(f'patch_usb_fix: {at:#x} (audio core) is neither stock nor fixed: {now[:16].hex()}')
        out[o:o + len(new)] = new
        count += 1
    return bytes(l6ia.fix_internal_crcs(bytes(out))), count


def patch(l6ia_bytes, log=print):
    e0, count = patch_entry0(bytes(kp.get_entry_swapped(l6ia_bytes, 0)))
    log(f'[+] USB stall and click: {count} places in the audio core changed' if count else '[+] USB stall and click: fixed already')
    return l6ia.rebuild_archive(l6ia_bytes, {0: e0})[0]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('input', help='.hxf or L6IA')
    ap.add_argument('output')
    ap.add_argument('--donor', help='Stock .hxf of the unit, when input is a raw L6IA and output a .hxf')
    a = ap.parse_args()
    data, is_hxf = kp.load_l6ia_from_any(a.input)
    kp.save_l6ia_to_any(patch(data), a.output, donor_hxf=a.input if is_hxf else a.donor)
    print(f'[+] Wrote {a.output}')


if __name__ == '__main__':
    main()
