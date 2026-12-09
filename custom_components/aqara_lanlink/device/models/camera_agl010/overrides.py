"""Shipped overrides for this model, maintained in the integration repository.
Replaced on every integration update: do not edit on a live install.
For local changes see docs/overrides.md (Local customisation).
"""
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
