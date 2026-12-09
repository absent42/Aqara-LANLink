"""Event descriptor factories shared by composers and the fallback.

Button and doorbell press events keep event semantics whatever endpoint
type Aqara places them on (Switch, Camera, ...). Both the deviceType
composers and ``_fallback`` build them here, so ``_fallback`` never has to
import a composer.
"""
from __future__ import annotations

import dataclasses
from typing import Any

from homeassistant.components.event import EventDeviceClass

from custom_components.aqara_lanlink.device.descriptors import EventDescriptor
from custom_components.aqara_lanlink.device.traits import TraitSpec

from ._base import _ec


# Aqara ButtonEvent enum labels -> HA standard button event types, plus any
# extra event attributes. The values are the ButtonEventType strings; the
# enum itself is missing from older cores, so plain strings are used. Aqara
# reports a long press once with no release, so it maps to long_press_start
# alone (core's long-press trigger keys on it).
_STANDARD_BUTTON_EVENTS: dict[str, tuple[str, dict[str, Any]]] = {
    "single press": ("single_press", {}),
    "double press": ("multi_press", {"press_count": 2}),
    "long press": ("long_press_start", {}),
}
_SINGLE_PRESS = "single_press"
_MULTI_PRESS = "multi_press"


def _standard_button_event(label: str) -> tuple[str, dict[str, Any]] | None:
    return _STANDARD_BUTTON_EVENTS.get(label.replace("_", " ").strip().lower())


def button_event_descriptor(spec: TraitSpec) -> EventDescriptor:
    """Preserve button event semantics independently of endpoint type.

    Enum labels with a standard equivalent become HA's standard button
    event types and the entity gets device_class BUTTON, so core's generic
    button triggers work. Labels without one keep their name. A trait with
    no enum has unknown wire semantics, so it keeps a generic "press" and
    claims no device class.
    """
    if not spec.enum_values:
        return EventDescriptor(
            key=f"auto_{spec.id.replace('.', '_')}",
            name=spec.name,
            trigger_trait=spec,
            event_types=("press",),
            entity_category=_ec(spec),
            entity_registry_enabled_default=spec.default_enabled,
        )
    standard = {
        wire: _standard_button_event(label)
        for wire, label in spec.enum_values.items()
    }
    has_single = any(
        s is not None and s[0] == _SINGLE_PRESS for s in standard.values()
    )
    enum_map: dict[str, str] = {}
    payloads: list[tuple[str, tuple[tuple[str, Any], ...]]] = []
    for wire, label in spec.enum_values.items():
        mapped = standard[wire]
        # HA lists multi_press only together with single_press.
        if mapped is None or (mapped[0] == _MULTI_PRESS and not has_single):
            enum_map[wire] = label
            continue
        enum_map[wire] = mapped[0]
        if mapped[1]:
            payloads.append((wire, tuple(mapped[1].items())))
    event_types = tuple(dict.fromkeys(enum_map.values()))
    uses_standard = any(
        mapped is not None and enum_map[wire] == mapped[0]
        for wire, mapped in standard.items()
    )
    return EventDescriptor(
        key=f"auto_{spec.id.replace('.', '_')}",
        name=spec.name,
        trigger_trait=dataclasses.replace(spec, enum_values=enum_map),
        event_types=event_types,
        device_class=EventDeviceClass.BUTTON if uses_standard else None,
        wire_payloads=tuple(payloads),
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
