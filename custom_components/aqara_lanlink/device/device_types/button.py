"""Composer for the Button deviceType.

Emits one EventDescriptor for the Button.ButtonEvent trait. The event_types
tuple comes from the trait's enum_values (label side); the entity's
apply_value maps the wire code to the matching event_type. Other traits
on a Button endpoint (config knobs, diagnostics) delegate to _fallback.
"""
from __future__ import annotations

from ._base import make_single_trait_composer
from ._events import button_event_descriptor


compose = make_single_trait_composer(
    function_code="Button",
    trait_code="ButtonEvent",
    descriptor_factory=button_event_descriptor,
)
