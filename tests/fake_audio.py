"""A stand-in for the unit and its USB audio as the measuring tools see them: tools/hx_ctl.py as a call that answers with
text, and the helpers of tools/mac as processes that write a made-up recording."""
import json
import struct
import subprocess
import types

import numpy as np

import hx_ctl
import hx_freqresp as fr

RATE = 48000


def write_wav(path, y, channels=2, rate=RATE):
    """Channel 1 is y, as record_mac writes it (32-bit float, interleaved)."""
    x = np.zeros((len(y), channels), dtype="<f4")
    x[:, 0] = y
    data = x.tobytes()
    with open(path, "wb") as fh:
        fh.write(b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 3, channels, rate,
                 rate * 4 * channels, 4 * channels, 32) + b"data" + struct.pack("<I", len(data)) + data)


class Unit:
    """An edit buffer with one input block and one path. `drop`: numbers of the writes (from 1) it says yes to and
    does not do. `input_stays`: it keeps its input whatever is written."""

    def __init__(self, drop=(), input_stays=False, unreadable=False):
        self.input, self.gate, self.block, self.writes = 1, True, None, 0
        self.drop, self.input_stays, self.unreadable = drop, input_stays, unreadable

    def preset(self):
        empty = {"19": 8, "20": None}
        grid = [dict(empty) for _ in range(20)]
        grid[0] = {"19": 0, "20": {"5": self.input, "7": {"2": 3, "3": 3, "4": [self.gate, -60.0, 0.3]}}}
        if self.block:
            model, kind, vals = self.block
            f32 = [float(np.float32(v)) if type(v) is float else v for v in vals]
            grid[1] = {"19": 6, "20": {"24": {"23": False, "25": model, "26": -1}, "9": kind, "10": True,
                                       "11": {"2": len(f32), "3": len(f32), "4": f32}}}
        return {"preset": {"0": {"22": grid}}}

    def run(self, script, *a, timeout=None):
        a = list(a[2:]) if a[:1] == ("--timeout",) else list(a)
        done = types.SimpleNamespace(stdout="", stderr="", returncode=0)
        if a[0] == "get-preset":
            if self.unreadable:
                done.returncode, done.stderr = 1, "error: no answer"
            else:
                json.dump(self.preset(), open(a[a.index("-o") + 1], "w"))
            return done
        if a[0] == "writes":
            return done                                      # room for as many as asked for
        self.writes += 1
        done.stdout = "verified"
        if self.writes in self.drop:
            return done
        if a[0] == "set-model":
            opt = dict(zip(a[1:], a[2:]))
            self.block = (int(opt["--model-id"]), int(opt.get("--kind", 1)), hx_ctl.parse_params(opt["--params"]))
        elif a[0] == "load-preset":
            grid = json.load(open(a[1]))["preset"]["0"]["22"]
            if not self.input_stays:
                self.input, self.gate = grid[0]["20"]["5"], grid[0]["20"]["7"]["4"][0]
            b = grid[1]["20"]
            self.block = b and (b["24"]["25"], b["9"], b["11"]["4"])
        return done


class Audio:
    """subprocess for hx_freqresp: `takes` are the recordings to come, each (samples or None, the recorder's exit status[,
    the player's]) or a function of the helper's command that plays, giving that. The last one repeats."""
    PIPE, DEVNULL, TimeoutExpired = subprocess.PIPE, subprocess.DEVNULL, subprocess.TimeoutExpired

    def __init__(self, takes):
        self.takes, self.made, self.running, self.cmds = list(takes), 0, [], []

    def next(self, play):
        t = self.takes[min(self.made, len(self.takes) - 1)]
        return t(play) if callable(t) else t

    def Popen(self, cmd, **k):
        self.cmds.append(cmd)
        p = Process(self, cmd)
        self.running.append(p)
        return p

    def finish(self):
        """Both helpers are started: what the recorder leaves."""
        rec = next(p for p in self.running if p.recorder)
        play = next((p for p in self.running if not p.recorder), None)
        y, status, *more = self.next(play.cmd if play else None)
        if y is not None:
            write_wav(rec.cmd[3], y)
        rec.returncode = status
        if play:
            play.returncode = more[0] if more else 0
        self.made += 1
        self.running = []


class Process:
    def __init__(self, audio, cmd):
        self.audio, self.cmd, self.returncode = audio, cmd, None
        self.recorder = cmd[0].endswith("record_mac")

    def communicate(self, timeout=None):
        if self.returncode is None:
            self.audio.finish()
        return "", "no input" if self.returncode else ""

    def wait(self, timeout=None):
        self.communicate()
        return self.returncode

    def poll(self):
        return self.returncode

    def kill(self):
        self.returncode = -9


def noise_take(secs, level=-40.0, lag=1234, gain=1.0):
    return gain * fr.noise(int((secs + 1) * RATE), level)[lag:lag + int(secs * RATE)]


def install(monkeypatch, takes, unit=None):
    audio = Audio(takes)
    monkeypatch.setattr(fr, "subprocess", audio)
    monkeypatch.setattr(fr, "time", types.SimpleNamespace(sleep=lambda s: None, strftime=lambda f: "2026-01-01 00:00"))
    if unit:
        monkeypatch.setattr(fr.hs, "run", unit.run)
        monkeypatch.setattr(fr.hs, "alive", lambda tries=1: True)
    return audio
