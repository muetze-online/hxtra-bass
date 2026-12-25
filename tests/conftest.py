import gc
import json
import os
import re
import sys
from pathlib import Path

import pytest

import nam_lite

PACKS_MAX = 4 << 30                 # bytes of packed images kept between runs (packs_dir): the ones used last


def nam_json(weights, slimmable=False, metadata=None, **layer):
    """A .nam file's text: a 3-channel A2 Lite WaveNet (made up, no capture in the repo)."""
    lc = {"channels": nam_lite.C, "kernel_sizes": list(nam_lite.nam_pack.KERNEL),
          "dilations": list(nam_lite.nam_pack.DILATION),
          "activation": [{"type": "LeakyReLU", "negative_slope": 0.01}] * 23, "gating_mode": ["none"] * 23,
          "bottleneck": nam_lite.C, "input_size": 1, "condition_size": 1,
          "head": {"bias": True, "kernel_size": 16, "out_channels": 1}, "head1x1": {"active": False},
          "layer1x1": {"active": True, "groups": 1}, "secondary_activation": [None] * 23, "slimmable": None}
    lc.update(layer)
    m = {"architecture": "WaveNet", "config": {"layers": [lc], "head": None, "head_scale": 0.02},
         "weights": list(weights), "sample_rate": 48000}
    if slimmable:
        big = {"architecture": "WaveNet", "config": {"layers": [dict(lc, channels=8, bottleneck=8)], "head": None,
                                                      "head_scale": 0.02}, "weights": [0.0]}
        m = {"architecture": "SlimmableContainer", "config": {"submodels": [{"model": big}, {"model": m}]}}
    if metadata is not None:
        m["metadata"] = metadata
    return json.dumps(m)


@pytest.fixture(scope="session")
def weights():
    return nam_lite.placeholder()


@pytest.fixture
def nam_file(tmp_path, weights):
    """make(weights=None, name="m.nam", **options) -> path of a .nam written from nam_json()."""
    def make(w=None, name="m.nam", **kw):
        p = tmp_path / name
        p.write_text(nam_json(weights if w is None else w, **kw))
        return p
    return make


@pytest.fixture
def m4emu():
    """tests/m4emu.py, or a skip without unicorn; importing it here rather than at the top keeps a file's other tests running."""
    pytest.importorskip("unicorn", reason="no unicorn (pip install unicorn)")
    import m4emu
    return m4emu


def packs_dir():
    """Where the builds of the tests keep their packed images (tools/hxf.py compress), outside the repo: they hold the stock firmware.
    None in CI, which must not keep them and starts empty every time."""
    if os.environ.get("CI"):
        return None
    base = Path.home() / "Library/Caches" if sys.platform == "darwin" else Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "hxtra-bass" / "packs"


@pytest.hookimpl(trylast=True)              # after pytest's own, which makes the base directory's name
def pytest_configure(config):
    """What the builds the tests start get from here on: the packed images of earlier runs (HXTRA_PACKS= turns that off) and, where
    the shell keeps Python from writing bytecode, a place for it that lasts this run, or each of a build's 15 steps compiles its
    modules again."""
    if "HXTRA_PACKS" not in os.environ and (packs := packs_dir()):
        os.environ["HXTRA_PACKS"] = str(packs)
    if os.environ.pop("PYTHONDONTWRITEBYTECODE", None):
        os.environ["PYTHONPYCACHEPREFIX"] = str(config._tmp_path_factory.getbasetemp() / "pycache")


def pytest_sessionfinish(session):
    """Controller only: the packed images not used for longest go, down to PACKS_MAX bytes."""
    packs = os.environ.get("HXTRA_PACKS")
    if hasattr(session.config, "workerinput") or not packs or not os.path.isdir(packs):
        return
    kept = 0
    for e in sorted(os.scandir(packs), key=lambda e: -e.stat().st_mtime):
        kept += e.stat().st_size
        if kept > PACKS_MAX:
            os.remove(e.path)


def pytest_collection_finish(session):
    """The modules and the collected tests stay until the end: out of the garbage collector's sight, or the collection after each
    unicorn test (below) goes over all of them, 30 ms every time."""
    gc.collect()
    gc.freeze()


