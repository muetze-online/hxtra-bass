#!/usr/bin/env python3
"""floor_cache.py - m4cache-floor.json: all the setup page needs to offer the Helix Floor (web/floor.js, web/floor-worker.js), made at a
release, as tools/m4cache.py makes the HX Stomp's. The page has no list of the Floor's features of its own: it shows what is in here.

  floor_cache.py <Helix_Floor_v3.80.0_0x7d01f5efb.hxf> [-o m4cache-floor.json] [--release v1.0.0] [--jobs N] [--quick]
                 --quick   leave out the pairs (about 3 minutes, for trying the page; a release takes about half an hour)

A new feature is data only: floor_choice.CHOICES (its title, `needs`; `web`, `ticked` for the page), and here ABOUT, its text on the page.

What is in it:
  choices   [{id, title, needs, ticked, about}] of the features the page offers, in the order shown
  clashes   the smallest groups that cannot be built from the user's file (floor_choice.clashes): the page greys out what would complete one
  boot      the text under the boot screen's picture
  text      floor_choice.TEXT, the sentences about them
  modules   what each M4 module assembles to (tools/m4asm.py HX_M4_CACHE): the page has no clang
  sources   the files the build reads, for the page to load
  md5       the finished file's MD5 by choice: none, the ticked ones, all, each alone, all but each, and each pair. The page says whether its file is
            the same; for another choice it can only check the checksums, as there are 2 ** n of them
Every one of those files is built twice: the patches with clang, which gives the modules, then the whole file through them as the page
does it (tools/floor_web.py). A module missing fails here. That the command floor_choice.py makes the same file: tests/test_floor_web.py.
"""
import argparse
import concurrent.futures as cf
import contextlib
import functools
import hashlib
import io
import itertools
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import floor_choice as fc  # noqa: E402
import floor_overlay as fo  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import m4asm  # noqa: E402
import m4cache  # noqa: E402
import patch_floor_splash  # noqa: E402

UNIT = 'Helix_Floor'
BASES = ('stock',)                  # the bases the page can build on: what the user drops there is Line 6's file

