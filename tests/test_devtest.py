"""tools/hx_devtest.py: reading the screen's text as Vision gives it, where the UI is, the footswitch mode, dialling a setting, taps on
the clock, and a run's results and clean-up, against a fake mirror session and a fake OCR."""
import inspect
import json
import os
import re
import signal
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

import hx_devtest as dt
import hx_mirror as hm

# What Vision read on the unit (2026-11-13), as (text, x, y, w, h) in screen pixels
HOME = [('97', 0, 3, 20, 14), ('007', 114, 3, 90, 34), ('BAS:Studio Jazz®', 17, 43, 270, 30), ('TUBEDI SMILEY EQ', 15, 143, 190, 18),
        ('TАP/', 240, 131, 50, 18), ('TUNER', 234, 154, 60, 18)]
EDIT = [('007 BAS:Studio Jaz31/75', 6, 6, 300, 16), ('MXR 10-Band EQ', 42, 127, 200, 20), ('0.0dB', 24, 160, 50, 16),
        ('+0.1dB', 233, 160, 60, 16), ('31.25Hz', 8, 205, 70, 16)]
MENU = [('007', 114, 3, 90, 34), ('BAS:Studio Jazz®', 17, 43, 270, 30), ('Menu', 40, 130, 70, 22), ('Global', 22, 190, 60, 18),
        ('Settings', 118, 215, 80, 18)]
# A Command Center page whose top half still showed Home's preset number (seen once on the unit, 2026-12-22)
COMMAND_CENTER_UNDER_HOME = [('007', 114, 3, 90, 39), ('Preset', 110, 45, 60, 30), (', Footswitch 1', 10, 128, 150, 24),
                             ('Snpsht', 10, 159, 80, 16), ('Prs/Rel', 110, 159, 80, 16), ('SNAP 2', 225, 160, 70, 16),
                             ('Com-', 20, 190, 50, 18), ('Behavior', 100, 204, 90, 18), ('mand', 20, 210, 50, 18),
                             ('Press', 230, 206, 60, 18)]


def ocr_reply(lines):
    """lines as (text, x, y, w, h), and its words' (text, x, y, w, h) after them where a test needs them."""
    def box(x, y, w, h):
        return [x / hm.W, y / hm.H, w / hm.W, h / hm.H]
    return json.dumps({'lines': [{'text': t, 'conf': 1, 'box': box(*b[:4]),
                                  'words': [{'text': wt, 'box': box(*wb)} for wt, *wb in b[4:]]} for t, *b in lines]})


class FakeOcr:
    """ocr_mac: answers each picture with the next screen's lines (the last one again and again)."""

    def __init__(self, *screens):
        self.screens, self.asked = list(screens), []
        self.stdin, self.stdout = self, self

    def write(self, path):
        self.asked.append(path.strip())

    def flush(self):
        pass

    def readline(self):
        return ocr_reply(self.screens.pop(0) if len(self.screens) > 1 else self.screens[0]) + '\n'

    def close(self):
        pass


class FakeSession:
    """An hx_mirror.Session: a frame each wait, the controls' requests logged with their times."""

    def __init__(self, img=None, modified=(False,)):
        self.frames, self.last, self.events, self.leds = 0, img if img is not None else np.zeros((hm.H, hm.W, 3), np.uint8), [], []
        self.lock = threading.RLock()
        self.sent, self.selected, self.modified = [], [], list(modified)
        self.ctl = self

    def wait(self, seconds):
        self.frames += 1

    def send_events(self, blob):
        self.sent.append((time.monotonic(), self.lock._is_owned(), bytes(blob)))

    def current(self):
        m = self.modified.pop(0) if len(self.modified) > 1 else self.modified[0]
        return {'setlist': 0, 'preset': 7, 'raw': {'117': m}}

    def select(self, preset, setlist):
        self.selected.append((setlist, preset))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


def unit(*screens, **kw):
    return dt.Unit(FakeSession(**kw), FakeOcr(*screens))


def test_text_is_compared_as_vision_reads_it():
    assert dt.norm('TАP/') == 'tap/', 'a Cyrillic A'
    assert dt.norm('BAS:Studio Jazz®') == dt.norm('BAS:Studio Jazz#') == 'bas:studiojazz', 'the edited marker'
    assert dt.named('00: Metronome', 'Metronome') and dt.named('≥ Deluxe Comp', 'Deluxe Comp')
    assert not dt.named('Amp+Cab', 'Amp') and not dt.named('1x12 Mesa', 'Mesa')
    assert dt.named('ull1 Metronome', 'Metronome') and dt.named('ull • Gain', 'Gain'), "Volume/Pan's bars icon"
    assert dt.named('ııl| • Gain', 'Gain'), 'the bars icon read with dotless i'
    assert not dt.named('Preamp', 'Amp') and not dt.named('Pull Gain', 'Gain')


def test_lines_are_in_screen_pixels_and_found_by_text_pattern_and_region():
    u = unit(EDIT)
    ln = u.find('mxr 10-band')
    assert ln.text == 'MXR 10-Band EQ' and ln.box == pytest.approx((42, 127, 200, 20))
    assert u.find(dt.re.compile(r'\d+/75')).x == pytest.approx(6), 'n/75 merged into the title line'
    assert u.find('+0.1dB', (0, 150, 107, 36)) is None and u.find('+0.1dB', (214, 150, 106, 36))


def test_home_is_the_large_preset_number_without_the_menu():
    assert unit(HOME).at_home()
    for top in ([('120', 0, 5, 20, 21), ('• 01C', 95, 3, 90, 36)], [('120 • O1C', 0, 3, 190, 36)]):
        assert unit(top + [('Nachtschicht', 47, 44, 220, 36)]).at_home(), f'Bank/Preset numbering: {top}'
    assert not unit([('LO .', 0, 6, 30, 29)]).at_home()
    assert not unit(EDIT).at_home() and not unit(MENU).at_home()


def test_a_command_center_page_is_not_home_even_under_homes_preset_number():
    assert not unit(COMMAND_CENTER_UNDER_HOME).at_home()
    u = unit(COMMAND_CENTER_UNDER_HOME, HOME)
    u.home()
    keys = lambda typ: b''.join(dt.hx_input.keys('view', typ))
    click = [keys(dt.hx_input.PRESS), keys(dt.hx_input.RELEASE) + keys(dt.hx_input.RELEASED)]
    assert [blob for _, _, blob in u.s.sent] == click, 'one View click leaves the Command Center'


def test_see_waits_and_fails_with_what_was_on_the_screen():
    u = unit(EDIT, EDIT, HOME)
    assert u.see('tuner').text == 'TUNER'
    with pytest.raises(dt.Fail, match='MXR 10-Band EQ'):
        unit(EDIT).see('tuner', timeout=0)


def test_a_value_is_the_line_above_its_knob_or_read_enlarged():
    u = unit(EDIT)
    assert u.value(1) == '0.0dB' and u.value(3) == '+0.1dB'
    u = unit(EDIT, [('1', 10, 20, 8, 30)])
    assert u.value(2) == '1', 'a lone character: read again enlarged'
    assert u.ocr.asked[-1].endswith('zoom.png')


