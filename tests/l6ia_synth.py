"""A synthetic L6IA archive for tests that need no firmware: entries as tools/l6ia_verify.py reads them, all checksums right."""
import struct
import zlib

import numpy as np


def fletcher(body):
    """The entry header's two sums over the body's big-endian words, added up one by one: the definition, not the tools' shortcut."""
    a = b = 0
    for (w,) in struct.iter_unpack('>I', body):
        a = (a + w) & 0xffffffff
        b = (b + a) & 0xffffffff
    return a, b


def swap(b):
    return np.frombuffer(b, '>u4').astype('<u4').tobytes()


def entry(n, data, etype=6, plen=None):
    """Entry n with the payload data (as the unit's memory holds it, little-endian)."""
    sub = struct.pack('>4I', 0x56112603, 1, zlib.crc32(data), len(data) if plen is None else plen).ljust(0x200, b'\0')
    body = sub + swap(data)
    return struct.pack('>IIIIIII', n, 0x03800000, etype, 0, len(body) // 4, *fletcher(body)).ljust(0x24, b'\0') + body


def archive(entries, count=None):
    return (b'L6IA' + struct.pack('>I', 2)).ljust(0x14, b'\0') + struct.pack('>I', len(entries) if count is None else count) \
        + b''.join(entries)


def lpc(code=bytes(range(64)), size=None):
    """An LPC image (Entry 0's kind): magic, size, CRC-32 of what follows the 0x34-byte header, version."""
    size = 0x34 + len(code) if size is None else size
    return struct.pack('<4I', 0x230b0c5e, size, zlib.crc32(code), 2).ljust(0x34, b'\0') + code


def db(strings=b'HD2_Model\0\0\0', str_len=None, size=None):
    """A model database (Entry 3's and 5's kind): magic, version, size, where its strings are, their CRC-32 and length."""
    total = 0x200 + len(strings)
    return struct.pack('<6I', 0x4023245e, 1, total if size is None else size, 0x200, zlib.crc32(strings),
                       len(strings) if str_len is None else str_len).ljust(0x200, b'\0') + strings


def blobs(words=None):
    """A blob directory (Entry 4's kind), which holds its own length in words."""
    return struct.pack('<6I', 0x28267e5e, 1, 0, 0x40, 0x40, 0x10 if words is None else words).ljust(0x40, b'\0')
