"""Helpers shared by the code that raises this integration's repair issues."""
from __future__ import annotations

import inspect
import re
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN

# Home Assistant device registry ids are 32 lowercase hex characters.
_DEVICE_ID_RE = re.compile(r"[0-9a-f]{32}")
_SCAN_ISSUE_PREFIXES = ("scan_review_", "scan_failure_")


def _supports_config_entry_id() -> bool:
    """True when the core's async_create_issue takes ``config_entry_id``
    (added in 2026.11). Checked per call: issues are rare and the check is
    cheap, and it keeps tests that replace async_create_issue predictable."""
    try:
        params = inspect.signature(ir.async_create_issue).parameters
    except (TypeError, ValueError):
        return False
    return "config_entry_id" in params


def entry_issue_kwargs(entry_id: str) -> dict[str, Any]:
    """Extra ``async_create_issue`` kwargs that tie an issue to its entry.

    On cores that support it, Home Assistant then deletes the issue when the
    config entry is removed instead of leaving it behind. Older cores reject
    the argument, so it is only passed where it exists.
    """
    return {"config_entry_id": entry_id} if _supports_config_entry_id() else {}


def scan_review_issue_id(entry_id: str, device_id: str) -> str:
    """Issue id of the scan_device review-and-select issue for a device.

    Keyed on the Home Assistant device id, not the Aqara did: diagnostics
    export issue ids unredacted, and the did identifies the hardware.
    """
    return f"scan_review_{entry_id}_{device_id}"


def scan_failure_issue_id(entry_id: str, device_id: str) -> str:
    """Issue id of the scan_device failure issue for a device."""
    return f"scan_failure_{entry_id}_{device_id}"


@callback
def async_remove_legacy_scan_issues(hass: HomeAssistant, entry_id: str) -> None:
    """Delete scan issues whose id still carries an Aqara did.

    Releases up to 0.5.3 keyed scan_review and scan_failure issues on the
    did. The registry keeps non-persistent issues across restarts, so those
    ids would otherwise stay in diagnostics exports.
    """
    registry = ir.async_get(hass)
    stale = []
    for domain, issue_id in registry.issues:
        if domain != DOMAIN:
            continue
        for prefix in _SCAN_ISSUE_PREFIXES:
            head = f"{prefix}{entry_id}_"
            if issue_id.startswith(head) and not _DEVICE_ID_RE.fullmatch(
                issue_id[len(head):]
            ):
                stale.append(issue_id)
    for issue_id in stale:
        ir.async_delete_issue(hass, DOMAIN, issue_id)
