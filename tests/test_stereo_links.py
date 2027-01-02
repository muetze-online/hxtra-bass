"""tools/patch_stereo_links.py on the stock HX Stomp, HX Stomp XL and Helix Floor: what the knobs of the seven stereo blocks reach
before and after, that nothing else in the image changes, and the step's place in the three builds."""
import functools
import os
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'tools/sharc')]
import kit_patch_amp as kp  # noqa: E402
import l6ia  # noqa: E402
import patch_comp  # noqa: E402
import patch_stereo_links as links  # noqa: E402
import pmap  # noqa: E402

pytestmark = pytest.mark.firmware
UNITS = ('HX_STOMP_HXF', 'HX_STOMP_XL_HXF', 'HELIX_FLOOR_HXF', 'HXTRA_FLOOR_BASE')

# model -> {knob's node: the (member path, control) it reaches with the fix and not in stock}
GAINED = {
    'HD2_CompressorTransientShaperStereo': {0: {((17,), 1)}, 1: {((16,), 1)}},                    # Attack, Sustain: the right gains
    'HD2_DistHorizonDriveStereo': {73: {((60,), 3)}},                                              # Gate Range: the left gate
    'HD2_Compressor3BandCompStereo': {0: {((28,), 2)}},                                            # Lo X Freq: the left first filter
    'HD2_DistZeroAmpBassDIStereo': {0: {((17,), 4)}},                                              # Drive: one filter's Q
    'HD2_DistPrizeDriveStereo': {95: {((40,), 4), *(((42,), pid) for pid in (2, 3, 4, 5))}},       # Voltage
    'HD2_DistXenomorphFuzzStereo': {30: {((m,), pid) for m in (7, 10) for pid in (2, 3, 4, 5)}},    # Clipping: the right clippers
    'HD2_DelayCosmosEchoStereo': {n: {((53,), 3)} for n in (8, 41, 42, 64)},        # Time, its sync and note, Ramp: the right shelf's gain
}


@functools.lru_cache(maxsize=None)
def image(unit):
    path = os.environ.get(unit)
    if not path or not os.path.exists(path):
        pytest.skip(f'{unit} is not set')
    return kp.load_l6ia_from_any(path)[0]


@functools.lru_cache(maxsize=None)
def fixed(unit):
    return links.patch(image(unit), log=lambda *a: None)


@functools.lru_cache(maxsize=None)
def blobs(data):
    """(the blobs' entry number, {model: blob index}, [every blob])"""
    i, db, raw = links.entries(data)
    w = struct.unpack(f'<{len(raw) // 4}I', raw)
    rows = [w[w[3] + 2 * k: w[3] + 2 * k + 2] for k in range(w[2])]
    return i, {m['name']: m['blob_index'] for m in db['models']}, [w[at: at + n] for n, at in rows]


def blob(data, name):
    _, index, every = blobs(data)
    return every[index[name]]


def tables(b):
    """(the map's nodes {number: (operation, its data)}, its links)"""
    pm = b[6]
    nodes = {}
    for k in range(b[pm + 18]):
        row = b[pm + b[pm] + 10 * k: pm + b[pm] + 10 * k + 10]
        nodes[row[2]] = (row[3], pm + row[0])
    first = pm + b[pm + 4]
    return nodes, [tuple(b[first + 4 * k: first + 4 * k + 4]) for k in range(b[pm + 20])]


def reach(b):
    """{node without an input: the (member path, control) of every writer its value gets to}"""
    nodes, edges = tables(b)
    fed, out = {e[1] for e in edges}, {}
    for start in nodes:
        if start in fed or nodes[start][0] == 1:
            continue
        seen, new = {start}, {start}
        while new:
            new = {e[1] for e in edges if e[0] in new} - seen
            seen |= new
        out[start] = {(links.path_at(b, b[nodes[n][1]]), b[nodes[n][1] + 1]) for n in seen if nodes[n][0] == 1}
    return out