class Dial(dt.Unit):
    """A setting of values whose knob steps a value a click."""

    def __init__(self, values, at):
        super().__init__(FakeSession(), FakeOcr(HOME))
        self.values, self.at, self.turns = values, at, []

    def value(self, knob):
        return self.values[self.at]

    def turn(self, name, clicks, settle=0):
        self.turns.append(clicks)
        self.at = max(0, min(len(self.values) - 1, self.at + clicks))


def test_dial_turns_toward_the_value_and_returns_the_one_before():
    d = Dial(('Off', 'Steady', 'Breathe', 'Cylon'), 3)
    assert d.dial(2, 'Steady', d.values) == 'Cylon' and d.turns == [-1, -1]
    assert d.dial(2, 'Cylon', d.values) == 'Steady' and d.turns[2:] == [1, 1]
    with pytest.raises(dt.Fail, match='not one of'):
        d.dial(2, 'Off', ('Red', 'Green'))


def test_taps_go_on_the_clock_with_no_frame_between():
    u = unit(HOME)
    dt.taps(u, 'fs3', 600)
    presses = [(t, owned) for t, owned, blob in u.s.sent if blob[4] == 1]
    assert len(presses) == 4 and all(owned for _, owned in presses), 'the session lock held: no frame fetched'
    gaps = np.diff([t for t, _ in presses])
    assert gaps == pytest.approx([0.1] * 3, abs=0.02)
    assert u.s.sent[1][2] == bytes([1, 14, 0, 0, 2, 0, 0, 0, 1, 14, 0, 0, 3, 0, 0, 0])


def test_the_knob_below_a_point_on_the_screen():
    assert [dt.knob_under(x) for x in (0, 106, 107, 213, 214, 319)] == ['knob1', 'knob1', 'knob2', 'knob2', 'knob3', 'knob3']


def test_every_case_has_a_name_and_a_description():
    names = [n for n, _, _ in dt.CASES]
    assert len(names) == len(set(names)) and all(what for _, what, _ in dt.CASES)
    assert {'harness', 'bpm', 'tap_color', 'breathing_line', 'dsp_meter', 'real_names', 'tuner', 'long_press', 'more_snapshots',
            'more_snapshots_tap', 'metronome', 'metronome_bypass', 'nam', 'gr', 'global_eq', 'preset_color',
            'cc_snap_lit', 'hold_blink'} <= set(names)


def test_teal_is_the_volume_blocks_ring_lit_or_dim_and_not_white_or_grey():
    assert dt.teal(0xb5ce3c) and dt.teal(0x5d6621), 'the Metronome colours as 0xBBGGRR, lit and dim'
    assert not dt.teal(0xffffff) and not dt.teal(0x808080) and not dt.teal(0x0300ff) and not dt.teal(0)


def test_a_ring_is_waited_for_until_it_is_wanted():
    u = unit(HOME)
    seen = iter([[(0xffffff, 1)] * 3, [(0xffffff, 1)] * 3, [(0xb5ce3c, 1)] * 3])
    u.leds = lambda: next(seen)
    assert dt.ring(u, 1, want=lambda c, mode: dt.teal(c)) == (0xb5ce3c, 1)
    u.leds = lambda: [(0xffffff, 1)] * 3
    assert dt.ring(u, 0, timeout=0, want=lambda c, mode: dt.teal(c)) == (0xffffff, 1), 'the last one when time is up'


# Global Settings > Footswitches: FS1..FS3 Hold on one page (FS1 Hold's value reads FS6), FS6..FS8 Function on a later one
HOLD_PAGE = [('Footswitches', 100, 120, 120, 20), ('FS6', 30, 160, 40, 16), ('FS7', 136, 160, 40, 16), ('FS8', 242, 160, 40, 16),
             ('Function', 15, 200, 80, 16), ('FS1 Hold', 15, 218, 80, 16), ('FS2 Hold', 121, 218, 80, 16)]
FUNCTION_PAGE = [('Footswitches', 100, 120, 120, 20), ('Stomp 6', 20, 160, 70, 16), ('Function', 121, 200, 80, 16),
                 ('FS6', 30, 218, 40, 16), ('FS7', 136, 218, 40, 16), ('FS8', 242, 218, 40, 16)]


def test_a_knob_is_found_by_its_label_not_by_a_value_that_reads_the_same():
    u = unit(HOLD_PAGE, HOLD_PAGE, FUNCTION_PAGE)
    assert dt.label_knob(u, 'FS2 Hold') == 2
    assert dt.label_knob(u, 'FS6') == 1, 'FS1 Hold\'s value FS6 is not the label'
    page_right = hm.STOMP['page_right']['press'][1]
    assert [blob[1] for _, _, blob in u.s.sent] == [page_right, page_right], 'one page right: PAGE▶ pressed, then released'
    with pytest.raises(dt.Fail, match='no knob labelled'):
        dt.label_knob(unit(HOLD_PAGE), 'FS9')


def test_a_foot_hold_touches_with_the_press_and_holds_both():
    u = unit(HOME)
    looked = []
    dt.foot_hold(u, 'fs1', look=lambda: looked.append(len(u.s.sent)))
    events = [[(b[i], b[i + 1], b[i + 4]) for i in range(0, len(b), 8)] for _, _, b in u.s.sent]
    assert events == [[(1, 9, 1), (1, 12, 1)], [(1, 9, 5), (1, 12, 5)], [(1, 12, 2), (1, 9, 2)]], 'touch code 9, press code 12'
    assert looked == [2], 'looked at the screen right after the holds'


def test_a_foot_tap_touches_with_the_press_and_lets_go_with_the_release():
    u = unit(HOME)
    dt.foot_tap(u, 'fs2')
    events = [[(b[i], b[i + 1], b[i + 4]) for i in range(0, len(b), 8)] for _, _, b in u.s.sent]
    assert events == [[(1, 10, 1), (1, 13, 1)], [(1, 13, 2), (1, 13, 3), (1, 10, 2)]], 'touch code 10, press code 13'


def test_a_foot_tap_uses_xl_event_codes():
    session = FakeSession()
    session.link = SimpleNamespace(dev=SimpleNamespace(idProduct=0x4253))
    unit = dt.Unit(session, FakeOcr(HOME))
    dt.foot_tap(unit, 'fs2')
    events = [[(blob[index], blob[index + 1], blob[index + 4]) for index in range(0, len(blob), 8)]
              for _, _, blob in session.sent]
    assert events == [[(1, 10, 1), (1, 18, 1)], [(1, 18, 2), (1, 18, 3), (1, 10, 2)]], 'XL touch code 10, press code 18'


def test_a_foot_hold_uses_xl_event_codes():
    session = FakeSession()
    session.link = SimpleNamespace(dev=SimpleNamespace(idProduct=0x4253))
    unit = dt.Unit(session, FakeOcr(HOME))
    dt.foot_hold(unit, 'fs4')
    events = [[(blob[index], blob[index + 1], blob[index + 4]) for index in range(0, len(blob), 8)]
              for _, _, blob in session.sent]
    assert events == [[(1, 12, 1), (1, 20, 1)], [(1, 12, 5), (1, 20, 5)], [(1, 20, 2), (1, 12, 2)]]


