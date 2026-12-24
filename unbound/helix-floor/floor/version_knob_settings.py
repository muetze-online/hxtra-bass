"""The version knob's on-unit setting (version_knob.py; env NAM_VERSION_KNOB=1): Global Settings > Unbound "Model Knob /
Lock", Off / On (default On). On: knob 1 of a NAM block starts Locked on every block selection and a short press cycles
Locked -> Amp -> Version; Off: it starts in Amp and a press flips Amp <-> Version. Stored in pack word 59, bit 11
(settings.py's REGISTRY line "version_knob.lock", vid 0xDC).

Apart from version_knob.py (as look_settings is from Look A) so the settings framework, which imports every group's
module in every build, needs no more than this file.
"""
import os

import settings

ENABLED = os.environ.get("NAM_VERSION_KNOB") == "1"
SETTINGS = (settings.Setting("version_knob.lock", ("Model Knob", "Lock"), ("Off", "On"), default=1),)
SETTINGS_TITLE = "Model Knob"