def records(b):
    """(the init records by value, [(type, the word it relocates)] of the relocations)"""
    init = [(links.path_at(b, b[at]), b[at + 1], b[b[at + 2]: b[at + 2] + 2], b[at + 3]) for at in range(b[10], b[10] + 4 * b[11], 4)]
    return init, [(b[at], b[b[at + 1]]) for at in range(b[4], b[4] + 2 * b[5], 2)]


@pytest.mark.parametrize('unit', UNITS)
@pytest.mark.parametrize('name', links.FIXES)
def test_every_knob_reaches_both_sides(unit, name):
    a, b = reach(blob(image(unit), name)), reach(blob(fixed(unit), name))
    assert set(a) == set(b)
    assert all(a[n] <= b[n] for n in a)
    assert {n: b[n] - a[n] for n in a if a[n] != b[n]} == GAINED[name]


@pytest.mark.parametrize('unit', UNITS)
def test_only_the_seven_blobs_change(unit):
    old, new = image(unit), fixed(unit)
    entry, index, a = blobs(old)
    assert blobs(new)[:2] == (entry, index)
    changed = [i for i in range(len(l6ia.parse(old))) if kp.get_entry_swapped(old, i) != kp.get_entry_swapped(new, i)]
    assert changed == [entry]
    b = blobs(new)[2]
    assert len(a) == len(b) and {k for k in range(len(a)) if a[k] != b[k]} == {index[n] for n in links.FIXES}
    was, now = (struct.unpack_from('<IIIIII', kp.get_entry_swapped(d, entry)) for d in (old, new))
    assert was[:3] == now[:3]           # the directory and Blob 0 may move: the next test


@pytest.mark.parametrize('unit', UNITS)
def test_the_blobs_keep_their_order_and_the_directory_its_place(unit):
    """A later add-model writes everything behind a moved directory anew and keeps of the stock blobs only Blob 0: none may lie there."""
    def order(data):
        raw = links.entries(data)[2]
        w = struct.unpack(f'<{len(raw) // 4}I', raw)
        rows = {k: w[w[3] + 2 * k: w[3] + 2 * k + 2] for k in range(w[2])}
        assert w[4] == rows[0][1] and w[5] == len(w) == max(n + at for n, at in rows.values())
        at = sorted((at, n) for n, at in rows.values())
        gaps = [b[0] - a[0] - a[1] for a, b in zip(at, at[1:])]
        return sorted([('directory', w[3]), *((k, r[1]) for k, r in rows.items())], key=lambda x: x[1]), gaps
    (was, holes), (new, now) = order(image(unit)), order(fixed(unit))
    assert [k for k, _ in was] == [k for k, _ in new] and holes == now and min(now) >= 0


@pytest.mark.parametrize('unit', UNITS)
@pytest.mark.parametrize('name', links.FIXES)
def test_init_records_and_relocations_keep_their_values(unit, name):
    a, b = blob(image(unit), name), blob(fixed(unit), name)
    (init, relocated), (init_new, relocated_new) = records(a), records(b)
    new_links, paths, writers, _ = links.FIXES[name]
    assert init == init_new
    assert len(b) == len(a) + 4 * len(new_links) + 19 * len(writers)     # a writer: its data 3, node 10, relocation 2, link 4
    if writers:                                                          # each has one relocation more, of its path word
        paths_of = lambda blob, rows: sorted((t, links.path_at(blob, o)) for t, o in rows)      # noqa: E731
        assert paths_of(b, relocated_new) == sorted(paths_of(a, relocated) + [(1, path) for path, _, _ in writers])
        return
    assert [t for t, _ in relocated] == [t for t, _ in relocated_new]
    steps = range(0, 4 * len(new_links) + 1, 4)                                     # an offset moves by the links before it
    other = [k for k, ((_, x), (_, y)) in enumerate(zip(relocated, relocated_new)) if y - x not in steps]
    assert len(other) == len(paths)                                                 # the corrected writers name another path


