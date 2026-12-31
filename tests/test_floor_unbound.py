"""unbound/, HX Unbound Floor's files, and tools/floor_unbound.py, which makes NAM's base from Line 6's file with them: the files are
those of the pinned commit, unchanged; the base is the pinned one (floor_unbound checks its MD5 itself), without clang or any package."""
import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
import floor_overlay as fo  # noqa: E402
import floor_unbound as fu  # noqa: E402

UNBOUND = ROOT / 'unbound'
OURS = {'README.md', 'BLOBS'}
STOCK = os.environ.get('HELIX_FLOOR_HXF')


def test_files_are_the_commits():
    """Each file's git blob id is the one BLOBS has from the commit, and there is no other file."""
    listed = {path: blob for blob, path in (ln.split('  ') for ln in (UNBOUND / 'BLOBS').read_text().splitlines())}
    there = {str(p.relative_to(UNBOUND)) for p in UNBOUND.rglob('*') if p.is_file() and '__pycache__' not in p.parts}
    assert there == set(listed) | OURS and {'LICENSE', 'NOTICE'} <= set(listed)
    for path, blob in listed.items():
        raw = (UNBOUND / path).read_bytes()
        assert hashlib.sha1(b'blob %d\0' % len(raw) + raw).hexdigest() == blob, path


def test_one_commit_everywhere():
    assert fu.COMMIT.startswith(fo.BASES['unbound']['commit'])
    for path in ('unbound/README.md', 'NOTICE'):
        assert fu.COMMIT in (ROOT / path).read_text(), path


@pytest.mark.parametrize('pinned', (False, True))
def test_only_the_pinned_base_reaches_the_target(tmp_path, monkeypatch, pinned):
    """A result with another MD5 is not left under the target's name, and what was there stays; their scripts are stand-ins."""
    stock, out = tmp_path / 'stock.hxf', tmp_path / 'base.hxf'
    out.write_bytes(b'from before')

    def run(script, *args):                             # each writes its output file, the last one the result
        if script.endswith('l6ia_verify.py'):
            return 'ALL OK'
        Path(args[2] if script.endswith('hxf.py') else args[1]).write_bytes(b'result')
        return ''
    monkeypatch.setattr(fu, 'run', run)
    good = {str(stock): fo.BASES['stock']['md5']}
    monkeypatch.setattr(fo, 'md5', lambda p: good.get(str(p), fo.BASES['unbound']['md5'] if pinned else 'another'))
    if pinned:
        fu.make(str(stock), str(out))
        assert out.read_bytes() == b'result'
    else:
        with pytest.raises(SystemExit, match='not the pinned one'):
            fu.make(str(stock), str(out))
        assert out.read_bytes() == b'from before'


@pytest.mark.skipif(not STOCK or not os.path.exists(STOCK), reason='HELIX_FLOOR_HXF not set')
def test_makes_the_pinned_base(tmp_path):
    out, other = tmp_path / 'base.hxf', tmp_path / 'other.hxf'
    env = {**os.environ, 'NAM_PEDAL': '1', 'NAM_DSP_METER': '1', 'HX_CLANG': '/nonexistent'}       # set by chance: does not reach it
    r = subprocess.run([sys.executable, str(ROOT / 'tools/floor_unbound.py'), STOCK, '-o', str(out)], env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert fo.md5(out) == fo.BASES['unbound']['md5']
    other.write_bytes(b'not the file')
    r = subprocess.run([sys.executable, str(ROOT / 'tools/floor_unbound.py'), str(other), '-o', str(out)], capture_output=True, text=True)
    assert r.returncode and 'not the stock' in r.stderr
