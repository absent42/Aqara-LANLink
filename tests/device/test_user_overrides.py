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


from custom_components.aqara_lanlink import overrides_guard
from custom_components.aqara_lanlink.device import catalog


def _user_file(tmp_path: Path, name: str, src: str) -> Path:
    d = tmp_path / "config" / "aqara_lanlink" / "overrides"
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(textwrap.dedent(src))
    return d


def test_apply_replaces_drops_and_merges(monkeypatch, tmp_path):
    _synth_package(monkeypatch, tmp_path, "synth_plug", _PLUG_SRC)
    user_dir = _user_file(tmp_path, "synth_plug.py", """
        from dataclasses import replace
        OVERRIDES = {"1.1.1": replace(BASE_TRAITS["1.1.1"], name="Relay"), "1.1.2": None}
        SETTINGS_OVERRIDES = {"4.4.85": None}
        CAPABILITIES = {"ptz": ["zoom"]}
    """)
    report = uo.apply_user_overrides(user_dir)
    assert report.applied == ["synth_plug.py"]
    for model in ("lumi.test.p1", "lumi.test.p2"):
        traits = catalog.all_traits_for_model(model)
        assert traits["1.1.1"].name == "Relay"
        assert "1.1.2" not in traits
        assert catalog.settings_for_model(model) == {}
        assert catalog.ptz_features_for_model(model) == frozenset({"zoom"})


def test_apply_is_idempotent(monkeypatch, tmp_path):
    _synth_package(monkeypatch, tmp_path, "synth_plug", _PLUG_SRC)
    user_dir = _user_file(tmp_path, "synth_plug.py",
                          'OVERRIDES = {"1.1.2": None}\n')
    uo.apply_user_overrides(user_dir)
    uo.apply_user_overrides(user_dir)
    assert set(catalog.all_traits_for_model("lumi.test.p1")) == {"1.1.1"}


def test_apply_reports_broken_and_unknown_files(monkeypatch, tmp_path):
    _synth_package(monkeypatch, tmp_path, "synth_plug", _PLUG_SRC)
    user_dir = _user_file(tmp_path, "synth_plug.py", "raise RuntimeError('boom')\n")
    _user_file(tmp_path, "nope_pkg.py", "OVERRIDES = {}\n")
    _user_file(tmp_path, "_helper.py", "X = 1\n")
    report = uo.apply_user_overrides(user_dir)
    assert report.applied == []
    assert report.errors == {"synth_plug.py": "RuntimeError: boom"}
    assert report.unknown == ["nope_pkg.py"]
    # A broken file leaves the shipped data in place.
    assert set(catalog.all_traits_for_model("lumi.test.p1")) == {"1.1.1", "1.1.2"}


def test_apply_without_folder_is_a_no_op(monkeypatch, tmp_path):
    _synth_package(monkeypatch, tmp_path, "synth_plug", _PLUG_SRC)
    report = uo.apply_user_overrides(tmp_path / "missing")
    assert (report.applied, report.errors, report.unknown) == ([], {}, [])


def test_ensure_runs_once_and_rescues(monkeypatch, tmp_path):
    _synth_package(monkeypatch, tmp_path, "synth_plug", _PLUG_SRC)
    integration = tmp_path / "integration"
    shipped = integration / "device" / "models" / "synth_plug"
    shipped.mkdir(parents=True)
    (shipped / "overrides.py").write_text("OVERRIDES = {}\n")
    overrides_guard.write_manifest(integration)
    (shipped / "overrides.py").write_text('OVERRIDES = {"1.1.2": None}\n')

    config = tmp_path / "config"
    report = uo.ensure_user_overrides(config, integration)
    assert report.modified == ["synth_plug"]
    assert report.rescued == ["synth_plug"]
    assert report.applied == ["synth_plug.py"]
    assert (uo.user_overrides_dir(config) / "synth_plug.py").exists()
    assert "1.1.2" not in catalog.all_traits_for_model("lumi.test.p1")
    # Second call returns the cached report without re-running.
    assert uo.ensure_user_overrides(config, integration) is report


def test_real_package_override(tmp_path):
    """End to end against a real shipped package (plug_aeu002)."""
    registry.reset_for_tests()
    registry.get_device_class("anything")
    mod, models = registry._PACKAGES["plug_aeu002"]
    wire_path = next(iter(mod.TRAITS))
    user_dir = _user_file(tmp_path, "plug_aeu002.py",
                          f'OVERRIDES = {{"{wire_path}": None}}\n')
    report = uo.apply_user_overrides(user_dir)
    assert report.applied == ["plug_aeu002.py"]
    for model in models:
        assert wire_path not in catalog.all_traits_for_model(model)


def test_user_override_paths_recorded(monkeypatch, tmp_path):
    _synth_package(monkeypatch, tmp_path, "synth_plug", _PLUG_SRC)
    user_dir = _user_file(tmp_path, "synth_plug.py",
                          'OVERRIDES = {"1.1.2": None, "7.7.7": None}\n')
    uo.apply_user_overrides(user_dir)
    assert catalog.user_override_paths("lumi.test.p1") == frozenset({"1.1.2", "7.7.7"})
    assert catalog.user_override_paths("lumi.unknown") == frozenset()


def test_package_for_model(monkeypatch, tmp_path):
    _synth_package(monkeypatch, tmp_path, "synth_plug", _PLUG_SRC)
    assert catalog.package_for_model("lumi.test.p2") == "synth_plug"
    assert catalog.package_for_model("lumi.unknown") is None
