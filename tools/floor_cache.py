#!/usr/bin/env python3
"""floor_cache.py - m4cache-floor.json: all the setup page needs to offer the Helix Floor (web/floor.js, web/floor-worker.js), made at a
release, as tools/m4cache.py makes the HX Stomp's. The page has no list of the Floor's features of its own: it shows what is in here.

  floor_cache.py <Helix_Floor_v3.80.0_0x7d01f5efb.hxf> [-o m4cache-floor.json] [--release v1.0.0] [--jobs N] [--quick]
                 --quick   leave out the pairs (about 10 minutes, for trying the page; a release takes about three quarters of an hour)

A new feature is data only: floor_choice.CHOICES (its title, `needs`; `web`, `ticked` for the page), and here ABOUT, its text on the page.

What is in it:
  choices   [{id, title, needs, ticked, about, picture}] of the features the page offers, in the order shown
  clashes   the smallest groups that cannot be built from the user's file (floor_choice.clashes): the page greys out what would complete one
  boot      the text under the boot screen's picture
  text      floor_choice.TEXT, the sentences about them
  modules   what each M4 module assembles to (tools/m4asm.py HX_M4_CACHE): the page has no clang
  sources   the files the build reads, for the page to load
  md5       the finished file's MD5 by choice: none, the ticked ones, all, each alone and all but each, all this with and without NAM, and each pair.
            The page says whether its file is the same; for another choice it can only check the checksums, as there are 2 ** n of them
Every one of those files is built twice: the patches with clang, which gives the modules, then the whole file through them as the page
does it (tools/floor_web.py). A module missing fails here. That the command floor_choice.py makes the same file: tests/test_web_floor.py.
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
import floor_unbound  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import m4asm  # noqa: E402
import m4cache  # noqa: E402
import patch_floor_splash  # noqa: E402

UNIT = 'Helix_Floor'
BASES = tuple(fo.BASES)             # the bases the page can build on, all made from Line 6's file, the one the user drops there

PICTURES = {'phones': 'floor-phones'}        # id -> the picture under its text: docs/assets/<name>-<en or de>.svg
ABOUT = {                           # id -> what it does, on the page: a sentence or two; a feature without shows its title alone
    'nam': dict(en='Plays captures of real amps (Neural Amp Modeler) as a block under Amp. Up to two per path; each takes about a third of the path’s DSP.',
                de='Spielt Captures echter Verstärker (Neural Amp Modeler) als Block unter Amp. Bis zu zwei je Pfad; jeder braucht etwa ein Drittel der DSP-Leistung des Pfads.'),
    'dist_mix': dict(en='Freq, Mode and Mix on every mono distortion block: distort only the highs, the lows or all of it, and blend in the clean signal.',
                     de='Freq, Mode und Mix an jedem Mono-Distortion-Block: nur die Höhen, nur die Tiefen oder alles verzerren und das saubere Signal zumischen.'),
    'auto_gain': dict(en='A switch in the Global Settings for the level match of Distortion Mix, off by default. Without it the match is always on.',
                      de='Ein Schalter in den Global Settings für den Pegelausgleich von Distortion Mix, ab Werk aus. Ohne ihn ist der Ausgleich immer an.'),
    'di_blend': dict(en='A knob on each Output block that adds the unprocessed input to what the block sends out.',
                     de='Ein Regler an jedem Output-Block, der das unbearbeitete Eingangssignal zum Ausgang mischt.'),
    'fx_gate': dict(en='Gate, Threshold and Decay on the FX Loop and Return blocks: a noise gate on what comes back. Off by default.',
                    de='Gate, Threshold und Decay an den Blöcken FX Loop und Return: ein Noise Gate für das, was zurückkommt. Ab Werk aus.'),
    'gate_sidechain': dict(en='The Noise Gate block can listen to the input instead of its own signal, so it opens and closes cleanly behind a distortion.',
                           de='Der Block Noise Gate kann auf den Eingang hören statt auf sein eigenes Signal und öffnet und schließt so auch hinter einer Verzerrung sauber.'),
    'click': dict(en='A metronome as a block (Volume/Pan), in the preset’s tempo.',
                  de='Ein Metronom als Block (Volume/Pan), im Tempo des Presets.'),
    'phones': dict(en='A block (Send/Return) that sends its place in the signal flow to the headphones, with every Phones Monitor value: Multi, 1/4", XLR and the new Dry (dry guitar) and Input play along with it. With the new HP Block the headphones play the Phones blocks alone. Dry Thru sets what goes on to the outputs, not to the headphones; with Multi they play the outputs too, so it is heard there as well.',
                   de='Ein Block (Send/Return), der seine Stelle im Signalweg auf den Kopfhörer gibt, und zwar bei jedem Wert von Phones Monitor: Multi, 1/4", XLR und die neuen Werte Dry (trockene Gitarre) und Input erklingen zusätzlich zum Block. Nur beim neuen Wert HP Block spielt der Kopfhörer allein die Phones-Blöcke. Dry Thru regelt, was zu den Ausgängen weitergeht, nicht zum Kopfhörer; bei Multi spielt er die Ausgänge mit, dann ist es auch dort zu hören.'),
    'midi_block': dict(en='A block (Modulation) that sends a MIDI CC or PC when it turns on or off and when the preset loads.',
                       de='Ein Block (Modulation), der einen MIDI-CC oder -PC sendet, wenn er an- oder ausgeht und wenn das Preset lädt.'),
    'transient_shaper': dict(en='Line 6’s hidden Transient Shaper in the model list, under Dynamics.',
                             de='Der versteckte Transient Shaper von Line 6 in der Modellliste unter Dynamics.'),
    'gr': dict(en='Lights on the Home screen show each compressor’s gain reduction. Switched on per compressor (Mtr Size).',
               de='Lichter auf dem Home-Bildschirm zeigen die Pegelabsenkung jedes Kompressors. Je Kompressor einzuschalten (Mtr Size).'),
    'dsp_meter': dict(en='The DSP cost of each block under its icon and the sum of each path in the title bar.',
                      de='Die DSP-Kosten jedes Blocks unter seinem Symbol und die Summe jedes Pfads in der Titelzeile.'),
    'overload_guard': dict(en='When a preset overloads a DSP, the sound drops out for a moment instead of the unit hanging, and the Home screen says so.',
                           de='Überlastet ein Preset einen DSP, setzt kurz der Ton aus, statt dass das Gerät hängt, und der Home-Bildschirm meldet es.'),
    'io_meter': dict(en='Bars on the Home screen for the input and one output (1/4", XLR, Digital or USB), 2.5 dB per segment, with their loudness as a number if you like. The output is measured behind the Level of the Output blocks; the VOLUME knob, Global EQ, the digital output’s level, and Mic/Line and Instrument/Line act later and are not shown. Off by default.',
                     de='Balken auf dem Home-Bildschirm für den Eingang und einen Ausgang (1/4", XLR, Digital oder USB), 2,5 dB je Segment, auf Wunsch mit der Lautheit als Zahl. Gemessen wird der Ausgang hinter dem Level der Output-Blöcke; VOLUME-Knopf, Global EQ, der Pegel des Digitalausgangs sowie Mic/Line und Instrument/Line wirken erst danach und sind nicht zu sehen. Ab Werk aus.'),
    'dsp_browser': dict(en='Each model’s DSP cost in per cent in the model list.',
                        de='Die DSP-Kosten jedes Modells in Prozent in der Modellliste.'),
    'inst_level': dict(en='An input level for each of seven instruments, picked in the Global Settings, and a finer Guitar Pad in the preset.',
                       de='Ein Eingangspegel für jedes von sieben Instrumenten, gewählt in den Global Settings, und ein feineres Guitar Pad im Preset.'),
    'volume_off': dict(en='Global Settings > Ins/Outs > Volume Knob Controls can be Off: the VOLUME knob then moves no output.',
                       de='Global Settings > Ins/Outs > Volume Knob Controls kennt auch Off: Der VOLUME-Knopf ändert dann keinen Ausgang.'),
    'bpm': dict(en='The tempo on the Home screen, with a dot that flashes in time. Size, colour and the dot’s side are settings.',
                de='Das Tempo auf dem Home-Bildschirm, mit einem Punkt, der im Takt blinkt. Größe, Farbe und Seite des Punkts sind einstellbar.'),
    'exp_display': dict(en='The positions of two of the pedals EXP 1, EXP 2 and EXP 3 on the Home screen, as two bars at the right edge with their numbers. On Auto, a pedal in the EXP 3 jack always shows, with the one of EXP 1 and EXP 2 the built-in pedal is not on. Off by default.',
                        de='Die Stellungen von zwei der Pedale EXP 1, EXP 2 und EXP 3 auf dem Home-Bildschirm, als zwei Balken am rechten Rand mit Zahlen. Mit „Auto“ erscheint ein Pedal an der Buchse EXP 3 immer, dazu dasjenige von EXP 1 und EXP 2, auf dem das eingebaute Pedal gerade nicht steht. Ab Werk aus.'),
    'breathing_line': dict(en='The line across the Home screen moves. Off by default.',
                           de='Die Linie auf dem Home-Bildschirm bewegt sich. Ab Werk aus.'),
    'tap_color': dict(en='The TAP switch’s ring in another colour.',
                      de='Der Ring des TAP-Schalters in einer anderen Farbe.'),
    'preset_color': dict(en='The ring of the current preset’s switch in another colour.',
                         de='Der Ring am Schalter des aktuellen Presets in einer anderen Farbe.'),
    'long_press': dict(en='Hold a Stomp footswitch for a second action, set for each one: tuner, preset, snapshot, Global EQ or one of five virtual footswitches FS13–FS17. Off by default.',
                       de='Einen Stomp-Fußschalter halten löst eine zweite Aktion aus, für jeden einzeln wählbar: Tuner, Preset, Snapshot, Global EQ oder einer von fünf virtuellen Schaltern FS13–FS17. Ab Werk aus.'),
    'looper': dict(en='Two settings for the 1 Switch Looper’s footswitch: play a stopped loop on the release, and a longer double press to stop. Stock by default.',
                   de='Zwei Einstellungen für den Fußschalter des 1 Switch Looper: Abspielen erst beim Loslassen und ein längerer Doppeldruck zum Stoppen. Ab Werk wie bei Line 6.'),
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
    bring = tuple(c for c in ids if not fc.CHOICES[c].build)        # NAM: it takes another base, where the modules differ
    own = tuple(c for c in ids if c not in bring)
    some = [(), own, tuple(c for c in own if fc.CHOICES[c].ticked), *itertools.combinations(own, 1)]
    some += [tuple(c for c in own if i not in fc.closure([c])) for i in own]        # all but i and what needs it
    some += [(b, *c) for b in bring for c in some]
    if not quick:
        some += itertools.combinations(ids, 2)
    closed = dict.fromkeys(tuple(fc.closure(c)) for c in some)
    return [c for c in closed if any(fc.fits(c, b) for b in BASES)]


@functools.lru_cache(maxsize=1)
def image(path):
    return kp.load_l6ia_from_any(path)[0]


def modules(files, ids):
    """{m4asm.key: {code, symbols}} of every module the patches of a choice assemble with clang. files: {base: its file}."""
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
            base = fc.base_for(ids)
            fo.overlay(image(files[base]), fc.features(ids, base))
    finally:
        m4asm.assemble_module = assemble
    return out


def built(stock, ids, cache, nam=None):
    """(MD5, files read) of the finished file of a choice, built as the page does; nam: NAM's base, if made before."""
    with tempfile.TemporaryDirectory() as d:
        out, read = os.path.join(d, 'out.hxf'), os.path.join(d, 'sources.json')
        r = subprocess.run([sys.executable, os.path.join(HERE, 'floor_web.py'), ','.join(ids), stock, out, cache, '--sources', read, *(['--nam', nam] if nam else [])],
                           capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(f'floor_cache: the build of {key(ids) or "no feature"} failed:\n{r.stdout}{r.stderr}')
        with open(out, 'rb') as f, open(read) as g:
            return hashlib.md5(f.read()).hexdigest(), json.load(g)


def check_stock(path):
    """path, absolute; anything but the stock Helix Floor file is refused."""
    path = os.path.abspath(path)
    if not os.path.isfile(path) or fo.md5(path) != fo.BASES['stock']['md5']:
        raise SystemExit(f'floor_cache: {path} is not the stock Helix Floor 3.80.0 file')
    return path


def make(stock, release=None, n=None, quick=False, only=None, also=None):
    """m4cache-floor.json's content, n processes at once. only: the choices to know the MD5 of (default: pinned). also: choices whose
    modules it holds too (default: the quick ones), as one can differ with what else is chosen (the Breathing Line's beside the GR
    Meter). 100 random choices needed no other module than the quick ones' 23 (2026-12-24)."""
    if os.environ.get(m4asm.CACHE):
        raise SystemExit(f'floor_cache: unset {m4asm.CACHE}: this assembles with clang')
    if os.environ.get('HX_SPLASH_TEXT'):     # the page would show it as the boot text; its builds drop it (floor_web.OURS)
        raise SystemExit('floor_cache: unset HX_SPLASH_TEXT: the page builds with the default boot text')
    stock = check_stock(stock)
    every, n = only or pinned(quick), n or m4cache.jobs()
    every = sorted(every, key=lambda c: BASES.index(fc.base_for(c)))     # so a process reads each base's image once
    mods, sources = {}, set()
    with tempfile.TemporaryDirectory() as d:
        nam, cache = os.path.join(d, 'nam.hxf'), os.path.join(d, 'm4cache-floor.json')
        floor_unbound.make(stock, nam)
        with cf.ProcessPoolExecutor(n) as pool:
            some = dict.fromkeys([*every, *(pinned(True) if also is None else also)])
            for part in m4cache._all(pool, modules, [(dict(stock=stock, unbound=nam), c) for c in some], 'Floor modules'):
                mods.update(part)
        mods = dict(sorted(mods.items()))
        with open(cache, 'w') as f:
            json.dump({'modules': mods}, f)
        with cf.ThreadPoolExecutor(n) as pool:
            files = m4cache._all(pool, built, [(stock, c, cache, nam) for c in every], 'Floor builds')
        whole = [c for c in every if fc.base_for(c) == 'unbound'][:1]       # and one with its base made as the page does, for the files that reads
        for c in whole:
            md5, read = built(stock, c, cache)
            if md5 != dict(zip(every, files))[c][0]:
                raise SystemExit(f'floor_cache: {key(c)} differs with its base made in the same process')
            sources.update(read)
    for _, read in files:
        sources.update(read)
    return {'unit': UNIT, 'release': release,
            'stock': {'file': fo.BASES['stock']['file'], 'md5': fo.BASES['stock']['md5']},
            'boot': patch_floor_splash.TEXT,
            'choices': [{'id': c, 'title': fc.CHOICES[c].title, 'needs': list(fc.CHOICES[c].needs),
                         'ticked': fc.CHOICES[c].ticked, 'about': ABOUT.get(c, {}),
                         'picture': PICTURES.get(c, '')} for c in offered()],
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
