"""build.py itself, without firmware: its options and switches, the lock on its work directory, and what it leaves when a step fails.
What it builds is tests/test_firmware.py and the features' own tests."""
import hashlib
import importlib.util
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

pytest.importorskip('fcntl', reason='no fcntl: build.py takes no lock')


@pytest.fixture
def build(tmp_path, monkeypatch):
    """build.py as a module that takes tmp_path/stock.hxf for an HX Stomp's stock file, with no HX_ variable set and its steps stubbed:
    build.go(*options) runs it, build.ran lists the steps."""
    spec = importlib.util.spec_from_file_location('hxtra_build', ROOT / 'build.py')
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    stock = tmp_path / 'stock.hxf'
    stock.write_bytes(b'not firmware')
    monkeypatch.setattr(b, 'STOCK_MD5', {hashlib.md5(b'not firmware').hexdigest(): 'HX_Stomp'})
    for k in [k for k in os.environ if k.startswith('HX_')]:
        monkeypatch.delenv(k)
    b.ran, b.real_run, b.replies = [], b.run, {}

    def run(*args):
        b.ran.append(args[1:])
        if args[1] in b.replies:
            return b.replies[args[1]]()
        if args[1] == 'tools/hxf.py':
            Path(args[4]).write_bytes(b'new')
        elif args[1] != 'tools/l6ia_verify.py':
            made = [a for a in args[2:] if os.path.dirname(str(a)) == str(tmp_path / 'work')]
            Path(made[-1] if args[1:3] != ('tools/patch_amp.py', 'patch') else args[4]).write_bytes(b'step')
        return 'ALL OK'
    monkeypatch.setattr(b, 'run', run)

    def go(*options):
        monkeypatch.setattr(sys, 'argv', ['build.py', str(stock), '--no-check', '--work', str(tmp_path / 'work'),
                                          '-o', str(tmp_path / 'out.hxf'), *options])
        b.main()
        return [a[0] for a in b.ran]
    b.go, b.out, b.work, b.stock = go, tmp_path / 'out.hxf', tmp_path / 'work', stock
    return b


# ---- options and switches

def test_a_build_runs_its_steps_and_packs(build):
    ran = build.go()
    assert ran[-4:] == ['tools/l6ia_verify.py', 'tools/partition_guard.py', 'tools/value_guard.py', 'tools/hxf.py'] and build.out.read_bytes() == b'new'


@pytest.mark.parametrize('options', [['--output', 'x.hxf'], ['--nocheck'], ['--no-chec'], ['another.hxf'], ['--splash-fit', 'wide'],
                                     ['--work']])
def test_an_unknown_option_stops_the_build(build, options, capsys):
    with pytest.raises(SystemExit) as stopped:
        build.go(*options)
    assert stopped.value.code and not build.ran and 'usage: build.py' in capsys.readouterr().err


def test_no_argument_prints_the_usage(build, monkeypatch):
    monkeypatch.setattr(sys, 'argv', ['build.py'])
    with pytest.raises(SystemExit, match='usage: python3 build.py'):
        build.main()


def test_an_unknown_switch_stops_the_build(build, monkeypatch):
    monkeypatch.setenv('HX_TUNER', '1')
    monkeypatch.setenv('HX_TUNNER', '1')
    with pytest.raises(SystemExit, match='reads HX_TUNNER$'):
        build.go()
    assert not build.ran and not build.work.exists()


def test_switches_in_one_word_stop_the_build(build, monkeypatch):
    monkeypatch.setenv('HX_TUNER', '1 HX_BPM=1')        # env $FLAGS in zsh, which does not split it
    with pytest.raises(SystemExit, match='several switches in one'):
        build.go()
    assert not build.ran


def test_every_variable_the_build_and_the_tools_read_is_known(build):
    import re
    import features
    known = set(build.OTHER_VARS) | {v for f in features.load() for v in features.inputs(f)}
    read = {v for path in [ROOT / 'build.py', *(ROOT / 'tools').rglob('*.py')]
            for v in re.findall(r"environ(?:\.get|\.pop)?[(\[]\s*['\"](HX_\w+)", path.read_text())}
    assert len(read) > 10 and read <= known


def test_zero_turns_a_switch_off(build, monkeypatch, capsys):
    monkeypatch.setenv('HX_CLICK', '0')
    monkeypatch.setenv('HX_REAL_NAMES', '0')
    monkeypatch.setenv('HX_FX_GATE', '1')
    monkeypatch.setenv('HX_NAM_SLOTS', '0')         # a number, not a switch
    ran = build.go()
    out = capsys.readouterr().out
    assert 'tools/patch_click.py' not in ran and 'tools/patch_gate.py' in ran and 'tools/sharc/nam_multi.py' not in ran
    assert 'HX_CLICK=0: off' in out and 'HX_REAL_NAMES=0: off' in out and 'switches: HX_FX_GATE=1\n' in out
    assert 'HX_CLICK' not in os.environ and 'HX_REAL_NAMES' not in os.environ          # so for the steps too


