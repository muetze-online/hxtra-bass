#!/usr/bin/env python3
"""Build stage (NAM_DSP_OPT=1 in build_floor2.py): nocaseguy's bit-exact DSP rewrites at the Helix Floor's Entry 2 addresses.

usage: stage_dsp_opt.py IN.l6ia OUT.l6ia PORT.json [--only a,b] [--without a,b]

Runs after the NAM kernel is in Entry 2 (the rewrites touch other routines). Each group's stock bytes are hashed in the image first
(dsp_opt_port.apply), the new parcels are written in place, Entry 2 keeps its length. See dsp_opt_port.py and DSP_OPT.md.
check(pre, post, ...) reads the result back: every entry but Entry 2 byte for byte the input's, and Entry 2's raw bytes the
input's but at the parcels the selected groups set, which hold exactly their new values (run on every output here; the
NAM Full tests run it on a build's kept input, s4 + PREOPT: build_floor2 --keep-preopt).
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from upstream import TOOLS  # noqa: E402
sys.path.insert(0, TOOLS)
import l6ia  # noqa: E402
import dsp_opt_port  # noqa: E402


PREOPT = ".preopt"                 # build_floor2 --keep-preopt keeps its s4 as it was before this stage under this suffix


def _chosen(port, only, without):
    return [g for g in port["groups"] if (not only or g["name"] in only) and not (without and g["name"] in without)]


def _payload(data, e):
    return data[e["payload_off"]: e["payload_off"] + e["payload_len"]]


def _differ(a, b, block=1 << 16):
    """The indexes at which the equal-length a and b differ: equal blocks are skipped, only a differing block is walked."""
    out = []
    for lo in range(0, len(a), block):
        x, y = a[lo:lo + block], b[lo:lo + block]
        if x != y:
            out += [lo + i for i in range(len(x)) if x[i] != y[i]]
    return out


def check(pre, post, port, only=None, without=None, applied=None):
    """post (an L6IA's bytes) is pre with this stage's rewrites and nothing else: the same entry count; every entry but Entry 2
    byte for byte pre's; Entry 2 the same length, its raw bytes pre's but at the stream bytes of the parcels the selected
    groups set (dsp_opt_port.Ldr: where the last loading block holds each), and those parcels hold exactly the groups' new
    values; that Entry 2 is also what dsp_opt_port.apply makes of pre's (applied: the result of that apply on pre's Entry 2,
    when the caller has it; else it is made here). -> dict(parcels, bytes_changed)."""
    ep, eq = l6ia.parse(pre), l6ia.parse(post)
    n = len(ep)
    assert len(eq) == n, "the entry count changed"
    other = [k for k in range(n) if k != 2 and _payload(pre, ep[k]) != _payload(post, eq[k])]
    assert not other, f"entries {other} changed (the DSP rewrites change Entry 2 only)"
    a, b = _payload(pre, ep[2]), _payload(post, eq[2])
    assert len(a) == len(b), "Entry 2 changed length"
    want = {p: v for g in _chosen(port, only, without) for p, v in g["set"]}
    img = dsp_opt_port.Ldr(a)
    at = {}
    for p, v in want.items():
        o = img.where[p]
        at[o], at[o + 1] = v & 0xFF, v >> 8 & 0xFF
    diff = _differ(a, b)
    stray = [i for i in diff if i not in at]
    assert not stray, f"Entry 2 differs at {len(stray)} bytes outside the rewritten parcels, first {[hex(i) for i in stray[:4]]}"
    wrong = sorted({i for i, v in at.items() if b[i] != v})
    assert not wrong, f"{len(wrong)} bytes of rewritten parcels are not the groups' values, first {[hex(i) for i in wrong[:4]]}"
    if applied is None:
        applied = dsp_opt_port.apply(a, port, only, without)[0]
    assert applied == b, "Entry 2 is not dsp_opt_port.apply's result on the input's"
    return dict(parcels=len(want), bytes_changed=len(diff))


def main():
    a = sys.argv[1:]
    if len(a) < 3:
        sys.exit(__doc__)
    src, out, port_file = a[0], a[1], a[2]

    def opt(name):
        return set(a[a.index(name) + 1].split(",")) if name in a else None
    data = open(src, "rb").read()
    e = l6ia.parse(data)[2]
    e2 = data[e["payload_off"]: e["payload_off"] + e["payload_len"]]
    port = json.load(open(port_file, encoding="utf-8"))
    new, groups, parcels = dsp_opt_port.apply(e2, port, opt("--only"), opt("--without"))
    assert len(new) == len(e2), "Entry 2 changed length"
    img, _, _ = l6ia.rebuild_archive(data, {2: l6ia.swap32(new)})
    c = check(data, img, port, opt("--only"), opt("--without"), applied=new)      # (new: apply's result on this Entry 2)
    open(out, "wb").write(img)
    print(f"DSP rewrites read back: every entry but Entry 2 unchanged; Entry 2 differs at {c['bytes_changed']} bytes, all "
          f"inside the {c['parcels']} rewritten parcels, each the group's value")
    print(f"DSP rewrites (nocaseguy): {groups} groups, {parcels} parcels changed in place in Entry 2 ({len(e2):#x} bytes, unchanged length)")


if __name__ == "__main__":
    main()
