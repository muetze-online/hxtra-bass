#!/usr/bin/env python3
"""A build's steps in one Python process, each in its own module graph and environment.

Some steps of a build need fresh module state: several modules read the environment when first imported (the kernel
variant, the switches) or patch other modules (stage_model patches patch_amp; nam_floor patches nam_multi), and a step
that builds another kernel variant needs its own copies of them. Such a step runs here as a stage: a script (or `-c`
code) run as __main__ in this process, as a child process would run it, but without starting one (the web builder
runs the build in Pyodide, which cannot start processes).

    stage(argv, env=None, cwd=None) -> str
        Runs argv[0] (a script's path; or "-c", the code, its arguments) as __main__ with sys.argv = argv (["-c",
        *arguments] for code). env: the stage's whole environment (os.environ becomes exactly env, as subprocess's
        env=); None: this one. cwd: the stage's working folder (None: unchanged). The repo modules this process holds
        are set aside for the stage (it imports its own, under its environment) and put back after it, and the
        stage's are dropped: neither sees the other's module state. os.environ, sys.argv, sys.path (the stage's
        starts with its script's folder, as python's does), the working folder, __main__, sys.stdout and sys.stderr
        are restored whatever the stage does. Returns the stage's stdout. A SystemExit other than 0 / None, or an
        exception, raises StageError (a RuntimeError) with the stage's stdout, stderr and the message or traceback.
    fresh(name) -> module
        Drops the repo modules from sys.modules and imports `name` anew: for a caller that wants clean state and holds
        no repo module itself.
    memo(kind) -> dict
        A dict for as long as this process runs, outside every dropped module (fn_run itself is never dropped): values
        a stage computes that are the same in every module graph (fn6a_images' Lite tables end).

Repo modules: every module whose file lies under this repository (helix-floor/floor, tools, tools/sharc, ...) or under
the FN debug overlay folder (NAM_FN_OVERLAY), except fn_run and __main__ and except installed packages (a site-packages
or dist-packages folder, or the interpreter's own folders: a virtual environment inside the checkout).
"""
import builtins
import importlib
import io
import os
import runpy
import sys
import traceback
import types

HERE = os.path.dirname(os.path.abspath(__file__))
TOP = os.path.normpath(os.path.join(HERE, "..", ".."))
KEEP = ("fn_run", "__main__")
_MEMO = {}


class StageError(RuntimeError):
    """A stage that ended with a SystemExit other than 0 / None or an exception: str() = its output and the reason."""

    def __init__(self, argv, stdout, stderr, why):
        self.argv, self.stdout, self.stderr, self.why = list(argv), stdout, stderr, why
        name = "-c code" if argv[0] == "-c" else os.path.basename(argv[0])
        super().__init__(f"{name} failed:\n{stdout}\n{stderr}\n{why}".rstrip())


def _roots():
    roots = [TOP]
    ov = os.environ.get("NAM_FN_OVERLAY")
    if ov:
        roots.append(os.path.abspath(ov))
    return tuple(os.path.normcase(os.path.normpath(r)) + os.sep for r in roots)


def _foreign():
    """The interpreter's folders that lie inside the checkout (a virtual environment there)."""
    top = os.path.normcase(TOP) + os.sep
    dirs = {os.path.normcase(os.path.normpath(d)) + os.sep for d in (sys.prefix, sys.base_prefix, sys.exec_prefix)}
    return tuple(d for d in dirs if d.startswith(top))


def _under(path, roots):
    p = os.path.normcase(os.path.normpath(os.path.abspath(path)))
    if {"site-packages", "dist-packages"} & set(p.split(os.sep)) or (p + os.sep).startswith(_foreign()):
        return False
    return any((p + os.sep).startswith(r) for r in roots)


def _is_repo(m, roots):
    f = getattr(m, "__file__", None)
    if f:
        return _under(f, roots)
    return any(_under(p, roots) for p in (getattr(m, "__path__", None) or ()))


def _repo_names():
    roots = _roots()
    return [n for n, m in list(sys.modules.items())
            if n not in KEEP and isinstance(m, types.ModuleType) and _is_repo(m, roots)]


def drop():
    """Remove the repo modules from sys.modules. Returns them {name: module}."""
    return {n: sys.modules.pop(n) for n in _repo_names()}


def fresh(name):
    drop()
    return importlib.import_module(name)


def memo(kind):
    return _MEMO.setdefault(kind, {})


def _base_path(path):
    """sys.path without the repo's folders (and without '' / the working folder when it is one of them): what a new
    python process starts with besides its script's folder."""
    roots = _roots()
    return [p for p in path if not _under(p or os.getcwd(), roots)]


def stage(argv, env=None, cwd=None):
    argv = [str(a) for a in argv]
    env0, argv0, path0, cwd0 = dict(os.environ), sys.argv, list(sys.path), os.getcwd()
    out0, err0, main0 = sys.stdout, sys.stderr, sys.modules.get("__main__")
    held = drop()                                  # the caller's repo modules, set aside
    out, err, why = io.StringIO(), io.StringIO(), None
    try:
        if env is not None:
            os.environ.clear()
            os.environ.update(env)
        if cwd is not None:
            os.chdir(cwd)
        base = _base_path(path0)
        sys.stdout, sys.stderr = out, err
        try:
            if argv[0] == "-c":
                sys.argv = ["-c"] + argv[2:]
                sys.path[:] = [os.getcwd()] + base
                m = types.ModuleType("__main__")
                m.__dict__["__builtins__"] = builtins
                sys.modules["__main__"] = m
                exec(compile(argv[1], "<string>", "exec"), m.__dict__)
            else:
                script = os.path.abspath(argv[0])
                sys.argv = argv
                sys.path[:] = [os.path.dirname(script)] + base
                runpy.run_path(script, run_name="__main__")
        except SystemExit as e:
            if e.code not in (None, 0):
                why = e.code if isinstance(e.code, str) else f"exit status {e.code}"
        except Exception:                          # noqa: BLE001  (the stage's failure, reported as its rc 1)
            why = traceback.format_exc()
    finally:
        sys.stdout, sys.stderr = out0, err0
        drop()                                     # the stage's modules
        sys.modules.update(held)
        if main0 is not None:
            sys.modules["__main__"] = main0
        os.environ.clear()
        os.environ.update(env0)
        os.chdir(cwd0)
        sys.argv = argv0
        sys.path[:] = path0
    if why is not None:
        raise StageError(argv, out.getvalue(), err.getvalue(), why)
    return out.getvalue()
