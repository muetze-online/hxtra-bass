"""Every DSP process function a Floor feature enters through a registry row goes back to the graph runner (0x8cbd1) with RTS (LR), loop
reentry, as the stock ones do. The runner calls them in the first instruction of a counted loop, with its loop stack put back after a
nested graph: there a CALL without RTS (LR) may not work (SHARC Processor Programming Reference rev. 2.4, 4-72..4-79). I/O Meters came back
with a plain RTS until 2026-12-24 (the Helix Floor's hang that day had another cause: floor_sharc.DEAD). ssim runs both forms alike, so
this reads the code."""
import re

import pytest

import floor_images as im
import floor_overlay as fo
import floor_sharc as fsh
import visa_dis
from patch_autogain import REGISTRY, registry_row

pytestmark = pytest.mark.firmware
QUIET = lambda *_: None  # noqa: E731
TO = re.compile(r'(?:IF (?P<cond>[\w ]+?) )?(?P<op>JUMP|RTS)\b(?: \(PC, (?P<rel>0x[0-9a-f]+)\)| (?P<abs>0x[0-9a-f]+))?(?P<mods>.*)')


def rows(e2):
    """{id: process code} of the registry's rows."""
    img = visa_dis.parse_entry2(e2)
    ids = [img.dm[a] for a in range(REGISTRY, REGISTRY + 8 * 290, 8) if img.dm.get(a)]
    return {i: registry_row(e2, i)[1][5] for i in ids}


def returns(img, entry, old):
    """[(address, text)] of the returns the code at entry reaches in its own frame, as far as it is not in the stock image's code `old`,
    and the addresses where it goes on outside: there, in stock code or in none."""
    todo, seen, out, left = [entry], set(), [], set()
    while todo:
        a = todo.pop()
        visa = a >= fsh.DDR_VISA
        mem, was, size = (img.sw, old.sw, 3) if visa else (img.pm, old.pm, 1)
        stock = all(mem.get(a + k) == was.get(a + k) for k in range(size))
        if a not in mem or (stock and a != entry):
            left.add(a)
            continue
        if a in seen:
            continue
        seen.add(a)
        ins = visa_dis.decode(img.sw, a) if visa else visa_dis.disasm_pm(img.pm, a, a + 1)[0]
        assert not ins.text.startswith('??'), f'{a:#x} {ins.text}'
        after, m = a + len(ins.parcels), TO.match(ins.text)
        if m and m['op'] == 'RTS':
            out.append((a, ins.text))
        elif m:
            to = m['rel'] or m['abs']
            assert to, f'{a:#x} {ins.text}: a computed jump'
            todo.append(int(to, 16))
        if not m or (m['cond'] and m['cond'] != 'TRUE'):
            todo.append(after)
    return out, left


@pytest.fixture(scope='module', params=('stock', 'unbound'))
def images(request):
    a = im.base(request.param)
    if a is None:
        pytest.skip(f'{im.VARS[request.param]} not set or no clang')
    return [fsh.entry2(x) for x in (a, fo.overlay(a, im.every(request.param).split(',')))]      # every feature the base takes


def test_process_code_returns_with_loop_reentry(images):
    old, new = map(visa_dis.parse_entry2, images)
    was, now = map(rows, images)
    ours = {rid: at for rid, at in now.items() if was.get(rid) != at}
    assert {0x25e6, 0x2390, 0x261a} <= set(ours)
    got = {rid: returns(new, at, old) for rid, at in ours.items()}
    assert got[0x261a][0]
    assert not [(hex(rid), hex(a)) for rid, (_, left) in got.items() for a in left if a != was.get(rid)]    # only into its stock code
    assert not [hex(rid) for rid, (r, left) in got.items() if not (r or left)]     # each row of ours ends in a return or there
    assert not [(hex(rid), hex(a), t) for rid, (r, _) in got.items() for a, t in r if 'LR)' not in t]
