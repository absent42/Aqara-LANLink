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
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .. import overrides_guard
from . import registry
from .models._loader import _apply_overrides, _apply_setting_overrides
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


@dataclass
class UserOverridesReport:
    """What the once-per-process user override pass did. Drives Repairs."""

    applied: list[str] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)
    unknown: list[str] = field(default_factory=list)
    modified: list[str] = field(default_factory=list)
    rescued: list[str] = field(default_factory=list)
    rescue_skipped: list[str] = field(default_factory=list)
    rescue_failed: list[str] = field(default_factory=list)


_LOCK = threading.Lock()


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
    # Compile and exec directly instead of spec.loader.exec_module: the
    # source loader would write a __pycache__ folder into the user's
    # overrides folder. Bytes keep coding cookies working; the path as
    # filename keeps tracebacks pointing at the user's file.
    code = compile(path.read_bytes(), str(path), "exec", dont_inherit=True)
    sys.modules[spec.name] = module
    try:
        exec(code, module.__dict__)  # noqa: S102 - user-owned config file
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


def apply_user_overrides(user_dir: Path) -> UserOverridesReport:
    """Apply every <pkg>.py in `user_dir` over the shipped registry indices.

    Each present file is recomputed from the shipped package data (TRAITS,
    SETTINGS, CAPABILITIES after the shipped overrides.py), so applying the
    same files twice gives the same result. A package whose file has been
    removed is not reset here: removing a file needs a Home Assistant
    restart. Files starting with "_" are ignored (helpers).

    Any exception from a user file, including SystemExit, skips that file
    only and is recorded in the report; KeyboardInterrupt and GeneratorExit
    propagate.
    """
    registry._ensure_discovered()
    report = UserOverridesReport()
    if not user_dir.is_dir():
        return report
    for path in sorted(user_dir.glob("*.py")):
        pkg = path.stem
        if pkg.startswith("_"):
            continue
        entry = registry._PACKAGES.get(pkg)
        if entry is None:
            _LOGGER.warning(
                "user overrides: %s does not match any model package; "
                "the file name must be a package name from the catalogue index",
                path,
            )
            report.unknown.append(path.name)
            continue
        mod, models = entry
        base_traits = dict(getattr(mod, "TRAITS", None) or {})
        base_settings = dict(getattr(mod, "SETTINGS", None) or {})
        try:
            ov = load_user_overrides_file(
                path,
                pkg=pkg,
                data_dir=Path(mod.__file__).parent,  # type: ignore[attr-defined]
                base_traits=base_traits,
                base_settings=base_settings,
            )
        except (KeyboardInterrupt, GeneratorExit):
            raise
        except BaseException as exc:  # noqa: BLE001 - user-authored code
            _LOGGER.warning("user overrides: skipped %s: %s", path, exc)
            report.errors[path.name] = f"{type(exc).__name__}: {exc}"
            continue
        traits = _apply_overrides(base_traits, ov.traits)
        settings = _apply_setting_overrides(base_settings, ov.settings)
        capabilities = {
            **dict(getattr(mod, "CAPABILITIES", None) or {}),
            **ov.capabilities,
        }
        registry._apply_user_package(
            models, traits, settings, capabilities, frozenset(ov.traits),
        )
        _LOGGER.info("user overrides: applied %s to %s", path, ", ".join(models))
        report.applied.append(path.name)
    return report


def ensure_user_overrides(
    config_dir: Path, integration_dir: Path,
) -> UserOverridesReport:
    """Rescue edited shipped files, then apply the user layer. Once per process.

    Blocking (file IO + module execution): call from an executor. Later
    calls return the cached report, so creating or editing a user file needs
    a Home Assistant restart, not just an integration reload.
    """
    with _LOCK:
        cached = registry._USER_OVERRIDES_REPORT
        if isinstance(cached, UserOverridesReport):
            return cached
        registry._ensure_discovered()
        user_dir = user_overrides_dir(config_dir)
        try:
            modified = overrides_guard.find_modified(integration_dir) or []
        except (OSError, ValueError) as exc:
            _LOGGER.warning(
                "user overrides: cannot check shipped overrides.py files "
                "for local edits: %s", exc,
            )
            modified = []
        try:
            rescue = overrides_guard.rescue_modified(
                integration_dir, modified, user_dir,
            )
        except (OSError, ValueError) as exc:
            _LOGGER.warning("user overrides: rescue copy failed: %s", exc)
            rescue = overrides_guard.RescueResult(failed=list(modified))
        if rescue.copied:
            _LOGGER.warning(
                "user overrides: %d edited shipped overrides.py file(s) copied "
                "to %s so updates do not lose them: %s",
                len(rescue.copied), user_dir, ", ".join(rescue.copied),
            )
        if rescue.failed:
            _LOGGER.warning(
                "user overrides: could not copy edited shipped overrides.py "
                "file(s) to %s: %s",
                user_dir, ", ".join(rescue.failed),
            )
        report = apply_user_overrides(user_dir)
        report.modified = modified
        report.rescued = rescue.copied
        report.rescue_skipped = rescue.already_present
        report.rescue_failed = rescue.failed
        registry._USER_OVERRIDES_REPORT = report
        return report
