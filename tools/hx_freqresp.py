#!/usr/bin/env python3
"""hx_freqresp.py CASES.json OUTDIR [--level DBFS] [--secs S] [--expect CSV] [--reanalyse] : magnitude
response of stock blocks on the HX Stomp over USB, one case a block and knob setting.

CASES.json (examples in tools/freqresp/):
  {"reference": "dry",
   "cases": [{"name": "dry",   "model": 260, "params": [0.0]},
             {"name": "lc100", "model": 130, "params": [100.0, 20100.0, 0.0], "note": "Low Cut 100 Hz"},
             {"name": "lin",   "model": 302, "params": [0.0, 0.5, 0.5, 0, 0.63], "louder": 10}]}
  model  = Table 1 preset ID (the ID a preset stores; tools/hx_smoke.py entry3_layouts lists them),
  params = the knob values in Entry 3 slot order, in the knob's own unit (Hz, dB; 0..1 knobs as 0..1;
           list knobs as integers). With the stock .hxf at hand (HX_STOMP_HXF, else ../HX_Stomp_v3.80.0_*.hxf)
           count, range and type are checked and the types set (the unit drops a preset with a wrong type).
  kind   = block kind (default 1, the effects); louder = dB added to --level for this case (a linearity
           probe); note = free text for the summary. reference (default "dry") is the case every other
           one is divided by; it must come first.

Each case puts one block in slot 0 of path A (everything else cleared). build/noise_mac plays its fixed-seed
xorshift noise into USB 5/6 (the input block set to USB 5/6 once, after the first case) and build/record_mac
records USB 1. The noise is regenerated here and found in the recording by cross-correlation, so
H = S_yx / S_xx (Welch, Hann, 16384 points = 2.9 Hz at 48 kHz), divided by the reference case's H. Where the
noise is not found (a correlation peak under 20 times the median) the case falls back to the PSD ratio.
H is the linear part only, what still follows the input. What a distortion adds is not in it, so a fuzz can look
far quieter than it is; summary.txt says where the whole output lies 3 dB or more above the curve.
Shown on 1/12-octave bands, 20 Hz .. 20 kHz (a band's mean where it holds 3 bins or more, below about
400 Hz interpolated between bins on log scales).

Writes OUTDIR/<case>.wav, OUTDIR/response.csv (band centre Hz, one dB column a case, and with --expect the
expected curves as "<case>~exp" and "<case>~exp|<variant>") and OUTDIR/summary.txt: per case the -3 and
-6 dB points relative to the curve's maximum, the flank slopes in dB/oct (fitted where the curve lies 10 to
30 dB below its maximum), for a boost or cut of 3 dB or more its extreme and half-gain points, and the
same for each expected curve with the largest deviation from it (30 Hz .. 16 kHz, where the expected curve
is within 40 dB of its maximum). --expect CSV: "Hz" and one column a case or case|variant, in dB.
--reanalyse reads the WAVs already in OUTDIR and touches no device.

A take that is short, has a gap, a sample jump against the noise, a start or end without the noise or a stretch of
digital silence is repeated, up to three takes a case. Silence within the take that the repeat has too is the
block's own (a gate). What stays disturbed is kept and named in the log ("KEPT, check this case") and in
summary.txt ("DISTURBED"). A recorder or player that fails ends the run (exit status 1). Knob values and the
input are read back from the unit; a case that did not arrive is "not recorded", whatever .wav an older run left.
Exit status 3: the results are written, but a case is disturbed or missing, or the noise was not found in the
reference; the last line names them. --reanalyse judges the takes in the same way.

The edit buffer is saved first and written back at the end. Needs the installed firmware to answer hx_ctl
(stock 3.80.0 or an HXtra build), HX Edit closed. Each case is one preset write, plus the input block and the
restore: stock 3.80 once stopped answering after about 30 a boot while the notify stream went unread;
hx_ctl reads it now (80 a boot passed, 3 of 3), so a run refuses more
than --max-writes (70), and more than hx_ctl has left since the unit started (hx_ctl.py writes).

Helpers (built once; HX_MAC_HELPERS names their folder, default build/):
  swiftc -O tools/mac/noise_mac.swift -o build/noise_mac
  swiftc -O tools/mac/record_mac.swift -o build/record_mac
"""
import argparse, csv, glob, json, math, os, re, struct, subprocess, sys, tempfile, time
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hx_ctl
import hx_smoke as hs

ROOT = hs.ROOT
HELPERS = os.environ.get("HX_MAC_HELPERS", os.path.join(ROOT, "build"))
NOISE = os.path.join(HELPERS, "noise_mac")
RECORDER = os.path.join(HELPERS, "record_mac")
NFFT = 16384
PER_OCT = 12
RATE = 48000
FOUND = 20                                   # align()'s ratio from which the noise counts as found
LIN_BELOW = 3.0                              # dB between output and linear part from which summary.txt says so
WAVE_FOUND = 100                             # find_wave()'s ratio from which a recording counts as found
TRIM = 0.3                                   # seconds dropped at the start of each recording


