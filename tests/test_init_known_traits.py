"""Subscribe/seed traits and the known-paths gate honour the user layer.

A wire path a local user override file hides (OVERRIDES[wp] = None) must not
be subscribed or seeded even when the scan overlay has it, but it must stay
"known" so its reports do not raise a new-capabilities Repair.
"""
from __future__ import annotations

from datetime import datetime, timezone

from custom_components.aqara_lanlink import _known_traits_and_paths
from custom_components.aqara_lanlink.device import catalog
from custom_components.aqara_lanlink.device.overlay import Overlay
from custom_components.aqara_lanlink.device.traits import TraitSpec


def _spec(wp: str) -> TraitSpec:
    return TraitSpec(id=wp, wire_path=wp, name=wp, data_type="bool")


def test_user_hidden_overlay_path_not_subscribed_but_known(monkeypatch):
    model = "lumi.test.known"
    monkeypatch.setattr(catalog, "all_traits_for_model", lambda m: {"1.1.1": _spec("1.1.1")})
    monkeypatch.setattr(catalog, "dropped_paths_for_model", lambda m: frozenset({"9.9.9"}))
    monkeypatch.setattr(catalog, "user_override_paths", lambda m: frozenset({"2.2.2"}))
    overlay = Overlay()
    for wp in ("2.2.2", "3.3.3"):
        overlay.set_trait(model=model, pid=wp, spec=_spec(wp),
                          discovered_from="cloud_scan",
                          discovered_at=datetime.now(timezone.utc))

    traits, known = _known_traits_and_paths(model, overlay)

    assert set(traits) == {"1.1.1", "3.3.3"}  # 2.2.2 hidden by the user file
    assert known == frozenset({"1.1.1", "3.3.3", "9.9.9", "2.2.2"})
