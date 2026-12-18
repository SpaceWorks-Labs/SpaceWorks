"""Helpers for turning modules off in tests.

`uninstall_module` deliberately REFUSES to remove a module that another enabled module
declares a dependency on: disabling `membership` underneath an enabled `events` would
leave every registration surface mounted and refusing, which is the failure mode the
dependency was declared to prevent. A test that wants a membership-off makerspace
therefore has to remove the dependents too. This does that transitively so each test can
state its intent ("no membership") instead of hand-maintaining a dependency closure that
changes whenever the registry does.
"""

from apps.makerspaces.module_aliases import RETIRED_MODULE_ALIASES
from apps.makerspaces.module_install import uninstall_module
from apps.makerspaces.module_registry_helpers import dependents_of


# L17 (#97): the retired module keys are per-parent capabilities now.
RETIRED_KEYS = {"maintenance": ("machines.maintenance",), "procurement": ("machines.tobuy", "inventory.tobuy")}


def disable_module(makerspace, key, actor=None):
    """Uninstall `key`, uninstalling whatever depends on it first, deepest dependent first."""
    makerspace.refresh_from_db()
    if key in RETIRED_KEYS or "." in key:
        off = RETIRED_KEYS.get(key) or tuple(key.split("|"))
        makerspace.enabled_features = [k for k in makerspace.enabled_features if k not in off]
        makerspace.save(update_fields=["enabled_features"])
        return [key]
    if key in RETIRED_MODULE_ALIASES:
        # Decision 340b: `printing` is part of machine_service. Disabling it only drops a
        # stale stored key; the live module it reads as stays exactly as it was.
        makerspace.enabled_modules = [k for k in makerspace.enabled_modules if k != key]
        makerspace.save(update_fields=["enabled_modules"])
        return [key]
    enabled = set(makerspace.enabled_modules or [])
    if key not in enabled:
        return []
    removed = []
    for dependent in dependents_of(key, enabled - {key}):
        removed += disable_module(makerspace, dependent, actor=actor)
    # Everything uninstalled, deepest dependent first and `key` last, so a caller can put it all back.
    return [*removed, *uninstall_module(makerspace, key, actor=actor)]
