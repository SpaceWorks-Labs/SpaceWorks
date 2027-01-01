"""D13 switch world: build a tenant for one link, flip either side, and observe both sides.

Reuses the module contract matrix's primary-surface probes (one cheap, verified request per optional
module) and its actors; the only switch writers are the real `module_install` service (audited) and
the authorized settings PATCH for capability keys. Nothing is monkeypatched.
"""
from django.apps import apps as django_apps
from django.core.cache import cache
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces.capabilities import FEATURES
from apps.makerspaces.capability_validation import (
    default_enabled_features, feature_required_modules, prune_features, required_feature_closure,
)
from apps.makerspaces.loan_visibility import INVENTORY_ONLY_MODULES
from apps.makerspaces.models import Makerspace
from apps.makerspaces.module_install import install_module, uninstall_module
from apps.makerspaces.module_registry import BY_KEY, core_module_keys, with_dependencies
from apps.makerspaces.platform import feature_enabled, module_enabled
from tests.modules.test_module_contract_matrix import PROBES, _actor, _client
from tests.census.observer_probes_census_D13 import SERVICE_MODULES, HTTP_MODULES, assert_service, http_probe

CORE = frozenset(core_module_keys())
SWITCH_AUDIT = "makerspace.capabilities_changed"
# Decided module-off answers that are not the generic `module_disabled` body.
# apps/shop/gates.py require_shop: a staff shop route with the module off answers 404 module_disabled
# (the stale `shop_closed` expectation was the public-site closure code, not the module switch).
REFUSALS = {"whatsapp": ("module_disabled", "sms")}  # the shared settings refusal names sms when both are off
EITHER_PROBES = {"sms": "whatsapp", "whatsapp": "sms"}  # one shared messaging-settings surface


def upstream_switch(upstream):
    """('feature', key) | ('module', key) | ('master', 'loans.enabled') | ('none', reason)."""
    if upstream.startswith("feature:"):
        return "feature", upstream.split(":", 1)[1]
    if upstream not in CORE:
        return "module", upstream
    if upstream in INVENTORY_ONLY_MODULES:
        return "master", "loans.enabled"
    return "none", f"{upstream} is a core module: always on, no state in which it is off"


def world(slug, modules, features=()):
    from apps.accounts.models import User
    from tests.modules.switch_matrix_object_helpers import client_for
    if not User.objects.filter(username="d13-settings-root").exists():
        _actor("settings", "root")
        User.objects.filter(username="contract-settings-root").update(username="d13-settings-root")
    modules = CORE | with_dependencies(set(modules))
    asked = required_feature_closure(set(features))
    if "finance.sponsors" in asked:
        asked.add("finance.donations")  # Decision 550: effective master, not a pruning dependency.
    for key in asked:
        modules |= with_dependencies(set(feature_required_modules(key)))
    # Defaults ride along only where their modules already are: they never install a module themselves.
    wanted = asked | set(default_enabled_features()) | {"loans.enabled"}
    kept, _ = prune_features(sorted(wanted), sorted(modules))
    space = Makerspace.objects.create(name=slug[:50], slug=slug[:50], public_inventory_enabled=True,
                                      enabled_modules=sorted(modules), enabled_features=kept)
    # Establish the factor and recent browser session before any retention snapshot.
    space._d13_settings_client = client_for(User.objects.get(username="d13-settings-root"), space, False)
    return space


def set_feature(space, key, on):
    from apps.accounts.models import User
    space.refresh_from_db()
    previous = sorted(space.enabled_features or [])
    features = set(previous)
    if on:  # with its own prerequisite capabilities, which an uninstall may have pruned alongside it
        features |= required_feature_closure({key})
        if key == "finance.sponsors":
            features.add("finance.donations")
    else:
        features.remove(key)
        # Form a valid requested selection using the product's dependency validator.
        # The writer below still performs authority, locking, validation and auditing.
        features = set(prune_features(sorted(features), space.enabled_modules)[0])
    actor = User.objects.get(username="d13-settings-root")
    rows = AuditLog.objects.filter(makerspace=space, action="makerspace.features_changed")
    before = set(rows.values_list("pk", flat=True))
    all_before = set(AuditLog.objects.values_list("pk", flat=True))
    url, body = reverse("admin-makerspace", args=[space.pk]), {"enabled_features": sorted(features)}
    response = space._d13_settings_client.patch(url, body, format="json")
    if response.status_code == 409 and response.data.get("code") == "staff_limits_confirmation_required":
        # Decision 2200: a change that lifts a limit on staff is sent again with what the person was shown.
        body = {**body, "confirm_staff_limits": True, "staff_limits_shown": response.data["staff_limits"]}
        response = space._d13_settings_client.patch(url, body, format="json")
    assert response.status_code == 200, (response.status_code, getattr(response, "data", None))
    space.refresh_from_db()
    assert sorted(space.enabled_features) == sorted(features)
    added = list(rows.exclude(pk__in=before))
    assert len(added) == int(previous != sorted(features))
    assert list(AuditLog.objects.exclude(pk__in=all_before).order_by("pk").values_list("action", flat=True)) == (
        ["makerspace.updated", "makerspace.features_changed"] if added else ["makerspace.updated"])
    if added:
        assert added[0].actor_id == actor.pk
        assert added[0].meta == {
            "before": previous, "after": sorted(features),
            "turned_on": sorted(features - set(previous)), "turned_off": sorted(set(previous) - features),
            "scope": "space", "authority": "platform", "via": "console",
        }


def switch_count(space):
    return AuditLog.objects.filter(makerspace=space, action=SWITCH_AUDIT).count()


