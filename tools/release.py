#!/usr/bin/env python3
"""release.py - publish a LoXtra release: a GitHub release of the commit you're on, with the web page's M4 code
(tools/m4cache.py) attached, which the Pages workflow (.github/workflows/pages.yml) then publishes with the page.

usage: release.py <HX_Stomp_v3.80.0_0x103966115.hxf> <tag> --xl-stock HX_Stomp_XL_v3.80.0_0x103966115.hxf
                   (--floor-stock Helix_Floor_v3.80.0_0x7d01f5efb.hxf | --no-floor) [--notes "text"] [--dry-run] [--jobs N]

Run it on a Mac (the code is assembled with clang) from a clean checkout of a pushed commit, usually main, with node and npm
installed. The caches are built from a checkout of that commit alone (checkout()), by its own release.py (--commit), so what lies or
changes in your files meanwhile, hours on some Macs, gets into neither; before each part it checks that the checkout is still the
commit. It refuses a tag the boot text doesn't show when that text is a version (tools/features/splash.py TEXT). Each cache is
made with tools/m4cache.py --one-pass --payload, and the page's own Pyodide must pack the HX Stomp's default build to the same
.hxf as build.py (pack_check). --dry-run makes the caches and stops before the release.
With --floor-stock the page offers the Helix Floor too (tools/floor_cache.py); the file is checked before anything is built. A
release without the Floor takes it off the page, so it has to be asked for: --no-floor.
"""
import argparse
import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import floor_cache
import m4cache
from features import splash

ROOT = m4cache.ROOT
WORKER = os.path.join(ROOT, 'web', 'firmware-worker.js')
# web/firmware-worker.js's build step: tools/hxf.py pack, run by the worker's Pyodide (argv: node_modules, hxf.py, image, stock)
NODE_PACK = r"""
const { loadPyodide } = require(process.argv[1] + '/pyodide');
const fs = require('fs');
(async () => {
  const [, , hxf, image, stock] = process.argv;
  const py = await loadPyodide();
  py.FS.mkdir('/w');
  py.FS.writeFile('/w/hxf.py', fs.readFileSync(hxf));
  py.FS.writeFile('/w/in.l6ia', fs.readFileSync(image));
  py.FS.writeFile('/w/stock.hxf', fs.readFileSync(stock));
  process.stdout.write(py.runPython(
    "import contextlib, hashlib, io, runpy, sys\n" +
    "sys.argv = ['/w/hxf.py', 'pack', '/w/in.l6ia', '/w/out.hxf', '--donor', '/w/stock.hxf']\n" +
    "with contextlib.redirect_stdout(io.StringIO()):\n" +
    "    runpy.run_path('/w/hxf.py', run_name='__main__')\n" +
    "hashlib.md5(open('/w/out.hxf', 'rb').read()).hexdigest()"));
})().catch((e) => { console.error(e); process.exit(1); });
"""


def check_languages(path):
    """Stop while the features page has languages whose translation is still to come (its LANGS-PENDING line)."""
    with open(path, encoding='utf-8') as f:
        m = re.search(r'^// LANGS-PENDING:(.*)$', f.read(), re.M)
    if m and m.group(1).strip():
        raise SystemExit(f'release: web/features.html is not translated yet for {m.group(1).strip()} (its LANGS-PENDING line)')


