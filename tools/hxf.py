#!/usr/bin/env python3
"""hxf.py - round-trip tool for Line 6 HX-series .hxf firmware files.

An .hxf file is an IFF container:

    FORM <size> L6FF
        HEAD <0x34>   version words, uncompressed size @16, MD5 of payload @20
        dinf <0x10>   data-info: {kind, 1, offset, length}   (one per region)
        dinf <0x10>
        data <n>      zlib stream (level 9)  ->  an L6IA image archive

Verified against HX_Stomp_v3.80.0: the decompressed payload's MD5 equals the
value stored in HEAD, and recompressing with zlib level 9 reproduces the data
chunk byte-for-byte, so `unpack` followed by `pack` is a bit-exact round trip.

Usage:
    hxf.py info    <in.hxf>
    hxf.py unpack  <in.hxf> <out.l6ia>        # decompress inner archive
    hxf.py pack    <in.l6ia> <out.hxf> [--donor in.hxf]
                                              # recompress + fix FORM size & MD5
"""
import struct, zlib, hashlib, sys, os

def _chunks(raw):
    assert raw[:4] == b'FORM' and raw[8:12] == b'L6FF', 'not an L6FF/.hxf file'
    pos, out = 12, []
    while pos < len(raw):
        cid = raw[pos:pos+4]
        sz  = struct.unpack('>I', raw[pos+4:pos+8])[0]
        out.append((cid, pos, sz, raw[pos+8:pos+8+sz]))
        pos += 8 + sz + (sz & 1)
    return out

def info(path):
    raw = open(path, 'rb').read()
    print(f"{path}: {len(raw)} bytes")
    for cid, pos, sz, body in _chunks(raw):
        extra = ''
        if cid == b'HEAD':
            usize = struct.unpack('>I', body[16:20])[0]
            extra = f" uncompressed={usize:#x} md5={body[20:36].hex()}"
        elif cid == b'dinf':
            k, one, off, ln = struct.unpack('>IIII', body[:16])
            extra = f" kind={k} off={off:#x} len={ln:#x}"
        elif cid == b'data':
            dec = zlib.decompress(body)
            extra = f" -> {len(dec):#x} bytes, md5={hashlib.md5(dec).hexdigest()}"
        print(f"  {cid.decode()} @{pos:#x} size={sz:#x}{extra}")

def payload_md5(path):
    """The MD5 of the image the .hxf at path holds, as its HEAD records it (pack writes it from the image it packs)."""
    head = [b for c, p, s, b in _chunks(open(path, 'rb').read()) if c == b'HEAD'][0]
    return head[20:36].hex()

def unpack(path, out):
    raw = open(path, 'rb').read()
    data = [b for c, p, s, b in _chunks(raw) if c == b'data'][0]
    dec = zlib.decompress(data)
    open(out, 'wb').write(dec)
    print(f"[+] wrote {len(dec)} bytes to {out} (md5 {hashlib.md5(dec).hexdigest()})")

def l6ia_end(payload):
    """The length of the L6IA archive payload starts with (its entries' headers and words); what follows is the trailer. 0 for none."""
    if payload[:4] != b'L6IA':
        return 0
    end = 0x18
    for _ in range(struct.unpack_from('>I', payload, 0x14)[0]):
        if end + 0x24 > len(payload):
            raise SystemExit(f'pack: a cut-off image: no entry header at {end:#x} of {len(payload):#x} bytes')
        end += 0x24 + 4 * struct.unpack_from('>I', payload, end + 0x10)[0]
    if end > len(payload):
        raise SystemExit(f'pack: a cut-off image: its entries end at {end:#x} of {len(payload):#x} bytes')
    return end