def test_real_names_stays_an_option_and_gr_is_ignored(build, monkeypatch, capsys):
    monkeypatch.setenv('HX_REAL_NAMES', '1')
    monkeypatch.setenv('HX_GR', '1')
    build.go()
    out = capsys.readouterr().out
    assert 'switches: HX_REAL_NAMES=1\n' in out and 'HX_GR: the GR meter is in every build, ignored' in out


# ---- a step that warns or fails

def test_a_steps_warnings_are_shown(build, capfd):
    text = build.real_run(sys.executable, '-c', 'import sys; print("done"); print("left out", file=sys.stderr)')
    out, err = capfd.readouterr()
    assert text == 'done\n' and out.endswith('done\n') and err == 'left out\n'
    with pytest.raises(SystemExit, match='step failed'):
        build.real_run(sys.executable, '-c', 'import sys; sys.exit("broken")')
    assert 'broken' in capfd.readouterr().err


def fail():
    raise SystemExit('build.py: step failed')


@pytest.mark.parametrize('tool, reply', [('tools/patch_menu.py', fail), ('tools/l6ia_verify.py', lambda: '[ 0] BAD\nMISMATCH\n'),
                                         ('tools/hxf.py', fail)])
def test_a_failed_build_leaves_no_hxf(build, tool, reply):
    build.out.write_bytes(b'an earlier build')
    build.replies[tool] = reply
    with pytest.raises(SystemExit, match='build.py: '):
        build.go()
    assert build.ran[-1][0] == tool and not build.out.exists()
    build.replies.clear()
    assert build.go() and build.out.read_bytes() == b'new'                              # and no lock


def test_the_stock_file_is_never_the_output(build):
    with pytest.raises(SystemExit, match='names the stock file'):
        build.go('-o', str(build.stock))
    assert build.stock.read_bytes() == b'not firmware'


# ---- one build in a work directory at a time

HOLD = """
import importlib.util, subprocess, sys
spec = importlib.util.spec_from_file_location('b', sys.argv[1])
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)
b.LOCK = b.lock(sys.argv[2])
if len(sys.argv) > 3:                       # a step that outlives its build
    p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], pass_fds=(b.LOCK.fileno(),))
    print(p.pid, flush=True)
print('held', flush=True)
sys.stdin.read()
"""


@pytest.fixture
def other(build):
    """Another process that holds the lock of the work directory, as a running build does."""
    build.work.mkdir()
    started = []

    def start(*args):
        p = subprocess.Popen([sys.executable, '-c', HOLD, str(ROOT / 'build.py'), str(build.work), *args], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True)
        started.append(p)
        lines = []
        while 'held' not in lines:
            line = p.stdout.readline()
            assert line, 'the other process ended'
            lines.append(line.strip())
        return p, lines[:-1]
    yield start
    for p in started:
        p.kill()
        p.communicate()


def test_a_second_build_in_the_same_directory_stops(build, other):
    build.out.write_bytes(b'an earlier build')
    (build.work / 'nam_lite.l6ia').write_bytes(b"the first build's")
    p, _ = other()
    with pytest.raises(SystemExit, match=rf'another build \(process {p.pid}\) is writing in .*work: .*--work'):
        build.go()
    assert not build.ran and build.out.read_bytes() == b'an earlier build'              # it touched nothing
    assert (build.work / 'nam_lite.l6ia').read_bytes() == b"the first build's"


def test_a_killed_build_leaves_no_lock(build, other):
    p, _ = other()
    p.kill()
    p.wait()
    assert (build.work / '.lock').read_text() == str(p.pid)                             # its file stays, the lock is gone
    assert build.go() and build.out.read_bytes() == b'new'


def test_a_step_that_outlives_its_build_keeps_the_lock(build, other):
    p, (step,) = other('step')
    p.kill()
    p.wait()
    try:
        with pytest.raises(SystemExit, match='another build'):
            build.go()
    finally:
        os.kill(int(step), signal.SIGKILL)
    for _ in range(100):
        try:
            assert build.go()
            break
        except SystemExit:
            time.sleep(0.05)
    assert build.out.read_bytes() == b'new'


def test_a_running_step_holds_the_lock(build):
    """run() hands each step the lock: from inside a step, a second build is refused."""
    build.work.mkdir()
    build.LOCK = build.lock(str(build.work))
    try:
        code = f'import os; os.fstat({build.LOCK.fileno()}); print("inherited")'
        assert build.real_run(sys.executable, '-c', code) == 'inherited\n'
    finally:
        build.LOCK.close()


def test_the_lock_is_held_while_the_steps_run(build):
    seen = []

    def menu():
        with pytest.raises(SystemExit, match=rf'another build \(process {os.getpid()}\)'):
            build.lock(str(build.work))
        seen.append(1)
        (build.work / 'nam_lite_title.l6ia').write_bytes(b'step')
        return ''
    build.replies['tools/patch_menu.py'] = menu
    assert build.go() and seen == [1] and build.LOCK is None
    build.lock(str(build.work)).close()


def test_another_directory_has_a_lock_of_its_own(build, other, tmp_path):
    other()
    mine = tmp_path / 'mine'
    mine.mkdir()
    build.lock(str(mine)).close()
