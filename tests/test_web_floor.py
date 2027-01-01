"""The setup page's Helix Floor (web/floor.js, web/floor-worker.js, tools/floor_web.py, tools/floor_cache.py): the page builds the
file the command tools/floor_choice.py builds, without clang and from the files it loads alone; its rules are the command's; a new
feature is data only; and the HX Stomp's page is what it was. The builds need HELIX_FLOOR_HXF and, for the cache, clang."""
import contextlib
import dataclasses
import hashlib
import itertools
import json
import os
import random
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
import floor_cache as fcache  # noqa: E402
import floor_choice as fc  # noqa: E402
import m4asm  # noqa: E402
import patch_floor_mirror as mirror  # noqa: E402

PAGE = (ROOT / 'web/index.html').read_text()
STOCK = os.environ.get('HELIX_FLOOR_HXF')
node = pytest.mark.skipif(shutil.which('node') is None, reason='node is not installed')
clang = pytest.mark.skipif(not os.path.exists(m4asm.CLANG), reason='no clang')
stock = pytest.mark.skipif(not STOCK or not os.path.exists(STOCK), reason='HELIX_FLOOR_HXF not set')


def data(choices=fc.CHOICES, bases=fcache.BASES, ids=None):
    """What m4cache-floor.json tells the page about the features."""
    ids = ids or [c for c, ch in choices.items() if ch.web]
    return {'stock': {'file': 'stock.hxf', 'md5': ''}, 'boot': 'v1 3.80.0', 'text': fc.TEXT, 'clashes': fc.clashes(ids, bases),
            'choices': [{'id': c, 'title': choices[c].title, 'needs': list(choices[c].needs), 'ticked': choices[c].ticked,
                         'about': {}} for c in ids]}


