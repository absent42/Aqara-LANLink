"""Tests for `AqaraEntity` base class."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.aqara_lanlink.const import DOMAIN
from custom_components.aqara_lanlink.device.attrs import AttrSpec
from custom_components.aqara_lanlink.device.descriptors import SwitchDescriptor
from custom_components.aqara_lanlink import entity as entity_module
from custom_components.aqara_lanlink.entity import AqaraEntity

from .conftest import make_device, make_hub, make_subentry


def _info(info) -> dict:
    """DeviceInfo as a plain dict. Older Home Assistant uses a TypedDict;
    2026.12+ uses a dataclass whose mapping access is deprecated (and raises
    outside an integration frame), so go through ``as_dict()`` there."""
    return info.as_dict() if hasattr(info, "as_dict") else dict(info)


def _switch_descriptor() -> SwitchDescriptor:
    return SwitchDescriptor(
        key="test_power",
        attr=AttrSpec(name="test_power_attr"),
    )


def test_descriptor_mode_unique_id_uses_subentry_id_and_descriptor_key():
    desc = _switch_descriptor()
    hub = make_hub(did="hub-did-001")
    subentry = make_subentry(subentry_id="sub_abc", did="dev-did-001")
    device = make_device([desc], subentry=subentry)
    entity = AqaraEntity(hub, device, subentry, desc)
    assert entity._attr_unique_id == "sub_abc_test_power"


def test_descriptor_mode_device_info_links_via_hub():
    desc = _switch_descriptor()
    hub = make_hub(did="hub-did-001")
    subentry = make_subentry(did="dev-did-002")
    device = make_device([desc], subentry=subentry)
    entity = AqaraEntity(hub, device, subentry, desc)
    info = _info(entity._attr_device_info)
    assert info["identifiers"] == {(DOMAIN, "dev-did-002")}
    assert info["manufacturer"] == "Aqara"
    # name shows the friendly display name (e.g. "T2 Color Bulb") on the
    # HA Device card; model shows the Aqara model code (e.g. "lumi.light.agl003").
    assert info["name"] == "Test Device"
    assert info["model"] == "test.model.x"
    if entity_module._SUPPORTS_VIA_DEVICE_ID:
        # Resolved to the hub's registry id once `hass` is set; never the
        # deprecated tuple.
        assert "via_device" not in info
    else:
        assert info["via_device"] == (DOMAIN, "hub-did-001")


@pytest.mark.skipif(
    not entity_module._SUPPORTS_VIA_DEVICE_ID,
    reason="Home Assistant predates via_device_id",
)
async def test_device_info_links_via_hub_device_id(hass):
    """With the hub registered, the device links to it by registry id."""
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    hub_device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "hub-did-001")},
    )
    desc = _switch_descriptor()
    hub = make_hub(did="hub-did-001")
    subentry = make_subentry(did="dev-did-002")
    device = make_device([desc], subentry=subentry)
    entity = AqaraEntity(hub, device, subentry, desc)
    entity.hass = hass
    entity.platform = MagicMock(config_entry=entry)
    info = _info(entity.device_info)
    assert info["via_device_id"] == hub_device.id
    assert "via_device" not in info
    assert info["identifiers"] == {(DOMAIN, "dev-did-002")}


@pytest.mark.skipif(
    not entity_module._SUPPORTS_VIA_DEVICE_ID,
    reason="Home Assistant predates via_device_id",
)
async def test_device_info_registers_without_deprecated_via_device(hass):
    """The info passes through the registry without the via_device error."""
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    reg = dr.async_get(hass)
    hub_device = reg.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "hub-did-001")},
    )
    hub = make_hub(did="hub-did-001")
    subentry = make_subentry(did="cam-did-001")
    device = make_device([], subentry=subentry)
    entity = AqaraEntity(
        hub, device, subentry, descriptor=None, unique_id_suffix="camera"
    )
    entity.hass = hass
    entity.platform = MagicMock(config_entry=entry)
    created = reg.async_get_or_create(
        config_entry_id=entry.entry_id, **_info(entity.device_info)
    )
    assert created.via_device_id == hub_device.id


def test_self_device_entity_has_no_hub_link():
    """An entity whose device IS the hub carries no hub link at all."""
    desc = _switch_descriptor()
    hub = make_hub(did="hub-did-001")
    subentry = make_subentry(did="hub-did-001")
    device = make_device([desc], subentry=subentry)
    entity = AqaraEntity(hub, device, subentry, desc)
    info = _info(entity.device_info)
    assert "via_device" not in info
    assert "via_device_id" not in info


# The via_device_id branch below runs on every pinned core by forcing the
# feature flag on and stubbing the registry, so CI covers it even where
# DeviceInfo has no via_device_id field.


def _forced_via_id_entity(monkeypatch, registry, *, did="dev-did-002"):
    monkeypatch.setattr(entity_module, "_SUPPORTS_VIA_DEVICE_ID", True)
    monkeypatch.setattr(entity_module.dr, "async_get", lambda hass: registry)
    desc = _switch_descriptor()
    hub = make_hub(did="hub-did-001")
    subentry = make_subentry(did=did)
    device = make_device([desc], subentry=subentry)
    entity = AqaraEntity(hub, device, subentry, desc)
    entity.hass = MagicMock()
    return entity


def test_via_device_id_resolved_by_entry_scoped_lookup(monkeypatch):
    registry = MagicMock(spec=["async_get_device_by_identifier"])
    registry.async_get_device_by_identifier.return_value = MagicMock(id="hub-reg-id")
    entity = _forced_via_id_entity(monkeypatch, registry)
    assert "via_device" not in _info(entity._attr_device_info)
    entity.platform = MagicMock(config_entry=MagicMock(entry_id="entry-1"))

    info = _info(entity.device_info)

    registry.async_get_device_by_identifier.assert_called_once_with(
        (DOMAIN, "hub-did-001"), "entry-1",
    )
    assert info["via_device_id"] == "hub-reg-id"
    assert "via_device" not in info
    assert info["identifiers"] == {(DOMAIN, "dev-did-002")}


def test_missing_hub_device_logs_once_and_returns_unlinked_info(
    monkeypatch, caplog,
):
    registry = MagicMock(spec=["async_get_device_by_identifier"])
    registry.async_get_device_by_identifier.return_value = None
    entity = _forced_via_id_entity(monkeypatch, registry)
    entity.platform = MagicMock(config_entry=MagicMock(entry_id="entry-1"))

    with caplog.at_level("WARNING", logger=entity_module.__name__):
        first = _info(entity.device_info)
        entity.device_info  # a second read must not log again

    assert "via_device_id" not in first
    assert "via_device" not in first
    warnings = [r for r in caplog.records if "hub-did-001" in r.getMessage()]
    assert len(warnings) == 1


def test_no_config_entry_skips_registry_and_returns_unlinked_info(
    monkeypatch, caplog,
):
    """Without a config entry there is no scoped lookup; the deprecated
    unscoped async_get_device must not be used as a fallback."""
    registry = MagicMock(spec=["async_get_device_by_identifier"])
    entity = _forced_via_id_entity(monkeypatch, registry)
    entity.platform = MagicMock(config_entry=None)

    with caplog.at_level("WARNING", logger=entity_module.__name__):
        info = _info(entity.device_info)

    registry.async_get_device_by_identifier.assert_not_called()
    assert "via_device_id" not in info
    assert any("no config entry" in r.getMessage() for r in caplog.records)


def test_camera_mode_uses_unique_id_suffix_when_descriptor_none():
    hub = make_hub()
    subentry = make_subentry(subentry_id="sub_xyz")
    device = make_device([], subentry=subentry)
    entity = AqaraEntity(
        hub, device, subentry,
        descriptor=None, unique_id_suffix="camera",
    )
    assert entity._attr_unique_id == "sub_xyz_camera"
    assert entity.descriptor is None


def test_descriptor_none_without_suffix_raises_value_error():
    hub = make_hub()
    subentry = make_subentry()
    device = make_device([], subentry=subentry)
    with pytest.raises(ValueError, match="descriptor or unique_id_suffix"):
        AqaraEntity(hub, device, subentry, descriptor=None)


def test_descriptor_none_with_empty_suffix_raises_value_error():
    hub = make_hub()
    subentry = make_subentry()
    device = make_device([], subentry=subentry)
    with pytest.raises(ValueError, match="descriptor or unique_id_suffix"):
        AqaraEntity(
            hub, device, subentry, descriptor=None, unique_id_suffix=""
        )


def test_available_property_reflects_hub_connected():
    desc = _switch_descriptor()
    hub = make_hub(connected=True)
    subentry = make_subentry()
    device = make_device([desc], subentry=subentry)
    entity = AqaraEntity(hub, device, subentry, desc)
    assert entity.available is True

    hub.connected = False
    assert entity.available is False


def test_available_reads_hub_connected_directly():
    desc = _switch_descriptor()
    # `available` accesses hub.connected directly (HubCoordinator now
    # exposes it as a defined property; no defensive getattr fallback).
    hub = MagicMock(spec=["did", "connected"])
    hub.did = "hub-did"
    hub.connected = False
    subentry = make_subentry()
    device = make_device([desc], subentry=subentry)
    entity = AqaraEntity(hub, device, subentry, desc)
    assert entity.available is False


def test_available_false_when_lan_direct_device_offline():
    desc = _switch_descriptor()
    hub = make_hub(connected=True)
    hub.is_lan_direct_offline = lambda did: True  # dropped from LAN-direct topology
    subentry = make_subentry()
    device = make_device([desc], subentry=subentry)
    entity = AqaraEntity(hub, device, subentry, desc)
    assert entity.available is False


def test_available_true_when_connected_and_not_offline():
    desc = _switch_descriptor()
    hub = make_hub(connected=True)
    hub.is_lan_direct_offline = lambda did: False
    subentry = make_subentry()
    device = make_device([desc], subentry=subentry)
    entity = AqaraEntity(hub, device, subentry, desc)
    assert entity.available is True


@pytest.mark.asyncio
async def test_async_added_to_hass_registers_with_device_when_descriptor_set():
    desc = _switch_descriptor()
    hub = make_hub()
    subentry = make_subentry()
    device = make_device([desc], subentry=subentry)
    # Wrap register_entity so we can observe the call without losing the
    # real return value (the unregister callable).
    original_register = device.register_entity
    calls: list = []

    def wrapper(d, e):
        calls.append((d, e))
        return original_register(d, e)

    device.register_entity = wrapper  # type: ignore[method-assign]

    entity = AqaraEntity(hub, device, subentry, desc)
    # `async_on_remove` requires hass; install a minimal stub.
    entity.async_on_remove = lambda fn: None  # type: ignore[method-assign]
    await entity.async_added_to_hass()

    assert len(calls) == 1
    assert calls[0] == (desc, entity)


@pytest.mark.asyncio
async def test_async_added_to_hass_does_not_register_when_descriptor_none():
    hub = make_hub()
    subentry = make_subentry()
    device = make_device([], subentry=subentry)
    device.register_entity = MagicMock()  # type: ignore[method-assign]
    entity = AqaraEntity(
        hub, device, subentry,
        descriptor=None, unique_id_suffix="camera",
    )
    entity.async_on_remove = lambda fn: None  # type: ignore[method-assign]
    await entity.async_added_to_hass()
    device.register_entity.assert_not_called()