def flip_module(space, key, on):
    """Install/uninstall through the real service and prove exactly one switch audit."""
    from apps.accounts.models import User
    actor = User.objects.get(username="d13-settings-root")
    space.refresh_from_db()
    previous = sorted(space.enabled_modules)
    previous_features = sorted(space.enabled_features)
    before = switch_count(space)
    all_before = set(AuditLog.objects.values_list("pk", flat=True))
    # Decision 2200: lifting a limit on staff is confirmed; the refusal itself is proven in the staff-limit tests.
    from apps.makerspaces.staff_limit_release import staff_limits_confirmed
    with staff_limits_confirmed():
        changed = install_module(space, key, actor=actor) if on else uninstall_module(space, key, actor=actor)
    assert changed, (key, on, "the switch changed nothing")
    assert switch_count(space) == before + 1, (key, on)
    assert list(AuditLog.objects.exclude(pk__in=all_before).values_list("action", flat=True)) == [SWITCH_AUDIT]
    space.refresh_from_db()
    row = AuditLog.objects.filter(makerspace=space, action=SWITCH_AUDIT).latest("pk")
    assert row.actor_id == actor.pk
    expected_modules = sorted(set(previous) | with_dependencies({key}) if on else set(previous) - {key})
    assert sorted(space.enabled_modules) == expected_modules
    assert row.meta["before"] == {"modules": previous, "features": previous_features}
    assert row.meta["after"] == {"modules": expected_modules, "features": sorted(space.enabled_features)}
    assert (row.meta["scope"], row.meta["authority"], row.meta["via"]) == ("space", "platform", "modules")


class Observer:
    """A fresh contract-matrix actor per probe call, so a creating probe never meets its own earlier row."""

    def __init__(self):
        self.calls = 0

    def has_probe(self, module):
        return module in SERVICE_MODULES | HTTP_MODULES or PROBES.get(module) is not None

    def probe(self, space, module):
        cache.clear()
        self.calls += 1
        if module in HTTP_MODULES:
            return http_probe(space, module, self.calls)
        client = _client(_actor(module, f"d13-{space.pk}-{self.calls}"))
        return PROBES[module](space, client)

    def assert_expected(self, space, module, phase, disabled_sources=()):
        """Served, unless the module or a decided source of its probe surface reads off right now."""
        assert module_enabled(space, module) is True, (phase, module, "unexpected downstream cascade")
        missing = [source for source in probe_sources(module) if source in disabled_sources]
        if not missing:
            return self.assert_served(space, module, phase)
        # Decided (report registry `required_modules`, operations/report_sources): the source is named.
        response = self.probe(space, module)
        assert response.status_code == 404, (phase, module, response.status_code, response.data)
        assert (str(response.data["code"]), str(response.data["module"])) == ("module_disabled", missing[0])

    def assert_served(self, space, module, phase):
        assert self.has_probe(module), (phase, module, "D13 behavioural probe gap; switch readback earns no credit")
        if module in SERVICE_MODULES:
            return assert_service(space, module, on=True)
        if self.has_probe(module):
            response = self.probe(space, module)
            expected_status = 201 if module in {"asset_units", "qr_print_batches", "membership"} else 200
            assert response.status_code == expected_status, (phase, module, response.status_code,
                                                       getattr(response, "data", None))

    def assert_refused(self, space, module, phase):
        assert module_enabled(space, module) is False, (phase, module)
        if not self.has_probe(module):
            raise AssertionError((phase, module, "D13 behavioural refusal probe gap"))
        if module in SERVICE_MODULES:
            return assert_service(space, module, on=False)
        partner = EITHER_PROBES.get(module)
        if partner and module_enabled(space, partner):
            # Decided (switch snapshot `either`): messaging settings serve while EITHER channel is on.
            self.assert_served(space, module, f"{phase}-{partner}-still-on")
            return
        response = self.probe(space, module)
        assert response.status_code == 404, (phase, module, response.status_code, response.data)
        if module == "presence":
            assert str(response.data["code"]) == "not_found", (phase, module, response.data)
            return
        code, key = REFUSALS.get(module, ("module_disabled", module))
        assert str(response.data["code"]) == code, (phase, module, response.data)
        if key is not None:
            assert str(response.data["module"]) == key, (phase, module, response.data)


def probe_sources(module):
    """Modules the probe surface itself needs: the reports probe reads the `summary` report's sources."""
    if module != "reports":
        return ()
    from apps.operations import reports
    return tuple(reports.validate_report_key("summary").required_modules)


def app_rows(app_label, *, space=None):
    """Exact retained row identities/values. Switch settings themselves are asserted by their writers."""
    if app_label is None:
        from tests.census.creator_observations_census_D01 import database_snapshot
        return database_snapshot(settings_space=space, omit_audit=True)
    counts = {}
    for model in django_apps.get_app_config(app_label).get_models(include_auto_created=True):
        if model._meta.managed and not model._meta.proxy:
            rows = list(model._base_manager.order_by("pk").values())
            if model is Makerspace and space is not None:
                for row in rows:
                    if row["id"] == space.pk:
                        for field in ("enabled_modules", "enabled_features", "updated_at"):
                            row.pop(field, None)
            counts[model._meta.label] = rows
    return counts


def owner_app(upstream):
    kind, key = upstream_switch(upstream)
    if kind == "feature":
        definition = FEATURES[key]
        return definition.app_label or (BY_KEY[definition.parent_module].app_label
                                       if definition.parent_module else None)
    return BY_KEY[upstream].app_label


def upstream_is_on(space, upstream):
    kind, key = upstream_switch(upstream)
    space.refresh_from_db()
    if kind == "feature":
        return feature_enabled(space, key)
    return module_enabled(space, upstream)
