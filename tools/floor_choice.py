#!/usr/bin/env python3
"""floor_choice.py - which Helix Floor features go together, and which base image a choice of them is built on.

You choose features (CHOICES, NAM A2 Lite among them), never a base (muetze 2026-12-23): the base follows from the choice.
resolve() takes the first of floor_overlay.BASES, in their order, that has or can build every chosen feature and has the
room for them (floor_budget). NAM comes with the Unbound base only, so with NAM it is that one, else the stock base while the
choice fits there. A choice no base takes gives conflicts: the smallest groups of chosen features that do not go together,
named by their titles. No message names a base or a resource.

  floor_choice.py --list                    every feature: its id, its title and what it does not go together with
  floor_choice.py nam,gr,bpm                whether the choice can be built; exit 1 with the conflicts if not
  floor_choice.py nam,gr,bpm -o out.hxf     and build it (tools/floor_overlay.py) from Line 6's file, --stock or
                                            HELIX_FLOOR_HXF. With NAM its base is made from that file first
                                            (tools/floor_unbound.py), unless --nam or HXTRA_FLOOR_BASE names it; the
                                            base's own screen mirror works only when screen_mirror is chosen too

Adding a feature is data only:
  1. floor_overlay.FEATURES: its patch; floor_budget.NEEDS: what it takes, measured on both bases, the larger value
  2. CHOICES here: its id and title; `needs` for a feature it cannot do without
  3. CLASHES here: features that do not go together for another reason than room (the same hook, a setting's place)
A feature nobody chooses (menu, label_color, a fix every build gets, a patch that frees room, with negative NEEDS) goes into
AUTO instead, with the condition it is added under.

ROOM holds what floor_budget.free() reads from the two base images, so a choice is resolved without any firmware file (the
setup page, the tests). tests/test_floor_choice.py checks it against the images, and builds what the rules promise.
Rules against real builds, every feature alone and every pair on both bases: Werkzeuge/Firmware/floor_paare.py (workshop
repository). No part of this has run on a unit: it decides what is built, the images are checked by floor_overlay.
"""
import argparse
import itertools
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import floor_budget  # noqa: E402
import floor_overlay  # noqa: E402
import patch_floor_virtual  # noqa: E402


@dataclass(frozen=True)
class Choice:
    title: str              # as the user reads it
    build: bool = True      # False: no patch of ours, only a base in `has` brings it
    has: tuple = ()         # the bases that have it already: there it is not built
    needs: tuple = ()       # ids it cannot be built without: added by themselves
    web: bool = True        # the setup page offers it (tools/floor_cache.py)
    ticked: bool = True     # and ticks it to begin with


CHOICES = {                 # id (floor_overlay's feature name, but nam) -> Choice, in the order they are shown and named
    'nam': Choice('NAM A2 Lite', build=False, has=('unbound',), ticked=False),
    'dist_mix': Choice('Distortion Mix'),
    'auto_gain': Choice('Distortion Mix: Auto-Gain switch', needs=('dist_mix',)),
    'di_blend': Choice('DI Blend'),
    'fx_gate': Choice('Noise gate in the FX Loop and Return blocks'),
    'gate_sidechain': Choice('Input Sidechain on the Noise Gate block'),
    'click': Choice('Metronome block'),
    'phones': Choice('Phones block', ticked=False),
    'midi_block': Choice('MIDI block', ticked=False),
    'transient_shaper': Choice('Transient Shaper block'),
    'gr': Choice('GR Meter'),
    'dsp_meter': Choice('DSP Usage'),
    'overload_guard': Choice('Overload Guard'),
    'io_meter': Choice('I/O Meters'),
    'dsp_browser': Choice('DSP costs in the model browser'),
    'inst_level': Choice('Instrument Level'),
    'volume_off': Choice('Volume knob Off'),
    'bpm': Choice('BPM Display'),
    'exp_display': Choice('EXP Display'),
    'breathing_line': Choice('Breathing Line'),
    'tap_color': Choice('Tap LED Color'),
    'preset_color': Choice('Preset LED Color'),
    'long_press': Choice('Long Press'),
    'looper': Choice('Looper footswitch'),
    'tuner': Choice('Tuner Activation and Lock'),
    'screen_mirror': Choice('Screen mirror', has=('unbound',), web=False),     # for developers, as on the HX Stomp's page
}

VIRTUAL = set(patch_floor_virtual.SETTINGS) - {'label_color'}   # features with virtual settings that a user chooses
LABELLED = VIRTUAL | set(floor_overlay.WITH_SETTINGS) | {'dist_mix', 'di_blend', 'fx_gate', 'gate_sidechain'}