# --------------------------------------------------------------------------- cases

def stock_hxf():
    p = os.environ.get("HX_STOMP_HXF")
    if p and os.path.exists(p):
        return p
    c = sorted(glob.glob(os.path.join(ROOT, "..", "HX_Stomp_v3.80.0_*.hxf")))
    return c[0] if c else None


def load_cases(path):
    d = json.load(open(path))
    cases = d["cases"]
    ref = d.get("reference", "dry")
    if not cases or cases[0]["name"] != ref:
        sys.exit(f"{path}: the first case must be the reference '{ref}'")
    names = [c["name"] for c in cases]
    if len(set(names)) != len(names):
        sys.exit(f"{path}: case names repeat")
    hxf = stock_hxf()
    if not hxf:
        print("warning: no stock .hxf found, knob values unchecked (write floats with a point)", flush=True)
        return ref, cases
    import patch_amp
    lay = hs.entry3_layouts(patch_amp.load_l6ia_from_any(hxf)[0])
    for c in cases:
        if c["model"] not in lay:
            sys.exit(f"case {c['name']}: preset ID {c['model']} is no browser model")
        name, ps = lay[c["model"]]
        if len(ps) != len(c["params"]):
            sys.exit(f"case {c['name']}: {name} has {len(ps)} knobs, {len(c['params'])} values given")
        vals = []
        for q, v in zip(ps, c["params"]):
            v = bool(v) if q["type"] == 1 else int(v) if q["type"] == 2 else float(v)
            if q["type"] != 1 and not q["lo"] - 1e-6 <= v <= q["hi"] + 1e-6:
                sys.exit(f"case {c['name']}: {q['name']} = {v} outside {q['lo']}..{q['hi']}")
            vals.append(v)
        c["params"], c["model_name"] = vals, name
    return ref, cases


def fmt_params(vals):
    out = []
    for v in vals:
        if isinstance(v, bool):
            out.append("true" if v else "false")
        elif isinstance(v, int):
            out.append(str(v))
        else:
            out.append(repr(float(v)))
    return ",".join(out)


# --------------------------------------------------------------------------- device

def ctl(*a, timeout=20):
    return hs.run("tools/hx_ctl.py", "--timeout", "8", *a, timeout=timeout)


def get_preset(path):
    """The unit's edit buffer, saved to `path`. RuntimeError without it: an older file never stands in."""
    if os.path.exists(path):
        os.remove(path)
    r = ctl("get-preset", "-o", path)
    if not os.path.exists(path):
        raise RuntimeError(f"the edit buffer could not be read: {(r.stdout + r.stderr).strip()}")
    with open(path) as fh:
        return json.load(fh)


def not_set(model, vals, kind=None):
    """What of the block in slot 0 of path A did not arrive, as read back from the unit ("" = all of it). hx_ctl's
    "verified" can mean the model alone. The unit keeps 32-bit floats; knobs a build adds may follow at the end."""
    with tempfile.TemporaryDirectory() as tmp:
        b = get_preset(os.path.join(tmp, "edit.json"))["preset"]["0"]["22"][1]["20"]
    if not b or b["24"]["25"] != model:
        return f"model {b and b['24']['25']} instead of {model}"
    if kind is not None and b["9"] != kind:
        return f"kind {b['9']} instead of {kind}"
    got = b["11"]["4"]
    if vals is None:
        return ""
    same = len(got) >= len(vals) and all(
        isinstance(v, bool) == isinstance(w, bool) and math.isclose(v, w, rel_tol=1e-5, abs_tol=1e-5)
        for v, w in zip(vals, got))
    return "" if same else f"knobs {got} instead of {list(vals)}"


def place(c):
    kind = c.get("kind", hx_ctl.KNOWN_KIND.get(c["model"], 1))
    r = ctl("set-model", "--slot", "0", "--model-id", str(c["model"]), "--clear-after", "--clear-path-b",
            "--kind", str(kind), "--params", fmt_params(c["params"]))
    if "verified" not in r.stdout:
        return False, r.stdout + r.stderr
    lost = not_set(c["model"], c["params"], kind)
    return not lost, r.stdout + r.stderr + (f"read back: {lost}" if lost else "")


def usb_input(tmp):
    j = os.path.join(tmp, "edit_usb.json")
    d = get_preset(j); d["preset"]["0"]["22"][0]["20"]["5"] = 6             # the input block: USB 5/6
    json.dump(d, open(j, "w"))
    return ("verified" in ctl("load-preset", j).stdout
            and get_preset(os.path.join(tmp, "edit_check.json"))["preset"]["0"]["22"][0]["20"]["5"] == 6)


