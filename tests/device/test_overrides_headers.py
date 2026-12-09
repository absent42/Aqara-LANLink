"""Shipped overrides.py headers must not invite edits on a live install.

HACS replaces custom_components/aqara_lanlink/ on every update, so a local
edit to a shipped overrides.py is silently lost. The header is the first
thing a user sees when they open the file.
"""
from __future__ import annotations

from pathlib import Path

import pytest

_MODELS = (
    Path(__file__).resolve().parents[2]
    / "custom_components" / "aqara_lanlink" / "device" / "models"
)
_FILES = sorted(_MODELS.glob("*/overrides.py"))


def test_there_are_override_files():
    assert len(_FILES) > 300


@pytest.mark.parametrize("path", _FILES, ids=lambda p: p.parent.name)
def test_header_warns_about_updates(path: Path):
    text = path.read_text()
    assert "Preserved across catalogue regen" not in text
    assert "Replaced on every integration update" in text.split('"""')[1]
