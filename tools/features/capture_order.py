"""A save's capture of the snapshot takes what it needs before it starts, and waits for none of it while it holds another
(src/m4/capture_order.s). In every HX Stomp and HX Stomp XL build, no setting: it changes no sound and no screen.
By julianoAffonso, wisemandenny/hxtra pull request 553; the HX Stomp XL's addresses are LoXtra's.

Stock's capture holds the footswitch manager's lock and takes D, the DSP model's lock, in it; a change of snapshot takes D and then
the manager's lock, so a save and a change in two tasks can leave the unit not answering. Found in the code and in the emulator;
an HX Stomp that saves while a change arrives by MIDI stops answering without this. The HX Stomp XL has the same code at other
addresses, and a fourth call. The Helix Floor does not need it: its change of snapshot does not take D first.
docs/research/features/capture-order.md."""
import types

import patch_menu as pm

MODULE = 'src/m4/capture_order.s'
XL_PORTED = True

# Stock 3.80. capture: the function; calls: every bl to it, the editor's save commands (two paths), then the unit's own save (the
# XL's last is in a function the HX Stomp has no call in). The rest: src/m4/capture_order.s
STOMP = types.SimpleNamespace(capture=0x28de3924, calls=(0x28e1bdea, 0x28e1be0c, 0x28dcbc90), dsp_model=0x28449e78,
                              lock=0x28e24c00, unlock=0x28e24bb0, task_self=0x28e24b60,
                              settings_lock=0x2845ee88, footswitch_lock=0x28128b50)
XL = types.SimpleNamespace(capture=0x28de9790, calls=(0x28e22252, 0x28e22274, 0x28dd1744, 0x28dd76de), dsp_model=0x2844c5e8,
                           lock=0x28e2ae80, unlock=0x28e2aef8, task_self=0x28e2add0,
                           settings_lock=0x28461640, footswitch_lock=0x28128f6c)


def inc(u):
    return ''.join(f'.equ {name}, {value:#x}\n' for name, value in (
        ('CAPTURE', u.capture | 1), ('DSP_MODEL', u.dsp_model), ('LOCK', u.lock | 1), ('UNLOCK', u.unlock | 1),
        ('TASK_SELF', u.task_self | 1), ('SETTINGS_LOCK', u.settings_lock), ('FOOTSWITCH_LOCK', u.footswitch_lock)))


def apply(p):
    u = XL if getattr(p, 'layout', pm.STOMP_MENU).base == pm.XL_MENU.base else STOMP
    m = p.module(MODULE, inc={'capture_order.inc': inc(u)})
    for site in u.calls:
        p.own_call(site, u.capture, "the save's capture of the snapshot", m['capture_locked'])
