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


import json
from pathlib import Path

from custom_components.aqara_lanlink.device import user_overrides as uo
from custom_components.aqara_lanlink.device.settings import SettingSpec

_BASE = {"1.1.1": TraitSpec(id="1.1.1", name="Power", wire_path="1.1.1", data_type="bool")}
_BASE_SETTINGS = {"4.4.85": SettingSpec(rid="4.4.85", name="Lock", platform="switch")}


def _load(tmp_path: Path, src: str) -> uo.UserOverrides:
    path = tmp_path / "synth_plug.py"
    path.write_text(textwrap.dedent(src))
    return uo.load_user_overrides_file(
        path, pkg="synth_plug", data_dir=tmp_path,
        base_traits=_BASE, base_settings=_BASE_SETTINGS,
    )


def test_load_uses_injected_names_without_imports(tmp_path):
    ov = _load(tmp_path, """
        from dataclasses import replace
        OVERRIDES = {"1.1.1": replace(BASE_TRAITS["1.1.1"], name="Relay"), "9.9.9": None}
        SETTINGS_OVERRIDES = {"4.4.85": replace(BASE_SETTINGS["4.4.85"], name="Child lock")}
        CAPABILITIES = {"ptz": ["pan_tilt", "zoom"]}
    """)
    assert ov.traits["1.1.1"].name == "Relay"
    assert ov.traits["9.9.9"] is None
    assert ov.settings["4.4.85"].name == "Child lock"
    assert ov.capabilities == {"ptz": frozenset({"pan_tilt", "zoom"})}


def test_load_data_dir_points_at_shipped_package(tmp_path):
    (tmp_path / "data.json").write_text(json.dumps({"traits": {"1.1.1": {"name": "X"}}}))
    ov = _load(tmp_path, """
        import json
        _raw = json.loads((DATA_DIR / "data.json").read_text())["traits"]
        OVERRIDES = {"1.1.1": TraitSpec(id="1.1.1", name=_raw["1.1.1"]["name"], data_type="bool")}
    """)
    assert ov.traits["1.1.1"].name == "X"


def test_missing_dicts_mean_no_changes(tmp_path):
    ov = _load(tmp_path, "X = 1\n")
    assert (ov.traits, ov.settings, ov.capabilities) == ({}, {}, {})


@pytest.mark.parametrize("src, message", [
    ("OVERRIDES = []", "OVERRIDES must be a dict"),
    ("OVERRIDES = {'1.1.1': 'x'}", "must be a TraitSpec or None"),
    ("SETTINGS_OVERRIDES = {'4.4.85': SettingSpec(rid='4.4.86', name='L', platform='switch')}",
     "rid '4.4.86' does not match key '4.4.85'"),
    ("CAPABILITIES = {'pzt': ['zoom']}", "unknown capability 'pzt'"),
    ("CAPABILITIES = {'ptz': 'zoom'}", "must be a list or set of strings"),
    ("CAPABILITIES = {'ptz': 5}", "must be a list or set of strings"),
])
def test_invalid_files_raise(tmp_path, src, message):
    with pytest.raises(uo.UserOverridesError, match=message):
        _load(tmp_path, src)