def record(wav, secs, play, lead):
    """Record USB 1 for `secs` seconds into `wav` while the command `play` plays into USB 5/6, started `lead`
    seconds before the recorder (negative: after it). Returns (samples of channel 1, rate, faults seen without
    knowing the signal: a gap, too short). RuntimeError when a helper fails or leaves no recording."""
    if os.path.exists(wav):
        os.remove(wav)                                       # never analyse an older take in its place
    rec, procs = [RECORDER, "HX Stomp", str(secs), wav], {}

    def end(who, cmd):
        err = procs[who].communicate(timeout=secs + 30)[1]
        if procs[who].returncode not in ((0, 3, 4) if who == "rec" else (0,)):
            raise RuntimeError(f"{cmd[0]}: exit status {procs[who].returncode}: {err.strip()}")

    try:
        for who, cmd in (("play", play), ("rec", rec)) if lead > 0 else (("rec", rec), ("play", play)):
            if procs:
                time.sleep(abs(lead))
            procs[who] = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        end("rec", rec)
        end("play", play)
    finally:
        for p in procs.values():
            if p.poll() is None:
                p.kill()
                p.wait()
    try:
        x, rate = hs.read_wav(wav)
    except (OSError, ArithmeticError, TypeError, ValueError, struct.error) as e:
        raise RuntimeError(f"{RECORDER}: no recording: {e}")
    if not x:
        raise RuntimeError(f"{RECORDER}: an empty recording")
    if rate != RATE:
        raise RuntimeError(f"{RECORDER}: {rate} Hz, not {RATE}")
    faults = ["gap in the recording's time stamps"] if procs["rec"].returncode == 3 else []
    if len(x) < (secs - 0.1) * rate:
        faults.append(f"short: {len(x) / rate:.2f} s of {secs:g}")
    return np.asarray(x, dtype=np.float64), rate, faults


def own_silence(faults):
    """True when all that is wrong is silence within the take: a gate does that, take after take."""
    return bool(faults) and all(f.startswith("silence") for f in faults)


WITHIN = re.compile(r"not played: ([\d.]+) s within the signal, ([\d.]+) s in$")


def _within(faults):
    """(start, end) in seconds of each stretch signal_faults found unplayed within the signal."""
    return [(float(m[2]), float(m[2]) + float(m[1])) for m in map(WITHIN.match, faults) if m]


def clean_take(wav, once, tries=3):
    """Call once() (records `wav`, returns its faults) until a take is clean, up to `tries` times; the last one stays,
    with a warning. Silence in two takes on end is the block's own and is kept; so is a stretch of the signal that two
    takes on end lack at the same place (to 0.1 s), which then reads "silence where ...": a player that drops out does
    so elsewhere each time. Returns the faults of the take kept."""
    name, muted, gone = os.path.basename(wav), False, []
    for n in range(1, tries + 1):
        faults = once()
        if not faults:
            return []
        here = _within(faults)
        if here and all(any(a < d + 0.1 and c < b + 0.1 for c, d in gone) for a, b in here):
            faults = [WITHIN.sub(r"silence where the signal is: \1 s within the signal, \2 s in", f) for f in faults]
        if muted and own_silence(faults):
            print(f"{name}: {'; '.join(faults)}, in the repeat too: the block's own (a gate?), kept", flush=True)
            return faults
        muted, gone = any(f.startswith("silence") for f in faults) or bool(here), here
        print(f"{name}: disturbed take {n} of {tries}: {'; '.join(faults)}"
              + ("" if n < tries else "; KEPT, check this case"), flush=True)
    return faults


def take(wav, secs, level_db, tries=3):
    """Record USB 1 while the noise plays into USB 5/6, until the take is clean (clean_take, take_faults). Returns the
    faults of the take kept: [] is clean, own_silence() a gate's, anything else a disturbed take."""
    def once():
        y, rate, faults = record(wav, secs, [NOISE, "HX Stomp", str(secs + 2), "5,6", str(level_db)], 1.0)
        return faults + take_faults(y[int(TRIM * rate):], rate, level_db)
    return clean_take(wav, once, tries)


# --------------------------------------------------------------------------- analysis

_UNIT = np.empty(0)


def noise(n, level_db):
    """The samples build/noise_mac plays: xorshift32 from 0x9e3779b9, uniform, RMS level_db dBFS."""
    global _UNIT
    if len(_UNIT) < n:
        s, out = 0x9e3779b9, [0] * n
        for k in range(n):
            s ^= (s << 13) & 0xffffffff; s ^= s >> 17; s ^= (s << 5) & 0xffffffff
            out[k] = s
        _UNIT = np.array(out, dtype=np.float64) / 0xffffffff * 2 - 1
    return _UNIT[:n] * 10 ** (level_db / 20) * np.sqrt(3)


