"""Install / uninstall / list service for per-makerspace modules.

The single code path behind the management commands. Every mutation locks the
makerspace row, validates through `validate_capabilities` (so the registry's
dependency rules and the core-module requirement are enforced exactly once) and
writes an audit entry.

Uninstalling only clears the capability key -- it never deletes data. The rows
stay, their surfaces stop being served, and reinstalling restores them. That is
what makes uninstall safe enough to not need a destructive-confirmation prompt.
"""

from django.db import transaction
from django.utils.translation import gettext

from apps.core.lock_order import lock_makerspace
from apps.audit import services as audit
from apps.makerspaces.capabilities import prune_features, validate_capabilities
from apps.makerspaces.capability_audit import switch_context
from apps.makerspaces.module_aliases import RETIRED_MODULE_ALIASES, canonical_module_key, canonical_module_keys
from apps.makerspaces.module_profiles import MINIMAL, profile_features, profile_modules
from apps.makerspaces.request_access import effective_policy
from apps.makerspaces.module_registry import (
    BY_KEY,
    MODULES,
    core_module_keys,
    dependents_of,
    module_available,
    with_dependencies,
)
from config.locale_resolution import display


class ModuleInstallError(Exception):
    """A module install/uninstall the caller asked for cannot be performed."""


def replace_modules(makerspace, modules, actor=None, *, keep_stored=False):
    """Apply an explicitly reviewed complete set through the same uninstall guards.

    `keep_stored` (space packs) lets a key the space already stores stay even when this deployment does not
    ship it; none can be added.
    """
    modules = canonical_module_keys(modules)
    with transaction.atomic():
        locked = lock_makerspace(makerspace.pk, role="write", no_key=True)
        added = set(modules) - set(canonical_module_keys(locked.enabled_modules) if keep_stored else ())
        if any(key not in BY_KEY or not module_available(key) for key in modules if key in added):  # caller order
            raise ModuleInstallError(gettext("Unknown or unavailable module."))
        _apply(locked, set(modules), actor)
    makerspace.refresh_from_db()


def module_status(makerspace):
    """Every registered module with its state for this makerspace."""
    enabled = set(canonical_module_keys(makerspace.enabled_modules))
    core = core_module_keys()
    return [
        {
            "key": definition.key,
            "label": display(definition.label),
            "description": display(definition.description),
            "installed": definition.key in enabled or definition.key in core,
            "core": definition.key in core,
            # False when the owning app is tombstoned. Reported separately from
            # `installed` so a retained-but-unshipped key reads as what it is,
            # rather than looking like the operator never enabled it.
            "available": module_available(definition.key),
            "requires": list(definition.requires_modules),
        }
        for definition in MODULES
    ]


def install_module(makerspace, key, actor=None):
    """Enable `key` and anything it requires. Returns the keys newly added.

    A retired key installs the module it was folded into (`printing` -> `machine_service`).
    """
    key = canonical_module_key(key)
    if key not in BY_KEY:
        raise ModuleInstallError(gettext("Unknown module {key!r}.").format(key=key))
    # Refused rather than silently accepted: installing a module this deployment does
    # not ship would write the key, report success and change nothing an operator can
    # see. Includes the dependency closure, since pulling in an unavailable
    # requirement produces the same dead capability one step removed.
    unavailable = sorted(k for k in with_dependencies({key}) if not module_available(k))
    if unavailable:
        raise ModuleInstallError(
            gettext("{modules} is not shipped by this deployment "
                    "(TOMBSTONED_APPS). Enabling it would have no effect.").format(modules=", ".join(unavailable))
        )
    from apps.managed_hosting.enforcement import disallowed_modules
    blocked = disallowed_modules(makerspace, with_dependencies({key}))  # #187A; [] with plans off
    if blocked:
        raise ModuleInstallError(
            gettext("{modules} is not included in this space's hosting plan. "
                    "Ask the platform operator to change the plan.").format(modules=", ".join(blocked))
        )
    with transaction.atomic():
        locked = lock_makerspace(makerspace.pk, role="write", no_key=True)
        before = set(locked.enabled_modules or [])
        added = sorted(with_dependencies({key}) - before)
        if not added:
            return []
        _apply(locked, before | set(added), actor, add_features=_tracking_defaults(added))
    makerspace.refresh_from_db(fields=["enabled_modules"])
    return added


def _tracking_defaults(modules):
    """#184 / G9: a module installed now comes with its default-on `charges.<domain>` key.

    The key may have been pruned while its module was off (any capability save drops a
    feature whose parent is missing), and money owed is tracked by default (#84). Only the
    charge-tracking family is re-added: every other switch keeps the operator's choice.
    """
    from apps.makerspaces.capabilities import FEATURES

    return sorted(key for key, definition in FEATURES.items()
                  if key.startswith("charges.") and definition.default_enabled
                  and definition.parent_module in set(modules))


def _uninstall_target(makerspace, key):
    if key in RETIRED_MODULE_ALIASES:
        raise ModuleInstallError(
            gettext("{key} is no longer a separate module; it is part of {replacement}. "
                    "Uninstall {replacement} to switch it off.").format(key=key, replacement=RETIRED_MODULE_ALIASES[key])
        )
    if key not in BY_KEY:
        raise ModuleInstallError(gettext("Unknown module {key!r}.").format(key=key))
    if key in core_module_keys():
        raise ModuleInstallError(
            gettext("{key} is a core module and cannot be uninstalled.").format(key=key)
        )
    before = set(makerspace.enabled_modules or [])
    if key not in canonical_module_keys(before):
        return None
    aliases = {alias for alias, live in RETIRED_MODULE_ALIASES.items() if live == key}
    remaining = before - {key} - aliases
    blockers = dependents_of(key, set(canonical_module_keys(remaining)))
    if blockers:
        raise ModuleInstallError(
            gettext("{key} is required by {blockers}. Uninstall those first.").format(
                key=key, blockers=", ".join(blockers))
        )
    return remaining


