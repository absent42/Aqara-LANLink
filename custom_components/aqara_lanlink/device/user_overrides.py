"""Local user override layer: /config/aqara_lanlink/overrides/<pkg>.py.

Files under custom_components/aqara_lanlink/ are replaced on every
integration update, so user corrections live in the Home Assistant config
directory instead. Each file uses the same contract as a shipped
overrides.py (OVERRIDES, SETTINGS_OVERRIDES, CAPABILITIES) and is applied
on top of the shipped catalogue once per process, after registry discovery.

Precedence: data.json < shipped overrides.py < scan overlay < this layer.
The overlay is merged later (build_descriptors), so it skips overlay entries
at wire paths a user file mentions (catalog.user_override_paths).

A file that fails to load or validate is skipped as a whole and reported;
it never blocks setup. No Home Assistant imports here: the HA glue
(executor hop, Repairs issues) lives in overrides_setup.py.
"""
from __future__ import annotations

import importlib.util
import logging
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .settings import SettingSpec
from .traits import TraitSpec

_LOGGER = logging.getLogger(__name__)

USER_OVERRIDES_SUBDIR = ("aqara_lanlink", "overrides")
KNOWN_CAPABILITIES = frozenset({"ptz"})


class UserOverridesError(ValueError):
    """A user override file has the wrong shape."""


@dataclass(frozen=True)
class UserOverrides:
    """Validated contents of one user override file."""

    traits: dict[str, TraitSpec | None]
    settings: dict[str, SettingSpec | None]
    capabilities: dict[str, frozenset[str]]


def user_overrides_dir(config_dir: Path) -> Path:
    return config_dir.joinpath(*USER_OVERRIDES_SUBDIR)


def load_user_overrides_file(
    path: Path,
    *,
    pkg: str,
    data_dir: Path,
    base_traits: Mapping[str, TraitSpec],
    base_settings: Mapping[str, SettingSpec],
) -> UserOverrides:
    """Execute one user file and return its validated dicts.

    Names injected before execution, so a file needs no imports:
    TraitSpec, SettingSpec, BASE_TRAITS / BASE_SETTINGS (the shipped specs
    for this package, after the shipped overrides.py), and DATA_DIR (the
    shipped package directory, for files that read data.json).

    Raises UserOverridesError for a wrong shape; any exception raised by the
    file's own code propagates to the caller.
    """
    spec = importlib.util.spec_from_file_location(
        f"_aqara_user_overrides_{pkg}", path,
    )
    if spec is None or spec.loader is None:
        raise UserOverridesError("cannot load file")
    module = importlib.util.module_from_spec(spec)
    module.__dict__.update(
        TraitSpec=TraitSpec,
        SettingSpec=SettingSpec,
        BASE_TRAITS=dict(base_traits),
        BASE_SETTINGS=dict(base_settings),
        DATA_DIR=data_dir,
    )
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(spec.name, None)
    return UserOverrides(
        traits=_validated_traits(getattr(module, "OVERRIDES", None)),
        settings=_validated_settings(getattr(module, "SETTINGS_OVERRIDES", None)),
        capabilities=_validated_capabilities(getattr(module, "CAPABILITIES", None)),
    )


def _require_dict(raw: Any, name: str) -> dict:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise UserOverridesError(f"{name} must be a dict")
    for key in raw:
        if not isinstance(key, str):
            raise UserOverridesError(f"{name} keys must be strings, got {key!r}")
    return dict(raw)


def _validated_traits(raw: Any) -> dict[str, TraitSpec | None]:
    out = _require_dict(raw, "OVERRIDES")
    for key, value in out.items():
        if value is not None and not isinstance(value, TraitSpec):
            raise UserOverridesError(
                f"OVERRIDES[{key!r}] must be a TraitSpec or None",
            )
    return out


def _validated_settings(raw: Any) -> dict[str, SettingSpec | None]:
    out = _require_dict(raw, "SETTINGS_OVERRIDES")
    for key, value in out.items():
        if value is None:
            continue
        if not isinstance(value, SettingSpec):
            raise UserOverridesError(
                f"SETTINGS_OVERRIDES[{key!r}] must be a SettingSpec or None",
            )
        if value.rid != key:
            raise UserOverridesError(
                f"SETTINGS_OVERRIDES: rid {value.rid!r} does not match key {key!r}",
            )
    return out


def _validated_capabilities(raw: Any) -> dict[str, frozenset[str]]:
    out: dict[str, frozenset[str]] = {}
    for key, value in _require_dict(raw, "CAPABILITIES").items():
        if key not in KNOWN_CAPABILITIES:
            raise UserOverridesError(f"CAPABILITIES: unknown capability {key!r}")
        if not isinstance(value, (list, tuple, set, frozenset)) or not all(
            isinstance(v, str) for v in value
        ):
            raise UserOverridesError(
                f"CAPABILITIES[{key!r}] must be a list or set of strings",
            )
        out[key] = frozenset(value)
    return out
