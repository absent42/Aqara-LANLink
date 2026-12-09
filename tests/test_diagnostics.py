"""Tests for the integration's diagnostics export."""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock
from types import SimpleNamespace

import pytest

from custom_components.aqara_lanlink.device.overlay import Overlay
from custom_components.aqara_lanlink.device.traits import TraitSpec
from custom_components.aqara_lanlink.diagnostics import (
    async_get_config_entry_diagnostics,
    async_get_device_diagnostics,
)


def _make_entry(overlay: Overlay, candidate_paths: dict[str, list[str]]):
    coord = SimpleNamespace(
        observed_path_cache=SimpleNamespace(
            new_paths_by_model=lambda: candidate_paths,
            get_paths=lambda model: frozenset(candidate_paths.get(model, ())),
            models=lambda: list(candidate_paths.keys()),
        ),
    )
    return SimpleNamespace(
        entry_id="e1",
        runtime_data=SimpleNamespace(
            hub=coord, overlay=overlay,
        ),
    )


async def test_config_entry_diagnostics_dumps_overlay_and_counts(hass):
    overlay = Overlay()
    overlay.set_trait(
        model="lumi.test", pid="0.1.85",
        spec=TraitSpec(id="0.1.85", name="Temp", data_type="number", platform="sensor"),
        discovered_from="cloud_scan",
        discovered_at=datetime(2026, 5, 23, tzinfo=timezone.utc),
    )
    entry = _make_entry(overlay, candidate_paths={"lumi.test": ["9.9.99999"]})
    out = await async_get_config_entry_diagnostics(hass, entry)
    assert "overlay" in out
    assert "lumi.test" in out["overlay"]
    assert out["overlay"]["lumi.test"]["0.1.85"]["name"] == "Temp"
    assert "model_summaries" in out
    assert "lumi.test" in out["model_summaries"]
    assert out["model_summaries"]["lumi.test"]["overlay_traits"] == 1
    assert "candidate_paths" in out
    assert "9.9.99999" in out["candidate_paths"]["lumi.test"]


async def test_diagnostics_includes_tunnel_health(hass, monkeypatch):
    coord = SimpleNamespace(
        connected=True,
        did="lumi1.HUB",
        lanlink_topology_dids=frozenset({"lumi1.HUB", "lumi3.cam"}),
        seconds_since_last_report=lambda: 12.5,
        has_received_report=True,
        observed_path_cache=SimpleNamespace(
            new_paths_by_model=lambda: {},
            get_paths=lambda m: frozenset(),
            models=lambda: [],
        ),
    )
    runtime = SimpleNamespace(
        hub=coord, overlay=Overlay(),
        host_kind="hub", rearm_in_flight=False,
        last_rearm_at=1000.0, silence_rearm_interval=600.0,
        subscription_targets=[("d", "t", "did", "model")], cloud_region="EU",
    )
    monkeypatch.setattr(
        "custom_components.aqara_lanlink.diagnostics.monotonic", lambda: 1042.0,
    )
    entry = SimpleNamespace(entry_id="e1", runtime_data=runtime)
    out = await async_get_config_entry_diagnostics(hass, entry)
    assert "tunnel" in out
    t = out["tunnel"]
    assert t["connected"] is True
    assert t["host_kind"] == "hub"
    assert t["topology_did_count"] == 2
    assert t["seconds_since_last_report"] == 12.5
    assert t["has_received_report"] is True
    assert t["seconds_since_last_rearm"] == 42.0
    assert t["silence_rearm_interval"] == 600.0
    assert "watchdog_last_rearm" not in t
    assert t["subscription_target_count"] == 1
    assert t["region"] == "EU"


async def test_config_entry_diagnostics_redacts_topology_dids(hass):
    """The diagnostics output is run through async_redact_data, so the
    device-identifier list is redacted while its count is preserved."""
    from homeassistant.components.diagnostics import REDACTED

    coord = SimpleNamespace(
        connected=True,
        did="lumi1.HUB",
        lanlink_topology_dids=frozenset({"lumi1.HUB", "lumi3.cam"}),
        seconds_since_last_report=lambda: 1.0,
        observed_path_cache=SimpleNamespace(
            new_paths_by_model=lambda: {},
            get_paths=lambda m: frozenset(),
            models=lambda: [],
        ),
    )
    runtime = SimpleNamespace(
        hub=coord, overlay=Overlay(),
        host_kind="hub", rearm_in_flight=False,
        subscription_targets=[], cloud_region="EU",
    )
    entry = SimpleNamespace(entry_id="e1", runtime_data=runtime)
    out = await async_get_config_entry_diagnostics(hass, entry)
    assert out["tunnel"]["topology_dids"] == REDACTED
    assert out["tunnel"]["topology_did_count"] == 2


