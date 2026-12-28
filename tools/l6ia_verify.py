#!/usr/bin/env python3
"""Verify every integrity field inside an L6IA archive (HX .hxf payload).

usage: l6ia_verify.py <L6IA> [--e3-max N]   (--e3-max: Entry 3's payload may be N bytes at most)

Prints a line per entry, then ALL OK, or MISMATCH and exit code 1. It parses the archive itself, not through l6ia.py, which
writes the fields checked here."""
import sys, struct, zlib
import numpy as np

ROOT, EH, SH = 0x18, 0x24, 0x200        # the root header, an entry's header and its sub-header, in bytes


def fletcher_words(buf):                      # a += w ; b += a   (mod 2^32), BE words
    w = np.frombuffer(buf, dtype='>u4').astype(np.uint64)
    n = len(w)
    m = np.uint64(0xffffffff)                  # typed: a plain int fails on 32-bit numpy (Pyodide)
    a = int(w.sum() & m)
    b = int((w * np.arange(n, 0, -1, dtype=np.uint64) & m).sum() & m)
    return a, b


def verify(A, e3_max=None):
    """(a report line per entry, whether all is well) of the archive A."""
    be = lambda o: struct.unpack_from('>I', A, o)[0]
    if len(A) < ROOT or A[:4] != b'L6IA':
        return ['BAD header: not an L6IA archive'], False
    count = be(0x14)
    if not count:
        return ['BAD header: no entries'], False
    lines, off, ok = [], ROOT, True
    for n in range(count):
        if off + EH + SH > len(A):
            return lines + [f'[{n:2d}] BAD: cut off, {len(A):#x} bytes hold no header at {off:#x}'], False
        if A[off + 4:off + 8] != b'\x03\x80\x00\x00' or A[off + EH:off + EH + 4] != b'\x56\x11\x26\x03':
            return lines + [f'[{n:2d}] BAD: no entry header at {off:#x}'], False
        etype, words, h1, h2 = be(off + 8), be(off + 0x10), be(off + 0x14), be(off + 0x18)
        start, end = off + EH, off + EH + words * 4         # the body starts at the 0x56112603 word
        if words * 4 < SH or end > len(A):
            return lines + [f'[{n:2d}] BAD: cut off, its {words:#x} words end at {end:#x} of {len(A):#x} bytes'], False
        a, b = fletcher_words(A[start:end])
        crc_stored, plen = be(start + 8), be(start + 0xc)
        data = A[start + SH:end]
        swapped = np.frombuffer(data, dtype='>u4').astype('<u4').tobytes()
        sums, crc = (a, b) == (h1, h2), zlib.crc32(swapped) == crc_stored
        ok &= sums and crc
        line = f"[{n:2d}] type={etype} words={words:#x} fletcher={'OK ' if sums else 'BAD'} crc32={'OK ' if crc else 'BAD'}"
        if plen != len(data):
            line += f' payload length {plen:#x} BAD (its words hold {len(data):#x})'
            ok = False
        magic = struct.unpack_from('<I', swapped, 0)[0] if len(swapped) >= 0x34 else None
        if magic == 0x230b0c5e:     # LPC image header
            _, size, icrc, ver = struct.unpack_from('<4I', swapped, 0)
            good = 0x34 <= size <= len(swapped) and zlib.crc32(swapped[0x34:size]) == icrc
            line += f" image(size={size:#x}) crc32={'OK' if good else 'BAD'}"
            ok &= good
        elif magic == 0x4023245e and len(swapped) >= 0x200:  # Entry 3 / Entry 5 DB header
            _, ver, tsize, str_off, scrc, str_len = struct.unpack_from('<6I', swapped, 0)
            if str_off:
                good = (str_off + str_len <= len(swapped) and zlib.crc32(swapped[str_off:str_off + str_len]) == scrc
                        and tsize == len(swapped))
                line += f" db(size={tsize:#x}) str_crc32={'OK' if good else 'BAD'}"
                ok &= good
        elif magic == 0x28267e5e:   # Entry 4 Model & Composite Blob Directory
            _, ver, nblobs, dir_off, b0_off, twords = struct.unpack_from('<6I', swapped, 0)
            line += f" blobs(n={nblobs}, words={twords:#x}) size={'OK' if twords * 4 == len(swapped) else 'BAD'}"
            ok &= twords * 4 == len(swapped)
        if n == 3 and e3_max is not None:
            line += f" size {plen:#x} {'OK' if plen <= e3_max else f'TOO BIG (> {e3_max:#x})'}"
            ok &= plen <= e3_max
        lines.append(line)
        off = end
    if e3_max is not None and count < 4:
        return lines + ['BAD: --e3-max, but no Entry 3'], False
    return lines, bool(ok)


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    e3_max = int(sys.argv[sys.argv.index('--e3-max') + 1], 0) if '--e3-max' in sys.argv else None
    with open(sys.argv[1], 'rb') as f:
        lines, ok = verify(f.read(), e3_max)
    print('\n'.join(lines))
    print('ALL OK' if ok else 'MISMATCH')
    if not ok:
        sys.exit(1)


if __name__ == '__main__':
    main()
