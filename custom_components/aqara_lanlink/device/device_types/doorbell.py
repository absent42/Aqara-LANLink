"""Composer for the Doorbell deviceType.

Emits one EventDescriptor for the Doorbell.ButtonEvent trait. Same pattern
as the Button composer, but with device_class=DOORBELL and event_types
derived from the trait's enum_values (or defaulting to ("ring",) if the
spec has none). Other Doorbell traits (Volume, etc.) fall through to
_fallback.
"""
from __future__ import annotations

from custom_components.aqara_lanlink.device.descriptors import AnyDescriptor
from custom_components.aqara_lanlink.device.traits import TraitSpec

from . import _fallback
from ._base import ComposeContext, find_trait
from ._events import doorbell_event_descriptor


def compose(
    endpoint_id: int,
    traits: dict[str, TraitSpec],
    context: ComposeContext,
) -> list[AnyDescriptor]:
    button_event = find_trait(traits, "Doorbell", "ButtonEvent")
    out: list[AnyDescriptor] = []
    others: dict[str, TraitSpec] = {}
    if button_event is not None:
        out.append(doorbell_event_descriptor(button_event))
    for wp, spec in traits.items():
        if spec.function_code == "Doorbell" and spec.trait_code == "ButtonEvent":
            continue
        others[wp] = spec
    out.extend(_fallback.compose(endpoint_id, others, context))
    return out
