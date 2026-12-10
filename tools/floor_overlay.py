#!/usr/bin/env python3
"""floor_overlay.py - HXtra bass features for the Helix Floor 3.80.0, laid over a pinned HX Unbound Floor image.

The Floor build does not start from Line 6's stock file, as build.py does for the HX Stomp, but from an image built by
HX Unbound Floor (github.com/Suddl3/hx-unbound-floor): its NAM A2 Lite for the Floor's two DSPs is the base, our
features are a layer on top (decision 2026-12-07). The base is pinned by commit, build options and MD5 (BASE below):
build it with that repository's builder (the setup page with every option off, or build_floor2.py with the options
listed) and pass the file. Any other base is refused, so the addresses each feature checks hold.

  floor_overlay.py <unbound-base.hxf> -o <out.hxf> [--features a,b]   (HX_FLOOR_FEATURES: the same list)

Steps: unpack, each feature in FEATURES order (Entry 0 and the others as L6IA payloads), every integrity field
(tools/l6ia_verify.py), every entry against its flash partition (tools/partition_guard.py, the Floor's own table),
pack with the base as donor (Unbound sets the container header itself: with the stock file as donor the same payload
packs to a different file). With no feature the output is the base byte for byte (tests/test_floor_overlay.py).

Each feature is a function taking and returning the L6IA bytes, with its Floor addresses in its own module's device
block and an assert on the bytes it replaces (Bauen-und-Release: Geräteabhängiges bündeln):

  dist_mix   Distortion Mix (the Stomp's HX_DIST_XOVER, tools/patch_dist.py): Freq, Mode and Mix on the mono
             distortions, the same preset ids, knobs and ranges as on the Stomp, so a block copies between the units.
             Without the Auto-Gain setting (no room for its DSP code beside Unbound's NAM): auto gain always on, the
             Stomp's default (patch_dist device block).
"""
import argparse
import hashlib
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kit_patch_amp as kp  # noqa: E402
import partition_guard  # noqa: E402
import patch_dist  # noqa: E402

# The pinned base (device block): HX Unbound Floor main at 9a20bfccab9d (2026-12-09), its setup page with every
# option off (mix ""), i.e. build_floor2.py with NAM_DSP_OPT=1
# NAM_KERNEL=nam_floor5 NAM_MAX_BLOCKS=16 NAM_DIAG=1 NAM_PAIR=1 NAM_NOSENT=1 NAM_LB_B0=2 NAM_DSP_COST=3250
# NAM_SCREEN_MIRROR=1 NAM_CLK_STOP=1. Its NAM A2 Lite block has preset ID 380; Table 1 moved to SRAM (824 rows).
# That commit drops two DSP rewrites that froze the unit when Non-Linear reverb was loaded (Unbound #66). It did not
# update floor-web/floor-worker.js's REFERENCE[""] (still the older pin's), so the MD5 below is from our own build,
# checked against the older pin's image: only Entry 2 differs, and every differing byte is the stock one.
BASE = dict(commit="9a20bfccab9d", md5="a739f2c31de12b8963c8131a3df8843b")

FEATURES = {          # name -> function(l6ia bytes) -> l6ia bytes, applied in this order
    'dist_mix': lambda l6: patch_dist.patch_dist(l6),
}


def md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest()


def overlay(l6ia, names):
    """The base's L6IA with the named features applied, in FEATURES order."""
    unknown = sorted(set(names) - set(FEATURES))
    if unknown:
        raise SystemExit(f"floor_overlay.py: unknown feature(s) {', '.join(unknown)}; known: {', '.join(FEATURES) or 'none'}")
    for name, fn in FEATURES.items():
        if name in names:
            l6ia = fn(l6ia)
    return l6ia


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("base", help="the pinned HX Unbound Floor image (.hxf)")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--features", default=os.environ.get("HX_FLOOR_FEATURES", ""))
    a = ap.parse_args()
    got = md5(a.base)
    if got != BASE["md5"]:
        sys.exit(f"{a.base}: MD5 {got}, not the pinned HX Unbound Floor base {BASE['md5']} (commit {BASE['commit']})")
    names = [n for n in a.features.split(",") if n]
    data, _ = kp.load_l6ia_from_any(a.base)
    data = overlay(data, names)
    work = a.out + ".l6ia"
    open(work, "wb").write(data)
    try:
        r = subprocess.run([sys.executable, os.path.join(HERE, "l6ia_verify.py"), work], capture_output=True, text=True)
        if "ALL OK" not in r.stdout:
            sys.exit("floor_overlay.py: the image failed its check\n" + r.stdout)
        bad, lines = partition_guard.check(data)
        print("\n".join(lines))
        if bad:
            sys.exit("PARTITION GUARD: " + "; ".join(bad))
        subprocess.run([sys.executable, os.path.join(HERE, "hxf.py"), "pack", work, a.out, "--donor", a.base], check=True)
    finally:
        os.remove(work)
    print(f"\nDone: {a.out} (features: {', '.join(names) or 'none'}), MD5 {md5(a.out)}")


if __name__ == "__main__":
    main()
