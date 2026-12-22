"""tools/floor_dsp_room.py: where fx_gate and gate_sidechain put their DSP code on each Floor base (HELIX_FLOOR_HXF,
HXTRA_FLOOR_BASE), and that the dead run in Block 2 is refused when it is not what it was checked to be.

What the code does there: test_floor_gate.py and test_floor_sidechain.py (on_unbound). ssim keeps code and data apart, so
that they don't share a word is checked here. Not covered: the unit; a computed address into the run."""
import os
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'tools' / 'sharc'))

import floor_budget as bud  # noqa: E402
import floor_dsp_room as room  # noqa: E402
import floor_overlay as fo  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import l6ia  # noqa: E402
import patch_floor_gate as fg  # noqa: E402
import patch_floor_sidechain as fs  # noqa: E402
import visa_dis  # noqa: E402
from patch_autogain import registry_row  # noqa: E402

pytestmark = pytest.mark.firmware
RUN, GATES = room.DeadRun, ['fx_gate', 'gate_sidechain']


def load(var):
    p = os.environ.get(var)
    if not p or not os.path.exists(p):
        pytest.skip(f'{var} not set')
    return kp.load_l6ia_from_any(p)[0]


def entry2(data):
    e = l6ia.parse(data)[2]
    return data[e['payload_off']: e['payload_off'] + e['payload_len']]


@pytest.fixture(scope='module')
def unbound():
    data = load('HXTRA_FLOOR_BASE')
    return data, fo.overlay(data, GATES)


def test_the_run_is_the_same_on_the_stock_image():
    """The room is Block 3 there, with the Metronome too; the run's own check passes as well."""
    data = load('HELIX_FLOOR_HXF')
    assert room.of(data) is room.of(fo.overlay(data, ['click'])) is room.Block3
    RUN.check(data, entry2(data), RUN.lo, RUN.hi, 'test')


def test_places(unbound):
    """On Unbound the two take 291 and 366 of the run's 797 words, one under the other, code and data apart; nothing else of
    ours is in Block 2, and the last LDR block on each word is ours."""
    data, out = unbound
    assert room.of(data) is room.of(out) is RUN
    assert (RUN.lo, RUN.hi) == (0xc0000 + (RUN.SHORT[0] - 0x180000) // 2, 0xc0000 + (RUN.SHORT[1] - 0x180000) // 2)
    (g_dm, g_pm), (s_dm, s_pm) = fg.place(RUN), fs.place(RUN)
    (g_nd, g_np), (s_nd, s_np) = fg.dsp_size(), fs.dsp_size()
    even = lambda n: n + (n & 1)  # noqa: E731
    parts = [(s_dm, s_dm + s_nd), (RUN.nw(s_pm), RUN.nw(s_pm + even(s_np))),
             (g_dm, g_dm + g_nd), (RUN.nw(g_pm), RUN.nw(g_pm + even(g_np)))]
    assert all(a[1] <= b[0] for a, b in zip(parts, parts[1:])) and RUN.lo <= parts[0][0] and parts[-1][1] <= RUN.hi
    assert (fg.cost(RUN), fs.cost(RUN)) == (bud.NEEDS['fx_gate']['block3'], bud.NEEDS['gate_sidechain']['block3']) == (291, 366)
    in2 = lambda d: [s for s in room.spans(entry2(d), RUN.nw) if 0xc0000 <= s[2] < 0xe0000]  # noqa: E731
    old, new = in2(data), in2(out)
    ours = [s for s in new if s not in old]
    assert sorted(s[2:] for s in ours) == parts
    assert max(new.index(s) for s in old) < min(new.index(s) for s in ours), 'the stock code loads first'


def test_nothing_else_names_the_run(unbound):
    """In the base's Entry 2 no instruction outside the run and no DM word names an address in it but the rows of USERS."""
    img = visa_dis.parse_entry2(entry2(unbound[0]))
    pm = range(RUN.pm_at(RUN.lo), RUN.pm_at(RUN.hi) + 2)
    hit = lambda v: v in range(*RUN.SHORT) or RUN.lo <= v < RUN.hi or v in pm  # noqa: E731
    found = []
    for start in (s for s in img.sw if s - 1 not in img.sw):
        while start in img.sw:
            i = visa_dis.decode(img.sw, start)
            if start not in range(*RUN.SHORT) and any(hit(int(h, 16)) for h in re.findall('0x([0-9a-f]+)', i.text)):
                found.append((hex(start), i.text))
            start += len(i.parcels)
    for a, w in img.pm.items():
        text = visa_dis.isa_text(w, a) or ''
        if any(hit(int(h, 16)) for h in re.findall('0x([0-9a-f]+)', text)):
            found.append((hex(a), text))
    assert not found
    rows = {registry_row(entry2(unbound[0]), p)[0] for p in RUN.USERS}
    assert {a & ~7 for a, v in img.dm.items() if hit(v)} == rows


def test_refusals(unbound, monkeypatch):
    """Other code in the run, a graph with one of its primitives, words already taken."""
    data, out = unbound
    lo, hi = fg.place(RUN)[0], RUN.nw(RUN.top())
    with pytest.raises(SystemExit, match='overlaps'):
        RUN.check(out, entry2(out), lo, hi, 'test')
    monkeypatch.setattr(RUN, 'USERS', RUN.USERS + (fg.READER,))
    with pytest.raises(SystemExit, match='not dead, a graph has primitive 0x2618'):
        fg.patch(data, log=lambda *_: None)
    monkeypatch.undo()
    monkeypatch.setattr(RUN, 'MD5', '0' * 32)
    with pytest.raises(SystemExit, match='stock code'):
        fs.patch(data, log=lambda *_: None)


def test_needs_on_unbound(unbound):
    """The budget takes the gates' words from the run and counts no copy of Entry 4's strings; what they add to dist_mix's
    image stays within that."""
    data, _ = unbound
    base = fo.BASES['unbound']
    free = bud.free(data, base)
    want = lambda r: sum(bud.need(free, n, r, bud.NEEDS) for n in GATES) - bud.shared(r, GATES, free['strings_moved'])  # noqa: E731
    assert not bud.check(free, GATES) and (want('block3'), want('block2'), free['block2']) == (0, 657, 797)
    assert want('meta') == 4_736 + 616
    a, b = (fo.overlay(data, ['dist_mix'] + n) for n in ([], GATES))
    size = lambda d, i: len(kp.get_entry_swapped(d, i))  # noqa: E731
    assert size(b, 2) - size(a, 2) <= want('entry2')
    assert size(b, 5) - size(a, 5) <= want('db')
    assert size(b, 4) - size(data, 4) <= want('meta') + bud.NEEDS['dist_mix']['meta']


def test_builds_on_unbound(monkeypatch, tmp_path):
    """Through floor_overlay's main on the pinned base: budget, integrity check, partition guard, packing."""
    path = os.environ.get('HXTRA_FLOOR_BASE')
    if not path or not os.path.exists(path) or fo.md5(path) != fo.BASES['unbound']['md5']:
        pytest.skip('HXTRA_FLOOR_BASE not the pinned base')
    out = tmp_path / 'out.hxf'
    monkeypatch.setattr(sys, 'argv', ['floor_overlay.py', path, '-o', str(out), '--features',
                                      'dist_mix,auto_gain,' + ','.join(GATES)])
    fo.main()
    data = kp.load_l6ia_from_any(str(out))[0]
    code = visa_dis.parse_entry2(entry2(data))
    pm = fg.place(RUN)[1]
    assert registry_row(entry2(data), fg.READER)[1][5] in range(pm, RUN.top()) and pm in code.pm
