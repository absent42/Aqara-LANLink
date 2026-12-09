"""Composer for the Doorbell deviceType.

Emits one EventDescriptor per Doorbell.ButtonEvent trait on the endpoint.
Same pattern as the Button composer, but with device_class=DOORBELL and
event_types derived from the trait's enum_values (or defaulting to
("ring",) if the spec has none). Other Doorbell traits (Volume, etc.) fall
through to _fallback.
"""
from __future__ import annotations

from ._base import make_single_trait_composer
from ._events import doorbell_event_descriptor


compose = make_single_trait_composer(
    function_code="Doorbell",
    trait_code="ButtonEvent",
    descriptor_factory=doorbell_event_descriptor,
)
