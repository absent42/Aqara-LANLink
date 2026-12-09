"""Every entity class opts in to in-place entity_id changes.

Mirrors Home Assistant 2026.11+'s ``_entity_class_requires_readd``: a
non-core class in the MRO that defines an add/remove hook is covered only
when it, or a subclass of it in the MRO, defines async_entity_id_changed.
Uncovered classes are removed and re-added on an entity_id change until
2027.11.
"""
from __future__ import annotations

import importlib
import inspect
import pkgutil

from homeassistant.helpers.entity import Entity

import custom_components.aqara_lanlink as integration

_ADD_REMOVE_METHODS = (
    "async_prepare_to_add_to_hass",
    "async_added_to_hass",
    "async_will_remove_from_hass",
)


def _requires_readd(entity_class: type) -> bool:
    mro = [
        cls for cls in entity_class.__mro__
        if not cls.__module__.startswith("homeassistant.")
    ]
    owners = [cls for cls in mro if "async_entity_id_changed" in cls.__dict__]
    return any(
        any(method in cls.__dict__ for method in _ADD_REMOVE_METHODS)
        and not any(issubclass(owner, cls) for owner in owners)
        for cls in mro
    )


def _integration_entity_classes() -> set[type]:
    classes: set[type] = set()
    for mod in pkgutil.walk_packages(integration.__path__, integration.__name__ + "."):
        module = importlib.import_module(mod.name)
        for _, obj in inspect.getmembers(module, inspect.isclass):
            if (
                issubclass(obj, Entity)
                and obj.__module__.startswith(integration.__name__)
            ):
                classes.add(obj)
    return classes


def test_no_entity_class_requires_remove_and_readd():
    classes = _integration_entity_classes()
    assert len(classes) > 10  # sanity: the walk found the platforms
    offenders = sorted(c.__qualname__ for c in classes if _requires_readd(c))
    assert offenders == []
