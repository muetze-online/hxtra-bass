"""tools/floor_choice.py: the choice of Floor features, the base it leads to, and what is said when it cannot be built.
Without firmware: every feature alone, every pair and a few thousand selections of the features that take room are resolved;
the conflicts named are real and as small as they get; no text names a
base. Gegenproben with made-up data: a feature with a need, a clash, too much room, freed room (what a new feature enters).
With the base images (HELIX_FLOOR_HXF, HXTRA_FLOOR_BASE): ROOM is what the images have, and each base's largest choice is
built through the command line. Every pair as a real build: Werkzeuge/Firmware/floor_paare.py (workshop repository), 2026-12-23.
Not covered: the unit."""
import itertools
import os
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import floor_budget as fb  # noqa: E402
import floor_choice as fc  # noqa: E402
import floor_overlay as fo  # noqa: E402
import kit_patch_amp as kp  # noqa: E402

VARS = {"stock": "HELIX_FLOOR_HXF", "unbound": "HXTRA_FLOOR_BASE"}


def needs(base):
    """What the features take on base: floor_budget.NEEDS, or its own table for the base with NAM once there is one."""
    return fb.needs_on(fc.room(base)) if hasattr(fb, "needs_on") else fb.NEEDS


BLOCK3 = {n for n, need in needs("unbound").items() if need.get("block3", 0) > fo.BASES["unbound"]["block3"]}    # not beside NAM
PAIRS = [c for n in (1, 2) for c in itertools.combinations(fc.CHOICES, n)]


def image(base):
    p = os.environ.get(VARS[base])
    if not p or not os.path.exists(p):
        pytest.skip(f"{VARS[base]} not set")
    return p


def test_every_feature_has_its_place():
    """A floor_overlay feature is a choice or added by itself, not both; needs, clashes and rooms name what exists."""
    built = {c for c, ch in fc.CHOICES.items() if ch.build}
    assert built | set(fc.AUTO) == set(fo.FEATURES) and not built & set(fc.AUTO)
    assert set(fb.NEEDS) <= set(fo.FEATURES)
    for ch in fc.CHOICES.values():
        assert set(ch.needs) <= set(fc.CHOICES) and set(ch.has) <= set(fo.BASES) and (ch.build or ch.has)
    assert all(group <= set(fc.CHOICES) and set(bases or ()) <= set(fo.BASES) for group, bases in fc.CLASHES)
    assert set(fc.ROOM) == set(fo.BASES)
    assert len({ch.title for ch in fc.CHOICES.values()}) == len(fc.CHOICES)


def test_no_choice_brings_the_test_page():
    """Virtual Test is for trying the engine on a unit: no selection on either base builds it."""
    for ids in [[k] for k in fc.CHOICES] + [list(fc.CHOICES)]:
        for base in fo.BASES:
            assert 'virtual_test' not in (fc.features(ids, base) or ())


@pytest.mark.parametrize("ids", PAIRS, ids=lambda c: "choice-" + "+".join(c))      # a bare "nam" is conftest's marker
def test_singles_and_pairs(ids):
    """NAM leads to the Unbound base, everything else to the stock one; only NAM with DSP code in Block 3 is refused."""
    plan = fc.resolve(list(ids))
    refused = "nam" in ids and set(ids) & BLOCK3
    assert plan.ok == (not refused)
    if refused:
        assert plan.conflicts == [list(ids)] and not plan.features
        return
    assert plan.base == ("unbound" if "nam" in ids else "stock")
    assert set(plan.chosen) == set(ids) | ({"dist_mix"} if "auto_gain" in ids else set())
    assert set(plan.added) == set(plan.chosen) - set(ids)
    assert "nam" not in plan.features and "splash" in plan.features
    assert plan.features == [f for f in fo.FEATURES if f in plan.features] == fo.with_menu(plan.features)
    assert ("screen_mirror" in plan.features) == ("screen_mirror" in ids and "nam" not in ids)


def test_selections_that_take_room():
    """Selections of NAM and the features with NEEDS, those of up to three, all but up to three, and 2 000 between (every one of them
    would be twice as many with each new feature): built on the stock base where they fit without NAM, else on the Unbound one
    where they fit, else refused, by floor_budget.check on the features written out here. (The other features take nothing, so
    they change no answer.)"""
    ids, rng = [c for c in fc.CHOICES if c == "nam" or c in fb.NEEDS], random.Random(3)

    def over(names, base):
        return bool(fb.check(fc.room(base), sorted(names)))
    few = [set(c) for n in range(4) for c in itertools.combinations(ids, n)]
    for sel in few + [set(ids) - c for c in few] + [set(rng.sample(ids, rng.randint(4, len(ids) - 4))) for _ in range(2000)]:
        closed = sel | ({"dist_mix"} if "auto_gain" in sel else set())
        base = fc.base_for(sel)
        stock_ok = "nam" not in closed and not over(closed, "stock")
        unbound_ok = not over(closed - {"nam", "screen_mirror"}, "unbound")
        assert base == ("stock" if stock_ok else "unbound" if unbound_ok else None), sel
        assert (base is None) == ("nam" in sel and bool(sel & BLOCK3)), sel


