"""tools/release.py builds a release from a checkout of its commit alone: run on a small repository with a git remote, its m4cache,
npm and gh replaced."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent / 'tools'
TAG = 'v9.9.9'
# what release.py imports; make() reports the files it was made from, and does to them what a test asks for (HOOK)
M4CACHE = '''
import os
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
UNIT, XL_UNIT = 'HX_Stomp', 'HX_Stomp_XL'
jobs, job_count = (lambda: 1), int
class m4asm: CACHE = 'HX_M4_CACHE'
def make(stock, release=None, n=None, unit=UNIT, **kw):
    exec(os.environ.get('HOOK', ''), {'ROOT': ROOT, 'unit': unit, 'os': os})
    files = sorted(os.listdir(os.path.join(ROOT, 'tools', 'features')))
    return {'unit': unit, 'stock': stock, 'root': os.path.realpath(ROOT), 'files': [f for f in files if f.endswith('.py')],
            'value': open(os.path.join(ROOT, 'tools', 'features', 'value.py')).read(), 'modules': {}, 'features': []}
'''

FLOOR_CACHE = '''
import json
def check_stock(path):
    if not path.endswith('floor.hxf'):
        raise SystemExit(f'{path} is not the stock file')
def make(stock, release, jobs):
    return {'unit': 'Helix_Floor', 'stock': stock}
def write(cache, out):
    open(out, 'w').write(json.dumps(cache))
'''


@pytest.fixture
def repo(tmp_path):
    """run(**environment) -> release.py's process, on a clean, pushed repository at run.root; run.git, run.caches() and run.released()."""
    for tool in ('git', 'node', 'npm'):
        if not shutil.which(tool):
            pytest.skip(f'{tool} is not installed')
    root, bin_, remote = tmp_path / 'repo', tmp_path / 'bin', tmp_path / 'github.com' / 'someone' / 'hxtra.git'
    (root / 'tools/features').mkdir(parents=True)
    (root / 'web').mkdir()
    (root / 'web/features.html').write_text('// LANGS-PENDING:\n')
    bin_.mkdir()
    remote.mkdir(parents=True)
    text = (TOOLS / 'release.py').read_text()
    assert text.count('    pack_check(a.stock, out)\n') == 1
    (root / 'tools/release.py').write_text(text.replace('    pack_check(a.stock, out)\n', ''))
    (root / 'tools/m4cache.py').write_text(M4CACHE)
    (root / 'tools/floor_cache.py').write_text(FLOOR_CACHE)
    (root / 'tools/features/__init__.py').write_text('')
    (root / 'tools/features/splash.py').write_text(f'TEXT = "{TAG}"\n')
    (root / 'tools/features/value.py').write_text('committed\n')
    (root / '.gitignore').write_text('build/\n__pycache__/\n')
    (bin_ / 'gh').write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{tmp_path}/gh.txt"\n')
    (bin_ / 'gh').chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith(('HX_', 'GIT_'))}
    env.update(PATH=f'{bin_}{os.pathsep}{env["PATH"]}', GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')

    def git(*args, cwd=root):
        return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', *args], cwd=cwd, env=env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def run(*args, floor=('--no-floor',), **more):
        return subprocess.run([sys.executable, 'tools/release.py', 'stomp.hxf', TAG, '--xl-stock', 'xl.hxf', *floor, *args], cwd=root,
                              env=env | more, capture_output=True, text=True)
    git('init', '-q', '--bare', cwd=remote)
    git('init', '-q')
    git('add', '.')
    git('commit', '-q', '-m', 'one')
    git('remote', 'add', 'origin', str(remote))
    git('push', '-q', 'origin', 'HEAD:main')
    git('fetch', '-q')
    run.root, run.git = root, git
    run.caches = lambda: [json.loads((root / 'build' / n).read_text()) for n in ('m4cache.json', 'm4cache-xl.json')]
    run.released = lambda: (tmp_path / 'gh.txt').read_text().splitlines() if (tmp_path / 'gh.txt').exists() else None
    return run


def test_a_release_is_built_from_a_checkout_of_the_commit(repo):
    r = repo()
    assert r.returncode == 0, r.stdout + r.stderr
    stomp, xl = repo.caches()
    assert (stomp['unit'], xl['unit']) == ('HX_Stomp', 'HX_Stomp_XL')
    assert stomp['root'] == xl['root'] != os.path.realpath(repo.root)
    assert stomp['stock'] == os.path.realpath(repo.root / 'stomp.hxf') or stomp['stock'] == str(repo.root / 'stomp.hxf')
    released = repo.released()
    assert released[:3] == ['release', 'create', TAG]
    assert released[3:5] == [str(repo.root / 'tools/../build' / n) for n in ('m4cache.json', 'm4cache-xl.json')]
    assert released[released.index('--target') + 1] == repo.git('rev-parse', 'HEAD')
    assert not os.path.exists(stomp['root']) and len(repo.git('worktree', 'list').splitlines()) == 1     # the checkout is gone


def test_what_changes_in_the_files_meanwhile_gets_into_no_cache(repo):
    before = repo.git('rev-parse', 'HEAD')
    change = f'''
if unit == 'HX_Stomp':
    open({str(repo.root / 'tools/features/value.py')!r}, 'w').write('edited')
    open({str(repo.root / 'tools/features/another.py')!r}, 'w').write('')
    os.system('cd "{repo.root}" && git -c user.name=t -c user.email=t@example.com commit -q -am two')
'''
    r = repo(HOOK=change)
    assert r.returncode == 0, r.stdout + r.stderr
    assert all(c['value'] == 'committed\n' and 'another.py' not in c['files'] for c in repo.caches())
    assert repo.git('rev-parse', 'HEAD') != before and before in repo.released()


@pytest.mark.parametrize('change', ["open(os.path.join(ROOT, 'tools/features/value.py'), 'w').write('edited')",
                                    "open(os.path.join(ROOT, 'tools/features/another.py'), 'w').write('')"])
def test_a_changed_checkout_stops_the_release(repo, change):
    r = repo(HOOK=change)
    assert r.returncode and 'is no longer' in r.stderr and 'the caches were not built' in r.stderr
    assert repo.released() is None and not (repo.root / 'build/m4cache-xl.json').exists()      # it stops before the next part
    assert len(repo.git('worktree', 'list').splitlines()) == 1


def test_the_floor_is_in_the_release_or_left_out_on_purpose(repo):
    r = repo(floor=())
    assert r.returncode == 2 and '--floor-stock --no-floor is required' in r.stderr and not (repo.root / 'build').exists()
    r = repo(floor=('--floor-stock', 'floor.hxf'))
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads((repo.root / 'build/m4cache-floor.json').read_text())['unit'] == 'Helix_Floor'
    assert [os.path.basename(a) for a in repo.released()[3:6]] == ['m4cache.json', 'm4cache-xl.json', 'm4cache-floor.json']


def test_a_dry_run_releases_nothing(repo):
    assert repo('--dry-run').returncode == 0 and len(repo.caches()) == 2 and repo.released() is None


@pytest.mark.parametrize('path, stops', [('tools/features/value.py', True), ('tools/features/new.py', True), ('src/m4/new.s', True),
                                         ('web/new.js', True), ('notes.txt', False)])
def test_uncommitted_files_are_refused_before_the_build(repo, path, stops):
    (repo.root / path).parent.mkdir(parents=True, exist_ok=True)
    (repo.root / path).write_text('x = 1\n')
    r = repo('--dry-run')
    assert (r.returncode != 0) == stops and ('commit or put away' in r.stderr) == stops, r.stderr


def test_a_features_page_with_languages_to_come_is_refused(repo):
    (repo.root / 'web/features.html').write_text('// LANGS-PENDING: es ja\n')
    repo.git('commit', '-q', '-am', 'two')
    repo.git('push', '-q', 'origin', 'HEAD:main')
    repo.git('fetch', '-q')
    r = repo()
    assert r.returncode and 'not translated yet for es ja' in r.stderr
    assert not (repo.root / 'build').exists() and repo.released() is None
    assert repo('--dry-run').returncode == 0


def test_an_unpushed_commit_and_a_taken_tag_are_refused(repo):
    repo.git('tag', TAG)
    assert 'exists already' in repo().stderr
    repo.git('commit', '-q', '--allow-empty', '-m', 'two')
    assert 'push this commit first' in repo().stderr
    assert not (repo.root / 'build').exists()


def test_a_wrong_floor_file_is_refused_before_any_cache(repo):
    r = repo(floor=('--floor-stock', 'other.hxf'))
    assert r.returncode and 'other.hxf is not the stock file' in r.stderr
    assert not (repo.root / 'build').exists() and repo.released() is None
