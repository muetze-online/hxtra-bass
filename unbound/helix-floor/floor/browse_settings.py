"""Browsing's settings: its page in Global Settings > Unbound ("Unbound: Browsing"): whether a highlight loads at once, on
a click or after a delay. They stand in a module of plain Python so that every build (the web builder's too) can read the
declarations, which settings.py checks against its REGISTRY. They are in every --mix and web build (BROWSE=1 in their
environment; BROWSE=0 with --mix leaves them out, to compare with).

    Presets / Load           Default, Click, or a delay: the preset knob and the preset list
    Blocks / Load            likewise: the block picker (split, input and output lists too) and the home screen's wheel
    Chain / Select           likewise: selecting a block on the signal chain
    Highlight / Goes Back    where the place is set to Click: after how long an unused highlight returns to what is loaded

A stored value is the choice's place in its list and a unit may hold it: a new choice goes at the end."""
import os

import settings


def wanted(env=os.environ):
    """Are browsing settings in the image being built?"""
    return env.get("BROWSE") == "1"


ENABLED = wanted()

# The three Load / Select settings' choices: value -> its name and its delay in ms (0 Default: stock's own; 1 Click: none)
LOADS = (("Default", 0), ("Click", 0), ("0.5 s", 500), ("1 s", 1000), ("1.5 s", 1500), ("2 s", 2000), ("3 s", 3000),
         ("5 s", 5000))
BACKS = (("Never", 0), ("3 s", 3000), ("5 s", 5000), ("10 s", 10000), ("20 s", 20000))      # Goes Back: likewise
LOAD_CHOICES = tuple(n for n, _ in LOADS)
DELAYS_MS = tuple(ms for _, ms in LOADS)
BACK_MS = tuple(ms for _, ms in BACKS)

SETTINGS = (
    settings.Setting("browse.presets", ("Presets", "Load"), LOAD_CHOICES),
    settings.Setting("browse.blocks", ("Blocks", "Load"), LOAD_CHOICES),
    settings.Setting("browse.chain", ("Chain", "Select"), LOAD_CHOICES),
    settings.Setting("browse.back", ("Highlight", "Goes Back"), tuple(n for n, _ in BACKS)),
)
SETTINGS_TITLE = "Browsing"