@pytest.mark.parametrize("bases", [("stock",), ("unbound",), ("stock", "unbound")], ids="+".join)
def test_clashes_leave_no_group_out(new, monkeypatch, bases):
    """fc.clashes looks only at the features that take what is short; here against every selection of ten, some of which share a copy,
    with less and less room."""
    new("a", dict(block3=20, m4=900))
    new("b", dict(block3=20), needs=("a",))
    new("c", dict(meta=30_000, m4=1_500))
    new("d", {}, needs=("c",))
    new("freed", dict(meta=-8_000), auto=lambda base, names: base == "unbound")
    ids, rng, found = ["nam", "click", "fx_gate", "gr", "auto_gain", "dist_mix", "a", "b", "c", "d"], random.Random(4), []
    ids, pinned = fc.ordered(ids), {b: fc.room(b) for b in fo.BASES}
    every = [frozenset(s) for n in range(1, len(ids) + 1) for s in itertools.combinations(ids, n)]
    every = [s for s in every if set(fc.closure(s)) == s]
    for _ in range(40):
        less = {b: {r: v if isinstance(v, bool) or r == "strings_back" else int(v * rng.choice((1, 1, 0.5, 0.1, 0.02))) for r, v in pinned[b].items()}
                for b in pinned}
        monkeypatch.setattr(fc, "room", less.get)
        good = {s for s in every if any(fc.fits(fc.ordered(s), b) for b in bases)}
        if any(s < g for g in good for s in set(every) - good):
            continue                            # one more feature makes room (click beside gr, floor_budget.SHARED): no groups say that
        groups = [set(g) for g in fc.clashes(ids, bases)]
        assert not any(g < h for g in groups for h in groups)
        for s in every:
            assert (s in good) == (not any(g <= s for g in groups)), (less, s)
        found.append(len(groups))
    assert len(found) > 9 and len(set(found)) > 3


def test_clashes_take_no_time_where_nothing_is_short(monkeypatch):
    """What every feature takes at once fits on the base with NAM: a handful of looks, not one for each selection."""
    looks, fits = [], fc.fits
    monkeypatch.setattr(fc, "fits", lambda *a: looks.append(a) or fits(*a))
    assert fc.fits(fc.ordered(fc.CHOICES), "unbound"), "something is short now: count anew"
    looks.clear()
    assert fc.clashes(list(fc.CHOICES), ("stock", "unbound")) == [] and len(looks) < 50


def test_conflicts_are_all_named(new):
    """Everything chosen: one line for each feature that has to go beside NAM; without them the choice is built."""
    new("big", dict(block3=100))
    new("other", dict(block3=100))
    plan, out = fc.resolve(list(fc.CHOICES)), BLOCK3 | {"big", "other"}
    assert not plan.ok and {tuple(sorted(c)) for c in plan.conflicts} == {tuple(sorted(("nam", c))) for c in out}
    assert fc.resolve([c for c in fc.CHOICES if c not in out]).base == "unbound"
    assert fc.resolve([c for c in fc.CHOICES if c != "nam"]).base == "stock"


def test_blocked(new):
    """What a page greys out: with NAM the features it leaves no room, with one of them NAM, else nothing."""
    new("big", dict(block3=100))
    assert fc.blocked(["nam", "gr"]) == {c: ["nam", c] for c in fc.CHOICES if c in BLOCK3 | {"big"}}
    assert fc.blocked(["big", "gr"]) == {"nam": ["nam", "big"]}
    assert fc.blocked(["gr"]) == {} == fc.blocked([])


def test_messages(new):
    new("big", dict(block3=100))
    assert fc.resolve(["nam", "big"]).messages("de") == ["NAM A2 Lite passt nicht zusammen mit BIG."]
    assert fc.message(["nam", "click"], about="click") == "Metronome block does not go together with NAM A2 Lite."
    assert fc.message(["nam", "click", "gr"]) == "NAM A2 Lite does not go together with Metronome block and GR Meter."
    assert fc.message(["gr"], "de") == "GR Meter ist auf dem Helix Floor nicht möglich."
    shown = " ".join([ch.title for ch in fc.CHOICES.values()] + [t for lang in fc.TEXT.values() for t in lang.values()]).lower()
    assert not any(word in shown for word in ("stock", "unbound", "base", "basis", "block 3"))


def test_unknown():
    with pytest.raises(ValueError, match="unknown feature.*nope"):
        fc.resolve(["gr", "nope"])


