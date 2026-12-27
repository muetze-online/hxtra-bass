"""tools/hx_freqresp.py: the analysis on a synthetic recording, and the case files against the stock file."""
import csv
import glob
import json
import os
import sys

import numpy as np
import pytest

import fake_audio as fa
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


def test_a_take_of_zeros_is_not_clean():
    assert fr.take_faults(np.zeros(4 * RATE), RATE, -40.0) == ["silence throughout"]


@pytest.mark.parametrize("at", [0.3, 0.5, 0.77])
@pytest.mark.parametrize("lost", [1, 7, 512])
def test_lost_samples_are_a_jump(at, lost):
    y = _recording()
    k = int(at * len(y))
    assert fr.take_faults(np.delete(y, slice(k, k + lost)), RATE, -40.0) == [f"sample jump +{lost}"]


def _shifted(y, k, lost):
    """y with `lost` samples gone at k, or (negative) as many played twice."""
    assert k + lost < len(y)
    return np.delete(y, slice(k, k + lost)) if lost > 0 else np.insert(y, k, y[k:k - lost])


@pytest.mark.parametrize("at", [0.01, 0.05, 0.12, 0.17, 0.84, 0.9, 0.95, 0.99])
@pytest.mark.parametrize("lost", [1, 7, 512, -1, 20000])
def test_a_jump_near_an_end_is_found(at, lost):
    y = _shifted(_recording(9), int(at * 8 * RATE), lost)[:8 * RATE]
    faults = fr.take_faults(y, RATE, -40.0)
    assert len(faults) == 1 and ("jump" in faults[0] or "missing" in faults[0])


def test_a_jump_near_an_end_is_found_behind_a_filter():
    """A one-pole low pass at 1 kHz: a shift by one sample hardly lowers the correlation, it moves its peak."""
    k = np.exp(-2 * np.pi * 1000 / RATE * np.arange(400))
    y = np.convolve(_recording(8), k)[:8 * RATE]
    assert fr.take_faults(y, RATE, -40.0) == []
    for at in (0.05, 0.95):
        assert fr.take_faults(_shifted(y, int(at * len(y)), 1), RATE, -40.0)


