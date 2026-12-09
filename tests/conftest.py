"""Shared fixtures for Aqara LANLink tests.

pytest_plugins is declared in the project-root conftest.py (required by
pytest - the directive is only honored at rootdir).
"""

from __future__ import annotations

from collections.abc import Generator
from unittest.mock import AsyncMock, patch

import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable custom integrations for all tests."""
    yield


@pytest.fixture
def mock_setup_entry() -> Generator[AsyncMock]:
    """Skip entry setup after a config flow creates an entry.

    Without it the real setup starts a LANLink session, and newer test
    harnesses fail any test that opens a socket.
    """
    with patch(
        "custom_components.aqara_lanlink.async_setup_entry",
        AsyncMock(return_value=True),
    ) as setup_entry:
        yield setup_entry


@pytest.fixture
def no_lan_discovery() -> Generator[AsyncMock]:
    """Report no LAN devices to the device picker instead of browsing mDNS.

    The picker's activation candidates come from Home Assistant's zeroconf
    instance, which opens a multicast socket. Tests that exercise discovery
    patch discover_lan_devices themselves, which overrides this.
    """
    with patch(
        "custom_components.aqara_lanlink.config_flow.discover_lan_devices",
        AsyncMock(return_value=[]),
    ) as discover:
        yield discover