def test_a_run_reports_each_case_saves_a_failures_screen_and_reloads_the_preset_it_found(tmp_path, monkeypatch):
    s = FakeSession(modified=(False, True))
    monkeypatch.setattr(dt, 'OUT', str(tmp_path))
    monkeypatch.setattr(hm, 'Session', lambda **kw: s)

    real = dt.Unit
    monkeypatch.setattr(dt, 'Unit', lambda session: real(session, FakeOcr(HOME)))

    def bad(u):
        raise dt.Fail('the dot is missing')

    def skip(u):
        raise dt.Skip('no TAP')
    monkeypatch.setattr(dt, 'CASES', [('good', '', lambda u: None), ('bad', '', bad), ('skip', '', skip)])
    results = dt.run()
    assert [(r['case'], r['status'], r['why']) for r in results] == [('good', 'PASS', ''), ('bad', 'FAIL', 'the dot is missing'),
                                                                     ('skip', 'SKIP', 'no TAP')]
    assert (tmp_path / 'bad.png').exists() and not (tmp_path / 'good.png').exists()
    assert json.load(open(tmp_path / 'report.json')) == results
    assert s.selected == [(0, 7)], 'the preset was saved when the run began and edited by its end: loaded again'


def test_a_failures_screen_is_the_one_it_failed_on_not_the_one_after_its_clean_up(tmp_path, monkeypatch):
    s = FakeSession()
    monkeypatch.setattr(dt, 'OUT', str(tmp_path))
    monkeypatch.setattr(hm, 'Session', lambda **kw: s)
    real = dt.Unit
    monkeypatch.setattr(dt, 'Unit', lambda session: real(session, FakeOcr(HOME)))
    failed_on = np.full((hm.H, hm.W, 3), 200, np.uint8)

    def bad(u):
        s.last = failed_on
        try:
            raise dt.Fail('the camera icon did not change')
        finally:
            s.last = np.zeros((hm.H, hm.W, 3), np.uint8)
    monkeypatch.setattr(dt, 'CASES', [('bad', '', bad)])
    dt.run()
    assert (tmp_path / 'bad.png').read_bytes() == hm.png(failed_on, dt.SCALE)


def test_cases_that_add_blocks_skip_on_a_preset_with_unsaved_changes():
    u = unit(HOME, modified=(True,))
    u.start = u.saved()
    with pytest.raises(dt.Skip, match='unsaved changes'):
        u.preset()
    u = unit(HOME)
    u.start = u.saved()
    assert u.preset() == (0, 7)


def test_cc_snap_lit_skips_before_it_renames_or_selects_on_a_preset_with_unsaved_changes():
    u = unit(HOME, modified=(True,))
    u.start = u.saved()
    u.s.ctl.snap_select = u.s.ctl.snap_rename = lambda *a: pytest.fail('the case changed the preset before it could reload it')
    with pytest.raises(dt.Skip, match='unsaved changes'):
        dict((n, fn) for n, _, fn in dt.CASES)['cc_snap_lit'](u)


def test_list_and_unknown_cases(capsys):
    assert dt.main(['--list']) == 0
    assert 'more_snapshots' in capsys.readouterr().out
    with pytest.raises(SystemExit, match='no case nope'):
        dt.main(['--only', 'nope'])


class Modes(dt.Unit):
    """Home in footswitch mode Stomp, Scroll, Preset or Snapshot (0..3), PAGE◀ and PAGE▶ stepping it; a TAP label in the modes taps."""

    def __init__(self, mode, taps=(0, 1), session=None):
        super().__init__(session or FakeSession(), FakeOcr(HOME))
        self.mode, self.taps = mode, taps

    def press(self, name, settle=0):
        self.mode = (self.mode + {'page_right': 1, 'page_left': -1}.get(name, 0)) % 4

    def read(self, img=None):
        return dt.lines_of(json.loads(ocr_reply(HOME if self.mode in self.taps else HOME[:3])))


@pytest.mark.parametrize('taps', [(0, 1), (0,)], ids=['scroll-taps', 'scroll-no-tap'])
@pytest.mark.parametrize('start', range(4))
def test_stomp_mode_is_found_from_any_mode_and_the_mode_found_put_back(start, taps, monkeypatch):
    monkeypatch.setattr(dt, 'MODE_WAIT', 0)
    u = Modes(start, taps)
    steps = u.stomp_mode()
    assert u.mode == 0 and steps == -start % 4
    u.mode = 3                                  # a case left it in Snapshot mode
    u.restore_mode(steps)
    assert u.mode == start


def test_with_no_tap_label_in_any_mode_stomp_mode_fails_where_it_began(monkeypatch):
    monkeypatch.setattr(dt, 'MODE_WAIT', 0)
    u = Modes(2, taps=())
    with pytest.raises(dt.Fail, match='no TAP/TUNER'):
        u.stomp_mode()
    assert u.mode == 2


class Presets(FakeSession):
    """A unit whose loaded preset changes: select() loads one as saved, unless it is deaf."""

    def __init__(self, at=(1, 119), edited=False, deaf=False):
        super().__init__()
        self.at, self.edited, self.deaf = at, edited, deaf

    def current(self):
        return {'setlist': self.at[0], 'preset': self.at[1], 'raw': {'117': self.edited}}

    def select(self, preset, setlist):
        super().select(preset, setlist)
        if not self.deaf:
            self.at, self.edited = (setlist, preset), False


def a_run(monkeypatch, tmp_path, s, cases, mode=0, taps=(0, 1), **kw):
    """run() of cases {name: function} on session s, Home in footswitch mode mode with a TAP label in the modes taps."""
    monkeypatch.setattr(dt, 'OUT', str(tmp_path))
    monkeypatch.setattr(dt, 'MODE_WAIT', 0)
    monkeypatch.setattr(hm, 'Session', lambda **kw: s)
    monkeypatch.setattr(dt, 'Unit', lambda session: Modes(mode, taps, session))
    monkeypatch.setattr(dt, 'CASES', [(name, '', fn) for name, fn in cases.items()])
    return dt.run(**kw)


def strays(then=None):
    """A case whose footswitch press loads the preset after, as in Preset footswitch mode; then raised after it."""
    def fn(u):
        u.s.at, u.s.edited = (u.s.at[0], u.s.at[1] + 1), False
        if then:
            raise then
    return fn


@pytest.mark.parametrize('then', [None, dt.Fail('the rings changed'), dt.Skip('no ring'), ValueError('not a Fail')],
                         ids=['passes', 'fails', 'skips', 'raises'])
def test_a_run_that_strayed_to_another_preset_loads_the_one_it_began_on(then, monkeypatch, tmp_path, capfd):
    s = Presets()
    results = a_run(monkeypatch, tmp_path, s, {'strays': strays(then)})
    assert s.at == (1, 119) and s.selected == [(1, 119)], 'the setlist too; the other preset has no unsaved changes'
    assert [r['case'] for r in results] == ['strays']
    assert 'ended on setlist 1 preset 120' in capfd.readouterr().out


def test_a_run_broken_off_loads_the_preset_it_began_on_too(monkeypatch, tmp_path):
    s = Presets()
    with pytest.raises(KeyboardInterrupt):
        a_run(monkeypatch, tmp_path, s, {'strays': strays(KeyboardInterrupt())})
    assert s.at == (1, 119)


