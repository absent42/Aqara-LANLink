"""camera_agl010 manual privacy toggle (rid 14.62.85) is a stateless button."""

from __future__ import annotations

import pytest

from custom_components.aqara_lanlink.device import catalog, registry

_MODEL = "lumi.camera.agl010"


@pytest.fixture(autouse=True)
def _reset_catalog():
    catalog.reset_for_tests()
    registry.reset_for_tests()
    yield
    catalog.reset_for_tests()
    registry.reset_for_tests()


def test_privacy_toggle_is_a_button_not_a_switch():
    settings = catalog.settings_for_model(_MODEL)
    toggle = settings["14.62.85"]
    assert toggle.platform == "button"
    assert toggle.press_value == "1"
    assert toggle.resource_code == "sleep_toggle"
    assert toggle.name == "Toggle privacy mode"


def test_scheduled_sleep_switch_stays_a_separate_switch():
    # 14.125.85 is time_sleep_enable (the schedule), not the privacy state.
    settings = catalog.settings_for_model(_MODEL)
    assert settings["14.125.85"].platform == "switch"
    assert settings["14.125.85"].resource_code == "time_sleep_enable"
