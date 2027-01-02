"""web/firmware-worker.js against build.py, step by step: for every combination the page offers, on either unit, both run the same
commands in the same order, each on the file the same step before it wrote. Then the worker's HX Edit part: what it hands to
tools/hxedit_patch.py and what it sends back to the page. The steps are stand-ins here, so no stock file is needed; that a page's
build comes out as build.py's, byte for byte, is what a release's pins check (tools/m4cache.py)."""
import ast
import contextlib
import hashlib
import importlib.util
import inspect
import io
import json
import os
import plistlib
import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest

import m4cache

ROOT = Path(__file__).resolve().parent.parent
WORKER = ROOT / 'web/firmware-worker.js'
UNITS = (m4cache.UNIT, m4cache.XL_UNIT)
needs_node = pytest.mark.skipif(shutil.which('node') is None, reason='node is not installed')

# the worker, its page's messages kept in `sent`; the script after it takes its input from `input`
LOAD = r"""
const vm = require('vm'), fs = require('fs');
const sent = [], input = JSON.parse(fs.readFileSync(0, 'utf8'));
global.self = {postMessage(m) { sent.push(m); }};
vm.runInThisContext(fs.readFileSync(process.argv[1], 'utf8'));
"""


def node(script, given):
    r = subprocess.run(['node', '-e', LOAD + script, str(WORKER)], input=json.dumps(given), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


# ---- the steps

BUILDS = r"""
(async () => {
  const out = [];
  for (const job of input) {
    const events = [];
    let flags = null;
    const run = (argv) => { events.push(['run', ...argv]); return 'ALL OK'; };
    run.destroy = () => {};
    const p = {
      toPy: (x) => x,
      globals: {get: () => run, set: (name, value) => { flags = value; }},
      runPython: () => job.md5,
      FS: {writeFile() {}, readdir: () => [], rmdir() {},
           readFile: (f) => new TextEncoder().encode(f.endsWith('plan.json') ? '{"regions": [], "checks": []}' : 'x'),
           rename: (a, b) => { events.push(['replace', a, b]); }, unlink: (f) => { events.push(['remove', f]); }}};
    boot = async () => p;
    caches = job.cache ? {[job.unit]: job.cache} : {};
    try { await build(new ArrayBuffer(1), job.flags, job.slots, job.unit); out.push({events, flags}); }
    catch (e) { out.push({error: e.message}); }
  }
  process.stdout.write(JSON.stringify(out));
})();
"""


def page_cache(unit):
    """What the page reads of the unit's m4cache.json (m4cache.make), without its modules and pins."""
    dsp = m4cache.web_dsp(unit)
    counted = dsp + m4cache.web_always(unit)
    costs, e2 = {f: m4cache.box_cost(f, unit) for f in counted}, {f: m4cache.box_e2(f, unit) for f in counted}
    flags = m4cache.web_flags(unit)
    if unit == m4cache.XL_UNIT:
        flags, dsp = flags + m4cache.with_riders(dsp, unit), []
    return {'unit': unit, 'features': flags, 'options': m4cache.web_options(unit), 'md5': {},
            'dsp': m4cache._dsp(unit, dsp, costs, e2, m4cache.box_less(unit))}


def worker_events(unit, combos):
    """What the worker's build() does for each combination: its commands, renames and removals, and the switches it sets."""
    source = WORKER.read_text().split('var STOCK_MD5 = ')[1].split(';')[0]
    md5 = next(k for k, v in ast.literal_eval(source).items() if v == unit)
    riders = {r for rs in m4cache.web_with(unit).values() for r in rs}      # no box of their own: the worker adds them
    jobs = []
    for c in combos:
        env = m4cache.flag_env(c)
        jobs.append({'unit': unit, 'md5': md5, 'cache': page_cache(unit) if c else None,
                     'slots': int(env.pop('HX_NAM_SLOTS', 3)), 'flags': [f for f in env if f not in riders]})
    done = node(BUILDS, jobs)
    for c, d in zip(combos, done):
        assert 'error' not in d, f'{m4cache.combo_key(c)}: {d["error"]}'
        assert sorted(d['flags']) == sorted(f for f in c if '=' not in f), 'the worker sets the switches build.py gets'
    return [d['events'] for d in done]


def build_py_events(unit, combos, tmp_path, monkeypatch):
    """The same of build.py's main()."""
    spec = importlib.util.spec_from_file_location('hxtra_build_events', ROOT / 'build.py')
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    stock = tmp_path / 'stock.hxf'
    stock.write_bytes(b'not firmware')
    out, path = [], list(sys.path)
    with monkeypatch.context() as m:
        m.setattr(build, 'STOCK_MD5', {hashlib.md5(b'not firmware').hexdigest(): unit})
        m.setattr(sys, 'argv', ['build.py', str(stock), '-o', str(tmp_path / 'out.hxf'), '--no-check', '--work', str(tmp_path / 'work')])
        m.setattr(build, 'run', lambda *a: out[-1].append(['run', *a[1:]]) or 'ALL OK')
        m.setattr(build.os, 'replace', lambda a, b: out[-1].append(['replace', a, b]))
        m.setattr(build.os, 'remove', lambda f: out[-1].append(['remove', f]))
        for c in combos:
            out.append([])
            with m4cache.build_env(m4cache.flag_env(c)), contextlib.redirect_stdout(io.StringIO()):
                build.main()
            sys.path[:] = path
    return out


def steps(events):
    """The commands up to the .hxf's pack, each file named by what it holds: 'stock', or the step that wrote it. So two builds with
    equal steps give the same bytes, whatever they call their files between."""
    holds, out = {'stock.hxf': 'the stock file'}, []
    for what, *args in events:
        names = [Path(a).name if a.startswith(('build/', '/')) else None for a in args]
        if what == 'replace':
            holds[names[1]] = holds.pop(names[0])
        elif what == 'remove':
            del holds[names[0]]
        else:
            if '--cwd' in args:                                 # where a --splash picture's relative path starts; the page has none
                at = args.index('--cwd')
                del args[at:at + 2], names[at:at + 2]
            out.append([a if n is None else f'<{holds[n]}>' if n in holds else '<out>' for a, n in zip(args, names)])
            holds.update({n: f'step {len(out)}, {args[0]}' for n in names if n and n not in holds})
            if args[:2] == ['tools/hxf.py', 'pack']:
                return out
    raise AssertionError(f'no pack in {out}')


@needs_node
@pytest.mark.parametrize('unit', UNITS)
def test_worker_runs_build_pys_steps_for_every_combination_the_page_offers(tmp_path, monkeypatch, unit):
    combos = m4cache.combos(unit) + ([[]] if unit == m4cache.UNIT else [])      # and a checkout's page: no cache, no features
    page = [steps(e) for e in worker_events(unit, combos)]
    desk = [steps(e) for e in build_py_events(unit, combos, tmp_path, monkeypatch)]
    assert len(page) == len(desk) == len(combos)
    for c, a, b in zip(combos, page, desk):
        assert a == b, m4cache.combo_key(c)


@needs_node
def test_only_the_hx_stomps_entry_4_is_packed():
    """The XL's pins come from build.py (m4cache.make), which leaves its Entry 4 as the steps wrote it."""
    ran = {unit: [s[0] for s in steps(worker_events(unit, m4cache.combos(unit)[-1:])[0])] for unit in UNITS}
    assert ran['HX_Stomp'][-5:] == ['tools/e4_compact.py', 'tools/l6ia_verify.py', 'tools/partition_guard.py', 'tools/value_guard.py', 'tools/hxf.py']
    assert ran['HX_Stomp_XL'][-5:] == ['tools/patch_comp.py', 'tools/l6ia_verify.py', 'tools/partition_guard.py', 'tools/value_guard.py', 'tools/hxf.py']


def test_steps_tell_a_missing_a_moved_and_a_misfed_step_apart():
    a, b = ['run', 'tools/a.py', 'build/x', 'build/t'], ['run', 'tools/b.py', 'build/x', 'build/t']
    move, pack = ['replace', '/repo/build/t', '/repo/build/x'], ['run', 'tools/hxf.py', 'pack', 'build/x', 'build/o.hxf']
    start = ['run', 'tools/m.py', 'build/stock.hxf', 'build/x']
    good = steps([start, a, move, b, move, pack])
    assert good[2] == ['tools/b.py', '<step 2, tools/a.py>', '<out>'] and good[3][2] == '<step 3, tools/b.py>'
    assert good == steps([[s.replace('build/t', 'build/other') for s in e] for e in (start, a, move, b, move, pack)])
    for other in ([start, a, move, pack], [start, b, move, a, move, pack], [start, a, b, move, pack]):
        assert steps(other) != good


# ---- the HX Edit part

HXEDIT_RUN = r"""
(async () => {
  const fs_ = {}, dirs = new Set(['/repo', '/repo/build']), asked = [];
  self.location = {href: 'https://page.test/web/firmware-worker.js'};
  globalThis.fetch = async (url) => { asked.push(url); return {ok: true, status: 200, arrayBuffer: async () => new TextEncoder().encode('library').buffer}; };
  boot = async () => ({
    loadPackage: async (name) => { asked.push(name); }, runPython() {},
    globals: {get: (name) => (...a) => {
      asked.push([name, ...a]);
      for (const [f, text] of Object.entries(input.patched)) fs_[a[0] + '/' + f] = new TextEncoder().encode(text);
      return JSON.stringify(input.result);
    }},
    FS: {mkdir: (d) => { if (dirs.has(d)) throw new Error('exists'); dirs.add(d); },
         writeFile: (f, b) => { const d = f.slice(0, f.lastIndexOf('/'));
                                if (!dirs.has(d)) throw new Error('no folder ' + d); fs_[f] = b; },
         readFile: (f) => fs_[f]}});
  const buf = (t) => new TextEncoder().encode(t).buffer, files = {};
  for (const [f, text] of Object.entries(input.files)) files[f] = buf(text);
  await self.onmessage({data: {hxedit: {files}, stock: buf('stock'), image: buf('image'), name: input.name, keep: input.keep}});
  for (let i = 0; i < 100 && !sent.some((m) => m.type === 'hxedit-done' || m.type === 'error'); i++) await new Promise(setImmediate);
  const text = (b) => new TextDecoder().decode(b), last = sent[sent.length - 1];
  if (last.files) last.files.forEach((f) => { f.bytes = text(f.bytes); });
  process.stdout.write(JSON.stringify({asked, last, fs: Object.fromEntries(Object.entries(fs_).map(([k, v]) => [k, text(v)]))}));
})();
"""


@needs_node
@pytest.mark.parametrize('win', [False, True], ids=['mac', 'win'])
@pytest.mark.parametrize('keep, name, image', [(False, 'my/new.hxf', 'my_new.hxf'), (True, None, 'loxtra.hxf'), (False, 'stock.hxf', 'loxtra.hxf')])
def test_worker_patches_hx_edits_files_and_sends_the_changed_ones_back(win, keep, name, image):
    res, exe = ('res/', {'HX Edit.exe': 'MZ'}) if win else ('Contents/Resources/', {'Contents/Info.plist': 'plist'})
    app = '/hxe/HX Edit' if win else '/hxe/HX Edit.app'
    result = {'changed': [res + 'Helix.sym'], 'report': 'said', 'problems': ['one'], 'version': '3.82', 'layout': 'win' if win else 'mac',
              'md5': {res + 'Helix.sym': 'the old file\'s'}}
    got = node(HXEDIT_RUN, {'files': {res + 'Helix.sym': 'old', res + 'other.bin': 'same', **exe}, 'name': name, 'keep': keep,
                            'patched': {res + 'Helix.sym': 'new'}, 'result': result})
    library = {} if win else {'/repo/libhxtrasettings.dylib': 'library'}  # only a Mac copy gets the window
    assert got['asked'] == ['msgpack', *(['https://page.test/libhxtrasettings.dylib'] if library else []),
                            ['hxedit', app, f'/repo/build/{image}', '/repo/build/stock.hxf', 'keep' if keep else 'model']]
    assert got['fs'] == {'/repo/build/stock.hxf': 'stock', f'/repo/build/{image}': 'image', f'{app}/{res}Helix.sym': 'new',
                         f'{app}/{res}other.bin': 'same', **{f'{app}/{f}': t for f, t in exe.items()}, **library}
    assert got['last'] == {'type': 'hxedit-done', 'files': [{'path': res + 'Helix.sym', 'bytes': 'new'}],
                           **{k: v for k, v in result.items() if k != 'changed'}}


def hxedit_python(patcher):
    """The functions of the worker's HXEDIT text, with patcher in the place of hxedit_patch."""
    lines = WORKER.read_text().split('var HXEDIT = [')[1].split('].join("\\n");')[0]
    tree = ast.parse('\n'.join(ast.literal_eval('[' + lines + ']')))
    tree.body = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    env = {'H': patcher, 'hashlib': hashlib, 'inspect': inspect, 'io': io, 'json': json, 'os': os, 'plistlib': plistlib}
    exec(compile(tree, 'HXEDIT', 'exec'), env)
    return types.SimpleNamespace(**{k: env[k] for k in ('hxedit', 'pe_version')})


def version_block(value, pad=b'\0\0'):
    """A string of a PE version resource: length, value length, type, the UTF-16 key and its NUL, padding, the value."""
    text = value.encode('utf-16-le') + b'\0\0'
    return b'\x34\0\x05\0\x01\0' + 'ProductVersion'.encode('utf-16-le') + b'\0\0' + pad + text


@pytest.mark.parametrize('exe, version', [
    (b'MZ' + version_block('3.82.0.0') + b'\x44\0', '3.82.0.0'), (b'MZ' + version_block('3.82', b''), '3.82'),
    (b'MZ' + version_block('3.82 ', b'\0\0\0\0'), '3.82'), (b'MZ' + version_block('3.82')[:-2], '3.82'),
    (b'MZ no version', ''), (b'', '')], ids=['padded', 'no padding', 'space after', 'ends in the value', 'no key', 'no file'])
def test_pe_version_reads_the_exes_product_version(exe, version):
    assert hxedit_python(None).pe_version(exe) == version


@pytest.mark.parametrize('win', [False, True], ids=['mac', 'win'])
def test_hxedit_names_the_changed_files_and_the_md5_of_every_original(tmp_path, win):
    """The installer checks the user's HX Edit against these MD5s, so they are the files' before the patch."""
    files = {'res/a.bin': b'a', 'res/b.bin': b'b', 'HX Edit.exe': version_block('3.82')} if win else {
        'Contents/Resources/a.bin': b'a', 'Contents/Resources/b.bin': b'b',
        'Contents/Info.plist': plistlib.dumps({'CFBundleShortVersionString': '3.82'})}
    for f, b in files.items():
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_bytes(b)
    asked = []

    def patch_app(app, image, stock, sign=True, log=print, shared=None, icon=None):
        asked.append((app, image, stock, sign, shared, icon))
        (tmp_path / next(iter(files))).write_bytes(b'patched')
        (tmp_path / 'new.txt').write_bytes(b'added')
        log('patched')
        return 'plan'

    patcher = types.SimpleNamespace(patch_app=patch_app, report=lambda plan, log: log(f'report of the {plan}'),
                                    check=lambda app, image, stock: ['a problem'], copy_name=lambda image: f'name for {image}')
    res = json.loads(hxedit_python(patcher).hxedit(str(tmp_path), 'image', 'stock', 'keep'))
    assert asked == [(str(tmp_path), 'image', 'stock', False, 'keep', 'later')]
    assert res == {'changed': sorted([next(iter(files)), 'new.txt']), 'report': 'patched\nreport of the plan\n', 'problems': ['a problem'],
                   'version': '3.82', 'layout': 'win' if win else 'mac', 'name': 'name for image',
                   'md5': {f: hashlib.md5(b).hexdigest() for f, b in files.items()}}
