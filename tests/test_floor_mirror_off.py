"""tools/patch_floor_mirror_off.py: a build with NAM for the setup page registers the editor's commands of stock firmware, HX Unbound
Floor's 0x4f and ours, not its screen mirror's. Needs HELIX_FLOOR_HXF and HXTRA_FLOOR_BASE. Not covered: the unit."""
import os
import struct
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import floor_choice as fc  # noqa: E402
import floor_images  # noqa: E402
import floor_overlay as fo  # noqa: E402
import kit_patch_amp as kp  # noqa: E402
import patch_floor_mirror_off as off  # noqa: E402
from test_floor_inst_level import commands  # noqa: E402

MIRROR = {0x50, 0x51, 0x52}
AT = fo.BASES['unbound']['live']['mirror']


def registered(m4emu, e0):
    return commands(floor_images.machine(m4emu, e0))


@pytest.mark.parametrize('features', ['', floor_images.every('unbound')], ids=['none', 'all'])
def test_only_the_mirrors_commands_go(m4emu, features):
    floor_images.needed('unbound')
    data = floor_images.base('unbound')
    if features:
        data = fo.overlay(data, features.split(','))
    before, after = (bytes(kp.get_entry_swapped(d, 0)) for d in (data, off.patch(data, AT, log=lambda *_: None)))
    with_mirror, without = registered(m4emu, before), registered(m4emu, after)
    assert MIRROR | {0x4f} <= set(with_mirror)
    assert without == {c: v for c, v in with_mirror.items() if c not in MIRROR}
    words = [i for i in range(0, len(before) - 3, 4) if before[i:i + 4] != after[i:i + 4]]
    code = [i for i in words if struct.unpack_from('<I', before, i)[0] == AT | 1]
    assert len(code) == 1 and len(words) <= 2                       # the pointer, and Entry 0's CRC where it has one


def test_refuses_what_it_does_not_know():
    floor_images.needed('unbound'), floor_images.needed()
    once = off.patch(floor_images.base('unbound'), AT, log=lambda *_: None)
    for data, mirror, why in ((once, AT, 'not the mirror'), (floor_images.base('unbound'), AT + 4, 'not the mirror'),
                              (floor_images.base('stock'), AT, 'no jump|in no segment')):
        with pytest.raises(SystemExit, match=why):
            off.patch(data, mirror, log=lambda *_: None)


@pytest.mark.parametrize('ids, mirror', [('nam', False), ('nam,gr,inst_level', False), ('nam,screen_mirror', True), ('gr', False)])
def test_the_command_builds_it(m4emu, tmp_path, ids, mirror):
    out = tmp_path / 'out.hxf'
    r = subprocess.run([sys.executable, fc.__file__, ids, '-o', str(out), '--stock', floor_images.needed(),
                        '--nam', floor_images.needed('unbound')], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    got = set(registered(m4emu, bytes(kp.get_entry_swapped(kp.load_l6ia_from_any(str(out))[0], 0))))
    assert got & MIRROR == (MIRROR if mirror else set()) and (0x4f in got) == ids.startswith('nam')
    assert ((tmp_path / 'out.hxf.live.json').exists(), 'Screen mirror' in r.stdout) == (mirror, mirror)
