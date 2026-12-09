"""Tests for the local user override layer (/config/aqara_lanlink/overrides)."""
from __future__ import annotations

import sys
import textwrap
import types

import pytest

from custom_components.aqara_lanlink.device import registry
from custom_components.aqara_lanlink.device.traits import TraitSpec

_SYNTH_PREFIX = "custom_components.aqara_lanlink.device.models.synth_"


@pytest.fixture(autouse=True)
def _reset_registry():
    for key in list(sys.modules.keys()):
        if key.startswith(_SYNTH_PREFIX):
            del sys.modules[key]
    registry.reset_for_tests()
    yield
    for key in list(sys.modules.keys()):
        if key.startswith(_SYNTH_PREFIX):
            del sys.modules[key]
    registry.reset_for_tests()


def _synth_package(monkeypatch, tmp_path, subpkg_name: str, init_src: str) -> None:
    pkg_name = "custom_components.aqara_lanlink.device.models"
    path_str = str(tmp_path / "pkgs")
    existing = sys.modules.get(pkg_name)
    if existing is not None and getattr(existing, "_synth_test_pkg", False):
        if path_str not in existing.__path__:  # type: ignore[operator]
            existing.__path__.append(path_str)  # type: ignore[attr-defined]
    else:
        fake_pkg = types.ModuleType(pkg_name)
        fake_pkg.__path__ = [path_str]  # type: ignore[attr-defined]
        fake_pkg._synth_test_pkg = True  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, pkg_name, fake_pkg)
    subpkg_dir = tmp_path / "pkgs" / subpkg_name
    subpkg_dir.mkdir(parents=True, exist_ok=True)
    (subpkg_dir / "__init__.py").write_text(textwrap.dedent(init_src).strip())


_PLUG_SRC = """
    from custom_components.aqara_lanlink.device.traits import TraitSpec
    from custom_components.aqara_lanlink.device.settings import SettingSpec
    MODELS = ("lumi.test.p1", "lumi.test.p2")
    MANUFACTURER = "Aqara"
    DISPLAY_NAME = "Synth Plug"
    TRAITS = {
        "1.1.1": TraitSpec(id="1.1.1", name="Power", wire_path="1.1.1", data_type="bool"),
        "1.1.2": TraitSpec(id="1.1.2", name="Load", wire_path="1.1.2", data_type="number"),
    }
    SETTINGS = {"4.4.85": SettingSpec(rid="4.4.85", name="Lock", platform="switch")}
    CAPABILITIES = {}
"""


def test_registry_tracks_packages(monkeypatch, tmp_path):
    _synth_package(monkeypatch, tmp_path, "synth_plug", _PLUG_SRC)
    registry.get_device_class("anything")
    mod, models = registry._PACKAGES["synth_plug"]
    assert models == ("lumi.test.p1", "lumi.test.p2")
    assert mod.DISPLAY_NAME == "Synth Plug"


def test_set_model_traits_replaces_both_indices(monkeypatch, tmp_path):
    _synth_package(monkeypatch, tmp_path, "synth_plug", _PLUG_SRC)
    registry.get_device_class("anything")
    new = TraitSpec(id="1.1.1", name="Relay", wire_path="1.1.1", data_type="bool")
    registry._set_model_traits("lumi.test.p1", {"1.1.1": new})
    assert registry._TRAITS_BY_MODEL["lumi.test.p1"] == {"1.1.1": new}
    assert registry._TRAIT_INDEX[("lumi.test.p1", "1.1.1")] is new
    assert ("lumi.test.p1", "1.1.2") not in registry._TRAIT_INDEX
    # The sibling model is untouched.
    assert ("lumi.test.p2", "1.1.2") in registry._TRAIT_INDEX


def test_reset_clears_packages_and_report(monkeypatch, tmp_path):
    _synth_package(monkeypatch, tmp_path, "synth_plug", _PLUG_SRC)
    registry.get_device_class("anything")
    registry._USER_OVERRIDES_REPORT = object()
    registry.reset_for_tests()
    assert registry._PACKAGES == {}
    assert registry._USER_OVERRIDES_REPORT is None