def read(wav):
    x, rate = hs.read_wav(wav)
    return np.asarray(x[int(TRIM * rate):], dtype=np.float64), rate


def align(y, x):
    """Lag k with y[n] ~ x[n + k], and the peak's ratio to the median of |correlation|."""
    n = 1 << int(np.ceil(np.log2(len(x) + len(y))))
    c = np.fft.irfft(np.fft.rfft(x, n) * np.conj(np.fft.rfft(y, n)), n)[:len(x) - len(y) + 1]
    a = np.abs(c)
    k = int(np.argmax(a))
    return k, float(a[k] / (np.median(a) + 1e-30))


def take_faults(y, rate, level_db, parts=16, mute=32):
    """What is wrong with a take of the noise, as a list of texts.
    A jump: the sections' lags against the noise form steady runs (3 sections or more) that differ, so samples were
    lost or repeated. What the sections are too coarse for (near an end, or lost and repeated again) shows on short
    tiles (tile_faults). A block that moves its delay (a chorus) has no steady runs and is not judged, nor is a take
    where the noise is not found.
    Silence: `mute` samples or more below -140 dBFS between louder ones, or all of the take; a closed gate looks the
    same. At an end it is no gate's when it lasts longer than any within the take: the noise was not there yet, or
    no longer."""
    out = []
    loud = np.flatnonzero(np.abs(y) >= 1e-7)
    if not len(loud):
        return ["silence throughout"]
    if len(y) >= parts * 4096:
        x = noise(len(y) + int(3.5 * rate), level_db)
        size, runs = len(y) // parts, []
        for k in range(parts):
            lag, peak = align(y[k * size:(k + 1) * size], x)
            lag = lag - k * size if peak >= FOUND else None
            if runs and runs[-1][0] == lag:
                runs[-1][1] += 1
            else:
                runs.append([lag, 1])
        steady = [r for r in runs if r[0] is not None and r[1] >= 3]
        count = sum(r[1] for r in steady)
        jumps = [b[0] - a[0] for a, b in zip(steady, steady[1:]) if a[0] != b[0]]
        if jumps and count >= parts - 4:                     # the rest: the sections that hold the jumps
            out.append("sample jump " + ", ".join(f"{j:+d}" for j in jumps))
        elif not jumps and count >= parts // 2:
            out += tile_faults(y, x, steady[0][0], rate)
    holes = np.diff(loud) - 1
    holes = holes[holes >= mute]
    longest = int(holes.max()) if len(holes) else 0
    for where, n in (("start", int(loud[0])), ("end", len(y) - 1 - int(loud[-1]))):
        if n >= mute and n > 1.5 * longest:
            out.append(f"cut off: no sound in the {'first' if where == 'start' else 'last'} {n} samples")
    if len(holes):
        out.append(f"silence {len(holes)} x, longest {longest} samples")
    return out


def tile_faults(y, x, lag, rate, size=2048, reach=3072):
    """Where a take whose sections all lie at `lag` against the noise x leaves it, on tiles of `size` samples (a jump
    within the first or last thousand samples stays unseen). The take sets its own measure: an end is judged by the
    run of tiles off the lag there against the longest such run within the take, so a block that blurs the lag here
    and there raises no alarm."""
    n = len(y) // size
    starts = np.append(np.arange(n) * size, len(y) - size)
    px = np.concatenate([np.zeros(reach), x, np.zeros(reach + len(y))])       # px[k + reach] = x[k]
    fft, off, left = 1 << int(np.ceil(np.log2(size + 2 * reach))), [], []     # left: |c| at the take's lag / at the peak
    for s in starts:
        t = y[s:s + size]
        if np.max(np.abs(t)) < 1e-7:                         # silence is judged apart
            off.append(0)
            left.append(1.0)
            continue
        ref = px[max(s + lag, 0):max(s + lag, 0) + size + 2 * reach]
        c = np.fft.irfft(np.fft.rfft(ref, fft) * np.conj(np.fft.rfft(t, fft)), fft)[:2 * reach + 1]
        c = np.abs(c)
        off.append(int(np.argmax(c)) - reach)
        left.append(c[reach] / (c.max() + 1e-30))
    off = np.array(off)
    bad = off != 0
    if bad.all():
        return []
    first, last = int(np.argmin(bad)), int(np.argmin(bad[::-1]))              # tiles off the lag at each end
    runs, k = [], first                                      # [offsets] of each run within the take
    while k < len(off) - last:
        e = k
        while bad[e]:
            e += 1
        if e > k:
            runs.append((off[k:e], np.mean(left[k:e])))
        k = e + 1
    longest, out = max((len(r) for r, _ in runs), default=0), []
    for part, sign, words in ((off[:first], -1, "first"), (off[len(off) - last:], 1, "last")):
        if len(part) <= 1.5 * longest:
            continue
        v, c = np.unique(part, return_counts=True)
        if c.max() > len(part) / 2:
            out.append(f"sample jump {sign * int(v[np.argmax(c)]):+d} in the {words} {len(part) * size / rate:.2f} s")
        else:
            out.append(f"the noise is missing or shifted in the {words} {len(part) * size / rate:.2f} s")
    for r, rest in runs:                                     # lost and repeated again (or the other way round)
        v, c = np.unique(r, return_counts=True)
        if c.max() >= 3 and c.max() >= len(r) - 2 and rest < 0.7:            # a broad peak (a low pass) wavers by itself
            j = int(v[np.argmax(c)])
            out.append(f"sample jump {j:+d}, {-j:+d}")
    return out


