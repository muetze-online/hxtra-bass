"""tools/hxf.py: the .hxf container, written as Line 6 Updater reads it (IFF: FORM L6FF, HEAD, two dinf, data)."""
import hashlib
import os
import struct
import zlib

import pytest

import hxf
from l6ia_synth import archive, entry

TRAILER = b'updater ' * 40


def chunk(cid, body):
    return cid + struct.pack(">I", len(body)) + body + b"\0" * (len(body) & 1)


def container(image, trailer):
    """A donor .hxf of image + trailer; HEAD and the dinf hold words of their own that pack must keep."""
    whole = image + trailer
    head = bytearray(range(0x34))
    head[16:36] = struct.pack(">I", len(whole)) + hashlib.md5(whole).digest()
    body = b"L6FF" + chunk(b"HEAD", bytes(head)) + chunk(b"dinf", struct.pack(">4I", 0, 1, 0, len(image))) \
        + chunk(b"dinf", struct.pack(">4I", 5, 1, len(image), len(trailer))) + chunk(b"data", zlib.compress(whole, 9))
    return b"FORM" + struct.pack(">I", len(body)) + body


@pytest.fixture
def files(tmp_path):
    """(pack(image bytes) -> the .hxf's bytes, the donor's image without its trailer)"""
    image = archive([entry(0, bytes(range(64)))])
    (tmp_path / "stock.hxf").write_bytes(container(image, TRAILER))

    def pack(data):
        (tmp_path / "in.l6ia").write_bytes(data)
        hxf.pack(str(tmp_path / "in.l6ia"), str(tmp_path / "out.hxf"), str(tmp_path / "stock.hxf"))
        return (tmp_path / "out.hxf").read_bytes()
    return pack, image


def test_payload_md5_is_the_packed_images(tmp_path):
    head = bytes(0x34)
    (tmp_path / "stock.hxf").write_bytes(b"FORM" + struct.pack(">I", 4 + 8 + len(head)) + b"L6FF" + b"HEAD"
                                         + struct.pack(">I", len(head)) + head)
    image = bytes(range(256)) * 64
    (tmp_path / "image.l6ia").write_bytes(image)
    hxf.pack(str(tmp_path / "image.l6ia"), str(tmp_path / "out.hxf"), str(tmp_path / "stock.hxf"))
    assert hxf.payload_md5(str(tmp_path / "out.hxf")) == hashlib.md5(image).hexdigest()


def test_unpack_and_pack_give_the_donor_back(tmp_path, files):
    pack, image = files
    hxf.unpack(str(tmp_path / "stock.hxf"), str(tmp_path / "whole"))
    assert (tmp_path / "whole").read_bytes() == image + TRAILER
    assert pack(image + TRAILER) == (tmp_path / "stock.hxf").read_bytes()


def test_a_grown_image_moves_the_trailer(files):
    pack, _ = files
    lengths = set()
    for size in range(4, 200, 4):           # data chunks of odd and even length
        grown = archive([entry(0, bytes(range(64))), entry(1, bytes(range(size)))])
        raw = pack(grown + TRAILER)
        assert struct.unpack(">I", raw[4:8])[0] == len(raw) - 8
        chunks = hxf._chunks(raw)
        assert [c[0] for c in chunks] == [b"HEAD", b"dinf", b"dinf", b"data"]
        head, first, second, data = (c[3] for c in chunks)
        want = bytearray(range(0x34))
        want[16:36] = struct.pack(">I", len(grown + TRAILER)) + hashlib.md5(grown + TRAILER).digest()
        assert head == bytes(want)
        assert struct.unpack(">4I", first) == (0, 1, 0, len(grown))
        assert struct.unpack(">4I", second) == (5, 1, len(grown), len(TRAILER))
        assert zlib.decompress(data) == grown + TRAILER
        lengths.add(len(data) & 1)
    assert lengths == {0, 1}


def test_a_cut_off_image_is_not_packed(tmp_path, files):
    pack, image = files
    for data in (image + TRAILER[:-1], image, image[:-4], image[:0x30], image + TRAILER + b"\0"):
        with pytest.raises(SystemExit, match="pack:"):
            pack(data)
        assert not (tmp_path / "out.hxf").exists()


def test_pack_needs_the_donor(tmp_path):
    (tmp_path / "in.l6ia").write_bytes(b"L6IA" + bytes(0x14))
    with pytest.raises(SystemExit, match="--donor"):
        hxf.pack(str(tmp_path / "in.l6ia"), str(tmp_path / "out.hxf"))


def test_a_pack_that_breaks_off_leaves_the_file_there_was(tmp_path, files, monkeypatch):
    pack, image = files
    (tmp_path / "out.hxf").write_bytes(b"before")

    def fail(*_):
        raise OSError("no space left")
    monkeypatch.setattr(hxf.os, "replace", fail)
    with pytest.raises(OSError, match="no space"):
        pack(image + TRAILER)
    assert (tmp_path / "out.hxf").read_bytes() == b"before"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["in.l6ia", "out.hxf", "stock.hxf"]


@pytest.mark.firmware
@pytest.mark.parametrize("var", ["HX_STOMP_HXF", "HX_STOMP_XL_HXF"])
def test_the_stock_file_round_trips(tmp_path, var):
    stock = os.environ.get(var)
    if not stock:
        pytest.skip(f"{var} is not set")
    if "zlib-ng" in zlib.ZLIB_RUNTIME_VERSION:
        pytest.skip("another zlib packs other bytes")
    hxf.unpack(stock, str(tmp_path / "whole"))
    hxf.pack(str(tmp_path / "whole"), str(tmp_path / "out.hxf"), stock)
    assert (tmp_path / "out.hxf").read_bytes() == open(stock, "rb").read()
