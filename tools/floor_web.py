#!/usr/bin/env python3
"""floor_web.py - tools/floor_choice.py's build in one process and without clang: the setup page's (web/floor-worker.js, Pyodide,
where no process can be started). It runs the very command, floor_choice.py IDS -o OUT --stock STOCK, and each Python script that one
starts, here; their M4 code comes from the release's m4cache-floor.json (tools/floor_cache.py). So the page and the command make the
same file (tests/test_floor_web.py).

  floor_web.py IDS STOCK OUT CACHE [--sources FILE] [--nam FILE]
      --sources   the repository's files it read, a JSON list, for floor_cache.py
      --nam       NAM's base, made before (floor_unbound.py): floor_cache.py builds many files on it
"""
import argparse
import contextlib
import io
import json
import os
import runpy
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import m4asm  # noqa: E402

PARTS = tuple(p + os.sep for p in ('tools', 'src', 'unbound'))        # the repository's folders a build reads
OURS = ('HX_', 'HXTRA_', 'HELIX_')      # variables the build reads: none but the cache's is set here


class Said(io.StringIO):
    """What a script prints, also given line by line to say."""

    def __init__(self, say):
        super().__init__()
        self.say, self.rest = say, ''

    def write(self, text):
        lines = (self.rest + text).split('\n')
        self.rest = lines.pop()
        for line in lines:
            self.say(line)
        return super().write(text)


def script(argv, say):
    """(exit code, output) of the Python script argv[0] with its arguments, run here as `python argv...` would."""
    out, before, code = Said(say), sys.argv, 0
    sys.argv = list(argv)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                runpy.run_path(argv[0], run_name='__main__')
            except SystemExit as e:
                if e.code not in (None, 0):
                    code = e.code if isinstance(e.code, int) else 1
                    if code != e.code:
                        print(e.code)
    finally:
        sys.argv = before
    return code, out.getvalue()


def inside(module):
    return (getattr(module, '__file__', None) or '').startswith(ROOT + os.sep)


@contextlib.contextmanager
def fresh(folder, env, read):
    """As a new python in env that runs a script of folder: none of the repository's modules loaded, none of its folders searched.
    unbound/ has modules by the names of ours (hxf, l6ia, ...). read gets the files of the modules it loads."""
    ours = {n: m for n, m in sys.modules.items() if inside(m) and n != '__main__'}
    path, before = list(sys.path), dict(os.environ)
    for n in ours:
        del sys.modules[n]
    sys.path[:] = [folder] + [p for p in path if not os.path.abspath(p).startswith(ROOT)]
    os.environ.clear()
    os.environ.update(env)
    try:
        yield
    finally:
        for n in [n for n, m in sys.modules.items() if inside(m) and n != '__main__']:
            read.add(sys.modules.pop(n).__file__)
        sys.modules.update(ours)
        sys.path[:] = path
        os.environ.clear()
        os.environ.update(before)


READ = set()            # the files of the modules fresh() ran with


@contextlib.contextmanager
def in_process(cache, say, starts):
    """subprocess.run of a Python script runs it here, starts(its name) told before (tools/ only);
    only OURS from the cache in the environment."""
    def run(argv, check=False, capture_output=False, text=None, env=None):
        folder = os.path.dirname(os.path.abspath(argv[1]))
        if folder == HERE:
            starts(os.path.basename(argv[1]))
            code, out = script(argv[1:], say)
        else:                                   # what unbound/'s scripts print is not for the page's log
            with fresh(folder, os.environ if env is None else env, READ):
                code, out = script(argv[1:], lambda line: None)
        if check and code:
            raise SystemExit(out)
        return subprocess.CompletedProcess(argv, code, out if capture_output else None, '' if capture_output else None)
    kept, real = {k: os.environ.pop(k) for k in list(os.environ) if k.startswith(OURS)}, subprocess.run
    os.environ[m4asm.CACHE] = cache
    subprocess.run = run
    try:
        yield
    finally:
        subprocess.run = real
        del os.environ[m4asm.CACHE]
        os.environ.update(kept)


def build(ids, stock, out, cache, say=lambda line: None, starts=lambda name: None, nam=None):
    """Builds the features ids (a list) on the file stock into the file out; SystemExit with the scripts' output if that fails."""
    with in_process(os.path.abspath(cache), say, starts):
        code, text = script([os.path.join(HERE, 'floor_choice.py'), ','.join(ids), '-o', out, '--stock', stock, *(['--nam', nam] if nam else [])], say)
    if code:
        raise SystemExit(text)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ('ids', 'stock', 'out', 'cache'):
        ap.add_argument(name)
    ap.add_argument('--sources')
    ap.add_argument('--nam')
    a = ap.parse_args()
    read = set()
    if a.sources:
        sys.addaudithook(lambda event, args: read.add(args[0]) if event == 'open' and isinstance(args[0], str) else None)
    build([c for c in a.ids.split(',') if c], a.stock, a.out, a.cache, nam=a.nam,
          say=lambda line: print(line, file=sys.__stdout__))        # not the redirected one
    if a.sources:
        read |= READ | {m.__file__ for m in list(sys.modules.values()) if getattr(m, '__file__', None)} | {os.path.abspath(__file__)}
        files = {os.path.relpath(os.path.realpath(p), os.path.realpath(ROOT)) for p in read}
        with open(a.sources, 'w') as f:
            json.dump(sorted(p for p in files if p.startswith(PARTS) and '__pycache__' not in p), f)


if __name__ == '__main__':
    main()
