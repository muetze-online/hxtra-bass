#!/usr/bin/env python3
"""e2_compact.py - Entry 2 (the SHARC boot stream) in fewer words, loading the same memory.

usage: e2_compact.py <in .hxf | L6IA> <out .hxf | L6IA> [--donor stock.hxf]

Entry 2 fills a 512 KiB eMMC partition (tools/patch_amp.py inject_sharc_ldr_blocks checks it). Each DSP feature appends its
LDR blocks before FINAL_INIT; two kinds of word in them load nothing the stream could not say shorter:
  - registry rows a feature rewrites (patch_amp.wrap_primitive, tools/patch_autogain.py): 8 words and a 3-word header each,
    though an earlier INIT_L32 block already holds the row. Such a block's words go into the nearest earlier block that holds
    its whole range, when no block in between touches it, and the block goes.
  - runs of zeros in an INIT_L32 block (the NAM kernel's tables, the features' data): a run of RUN words or more becomes a
    ZERO_LDATA block (tag 1, no data words, as the stock stream zeroes its own data).
The loader only writes memory before FINAL_INIT (no block calls code), so a boot sees the same memory; the step checks that
over every block and stops otherwise. Run it before tools/patch_comp.py, which appends its own blocks and checks the size.
An image without such words comes out unchanged.
"""
import argparse
import struct

import patch_amp as pa

HEAD = 384                  # Entry 2's boot kernel, before the first LDR block
LIMIT = 0x80000             # its eMMC partition
ZERO_LDATA, INIT_L32 = 1, 4
RUN = 8                     # the shortest zero run worth a block of its own (a split costs two headers, 6 words)
DATA = {5: lambda c: ((c + 1) & ~1) * 3 // 2, 4: lambda c: c, 3: lambda c: (c + 1) // 2, 6: lambda c: c * 2,
        10: lambda c: c, 9: lambda c: c}        # data words of a block by tag (1, 2: zero fill, no data)


def blocks(e2_raw):
    """(Entry 2's words, its LDR blocks before FINAL_INIT as (tag, count, address, word offset of the data), FINAL_INIT's offset)."""
    w = struct.unpack('<%dI' % (len(e2_raw) // 4), e2_raw)
    i, out = HEAD, []
    while i + 3 <= len(w) and w[i] != 0:
        tag, cnt, addr = w[i:i + 3]
        out.append((tag, cnt, addr, i + 3))
        i += 3 + DATA.get(tag, lambda c: 0)(cnt)
    if i + 3 > len(w):
        raise SystemExit('Entry 2: no FINAL_INIT')
    return w, out, i


def memory(e2_raw):
    """What the LDR blocks leave in memory: {address: (kind, its data)}, the last write winning; ZERO_LDATA and INIT_L32
    both write 32-bit words."""
    w, bl, _ = blocks(e2_raw)
    mem = {}
    for tag, cnt, addr, at in bl:
        data = w[at:at + DATA.get(tag, lambda c: 0)(cnt)]
        for k in range(cnt):
            if tag == INIT_L32:
                v = 'L32', data[k]
            elif tag == ZERO_LDATA:
                v = 'L32', 0
            elif tag in (9, 10):
                v = tag, data[k]
            elif tag == 6:
                v = tag, tuple(data[2 * k:2 * k + 2])
            elif tag == 3:
                v = tag, (data[k // 2] >> (16 * (k % 2))) & 0xffff
            elif tag == 5:
                v = tag, tuple(data[3 * (k // 2):3 * (k // 2) + 3]), k % 2
            else:
                v = tag, 0                              # ZERO_L48
            mem[addr + k] = v
    return mem


def _fold(bl, data):
    """The blocks folded into an earlier one (their indices), data updated in place."""
    gone = set()
    for j, (tag, cnt, addr, _) in enumerate(bl):
        if tag != INIT_L32:
            continue
        for k in range(j - 1, -1, -1):
            if k in gone:
                continue
            t2, c2, a2, _ = bl[k]
            if a2 >= addr + cnt or addr >= a2 + c2:
                continue                                # elsewhere
            if t2 == INIT_L32 and a2 <= addr and addr + cnt <= a2 + c2:
                data[k][addr - a2:addr - a2 + cnt] = data[j]
                gone.add(j)
            break                                       # the nearest block on the range decides
    return gone


def _split(addr, data):
    """An INIT_L32 block's words as blocks, each zero run of RUN words or more a ZERO_LDATA block."""
    out, start, k = [], 0, 0
    while k < len(data):
        if data[k]:
            k += 1
            continue
        end = k
        while end < len(data) and not data[end]:
            end += 1
        if end - k >= RUN:
            if k > start:
                out.append([INIT_L32, k - start, addr + start] + data[start:k])
            out.append([ZERO_LDATA, end - k, addr + k])
            start = end
        k = end
    if start < len(data):
        out.append([INIT_L32, len(data) - start, addr + start] + data[start:])
    return out


def compact(e2_raw):
    """(Entry 2 compacted, blocks folded, zero runs made ZERO_LDATA)."""
    w, bl, final = blocks(e2_raw)
    data = {j: list(w[at:at + DATA.get(tag, lambda c: 0)(cnt)]) for j, (tag, cnt, addr, at) in enumerate(bl)}
    gone = _fold(bl, data)
    out, runs = list(w[:HEAD]), 0
    for j, (tag, cnt, addr, _) in enumerate(bl):
        if j in gone:
            continue
        if tag == INIT_L32:
            parts = _split(addr, data[j])
            runs += sum(p[0] == ZERO_LDATA for p in parts)
        else:
            parts = [[tag, cnt, addr] + data[j]]
        for p in parts:
            out += p
    if not gone and not runs:
        return e2_raw, 0, 0
    out += w[final:]
    new = struct.pack('<%dI' % len(out), *out)
    if memory(new) != memory(e2_raw):
        raise SystemExit('Entry 2: compacting changed what the loader leaves in memory')
    return new, len(gone), runs


def patch(l6ia_bytes, log=print):
    entries = pa.l6ia.parse(l6ia_bytes)
    e2 = l6ia_bytes[entries[2]['payload_off']: entries[2]['payload_off'] + entries[2]['payload_len']]
    new, folded, runs = compact(e2)
    log(f'[+] Entry 2: {folded} blocks folded into earlier ones, {runs} zero runs as ZERO_LDATA, {len(e2) - len(new)} bytes '
        f'saved; {len(new)} of {LIMIT} ({LIMIT - len(new)} free)')
    if new is e2:
        return l6ia_bytes
    out, _, _ = pa.l6ia.rebuild_archive(l6ia_bytes, {2: pa.l6ia.swap32(new)})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('input', help='.hxf or L6IA')
    ap.add_argument('output')
    ap.add_argument('--donor', help='Stock .hxf of the unit, when input is a raw L6IA and output a .hxf')
    a = ap.parse_args()
    data, is_hxf = pa.load_l6ia_from_any(a.input)
    pa.save_l6ia_to_any(patch(data), a.output, donor_hxf=a.input if is_hxf else a.donor)
    print(f'[+] Wrote {a.output}')


if __name__ == '__main__':
    main()