AUTO = {                    # floor_overlay feature -> whether a build of these features (a set) on this base gets it
    'virtual': lambda base, names: bool(names & LABELLED),            # label_color's setting is one
    'virtual_test': lambda base, names: False,          # a page for testing the virtual settings: not for users
    'menu': lambda base, names: bool(names & LABELLED),
    'label_color': lambda base, names: bool(names & LABELLED),        # refuses an image with nothing of ours to colour
    'save_fix': lambda base, names: True,
    'store_repair': lambda base, names: True,
    'hang_guard': lambda base, names: True,
    'edit_keep': lambda base, names: True,
    'update_screen': lambda base, names: True,          # does nothing without a feature on the Home paint
    'nam_title': lambda base, names: base == 'unbound',
    'blocks_off': lambda base, names: 'click' in names,
    'splash': lambda base, names: True,
}

CLASHES = []                # ({ids}, bases it holds on, or None for every one): not together for another reason than room

ROOM = {                    # floor_budget.free() of each base, less what floor_overlay.BASES pins (block3, m4, mirror); nam: the base has
                            # NAM's kernel, where a feature's DSP code may take other room (floor_budget.needs_on, once it is there)
    'stock': dict(entry2=16_960, meta=211_980, db=3_513_292, blob0=99_124, strings_back=0, nam=False),
    'unbound': dict(entry2=5_820, meta=55_672, db=1_475_116, blob0=93_042, strings_back=105_472, nam=True),
}

TEXT = {
    'en': dict(clash='{a} does not go together with {b}.', alone='{a} is not possible on the Helix Floor.', last=' and '),
    'de': dict(clash='{a} passt nicht zusammen mit {b}.', alone='{a} ist auf dem Helix Floor nicht möglich.', last=' und '),
}


@dataclass
class Plan:
    chosen: list                                        # ids, with those added by `needs`, in CHOICES order
    added: list = field(default_factory=list)           # of these, the ones the user did not choose
    base: str = None                                    # a floor_overlay.BASES name, None when nothing takes the choice
    features: list = field(default_factory=list)        # floor_overlay's --features
    extra: list = field(default_factory=list)           # ids the base brings though nobody chose them
    conflicts: list = field(default_factory=list)       # [ids that do not go together], each as small as it gets

    @property
    def ok(self):
        return self.base is not None

    def messages(self, lang='en'):
        return [message(c, lang) for c in self.conflicts]


def room(base):
    """floor_budget.free() of a pinned base, without its image."""
    return {**ROOM[base], **{r: floor_overlay.BASES[base][r] for r in ('block3', 'm4', 'mirror')}}


def ordered(ids):
    return [c for c in CHOICES if c in ids]


def closure(ids):
    """ids and everything they need, in CHOICES order."""
    unknown = sorted(set(ids) - set(CHOICES))
    if unknown:
        raise ValueError(f"unknown feature(s) {', '.join(unknown)}; known: {', '.join(CHOICES)}")
    out, todo = set(), list(ids)
    while todo:
        c = todo.pop()
        if c not in out:
            out.add(c)
            todo += CHOICES[c].needs
    return ordered(out)


def features(ids, base):
    """The floor_overlay features to build for ids on base, in its order; None when the base has no way to one of them."""
    if any(base not in CHOICES[c].has and not CHOICES[c].build for c in ids):
        return None
    names = {c for c in ids if base not in CHOICES[c].has}
    names |= {a for a, when in AUTO.items() if when(base, frozenset(names))}
    return [f for f in floor_overlay.FEATURES if f in names]


def fits(ids, base):
    """Whether base takes ids (closed under needs)."""
    if any(group <= set(ids) and (bases is None or base in bases) for group, bases in CLASHES):
        return False
    names = features(ids, base)
    return names is not None and not floor_budget.check(room(base), names)


def base_for(ids):
    """The base ids are built on, None when no base takes them."""
    ids = closure(ids)
    return next((b for b in floor_overlay.BASES if fits(ids, b)), None)


def smallest(ids, keep=()):
    """A group of ids no base takes, from which none can go (keep stays): ids themselves must not fit."""
    group = ordered(ids)
    for c in reversed(ordered(ids)):                    # the first of CHOICES stay longest: a conflict names NAM where it can
        rest = [x for x in group if x != c]
        if c not in keep and base_for(rest) is None:
            group = rest
    return group


def conflicts(ids):
    """The groups that keep ids from being built; ids fit once each group has lost a feature other than its first."""
    left, out = ordered(ids), []
    while base_for(left) is None:
        group = smallest(left)
        out.append(group)
        gone = group[1:] or group
        left = [c for c in left if c not in gone]
    return out


