"""tools/mac/record_mac.swift, noise_mac.swift and play_mac.swift, compiled and run without a device: the sample
formats, the exit status of a gap, a short and an empty recording, and the two signals against the ones computed here."""
import os
import shutil
import subprocess
import sys

import numpy as np
import pytest

import hx_freqresp as fr

MAC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools", "mac")


def _build(tmp_path_factory, name):
    if sys.platform != "darwin" or not shutil.which("swiftc"):
        pytest.skip(name + " needs macOS and swiftc")
    d = tmp_path_factory.mktemp(name)
    r = subprocess.run(["swiftc", "-O", "-module-cache-path", str(d / "cache"), os.path.join(MAC, name + ".swift"), "-o", str(d / name)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return str(d / name)


def _record(recorder, tmp_path, plan, secs="0.1", fmt="int24"):
    wav = str(tmp_path / "a.wav")
    r = subprocess.run([recorder, "--fake", fmt, secs, wav, plan], capture_output=True, text=True)
    return r, wav


def test_the_recorder(tmp_path_factory, tmp_path):
    """One test, as each compiles the program anew."""
    recorder = _build(tmp_path_factory, "record_mac")
    want = ((2 * np.arange(4800)[:, None] + [0, 1]) % 200 - 100) / 128
    for fmt in ("int16", "int24", "int24low", "int24high", "int32", "float"):
        for planes in ("", "+planar"):
            r, wav = _record(recorder, tmp_path, "512,1024,3264", fmt=fmt + planes)
            assert r.returncode == 0, (fmt + planes, r.stderr)
            assert np.array_equal(np.fromfile(wav, "<f4", offset=44).reshape(-1, 2), want), fmt + planes
            x, rate = fr.hs.read_wav(wav)
            assert rate == 48000 and np.array_equal(x, want[:, 0])

    for plan, secs, status, frames in (
            ("4800", "0.1", 0, 4800), ("2400,g1,2400", "0.1", 0, 4800),
            ("2400,g2,2400", "0.1", 3, 4800), ("2400,g-512,2400", "0.1", 3, 4800),          # lost, repeated
            ("9600", "0.29", 0, 9600), ("9600", "0.35", 4, 9600), ("4800,g9,4800", "0.35", 4, 9600)):
        r, wav = _record(recorder, tmp_path, plan, secs)
        assert r.returncode == status and len(fr.hs.read_wav(wav)[0]) == frames, (plan, secs, r.stderr)

    os.remove(wav)
    r, wav = _record(recorder, tmp_path, "g100")
    assert r.returncode == 1 and "no audio" in r.stderr and not os.path.exists(wav)


def test_the_noise(tmp_path_factory, tmp_path):
    """Its noise is the one the tools compute; a level that clips or is no number is refused."""
    player, f = _build(tmp_path_factory, "noise_mac"), str(tmp_path / "n.f32")
    assert subprocess.run([player, "--file", f, "0.5", "-24"]).returncode == 0
    x = np.fromfile(f, "<f4").astype(float)
    assert len(x) == 24000 and np.max(np.abs(x - fr.noise(24000, -24.0))) < 1e-7
    os.remove(f)
    for level in ("-4", "loud"):
        r = subprocess.run([player, "--file", f, "0.1", level], capture_output=True)
        assert r.returncode == 2 and not os.path.exists(f)


def test_the_plucks(tmp_path_factory, tmp_path):
    """Two a second, a 110 Hz sawtooth that has decayed to 1/e after 0.25 s."""
    player, f = _build(tmp_path_factory, "play_mac"), str(tmp_path / "p.f32")
    assert subprocess.run([player, "--file", f, "1.25", "0.5"]).returncode == 0
    k = np.arange(60000) % 24000
    want = 0.5 * (2 * (k * 110 / 48000 % 1) - 1) * np.exp(-k / 12000)
    assert np.max(np.abs(np.fromfile(f, "<f4") - want)) < 1e-6
    os.remove(f)
    for level in ("1.5", "-0.1", "loud"):
        r = subprocess.run([player, "--file", f, "0.1", level], capture_output=True)
        assert r.returncode == 2 and not os.path.exists(f)
