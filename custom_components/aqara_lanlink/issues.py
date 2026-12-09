"""Helpers shared by the code that raises this integration's repair issues."""
from __future__ import annotations

import inspect
from typing import Any

from homeassistant.helpers import issue_registry as ir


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