def resolve(ids):
    """The Plan for the features chosen."""
    chosen = closure(ids)
    plan = Plan(chosen, added=[c for c in chosen if c not in ids], base=base_for(ids))
    if plan.ok:
        plan.features = features(chosen, plan.base)
        plan.extra = [c for c in CHOICES if plan.base in CHOICES[c].has and c not in chosen and c != 'screen_mirror']     # main() takes it out
    else:
        plan.conflicts = conflicts(ids)
    return plan


def blocked(ids):
    """{id: group} of the features that cannot join ids (which fit): the group it would be in, for greying them out."""
    return {c: smallest([*ids, c], keep=(c,)) for c in CHOICES if c not in ids and base_for([*ids, c]) is None}


def clashes(ids, bases):
    """The smallest groups of ids, each with what it needs, that none of bases takes: ids can be built where no group is all in it.
    (The setup page's rule, tools/floor_cache.py: it cannot ask base_for before Python is loaded.)"""
    def taken(group):
        return any(fits(ordered(group), b) for b in bases)
    if not taken(()):                                   # what every build gets is too much already: nothing can be chosen
        return [[c] for c in ordered(ids) if closure([c]) == [c]]
    limits, names = {i for group, _ in CLASHES for i in group}, {*ids, *closure(ids), *AUTO}
    short = {b: floor_budget.tight(room(b), names) for b in bases}      # every other resource suffices for all of ids: no group is about it

    def takes(c, b):
        """Whether c, or what AUTO adds for it, takes something short on b."""
        with_c = {c, *(a for a, when in AUTO.items() if when(b, frozenset({c})) and not when(b, frozenset()))}
        return any(floor_budget.needs_on(room(b)).get(n, {}).get(r) for n in with_c for r in short[b])
    takers = closure([c for c in ids if not CHOICES[c].build or c in limits or any(takes(c, b) for b in bases)])
    takers = [c for c in takers if c in ids]            # 2 ** n groups of them
    out = []
    for n in range(1, len(takers) + 1):
        for group in map(set, itertools.combinations(takers, n)):
            if set(closure(group)) == group and not any(set(o) <= group for o in out) and not taken(group):
                out.append(ordered(group))
    return out


def message(group, lang='en', about=None):
    """The sentence for a group that does not go together, about one of it (the first by default)."""
    t = TEXT[lang]
    about = about or group[0]
    others = [CHOICES[c].title for c in group if c != about]
    if not others:
        return t['alone'].format(a=CHOICES[about].title)
    return t['clash'].format(a=CHOICES[about].title, b=t['last'].join([', '.join(others[:-1]), others[-1]] if others[1:] else others))


def listing(lang):
    for c, ch in CHOICES.items():
        print(f'{c:17s}{ch.title}' + (f" (brings {', '.join(CHOICES[n].title for n in ch.needs)})" if ch.needs else ''))
        if base_for([c]) is None:
            print(' ' * 17 + message([c], lang))
            continue
        for group in blocked([c]).values():
            print(' ' * 17 + message(group, lang, c if c in group else None))


def run(script, *args):
    r = subprocess.run([sys.executable, os.path.join(HERE, script), *args], capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stdout + r.stderr)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('features', nargs='?', default='', help='ids, separated by commas (--list shows them)')
    ap.add_argument('--list', action='store_true')
    ap.add_argument('--lang', choices=TEXT, default='en')
    ap.add_argument('-o', '--out')
    ap.add_argument('--stock', default=os.environ.get('HELIX_FLOOR_HXF'))
    ap.add_argument('--nam', default=os.environ.get('HXTRA_FLOOR_BASE'))
    a = ap.parse_args()
    if a.list:
        return listing(a.lang)
    try:
        plan = resolve([c for c in a.features.split(',') if c])
    except ValueError as e:
        sys.exit(f'floor_choice.py: {e}')
    if not plan.ok:
        sys.exit('\n'.join(plan.messages(a.lang)))
    print('Features: ' + (', '.join(CHOICES[c].title for c in plan.chosen) or 'none'))
    for what, ids in (('Added, as another one needs it', plan.added), ('Comes with it', plan.extra)):
        if ids:
            print(f"{what}: {', '.join(CHOICES[c].title for c in ids)}")
    if not a.out:
        return
    with tempfile.TemporaryDirectory() as d:
        path = a.stock
        if plan.base == 'unbound':
            path = a.nam
            if not path and a.stock:
                path = os.path.join(d, 'nam.hxf')
                run('floor_unbound.py', a.stock, '-o', path)
        if not path:
            sys.exit('floor_choice.py: no firmware file: --stock or HELIX_FLOOR_HXF')
        run('floor_overlay.py', path, '-o', a.out, '--features', ','.join(plan.features),
            *(() if 'screen_mirror' in plan.chosen else ('--no-mirror',)))
    print(f'Done: {a.out}, MD5 {floor_overlay.md5(a.out)}')


if __name__ == '__main__':
    main()