def uninstall_precheck(makerspace, key, actor=None):
    """Run the uninstall guards without changing modules or features."""
    modules = _uninstall_target(makerspace, key)
    if modules is None:
        return {"installed": False, "features_removed": []}
    _, _, dropped = _validate_change(makerspace, modules)
    return {"installed": True, "features_removed": dropped}


def uninstall_module(makerspace, key, actor=None):
    """Disable a module after recomputing its uninstall plan under lock."""
    with transaction.atomic():
        locked = lock_makerspace(makerspace.pk, role="write", no_key=True)
        modules = _uninstall_target(locked, key)
        if modules is None:
            return []
        _apply(locked, modules, actor)
    makerspace.refresh_from_db(fields=["enabled_modules"])
    return [key]


def apply_profile(makerspace, profile, actor=None):
    """Replace the module set with a named profile. Returns the resulting keys."""
    # A profile is a convenience list, not a demand: silently skipping what this
    # deployment does not ship is right here, where refusing would make the setup
    # wizard unusable on a tombstoned build.
    keys = {key for key in profile_modules(profile) if module_available(key)}
    with transaction.atomic():
        locked = lock_makerspace(makerspace.pk, role="write", no_key=True)
        # Unknown legacy keys are preserved: `_canonical_modules` keeps them and a
        # profile must not silently strip a capability the registry has not learned yet.
        unknown = {key for key in (locked.enabled_modules or []) if key not in BY_KEY}
        # `public_inventory` is core, so the module cannot express "private makerspace".
        # Catalogue and public site switches are independent; minimal disables both.
        if profile == MINIMAL:
            before_publication = {"site": locked.public_site_enabled, "catalogue": locked.public_inventory_enabled}
            locked.public_inventory_enabled = False
            locked.public_site_enabled = False
            locked.save(update_fields=["public_inventory_enabled", "public_site_enabled"])
            if any(before_publication.values()):
                audit.record(actor, "makerspace.publication_changed", makerspace=locked, target=locked,
                             meta={"before": before_publication, "after": {"site": False, "catalogue": False}})
        _apply(locked, keys | unknown, actor, add_features=profile_features(profile))
    makerspace.refresh_from_db(fields=["enabled_modules", "enabled_features", "public_inventory_enabled", "public_site_enabled"])
    return sorted(keys | unknown)


def _validate_change(locked, modules, add_features=()):
    # Drop features whose modules are going away BEFORE validating, or the validation
    # refuses the change outright -- see `prune_features` for why this is a removal
    # rather than an error or a silent keep.
    kept_features, dropped_features = prune_features(
        sorted({*(locked.enabled_features or []), *add_features}), modules)
    canonical_modules, canonical_features = validate_capabilities(
        sorted(modules), kept_features, dormant_defaults=kept_features
    )
    from apps.makerspaces.switch_off_guards import validate_switch_off_allowed
    validate_switch_off_allowed(locked.pk, canonical_features)  # never silently lift a tag-out or a pause
    return canonical_modules, canonical_features, dropped_features


def _apply(locked, modules, actor, add_features=()):
    from apps.makerspaces.switch_off_guards import require_switch_authority
    require_switch_authority(actor, locked.pk)
    before = sorted(set(locked.enabled_modules or []))
    before_features = sorted(set(locked.enabled_features or []))
    # Installing `membership` FORCES account-less requests off inside `Makerspace.save()`
    # below, because the pair is impossible. That flip is a change of who may submit a
    # borrow request, so it has to be audited -- and it can only be audited here: `save()`
    # has no actor, and the capability meta records module and feature lists only, which
    # cannot distinguish a previous `anyone` policy from `accounts`.
    before_request_access = effective_policy(locked)
    canonical_modules, canonical_features, dropped_features = _validate_change(locked, modules, add_features)
    from apps.makerspaces.staff_limit_release import require_staff_limits_confirmed
    require_staff_limits_confirmed(locked, canonical_modules, canonical_features)
    locked.enabled_modules = canonical_modules
    locked.enabled_features = canonical_features
    locked.save(update_fields=["enabled_modules", "enabled_features"])
    reimbursement_was_on = "event_reimbursements" in before
    reimbursement_is_on = "event_reimbursements" in canonical_modules
    if reimbursement_was_on != reimbursement_is_on and module_available("event_reimbursements"):
        from apps.event_reimbursements.programme_workflow import module_clock_changed
        module_clock_changed(locked, enabled=reimbursement_is_on, actor=actor)
    after_request_access = effective_policy(locked)
    request_access_changed = before_request_access != after_request_access
    if (
        before != canonical_modules
        or before_features != sorted(canonical_features)
        or request_access_changed
    ):
        meta = {
            "before": {"modules": before, "features": before_features},
            "after": {"modules": canonical_modules, "features": sorted(canonical_features)},
            # Named explicitly: a feature removed as a consequence of a module going
            # away is the kind of change an operator will otherwise discover only
            # when something stops charging.
            "features_dropped_with_modules": dropped_features,
            # Who acted at which level (module audit 0.12.0); see `capability_audit`.
            **switch_context(actor, "modules"),
        }
        if request_access_changed:
            meta["request_access"] = {
                "before": before_request_access,
                "after": after_request_access,
            }
        audit.record(
            actor,
            "makerspace.capabilities_changed",
            makerspace=locked,
            target=locked,
            meta=meta,
        )
