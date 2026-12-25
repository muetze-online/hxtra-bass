"""What the tests share instead of making it again is made anew when anything it depends on changes: hxf.compress's packed images,
and the assembled modules and pictures of tests/conftest.py."""
import os
import zlib

import pytest

import hxf
import m4asm
from m4emu import CLANG


@pytest.fixture
def packs(tmp_path, monkeypatch):
    """A directory for packed images, and the payloads level 9 really ran for."""
    monkeypatch.setenv("HXTRA_PACKS", str(tmp_path / "packs"))
    ran, real = [], zlib.compress
    monkeypatch.setattr(hxf.zlib, "compress", lambda data, level: ran.append(data) or real(data, level))
    return tmp_path / "packs", ran


def test_a_pack_is_reused_for_the_same_payload_only(packs):
    d, ran = packs
    a = os.urandom(3000) + bytes(9000)
    first = hxf.compress(a)
    assert zlib.decompress(first) == a and hxf.compress(a) == first and ran == [a]
    b = a[:-1] + b"\1"
    assert zlib.decompress(hxf.compress(b)) == b and ran == [a, b]
    assert len(list(d.iterdir())) == 2                      # nothing half written is left


def test_a_damaged_pack_is_made_again(packs):
    d, ran = packs
    a, b = b"one" * 500, b"two" * 500
    good = hxf.compress(a)
    path, = d.iterdir()
    for bad in (b"", good[:-9], hxf.compress(b)):           # empty, cut off, another payload's
        path.write_bytes(bad)
        assert hxf.compress(a) == good == path.read_bytes()
    assert ran.count(a) == 4


def test_another_zlib_packs_again(packs, monkeypatch):
    _, ran = packs
    hxf.compress(b"image")
    monkeypatch.setattr(hxf.zlib, "ZLIB_RUNTIME_VERSION", "9.9")
    hxf.compress(b"image")
    assert ran == [b"image"] * 2


def test_without_the_directory_every_pack_runs(packs, monkeypatch):
    _, ran = packs
    monkeypatch.setenv("HXTRA_PACKS", "")
    hxf.compress(b"image")
    hxf.compress(b"image")
    assert ran == [b"image"] * 2


@CLANG
def test_a_module_is_assembled_again_when_a_source_changes(tmp_path, monkeypatch):
    runs, real = [], m4asm.subprocess.run
    monkeypatch.setattr(m4asm.subprocess, "run", lambda *a, **kw: runs.append(a) or real(*a, **kw))
    src, beside, inc = tmp_path / "m.s", tmp_path / "beside.inc", tmp_path / "gen"
    inc.mkdir()
    src.write_text('.syntax unified\n.thumb\n.include "beside.inc"\n.include "made.inc"\nstart: movs r0, #A\nmovs r1, #B\n')
    beside.write_text(".equ A, 1\n")
    (inc / "made.inc").write_text(".equ B, 2\n")

    def code():
        text, symbols = m4asm.assemble_module(str(src), include=(str(inc),))
        assert symbols == {"start": 0}
        symbols["start"] = 99                               # the caller's own copy
        return text.hex()
    assert code() == code() == "01200221" and len(runs) == 1
    beside.write_text(".equ A, 3\n")                        # in the source's own directory
    assert code() == "03200221"
    (inc / "made.inc").write_text(".equ B, 4\n")            # in an include directory
    assert code() == "03200421"
    src.write_text(src.read_text().replace("r1", "r2"))
    assert code() == code() == "03200422" and len(runs) == 4


def test_a_picture_is_drawn_again_for_other_rows_or_bounds():
    import splash_hxtra
    rows = [[(y, y, y)] * 320 for y in [20] * 160 + [250] * 6 + [20] * 15]
    first = splash_hxtra.relabel(rows)
    want = [list(r) for r in first]
    first[0][0] = None                                      # the caller's own copy
    assert splash_hxtra.relabel(rows) == want
    assert splash_hxtra.relabel(rows, space=40) != want
    rows[0][5] = (1, 2, 3)
    assert splash_hxtra.relabel(rows)[0][5] == (1, 2, 3)
