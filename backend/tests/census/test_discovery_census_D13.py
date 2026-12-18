"""Discovery regressions: accepted call shapes must survive spelling and ownership changes."""
import pytest

from tests.census.discovery_census_D13 import reads

pytestmark = pytest.mark.area_api_contract


@pytest.mark.parametrize("source,expected", [
    ('from a import feature_enabled as enabled\nenabled(space, "membership.units")', ("feature", "membership.units")),
    ('feature_enabled(space, key="finance.donations")', ("feature", "finance.donations")),
    ('require_module(makerspace_or_id=space, module_key="events")', ("module", "events")),
    ('membership_feature_on(space, "units")', ("feature", "membership.units")),
    ('require_membership_feature_locked(space, key="import")', ("feature", "membership.import")),
    ('self._feature_enabled(event, "reports.event_pdf")', ("feature", "reports.event_pdf")),
    ('feature_enabled_servable_ids(ids, "membership.units")', ("feature", "membership.units")),
])
def test_switch_read_shapes_are_discovered(source, expected):
    assert expected in {(kind, key) for _, _, kind, key, _ in reads(source)}


def test_membership_wrapper_also_depends_on_the_membership_module():
    result = list(reads('membership_feature_on(space, "units")'))
    assert [(kind, key) for _, _, kind, key, _ in result] == [
        ("module", "membership"), ("feature", "membership.units")]


def test_dynamic_gate_is_an_explicit_unresolved_obligation():
    assert list(reads('def consumer(space, key):\n    return module_enabled(space, key)')) == [
        ("consumer", 2, "module", None, "key")]


def test_unrelated_string_argument_is_not_mistaken_for_the_gate_key():
    assert list(reads('require_module(space, key, "events")')) == [("", 1, "module", None, "key")]


def test_folded_wrapper_alias_and_imported_constant_are_resolved():
    source = 'from a import require_capability as gate\ngate(space, WARRANTY)'
    assert [(kind, key) for _, _, kind, key, _ in reads(source, {"WARRANTY": "machines.warranty"})] == [
        ("feature", "machines.warranty")]


def test_any_of_capabilities_produces_both_read_obligations():
    assert [(kind, key) for _, _, kind, key, _ in reads(
        'require_any_capability(space, ("inventory.tobuy", "machines.tobuy"))')] == [
        ("feature", "inventory.tobuy"), ("feature", "machines.tobuy")]


def test_actual_imported_warranty_constants_are_read_without_importing_the_app():
    from tests.census.discovery_census_D13 import imported_constants
    from tests.census.links_census_D13 import APPS
    values = imported_constants(APPS / "warranty/views.py")
    assert values["MACHINES_WARRANTY"] == "machines.warranty"
    assert values["INVENTORY_WARRANTY"] == "inventory.warranty"


def test_imported_tuple_and_qualified_vendor_constant_are_resolved():
    from tests.census.discovery_census_D13 import imported_constants
    from tests.census.links_census_D13 import APPS
    assert imported_constants(APPS / "procurement/views_common.py")["TOBUY_KEYS"] == (
        "machines.tobuy", "inventory.tobuy")
    values = imported_constants(APPS / "procurement/views_vendors.py")
    assert values["services_vendors.FEATURE"] == "inventory.vendors"
    assert list(reads("require_capability(space, services_vendors.FEATURE)", values)) == [
        ("", 1, "feature", "inventory.vendors", "services_vendors.FEATURE")]


def test_procurement_kind_readers_enumerate_the_real_registry():
    from tests.census.links_census_D13 import registry_keys
    reads_by_kind = (
        ("apps/procurement/views_items.py", "ToBuyListCreateView.perform_create", "tobuy_key(kind)"),
        ("apps/procurement/services.py", "_assert_move_allowed", "tobuy_key(item.kind)"),
        ("apps/procurement/services_bought.py", "mark_bought", "tobuy_key(locked.kind)"),
    )
    for path, function, expression in reads_by_kind:
        assert registry_keys(path, function, "feature", expression) == {"machines.tobuy", "inventory.tobuy"}
    assert registry_keys("apps/unreviewed/reader.py", "consumer", "feature", "key") is None


def test_procurement_sweep_enumerates_the_two_switch_operands():
    from tests.census.dynamic_keys_census_D13 import dynamic_keys
    from tests.census.links_census_D13 import BACKEND, feature_owner_app

    path = "apps/procurement/auto_drafts.py"
    source = (BACKEND / path).read_text(encoding="utf-8")
    (line,) = [line for function, line, kind, key, expression in reads(source)
               if (function, kind, key, expression) == ("sweep_auto_drafts", "feature", None, "key")]
    keys = dynamic_keys(path, "sweep_auto_drafts", "feature", "key", line)
    assert keys == {"inventory.tobuy", "machines.tobuy"}
    assert {feature_owner_app(key) for key in keys} == {"procurement"}


@pytest.mark.parametrize("field,position", [("modules", 3), ("features", 4)])
def test_source_only_kiosk_registry_matches_every_live_row_and_its_defaults(field, position):
    from apps.hardware_requests.kiosk_command_policy import OPERATIONS, EVIDENCE_PREPARE
    from tests.census.discovery_census_D13 import constructor_keys
    from tests.census.links_census_D13 import APPS
    expected = {key for row in (*OPERATIONS.values(), EVIDENCE_PREPARE) for key in getattr(row, field)}
    assert constructor_keys(APPS / "hardware_requests/kiosk_command_policy.py", "KioskOperation", field, position) == expected


