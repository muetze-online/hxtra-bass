"""tools/hx_freqresp.py: the analysis on a synthetic recording, and the case files against the stock file."""
import glob
import os

import numpy as np
import pytest

import hx_freqresp as fr

RATE = 48000


def test_noise_is_the_xorshift_stream_at_its_level():
    x = fr.noise(RATE, -20.0)
    assert 20 * np.log10(np.sqrt(np.mean(x ** 2))) == pytest.approx(-20.0, abs=0.1)
    assert np.array_equal(x, fr.noise(RATE, -20.0))


def test_a_delayed_two_tap_filter_is_found_and_measured():
    # y = (x[n] + x[n-1]) / 2, recorded 1234 samples late: |H| = |cos(pi f / fs)|
    x = fr.noise(6 * RATE, -20.0)
    y = 0.5 * (x[1:] + x[:-1])[1234 - 1: 1234 - 1 + 4 * RATE]
    k, peak = fr.align(y, x)
    assert k == 1234 and peak > 20
    a = fr.analyse(y, RATE, -20.0)
    assert a["h"] is not None
    f = np.fft.rfftfreq(fr.NFFT, 1 / RATE)
    c, p = fr.bands(f, np.abs(a["h"]) ** 2)
    db = 10 * np.log10(p)
    want = 20 * np.log10(np.abs(np.cos(np.pi * c / RATE)))
    m = c <= 16000
    assert np.max(np.abs(db[m] - want[m])) < 0.1


def test_crossings_and_slopes_of_a_first_order_low_pass():
    c = 20 * 2 ** (np.arange(121) / 12)
    db = -10 * np.log10(1 + (c / 1000) ** 2)
    assert fr.crossings(c, db, -3.0103) == [pytest.approx(1000, rel=0.01)]
    lo, hi = fr.slopes(c, db)
    assert lo is None and hi == pytest.approx(-6.0, abs=0.3)


@pytest.mark.firmware
@pytest.mark.parametrize("path", sorted(glob.glob(os.path.join(os.path.dirname(fr.__file__), "freqresp", "*.json"))))
def test_case_files_fit_the_stock_models(path):
    if not os.environ.get("HX_STOMP_HXF"):
        pytest.skip("HX_STOMP_HXF is not set")
    ref, cases = fr.load_cases(path)                # exits on a wrong model, knob count or range
    assert cases[0]["name"] == ref and all("model_name" in c for c in cases)


def _recording(secs=4, lag=1234, level=-40.0):
    return fr.noise(int((secs + 1) * RATE), level)[lag:lag + int(secs * RATE)].copy()


def test_a_clean_take_has_no_faults():
    assert fr.take_faults(_recording(), RATE, -40.0) == []
    assert fr.take_faults(np.tanh(40 * _recording()), RATE, -40.0) == []             # a drive block
    assert fr.take_faults(np.zeros(4 * RATE), RATE, -40.0) == []                     # a block that is shut


@pytest.mark.parametrize("at", [0.3, 0.5, 0.77])
@pytest.mark.parametrize("lost", [1, 7, 512])
def test_lost_samples_are_a_jump(at, lost):
    y = _recording()
    k = int(at * len(y))
    assert fr.take_faults(np.delete(y, slice(k, k + lost)), RATE, -40.0) == [f"sample jump +{lost}"]


def test_a_muted_stretch_is_silence():
    y = _recording()
    y[50000:50064] = 0
    assert fr.take_faults(y, RATE, -40.0) == ["silence 1 x, longest 64 samples"]


def test_a_moving_delay_is_no_jump():
    y = _recording()
    n = np.arange(len(y) - 400)
    mod = np.interp(n + 200 + 150 * np.sin(2 * np.pi * 0.8 * n / RATE), np.arange(len(y)), y)
    assert not any(f.startswith("sample jump") for f in fr.take_faults(mod, RATE, -40.0))


def _fake_audio(monkeypatch, takes):
    """take() with no device: each recording is the next (samples, exit status) of `takes`."""
    left = list(takes)

    class Play:
        def __init__(self, *a, **k): pass
        def wait(self): pass

    def run(cmd, **k):
        y, status = left.pop(0)
        if y is not None:
            open(cmd[3], "wb").close()
            monkeypatch.setattr(fr, "read", lambda wav: (y, RATE))
        return fr.subprocess.CompletedProcess(cmd, status, "", "no input")

    monkeypatch.setattr(fr.subprocess, "Popen", Play)
    monkeypatch.setattr(fr.subprocess, "run", run)
    monkeypatch.setattr(fr.time, "sleep", lambda s: None)
    return left


def test_take_repeats_a_disturbed_take(monkeypatch, tmp_path):
    good = _recording()
    left = _fake_audio(monkeypatch, [(np.delete(good, 99000), 0), (good, 3), (good, 0), (good, 0)])
    assert fr.take(str(tmp_path / "a.wav"), 4, -40.0) == []
    assert len(left) == 1


def test_take_gives_up_after_three_and_says_so(monkeypatch, tmp_path, capsys):
    left = _fake_audio(monkeypatch, [(_recording(), 3)] * 4)
    assert fr.take(str(tmp_path / "a.wav"), 4, -40.0)
    assert len(left) == 1 and "KEPT" in capsys.readouterr().out


def test_take_repeats_a_gate_only_once(monkeypatch, tmp_path):
    y = _recording()
    y[50000:60000] = 0
    left = _fake_audio(monkeypatch, [(y, 0)] * 3)
    assert fr.take(str(tmp_path / "a.wav"), 4, -40.0)
    assert len(left) == 1


def test_take_never_leaves_an_older_recording(monkeypatch, tmp_path):
    (tmp_path / "a.wav").write_bytes(b"old")
    _fake_audio(monkeypatch, [(None, 1)])
    with pytest.raises(RuntimeError, match="no input"):
        fr.take(str(tmp_path / "a.wav"), 4, -40.0)
    assert not (tmp_path / "a.wav").exists()
