"""camera_agl010 manual sleep toggle (rid 14.62.85)."""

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


def test_sleep_toggle_is_a_switch_next_to_the_scheduled_sleep_switch():
    settings = catalog.settings_for_model(_MODEL)
    toggle = settings["14.62.85"]
    assert toggle.platform == "switch"
    assert toggle.resource_code == "sleep_toggle"
    assert (toggle.on_value, toggle.off_value) == ("1", "0")
    # The generated catalogue's 14.125.85 is the *scheduled* sleep switch and
    # must stay a separate entity.
    assert settings["14.125.85"].resource_code == "time_sleep_enable"