@pytest.mark.parametrize("hz", [30, 100, 300])
def test_a_deep_low_pass_is_no_jump(hz):
    """The correlation's peak is so broad that short tiles put it a sample or two off by themselves."""
    k = np.exp(-2 * np.pi * hz / RATE * np.arange(24000))
    y = np.fft.irfft(np.fft.rfft(fr.noise(16 * RATE, -40.0), 1 << 20) * np.fft.rfft(k, 1 << 20), 1 << 20)
    for at in range(RATE // 2, 7 * RATE // 2, RATE // 2):
        assert fr.take_faults(y[at:at + 8 * RATE], RATE, -40.0) == []


def test_samples_lost_and_repeated_again_are_found():
    y = _recording(8)
    assert fr.take_faults(_shifted(_shifted(y, 180000, 7), 200000, -7), RATE, -40.0)


@pytest.mark.parametrize("part", [0.02, 0.05, 0.25, 0.4])
@pytest.mark.parametrize("end", [False, True])
@pytest.mark.parametrize("floor", [0.0, 1e-6])
def test_a_take_the_noise_does_not_fill_is_found(part, end, floor):
    """The player starts late or stops early: digital silence, or the unit's own noise floor."""
    y = _recording(8)
    n = int(part * len(y))
    s = slice(len(y) - n, None) if end else slice(0, n)
    y[s] = floor * np.random.default_rng(1).standard_normal(n)
    faults = fr.take_faults(y, RATE, -40.0)
    assert faults and not fr.own_silence(faults)


def test_a_gate_that_chops_the_noise_is_silence_only():
    y = _recording(8)
    for k in range(0, len(y), 24000):
        y[k + 9000:k + 24000] = 0
    faults = fr.take_faults(y, RATE, -40.0)
    assert fr.own_silence(faults)


def test_a_muted_stretch_is_silence():
    y = _recording()
    y[50000:50064] = 0
    assert fr.take_faults(y, RATE, -40.0) == ["silence 1 x, longest 64 samples"]


def test_a_moving_delay_is_no_jump():
    y = _recording()
    n = np.arange(len(y) - 400)
    mod = np.interp(n + 200 + 150 * np.sin(2 * np.pi * 0.8 * n / RATE), np.arange(len(y)), y)
    assert not any(f.startswith("sample jump") for f in fr.take_faults(mod, RATE, -40.0))



def test_take_repeats_a_disturbed_take(monkeypatch, tmp_path):
    good = _recording()
    audio = fa.install(monkeypatch, [(np.delete(good, 99000), 0), (good, 3), (good, 0), (good, 0)])
    assert fr.take(str(tmp_path / "a.wav"), 4, -40.0) == []
    assert audio.made == 3


def test_take_gives_up_after_three_and_says_so(monkeypatch, tmp_path, capsys):
    audio = fa.install(monkeypatch, [(_recording(), 3)])
    faults = fr.take(str(tmp_path / "a.wav"), 4, -40.0)
    assert faults and not fr.own_silence(faults)
    assert audio.made == 3 and "KEPT" in capsys.readouterr().out


def test_take_repeats_a_gate_only_once(monkeypatch, tmp_path):
    y = _recording()
    y[50000:60000] = 0
    audio = fa.install(monkeypatch, [(y, 0)])
    assert fr.own_silence(fr.take(str(tmp_path / "a.wav"), 4, -40.0))
    assert audio.made == 2


def test_take_does_not_excuse_silence_at_the_start(monkeypatch, tmp_path):
    y = _recording()
    y[:60000] = 0
    audio = fa.install(monkeypatch, [(y, 0)])
    faults = fr.take(str(tmp_path / "a.wav"), 4, -40.0)
    assert faults and not fr.own_silence(faults) and audio.made == 3


@pytest.mark.parametrize("status", [0, 4])
def test_a_short_take_is_a_fault(monkeypatch, tmp_path, status):
    fa.install(monkeypatch, [(_recording(3), status)])
    assert fr.take(str(tmp_path / "a.wav"), 4, -40.0) == ["short: 3.00 s of 4"]


@pytest.mark.parametrize("takes, said", [([(None, 1)], "record_mac"), ([(None, 0)], "record_mac"),
                                         ([(_recording(), 0, 1)], "noise_mac"), ([(np.zeros(0), 0)], "record_mac")])
def test_a_helper_that_fails_ends_the_take(monkeypatch, tmp_path, takes, said):
    (tmp_path / "a.wav").write_bytes(b"old")
    fa.install(monkeypatch, takes)
    with pytest.raises(RuntimeError, match=said):
        fr.take(str(tmp_path / "a.wav"), 4, -40.0)
    if takes[0][0] is None:
        assert not (tmp_path / "a.wav").exists()                     # never an older recording in its place


# --------------------------------------------------------------------------- main, on made-up recordings

DRY = {"name": "dry", "model": 260, "params": [0.0]}
SECS = 3


def _case_file(tmp_path, *more):
    (tmp_path / "cases.json").write_text(json.dumps({"cases": [DRY, *more]}))
    return str(tmp_path / "cases.json")


def _main(monkeypatch, tmp_path, *args):
    """main's exit status (0: it returned)."""
    monkeypatch.setattr(fr, "stock_hxf", lambda: None)
    monkeypatch.setattr(fr.os.path, "exists", lambda p, real=os.path.exists: True if str(p).endswith("_mac") else real(p))
    monkeypatch.setattr(sys, "argv", ["hx_freqresp.py", str(tmp_path / "cases.json"), str(tmp_path / "out"), "--secs", str(SECS), *args])
    try:
        fr.main()
    except SystemExit as e:
        return e.code
    return 0


def _table(tmp_path):
    rows = list(csv.reader(open(tmp_path / "out" / "response.csv")))
    return {h: np.array([float(r[k]) for r in rows[1:]]) for k, h in enumerate(rows[0])}


def _wavs(tmp_path, **takes):
    (tmp_path / "out").mkdir(exist_ok=True)
    for name, y in takes.items():
        fa.write_wav(str(tmp_path / "out" / f"{name}.wav"), y)


def test_main_divides_by_the_reference_and_takes_louder_out(monkeypatch, tmp_path):
    """The chain has 3 dB of its own; a two-tap filter 6 dB down; a case played 10 dB louder, once with the noise found
    (H1) and once with another noise in its place (the ratio of the power spectra)."""
    x, own = fr.noise(5 * RATE, -40.0), 10 ** (3 / 20)
    y = 0.25 * (x[1:] + x[:-1])[1233:1233 + SECS * RATE]
    other = np.random.default_rng(3).uniform(-1, 1, SECS * RATE) * np.sqrt(3) * 10 ** (-30 / 20)
    _case_file(tmp_path, {"name": "tap", "model": 1, "params": [0.5]},
               {"name": "lin", "model": 260, "params": [0.0], "louder": 10},
               {"name": "psd", "model": 260, "params": [0.0], "louder": 10})
    _wavs(tmp_path, dry=own * fa.noise_take(SECS), tap=own * y, lin=own * fa.noise_take(SECS, -30.0), psd=own * other)
    (tmp_path / "exp.csv").write_text("Hz,tap,tap|half,elsewhere\n10,-6.02,-7.02,0\n24000,-6.02,-7.02,0\n")
    assert _main(monkeypatch, tmp_path, "--reanalyse", "--expect", str(tmp_path / "exp.csv")) == 0
    t = _table(tmp_path)
    hz = t["Hz"]
    assert np.all(t["dry"] == 0)
    want = 20 * np.log10(0.5 * np.abs(np.cos(np.pi * hz / RATE)))
    assert np.max(np.abs(t["tap"] - want)[hz <= 16000]) < 0.1
    assert np.max(np.abs(t["lin"])) < 0.01
    # another noise at the same level: 0 dB. The mean of the bins' ratios would lie 0.35 dB above for these 3 s
    assert abs(np.mean(t["psd"][hz > 1000])) < 0.1
    assert list(t) == ["Hz", "dry", "tap", "lin", "psd", "tap~exp", "tap~exp|half"]
    assert np.all(t["tap~exp"] == -6.02) and np.all(t["tap~exp|half"] == -7.02)
    s = (tmp_path / "out" / "summary.txt").read_text()
    assert "lin  [H1" in s and "psd  [PSD ratio" in s
    assert "linear part only" not in s
    dev = np.max(np.abs(t["tap"] + 6.02)[(hz >= 30) & (hz <= 16000)])
    assert f"largest deviation measured - expected: {dev:.2f} dB" in s


def test_power_ratio_divides_the_bands_not_the_bins():
    f = np.fft.rfftfreq(fr.NFFT, 1 / RATE)
    rng = np.random.default_rng(8)
    d = []
    for _ in range(12):
        a, b = (fr.welch(rng.standard_normal(3 * RATE))[0] for _ in range(2))
        c, p = fr.power_ratio(f, a * 10, b, 10.0)
        bins = fr.bands(f, a / b)[1]
        d.append([10 * np.log10(v[c > 1000]).mean() for v in (p, bins)])
    new, old = np.mean(d, axis=0)
    assert abs(new) < 0.06
    assert old - new == pytest.approx(0.3, abs=0.1)


def test_a_curve_far_below_the_output_is_named(monkeypatch, tmp_path):
    """A fuzz: the noise at a tenth of its power and nine tenths that do not follow it. The curve lies far below 0 dB, the
    output is as loud as the reference, and summary.txt says so; a clean case has no such line."""
    rng = np.random.default_rng(4)
    dirt = rng.uniform(-1, 1, SECS * RATE) * np.sqrt(3) * 10 ** (-40 / 20)
    _case_file(tmp_path, {"name": "fuzz", "model": 1, "params": [0.5]}, {"name": "clean", "model": 260, "params": [0.0]})
    _wavs(tmp_path, dry=fa.noise_take(SECS), clean=fa.noise_take(SECS),
          fuzz=np.sqrt(0.1) * fa.noise_take(SECS) + np.sqrt(0.9) * dirt)
    assert _main(monkeypatch, tmp_path, "--reanalyse") == 0
    t = _table(tmp_path)
    # chance adds the dirt's power over the number of segments to the linear part: near -8 dB for these 3 s
    low = np.median(t["fuzz"][(t["Hz"] >= 40) & (t["Hz"] <= 8000)])
    assert -10.5 < low < -6
    lines = [l for l in (tmp_path / "out" / "summary.txt").read_text().splitlines() if "linear part only" in l]
    assert len(lines) == 1 and float(lines[0].split("the output is ")[1].split()[0]) == pytest.approx(-low, abs=0.3)


def _gain_takes(unit):
    """The recording follows the unit: a gain block on USB 5/6, else the unit's own noise floor."""
    def play(cmd):
        if unit.input != 6:
            return 1e-6 * np.random.default_rng(1).standard_normal(SECS * RATE), 0
        return fa.noise_take(SECS, float(cmd[4]), gain=10 ** (unit.block[2][0] / 20)), 0
    return [play]


GAINS = [{"name": f"g{g}", "model": 260, "params": [float(g)]} for g in (6, 12)]


def test_a_run_measures_each_case_and_restores(monkeypatch, tmp_path, capsys):
    unit = fa.Unit()
    unit.block = (77, 1, [0.25])
    fa.install(monkeypatch, _gain_takes(unit), unit)
    _case_file(tmp_path, *GAINS)
    assert _main(monkeypatch, tmp_path) == 0
    t = _table(tmp_path)
    assert np.allclose(t["g6"], 6, atol=0.01) and np.allclose(t["g12"], 12, atol=0.01)
    assert (unit.block, unit.input) == ((77, 1, [0.25]), 1) and "edit buffer restored" in capsys.readouterr().out


def test_a_write_the_unit_dropped_is_no_measurement(monkeypatch, tmp_path):
    """hx_ctl says "verified" for the model alone; the knobs are those of the case before. An older take must not fill in."""
    unit = fa.Unit(drop=(4,))                                           # dry, input, g6, g12
    fa.install(monkeypatch, _gain_takes(unit), unit)
    _case_file(tmp_path, *GAINS)
    _wavs(tmp_path, g12=fa.noise_take(SECS))
    assert _main(monkeypatch, tmp_path) == 3
    assert "g12" not in _table(tmp_path)
    assert "g12: not recorded" in (tmp_path / "out" / "summary.txt").read_text()


def test_an_input_that_did_not_change_is_no_measurement(monkeypatch, tmp_path):
    unit = fa.Unit(input_stays=True)
    fa.install(monkeypatch, _gain_takes(unit), unit)
    _case_file(tmp_path, *GAINS)
    assert _main(monkeypatch, tmp_path) not in (0, None)
    assert not (tmp_path / "out" / "dry.wav").exists()


def test_a_run_without_a_backup_writes_nothing(monkeypatch, tmp_path):
    unit = fa.Unit(unreadable=True)
    fa.install(monkeypatch, _gain_takes(unit), unit)
    _case_file(tmp_path, *GAINS)
    _wavs(tmp_path)
    (tmp_path / "out" / "edit_buffer_before.json").write_text("{}")
    assert _main(monkeypatch, tmp_path) not in (0, None) and unit.writes == 0


def test_a_disturbed_case_ends_the_run_red_and_stands_in_the_summary(monkeypatch, tmp_path):
    unit = fa.Unit()
    good = _gain_takes(unit)[0]
    fa.install(monkeypatch, [good, lambda cmd: (good(cmd)[0], 3)], unit)
    _case_file(tmp_path, *GAINS)
    assert _main(monkeypatch, tmp_path) == 3
    assert "DISTURBED: gap" in (tmp_path / "out" / "summary.txt").read_text()


def test_reanalysis_judges_the_takes_too(monkeypatch, tmp_path):
    _case_file(tmp_path, *GAINS)
    _wavs(tmp_path, dry=fa.noise_take(SECS), g6=np.delete(fa.noise_take(SECS), 130000), g12=fa.noise_take(SECS))
    assert _main(monkeypatch, tmp_path, "--reanalyse") == 3
    assert (tmp_path / "out" / "summary.txt").read_text().count("DISTURBED") == 1


def test_a_reference_without_the_noise_ends_red(monkeypatch, tmp_path):
    _case_file(tmp_path)
    _wavs(tmp_path, dry=0.01 * np.random.default_rng(1).standard_normal(SECS * RATE))
    assert _main(monkeypatch, tmp_path, "--reanalyse") == 3


def test_a_level_that_clips_is_refused(monkeypatch, tmp_path):
    _case_file(tmp_path, {"name": "loud", "model": 260, "params": [0.0], "louder": 36})
    _wavs(tmp_path)
    assert "clip" in _main(monkeypatch, tmp_path)


def test_params_keep_their_types():
    assert fr.fmt_params([True, 3, 0.0, 0.5, 20100]) == "true,3,0.0,0.5,20100"
