"""tools/l6ia_verify.py, the last check of an image before build.py packs it: a broken archive must not pass. Synthetic archives
(tests/l6ia_synth.py), so it needs no firmware; the stock images must pass too."""
import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest

import l6ia_verify
from l6ia_synth import archive, blobs, db, entry, lpc

TOOL = Path(__file__).resolve().parent.parent / 'tools/l6ia_verify.py'
ENTRY3 = 3


def good():
    return [entry(0, lpc()), entry(1, bytes(32)), entry(2, bytes(range(128))), entry(3, db()), entry(4, blobs())]


def at(n):
    """The offset of entry n of archive(good())."""
    return 0x18 + sum(len(e) for e in good()[:n])


def run(tmp_path, data, *args):
    path = tmp_path / 'image.l6ia'
    path.write_bytes(data)
    r = subprocess.run([sys.executable, str(TOOL), str(path), *args], capture_output=True, text=True)
    assert not r.stderr, r.stderr            # a report, never a traceback
    return r.returncode, r.stdout


def refused(data, *words, e3_max=None):
    lines, ok = l6ia_verify.verify(bytes(data), e3_max)
    assert not ok and all(w in '\n'.join(lines) for w in words), lines


def test_a_good_archive_passes(tmp_path):
    code, text = run(tmp_path, archive(good()))
    assert code == 0 and text.splitlines()[-1] == 'ALL OK' and 'BAD' not in text and len(text.splitlines()) == 6


def test_a_trailer_may_follow(tmp_path):
    assert run(tmp_path, archive(good()) + b'updater' * 9)[0] == 0


@pytest.mark.parametrize('n', range(5))
def test_a_flipped_payload_bit_fails(tmp_path, n):
    data = bytearray(archive(good()))
    data[at(n) + 0x24 + 0x200 + 5] ^= 1
    code, text = run(tmp_path, bytes(data))
    assert code == 1 and text.splitlines()[-1] == 'MISMATCH' and 'ALL OK' not in text
    assert [k for k, line in enumerate(text.splitlines()) if 'BAD' in line] == [n]


@pytest.mark.parametrize('where, name', [(0x14, 'fletcher=BAD'), (0x18, 'fletcher=BAD'), (0x24 + 8, 'crc32=BAD')])
def test_a_wrong_checksum_fails(where, name):
    data = bytearray(archive(good()))
    data[at(1) + where] ^= 0x80
    refused(data, name)


def test_the_inner_image_and_string_checksums_count():
    # the entry's own sums are right, those inside its payload are not
    code = bytearray(lpc())
    code[0x40] ^= 1
    refused(archive([entry(0, bytes(code))]), 'image(', 'crc32=BAD')
    names = bytearray(db())
    names[0x201] ^= 1
    refused(archive([entry(0, bytes(names))]), 'str_crc32=BAD')
    refused(archive([entry(0, blobs(words=0x11))]), 'size=BAD')


def test_lengths_beyond_the_payload_fail():
    # a slice stops at the end of the data, so its CRC still matches: only the length tells
    refused(archive([entry(0, lpc(size=0x34 + 64 + 4))]), 'image(', 'crc32=BAD')
    refused(archive([entry(0, db(str_len=16))]), 'str_crc32=BAD')
    refused(archive([entry(0, db(size=0x204))]), 'str_crc32=BAD')
    refused(archive([entry(0, bytes(32), plen=28)]), 'payload length')


def test_a_cut_off_file_fails(tmp_path):
    data = archive(good())
    for keep in (0, 3, 0x17, 0x18, at(1), at(1) + 0x20, at(1) + 0x100, at(2) - 4, at(4) + 0x230, len(data) - 1):
        code, text = run(tmp_path, data[:keep])
        assert code == 1 and text.splitlines()[-1] == 'MISMATCH', hex(keep)


def test_a_wrong_header_fails():
    data = archive(good())
    refused(b'L6IB' + data[4:], 'not an L6IA')
    refused(archive([]), 'no entries')
    refused(archive(good(), count=6), '[ 5] BAD')               # one entry fewer than it says
    for where in (4, 0x24):                                     # an entry's version word, its sub-header's magic
        broken = bytearray(data)
        broken[at(2) + where] ^= 1
        refused(broken, '[ 2] BAD: no entry header')
    broken = bytearray(data)
    struct.pack_into('>I', broken, at(2) + 0x10, 0x7f)          # fewer words than the sub-header takes
    refused(broken, '[ 2] BAD')


def test_an_entry_3_over_its_limit_fails(tmp_path):
    size = len(db())
    assert run(tmp_path, archive(good()), '--e3-max', hex(size))[0] == 0
    code, text = run(tmp_path, archive(good()), '--e3-max', hex(size - 1))
    assert code == 1 and 'TOO BIG' in text.splitlines()[ENTRY3] and text.splitlines()[-1] == 'MISMATCH'
    refused(archive(good()[:3]), 'no Entry 3', e3_max=size)


@pytest.mark.firmware
@pytest.mark.parametrize('var', ['HX_STOMP_HXF', 'HX_STOMP_XL_HXF'])
def test_the_stock_images_pass(var):
    import patch_amp as pa
    if not os.environ.get(var):
        pytest.skip(f'{var} is not set')
    lines, ok = l6ia_verify.verify(bytes(pa.load_l6ia_from_any(os.environ[var])[0]))
    assert ok, lines