@pytest.mark.parametrize("expression", [
    'all(module_enabled(space, key) for key in MODULES)',
    '[module_enabled(space, key) for key in MODULES]',
    'for key in MODULES:\n    require_module(space, key)',
])
def test_literal_loop_bindings_enumerate_every_module_without_leaking(expression):
    source = 'MODULES = ("devices", "machines", "machine_service")\n' + expression
    source += '\ndef unknown(space, key):\n    return module_enabled(space, key)'
    result = [(function, kind, key) for function, _, kind, key, _ in reads(source)]
    assert result == [("", "module", key) for key in ("devices", "machines", "machine_service")] + [
        ("unknown", "module", None)]


def test_imported_destructured_donation_keys_keep_their_position():
    from tests.census.discovery_census_D13 import imported_constants
    from tests.census.links_census_D13 import APPS
    values = imported_constants(APPS / "payments/donations/views_public.py")
    assert {key: values[key] for key in ("DONATIONS", "PLEDGES", "SPONSORS")} == {
        "DONATIONS": "finance.donations", "PLEDGES": "finance.recurring_donations", "SPONSORS": "finance.sponsors"}


def test_conditional_feature_key_keeps_both_branch_obligations():
    source = 'feature_enabled(space, "events.mentoring" if role == "mentor" else "events.hackathons")'
    assert [(kind, key) for _, _, kind, key, _ in reads(source)] == [
        ("feature", "events.mentoring"), ("feature", "events.hackathons")]


@pytest.mark.parametrize("module,source,check", [
    ("apps.backup.managed.staging", 'from apps.storage_capabilities.runtime import require_capability as check', 'check'),
    ("apps.storage_capabilities.presigning", 'from .runtime import require_capability as check', 'check'),
    ("apps.devices.services_adapter_artifact_admission", 'from apps.storage_capabilities import runtime as storage',
     'storage.require_capability'),
])
def test_bucket_capability_is_not_a_tenant_feature_but_real_features_still_count(module, source, check):
    source += f'\n{check}(client, bucket, "conditional_create")\nfeature_enabled(space, "events.crew")'
    assert [(kind, key) for _, _, kind, key, _ in reads(source, module=module)] == [("feature", "events.crew")]


def test_dynamic_loop_and_shadowed_import_remain_unresolved():
    source = ('from a import MODULES\n'
              'def consumer(space, MODULES):\n'
              '    return all(module_enabled(space, key) for key in MODULES)')
    assert [(kind, key) for _, _, kind, key, _ in reads(source, {"MODULES": ("devices",)})] == [("module", None)]


def test_branch_assignment_cannot_hide_an_unknown_dynamic_reader():
    source = ('def consumer(space, selected):\n'
              '    if selected:\n        key = selected\n'
              '    else:\n        key = "events"\n'
              '    return module_enabled(space, key)')
    assert [(kind, key) for _, _, kind, key, _ in reads(source)] == [("module", None)]


def test_storage_runtime_internal_call_is_not_a_tenant_gate():
    assert list(reads('require_capability(client, bucket, "object_lock")',
                      module="apps.storage_capabilities.runtime")) == []


def test_adapter_child_reader_enumerates_the_live_registry_and_every_capability_switch():
    from apps.devices.adapter_access import CHILD_SWITCHES
    from apps.devices.adapters.registry import CAPABILITIES
    from tests.census.links_census_D13 import registry_keys
    actual = registry_keys("apps/devices/adapter_access.py", "adapters_enabled", "feature", "child")
    assert actual == set(CHILD_SWITCHES)
    assert {cap.switch for cap in CAPABILITIES.values() if cap.switch} - actual == set()


def test_reviewed_callers_resolve_defaults_keywords_aliases_and_keep_unknowns():
    from tests.census.caller_keys_census_D13 import call_keys
    source = ('from apps.shop.gates import require_feature as require\n'
              'require(space, "shop.online")\nrequire(space, key="shop.returns")\n'
              'require(space, key=chosen)\nrequire(space, **payload)')
    found, unknown = call_keys(source, "apps.shop.consumer", ("apps.shop.gates", "require_feature"), 1, "key")
    assert found == {"shop.online", "shop.returns"}
    assert [line for line, _ in unknown] == [4, 5]
    source = 'from .views_materials import managed_space\nmanaged_space(actor, pk)'
    assert call_keys(source, "apps.machines.views_intake", ("apps.machines.views_materials", "managed_space"),
                     2, "feature", default="machines.material_catalogue") == ({"machines.material_catalogue"}, ())


def test_reviewed_nolink_consumers_resolve_all_their_real_callers():
    from tests.census.links_census_D13 import registry_keys
    assert registry_keys("apps/machines/views_materials.py", "managed_space", "feature", "feature") == {
        "machines.material_catalogue", "machines.structured_intake"}
    assert registry_keys("apps/shop/gates.py", "is_on", "feature", "key") == {"shop.online"}
    assert registry_keys("apps/shop/gates.py", "require_feature", "feature", "key") == {
        "shop.online", "shop.guest_checkout", "shop.event_pickup", "shop.consumable_link",
        "shop.returns", "shop.receipts", "shop.cash_up", "shop.bundles"}


def test_loop_assignment_cannot_reuse_a_previous_key_after_the_loop():
    source = ('def consumer(space, modules):\n    key = "events"\n'
              '    for key in modules:\n        pass\n'
              '    return module_enabled(space, key)')
    assert [(kind, key) for _, _, kind, key, _ in reads(source)] == [("module", None)]


def test_caller_parameter_cannot_be_certified_from_a_shadowed_constant():
    from tests.census.caller_keys_census_D13 import call_keys
    source = ('from apps.shop.gates import require_feature\nKEY = "shop.online"\n'
              'def consumer(space, KEY):\n    return require_feature(space, KEY)')
    found, unknown = call_keys(source, "apps.shop.consumer", ("apps.shop.gates", "require_feature"), 1, "key")
    assert found == set()
    assert [line for line, _ in unknown] == [4]
