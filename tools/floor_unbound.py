#!/usr/bin/env python3
"""floor_unbound.py - the base of a Helix Floor build with NAM A2 Lite, made from Line 6's own file: runs the scripts of HX Unbound
Floor in unbound/ (its files at COMMIT, unchanged) with our settings, ENV. The result is floor_overlay.BASES['unbound'] or an error.

  floor_unbound.py <Helix_Floor_v3.80.0_0x7d01f5efb.hxf> -o base.hxf

tools/floor_choice.py runs it when NAM is chosen, on the setup page too (tools/floor_web.py). It needs neither clang nor any package.
The steps are those of that repository's build_floor2.py for these settings, without its tests (they need numpy models and minutes).
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
UNBOUND = os.path.join(os.path.dirname(HERE), 'unbound')
sys.path.insert(0, HERE)
import floor_overlay  # noqa: E402

COMMIT = 'd2aa6b1e19d36278a6b80abfcc2cb9840ad6fec1'
ENV = dict(NAM_KERNEL='nam_floor5', NAM_MAX_BLOCKS='16', NAM_DIAG='1', NAM_PAIR='1', NAM_NOSENT='1', NAM_LB_B0='2', NAM_DSP_COST='3250',
           NAM_SCREEN_MIRROR='1', NAM_CLK_STOP='1', NAM_TUNER_TRAILS='1', NAM_TABLES_SDRAM='1', METRONOME='0', BROWSE='0')
THEIRS = ('NAM_', 'HX_', 'SSIM_', 'METRONOME', 'BROWSE')       # what their scripts read: only ENV is set for them
FLOOR = 'helix-floor/floor/'


def run(script, *args):
    """One of their scripts; its output."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(THEIRS)}
    r = subprocess.run([sys.executable, os.path.join(UNBOUND, script), *args], capture_output=True, text=True,
                       env={**env, **ENV, 'PYTHONDONTWRITEBYTECODE': '1'})
    if r.returncode:
        sys.exit(f'floor_unbound.py: {os.path.basename(script)} failed\n{r.stdout}{r.stderr}')
    return r.stdout


def make(stock, out):
    """Writes the base made from the file stock to the file out."""
    if floor_overlay.md5(stock) != floor_overlay.BASES['stock']['md5']:
        sys.exit(f'floor_unbound.py: {stock} is not the stock Helix Floor 3.80.0 file')
    with tempfile.TemporaryDirectory() as d:
        def image(n):
            return os.path.join(d, f's{n}.l6ia')

        def stage(n, script, *args):            # image n -> n + 1; 90 MB each, in memory on the page: one at a time
            run(script, image(n), image(n + 1), *args)
            os.remove(image(n))
        run('tools/hxf.py', 'unpack', stock, image(0))
        for n, name in enumerate(('stage_slots2', 'stage_model', 'stage_kernel', 'stage_main')):
            stage(n, f'{FLOOR}{name}.py')
        if 'ALL OK' not in run('tools/l6ia_verify.py', image(4)):
            sys.exit('floor_unbound.py: the image failed its check')
        stage(4, f'{FLOOR}stage_dsp_opt.py', os.path.join(UNBOUND, FLOOR, 'dsp_opt_floor.json'))
        packed = os.path.join(d, 'base.hxf')     # at out only once it is the pinned one
        run(f'{FLOOR}floor_hxf.py', 'pack', image(5), packed, '--donor', stock)
        if floor_overlay.md5(packed) != floor_overlay.BASES['unbound']['md5']:
            sys.exit(f'floor_unbound.py: the result is not the pinned one (MD5 {floor_overlay.md5(packed)})')
        shutil.move(packed, out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('stock')
    ap.add_argument('-o', '--out', required=True)
    a = ap.parse_args()
    make(os.path.abspath(a.stock), os.path.abspath(a.out))
    print('NAM A2 Lite added')


if __name__ == '__main__':
    main()