@pytest.fixture(scope="session", autouse=True)
def relabelled_once():
    """splash_hxtra.relabel (0.3 s) computes each picture once in a process: most features' tests build an Entry 0 with the same
    stock picture. The key is all it reads, and every call gets rows of its own."""
    import splash_hxtra
    real, seen = splash_hxtra.relabel, {}

    def relabel(rows, *args, **kw):
        key = tuple(map(tuple, rows)), args, tuple(sorted(kw.items()))
        if key not in seen:
            seen[key] = real(rows, *args, **kw)
        return [list(row) for row in seen[key]]
    splash_hxtra.relabel = relabel
    yield
    splash_hxtra.relabel = real


@pytest.fixture(scope="session", autouse=True)
def assembled_once():
    """m4asm.assemble_module runs clang (15 ms) once in a process for the same module: 3000 calls, most of them for code assembled
    before. The key is what the code depends on (m4asm.key), here with the source's own directory, where clang looks as well."""
    import m4asm
    real, seen = m4asm.assemble_module, {}

    def assemble_module(src, include=()):
        if os.environ.get(m4asm.CACHE) or not os.path.isfile(src):
            return real(src, include)
        key = m4asm.CLANG, m4asm.key(src, (*include, os.path.dirname(os.path.abspath(src))))
        if key not in seen:
            seen[key] = real(src, include)
        code, symbols = seen[key]
        return code, dict(symbols)
    m4asm.assemble_module = assemble_module
    yield
    m4asm.assemble_module = real


@pytest.hookimpl(wrapper=True)
def pytest_runtest_teardown(item):
    """Free the unicorn engines a test leaves: their hooks refer back to them, so only the garbage collector does, and each one
    still alive makes every fork (subprocess) on macOS about 0.3 s slower."""
    result = yield
    if "m4emu" in item.fixturenames or any(hasattr(item.module, n) for n in ("m4emu", "unicorn")):
        gc.collect()
    return result


# Marked nam upstream, but they check the setup page (web/index.html, web/nam2ir-core.js), which bass changes: they run in every run.
NAM_ALWAYS = ("test_web_i18n.py", "test_web_parity.py")


def pytest_collection_modifyitems(config, items):
    """Upstream NAM A2 Lite tests (marked nam) are skipped unless the -m expression names nam, e.g. pytest -m nam;
    the files in NAM_ALWAYS run either way."""
    if re.search(r"\bnam\b", config.getoption("markexpr") or ""):
        return
    skip = pytest.mark.skip(reason="upstream NAM test: run with -m nam")
    for item in items:
        if "nam" in item.keywords and item.path.name not in NAM_ALWAYS:
            item.add_marker(skip)


def _remove_old_runs(config):
    """Remove earlier pytest-N base dirs, so only this run's failed tests stay in $TMPDIR/pytest-of-<user>.

    A finished run has no .lock any more; a killed run (timeout, Ctrl-C) keeps a .lock naming a process that is
    gone, which pytest would honour for three days (1-8 GB per run piled up). Runs whose process is alive
    (another worktree, another session) are left alone."""
    import shutil
    import uuid

    current = config._tmp_path_factory.getbasetemp()
    root = current.parent
    for d in root.glob("pytest-*"):
        if d == current or d.is_symlink() or not d.name[7:].isdigit():
            continue
        try:
            pid = int((d / ".lock").read_text().strip())
        except FileNotFoundError:
            pid = None
        except (OSError, ValueError):
            continue
        if pid is not None:
            try:
                os.kill(pid, 0)
                continue
            except ProcessLookupError:
                pass
            except OSError:
                continue
        garbage = root / f"garbage-{uuid.uuid4()}"
        try:
            d.rename(garbage)
        except OSError:
            continue
        shutil.rmtree(garbage, ignore_errors=True)


def pytest_sessionstart(session):
    """Controller only (not xdist workers) and only under pytest's own base dir (no --basetemp)."""
    config = session.config
    if hasattr(config, "workerinput") or config.option.basetemp:
        return
    _remove_old_runs(config)