ABOUT = {                           # id -> what it does, on the page: a sentence or two; a feature without shows its title alone
    'dist_mix': dict(en='Freq, Mode and Mix on every mono distortion block: distort only the highs, the lows or all of it, and blend in the clean signal.',
                     de='Freq, Mode und Mix an jedem Mono-Distortion-Block: nur die Höhen, nur die Tiefen oder alles verzerren und das saubere Signal zumischen.'),
    'auto_gain': dict(en='A switch in the Global Settings for the level match of Distortion Mix. Without it the match is always on.',
                      de='Ein Schalter in den Global Settings für den Pegelausgleich von Distortion Mix. Ohne ihn ist der Ausgleich immer an.'),
    'di_blend': dict(en='A knob on each Output block that adds the unprocessed input to what the block sends out.',
                     de='Ein Regler an jedem Output-Block, der das unbearbeitete Eingangssignal zum Ausgang mischt.'),
    'fx_gate': dict(en='Gate, Threshold and Decay on the FX Loop and Return blocks: a noise gate on what comes back. Off by default.',
                    de='Gate, Threshold und Decay an den Blöcken FX Loop und Return: ein Noise Gate für das, was zurückkommt. Ab Werk aus.'),
    'gate_sidechain': dict(en='The Noise Gate block can listen to the input instead of its own signal, so it opens and closes cleanly behind a distortion.',
                           de='Der Block Noise Gate kann auf den Eingang hören statt auf sein eigenes Signal und öffnet und schließt so auch hinter einer Verzerrung sauber.'),
    'click': dict(en='A metronome as a block (Volume/Pan), in the preset’s tempo.',
                  de='Ein Metronom als Block (Volume/Pan), im Tempo des Presets.'),
    'phones': dict(en='A block (Send/Return) that sends its place in the signal flow to the headphones.',
                   de='Ein Block (Send/Return), der seine Stelle im Signalweg auf den Kopfhörer gibt.'),
    'midi_block': dict(en='A block (Modulation) that sends a MIDI CC or PC when it turns on or off and when the preset loads.',
                       de='Ein Block (Modulation), der einen MIDI-CC oder -PC sendet, wenn er an- oder ausgeht und wenn das Preset lädt.'),
    'transient_shaper': dict(en='Line 6’s hidden Transient Shaper in the model list, under Dynamics.',
                             de='Der versteckte Transient Shaper von Line 6 in der Modellliste unter Dynamics.'),
    'gr': dict(en='Lights on the Home screen show each compressor’s gain reduction. Switched on per compressor (Mtr Size).',
               de='Lichter auf dem Home-Bildschirm zeigen die Pegelabsenkung jedes Kompressors. Je Kompressor einzuschalten (Mtr Size).'),
    'dsp_meter': dict(en='The DSP cost of each block under its icon and the sum of each path in the title bar.',
                      de='Die DSP-Kosten jedes Blocks unter seinem Symbol und die Summe jedes Pfads in der Titelzeile.'),
    'dsp_browser': dict(en='Each model’s DSP cost in per cent in the model list.',
                        de='Die DSP-Kosten jedes Modells in Prozent in der Modellliste.'),
    'inst_level': dict(en='An input level for each of seven instruments, picked in the Global Settings, and a finer Guitar Pad in the preset.',
                       de='Ein Eingangspegel für jedes von sieben Instrumenten, gewählt in den Global Settings, und ein feineres Guitar Pad im Preset.'),
    'volume_off': dict(en='Global Settings > Ins/Outs > Volume Knob Controls can be Off: the VOLUME knob then moves no output.',
                       de='Global Settings > Ins/Outs > Volume Knob Controls kennt auch Off: Der VOLUME-Knopf ändert dann keinen Ausgang.'),
    'bpm': dict(en='The tempo on the Home screen, with a dot that flashes in time.',
                de='Das Tempo auf dem Home-Bildschirm, mit einem Punkt, der im Takt blinkt.'),
    'breathing_line': dict(en='The line across the Home screen moves. Off by default.',
                           de='Die Linie auf dem Home-Bildschirm bewegt sich. Ab Werk aus.'),
    'tap_color': dict(en='The TAP switch’s ring in another colour.',
                      de='Der Ring des TAP-Schalters in einer anderen Farbe.'),
    'preset_color': dict(en='The ring of the current preset’s switch in another colour.',
                         de='Der Ring am Schalter des aktuellen Presets in einer anderen Farbe.'),
    'long_press': dict(en='Hold a Stomp footswitch for a second action: tuner, snapshot or preset up and down.',
                       de='Einen Stomp-Fußschalter halten löst eine zweite Aktion aus: Tuner, Snapshot oder Preset vor und zurück.'),
    'tuner': dict(en='The tuner opens on a tap instead of a hold, and its settings can be locked.',
                  de='Der Tuner öffnet sich auf Antippen statt Halten, und seine Einstellungen lassen sich sperren.'),
}


def offered():
    return [c for c, ch in fc.CHOICES.items() if ch.web]


def key(ids):
    """The name of a choice in md5: its ids with those they need, in floor_choice's order."""
    return '+'.join(fc.closure(ids))


def pinned(quick=False):
    """The choices whose MD5 the page knows, each with what it needs, that can be built."""
    ids = offered()
    some = [(), tuple(ids), tuple(c for c in ids if fc.CHOICES[c].ticked)]
    some += itertools.combinations(ids, 1)
    some += [tuple(c for c in ids if i not in fc.closure([c])) for i in ids]        # all but i and what needs it
    if not quick:
        some += itertools.combinations(ids, 2)
    closed = dict.fromkeys(tuple(fc.closure(c)) for c in some)
    return [c for c in closed if any(fc.fits(c, b) for b in BASES)]


@functools.lru_cache(maxsize=1)
def image(stock):
    return kp.load_l6ia_from_any(stock)[0]


