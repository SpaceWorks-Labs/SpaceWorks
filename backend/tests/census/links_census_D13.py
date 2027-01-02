"""D13 link discovery: every behaviour link between modules, read from the real registries and source.

Three kinds, all enumerated live (no hand list is trusted; the census compares them to its table):

- ``requires``: ``ModuleDefinition.requires_modules`` (the registry dependency graph).
- ``capability``: a feature whose ``requires_modules``/``requires_features`` reach a module other than its
  own parent (``capability_definitions``): the upstream module switching off prunes the feature.
- ``gate``: a source-level switch read in one backend app of a module or feature OWNED BY ANOTHER app
  (``module_enabled``/``require_module*``/``module_available`` and ``feature_enabled``/``require_feature*``
  with a literal key). That is exactly "one feature's switch changes what another feature does".

A link is ``(kind, downstream, upstream)``: for ``gate`` the downstream is the reading app and the upstream
the module key (``feature:<key>`` for a capability read); for the other two both sides are keys.
"""
from functools import lru_cache
from pathlib import Path

from apps.makerspaces.capability_definitions import FEATURE_DEFINITIONS, FEATURES, RETIRED_FEATURES
from apps.makerspaces.module_registry import BY_KEY, MODULES
from tests.census.discovery_census_D13 import reads, imported_constants, constructor_keys, literal_constant
from apps.makerspaces.module_aliases import canonical_module_key

BACKEND = Path(__file__).resolve().parents[2]
APPS = BACKEND / "apps"


def feature_owner_app(key):
    definition = FEATURES[key]
    if definition.app_label:
        return definition.app_label
    return BY_KEY[definition.parent_module].app_label if definition.parent_module else None


def requires_links():
    return frozenset(("requires", module.key, required)
                     for module in MODULES for required in module.requires_modules)


def capability_links():
    links = set()
    for definition in FEATURE_DEFINITIONS:
        if definition.key in RETIRED_FEATURES:
            continue
        for module in definition.requires_modules:
            if module != definition.parent_module:
                links.add(("capability", definition.key, module))
        for feature in definition.requires_features:
            parent = FEATURES[feature].parent_module
            if parent != definition.parent_module:
                links.add(("capability", definition.key, f"feature:{feature}"))
    return frozenset(links)


def registry_keys(path, function, kind, expression):
    """Enumerate the product registries at their dynamic consumer, rather than their declarations."""
    if (path, kind, expression) == ("apps/devices/adapter_access.py", "feature", "child") and function in {
        "adapters_enabled", "_require_staff_surface"  # 1290 sweep (1471): the staff surface reads the same child switches
    }:
        return set(literal_constant(APPS / "devices/adapter_access.py", "CHILD_SWITCHES"))
    if (path, function, kind, expression) == (
        "apps/machines/views_materials.py", "managed_space", "feature", "feature"
    ):
        from tests.census.caller_keys_census_D13 import literal_callers
        # `whole_space` passes its `feature` on (decision 2301): its callers count as callers of this reader.
        module, call = "apps.machines.views_materials", "managed_space(actor, pk, feature)"
        assert (APPS / "machines/views_materials.py").read_text(encoding="utf-8").count(f"= {call}\n") == 1
        direct = literal_callers(module, "managed_space", 2, "feature",
                                 forwarding=(("apps/machines/views_materials.py", call),))
        forwarded = literal_callers(module, "whole_space", 2, "feature")
        return None if direct is None or forwarded is None else direct | forwarded
    if (path, function, kind, expression) == ("apps/events/views_ticketing_money.py", "feature_event", "feature", "feature"):
        # 1290 sweep (1467): every caller passes a literal, directly (website admin) or through money_event's `feature` keyword
        from tests.census.caller_keys_census_D13 import call_keys, literal_callers
        module = "apps.events.views_ticketing_money"
        forwarded = literal_callers(module, "money_event", None, "feature", allow_none=True)
        website = APPS / "events/views_website_admin.py"
        direct, unknown = call_keys(website.read_text(encoding="utf-8"), "apps.events.views_website_admin",
                                    (module, "feature_event"), 2, "feature", constants=imported_constants(website))
        return None if forwarded is None or unknown else forwarded | direct
    if path == "apps/shop/gates.py" and kind == "feature" and expression == "key" and function in {"is_on", "require_feature"}:
        from tests.census.caller_keys_census_D13 import literal_callers
        return literal_callers("apps.shop.gates", function, 1, "key", allow_none=function == "is_on")
    if kind == "feature" and (path, function, expression) in {
        ("apps/procurement/auto_drafts.py", "_procurement_live", "key"),
        ("apps/procurement/views_common.py", "require_item_switch", "tobuy_key(item.kind)"),
        ("apps/procurement/services.py", "_assert_move_allowed", "tobuy_key(item.kind)"),
        ("apps/procurement/services_bought.py", "mark_bought", "tobuy_key(locked.kind)"),
        ("apps/procurement/views_common.py", "refuse_without_stream", "tobuy_key(kind)"),
        ("apps/procurement/views_items.py", "ToBuyListCreateView.perform_create", "tobuy_key(kind)"),
        ("apps/procurement/views_items.py", "ToBuyDetailView.get_object", "tobuy_key(item.kind)"),  # 1290 sweep (1472)
        ("apps/machines/notifications_p2_stock.py", "eligible", "tobuy_key(item.kind)"),
    }:
        return set(imported_constants(APPS / "procurement/views_common.py")["TOBUY_KEYS"])
    if (path, function, kind, expression) == (
        "apps/events/mentoring/views_operations.py", "AssignmentPreviewView.post.authorize", "feature", "self.feature"
    ):
        from apps.events.mentoring.views_operations import AssignmentPreviewView
        return {AssignmentPreviewView.feature}
    if expression == "key" and (path, function) in {
        ("apps/hardware_requests/kiosk_command_policy.py", "capabilities_live"),
        ("apps/hardware_requests/replay_authorization.py", "ReplayIdentity.live"),
    }:
        field = "modules" if kind == "module" else "features"
        return constructor_keys(APPS / "hardware_requests/kiosk_command_policy.py", "KioskOperation",
                                field, 3 if kind == "module" else 4)
    if (path, function, kind, expression) == (
        "apps/devices/permissions.py", "DeviceRoutePermission.has_permission", "module", "module_key"
    ):
        from apps.devices.route_registry import DEVICE_ROUTES
        return {key for entry in DEVICE_ROUTES.values() for key in entry.modules}
    return None


