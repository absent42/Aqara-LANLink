"""Shipped overrides for this model, maintained in the integration repository.
Replaced on every integration update: do not edit on a live install.
For local changes see docs/overrides.md (Local customisation).

PROVISIONAL - seeded from firmware RE of a BETA device (firmware will change; features may be
enabled/disabled by release). The AI-sensor wire_paths in data.json are cross-model consensus
(identical across all sibling cameras) and should be confirmed live on hardware. Camera setting
entities are NOT included yet - their resource_ids are pending device capture; see
docs/dev/camera_agl017_rid_identifications.json.
"""
from custom_components.aqara_lanlink.device.traits import TraitSpec

OVERRIDES: dict[str, TraitSpec | None] = {
    # "wire_path": TraitSpec(...)  # replace generated entry
    # "wire_path": None            # drop generated entry
}
