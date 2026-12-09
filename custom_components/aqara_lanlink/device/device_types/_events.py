"""Event descriptor factories shared by composers and the fallback.

Button and doorbell press events keep event semantics whatever endpoint
type Aqara places them on (Switch, Camera, ...). Both the deviceType
composers and ``_fallback`` build them here, so ``_fallback`` never has to
import a composer.
"""
from __future__ import annotations

import dataclasses

from homeassistant.components.event import EventDeviceClass

from custom_components.aqara_lanlink.device.descriptors import EventDescriptor
from custom_components.aqara_lanlink.device.traits import TraitSpec

from ._base import _ec


def button_event_descriptor(spec: TraitSpec) -> EventDescriptor:
    """Preserve button event semantics independently of endpoint type."""
    event_types = (
        tuple(spec.enum_values.values()) if spec.enum_values else ("press",)
    )
    return EventDescriptor(
        key=f"auto_{spec.id.replace('.', '_')}",
        name=spec.name,
        trigger_trait=spec,
        event_types=event_types,
        entity_category=_ec(spec),
        entity_registry_enabled_default=spec.default_enabled,
    )


def doorbell_event_descriptor(button_event: TraitSpec) -> EventDescriptor:
    """Build the canonical doorbell event regardless of endpoint type.

    Aqara can place Doorbell.ButtonEvent on a Camera endpoint. Event identity
    belongs to the trait, not the endpoint's deviceType.
    """
    # HA deprecates DOORBELL event entities that don't support the "ring"
    # event_type (removal in 2027.4), so "ring" must always be present.
    ev = button_event.enum_values or {}
    if len(ev) > 1:
        # Multi-press doorbell: the first code is the ring; additional presses
        # keep their labels so automations can distinguish them.
        items = list(ev.items())
        normalised_enum = {items[0][0]: "ring"}
        extra = []
        for wire, label in items[1:]:
            normalised_enum[wire] = label
            extra.append(label)
        trigger_trait = dataclasses.replace(button_event, enum_values=normalised_enum)
        event_types = ("ring", *extra)
    else:
        # Single press (including wire code "0") or bare signal -> ring.
        normalised_enum = {wire: "ring" for wire in ev} or None
        trigger_trait = dataclasses.replace(button_event, enum_values=normalised_enum)
        event_types = ("ring",)
    return EventDescriptor(
        key=f"auto_{button_event.id.replace('.', '_')}",
        name=button_event.name or "Doorbell",
        trigger_trait=trigger_trait,
        event_types=event_types,
        device_class=EventDeviceClass.DOORBELL,
        entity_category=_ec(button_event),
        entity_registry_enabled_default=button_event.default_enabled,
    )