def compress(payload):
    """payload as a level 9 zlib stream. With HXTRA_PACKS naming a directory (the tests: tests/conftest.py) the streams stay there,
    under the hash of the payload and the zlib that made them, and the next pack of the same payload takes its stream from there
    once it has unpacked to that payload: level 9 takes 6 s for an image, unpacking 0.1 s."""
    packs = os.environ.get('HXTRA_PACKS')
    if not packs:
        return zlib.compress(payload, 9)
    path = os.path.join(packs, hashlib.sha256(f'zlib {zlib.ZLIB_RUNTIME_VERSION} level 9\0'.encode() + payload).hexdigest())
    try:
        with open(path, 'rb') as f:
            comp = f.read()
        if zlib.decompress(comp) == payload:
            os.utime(path)                      # tests/conftest.py removes the ones not used for longest
            return comp
    except (OSError, zlib.error):
        pass
    comp = zlib.compress(payload, 9)
    os.makedirs(packs, exist_ok=True)
    part = f'{path}.{os.getpid()}.part'
    with open(part, 'wb') as f:
        f.write(comp)
    os.replace(part, path)
    return comp

def pack(l6ia_path, out_path, donor=None):
    payload = open(l6ia_path, 'rb').read()
    end = l6ia_end(payload)
    comp = compress(payload)
    md5 = hashlib.md5(payload).digest()
    # Reuse donor's HEAD/dinf metadata, patching size + md5 + dinf offsets if L6IA length changed; else synthesize.
    if donor:
        chunks = _chunks(open(donor, 'rb').read())
        head = bytearray([b for c, p, s, b in chunks if c == b'HEAD'][0])
        struct.pack_into('>I', head, 16, len(payload))   # uncompressed size
        head[20:36] = md5
        raw_dinfs = [bytearray(b) for c, p, s, b in chunks if c == b'dinf']
        if len(raw_dinfs) == 2 and payload[:4] == b'L6IA':
            # dinf[0] is L6IA archive (kind=0, off=0, len=l6ia_end); dinf[1] is P36Updater trailer (kind=5, off=l6ia_end, len=trailer_len)
            _, _, _, old_trailer_len = struct.unpack('>IIII', raw_dinfs[1][:16])
            if len(payload) - end != old_trailer_len:
                raise SystemExit(f"pack: {len(payload) - end:#x} bytes follow the archive, the donor's trailer is {old_trailer_len:#x}: "
                                 "a cut-off image, or one of another unit")
            # Only offset and length move; kind and the word after it stay the donor's.
            struct.pack_into('>II', raw_dinfs[0], 8, 0, end)
            struct.pack_into('>II', raw_dinfs[1], 8, end, old_trailer_len)
        dinfs = [bytes(d) for d in raw_dinfs]
    else:
        # HEAD names the product (word 0x1E: 0x0006 Stomp, 0x000b XL), so it
        # must come from the stock file of the unit it is for.
        raise SystemExit("pack needs --donor: the stock .hxf of the same unit")
    body = bytearray(b'L6FF')
    for cid, data in [(b'HEAD', bytes(head)), *[(b'dinf', d) for d in dinfs], (b'data', comp)]:
        body += cid + struct.pack('>I', len(data)) + data
        if len(data) & 1: body += b'\x00'
    out = b'FORM' + struct.pack('>I', len(body)) + bytes(body)
    part = f'{out_path}.{os.getpid()}.part'
    try:
        with open(part, 'wb') as f:
            f.write(out)
        os.replace(part, out_path)              # a pack that breaks off leaves nothing under the name of an .hxf
    finally:
        if os.path.exists(part):
            os.remove(part)
    print(f"[+] wrote {out_path}: {len(out)} bytes, payload md5 {md5.hex()}")

if __name__ == '__main__':
    a = sys.argv
    if len(a) < 3: print(__doc__); sys.exit(1)
    if a[1] == 'info':   info(a[2])
    elif a[1] == 'unpack': unpack(a[2], a[3])
    elif a[1] == 'pack':
        donor = a[a.index('--donor')+1] if '--donor' in a else None
        pack(a[2], a[3], donor)
    else: print(__doc__); sys.exit(1)