def test_a_run_that_stays_on_its_preset_loads_nothing(monkeypatch, tmp_path, capfd):
    for edited in (False, True):
        s = Presets(edited=edited)
        a_run(monkeypatch, tmp_path, s, {'good': lambda u: None})
        assert s.selected == [] and s.edited == edited, 'unsaved changes the run found stay'
    assert 'WARN' not in capfd.readouterr().out


def test_unsaved_changes_a_stray_run_lost_are_reported(monkeypatch, tmp_path, capfd):
    s = Presets(edited=True)
    a_run(monkeypatch, tmp_path, s, {'strays': strays()})
    assert s.at == (1, 119), 'back on the preset, though not as it was'
    assert 'unsaved changes it had when the run began are lost' in capfd.readouterr().out

    def there_and_back(u):
        u.s.select(120, 1)
        u.s.select(119, 1)
    a_run(monkeypatch, tmp_path, Presets(edited=True), {'reloads': there_and_back})
    assert 'unsaved changes it had when the run began are lost' in capfd.readouterr().out


def test_a_preset_that_can_not_be_loaded_again_fails_the_run(monkeypatch, tmp_path):
    results = a_run(monkeypatch, tmp_path, Presets(deaf=True), {'strays': strays()})
    assert [(r['case'], r['status']) for r in results] == [('strays', 'PASS'), ('preset', 'FAIL')]
    assert 'left setlist 1 preset 120 loaded' in results[-1]['why']
    assert json.load(open(tmp_path / 'report.json')) == results


def test_without_a_stomp_mode_the_footswitch_cases_are_skipped_and_the_run_is_not_green(monkeypatch, tmp_path, capfd):
    ran = []
    cases = {n: lambda u, n=n: ran.append(n) for n in ('harness', 'global_eq', 'long_press', 'more_snapshots')}
    s = Presets()
    results = a_run(monkeypatch, tmp_path, s, cases, mode=2, taps=())
    assert ran == ['harness', 'long_press']
    assert [r['status'] for r in results] == ['PASS', 'SKIP', 'PASS', 'SKIP']
    assert 'needs Stomp footswitch mode' in results[1]['why'] and 'no TAP/TUNER' in results[1]['why']
    assert s.sent == [], 'no control but PAGE and VIEW, which Modes takes'
    capfd.readouterr()
    assert dt.main([]) == 3
    assert '2 of 4 passed; skipped, not tested: global_eq, more_snapshots' in capfd.readouterr().out


def test_exit_status_tells_passed_failed_and_skipped_apart(monkeypatch, tmp_path):
    def fail(u):
        raise dt.Fail('x')

    def skip(u):
        raise dt.Skip('y')
    for cases, status in (({'a': lambda u: None}, 0), ({'a': fail, 'b': skip}, 1), ({'a': lambda u: None, 'b': skip}, 3)):
        a_run(monkeypatch, tmp_path, Presets(), cases)
        assert dt.main([]) == status


def test_a_stomp_mode_lost_after_a_failure_is_looked_for_again_before_a_footswitch_case(monkeypatch, tmp_path):
    ran = []

    def lost(u):
        u.taps = ()
        raise dt.Fail('on a screen without the labels')

    def found(u):
        u.taps = (0, 1)
    cases = {'harness': lost, 'bpm': lambda u: ran.append('bpm'), 'long_press': found,
             'tuner': lambda u: ran.append(('tuner', u.mode))}
    results = a_run(monkeypatch, tmp_path, Presets(), cases)
    assert [r['status'] for r in results] == ['FAIL', 'SKIP', 'PASS', 'PASS'] and ran == [('tuner', 0)]


def test_every_case_that_uses_footswitches_is_marked():
    uses = re.compile(r"foot_tap|foot_hold|taps\(|tap_footswitch|snapshot_flips|press\((f'fs|'fs|fs\b)|hold\('fs")
    found = {name for name, _, fn in dt.CASES if uses.search(inspect.getsource(inspect.unwrap(fn)))}
    assert found == dt.NEEDS_STOMP and len(found) == 9


def test_the_upper_knob_is_not_turned_on_home(monkeypatch):
    clock = iter(np.arange(0, 100, 0.1))
    monkeypatch.setattr(dt.time, 'monotonic', lambda: next(clock))
    u = unit(HOME)
    with pytest.raises(dt.Fail, match='still on the Home screen'):
        u.turn('knob4', 1)
    assert u.s.sent == []
    u.turn('knob5', 1)
    assert len(u.s.sent) == 1, 'the other knobs select no presets'
    u = unit(HOME, EDIT)
    u.turn('knob4', 1)
    assert len(u.s.sent) == 1, 'the Edit view drawn late is waited for'


@pytest.mark.parametrize('name', ['real_names', 'metronome'])
def test_a_case_whose_view_press_got_lost_turns_no_preset(name, monkeypatch):
    clock = iter(range(10000))
    monkeypatch.setattr(dt.time, 'monotonic', lambda: next(clock))
    s = Presets()
    u = dt.Unit(s, FakeOcr(HOME))
    u.start = s.at
    turned = []
    monkeypatch.setattr(u.input, 'turn', lambda *a: turned.append(a))
    with pytest.raises(dt.Fail, match='still on the Home screen'):
        dict((n, fn) for n, _, fn in dt.CASES)[name](u)
    assert turned == []


def test_the_tap_label_is_not_a_block_or_preset_named_tape():
    assert [bool(dt.TAP.search(dt.norm(t))) for t in ('TАP/', 'TUNER', 'TAP/TUNER', 'Tape Echo', 'Tape')] == [True, True, True,
                                                                                                          False, False]


def test_a_run_puts_home_in_stomp_mode_for_each_case_and_back_after(tmp_path, monkeypatch):
    s = FakeSession()
    monkeypatch.setattr(dt, 'OUT', str(tmp_path))
    monkeypatch.setattr(dt, 'MODE_WAIT', 0)
    monkeypatch.setattr(hm, 'Session', lambda **kw: s)
    units, modes = [], []
    monkeypatch.setattr(dt, 'Unit', lambda session: units.append(Modes(3, session=session)) or units[-1])

    def lost(u):
        modes.append(u.mode)
        u.press('page_left')
        raise dt.Fail('the camera did not change')
    monkeypatch.setattr(dt, 'CASES', [('a', '', lambda u: modes.append(u.mode)), ('lost', '', lost),
                                      ('b', '', lambda u: modes.append(u.mode))])
    assert [r['status'] for r in dt.run()] == ['PASS', 'FAIL', 'PASS']
    assert modes == [0, 0, 0], 'Stomp mode for each case, again after one failed in another mode'
    assert units[0].mode == 3, 'Snapshot mode, as the run found it'


# Global Settings > Displays, page 1: LED Ring Brightness, then Tap LED Color in the stock Tap Tempo LED's slot (REPLACES = 26)
DISPLAYS = [('Displays', 120, 118, 80, 20), ('5', 45, 160, 10, 16), ('Rainbow', 140, 160, 70, 16), ('LED Ring', 20, 200, 70, 16),
            ('Brightness', 15, 218, 80, 16), ('Tap LED', 130, 200, 60, 16), ('Color', 135, 218, 50, 16)]


