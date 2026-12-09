"""Tests for the Button deviceType composer."""
from __future__ import annotations

import dataclasses

from homeassistant.components.event import EventDeviceClass

from custom_components.aqara_lanlink.device.device_types import (
    _base, button, get_composer,
)
from custom_components.aqara_lanlink.device.descriptors import EventDescriptor
from custom_components.aqara_lanlink.device.device_types._events import (
    button_event_descriptor,
)
from custom_components.aqara_lanlink.device.traits import TraitSpec


def _ctx() -> _base.ComposeContext:
    return _base.ComposeContext(model="lumi.remote.b1acn01")


def _button_event_trait() -> TraitSpec:
    """Realistic V3 button-event trait: Enum with click types."""
    return TraitSpec(
        id="2.135.32928", wire_path="2.135.32928",
        function_code="Button", trait_code="ButtonEvent",
        name="ButtonEvent", data_type="enum",
        readable=False, writable=False, subscribable=True, endpoint_id=2,
        enum_values={
            "1": "single_press", "2": "double_press", "16": "long_press",
        },
    )


def test_button_event_classifies_as_event_descriptor():
    """The critical contract: Button.ButtonEvent MUST be EventDescriptor."""
    traits = {"2.135.32928": _button_event_trait()}
    descs = button.compose(endpoint_id=2, traits=traits, context=_ctx())
    assert len(descs) == 1
    assert isinstance(descs[0], EventDescriptor)


def test_button_event_wire_path_preserved():
    """EventDescriptor.trigger_trait.id is the wire path so push routing works."""
    traits = {"2.135.32928": _button_event_trait()}
    descs = button.compose(endpoint_id=2, traits=traits, context=_ctx())
    assert descs[0].trigger_trait is not None
    assert descs[0].trigger_trait.id == "2.135.32928"


def test_button_event_types_derived_from_enum_values():
    """event_types come from the trait's enum_values labels, normalised to
    HA's standard button event types."""
    traits = {"2.135.32928": _button_event_trait()}
    descs = button.compose(endpoint_id=2, traits=traits, context=_ctx())
    assert descs[0].event_types == ("single_press", "multi_press", "long_press_start")


def _aqara_button(enum_values) -> TraitSpec:
    """Button trait with the labels the shipped catalogue actually uses."""
    return dataclasses.replace(_button_event_trait(), enum_values=enum_values)


def test_aqara_labels_map_to_standard_button_event_types():
    """The catalogue's Single/Double/Long press labels become HA's standard
    button types with device_class BUTTON, so core's generic button
    triggers can use them. Double press carries press_count=2."""
    desc = button_event_descriptor(_aqara_button(
        {"0": "Single press", "1": "Double press", "2": "Long press"},
    ))
    assert desc.device_class == EventDeviceClass.BUTTON
    assert desc.event_types == ("single_press", "multi_press", "long_press_start")
    assert desc.trigger_trait.enum_values == {
        "0": "single_press", "1": "multi_press", "2": "long_press_start",
    }
    assert desc.wire_payload("1") == {"press_count": 2}
    assert desc.wire_payload("0") == {}
    hash(desc)  # descriptors are used as dict keys


def test_single_press_only_button():
    desc = button_event_descriptor(_aqara_button({"0": "Single press"}))
    assert desc.device_class == EventDeviceClass.BUTTON
    assert desc.event_types == ("single_press",)
    assert not desc.wire_payloads


def test_unrecognised_label_is_kept_verbatim():
    """A label with no standard equivalent keeps its name so no press is lost."""
    desc = button_event_descriptor(_aqara_button(
        {"0": "Single press", "5": "Shake"},
    ))
    assert desc.event_types == ("single_press", "Shake")
    assert desc.trigger_trait.enum_values == {"0": "single_press", "5": "Shake"}
    assert desc.device_class == EventDeviceClass.BUTTON


def test_double_press_without_single_press_keeps_its_label():
    """HA lists multi_press only together with single_press."""
    desc = button_event_descriptor(_aqara_button({"1": "Double press"}))
    assert desc.event_types == ("Double press",)
    assert desc.device_class is None
    assert not desc.wire_payloads


def test_button_without_enum_keeps_generic_press_and_no_device_class():
    """No enum means the wire values' meaning is unknown, so no standard
    type is claimed."""
    desc = button_event_descriptor(
        dataclasses.replace(_button_event_trait(), enum_values=None),
    )
    assert desc.event_types == ("press",)
    assert desc.device_class is None


def test_button_composer_registered_in_dispatcher():
    """get_composer('Button') returns button.compose, not _fallback."""
    assert get_composer("Button") is button.compose


def test_button_emits_no_event_when_buttonevent_missing_but_falls_back_for_others():
    """A Button endpoint with no ButtonEvent trait emits no Event entity, but
    any other traits still flow through _fallback so config/diagnostic knobs
    surface as Number/Switch/etc. -- they are not dropped silently."""
    from custom_components.aqara_lanlink.device.descriptors import BinarySensorDescriptor
    traits = {"2.135.99999": TraitSpec(
        id="2.135.99999", wire_path="2.135.99999",
        function_code="Button", trait_code="OtherTrait",
        name="OtherTrait", data_type="bool",
        readable=True, subscribable=True, endpoint_id=2,
        # explicit writable=False -> _fallback emits a BinarySensor, not a Switch
    )}
    descs = button.compose(endpoint_id=2, traits=traits, context=_ctx())
    # No EventDescriptor (no ButtonEvent), but the unknown bool trait surfaces
    # via _fallback as a BinarySensor rather than being dropped.
    from custom_components.aqara_lanlink.device.descriptors import EventDescriptor
    assert not any(isinstance(d, EventDescriptor) for d in descs)
    assert any(isinstance(d, BinarySensorDescriptor) for d in descs)