@lru_cache(maxsize=1)
def source_reads():
    found, unresolved = [], []
    for path in sorted(APPS.rglob("*.py")):
        relative = path.relative_to(BACKEND).as_posix()
        if "migrations" in path.parts or "tests" in path.relative_to(APPS).parts:
            continue
        module = ".".join(path.relative_to(BACKEND).with_suffix("").parts)
        for function, line, kind, key, expression in reads(
                path.read_text(encoding="utf-8"), imported_constants(path), module=module):
            keys = {key} if key else registry_keys(relative, function, kind, expression)
            if keys is None:
                from tests.census.reader_keys_census_D13 import vocabulary_keys, wrapper_keys
                keys = (wrapper_keys(relative, line, kind) if expression == "<missing key>"
                        else vocabulary_keys(relative, function, kind, expression))
            if keys is None:
                from tests.census.registry_readers_census_D13 import registry_vocabulary
                keys = registry_vocabulary(relative, function, kind, expression)
            if keys is None:
                from tests.census.report_vocabulary_census_D13 import report_reader_keys
                keys = report_reader_keys(relative, function, kind, expression)
            if keys is None:
                from tests.census.dynamic_keys_census_D13 import dynamic_keys
                keys = dynamic_keys(relative, function, kind, expression, line)
            if keys is None:
                unresolved.append((relative, function, line, kind, expression))
            else:
                for value in sorted(keys):
                    value = canonical_module_key(value) if kind == "module" else value
                    registry = BY_KEY if kind == "module" else FEATURES
                    if value not in registry:
                        unresolved.append((relative, function, line, kind, "unregistered literal: " + value))
                    else:
                        found.append((relative, function, line, kind, value))
    return tuple(found), tuple(unresolved)


@lru_cache(maxsize=1)
def gate_sites():
    """{(app, upstream): ((relative path, line), ...)} for every cross-app switch read."""
    sites = {}
    for path, function, line, kind, key in source_reads()[0]:
        app = path.split("/")[1]
        upstream = None
        if kind == "module" and key in BY_KEY and BY_KEY[key].app_label != app:
            upstream = key
        elif (kind == "feature" and key in FEATURES and key not in RETIRED_FEATURES
              and feature_owner_app(key) != app):
            upstream = f"feature:{key}"
        if upstream:
            sites.setdefault((app, upstream), set()).add((path, function, line))
    return {key: tuple(sorted(value)) for key, value in sites.items()}


def gate_links():
    return frozenset(("gate", app, upstream) for app, upstream in gate_sites())


def all_links():
    return requires_links() | capability_links() | gate_links()


def upstream_module(upstream):
    """The module whose switch the link reads (a feature read resolves to its parent module)."""
    if upstream.startswith("feature:"):
        return FEATURES[upstream.split(":", 1)[1]].parent_module
    return upstream


def home_modules(app):
    """Optional module keys implemented by an app (empty: the app is core or owns no module)."""
    return tuple(sorted(m.key for m in MODULES if m.app_label == app and not m.is_core))
