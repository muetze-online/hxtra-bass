"""tools/hx_xover_resp.py without a unit: the noise, the analysis, the cases it makes, the takes it accepts."""
import csv
import os
import sys

import numpy as np
import pytest

import fake_audio as fa
import hx_freqresp as fr
import hx_xover_resp as xr

RATE = 48000
SECS = 3


def test_the_noise_is_the_players_in_float32():
    """The first states of xorshift32 (13, 17, 5) from 0x9e3779b9, worked out apart from the tool."""
    s, want = 0x9E3779B9, []
    for _ in range(4):
        s = (s ^ (s * 8192)) % 2 ** 32
        s = s ^ (s // 2 ** 17)
        s = (s ^ (s * 32)) % 2 ** 32
        want.append((s / 2 ** 32 * 2 - 1) * np.sqrt(3) * 0.01)
    assert xr.noise(4, -40.0) == pytest.approx(want, abs=1e-8)
    assert np.max(np.abs(xr.noise(5000, -40.0) - fr.noise(5000, -40.0))) < 1e-8


def test_analyse_splits_the_linear_part_from_the_rest():
    """Half the input, 777 samples late, plus a noise of its own 40 dB under the input."""
    u = xr.noise(6 * RATE, -20.0)
    y = 0.5 * u[777:777 + 4 * RATE] + 10 ** (-60 / 20) * np.random.default_rng(2).standard_normal(4 * RATE)
    lag, q, c, h2, rest, sxx = xr.analyse(y, u)
    assert lag == 777 + int(0.3 * RATE) and q > 20
    m = c >= 100
    assert np.max(np.abs(xr.db(h2) + 6.02)[m]) < 0.1
    assert np.max(np.abs(xr.db(rest / sxx) + 40)[m]) < 1.0


# --------------------------------------------------------------------------- take_signal

def _riff(secs=4.0):
    """Four plucked notes with a rest between them, about -20 dBFS."""
    out = np.zeros(int(secs * RATE))
    for k, hz in enumerate((41.2, 55.0, 73.4, 98.0)):
        t = np.arange(int(0.8 * RATE)) / RATE
        n = int(k * secs / 4 * RATE)
        out[n:n + len(t)] = 0.3 * np.exp(-3 * t) * sum(np.sin(2 * np.pi * hz * h * t) / h for h in range(1, 6))
    return out


def _signal_take(sig, start=0.8, secs=None, block=lambda v: v):
    y = np.zeros(int((len(sig) / RATE + 2.5) * RATE) + 480)
    a = int(start * RATE)
    part = sig[max(-a, 0):][:len(y) - max(a, 0)]
    y[max(a, 0):max(a, 0) + len(part)] = part
    y = block(y) + 1e-6 * np.random.default_rng(4).standard_normal(len(y))
    return y if secs is None else y[:int(secs * RATE)]


def _take_signal(monkeypatch, tmp_path, takes, sig):
    audio = fa.install(monkeypatch, takes)
    if hasattr(xr, "subprocess"):
        monkeypatch.setattr(xr, "subprocess", audio)
    monkeypatch.setattr(xr, "time", fr.time)
    f32, wav = str(tmp_path / "s.f32"), str(tmp_path / "a.wav")
    sig.astype("<f4").tofile(f32)
    return audio, lambda: xr.take_signal(wav, f32, len(sig))


@pytest.mark.parametrize("block", [lambda v: v, lambda v: np.tanh(20 * v), lambda v: 0.01 * v, lambda v: -v], ids="dry drive quiet inverted".split())
def test_a_whole_signal_is_clean(monkeypatch, tmp_path, block):
    sig = _riff()
    audio, go = _take_signal(monkeypatch, tmp_path, [(_signal_take(sig, block=block), 0)], sig)
    assert go() == [] and audio.made == 1


@pytest.mark.parametrize("rec, play, said", [(1, 0, "record_mac"), (2, 0, "record_mac"), (0, 1, "playf32_mac")])
def test_a_failed_helper_is_no_take(monkeypatch, tmp_path, rec, play, said):
    """An older recording of that name must not pass for the new one."""
    (tmp_path / "a.wav").write_bytes(b"old")
    sig = _riff()
    _, go = _take_signal(monkeypatch, tmp_path, [(None if rec else _signal_take(sig), rec, play)], sig)
    with pytest.raises(RuntimeError, match=said):
        go()
    assert not rec or not (tmp_path / "a.wav").exists()


def _dropout(sig, at, secs=0.3, block=lambda v: v):
    """The player stops for `secs`, `at` seconds into the signal, and the block goes on with its noise."""
    played = sig.copy()
    played[int(at * RATE):int((at + secs) * RATE)] = 0
    return _signal_take(played, block=block)


def _hole(y):
    y = y.copy()
    y[int(0.85 * RATE):int(0.9 * RATE)] = 0                          # inside the first note
    return y


@pytest.mark.parametrize("bad, said", [
    (lambda s: (_signal_take(s), 3), "gap"),
    (lambda s: (_signal_take(s, secs=4), 0), "short"),
    (lambda s: (_signal_take(s, start=3.0), 0), "end"),
    (lambda s: (_signal_take(s, start=-0.4), 0), "start"),
    (lambda s: (1e-6 * np.random.default_rng(5).standard_normal(int(6.51 * RATE)), 0), "not found"),
    (lambda s: (np.zeros(int(6.51 * RATE)), 0), "silence"),
    (lambda s: (_hole(_signal_take(s)), 0), "silence"),
    (lambda s: (_dropout(s, 2.0), 0), "within the signal"),
], ids="gap short late early nothing zeros hole dropout".split())
def test_a_bad_signal_take_is_repeated_and_named(monkeypatch, tmp_path, bad, said):
    sig = _riff()
    audio, go = _take_signal(monkeypatch, tmp_path, [bad(sig), (_signal_take(sig), 0)], sig)
    assert go() == [] and audio.made == 2
    audio, go = _take_signal(monkeypatch, tmp_path, [bad(sig)], sig)
    faults = go()
    assert any(said in f for f in faults) and audio.made >= 2


def _bass(secs=6.0):
    """Eight plucked notes, the loud ones low: what a high pass leaves of it is another envelope."""
    out, g, step = np.zeros(int(secs * RATE)), np.random.default_rng(7), int(secs * RATE) // 8
    for k, (hz, a) in enumerate(((41.2, .3), (82.4, .1), (55., .25), (146.8, .05), (49., .3), (98., .08), (41.2, .25), (196., .06))):
        n = k * step + int(g.integers(0, 2000))
        t = np.arange(min(int(0.7 * RATE), len(out) - n)) / RATE
        out[n:n + len(t)] += a * np.exp(-4 * t) * sum(np.sin(2 * np.pi * hz * h * t) / h ** 1.5 * np.exp(-h * t) for h in range(1, 40))
        out[n:n + 480] += 0.1 * (0.4 - a) * g.standard_normal(480) * np.exp(-np.arange(480) / 100)     # the pluck
    return out


def _high_pass(v, hz=1000.0):
    f = np.fft.rfftfreq(len(v), 1 / RATE) / hz
    return np.fft.irfft(np.fft.rfft(v) * f ** 4 / np.sqrt(1 + f ** 8), len(v))


BLOCKS = {"dry": lambda v: v, "drive": lambda v: np.tanh(20 * v), "highs": _high_pass,
          "faint": lambda v: 0.01 * _high_pass(v),
          "gated fuzz": lambda v: 0.003 * np.tanh(300 * _high_pass(v)) * (np.abs(_high_pass(v)) > 1e-4)}


def test_the_envelope_alone_misplaces_a_high_passed_take():
    sig = _bass()
    y = _signal_take(sig, block=_high_pass)
    assert abs(fr.find_signal(y, sig)[0] - 0.8 * RATE) > RATE
    assert fr.find_wave(y, sig)[0] == int(0.8 * RATE)


@pytest.mark.parametrize("block", BLOCKS)
def test_what_a_block_leaves_of_the_signal_is_a_clean_take(block):
    sig = _bass()
    assert fr.signal_faults(_signal_take(sig, block=BLOCKS[block]), sig) == []


@pytest.mark.parametrize("level", [1e-6, 1e-3])
def test_the_blocks_noise_alone_is_not_the_signal(level):
    sig = _bass(22.0)
    y = level * np.random.default_rng(3).standard_normal(len(sig) + 120000)
    assert "not found" in fr.signal_faults(y, sig)[0]


def test_a_late_start_is_found_where_the_noise_ends_with_the_signal():
    sig = _bass()
    y = _signal_take(sig)
    y[:int(3.8 * RATE)] = 1e-6 * np.random.default_rng(2).standard_normal(int(3.8 * RATE))
    y[int(0.8 * RATE) + len(sig):] = 0
    assert any("not played: the first 3" in f for f in fr.signal_faults(y, sig))


def test_a_tone_near_the_last_bit_has_no_holes():
    """At -120 dBFS a bass note stays below -140 dBFS for 50 samples at each zero crossing; lost samples are 0."""
    sig = 0.3 * np.sin(2 * np.pi * 41.2 * np.arange(4 * RATE) / RATE) * np.repeat([1, 0.3, 0.6, 0.1], RATE)
    y = np.concatenate([np.zeros(38400), 3e-6 * sig, np.zeros(81600)])
    assert np.max(np.diff(np.flatnonzero(np.abs(y) >= 1e-7))) > 32
    assert not any("silence" in f for f in fr.signal_faults(y, sig))
    y[60000:60480] = 0
    assert any("silence 1 x" in f for f in fr.signal_faults(y, sig))


@pytest.mark.parametrize("block", BLOCKS)
@pytest.mark.parametrize("part, said", [("late", "not played: the first 3"), ("stopped", "not played: the last 3"),
                                        ("start", "cut off: the start"), ("end", "cut off: the end"), ("hole", "silence"),
                                        ("noise", "not found")])
def test_a_disturbed_take_is_found_behind_any_block(block, part, said):
    """The player started late or stopped early (the block's noise goes on), the recorder did, samples are lost, or
    nothing was played."""
    sig = _bass()
    y = _signal_take(sig, start=-1.0 if part == "start" else 0.8, block=BLOCKS[block])
    noise, half = 1e-6 * np.random.default_rng(2).standard_normal(len(y)), int(0.8 * RATE) + len(sig) // 2
    if part == "late":
        y[:half] = noise[:half]
    elif part == "stopped":
        y[half:] = noise[half:]
    elif part == "end":
        y = y[:int(0.8 * RATE) + len(sig) - RATE]
    elif part == "hole":
        y[half:half + 2400] = 0
    elif part == "noise":
        y = noise
    faults = fr.signal_faults(y, sig)
    assert faults and any(said in f for f in faults)


@pytest.mark.parametrize("block", BLOCKS)
@pytest.mark.parametrize("secs", [0.3, 0.75, 1.5])
@pytest.mark.parametrize("at", [1.5, 3.0])
def test_a_dropout_within_the_signal_is_found_behind_any_block(block, secs, at):
    """The player stops in the middle of the take and comes back; the block's noise fills the gap, so no sample is 0."""
    sig = _bass()
    y = _dropout(sig, at, secs, BLOCKS[block])
    assert np.all(np.abs(y) > 0)
    faults = fr.signal_faults(y, sig)
    assert [f for f in faults if "within the signal" in f][0].endswith(f"{at:.2f} s in")
    assert not fr.own_silence(faults)


def test_a_dropout_elsewhere_in_each_take_is_a_disturbed_take(monkeypatch, tmp_path, capsys):
    sig = _riff()
    audio, go = _take_signal(monkeypatch, tmp_path, [(_dropout(sig, at), 0) for at in (1.0, 2.0, 3.0)], sig)
    faults = go()
    assert faults and not fr.own_silence(faults)
    assert audio.made == 3 and "KEPT" in capsys.readouterr().out


def test_a_stretch_muted_in_the_repeat_too_is_the_blocks_own(monkeypatch, tmp_path):
    """A block that mutes a loud note does so take after take (a tremolo, a gate's side chain): kept, and named."""
    sig = _riff()
    audio, go = _take_signal(monkeypatch, tmp_path, [(_dropout(sig, 2.0), 0)], sig)
    faults = go()
    assert fr.own_silence(faults) and "within the signal" in faults[0] and audio.made == 2


# --------------------------------------------------------------------------- main

KNOBS = {"Gain": 0, "Frequency": 1, "Dry Level": 2, "Wet Level": 3, "Mode": 4, "Boost": 5, "Level": 6}
MODELS = {302: ("Drive", [0.5, 100.0, 0.0, 0.0, 0, False, 0.5], KNOBS, (6, 1.0)),
          7: ("Plain", [0.5], {"Gain": 0}, None)}


def _main(monkeypatch, tmp_path, unit, takes, *args):
    audio = fa.install(monkeypatch, takes, unit)
    if hasattr(xr, "subprocess"):
        monkeypatch.setattr(xr, "subprocess", audio)
    monkeypatch.setattr(xr, "time", fr.time)
    monkeypatch.setattr(xr, "defaults", lambda image, pids: {p: MODELS[p] for p in pids})
    monkeypatch.setattr(xr.os.path, "exists", lambda p, real=os.path.exists: True if str(p).endswith("_mac") else real(p))
    monkeypatch.setattr(sys, "argv", ["hx_xover_resp.py", "image.hxf", str(tmp_path), "--secs", str(SECS), *args])
    try:
        xr.main()
    except SystemExit as e:
        return e.code
    return 0


def _drive(unit, seen):
    """The dry path of the block: the noise at Dry Level."""
    def play(cmd):
        seen.append(list(unit.block[2]))
        return fa.noise_take(SECS, float(cmd[4]), gain=10 ** (unit.block[2][2] / 20)), 0
    return play


def test_the_cases_of_a_run(monkeypatch, tmp_path):
    unit, seen = fa.Unit(), []
    assert _main(monkeypatch, tmp_path, unit, [_drive(unit, seen)], "--models", "302", "--cases", "full0,full18,xover0,lvlmax",
                 "--set", "Boost=1", "--sweep", "Gain=0,1") == 0
    base = {"full0": [0.0, -60.0, 0, 0.5], "full18": [18.0, -60.0, 0, 0.5], "xover0": [0.0, -60.0, 1, 0.5], "lvlmax": [0.0, -60.0, 0, 1.0]}
    want = [[g, 250.0, dry, wet, mode, True, lev] for dry, wet, mode, lev in base.values() for g in (0.0, 1.0)]
    assert seen == want and [[type(v) for v in s] for s in seen] == [[type(v) for v in w] for w in want]
    rows = list(csv.reader(open(tmp_path / "response.csv")))
    col = {h: np.array([float(r[k]) for r in rows[1:]]) for k, h in enumerate(rows[0])}
    assert np.allclose(col["302_full0_Gain0_lin"], 0, atol=0.02) and np.allclose(col["302_full18_Gain1_lin"], 18, atol=0.02)


def test_a_dropped_write_is_no_measurement(monkeypatch, tmp_path):
    unit, seen = fa.Unit(drop=(3,)), []
    assert _main(monkeypatch, tmp_path, unit, [_drive(unit, seen)], "--models", "302", "--cases", "full0,full18") == 3
    assert len(seen) == 1 and "| full18 | nicht gesetzt |" in (tmp_path / "summary.md").read_text()


def test_the_input_is_read_back(monkeypatch, tmp_path):
    unit, seen = fa.Unit(input_stays=True), []
    assert _main(monkeypatch, tmp_path, unit, [_drive(unit, seen)], "--models", "302") not in (0, None)
    assert not seen


@pytest.mark.parametrize("args", [("--cases", "full0,nope"), ("--set", "Nope=1")])
def test_unknown_names_are_refused(monkeypatch, tmp_path, args):
    unit = fa.Unit()
    assert "ope" in str(_main(monkeypatch, tmp_path, unit, [_drive(unit, [])], "--models", "302,7", *args)) and unit.writes == 0


def test_the_write_limit_is_no_limit_for_reading_takes_again(monkeypatch, tmp_path):
    unit, seen = fa.Unit(), []
    args = "--models", "302", "--cases", "full0,full18"
    assert _main(monkeypatch, tmp_path, unit, [_drive(unit, seen)], *args) == 0
    monkeypatch.setattr(xr, "MAX_WRITES", 3)
    assert _main(monkeypatch, tmp_path, unit, [], *args, "--reanalyse") == 0
    assert "more than 3" in str(_main(monkeypatch, tmp_path, unit, [], *args))


def test_the_summary_of_a_signal_has_its_peak_in_dbfs(monkeypatch, tmp_path):
    sig = _riff()
    sig *= 0.1 / np.max(np.abs(sig))
    fa.write_wav(str(tmp_path / "riff.wav"), sig)
    unit = fa.Unit()
    assert _main(monkeypatch, tmp_path, unit, [(_signal_take(sig), 0)], "--models", "302", "--cases", "full0", "--signal",
                 str(tmp_path / "riff.wav"), "--gate-off") == 0
    row = next(z for z in (tmp_path / "summary.md").read_text().splitlines() if z.startswith("| 302_full0"))
    assert row.split("|")[3].strip() == "-20.0"


def test_a_disturbed_take_ends_the_run_red(monkeypatch, tmp_path):
    unit, seen = fa.Unit(), []
    good = _drive(unit, seen)
    assert _main(monkeypatch, tmp_path, unit, [lambda cmd: (good(cmd)[0], 3)], "--models", "302", "--cases", "full0") == 3
    assert "gap" in (tmp_path / "summary.md").read_text()


@pytest.mark.firmware
def test_defaults_leave_the_hidden_knob_out():
    """Screamer has no crossover in the stock file; Bronze Master (625) hides Smart. Types as a preset stores them."""
    hxf = os.environ.get("HX_STOMP_HXF")
    if not hxf:
        pytest.skip("HX_STOMP_HXF is not set")
    d = xr.defaults(hxf, [302, 625])
    name, vals, idx, _ = d[302]
    assert len(vals) == len(idx) and all(type(v) in (bool, int, float) for v in vals)
    lay = fr.hs.entry3_layouts(fr.hs.patch_amp.load_l6ia_from_any(hxf)[0])
    assert len(d[625][1]) == len(lay[625][1]) - 1 and "Smart" not in d[625][2]


@pytest.mark.firmware
def test_a_cab_number_gives_the_cab():
    """The Amp+Cab lists carry the number of the cab next to the name of the amp: 59 is a cab, its amps are 0, 1, 486 and 760."""
    hxf = os.environ.get("HX_STOMP_HXF")
    if not hxf:
        pytest.skip("HX_STOMP_HXF is not set")
    lay = fr.hs.entry3_layouts(fr.hs.patch_amp.load_l6ia_from_any(hxf)[0])
    cab = [p["name"] for p in lay[59][1]]
    assert "Drive" not in cab and "Distance" in cab
    assert all("Drive" in [p["name"] for p in lay[pid][1]] for pid in (0, 1, 486, 760))
    assert len(lay) == 791