def test_tap_led_color_is_found_by_its_label_on_knob_2():
    assert dt.label_knob(unit(DISPLAYS), dt.TAP_LED) == 2
    merged = DISPLAYS[:5] + [('Tap LED Color', 120, 205, 90, 16)]
    assert dt.label_knob(unit(merged), dt.TAP_LED) == 2, 'its two lines read as one'
    assert dt.tap_colours()[-3:] == ('Rainbow', 'Random', 'Off')


class Displays(Dial):
    """Global Settings > Displays with Tap LED Color, its value stepped a click at a time; the TAP ring (FS3) follows it."""

    def __init__(self, value, page=DISPLAYS):
        super().__init__(dt.tap_colours(), dt.tap_colours().index(value))
        self.ocr, self.knobs, self.went = FakeOcr(page), [], []

    def turn(self, name, clicks, settle=0):
        self.knobs.append(name)
        super().turn(name, clicks)

    def global_settings(self, section):
        self.went.append(section)

    def home(self):
        self.went.append('home')

    def leds(self):
        return [(0, 0), (0, 0), (0x00ff06 if self.values[self.at] == 'Green' else 0x0300ff, 2)]


def test_tap_color_dials_the_knob_labelled_tap_led_and_puts_the_value_back(monkeypatch):
    monkeypatch.setattr(dt, 'tap_footswitch', lambda u: 'fs3')
    u = Displays('Off')
    dt.t_tap_color(u)
    assert set(u.knobs) == {'knob2'} and u.values[u.at] == 'Off'


def test_a_changing_tap_ring_is_held_on_red_for_the_case_and_put_back_after_a_failure():
    u = Displays('Rainbow')
    seen = []
    with pytest.raises(dt.Fail):
        with dt.steady_tap(u):
            seen.append(u.values[u.at])
            raise dt.Fail('leaving Global EQ changed the rings')
    assert seen == ['Red'] and u.values[u.at] == 'Rainbow' and set(u.knobs) == {'knob2'}
    assert u.went == ['Displays', 'home', 'Displays', 'home']


def test_a_fixed_tap_colour_or_none_is_left_alone():
    u = Displays('Green')
    with dt.steady_tap(u):
        pass
    assert u.knobs == [] and u.values[u.at] == 'Green' and u.went == ['Displays', 'home']
    u = Displays('Random', page=DISPLAYS[:5])
    with dt.steady_tap(u):
        pass
    assert u.knobs == [] and u.went == ['Displays', 'home'], 'a build without Tap LED Color'


def test_the_dsp_total_is_read_through_the_small_fonts_misreads():
    assert dt.meter_total("Ч5/'75") == 45 and dt.meter_total('007 BAS:Studio Jaz31/75') == 31
    assert dt.meter_total('Amp 2 31/75') == 31, 'a title ending in a digit'
    assert dt.meter_total('99/75') is None and dt.meter_total('MXR 10-Band EQ') is None
    assert dt.meter_total("0,'75") == 0 and dt.meter_total('12|75') == 12, 'the slash read as a comma or a bar'


EDIT_MISREAD = [('007 BAS:Studio Jaz', 6, 6, 250, 16), ("Ч5/'75", 270, 6, 46, 12)] + EDIT[1:]
EDIT_NO_TOTAL = [('007 BAS:Studio Jaz', 6, 6, 250, 16)] + EDIT[1:]


def test_dsp_meter_takes_a_misread_total_and_reads_the_corner_enlarged_when_the_screen_misses_it():
    u = unit(HOME, EDIT_MISREAD, HOME)
    dt.t_dsp_meter(u)
    assert not any(a.endswith('zoom.png') for a in u.ocr.asked)
    u = unit(HOME, EDIT_NO_TOTAL, [("Ч5/'75", 12, 12, 40, 14)], HOME)
    dt.t_dsp_meter(u)
    assert u.ocr.asked[2].endswith('zoom.png')
    with pytest.raises(dt.Fail, match='no n/75'):
        dt.t_dsp_meter(unit(HOME, *[EDIT_NO_TOTAL] * 6, HOME))


# What Vision read on the unit (2026-11-30), neighbouring knobs' values or labels joined into one line, with its words' boxes
DISPLAYS_JOINED = [('Global Settings', 5, 2, 188, 32), ('Displays', 41, 127, 106, 28),
                   ('Dim/Brt Rainbow', 12, 159, 192, 19, ('Dim/Brt', 12, 159, 95, 19), ('Rainbow', 109, 159, 95, 19)),
                   ('LED', 34, 196, 38, 18), ('Tap LED', 119, 195, 83, 22, ('Tap', 119, 195, 40, 22), ('LED', 162, 195, 40, 22)),
                   ('Rings', 24, 217, 58, 21), ('Color', 132, 217, 55, 18)]
FOOTSWITCHES_JOINED = [('Global Settings', 5, 2, 188, 32), ('Footswitches', 36, 127, 175, 24),
                       ('Stomp 9 Stomp 10', 11, 160, 196, 20, ('Stomp', 11, 160, 68, 20), ('9', 81, 160, 10, 20),
                        ('Stomp', 106, 160, 75, 20), ('10', 183, 160, 23, 20)),
                       ('Hold', 245, 159, 44, 19), ('FS9', 34, 196, 39, 18), ('FS10', 136, 196, 48, 18),
                       ('Snapshot', 217, 195, 102, 22),
                       ('Function Function BankSel', 8, 216, 302, 18, ('Function', 8, 216, 99, 18),
                        ('Function', 109, 216, 110, 18), ('BankSel', 222, 216, 88, 18))]


def test_joined_values_are_read_by_each_words_own_column():
    u = unit(FOOTSWITCHES_JOINED)
    assert [u.value(k) for k in (1, 2, 3)] == ['Stomp 9', 'Stomp 10', 'Hold']
    u = unit(DISPLAYS_JOINED)
    assert [u.value(k) for k in (1, 2)] == ['Dim/Brt', 'Rainbow']
    assert not any(a.endswith('zoom.png') for a in u.ocr.asked)


def test_a_label_in_a_joined_line_is_under_its_own_knob():
    assert dt.label_knob(unit(FOOTSWITCHES_JOINED), 'BankSel') == 3, 'not knob 2, under the joined line\'s centre'
    assert dt.label_knob(unit(FOOTSWITCHES_JOINED), 'FS10') == 2
    assert dt.label_knob(unit(DISPLAYS_JOINED), dt.TAP_LED) == 2


def test_a_rainbow_tap_ring_read_from_a_joined_line_is_held_on_red():
    u = unit(DISPLAYS_JOINED)
    dialled = []
    u.global_settings = lambda section: None
    u.home = lambda: None
    u.dial = lambda knob, want, values: dialled.append((knob, want)) or 'Rainbow'
    with dt.steady_tap(u):
        pass
    assert dialled == [(2, 'Red'), (2, 'Rainbow')], 'global_eq compares the rings with the TAP ring steady'