@pytest.fixture
def new(monkeypatch):
    """Enters a made-up feature, as a new one is: its patch, its needs, its choice."""
    monkeypatch.setattr(fo, "FEATURES", dict(fo.FEATURES))
    monkeypatch.setattr(fc, "CHOICES", dict(fc.CHOICES))
    monkeypatch.setattr(fb, "NEEDS", dict(fb.NEEDS))
    monkeypatch.setattr(fc, "AUTO", dict(fc.AUTO))

    def enter(name, take, auto=None, **choice):
        fo.FEATURES[name] = lambda d: d
        fb.NEEDS[name] = take
        if auto:
            fc.AUTO[name] = auto
        else:
            fc.CHOICES[name] = fc.Choice(name.upper(), **choice)
    return enter


def test_new_feature_needs_another(new):
    """A feature that needs another brings it, and beside NAM the message names what was chosen, not what it brings."""
    new("big", dict(block3=100))
    new("small", {}, needs=("big",))
    plan = fc.resolve(["small"])
    assert plan.added == ["big"] and plan.features[-2:] == ["big", "small"]
    assert fc.resolve(["nam", "small"]).conflicts == [["nam", "small"]]


def test_new_feature_too_large(new):
    """Two features that fit alone but not together, and one that fits nowhere."""
    new("a", dict(block3=2000))
    new("b", dict(block3=2000))
    new("c", dict(block3=4000))
    assert fc.resolve(["a"]).ok and fc.resolve(["b"]).ok
    assert fc.resolve(["a", "b", "gr"]).conflicts == [["a", "b"]]
    assert fc.resolve(["c", "gr"]).messages() == ["C is not possible on the Helix Floor."]
    assert fc.blocked(["a"]) == {"nam": ["nam", "a"], "b": ["a", "b"], "c": ["c"]}


def test_group_of_three(new):
    """Three that fit two by two: named together, none of the others with them."""
    for n in "abc":
        new(n, dict(block3=1500))
    assert fc.resolve(["a", "b"]).ok and fc.resolve(["gr", "a", "b", "c"]).conflicts == [["a", "b", "c"]]


def test_falls_back_to_the_other_base(new):
    """What only the second base has room for is built there, and the plan says that NAM comes with it."""
    room = fc.room("unbound")["meta"] + fc.room("unbound")["strings_back"] - (fb.NEEDS["gr"]["meta"] - 105_104)
    assert room > fc.room("stock")["meta"] - fb.NEEDS["gr"]["meta"]
    new("a", dict(meta=room))
    plan = fc.resolve(["gr", "a"])
    assert plan.base == "unbound" and plan.extra == ["nam", "screen_mirror"]


def test_clash(new, monkeypatch):
    """Not together on one base only: with NAM refused, without it built."""
    monkeypatch.setattr(fc, "CLASHES", [({"gr", "bpm"}, ("unbound",))])
    assert fc.resolve(["gr", "bpm"]).base == "stock"
    assert fc.resolve(["nam", "gr", "bpm", "tuner"]).conflicts == [["nam", "gr", "bpm"]]


def test_freed_room(new):
    """A patch that frees Block 3 beside NAM, negative NEEDS under AUTO: one feature then goes with NAM, two still do not."""
    new("freed", dict(block3=-400), auto=lambda base, names: base == "unbound")
    new("a", dict(block3=300))
    new("b", dict(block3=300))
    assert "freed" in fc.resolve(["nam", "a"]).features and "freed" not in fc.resolve(["a"]).features
    assert fc.resolve(["nam", "a", "b"]).conflicts == [["nam", "a", "b"]]


@pytest.mark.firmware
@pytest.mark.parametrize("base", VARS)
def test_room_is_the_images(base):
    """ROOM and the pins against the base image: after a new base pin this says what to enter."""
    free = fb.free(kp.load_l6ia_from_any(image(base))[0], fo.BASES[base])
    assert {r: fc.room(base)[r] for r in free} == free


@pytest.mark.firmware
@pytest.mark.parametrize("base", VARS)
def test_largest_choice_builds(new, monkeypatch, tmp_path, capsys, base):
    """The largest choice of each base through the command line: floor_overlay's budget, integrity check and partition guard
    pass, and what is printed names no base."""
    image("stock"), image("unbound")
    ids = [c for c in fc.CHOICES if (c not in BLOCK3 if base == "unbound" else c != "nam")]
    out = tmp_path / "out.hxf"
    monkeypatch.setattr(sys, "argv", ["floor_choice.py", ",".join(ids), "-o", str(out)])
    fc.main()
    text = capsys.readouterr().out
    assert f"MD5 {fo.md5(out)}" in text and "unbound" not in text.lower() and "stock" not in text.lower()
    new("big", dict(block3=100))
    monkeypatch.setattr(sys, "argv", ["floor_choice.py", "nam,big", "-o", str(tmp_path / "no.hxf")])
    with pytest.raises(SystemExit, match="^NAM A2 Lite does not go together with BIG.$"):
        fc.main()
    assert not (tmp_path / "no.hxf").exists()