class Blobs:
    """One image's blobs as pmap.model_report reads them."""

    def __init__(self, data):
        _, db, _ = links.entries(data)
        self.models, self.every = {m['name']: m for m in db['models']}, blobs(data)[2]
        self.b0 = self.every[0]

    def blob(self, k):
        return list(self.every[k])

    comp = pmap.Firmware.comp


@pytest.mark.parametrize('unit', UNITS)
@pytest.mark.parametrize('name', [n for n, f in links.FIXES.items() if f[2]])
def test_new_writers_are_all_that_a_map_gains(unit, name):
    """The signal chain, the knobs and every write, those of nested maps included, as before; a new one has its left twin's source."""
    old, new = (Blobs(image(unit)), Blobs(fixed(unit)))
    a, b = (pmap.model_report(fw, fw.models[name]) for fw in (old, new))
    assert all(a[k] == b[k] for k in a if k != 'writes')
    gained = [w for w in b['writes'] if w not in a['writes']]
    assert [w for w in b['writes'] if w in a['writes']] == a['writes']
    assert [(tuple(w['path']), w['pid']) for w in gained] == [(p, pid) for p, pid, _ in links.FIXES[name][2]]
    left = {7: 28, 10: 31, 53: 46}
    assert all([w['expr']] == [x['expr'] for x in a['writes'] if x['path'] == [left[w['path'][0]]] and x['pid'] == w['pid']] for w in gained)


def test_a_control_takes_one_writer():
    b = blob(fixed('HX_STOMP_HXF'), 'HD2_DelayCosmosEchoStereo')
    with pytest.raises(AssertionError, match='has a writer'):
        links.add_writers(b, [((53,), 3, 80)])


def test_a_writer_needs_an_init_record():
    b = blob(image('HX_STOMP_HXF'), 'HD2_DelayCosmosEchoStereo')
    with pytest.raises(AssertionError, match='no init record'):
        links.add_writers(b, [((53,), 99, 80)])


def test_a_fixed_blob_stays_and_another_is_refused():
    data = fixed('HX_STOMP_HXF')
    assert links.patch(data, log=lambda *a: None) == data
    name = 'HD2_DistHorizonDriveStereo'
    b = list(blob(image('HX_STOMP_HXF'), name))
    b[-1] ^= 1
    with pytest.raises(SystemExit, match='is not stock 3.80.0'):
        links.fix(name, b)


def test_an_input_takes_one_link():
    b = list(blob(image('HX_STOMP_HXF'), 'HD2_DistHorizonDriveStereo'))
    with pytest.raises(AssertionError, match='has a source already'):
        links.add_links(b, [tables(b)[1][0]])


def test_the_gr_meters_knobs_keep_the_3_band_comp_fixed():
    """patch_comp.py rewrites the 3-Band Comp's blob after this step: its knobs still reach what the fix gave them."""
    name = 'HD2_Compressor3BandCompStereo'
    data = patch_comp.patch_comp(fixed('HX_STOMP_HXF'), log=lambda *a: None)
    b = blob(data, name)
    got = {x for targets in reach(b).values() for x in targets}
    assert GAINED[name][0] <= got and b != blob(fixed('HX_STOMP_HXF'), name)


def test_it_runs_first_of_the_steps_that_change_models():
    build, web = (ROOT / 'build.py').read_text(), (ROOT / 'web/firmware-worker.js').read_text()
    for text, step in ((build, 'run(py, "tools/{}.py", image'), (web, '["tools/{}.py", "build/')):
        at = [text.index(step.format(t)) for t in ('patch_stereo_links', 'patch_click', 'patch_gate', 'patch_dist', 'patch_comp')]
        assert at == sorted(at)
    assert '"tools/patch_stereo_links.py",\n' in web
    floor = (ROOT / 'tools/floor_overlay.py').read_text()
    main = floor[floor.index('def main'):]
    assert main.index('patch_stereo_links.patch(') < main.index('floor_budget.free(') < main.index('overlay(data, names)')
