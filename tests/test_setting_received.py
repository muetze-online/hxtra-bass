"""One setting from the computer (editor command 0x19, HX Edit's Global Settings window) reaches the feature it belongs to: the
engine's virt_one stores the container, and tools/patch_menu.py's setting_received calls each feature's handler after it, as a turn
on the unit calls it through the slot repaint."""
import struct

import pytest

import patch_amp as pa
import patch_menu as pm
import setting_ids
from firmware import branch_target, reader, stock_entry, stock_xl_entry

VIRTUAL = 'src/m4/virtual_settings.s'
HANDLERS = {    # FLAG: (the feature's module, what applies its settings with no view and no ID)
    'HX_INST_LEVEL': ('src/m4/inst_level.s', 'il_restored'),
    'HX_PHONES_BLOCK': ('src/m4/phones_block.s', 'phones_block_page'),
    'HX_DIST_XOVER': ('src/m4/dist_xover.s', 'ag_page'),
    'HX_TAP_COLOR': ('src/m4/tap_color.s', 'tap_sync_page'),
    'HX_VOLUME_OFF': ('src/m4/volume_off.s', 'vo_page'),
    'HX_USB_MONITOR': ('src/m4/usb_monitor.s', 'um_page'),
}
XL = ('HX_TAP_COLOR', 'HX_VOLUME_OFF', 'HX_USB_MONITOR')
RECORD = 0x28e7a000                 # the {type, value} the handler of 0x19 hands the setter
INT, FLOAT = 2, 3


def build(monkeypatch, env, layout=pm.STOMP_MENU):
    """(Entry 0, the modules, the handlers registered) of a build with env's features."""
    seen, real_finish = {}, pm.Patch.finish_chains

    def finish(self):
        seen.update(modules=dict(self.modules), received=[h for _, h in self.received])
        return real_finish(self)
    monkeypatch.setattr(pm.Patch, 'finish_chains', finish)
    load = stock_entry if layout is pm.STOMP_MENU else stock_xl_entry
    out, _ = pm.menu_entries(load, None, env, layout=layout)
    return out[0], seen['modules'], seen['received']


def unit(m4emu, e0, layout):
    """(the emulator with the store's locks stubbed, what the 0x19 handler's call of the setter calls now)."""
    _, poff, slen, va, _ = pa._parse_e0_segments(e0)[6]
    m = m4emu.M4(e0[poff:poff + slen], va)
    for name in ('MUTEX_LOCK', 'MUTEX_UNLOCK'):
        m.stub(layout.virtual_addresses[name] & ~1)
    site, _ = layout.one_call
    return m, branch_target(site, reader(e0)(site, 4))


def send(m, target, sid, kind, word):
    m.write(RECORD, struct.pack('<BxxxI', kind, word))
    return m.call(target, 0x1234, sid, RECORD, 5)


@pytest.mark.firmware
@pytest.mark.parametrize('layout, flag', [(pm.STOMP_MENU, f) for f in HANDLERS] + [(pm.XL_MENU, f) for f in XL],
                         ids=[f for f in HANDLERS] + [f'xl-{f}' for f in XL])
def test_a_feature_applies_the_setting_the_computer_sent(monkeypatch, m4emu, layout, flag):
    """The container is stored when the handler runs, it runs once, and the setter's caller gets virt_one's 0."""
    e0, modules, received = build(monkeypatch, {flag: '1'}, layout)
    path, name = HANDLERS[flag]
    handler = modules[path][name]
    assert received == [handler]
    m, target = unit(m4emu, e0, layout)
    assert target not in (modules[VIRTUAL]['virt_one'] & ~1, layout.one_call[1] & ~1)
    cid = setting_ids.CONTAINERS[-1]
    at = layout.virtual_addresses['RECORDS'] + 40 * cid + 8
    stored = []
    m.stub(handler, lambda m: stored.append(struct.unpack('<BxxxI', m.read(at, 8))))
    assert send(m, target, cid, INT, 0x321) == 0
    assert stored == [(INT, 0x321)]


@pytest.mark.firmware
def test_every_feature_is_called_for_a_container_and_none_for_anything_else(monkeypatch, m4emu):
    e0, modules, received = build(monkeypatch, {flag: '1' for flag in HANDLERS})
    assert sorted(received) == sorted(modules[path][name] for path, name in HANDLERS.values())
    m, target = unit(m4emu, e0, pm.STOMP_MENU)
    setter = pm.STOMP_MENU.one_call[1]
    for h in received:
        m.stub(h)
    m.stub(setter, lambda m: m.reg('r0', 0))
    called = lambda: [at for at, _ in m.log if at in [h & ~1 for h in received]]
    for cid in (setting_ids.CONTAINERS[0], setting_ids.CONTAINERS[-1]):
        m.log.clear()
        assert send(m, target, cid, INT, 5) == 0
        assert called() == [h & ~1 for h in received] and not m.calls(setter), 'each once, in the order they registered'
    for sid, kind in ((setting_ids.CONTAINERS[0] - 1, INT), (setting_ids.CONTAINERS[-1] + 1, INT), (0x9e, INT), (0xcc, INT)):
        m.log.clear()
        assert send(m, target, sid, kind, 1) == 0
        assert not called() and len(m.calls(setter)) == 1, f'{sid:#x} is the stock setter\'s alone'
    m.stub(setter, lambda m: m.reg('r0', 0xffffffeb))
    m.log.clear()
    assert send(m, target, setting_ids.CONTAINERS[0], FLOAT, 0x3f800000) == 0xffffffeb
    assert not called(), 'a container the setter refused (no int) is not stored: nothing to apply'


@pytest.mark.firmware
def test_a_build_with_no_such_feature_calls_the_engine_as_before(monkeypatch):
    e0, modules, received = build(monkeypatch, {'HX_BPM': '1'})
    site, _ = pm.STOMP_MENU.one_call
    assert received == []
    assert branch_target(site, reader(e0)(site, 4)) == modules[VIRTUAL]['virt_one'] & ~1