def modules(stock, ids):
    """{m4asm.key: {code, symbols}} of every module the patches of a choice assemble with clang."""
    out, assemble = {}, m4asm.assemble_module

    def keep(src, include=()):
        k = m4asm.key(src, include)
        if k not in out:
            code, symbols = assemble(src, include)
            out[k] = {'code': bytes(code).hex(), 'symbols': symbols}
        return bytes.fromhex(out[k]['code']), out[k]['symbols']

    m4asm.assemble_module = keep
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            fo.overlay(image(stock), fc.features(ids, BASES[0]))
    finally:
        m4asm.assemble_module = assemble
    return out


def built(stock, ids, cache):
    """(MD5, files read) of the finished file of a choice, built as the page does."""
    with tempfile.TemporaryDirectory() as d:
        out, read = os.path.join(d, 'out.hxf'), os.path.join(d, 'sources.json')
        r = subprocess.run([sys.executable, os.path.join(HERE, 'floor_web.py'), ','.join(ids), stock, out, cache, '--sources', read],
                           capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(f'floor_cache: the build of {key(ids) or "no feature"} failed:\n{r.stdout}{r.stderr}')
        with open(out, 'rb') as f, open(read) as g:
            return hashlib.md5(f.read()).hexdigest(), json.load(g)


def make(stock, release=None, n=None, quick=False, only=None, also=None):
    """m4cache-floor.json's content, n processes at once. only: the choices to know the MD5 of (default: pinned). also: choices whose
    modules it holds too (default: the quick ones), as one can differ with what else is chosen (the Breathing Line's beside the GR
    Meter). 100 random choices needed no other module than the quick ones' 23 (2026-12-24)."""
    if os.environ.get(m4asm.CACHE):
        raise SystemExit(f'floor_cache: unset {m4asm.CACHE}: this assembles with clang')
    stock = os.path.abspath(stock)
    if fo.md5(stock) != fo.BASES[BASES[0]]['md5']:
        raise SystemExit(f'floor_cache: {stock} is not the stock Helix Floor 3.80.0 file')
    every, n = only or pinned(quick), n or m4cache.jobs()
    mods, sources = {}, set()
    with cf.ProcessPoolExecutor(n) as pool:
        for part in m4cache._all(pool, modules, [(stock, c) for c in dict.fromkeys([*every, *(pinned(True) if also is None else also)])], 'Floor modules'):
            mods.update(part)
    mods = dict(sorted(mods.items()))
    with tempfile.TemporaryDirectory() as d:
        cache = os.path.join(d, 'm4cache-floor.json')
        with open(cache, 'w') as f:
            json.dump({'modules': mods}, f)
        with cf.ThreadPoolExecutor(n) as pool:
            files = m4cache._all(pool, built, [(stock, c, cache) for c in every], 'Floor builds')
    for _, read in files:
        sources.update(read)
    return {'unit': UNIT, 'release': release,
            'stock': {'file': fo.BASES[BASES[0]]['file'], 'md5': fo.BASES[BASES[0]]['md5']},
            'boot': patch_floor_splash.TEXT,
            'choices': [{'id': c, 'title': fc.CHOICES[c].title, 'needs': list(fc.CHOICES[c].needs),
                         'ticked': fc.CHOICES[c].ticked, 'about': ABOUT.get(c, {})} for c in offered()],
            'clashes': fc.clashes(offered(), BASES), 'text': fc.TEXT,
            'md5': {key(c): md5 for c, (md5, _) in zip(every, files)}, 'sources': sorted(sources), 'modules': mods}


def write(cache, out):
    with open(out, 'w') as f:
        json.dump(cache, f, separators=(',', ':'), ensure_ascii=False)
    print(f'[+] Wrote {out}: {len(cache["choices"])} features, {len(cache["modules"])} modules, {len(cache["md5"])} known files')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('stock', help='the stock Helix Floor 3.80.0 .hxf')
    ap.add_argument('-o', '--out', default=os.path.join(HERE, '..', 'm4cache-floor.json'))
    ap.add_argument('--release', help='the release tag it is made for, shown on the page')
    ap.add_argument('--jobs', type=m4cache.job_count, help=f'processes at once (default {m4cache.jobs()})')
    ap.add_argument('--quick', action='store_true')
    a = ap.parse_args()
    cache = make(a.stock, a.release, a.jobs, a.quick)
    write(cache, a.out)


if __name__ == '__main__':
    main()