class Counts(Dial):
    """A setting whose value steps every 4 knob counts, as Tap LED Color's does."""

    def __init__(self, values, at):
        super().__init__(values, at * 4)

    def value(self, knob):
        return self.values[self.at // 4]

    def turn(self, name, clicks, settle=0):
        self.turns.append(clicks)
        self.at = max(0, min(4 * len(self.values) - 1, self.at + clicks))


def test_dial_goes_the_whole_way_at_4_counts_a_value():
    d = Counts(dt.tap_colours(), 0)
    assert d.dial(2, 'Rainbow', d.values) == 'Red' and len(d.turns) == 40


def test_a_tap_ring_held_on_red_is_put_back_when_the_dial_fails():
    u = Displays('Rainbow')
    dial = u.dial

    def fails(knob, want, values):
        if want == 'Red':
            u.at = 0
            raise dt.Fail('knob 2 did not reach Red')
        return dial(knob, want, values)
    u.dial = fails
    with pytest.raises(dt.Fail, match='did not reach'):
        with dt.steady_tap(u):
            pass
    assert u.values[u.at] == 'Rainbow'


def test_the_dsp_total_is_also_read_dark_on_light(monkeypatch):
    drawn = []
    png = hm.png
    monkeypatch.setattr(hm, 'png', lambda img, scale=1: drawn.append((img, scale)) or png(img, scale))
    u = unit(HOME, EDIT_NO_TOTAL, [('22/75', 12, 12, 40, 14)], HOME)
    dt.t_dsp_meter(u)
    img, scale = drawn[2]
    assert u.ocr.asked[2].endswith('zoom.png') and scale == 2 and img.min() == 255, 'the black screen drawn white'


def test_global_eq_compares_every_ring_but_the_tap_rings_tempo_blink():
    u = unit(HOME)
    u.leds = lambda: [(0xcf006b, 0), (0xcf006b, 0), (0x0300ff, 1)]
    assert dt.other_rings(u, 2) == [(0xcf006b, 0), (0xcf006b, 0)]
    assert dt.other_rings(u, None) == u.leds()


# The model browser in Volume/Pan, in its Mono and in Category on the HX Stomp (2026-11-30): what Vision read, and each list
# line's name (no icons) as lit pixels with its top left, in tests/data/devtest_browser.npz
VOLUME_PAN = [('Volume/Pan', 33, 7, 179, 23), ('11/15', 277, 8, 42, 11), ('• Мono', 0, 46, 132, 30),
              ('Stereo', 49, 90, 97, 22), ('• Metronome', 37, 129, 169, 23)]
MONO = [('Volume/Pan', 42, 7, 170, 23), ('.Ill • Volume Pedal', 7, 48, 222, 23), ('ııl| • Gain', 6, 88, 111, 26),
        ('1115', 277, 8, 42, 12)]


def browser(name):
    """A frame of the model browser's names: 'mono' (Mono selected, in Volume/Pan), 'gain' (Gain selected, in Mono) or 'ir'
    (IR selected, in Category)."""
    img = np.zeros((hm.H, hm.W, 3), np.uint8)
    with np.load(os.path.join(os.path.dirname(__file__), 'data', 'devtest_browser.npz')) as f:
        for i, (x, y) in enumerate(f[name + '_at']):
            lit = f[f'{name}{i}']
            img[y:y + lit.shape[0], x:x + lit.shape[1]] = lit[:, :, None] * 255
    return img


def test_the_browsers_cursor_is_its_bold_line_not_the_line_with_the_most_ink():
    assert dt.named(unit(VOLUME_PAN, img=browser('mono')).cursor().text, 'Mono'), 'a short bold Mono, a long Metronome'
    assert dt.named(unit(MONO, img=browser('gain')).cursor().text, 'Gain')


# Category with IR selected on an all-features build (2026-11-30): Vision left the bold IR out of the whole screen's read
CATEGORY = [('Category', 43, 8, 121, 25), ('Amp+Cab', 58, 44, 125, 32), ('Amp', 56, 86, 62, 31), ('Preamp', 57, 126, 102, 28),
            ('Cab', 58, 166, 50, 25), ('11/15', 277, 8, 42, 11)]


def test_the_browsers_rows_are_found_by_their_pixels():
    img = browser('ir')
    rows = dt.name_rows(img)
    assert [r.y for r in rows] == [47, 88, 128, 167, 208]
    assert [dt.stroke(img, r) for r in rows] == [2, 2, 2, 2, 4]


def test_a_bold_row_vision_leaves_out_is_read_alone():
    u = unit(CATEGORY, [('IR', 60, 14, 40, 30)], img=browser('ir'))
    ln = u.cursor()
    assert ln.text == 'IR' and ln.y == 208
    assert u.ocr.asked == [u.shot, os.path.join(dt.OUT, 'zoom.png')]


def test_an_icon_vision_reads_as_a_line_of_its_own_is_not_the_cursor():
    icon = ('￾ı||', 4, 50, 26, 20)                      # as Volume/Pan's bars icon read on the unit (2026-12-01)
    u = unit([VOLUME_PAN[0], icon, ('Mono', 47, 46, 86, 30)] + VOLUME_PAN[3:], img=browser('mono'))
    assert u.cursor().text == 'Mono'
    u = unit([VOLUME_PAN[0], icon] + VOLUME_PAN[3:], [('Mono', 60, 14, 86, 30)], img=browser('mono'))
    assert u.cursor().text == 'Mono' and u.ocr.asked[-1] == os.path.join(dt.OUT, 'zoom.png')


def test_the_cursor_is_read_again_while_the_frame_has_no_one_bold_row():
    plain = browser('ir')
    plain[200:] = 0
    u = unit(VOLUME_PAN, img=browser('mono'))
    frames = iter([plain, browser('mono')])
    u.frame = lambda: next(frames)
    assert dt.named(u.cursor().text, 'Mono')
    with pytest.raises(dt.Fail, match='no one bold line'):
        unit(CATEGORY, img=plain).cursor()
    with pytest.raises(dt.Fail, match='no list'):
        unit(CATEGORY).cursor()


def test_with_neither_read_holding_the_bold_row_the_cursor_fails():
    with pytest.raises(dt.Fail, match='no one bold line'):
        unit(CATEGORY, [], img=browser('ir')).cursor()


class LateFlip(FakeSession):
    """Snapshot mode, FS2 lit: each footswitch tap flips the camera icon's number late frames after it, or never (late None)."""

    def __init__(self, late):
        super().__init__()
        self.leds, self.late, self.due = [(0, [(0xff, 0), (0xff, 1), (0, 0)])], late, None

    def tap(self):
        if self.late is not None:
            self.due = self.frames + self.late

    def wait(self, seconds):
        super().wait(seconds)
        if self.due is not None and self.frames >= self.due:
            self.last = self.last.copy()
            self.last[0:40, 262:320] = 255 - self.last[0:40, 262:320]
            self.due = None


def flips(u):
    dt.snapshot_flips(u, lambda fs, unchanged: dt.foot_tap(u, fs), lambda fs: dt.foot_tap(u, fs))


def test_a_snapshot_flip_drawn_late_is_waited_for(monkeypatch):
    monkeypatch.setattr(dt, 'foot_tap', lambda u, fs, settle=0: u.s.tap())
    flips(dt.Unit(LateFlip(late=12), FakeOcr(HOME)))


def test_a_snapshot_flip_that_never_comes_fails(monkeypatch):
    monkeypatch.setattr(dt, 'foot_tap', lambda u, fs, settle=0: u.s.tap())
    monkeypatch.setattr(dt, 'FLIP_WAIT', 0.05)
    with pytest.raises(dt.Fail, match='fs2 did not select in snapshots 4..6'):
        flips(dt.Unit(LateFlip(late=None), FakeOcr(HOME)))


def functions():
    from features import long_press
    return [v.decode() for v in long_press.FUNCTIONS[0].values], [v.decode() for v in long_press.HOLDS[0].choices]


class Knob:
    """A setting on a page of Global Settings: its label, its values, 4 counts a value or 1, and a press's default."""

    def __init__(self, label, values, value, counts=4, default=None):
        self.label, self.values, self.counts, self.default = label, list(values), counts, default
        self.at = self.values.index(value) * counts

    @property
    def shown(self):
        return self.values[self.at // self.counts]

    def turn(self, clicks):
        self.at = max(0, min(len(self.values) * self.counts - 1, self.at + clicks))


class Lost(dt.Fail):
    """The failure a test forces."""


class Settings(dt.Unit):
    """A unit whose Global Settings are pages of Knobs, that clamp at both ends. The fail-th control action (from 1) raises Lost, once
    or, with stuck, from then on."""

    def __init__(self, fail=None, stuck=False):
        fns, holds = functions()
        super().__init__(FakeSession(), FakeOcr(HOME))
        self.pages = {
            'Displays': [[Knob('LED Ring', ('Dim', 'Bright'), 'Dim', 1), Knob('Tap LED Color', dt.tap_colours(), 'Rainbow')],
                         [Knob('Preset LED Color', ('Red', 'DkOrange', 'LtOrange', 'Yellow', 'Green', 'Teal', 'Blue', 'Violet', 'Pink',
                                                    'White'), 'Violet')],
                         [Knob('BPM Font Size', ('XL', 'L', 'M', 'S', 'Off'), 'M')],
                         [Knob('Breathing Type', ('Off', 'Steady', 'Breathe', 'Cylon', 'Comet', 'Heart', 'Sparkle'), 'Comet'),
                          Knob('Breathing Speed', ('1', '2'), '2')]],
            'Footswitches': [[Knob(f'FS{n} Hold', holds, holds[n], default=holds[0]) for n in (1, 2, 3)],
                             [Knob('FS6', fns, 'Bank Dn', default=fns[1]), Knob('Snapshot BankSel', ('Hold', 'Tap'), 'Tap')]],
            'Ins/Outs': [[Knob('Volume Controls', dt.VOLUME_VALUES, 'Main+HP')]],
            'LoXtra': [[Knob('Active Instr', ('Bass 1', 'Bass 2', 'Bass 3'), 'Bass 2'),
                        Knob('Instr Level', [f'{v / 2:.1f}dB' for v in range(-10, 11)], '1.5dB')]]}
        self.where, self.page, self.mode, self.eq = None, 0, 0, False
        self.actions, self.fail, self.stuck, self.tapped = 0, fail, stuck, []

    def state(self):
        return {(s, k.label): k.shown for s, pages in self.pages.items() for page in pages for k in page}, self.mode

    def knob(self, section, label):
        return next(k for page in self.pages[section] for k in page if k.label == label)

    def act(self, what):
        self.actions += 1
        if self.fail and (self.actions == self.fail or self.stuck and self.actions > self.fail):
            raise Lost(f'action {self.actions}, {what}, failed')

    def global_settings(self, section):
        self.act('Global Settings')
        self.home()
        self.where, self.page = section, 0

    def home(self):
        self.where, self.eq = None, False

    def at_home(self, *a):
        return self.where is None and not self.eq

    def knobs(self):
        return self.pages[self.where][self.page]

    def press(self, name, settle=0):
        self.act(name)
        step = {'page_right': 1, 'page_left': -1}.get(name, 0)
        if self.where and step:
            self.page = max(0, min(len(self.pages[self.where]) - 1, self.page + step))
        elif self.where and name.startswith('knob'):
            k = self.knobs()[int(name[4]) - 1]
            k.at = k.values.index(k.default) * k.counts
        elif not self.where and step:
            self.mode = (self.mode + step) % 4
        elif name.startswith('fs'):
            self.eq = False

    def turn(self, name, clicks, settle=0):
        if self.where:
            self.knobs()[int(name[4]) - 1].turn(clicks)     # the knob turned, though the check after it failed
        self.act(name)

    def value(self, knob):
        return self.knobs()[knob - 1].shown

    def zoom(self, region, *a, **kw):
        return self.value(region[0] // 106 + 1)

    def read(self, img=None):
        if self.eq:
            return dt.lines_of(json.loads(ocr_reply([('Global EQ', 10, 4, 120, 24)])))
        if not self.where:
            off = self.knob('Displays', 'BPM Font Size').shown == 'Off'
            return dt.lines_of(json.loads(ocr_reply(HOME[1:] if off else [('120', 0, 3, 20, 14)] + HOME[1:])))
        return dt.lines_of(json.loads(ocr_reply([(k.label, 107 * i + 20, 205, 60, 16) for i, k in enumerate(self.knobs())])))

    def pixels(self, region, img=None):
        still = self.knob('Displays', 'Breathing Type').shown == 'Off'
        self.s.frames += 1
        return np.full((2, 2, 3), 0 if still else self.s.frames)

    def leds(self):
        rgb = {'Green': 0x00ff06, 'Blue': 0xff0300, 'Red': 0x0300ff}
        tap = (rgb.get(self.knob('Displays', 'Tap LED Color').shown, 0xffffff), 2)
        if self.mode == 2:
            return [(0, 0), (rgb.get(self.knob('Displays', 'Preset LED Color').shown, 0xffffff), 1), (0, 0)]
        return [(0xff0300, 1), (0xff0300, 0), tap]


SETTING_CASES = ('bpm', 'tap_color', 'breathing_line', 'global_eq', 'hold_blink', 'preset_color', 'more_snapshots',
                 'more_snapshots_tap', 'volume_off', 'instrument_level')
CASE = {n: fn for n, _, fn in dt.CASES}


@pytest.fixture
def footswitches(monkeypatch):
    """Footswitch presses without their clock: a hold opens Global EQ or blinks as FS6 Function has it, a flip succeeds."""
    clock = iter(np.arange(0, 1e6, 0.25))
    monkeypatch.setattr(dt.time, 'monotonic', lambda: next(clock))

    def foot_hold(u, fs, seconds=1.5, look=None, settle=0):
        u.act('hold')
        blinks = u.knob('Footswitches', 'FS6').shown == 'Stomp 6'
        real = u.leds
        if blinks:
            u.leds = lambda: [(0xff0300, 2)] + real()[1:]
        if look:
            look()
        u.leds = real
        u.eq = u.knob('Footswitches', 'FS6').shown == 'GlobalEQ'

    def snapshot_flips(u, there, back):
        u.act('flip')
    monkeypatch.setattr(dt, 'foot_hold', foot_hold)
    monkeypatch.setattr(dt, 'snapshot_flips', snapshot_flips)
    monkeypatch.setattr(dt, 'taps', lambda u, fs, bpm: (u.tapped.append(bpm), u.act('taps')))


def test_the_cases_that_set_something_are_the_ones_tested_here():
    sets = re.compile(r'setting\(|\.dial\(|\.turn\(.*(level|active)|step\(level')
    assert {n for n, fn in CASE.items() if sets.search(inspect.getsource(inspect.unwrap(fn)))} == set(SETTING_CASES)


@pytest.mark.parametrize('name', SETTING_CASES)
def test_a_case_puts_every_setting_back(name, footswitches):
    u = Settings()
    before = u.state()
    try:
        CASE[name](u)
    except dt.Skip as e:
        assert name == 'global_eq' and 'every footswitch left it' in str(e), 'this screen never asks to assign a block'
    assert u.state() == before and u.left == [] and u.actions > 1


@pytest.mark.parametrize('name', SETTING_CASES)
def test_a_case_that_fails_at_any_of_its_control_actions_puts_every_setting_back(name, footswitches):
    whole = Settings()
    try:
        CASE[name](whole)
    except dt.Skip:
        pass
    for n in range(1, whole.actions + 1):
        u = Settings(fail=n)
        before = u.state()
        try:
            CASE[name](u)
        except (Lost, dt.Skip):
            pass
        assert u.state()[0] == before[0] and u.left == [], f'action {n} of {whole.actions} failed'


def test_bpm_taps_the_old_tempo_again_after_a_failure(footswitches):
    u = Settings()
    u.knob('Displays', 'BPM Font Size').at = 0
    real = u.read
    u.read = lambda img=None: [ln for ln in real() if not (u.tapped and ln.text == '120')]
    with pytest.raises(dt.Fail, match='the tempo reads 0'):
        CASE['bpm'](u)
    assert u.tapped == [120, 120]


def test_a_setting_that_reads_none_of_its_values_is_not_turned():
    u = Settings()
    u.value = lambda knob: 'M7'
    turns = []
    u.turn = lambda name, clicks, settle=0: turns.append(name)
    with pytest.raises(dt.Fail, match="reads 'M7'.*nothing was turned"):
        with dt.setting(u, 'Displays', dt.BPM_FONT, 'Off', ('XL', 'L', 'M', 'S', 'Off')):
            pytest.fail('the case ran')
    assert turns == [] and u.left == []


def a_settings_run(monkeypatch, tmp_path, u, cases, **kw):
    monkeypatch.setattr(dt, 'OUT', str(tmp_path))
    monkeypatch.setattr(hm, 'Session', lambda **kw: u.s)
    monkeypatch.setattr(dt, 'Unit', lambda session: u)
    monkeypatch.setattr(dt, 'CASES', [(name, '', fn) for name, fn in cases.items()])
    u.stomp_mode, u.restore_mode = lambda: 0, lambda steps: None
    return dt.run(**kw)


def test_a_setting_not_put_back_fails_the_run_beside_the_cases_own_failure(monkeypatch, tmp_path, footswitches):
    u = Settings(fail=3, stuck=True)
    results = a_settings_run(monkeypatch, tmp_path, u, {'volume_off': CASE['volume_off']}, names={'volume_off'})
    assert [(r['case'], r['status']) for r in results] == [('volume_off', 'FAIL'), ('settings', 'FAIL')]
    assert 'action 3' in results[0]['why'] and 'Ins/Outs' in results[1]['why'] and 'Main+HP not put back' in results[1]['why']


def test_a_setting_left_by_a_case_is_put_back_at_the_end_of_the_run(monkeypatch, tmp_path, footswitches):
    u = Settings(fail=3, stuck=True)
    before = u.state()

    def heals(u):
        u.fail = None
    results = a_settings_run(monkeypatch, tmp_path, u, {'volume_off': CASE['volume_off'], 'heals': heals},
                             names={'volume_off', 'heals'})
    assert [(r['case'], r['status']) for r in results] == [('volume_off', 'FAIL'), ('heals', 'PASS')]
    assert u.state() == before


def test_volume_off_runs_only_when_named(monkeypatch, tmp_path, capsys):
    ran = []
    cases = {n: lambda u, n=n: ran.append(n) for n in ('harness', 'volume_off')}
    assert [r['case'] for r in a_run(monkeypatch, tmp_path, Presets(), cases)] == ['harness'] and ran == ['harness']
    assert dt.main([]) == 0, 'a run without it is a whole one'
    a_run(monkeypatch, tmp_path, Presets(), cases, names={'volume_off'})
    assert ran == ['harness', 'harness', 'volume_off'] and dt.NAMED_ONLY == {'volume_off'}
    assert dt.main(['--list']) == 0 and '(only with --only)' in capsys.readouterr().out


def test_a_run_of_no_case_or_an_unknown_one_is_not_green(monkeypatch, tmp_path):
    with pytest.raises(ValueError, match='no case nope'):
        a_run(monkeypatch, tmp_path, Presets(), {'a': lambda u: None}, names={'nope'})
    a_run(monkeypatch, tmp_path, Presets(), {})
    assert dt.main([]) == 3


def test_a_failure_before_the_first_frame_is_reported_without_a_picture(monkeypatch, tmp_path):
    s = Presets()

    def bad(u):
        s.last = None
        raise ValueError('no frame yet')

    def comes(u):
        s.last = np.zeros((hm.H, hm.W, 3), np.uint8)
    results = a_run(monkeypatch, tmp_path, s, {'bad': bad, 'next': comes}, mode=2, taps=())
    assert [r['status'] for r in results] == ['FAIL', 'PASS'] and not (tmp_path / 'bad.png').exists()


@pytest.mark.parametrize('error', [dt.Fail('no TAP'), ValueError('the reply was cut')], ids=['fail', 'other'])
def test_a_footswitch_mode_not_put_back_fails_the_run(error, monkeypatch, tmp_path):
    def restore(self, steps):
        raise error
    monkeypatch.setattr(Modes, 'restore_mode', restore)
    results = a_run(monkeypatch, tmp_path, Presets(), {'good': lambda u: None})
    assert [(r['case'], r['status']) for r in results] == [('good', 'PASS'), ('footswitch mode', 'FAIL')]
    assert json.load(open(tmp_path / 'report.json')) == results and dt.main([]) == 1


def test_a_clean_up_that_raises_does_not_end_the_run(monkeypatch, tmp_path):
    def lost(u):
        u.stomp_mode = lambda: {}['no reply']
        raise dt.Fail('x')

    def found(u):
        del u.stomp_mode
    results = a_run(monkeypatch, tmp_path, Presets(), {'lost': lost, 'next': found})
    assert [r['status'] for r in results] == ['FAIL', 'PASS']


def test_a_kill_puts_the_unit_back_before_it_ends(monkeypatch, tmp_path, footswitches):
    u = Settings()
    before, was = u.state(), signal.getsignal(signal.SIGTERM)

    def killed(u):
        with dt.setting(u, 'Displays', dt.BPM_FONT, 'Off', ('XL', 'L', 'M', 'S', 'Off')):
            signal.raise_signal(signal.SIGTERM)
    a_settings_run(monkeypatch, tmp_path, u, {})
    monkeypatch.setattr(dt, 'CASES', [('killed', '', killed)])
    with pytest.raises(SystemExit) as e:
        dt.main([])
    assert e.value.code == 143 and u.state() == before and signal.getsignal(signal.SIGTERM) is was
