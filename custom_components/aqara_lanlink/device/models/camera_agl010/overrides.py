"""Maintainer overrides for this model. Preserved across catalogue regen.
Add entries here for V3 spec corrections, custom device_class, etc.
"""
from custom_components.aqara_lanlink.device.settings import SettingSpec
from custom_components.aqara_lanlink.device.traits import TraitSpec

# PTZ capability (not in the V3 catalogue; see ptz/ package). Preserved across regen.
CAPABILITIES = {
    "ptz": frozenset({"pan_tilt", "zoom", "presets"}),
}

OVERRIDES: dict[str, TraitSpec | None] = {
    # "wire_path": TraitSpec(...)  # replace generated entry
    # "wire_path": None            # drop generated entry
    "5.160.33001": None
}

# Manual privacy mode. Not in the generated catalogue for the G350 (14.125.85
# here is the *scheduled* sleep switch). Same rid as the G5 Pro's "Camera sleep
# toggle" (agl003); the Aqara app calls this state "Privacy Mode". Confirmed on
# hardware: while privacy is on every RTSP stream answers 404 Stream Not Found
# (ch1 and ch3). NOTE: on a G350 any write to this rid *flips* privacy, whatever
# value is written (writing 1 twice in a row turns it on and then off again), so
# the switch is only right while Home Assistant's state matches the camera.
SETTINGS_OVERRIDES: dict[str, SettingSpec | None] = {
    "14.62.85": SettingSpec(
        rid="14.62.85", name="Privacy mode", platform="switch",
        resource_code="sleep_toggle", entity_category="config",
    ),
}