def js(code, *args):
    r = subprocess.run(['node', '-e', f'const Floor = require({json.dumps(str(ROOT / "web/floor.js"))});'
                        f'const args = JSON.parse(require("fs").readFileSync(0));\n{code}'],
                       input=json.dumps(args), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


# ---- the rules ----

def test_page_offers_all_but_the_mirror():
    assert set(fcache.offered()) == set(fc.CHOICES) - {'screen_mirror'}
    assert not fc.CHOICES['nam'].ticked                         # NAM is an option (muetze 2026-12-11)


def test_known_files_with_and_without_nam():
    """Each base's modules are in the cache: the choices it is made of are there with NAM and without."""
    quick, every = fcache.pinned(True), fcache.pinned()
    assert set(quick) <= set(every) and len(set(every)) == len(every)
    own = {c for c in quick if 'nam' not in c}
    assert {c[1:] for c in quick if 'nam' in c} == own and all(c[0] == 'nam' for c in set(quick) - own)
    assert {fc.base_for(c) for c in own} == {'stock'} and {fc.base_for(c) for c in set(quick) - own} == {'unbound'}


def test_every_offered_feature_has_its_text():
    assert set(fcache.ABOUT) == set(fcache.offered())
    assert all(set(t) == {'en', 'de'} and all(t.values()) for t in fcache.ABOUT.values())
    assert set(fcache.PICTURES) <= set(fcache.ABOUT)
    assert all((ROOT / f'docs/assets/{name}-{lang}.svg').exists() for name in fcache.PICTURES.values() for lang in ('en', 'de'))


@pytest.mark.parametrize('bases', [('stock',), ('unbound',), ('stock', 'unbound')], ids='+'.join)
def test_clashes_are_the_commands_rule(bases):
    ids, rng = list(fc.CHOICES), random.Random(1)
    groups = [set(g) for g in fc.clashes(ids, bases)]
    some = [set(c) for n in (1, 2) for c in itertools.combinations(ids, n)]
    some += [set(rng.sample(ids, rng.randint(3, len(ids)))) for _ in range(300)]
    for chosen in some:
        closed = fc.closure(chosen)
        assert any(fc.fits(closed, b) for b in bases) == (not any(g <= set(closed) for g in groups)), closed


# a made-up unit on which much clashes, as nothing does on the stock base today
RULES = {'choices': [dict(id=i, title=i.upper(), needs=n, ticked=t, about={}) for i, n, t in
                     [('a', [], True), ('b', ['a'], False), ('c', [], True), ('d', [], False), ('e', ['d'], False), ('f', [], False)]],
         'clashes': [['b', 'c'], ['a', 'd'], ['f']], 'text': fc.TEXT}


@node
def test_ticking_keeps_the_choice_buildable():
    out = js('''Floor.rules.load(args[0]);
const say = [Floor.picked(), ["b", "d", "e", "f"].map((c) => Floor.rules.why(c, "de"))];
Floor.rules.tick("b", true); say.push(Floor.picked());          // clashes with c: nothing happens
Floor.rules.tick("c", false); Floor.rules.tick("b", true); say.push(Floor.picked());
say.push(Floor.rules.why("c", "en"));
Floor.rules.tick("a", false); say.push(Floor.picked());         // b needs it: goes too
Floor.rules.tick("e", true); say.push(Floor.picked());          // brings d
console.log(JSON.stringify(say))''', RULES)
    assert out == [['a', 'c'], ['B passt nicht zusammen mit C.', 'D passt nicht zusammen mit A.', 'E passt nicht zusammen mit A.',
                                'F ist auf dem Helix Floor nicht möglich.'], ['a', 'c'], ['a', 'b'],
                   'C does not go together with B.', [], ['d', 'e']]


@node
@pytest.mark.parametrize('bases', [('stock',), ('unbound',)], ids='+'.join)
def test_page_greys_out_what_the_command_refuses(bases):
    """Every feature against random choices that can be built, in the page's JavaScript and in floor_choice."""
    rng, ids = random.Random(2), [c for c in fc.CHOICES if fc.fits([*fc.closure([c])], bases[0])]
    sets = []
    while len(sets) < 60:
        chosen = fc.closure(rng.sample(ids, rng.randint(0, len(ids))))
        if fc.fits(chosen, bases[0]):
            sets.append(chosen)
    got = js('Floor.rules.load(args[0]); console.log(JSON.stringify(args[1].map((s) => args[2].filter((c) => Floor.rules.clash(c, s)))))',
             data(bases=bases, ids=list(fc.CHOICES)), sets, list(fc.CHOICES))
    assert got == [[c for c in fc.CHOICES if not fc.fits(fc.closure([*s, c]), bases[0])] for s in sets]


@node
def test_a_new_feature_is_data_only(monkeypatch):
    """One more entry in floor_choice.CHOICES reaches the page: in the file, ticked, with what it needs."""
    monkeypatch.setitem(fc.CHOICES, 'brand_new', fc.Choice('Brand New', needs=('gr',)))
    assert 'brand_new' in fcache.offered()
    assert js('Floor.rules.load(args[0]); Floor.rules.tick("gr", false); const off = Floor.picked().includes("brand_new");'
              'Floor.rules.tick("brand_new", true); console.log(JSON.stringify([off, Floor.picked().includes("gr")]))', data()) == [False, True]
    for path in ('web/floor.js', 'web/floor-worker.js', 'web/index.html'):
        text = (ROOT / path).read_text()
        assert not [c for c in fc.CHOICES if '_' in c and re.search(rf'\b{c}\b', text.replace('"dist_mix", ...', ''))], path


# ---- the words ----

# "step N" in the page's languages
STEP = r'(?:step|schritt|étape|pas[so]|passaggi|кро[кц]|ステップ|手順|第)\w*\s*[{n}]|[{n}]\s*(?:단계|步)'


@node
def test_words_name_the_floor_and_never_a_base():
    """Every text of the page in each of its languages, as the Floor's page shows it."""
    en, langs = (json.loads(re.search(rf'var {v} = (\{{.*?\n\}});', PAGE, re.S).group(1)) for v in ('EN', 'LANGS'))
    assert len(langs) > 8 and all(re.search(STEP.format(n='67'), langs[lang]['fw.namText'], re.I) for lang in langs), 'STEP misses a language'
    words = js('''Floor.rules.load(args[0]); const out = {};
for (const lang in args[1]) for (const k in args[1].en) out[lang + " " + k] = Floor.words(lang, k, args[1][lang][k] || args[1].en[k]);
console.log(JSON.stringify(out))''', data(), {'en': en, **langs})
    assert len(words) == len(en) * (1 + len(langs))
    hidden = ('ram.', 'hxe.two', 's5.kMid', 's5.kCut', 'feat.', 'dsp.', 'opt.o', 'device.', 'nav.', 's1.c1', 's3.li7', 'rec.xl', 'faq.q7',
              'faq.a7', 'xl.warn', 'hxe.note4')     # hxe.two names both units; hxe.note4 (hidden there) is about the HX Stomp's copy; xl.warn is about the HX Stomp XL on every unit's page
    for k, text in words.items():
        lang, key = k.split()
        if not key.startswith(hidden):
            assert not re.search(r'HX[ _-]?Stomp|Page ›|Xenomorph|page 3|\{(file|boot)\}', text), k
            assert not re.search(STEP.format(n='67'), text, re.I), k
            assert key in ('s5.li2', 'fw.namText') or not re.search(STEP.format(n='5'), text, re.I), k     # the converter
        assert not re.search(r'unbound|stock base', text, re.I), k
        assert lang not in ('en', 'de') or not re.search(r'\bbase\b|\bBasis\b', text, re.I), k          # an everyday word elsewhere
    about = ' '.join(t for a in fcache.ABOUT.values() for t in a.values()) + ' '.join(c.title for c in fc.CHOICES.values())
    assert not re.search(r'unbound|\bbase\b|\bBasis\b', about, re.I)


def test_floor_texts_have_both_languages():
    text = (ROOT / 'web/floor.js').read_text()
    en, de = (re.findall(r'^      "([\w.]+)":', part, re.M) for part in re.search(r'    en: \{(.*?)    de: \{(.*?)\n  \};', text, re.S).groups())
    assert en == de and len(en) > 20


def test_the_floor_has_loxtra_edit_too():
    text = (ROOT / 'web/floor.js').read_text()
    assert '#hx-edit' not in ''.join(re.findall(r'hide\("body\.floor".*?\]', text, re.S))
    assert 'getElementById("hxeTwo").hidden = false' in text and 'id="hxeTwo" hidden' in PAGE    # with the Floor on offer


# ---- the HX Stomp's page ----

def test_stomp_page_uses_the_floor_only_where_it_is_picked():
    """Each line of the page with the Floor in it does nothing for another device."""
    lines = [ln.strip() for ln in PAGE.splitlines() if 'Floor.' in ln or 'floor.js' in ln or '"floor"' in ln]
    guarded = [ln for ln in lines if 'device === Floor.UNIT' in ln]
    assert set(lines) - set(guarded) == {
        '<div id="floor" hidden></div>', '<script src="floor.js"></script>',
        'cacheFiles[Floor.UNIT] = "m4cache-floor.json";        // the Helix Floor (floor.js): offered where the release has it',
        'redraw.push(function () { Floor.draw(lang); });',
        'if (unit === Floor.UNIT) Floor.offer(caches[unit]);'}
    pages = (ROOT / '.github/workflows/pages.yml').read_text()
    assert 'cp -r web tools ' in pages and 'cp -r src/m4 src/sharc ' in pages and 'cp -r unbound ' in pages
    assert 'value="Helix_Floor"' not in PAGE                    # the third device comes with the file
    assert 'floor' not in (ROOT / 'web/firmware-worker.js').read_text().lower()


@pytest.mark.skipif(shutil.which('bash') is None, reason='no bash')
@pytest.mark.parametrize('assets, broken, code, got', [
    ('m4cache.json m4cache-xl.json m4cache-floor.json', '', 0, True), ('m4cache.json m4cache-xl.json', '', 0, False),
    ('m4cache.json m4cache-floor.json.bak', '', 0, False),
    ('m4cache.json m4cache-floor.json', 'download', 1, False), ('m4cache.json m4cache-floor.json', 'view', 1, False)])
def test_the_site_has_the_floor_when_the_release_does(tmp_path, assets, broken, code, got):
    """The Floor went off the page without a word when its file's download failed (`|| true`). Now a release without the file leaves
    it out, and anything that fails stops the deployment: the step's own lines in GitHub's shell, with a gh that answers for one release."""
    text = (ROOT / '.github/workflows/pages.yml').read_text()
    step = re.search(r'^ +# the Helix Floor \(tools/floor_cache\.py\).*?\n(.*?^ +fi\n)', text, re.M | re.S).group(1)
    (tmp_path / '_site').mkdir()
    gh = tmp_path / 'gh'
    gh.write_text(f'''#!/bin/bash
[ "$2" = "{broken}" ] && [[ "$2" = view || "$*" = *m4cache-floor.json* ]] && {{ echo "HTTP 503" >&2; exit 1; }}
case "$2" in
  view) printf '%s\\n' {assets} ;;
  download) echo cache > "${{@: -1}}/m4cache-floor.json" ;;
esac
''')
    gh.chmod(0o755)
    env = {**os.environ, 'PATH': f'{tmp_path}:{os.environ["PATH"]}', 'TAG': 'v1', 'GITHUB_REPOSITORY': 'a/b'}
    r = subprocess.run(['bash', '-e', '-c', step], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert r.returncode == code, r.stdout + r.stderr
    assert (tmp_path / '_site/m4cache-floor.json').exists() == got
    assert ('does not offer the Helix Floor' in r.stdout) == (code == 0 and not got)


# ---- the build ----

@clang
def test_an_address_put_in_later_is_the_one_assembled():
    import patch_floor_breathing_line as line
    import patch_floor_edit_keep as keep
    for src, name in ((line.SRC, 'GR_COVERED'), (keep.SRC, 'NEXT')):
        for address in (0x28101235, 0x2030f00c):
            code, symbols = mirror.assemble(src, f'.equ {name}, {address:#x}\n')
            assert mirror.assemble_at(src, name, address) == (bytes(code), symbols), name


def site(root):
    """A copy of the page's files: the sources of a cache made of a few choices, and no other file of the repository. Its modules are
    those of the smaller choices a release takes them from (fcache.make's quick ones, all of them would take minutes)."""
    ids, quick = fcache.offered(), fcache.pinned(True)
    chosen = [(), tuple(fc.closure(['auto_gain'])), tuple(c for c in ids if c != 'nam'), tuple(fc.closure(['nam', 'dist_mix'])), tuple(ids)]
    also = [c for c in quick if len(c) < 4]
    assert set(chosen) <= set(quick) and not set(also) & {tuple(c) for c in random_choices()}
    cache = fcache.make(STOCK, 'v0.0.0-test', 4, only=chosen, also=also)
    for path in cache['sources']:
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / path, root / path)
    (root / 'm4cache-floor.json').write_text(json.dumps(cache))
    return cache


def random_choices():
    rng = random.Random(5)
    return [fc.closure(rng.sample(fcache.offered(), n)) for n in (4, 9, 15)]


@stock
@clang
def test_page_builds_the_commands_file(tmp_path):
    """Without clang and from the page's files alone, for choices the cache was not made of too: byte for byte the command's file. A
    module the released cache lacks (one that differs with what else is chosen) fails here."""
    root, cache = tmp_path, site(tmp_path)
    env = {k: v for k, v in os.environ.items() if not k.startswith(('HX_', 'HXTRA_', 'HELIX_'))}

    def both(job):
        n, ids = job
        page, command = root / f'page{n}.hxf', root / f'command{n}.hxf'
        for argv, e in (([root / 'tools/floor_web.py', ','.join(ids), STOCK, page, root / 'm4cache-floor.json'],
                         {**env, 'HX_CLANG': '/nonexistent/clang'}),
                        ([ROOT / 'tools/floor_choice.py', ','.join(ids), '-o', command, '--stock', STOCK], env)):
            r = subprocess.run([sys.executable, *map(str, argv)], env=e, capture_output=True, text=True)
            assert r.returncode == 0, (ids, r.stdout[-2000:] + r.stderr[-2000:])
        out = [hashlib.md5(p.read_bytes()).hexdigest() for p in (page, command)]
        page.unlink(), command.unlink()
        return ids, out

    assert {p.split('/')[0] for p in cache['sources']} == {'src', 'tools', 'unbound'}
    known = [k.split('+') if k else [] for k in cache['md5']]
    with ThreadPoolExecutor(4) as pool:
        for ids, (page, command) in pool.map(both, enumerate(known + random_choices())):
            assert page == command, ids
            assert cache['md5'].get('+'.join(ids), page) == page, ids

    # what is published holds our code, names and MD5s, nothing of Line 6's file
    assert set(cache) == {'unit', 'release', 'stock', 'boot', 'choices', 'clashes', 'text', 'md5', 'sources', 'modules'}
    assert all(set(m) == {'code', 'symbols'} for m in cache['modules'].values())
    assert len(json.dumps(cache)) < 300_000


def test_a_script_of_unbound_runs_as_in_a_new_python(tmp_path, monkeypatch):
    """Its hxf is not ours, its environment is the one it is given, and nothing of it is left."""
    import floor_web
    import hxf
    theirs = ROOT / 'unbound/tools/probe.py'
    monkeypatch.setattr(floor_web, 'script', lambda argv, say: (0, repr((__import__('hxf').__file__, dict(os.environ), 'floor_web' in sys.modules))))
    before = dict(os.environ), list(sys.path), dict(sys.modules)
    with floor_web.in_process('cache.json', print, print):
        r = subprocess.run([sys.executable, str(theirs)], capture_output=True, text=True, env={'NAM_PAIR': '1'})
    file, env, ours = eval(r.stdout)
    assert file == str(ROOT / 'unbound/tools/hxf.py') and env == {'NAM_PAIR': '1'} and not ours
    assert (dict(os.environ), list(sys.path)) == before[:2] and sys.modules['hxf'] is hxf
    assert {n: m for n, m in sys.modules.items() if floor_web.inside(m)} == {n: m for n, m in before[2].items() if floor_web.inside(m)}


def test_choice_defaults():
    assert {f.name: f.default for f in dataclasses.fields(fc.Choice)}.items() >= {'web': True, 'ticked': True}.items()


def test_no_cache_with_a_boot_text_of_ones_own(monkeypatch):
    """The page would show it, and the file built there has the default one."""
    monkeypatch.setenv('HX_SPLASH_TEXT', 'mine')
    with pytest.raises(SystemExit, match='unset HX_SPLASH_TEXT'):
        fcache.make('no-stock.hxf')


def test_release_attaches_the_floors_file(tmp_path, monkeypatch):
    import release
    monkeypatch.setattr(release, 'ROOT', str(tmp_path))
    monkeypatch.setattr(release, 'check_version', lambda *_: None)
    monkeypatch.setattr(release, 'check_languages', lambda path: None)
    monkeypatch.setattr(release, 'git', lambda *a: '' if a[0] == 'status' or a[0] == 'rev-parse' and '-q' in a else
                        'https://github.com/example/hxtra.git' if a[0] == 'remote' else 'ready')
    monkeypatch.setattr(release.m4cache, 'make', lambda *a, **k: {'modules': {}, 'features': []})
    monkeypatch.setattr(release.floor_cache, 'check_stock', os.path.abspath)
    monkeypatch.setattr(release.floor_cache, 'make', lambda stock, tag, n: {'stock': stock, 'release': tag, 'choices': [], 'modules': {},
                                                                          'md5': {}})
    calls = []
    monkeypatch.setattr(release, 'check_commit', lambda sha: None)
    monkeypatch.setattr(release, 'pack_check', lambda *_: None)
    monkeypatch.setattr(release, 'checkout', lambda sha: contextlib.nullcontext(str(tmp_path)))
    monkeypatch.setattr(release.shutil, 'which', lambda tool: tool)

    def run(command, **k):
        calls.append(command)
        if '--commit' in command:                                   # the caches' own call, here in this process
            monkeypatch.setattr(sys, 'argv', command[1:])
            release.main()
        return subprocess.CompletedProcess(command, 0)
    monkeypatch.setattr(release.subprocess, 'run', run)
    monkeypatch.setattr(sys, 'argv', ['release.py', 'stomp.hxf', 'v1.0.0', '--xl-stock', 'xl.hxf', '--floor-stock', 'floor.hxf'])
    release.main()
    assert len(calls) == 2 and str(tmp_path / 'build/m4cache-floor.json') in calls[1]
    assert json.loads((tmp_path / 'build/m4cache-floor.json').read_text())['stock'] == os.path.abspath('floor.hxf')


# ---- the worker ----

# web/floor-worker.js as a worker loads it, on stand-ins for the network and Pyodide: what it sends the page for each job
WORKER = r"""
const vm = require('vm'), fs = require('fs'), path = require('path');
const jobs = JSON.parse(fs.readFileSync(0, 'utf8')), web = process.argv[1];
let sent = [];
global.self = {postMessage(m) { sent.push(m); }, location: {href: 'https://page.invalid/web/floor-worker.js'}};
global.importScripts = (name) => vm.runInThisContext(fs.readFileSync(path.join(web, name), 'utf8'), {filename: name});
importScripts('floor-worker.js');
(async () => {
  const out = [{sources: SOURCES, cache: CACHE, steps: FLOOR_STEP}];
  for (const job of jobs) {
    const fetched = [], written = [], built = [];
    sent = [];
    global.fetch = async (url) => {
      const name = url.replace('https://page.invalid/', '');
      fetched.push(name);
      const text = name === 'm4cache-floor.json' ? JSON.stringify(job.cache) : job.cache.sources.includes(name) ? name : null;
      return {ok: text !== null, status: text === null ? 404 : 200, arrayBuffer: async () => new TextEncoder().encode(text).buffer};
    };
    const md5 = (file) => file === '/repo/build/stock.hxf' ? job.stock : job.made;
    const p = {
      toPy: (x) => x,
      globals: {get: (name) => ({md5})[name]},
      runPython: (code) => code.startsWith('lambda ids') ? (ids, say, starts) => {
        built.push(ids);
        for (const s of job.scripts) { starts(s); }
        for (const line of job.lines) { say(line); }
      } : undefined,
      FS: {mkdirTree() {}, writeFile: (name) => { written.push(name); }, readFile: () => new Uint8Array([1, 2, 3])}};
    boot = async () => p;
    self.onmessage({data: {stock: new ArrayBuffer(4), features: job.features}});
    while (!sent.some((m) => m.type === 'done' || m.type === 'error')) { await new Promise((r) => setImmediate(r)); }
    out.push({fetched, written, built, sent: sent.map((m) => m.type === 'done' ? {...m, bytes: Array.from(new Uint8Array(m.bytes))} : m)});
  }
  process.stdout.write(JSON.stringify(out));
})();
"""


def worker(*jobs):
    r = subprocess.run(['node', '-e', WORKER, str(ROOT / 'web')], input=json.dumps(jobs), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def job(features, made='m' * 32, stock_md5='s' * 32, known=(), **more):
    """A build of features: the built file's MD5, the stock file's, and the choices whose MD5 the cache knows (as `made`)."""
    import floor_overlay as fo
    names = ', '.join(features) or 'none'
    cache = {'unit': 'Helix_Floor', 'release': 'v9.9.9', 'stock': {'md5': 's' * 32}, 'sources': ['tools/floor_web.py', 'src/m4/floor/a.s'],
             'choices': data()['choices'], 'md5': {fcache.key(c): 'm' * 32 for c in known}}
    lines = [f'Base {b}; budget of {names}:' for b in fo.BASES] + [f'\nDone: floor.hxf (base {b}, features: {names}), MD5 x' for b in fo.BASES]
    return {'cache': cache, 'features': features, 'made': made, 'stock': stock_md5, 'lines': lines,
            'scripts': ['floor_choice.py', 'floor_unbound.py', 'floor_overlay.py', 'l6ia_verify.py', 'hxf.py'], **more}


@node
def test_the_worker_rates_the_file_by_the_caches_md5():
    """The file a user flashes is 'verified' only where the cache knows the choice and its MD5 is the built file's; the choice's
    name in the cache is floor_cache.key's. The features go to the build in the cache's order, whatever the page's."""
    import floor_overlay as fo
    src = (ROOT / 'tools/floor_overlay.py').read_text()
    assert 'print(f"Base {base_name}; budget of' in src and '(base {base_name}, features:' in src, 'the lines the worker rewrites'
    ids = fc.closure(['gr', 'dist_mix'])
    order = [c['id'] for c in data()['choices']]
    assert ids != sorted(ids, reverse=True) and ids == [c for c in order if c in ids]
    first, known, changed, unknown, none = worker(job(sorted(ids, reverse=True), known=[ids]), job(ids, known=[ids], made='x' * 32),
                                                  job(ids, known=[[]]), job([], known=[[]]))[0:5]
    assert first == {'sources': [], 'cache': {}, 'steps': first['steps']}, "the HX Stomp's sources and caches stay out"
    assert all((ROOT / 'tools' / name).exists() for name in first['steps']) and sorted(first['steps'].values()) == [3, 4, 5, 6]
    done = known['sent'][-1]
    assert done == {'type': 'done', 'unit': 'Helix_Floor', 'file': 'LoXtra_Floor_v9.9.9.hxf', 'bytes': [1, 2, 3], 'md5': 'm' * 32,
                    'pinned': True, 'ram': {'error': 'not on the Helix Floor'}}
    assert known['built'] == [ids] and known['fetched'] == ['m4cache-floor.json', 'tools/floor_web.py', 'src/m4/floor/a.s']
    assert set(known['written']) == {'/repo/tools/floor_web.py', '/repo/src/m4/floor/a.s', '/repo/m4cache-floor.json', '/repo/build/stock.hxf'}
    assert [m['step'] for m in known['sent'] if m['type'] == 'progress'] == [1, 2, 3, 4, 5, 6]
    log = ''.join(m['text'] for m in known['sent'] if m['type'] == 'log')
    names = ', '.join(sorted(ids, reverse=True))                # the stand-in's lines, as floor_overlay writes them
    assert log.count(f'Budget of {names}:\n') == 2 and log.count(f'Done: floor.hxf (features: {names}), MD5 x\n') == 2
    assert not re.search(r'(?i)\bbase\b|unbound', log), 'the page names no base'
    assert changed['sent'][-1]['pinned'] is False and unknown['sent'][-1]['pinned'] is None
    assert none['sent'][-1]['pinned'] is True and none['built'] == [[]]


@node
def test_the_worker_refuses_another_stock_file_and_an_unknown_feature():
    """Before anything is built; the page tells a wrong file by the message's words (index.html)."""
    wrong, feature = worker(job(['gr'], stock_md5='0' * 32), job(['gr', 'no_such']))[1:]
    assert wrong['built'] == [] and wrong['sent'][-1]['type'] == 'error'
    said = re.search(r'if \(/([^/]+)/\.test\(m\.text\)\) fwShow\("bad", \["fw\.wrongTitle"\]', PAGE).group(1)
    assert re.search(said, wrong['sent'][-1]['text']) and '0' * 32 in wrong['sent'][-1]['text']
    assert feature['built'] == [] and feature['sent'][-1] == {'type': 'error', 'text': 'This release has no feature no_such.'}