def find_signal(y, sig, hop=240):
    """(first sample of sig in the recording y, match 0..1) by the two envelopes, in steps of `hop` samples: a drive or
    a filter changes the waveform more than the envelope. The start is negative, or the end past y, where y holds
    only a part of sig."""
    rest = 20                                                # steps of silence around sig: an even tone has edges too
    b = np.pad(_levels(sig, hop), rest)
    b = b - b.mean()
    pad = len(b) // 2 + rest
    a = np.pad(_levels(y, hop), pad)
    n = 1 << int(np.ceil(np.log2(len(a) + len(b))))
    c = np.fft.irfft(np.fft.rfft(a, n) * np.conj(np.fft.rfft(b, n)), n)[:len(a) - len(b) + 1]
    k = int(np.argmax(c))
    w = a[k:k + len(b)]
    q = c[k] / (np.linalg.norm(w - w.mean()) * np.linalg.norm(b) + 1e-30)
    return (k - pad + rest) * hop, float(q)


def _levels(v, hop):
    return np.sqrt(np.mean(v[:len(v) // hop * hop].reshape(-1, hop) ** 2, axis=1))


def find_wave(y, sig, near=480):
    """(first sample of sig in y, the peak's ratio to the median of |correlation|, sig as the block colours it) by the
    waveforms. For a take whose envelope is not sig's: a high pass at 1 kHz leaves a bass its attacks only, a fuzz
    levels it. sig is whitened, or its loudest notes alone would make broad peaks; the plain correlation, less
    ambiguous for one note, then sets the sample. The colour is |Y| / |S| in 1/3 octaves."""
    n = 1 << int(np.ceil(np.log2(len(y) + len(sig))))
    Y, S = np.fft.rfft(y, n), np.fft.rfft(sig, n)
    lags = np.r_[-len(sig) + 1:len(y)]
    plain = np.abs(np.fft.irfft(Y * np.conj(S), n)[lags])
    white = np.abs(np.fft.irfft(Y * np.conj(S) / (np.abs(S) + 1e-3 * np.abs(S).max() + 1e-30), n)[lags])
    i = int(np.argmax(white))
    lo = max(i - near, 0)
    band = np.floor(3 * np.log2(np.maximum(np.arange(len(S)) * RATE / n, 20) / 20)).astype(int)
    gain = np.sqrt(np.bincount(band, np.abs(Y) ** 2) / (np.bincount(band, np.abs(S) ** 2) + 1e-30))
    return (int(lags[lo + np.argmax(plain[lo:i + near + 1])]), float(white[i] / (np.median(white) + 1e-30)),
            np.fft.irfft(S * gain[band], n)[:len(sig)])


def signal_faults(y, sig, mute=32, quiet=1e-4):
    """What is wrong with a take of the recording sig, as a list of texts: not in it, its start or end cut off or
    not played (unplayed), or `mute` samples or more of digital silence while sig is above `quiet` (-80 dBFS). A sample
    jump is not judged: a tone's phase through a block moves its lag as much."""
    if np.max(np.abs(y)) < 1e-7:
        return ["silence throughout"]
    k, ratio, heard_as = find_wave(y, sig)
    if ratio < WAVE_FOUND:                                   # a block that shifts the pitch leaves the envelope only
        k, match = find_signal(y, sig)
        even = _levels(y, 2400)                              # steady noise has an envelope too: its start and end
        if match < 0.3 or np.percentile(even, 90) < 2 * even.min():
            return [f"the signal is not found (envelope match {match:.2f}, waveform {ratio:.0f})"]
    out, near = [], 480                                      # the envelopes place it to within 10 ms
    heard = np.flatnonzero(np.abs(sig) > quiet)
    if k + heard[0] < -near:
        out.append(f"cut off: the start of the signal, {-k - heard[0]} samples")
    if k + heard[-1] > len(y) + near:
        out.append(f"cut off: the end of the signal, {k + heard[-1] - len(y)} samples")
    out += unplayed(y, heard_as, k)
    loud = np.flatnonzero(np.abs(y) >= 1e-7)
    holes = []
    for i in np.flatnonzero(np.diff(loud) - 1 >= mute):
        g, e = int(loud[i]) + 1, int(loud[i + 1])
        played = sig[max(g - k, 0):max(e - k, 0)]
        if not len(played) or np.sqrt(np.mean(played ** 2)) <= quiet:
            continue
        beside = min(np.max(np.abs(y[max(g - 240, 0):g])), np.max(np.abs(y[e:e + 240])))
        if beside > 1e-5 or not np.any(y[g:e]):              # else a tone near -120 dBFS crosses zero: no loss
            holes.append(e - g)
    if holes:
        out.append(f"silence {len(holes)} x, longest {max(holes)} samples")
    return out


def unplayed(y, ref, k, hop=2400):
    """Stretches of the take where ref (the signal as the block colours it, from sample k of y on) should sound and only
    the block's own noise is there: the player started late, stopped early or dropped out in between. A gate and a
    high pass mute quiet notes too, so a step of `hop` samples counts only when ref is louder there than in most steps
    that do sound, and two such steps make a fault. Within the signal that is all that counts, so a dropout reads as
    long as its loud steps are and one under a note's quiet end is not seen; at an end ref must also be louder than
    every step the block muted in between."""
    a, b = max(k, 0), min(k + len(ref), len(y))
    want, got = _levels(ref[a - k:b - k], hop), _levels(y[a:b], hop)
    if len(got) < 8:
        return []
    floor = max(float(np.min(_levels(y, hop))), 1e-7)
    on = (got > 2 * floor) & (got > 0.01 * want)              # noise may differ before and after the signal (a gate)
    if not on.any():
        return []
    first, last = int(np.argmax(on)), len(on) - int(np.argmax(on[::-1]))
    inner = np.arange(len(on))
    inner = (inner >= first) & (inner < last)
    need = np.median(want[inner & on])
    gone = np.flatnonzero(np.diff(np.concatenate([[0], inner & ~on & (want > need), [0]]).astype(int)))
    out = [f"not played: {(e - s) * hop / RATE:.2f} s within the signal, {(a - k + s * hop) / RATE:.2f} s in"
           for s, e in zip(gone[::2], gone[1::2]) if e - s >= 2]
    mute = want[inner & ~on]
    if len(mute):
        need = max(need, float(mute.max()))
    return out + [f"not played: the {words} {len(part) * hop / RATE:.2f} s of the signal"
                  for part, words in ((want[:first], "first"), (want[last:], "last")) if np.sum(part > need) >= 2]


def welch(y, x=None, n=NFFT):
    w = np.hanning(n); hop = n // 2
    syy, syx, sxx = 0, 0, 0
    for k in range(0, len(y) - n + 1, hop):
        Y = np.fft.rfft(y[k:k + n] * w)
        syy = syy + np.abs(Y) ** 2
        if x is not None:
            X = np.fft.rfft(x[k:k + n] * w)
            syx, sxx = syx + Y * np.conj(X), sxx + np.abs(X) ** 2
    return syy, (syx / sxx if x is not None else None)


def analyse(y, rate, level_db):
    """{'pyy': PSD, 'h': complex H or None, 'peak': correlation ratio}."""
    x = noise(len(y) + int(3.5 * rate), level_db)
    k, peak = align(y, x)
    if peak < FOUND or k + len(y) > len(x):
        return {"pyy": welch(y)[0], "h": None, "peak": peak}
    pyy, h = welch(y, x[k:k + len(y)])
    return {"pyy": pyy, "h": h, "peak": peak}


def bands(f, p, lo=20.0, hi=20000.0, per_oct=PER_OCT):
    c = lo * 2 ** (np.arange(int(round(np.log2(hi / lo) * per_oct)) + 1) / per_oct)
    lp = np.log(np.maximum(p[1:], 1e-30))
    out = []
    for fc in c:
        m = (f >= fc * 2 ** (-0.5 / per_oct)) & (f < fc * 2 ** (0.5 / per_oct))
        out.append(p[m].mean() if m.sum() >= 3 else np.exp(np.interp(np.log(fc), np.log(f[1:]), lp)))
    return c, np.array(out)


def power_ratio(f, pyy, ref, louder=0.0):
    """(band centres, output power over the reference's a band), `louder` dB taken out. The bands' means are divided,
    not the bins: the mean of the bins' ratios lies 10 lg(K / (K - 1)) dB too high for K segments (0.1 dB at 8 s)."""
    c, p = bands(f, pyy)
    return c, p / bands(f, ref)[1] / 10 ** (louder / 10)


def lin_below(c, lin, out):
    """How far the linear part lies below the whole output: the median in dB over 40 Hz .. 8 kHz."""
    m = (c >= 40) & (c <= 8000)
    return float(np.median(out[m] - lin[m]))


def crossings(c, db, level):
    """Band centres where the curve crosses `level` (log-interpolated)."""
    out = []
    for k in range(1, len(c)):
        a, b = db[k - 1] - level, db[k] - level
        if np.isfinite(a) and np.isfinite(b) and (a < 0) != (b < 0):
            r = a / (a - b)
            out.append(float(np.exp(np.log(c[k - 1]) + r * np.log(c[k] / c[k - 1]))))
    return out


def slopes(c, db):
    """(low flank, high flank) dB/oct, fitted where the curve lies 10..30 dB below its maximum."""
    i = int(np.nanargmax(db)); mx = db[i]
    out = []
    for side in (slice(0, i), slice(i + 1, None)):
        cc, dd = c[side], db[side]
        m = np.isfinite(dd) & (dd <= mx - 10) & (dd >= mx - 30)
        out.append(float(np.polyfit(np.log2(cc[m]), dd[m], 1)[0]) if m.sum() >= 3 else None)
    return out


def hz(v):
    return "[" + ", ".join(f"{x:.0f}" if x >= 100 else f"{x:.1f}" for x in v) + "]"


def describe(c, db):
    i = int(np.nanargmax(db)); mx = db[i]
    lo, hi = slopes(c, db)
    s = (f"max {mx:+.2f} dB at {c[i]:.0f} Hz; -3 dB {hz(crossings(c, db, mx - 3))}; "
         f"-6 dB {hz(crossings(c, db, mx - 6))}; slopes {'-' if lo is None else f'{lo:+.1f}'} / "
         f"{'-' if hi is None else f'{hi:+.1f}'} dB/oct")
    m = (c >= 30) & (c <= 16000)
    j = int(np.nanargmax(np.abs(np.where(m, db, 0))))
    g = db[j]
    if abs(g) >= 3:
        s += f"; extreme {g:+.2f} dB at {c[j]:.0f} Hz, half gain ({g / 2:+.2f} dB) at {hz(crossings(c, db, g / 2))}"
    return s


def load_expect(path):
    with open(path) as fh:
        rows = list(csv.reader(fh))
    head = rows[0]
    data = np.array([[float(v) if v not in ("", "nan") else np.nan for v in r] for r in rows[1:]])
    return data[:, 0], {h: data[:, k] for k, h in enumerate(head) if k}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("cases")
    ap.add_argument("outdir")
    ap.add_argument("--level", type=float, default=-40.0, help="noise RMS in dBFS (default -40)")
    ap.add_argument("--secs", type=float, default=8.0, help="seconds recorded a case (default 8)")
    ap.add_argument("--expect", help="CSV of expected curves (Hz, then case or case|variant columns, dB)")
    ap.add_argument("--reanalyse", action="store_true", help="analyse the WAVs in OUTDIR, no device")
    ap.add_argument("--max-writes", type=int, help="preset writes allowed a run (default 70), and since the unit started")
    a = ap.parse_args()
    ref, cases = load_cases(a.cases)
    writes = len(cases) + 2
    print(f"{len(cases)} cases, {writes} preset writes", flush=True)
    top = a.level + max(c.get("louder", 0) for c in cases) + 10 * np.log10(3)
    if top > 0:
        sys.exit(f"the noise would clip: its peak is {top:+.1f} dBFS (RMS + 4.8 dB)")
    faults = {}                                              # {case: what is wrong with its take}
    os.makedirs(a.outdir, exist_ok=True)
    if not a.reanalyse:
        if writes > (a.max_writes or hx_ctl.WRITE_LIMIT):
            sys.exit(f"{writes} preset writes exceed --max-writes {a.max_writes or hx_ctl.WRITE_LIMIT}: split the case file")
        if a.max_writes:
            os.environ["HX_MAX_WRITES"] = str(a.max_writes)
        room = ctl("writes", "--need", str(writes))
        if room.returncode:
            sys.exit(f"{room.stdout}{room.stderr}".strip())
        for tool in (NOISE, RECORDER):
            if not os.path.exists(tool):
                sys.exit(f"missing {tool}: build it as the docstring says (HX_MAC_HELPERS names the folder)")
        if not hs.alive(2):
            sys.exit("the HX Stomp does not answer (USB connected? HX Edit closed?)")
        backup = os.path.join(a.outdir, "edit_buffer_before.json")
        try:
            get_preset(backup)
        except RuntimeError as e:
            sys.exit(str(e))
        print(f"edit buffer saved to {backup}", flush=True)
        usb_set = False
        try:
            for c in cases:
                ok, log = place(c)
                if ok and not usb_set:
                    ok = usb_set = usb_input(a.outdir)
                if not ok:
                    print(f"{c['name']:12} not placed:\n{log}", flush=True)
                    continue
                faults[c["name"]] = take(os.path.join(a.outdir, c["name"] + ".wav"), a.secs, a.level + c.get("louder", 0))
                print(f"{c['name']:12} recorded", flush=True)
        except RuntimeError as e:
            sys.exit(str(e))
        finally:
            r = ctl("load-preset", backup)
            print("edit buffer restored" if "verified" in r.stdout else f"edit buffer NOT restored:\n{r.stdout}{r.stderr}")

    res, rate = {}, 48000
    for c in cases:
        wav = os.path.join(a.outdir, c["name"] + ".wav")
        if not (os.path.exists(wav) if a.reanalyse else c["name"] in faults):       # an older run's take is none
            continue
        y, rate = read(wav)
        if a.reanalyse:
            faults[c["name"]] = take_faults(y, rate, a.level + c.get("louder", 0))
        r = analyse(y, rate, a.level + c.get("louder", 0))
        r["rms"] = 20 * np.log10(np.sqrt(np.mean(y ** 2)) + 1e-12)
        res[c["name"]] = r
        print(f"{c['name']:12} {len(y) / rate:.1f} s, {r['rms']:.1f} dBFS, "
              f"{'noise found' if r['h'] is not None else 'noise NOT found, PSD ratio'} (peak {r['peak']:.0f})",
              flush=True)
    if ref not in res:
        sys.exit("no reference recorded")
    f = np.fft.rfftfreq(NFFT, 1 / rate)
    R = res[ref]
    cols, how, below = {}, {}, {}
    for c in cases:
        r = res.get(c["name"])
        if r is None:
            continue
        bc, out = power_ratio(f, r["pyy"], R["pyy"], c.get("louder", 0))
        if r["h"] is not None and R["h"] is not None:
            _, h = bands(f, np.abs(r["h"] / R["h"]) ** 2)
            how[c["name"]] = f"H1 (peak {r['peak']:.0f})"
            below[c["name"]] = lin_below(bc, 10 * np.log10(h), 10 * np.log10(out))
        else:
            h, how[c["name"]] = out, f"PSD ratio (peak {r['peak']:.0f})"
        cols[c["name"]] = 10 * np.log10(h)
    exp = {}
    if a.expect:
        ef, ecols = load_expect(a.expect)
        for name in list(cols):
            for h, v in ecols.items():
                if h == name or h.startswith(name + "|"):
                    exp[f"{name}~exp{h[len(name):]}"] =np.interp(np.log(bc), np.log(ef), v)
    lines, bad = [], []
    if R["h"] is None:
        bad.append(f"{ref} (noise not found)")
    for c in cases:
        n = c["name"]
        if n not in cols:
            lines.append(f"{n}: not recorded")
            bad.append(f"{n} (not recorded)")
            continue
        lines.append(f"{n}" + (f"  ({c['note']})" if c.get("note") else "") + f"  [{how[n]}]")
        lines.append(f"    measured  {describe(bc, cols[n])}")
        if below.get(n, 0) >= LIN_BELOW:
            lines.append(f"    linear part only: the output is {below[n]:.1f} dB above this curve (distortion, noise)")
        if own_silence(faults[n]):
            lines.append(f"    {'; '.join(faults[n])} (a gate?)")
        elif faults[n]:
            lines.append(f"    DISTURBED: {'; '.join(faults[n])}")
            bad.append(f"{n} (disturbed)")
        for k, v in exp.items():
            if k == n + "~exp" or k.startswith(n + "~exp|"):
                m = (bc >= 30) & (bc <= 16000) & (v >= np.nanmax(v) - 40)
                dev = np.nanmax(np.abs(cols[n][m] - v[m])) if m.any() else np.nan
                lines.append(f"    {k[len(n) + 1:]:9} {describe(bc, v)}")
                lines.append(f"    {'':9} largest deviation measured - expected: {dev:.2f} dB")
    allc = dict(cols); allc.update(exp)
    with open(os.path.join(a.outdir, "response.csv"), "w") as fh:
        fh.write("Hz," + ",".join(allc) + "\n")
        for k, fc in enumerate(bc):
            fh.write(f"{fc:.1f}," + ",".join(f"{allc[n][k]:.2f}" for n in allc) + "\n")
    open(os.path.join(a.outdir, "summary.txt"), "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))
    if bad:
        print("NOT all cases are good: " + ", ".join(bad), flush=True)
        sys.exit(3)


if __name__ == "__main__":
    main()
