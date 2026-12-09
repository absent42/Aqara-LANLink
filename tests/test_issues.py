"""Repair issues are tied to their config entry where the core supports it."""
from __future__ import annotations

import inspect
from unittest.mock import MagicMock

from homeassistant.helpers import issue_registry as ir

from custom_components.aqara_lanlink import issues


def test_entry_kwargs_follow_core_signature():
    supported = "config_entry_id" in inspect.signature(
        ir.async_create_issue,
    ).parameters
    expected = {"config_entry_id": "E1"} if supported else {}
    assert issues.entry_issue_kwargs("E1") == expected


def test_entry_kwargs_when_core_supports_config_entry_id(monkeypatch):
    def _new_core_create_issue(hass, domain, issue_id, *, config_entry_id=None):
        """Shape of async_create_issue on 2026.11+."""

    monkeypatch.setattr(issues.ir, "async_create_issue", _new_core_create_issue)
    assert issues.entry_issue_kwargs("E1") == {"config_entry_id": "E1"}


def test_entry_kwargs_empty_on_older_core(monkeypatch):
    def _old_core_create_issue(hass, domain, issue_id, *, severity=None):
        """Shape of async_create_issue before 2026.11."""

    monkeypatch.setattr(issues.ir, "async_create_issue", _old_core_create_issue)
    assert issues.entry_issue_kwargs("E1") == {}


def _capture_issues(monkeypatch, target: str) -> list[dict]:
    created: list[dict] = []
    monkeypatch.setattr(
        target,
        lambda hass, domain, issue_id, **kw: created.append(
            {"issue_id": issue_id, **kw},
        ),
    )
    monkeypatch.setattr(issues, "_supports_config_entry_id", lambda: True)
    return created


def test_candidate_paths_issue_is_tied_to_entry(monkeypatch):
    from custom_components.aqara_lanlink import _register_candidate_paths_issue

    created = _capture_issues(
        monkeypatch, "custom_components.aqara_lanlink.ir.async_create_issue",
    )
    monkeypatch.setattr(
        "custom_components.aqara_lanlink.dr.async_get",
        lambda hass: MagicMock(spec=["async_get_device"], **{
            "async_get_device.return_value": None,
        }),
    )
    cache = MagicMock()
    cache.new_paths_by_device.return_value = [
        {"did": "lumi1.A", "model": "lumi.x", "paths": {"1.2.3"}},
    ]
    cache.new_paths_count.return_value = 1

    _register_candidate_paths_issue(MagicMock(), "E1", cache)

    assert created[0]["config_entry_id"] == "E1"


def test_scan_failure_issue_is_tied_to_entry(monkeypatch):
    from custom_components.aqara_lanlink.services import scan_device

    created = _capture_issues(
        monkeypatch,
        "custom_components.aqara_lanlink.services.scan_device.ir.async_create_issue",
    )
    scan_device._create_failure_issue(MagicMock(), "E1", "dev1", "lumi1.A", "boom")

    assert created[0]["issue_id"] == "scan_failure_E1_dev1"
    assert created[0]["config_entry_id"] == "E1"
