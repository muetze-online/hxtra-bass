"""The metronome's settings: its page in Global Settings > Unbound ("Unbound: Metronome"). The metronome itself is in
metronome.py; its settings stand apart from it so that every build (the web builder's too) can read the declarations,
which settings.py checks against its REGISTRY. They are in a build when METRONOME=1:
every --mix build and every web build.

    Metronome / On/Off               Off, On, or On without the switch's MET / <MET> marker
    Metronome / Footswitch           the switch whose hold opens metronome mode (FS1..FS11 but FS6; never TAP); a short
                                     press keeps the switch's own job (stock does it on the lift)
    Metronome / Hold Time            how long that switch is held to open the mode: 0.4 .. 1.0 s
    Click / Sound, Level, Beats, Accent   the click's voice, its level (-6 .. -36 dB), the beats a bar and the accent
    TAP Light / Beat Flash           Off: TAP keeps stock's blink while the click runs. A colour: TAP flashes on each click,
                                     beat 1 in that colour when Accent is On, the other beats in TAP's normal red. With
                                     Sound = Off the flash is forced on (all beats red if TAP Light is Off).
    In Tuner / Click                 Keep or Mute the click while the tuner is open
    Click To / Output                the output the click goes to: Multi, 1/4" or XLR (computer audio on USB 1/2 follows
                                     this setting while the click runs)
    (hidden) dest_saved              what the click changed on USB In 1/2, so it can be put back (on no page)

TAP Light's colours are the ones stock puts on a footswitch ring for a block category: TAP_COLOUR_TYPES names the block
type of each (metronome.py reads the colour from stock at run time)."""
import os

import settings

ENABLED = os.environ.get("METRONOME") == "1"

SWITCH_KS = (0, 1, 2, 3, 4, 6, 7, 8, 9, 10)              # Footswitch value -> k: FS1..FS11 but FS6 (it has a stock hold)
FOOTSWITCHES = tuple(f"FS{k + 1}" for k in SWITCH_KS)
HOLD_TIMES = (("0.4 s", 400000), ("0.5 s", 500000), ("0.6 s", 600000), ("0.8 s", 800000), ("1.0 s", 1000000))
ON_CHOICES = ("Off", "On", "On, No Marker")
BEATS = tuple(str(k) for k in range(2, 13))                 # value 0 = 2 beats
# TAP Light: Off, then a colour per choice; TAP_COLOUR_TYPES[name] is the block type whose ring colour it is
TAP_COLOUR_TYPES = {"Mint": 1, "Yellow": 4, "Lime": 5, "Blue": 7, "Green": 8, "Orange": 9, "Purple": 10,
                    "Turquoise": 14, "Red": 16, "Pink": 19}
TAP_CHOICES = ("Off",) + tuple(TAP_COLOUR_TYPES)
TAP_DEFAULT = TAP_CHOICES.index("White") if "White" in TAP_CHOICES else 1
SOUND_CHOICES = ("Click", "Woodblock", "Claves", "Cowbell", "Agogo", "Stick", "Count", "Off")

SETTINGS = (
    settings.Setting("metronome.on", ("Metronome", "On/Off"), ON_CHOICES),
    settings.Setting("metronome.switch", ("Metronome", "Footswitch"), FOOTSWITCHES, default=4),
    settings.Setting("metronome.hold_time", ("Metronome", "Hold Time"), tuple(n for n, _ in HOLD_TIMES), default=2),
    settings.Setting("metronome.sound", ("Click", "Sound"), SOUND_CHOICES),
    settings.Setting("metronome.level", ("Click", "Level"),
                     ("-6 dB", "-12 dB", "-18 dB", "-24 dB", "-30 dB", "-36 dB"), default=3),
    settings.Setting("metronome.beats", ("Click", "Beats"), BEATS, default=2),
    settings.Setting("metronome.accent", ("Click", "Accent"), ("Off", "On"), default=1),
    settings.Setting("metronome.tap_light", ("TAP Light", "Beat Flash"), TAP_CHOICES, default=TAP_DEFAULT),
    settings.Setting("metronome.tuner", ("In Tuner", "Click"), ("Keep", "Mute")),
    settings.Setting("metronome.click_to", ("Click To", "Output"), ("Multi", '1/4"', "XLR")),
    settings.Setting("metronome.dest_saved", ("Metronome", "Saved"), lo=0, hi=15, hidden=True),
)
SETTINGS_TITLE = "Metronome"
