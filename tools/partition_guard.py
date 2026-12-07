#!/usr/bin/env python3
"""partition_guard.py - refuse an image whose entries do not fit their flash partitions (build.py runs it last).

Idea after hx-unbound-floor's helix-floor/floor/partition_guard.py (own code): the installer does not check an entry's
size, so a too large entry is written over the next partition (on the Helix Floor that once destroyed the owner's user
IRs). The rule is payload <= partition size for every entry, with the size taken from

  Floor     the partition table in Entry 0 (records {header sector, data sector, size in sectors} at 0x28116100..,
            indexed by 0x2811619c, firmware 3.80.0), read statically, so all ten entries are checked
  HX Stomp  kit_patch_amp's measured limits for Entries 0, 3 and 4, 0x400 sectors for Entry 2 (its 512 KiB DSP boot
            stream); the Stomp's table was not found in Entry 0 (no record with its sectors, 2026-12-07), so the other
            entries have no limit: one that grows past its size in the stock firmware (--stock) is listed with [!],
            and not refused, as the build grows Entries 7 and 8 (fonts, images) on purpose and releases run on units

Not a limit of this guard: Entry 4 > 0xe906d4 once hung a Stomp; that was a build bug (Megaphone's composite list,
docs/resource-limits.md), the M4 never reads Entry 4's length. Entry 3's stricter "known to load" size stays with
l6ia_verify (build.py's E3_MAX). The Entry 2 budget per DSP feature (upstream #251) is a different check: it counts what
a feature costs, this one what the finished image holds.

usage: partition_guard.py <image> [--stock <stock.hxf>]    exit 1 and a PARTITION GUARD line when an entry is too big
Checked 2026-12-07: stock Stomp and Floor pass; the full build passes (Entries 7 and 8 [!] past stock); tests/test_partition_guard.py grows an entry
by one byte past each limit and expects the refusal (a Gegenprobe for Entries 0, 3, 4 and, on the Floor, 5).
Gap: a limit that is too generous (Entry 2 on the Stomp is the one unmeasured: 0x400 sectors is the Floor's value)
passes silently."""
import argparse
import struct
import sys

import kit_patch_amp as kp

FLOOR_INDEX = 0x2811619C          # {entry index, name, record address} x 16, firmware 3.80.0
STOMP_LIMITS = {0: kp.E0_MAX, 2: 0x400 * 512, 3: kp.E3_MAX, 4: kp.E4_MAX}


def _segments(e0):
    """[(file offset, length, address)] of Entry 0's segments."""
    out, off = [], 0x34
    for _ in range(struct.unpack_from('<I', e0, 16)[0]):
        n, dst, nxt = struct.unpack_from('<3I', e0, off)
        out.append((off + 12, n, dst))
        off = nxt
    return out


def _rd(e0, segs, addr, n):
    for p, ln, dst in segs:
        if dst <= addr and addr + n <= dst + ln:
            return e0[p + addr - dst:p + addr - dst + n]
    return None


def floor_table(e0):
    """{entry: (data sector, size in sectors)} when Entry 0 carries the Floor's partition table, else None."""
    segs = _segments(e0)
    parts = {}
    for i in range(16):
        ix = _rd(e0, segs, FLOOR_INDEX + 12 * i, 12)
        if ix is None:
            return None
        idx, _name, rec = struct.unpack('<3I', ix)
        r = _rd(e0, segs, rec, 12)
        if idx != i or r is None:
            return parts or None
        hdr, data, size = struct.unpack('<3I', r)
        if data != hdr + 1:
            return None
        parts[i] = (data, size)
    return parts


def check(l6ia, stock=None):
    """(problems, lines) for an L6IA image (bytes); stock: the stock L6IA for entries without a known limit."""
    n_ent = len(kp.l6ia.parse(l6ia))
    table = floor_table(kp.get_entry_swapped(l6ia, 0))
    bad, lines = [], []
    for i in range(n_ent):
        n = len(kp.get_entry_swapped(l6ia, i))
        if table and i in table:
            lim, src = table[i][1] * 512, f'table, sector {table[i][0]:#x}'
        elif not table and i in STOMP_LIMITS:
            lim, src = STOMP_LIMITS[i], 'measured'
        elif stock is not None and not table:
            st = len(kp.get_entry_swapped(stock, i))
            lines.append(f'  Entry {i:2d}: {n:>10} B, stock {st} B' + (f'  [!] {n - st:+} B past stock, limit unknown'
                                                                       if n > st else ''))
            continue
        else:
            lines.append(f'  Entry {i:2d}: {n:>10} B, no limit known')
            continue
        lines.append(f'  Entry {i:2d}: {n:>10} B of {lim:>10} B ({src})')
        if n > lim:
            bad.append(f'Entry {i} is {n:#x} bytes, its partition holds {lim:#x} ({src}): the install would overwrite '
                       f'the next data')
    return bad, lines


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('image', help='.hxf or L6IA')
    ap.add_argument('--stock', help='the stock .hxf, for the Stomp entries without a measured limit')
    a = ap.parse_args()
    data, _ = kp.load_l6ia_from_any(a.image)
    stock = kp.load_l6ia_from_any(a.stock)[0] if a.stock else None
    bad, lines = check(data, stock)
    print('\n'.join(lines))
    if bad:
        sys.exit('PARTITION GUARD: ' + '; '.join(bad))
    print('[=] partition guard: every entry fits')


if __name__ == '__main__':
    main()