def test_to_redact_covers_credential_keys():
    from custom_components.aqara_lanlink.const import (
        CONF_AQARA_ACCOUNT,
        CONF_AQARA_PASSWORD,
        CONF_AQARA_TOKEN,
        CONF_AQARA_USER_ID,
        CONF_PHONE_ID,
    )
    from custom_components.aqara_lanlink.diagnostics import TO_REDACT

    required = {
        CONF_AQARA_TOKEN,
        CONF_AQARA_USER_ID,
        CONF_AQARA_ACCOUNT,
        CONF_AQARA_PASSWORD,
        CONF_PHONE_ID,
        "rtsp_username",
        "rtsp_password",
    }
    assert required <= TO_REDACT


async def test_diagnostics_does_not_import_learned_path_cache():
    """The diagnostics module must not import path_cache or
    LearnedPathCache (deleted in Task 10)."""
    import custom_components.aqara_lanlink.diagnostics as diag_mod
    assert "LearnedPathCache" not in dir(diag_mod)
    assert "path_cache" not in dir(diag_mod)


def test_issue_keys_to_redact_cover_identifying_issue_fields():
    """Repair issue placeholders/data carrying device ids or names are
    redacted when diagnostics include the issues (HA 2027.1+)."""
    from custom_components.aqara_lanlink.diagnostics import ISSUE_KEYS_TO_REDACT

    assert isinstance(ISSUE_KEYS_TO_REDACT, set)
    assert {"did", "details"} <= ISSUE_KEYS_TO_REDACT



async def test_downloaded_diagnostics_issues_carry_no_did(hass, hass_client):
    """Core exports this integration's repair issues in diagnostics, with
    their ids unredacted. No exported issue may carry an Aqara did."""
    from unittest.mock import patch

    from homeassistant.helpers import issue_registry as ir
    from homeassistant.setup import async_setup_component
    from pytest_homeassistant_custom_component.common import MockConfigEntry
    from pytest_homeassistant_custom_component.components.diagnostics import (
        _get_diagnostics_for_config_entry,
    )

    from custom_components.aqara_lanlink import _register_candidate_paths_issue
    from custom_components.aqara_lanlink.const import DOMAIN
    from custom_components.aqara_lanlink.services.scan_device import (
        _create_failure_issue,
    )

    did = "lumi.54ef44100012abcd"
    device_id = "0123456789abcdef0123456789abcdef"
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    hass.config.components.add(DOMAIN)
    assert await async_setup_component(hass, "repairs", {})

    _create_failure_issue(hass, entry.entry_id, device_id, did, "query failed")
    cache = SimpleNamespace(
        new_paths_by_device=lambda: [
            {"did": did, "model": "lumi.test", "paths": ["9.9.99999"]}
        ],
        new_paths_count=lambda: 1,
    )
    _register_candidate_paths_issue(hass, entry.entry_id, cache)
    assert len(ir.async_get(hass).issues) == 2

    with patch(
        "custom_components.aqara_lanlink.diagnostics."
        "async_get_config_entry_diagnostics",
        return_value={},
    ):
        payload = await _get_diagnostics_for_config_entry(hass, hass_client, entry)

    if "issues" not in payload:
        pytest.skip("this core does not export repair issues in diagnostics")
    exported = {issue["issue_id"] for issue in payload["issues"]}
    assert f"scan_failure_{entry.entry_id}_{device_id}" in exported
    assert f"candidate_paths_{entry.entry_id}" in exported
    assert did not in str(payload["issues"])


async def test_legacy_scan_issue_ids_with_did_are_removed(hass):
    """Scan issues keyed on the did by earlier releases are deleted; ones
    keyed on a device id, and other entries' issues, are kept."""
    from homeassistant.helpers import issue_registry as ir

    from custom_components.aqara_lanlink.const import DOMAIN
    from custom_components.aqara_lanlink.issues import (
        async_remove_legacy_scan_issues,
    )

    device_id = "0123456789abcdef0123456789abcdef"
    ids = [
        "scan_review_E1_lumi1.54ef44100012abcd",
        "scan_failure_E1_lumi.54ef44100012abcd",
        f"scan_review_E1_{device_id}",
        f"scan_failure_E1_{device_id}",
        "scan_review_E2_lumi1.54ef44100012abcd",
        "candidate_paths_E1",
    ]
    for issue_id in ids:
        ir.async_create_issue(
            hass, DOMAIN, issue_id, is_fixable=False, is_persistent=False,
            severity=ir.IssueSeverity.WARNING, translation_key="scan_failure",
        )

    async_remove_legacy_scan_issues(hass, "E1")

    remaining = {issue_id for _, issue_id in ir.async_get(hass).issues}
    assert remaining == set(ids[2:])
