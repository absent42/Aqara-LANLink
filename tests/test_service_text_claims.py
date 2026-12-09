"""User-facing text must not present scan/export output as PR-ready.

scan_device proposals carry guessed types and placeholder names, and the
export drops trait identity fields; nothing is wire-tested. Guard the
wording so the "ready to submit" claim does not creep back.
"""
from __future__ import annotations

from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_INTEGRATION = _ROOT / "custom_components" / "aqara_lanlink"
_FILES = [
    _INTEGRATION / "services.yaml",
    _INTEGRATION / "strings.json",
    _INTEGRATION / "translations" / "en.json",
    _INTEGRATION / "services" / "export_overlay.py",
    _ROOT / "README.md",
    _ROOT / "CONTRIBUTING.md",
    _ROOT / "docs" / "services.md",
    _ROOT / "docs" / "adding-device-support.md",
    _ROOT / "docs" / "overrides.md",
]
_BANNED = [
    "ready-to-submit",
    "PR-ready snippet",
    "ready to paste",
    "ready-to-paste",
    "with all required fields populated",
    "Export overlay for PR",
    "formatted for direct use",
    "in the overlay before exporting",
]


@pytest.mark.parametrize("path", _FILES, ids=lambda p: p.name)
def test_no_pr_ready_claims(path: Path):
    text = path.read_text()
    found = [phrase for phrase in _BANNED if phrase.lower() in text.lower()]
    assert not found, f"{path}: {found}"