def git(*args):
    return subprocess.run(['git', *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()


@contextlib.contextmanager
def checkout(sha):
    """The path of a checkout of sha alone, detached, in a temporary directory; removed after."""
    with tempfile.TemporaryDirectory(prefix='hxtra-release-') as d:
        tree = os.path.join(d, 'hxtra')
        r = subprocess.run(['git', 'worktree', 'add', '--detach', tree, sha], cwd=ROOT, capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(f'release: no checkout of {sha}:\n{r.stderr}')
        try:
            yield tree
        finally:
            subprocess.run(['git', 'worktree', 'remove', '--force', tree], cwd=ROOT, capture_output=True)


def check_commit(sha):
    """Stop unless this checkout is sha and nothing else: no change and no file git doesn't know (tools/features loads every .py)."""
    head, changed = git('rev-parse', 'HEAD'), git('status', '--porcelain', '--untracked-files=all')
    if head != sha or changed:
        raise SystemExit(f'release: the checkout {ROOT} is no longer {sha} alone: HEAD {head}\n{changed}')


def repo(url):
    """owner/name of a GitHub remote URL."""
    m = re.search(r'github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$', url)
    if not m:
        raise SystemExit(f'release: {url} is not a GitHub repository')
    return m.group(1)


def check_version(tag, text):
    if not re.fullmatch(r'v\d+\.\d+\.\d+(-[\w.]+)?', tag):
        raise SystemExit(f'release: {tag} is not a version tag such as v1.0.0')
    if re.match(r'v\d', text) and text != tag:
        raise SystemExit(f'release: the boot text says {text} (tools/features/splash.py TEXT), not {tag}')


def title(tag):
    """The release's name: v2.0.0 is LoXtra 2.0, v2.0.1 LoXtra 2.0.1."""
    return 'LoXtra ' + re.sub(r'^v(\d+\.\d+)\.0(?!\d)', r'\1', tag).removeprefix('v')


def pyodide_version(worker=WORKER):
    """The Pyodide the page builds with: web/firmware-worker.js's PYODIDE."""
    m = re.search(r'var PYODIDE = "https://cdn\.jsdelivr\.net/pyodide/v([\d.]+)/full/";', open(worker).read())
    if not m:
        raise SystemExit(f'release: no Pyodide version in {worker}')
    return m.group(1)


def pack_check(stock, cache):
    """The page's default combination, built with build.py through cache, then its image packed by tools/hxf.py under the
    page's Pyodide (npm, run in node): both .hxf must be the same bytes, or a page build's .hxf could differ from build.py's."""
    combo = m4cache.page_default(m4cache.combos())
    if combo is None:
        raise SystemExit("release: web/index.html's default boxes are no combination m4cache builds")
    with tempfile.TemporaryDirectory() as d:
        out, work = os.path.join(d, 'out.hxf'), os.path.join(d, 'work')
        env = {k: v for k, v in os.environ.items() if not k.startswith('HX_')} | m4cache.flag_env(combo)
        r = subprocess.run([sys.executable, os.path.join(ROOT, 'build.py'), os.path.abspath(stock), '-o', out, '--no-check',
                            '--work', work], env=env | {m4cache.m4asm.CACHE: os.path.abspath(cache)}, cwd=ROOT,
                           capture_output=True, text=True)
        if r.returncode or 'ALL OK' not in r.stdout:
            raise SystemExit(f'release: the pack check build failed:\n{r.stdout}{r.stderr}')
        r = subprocess.run(['npm', 'install', '--prefix', d, '--ignore-scripts', '--no-audit', '--no-fund',
                            f'pyodide@{pyodide_version()}'],
                           capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(f'release: npm could not install Pyodide:\n{r.stdout}{r.stderr}')
        r = subprocess.run(['node', '-e', NODE_PACK, os.path.join(d, 'node_modules'), os.path.join(ROOT, 'tools', 'hxf.py'),
                            os.path.join(work, 'nam_lite.l6ia'), os.path.abspath(stock)], capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(f'release: Pyodide could not pack the image:\n{r.stdout}{r.stderr}')
        want = hashlib.md5(open(out, 'rb').read()).hexdigest()
        if r.stdout.strip() != want:
            raise SystemExit(f'release: Pyodide packs {m4cache.combo_key(combo)} to {r.stdout.strip()}, build.py to {want}')
    print(f'[+] Pyodide {pyodide_version()} packs the same .hxf as build.py ({want})')


def build_caches(a):
    """--commit: the units' caches from this checkout, into --out."""
    out = os.path.join(a.out, 'm4cache.json')
    check_commit(a.commit)
    cache = m4cache.make(a.stock, a.tag, n=a.jobs, one_pass=True, payload=True)
    os.makedirs(a.out, exist_ok=True)
    with open(out, 'w') as f:
        json.dump(cache, f, separators=(',', ':'), sort_keys=True)
    print(f'[+] Wrote {out}: {len(cache["modules"])} modules for {", ".join(cache["features"])}')
    check_commit(a.commit)
    pack_check(a.stock, out)
    check_commit(a.commit)
    xl_out = os.path.join(a.out, 'm4cache-xl.json')
    xl_cache = m4cache.make(a.xl_stock, a.tag, a.jobs, unit=m4cache.XL_UNIT, one_pass=True, payload=True)
    with open(xl_out, 'w') as f:
        json.dump(xl_cache, f, separators=(',', ':'), sort_keys=True)
    print(f'[+] Wrote {xl_out}: {len(xl_cache["modules"])} modules for {", ".join(xl_cache["features"])}')
    check_commit(a.commit)
    if a.floor_stock:
        floor_cache.write(floor_cache.make(a.floor_stock, a.tag, a.jobs), os.path.join(a.out, 'm4cache-floor.json'))
        check_commit(a.commit)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('stock', help='the stock HX Stomp 3.80.0 .hxf')
    ap.add_argument('tag', help='the release, e.g. v1.0.0')
    ap.add_argument('--xl-stock', required=True, help='the stock HX Stomp XL 3.80.0 .hxf')
    floor = ap.add_mutually_exclusive_group(required=True)
    floor.add_argument('--floor-stock', help='the stock Helix Floor 3.80.0 .hxf: the setup page then offers the Floor too')
    floor.add_argument('--no-floor', action='store_true', help='the setup page of this release does not offer the Floor')
    ap.add_argument('--notes', help='the release notes (default: generated from the pull requests since the last one)')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--jobs', type=m4cache.job_count, help=f'builds at once (default {m4cache.jobs()}: every core but two)')
    ap.add_argument('--commit', help=argparse.SUPPRESS)     # its own call, in the checkout: build_caches
    ap.add_argument('--out', help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.commit:
        return build_caches(a)
    check_version(a.tag, splash.TEXT)
    if not a.dry_run:
        check_languages(os.path.join(ROOT, 'web', 'features.html'))
    if a.floor_stock:
        floor_cache.check_stock(a.floor_stock)
    for tool in ('node', 'npm'):
        if not shutil.which(tool):
            raise SystemExit(f"release: {tool} is needed to check the page's Pyodide pack (pack_check)")
    if git('status', '--porcelain', '--untracked-files=no') or git('status', '--porcelain', '--', 'tools', 'src', 'web'):
        raise SystemExit('release: commit or put away your changes first: the release is of the commit, not the files')
    sha = git('rev-parse', 'HEAD')
    if not git('branch', '-r', '--contains', sha):
        raise SystemExit('release: push this commit first')
    if git('rev-parse', '-q', '--verify', f'refs/tags/{a.tag}'):
        raise SystemExit(f'release: {a.tag} exists already')
    out = os.path.join(ROOT, 'build')
    with checkout(sha) as tree:
        r = subprocess.run([sys.executable, os.path.join(tree, 'tools', 'release.py'), os.path.abspath(a.stock), a.tag, '--xl-stock',
                            os.path.abspath(a.xl_stock), '--commit', sha, '--out', out,
                            *(['--floor-stock', os.path.abspath(a.floor_stock)] if a.floor_stock else ['--no-floor']), *(['--jobs', str(a.jobs)] if a.jobs else [])],
                           cwd=tree)
        if r.returncode:
            raise SystemExit('release: the caches were not built')
    assets = [os.path.join(out, name) for name in ('m4cache.json', 'm4cache-xl.json', *(['m4cache-floor.json'] if a.floor_stock else []))]
    if a.dry_run:
        return
    cmd = ['gh', 'release', 'create', a.tag, *assets, '-R', repo(git('remote', 'get-url', 'origin')), '--target', sha,
           '--title', title(a.tag), *(['--notes', a.notes] if a.notes else ['--generate-notes'])]
    subprocess.run(cmd, cwd=ROOT, check=True)
    print(f'[+] Released {a.tag}; the Pages workflow publishes the page for it')


if __name__ == '__main__':
    main()
