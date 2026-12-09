"""Shipped overrides for this model, maintained in the integration repository.
Replaced on every integration update: do not edit on a live install.
For local changes see docs/overrides.md (Local customisation).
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

# Manual privacy mode. Not in the generated catalogue for the G350.
# 14.125.85 is the *scheduled* sleep switch (`time_sleep_enable`), not privacy:
# with the default all-day period (00:00-23:59) enabling it puts the camera to
# sleep and writing 0 does not wake it again, while with a period that is not
# active enabling it does nothing. 14.62.85 is the same rid as the G5 Pro's
# "Camera sleep toggle" (agl003); the Aqara app calls the state "Privacy Mode".
# Confirmed on hardware: while privacy is on every RTSP stream answers 404
# Stream Not Found (ch1 and ch3). On a G350 *every write flips* privacy,
# whatever value is written, and the state reported for the rid can be stale,
# so it is exposed as a stateless button instead of a switch.
SETTINGS_OVERRIDES: dict[str, SettingSpec | None] = {
    "14.62.85": SettingSpec(
        rid="14.62.85", name="Toggle privacy mode", platform="button",
        press_value="1", resource_code="sleep_toggle", entity_category="config",
    ),
}
