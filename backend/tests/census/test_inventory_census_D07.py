"""Fail-closed completeness guards: discovery is never counted as HTTP proof."""
import pytest
from django.urls import get_resolver

from tests.census.inventory_census_D07 import (
    EXEMPTIONS, METHODS, PARAM, operations, source_inventory, staff, walk,
)
from tests.census.source_census_D07 import SOURCE_EXEMPTIONS
from tests.census.guard_census_D07 import AUTH_WRITE_EXEMPTIONS, AUDIT_WRITE_EXEMPTIONS
from tests.census.oracles_census_D07 import RESTRICTED_PROBE_EXEMPTIONS
from tests.census.test_related_census_D07 import ROLE_HTTP_CASES, bound_related_declarations, writes
from tests.census.test_objects_census_D07 import OBJECT_HTTP_CASES
from tests.census.test_generated_objects_census_D07 import GENERATED_PATH_CASES
from tests.census.test_tenancy_census_D07 import candidates
from tests.census.open_ratchet_D07 import assert_ratchet
from tests.census.inv_pins_D07 import public_gate_keys as inv_gate_keys, keys_of as inv_keys_of, operation_keys as inv_operation_keys

# Only executed HTTP adapters may populate this map. Discovery alone is not proof;
# unbound scalar request inputs deliberately fail their own completeness guard.
from tests.census.inv_lanes_D07 import merged as inv_lane_merged, merged_set as inv_lane_set  # D07 inventory lanes: shard-only registration
SOURCE_INPUT_HTTP_CASES = {
    **inv_lane_merged("SOURCE_INPUT_HTTP_CASES"),
    ("apps/events/submissions/gallery_views.py", 70, "snapshot_id"):
        "tests/events/test_gallery_routes_cx11a_a2.py::test_a_team_reads_gallery_choices_of_its_own_snapshot_only",
    ("apps/operations/views_ledger.py", 231, "makerspace_id"):
        "tests/fork_parity/test_fx_m_platform.py::test_p2_12_aggregate_ledger_list_and_export_use_the_admitted_tenant[makerspace_id]",
}
OPERATION_EXEMPTIONS = inv_lane_merged("OPERATION_EXEMPTIONS")
SOURCE_INPUT_EXEMPTIONS = {
    ("apps/event_reimbursements/views_member.py", 24, "creation_operation_id"):
        "Validates a client retry UUID after member_event authorizes the event; it selects no object.",
    ("apps/events/judging/api_common.py", 120, "operation_id"):
        "Command UUID must match Idempotency-Key; it is not a domain object selector.",
    ("apps/events/submissions/views_base.py", 38, "operation_id"):
        "Command UUID must match Idempotency-Key; it is not a domain object selector.",
    ("apps/events/staged_forms/views_member.py", 68, "creation_operation_id"):
        "Client UUID identifies virtual creation context after event/owner checks, not an existing object's pk.",
    ("apps/tenant_migration/http_tenant_absence.py", 76, "client_id"):
        "Write-gate read of the OAuth authorize address: it only asks whether a text is there; selects no object.",
    ("apps/tenant_migration/http_tenant_resolution.py", 192, "client_id"):
        "Write-gate read: names the space whose move may pause the OAuth request; the OAuth view checks the client itself.",
}
SOURCE_INPUT_EXEMPTIONS.update(inv_lane_merged("SOURCE_INPUT_EXEMPTIONS"))


def test_all_resolver_methods_are_inspected_and_exemptions_have_reasons():
    from tests.census.inventory_census_D07 import SHADOWED_MOUNTS
    from tests.census.serializers_census_D07 import RECURSIVE_OUTPUT_EXEMPTIONS
    assert set(SHADOWED_MOUNTS) == {("admin:operations_stocktransfer_add", "/control/operations/stocktransfer/add/")}
    assert set(RECURSIVE_OUTPUT_EXEMPTIONS) == {"apps.operations.views_area_overview.AreaGroupSerializer"}
    assert set(EXEMPTIONS) == {"HEAD", "OPTIONS"}, "A new exemption needs explicit D07 review"
    assert all(reason.strip() and "\n" not in reason for reason in EXEMPTIONS.values())
    assert set(SOURCE_EXEMPTIONS) == {"read_only_related"}
    assert set(AUTH_WRITE_EXEMPTIONS) == {"accounts_devicegrant", "accounts_deviceactivityday",
                                          "accounts_websessionactivityday", "accounts_channelusageday"}
    assert set(AUDIT_WRITE_EXEMPTIONS) == {"rls.capability_used"}
    assert set(RESTRICTED_PROBE_EXEMPTIONS) == {
        "auth-claim-redeem", "auth-walk-in-contact-confirm", "payment-document-download"}
    for mapping in (SOURCE_EXEMPTIONS, AUTH_WRITE_EXEMPTIONS, AUDIT_WRITE_EXEMPTIONS,
                    OPERATION_EXEMPTIONS, SOURCE_INPUT_EXEMPTIONS, RESTRICTED_PROBE_EXEMPTIONS,
                    SHADOWED_MOUNTS, RECURSIVE_OUTPUT_EXEMPTIONS):
        assert all(reason.strip() and "\n" not in reason for reason in mapping.values())
    assert {op.method for op in operations()} <= METHODS, "Add an adapter for an uninspectable callback"
    assert not [op.key for op in operations() if "<unnamed@" in op.name], "Name every API route"
    # Decision 1129(c): whatsapp-template-detail declares no method any more (every verb answers 405), so it owns no operation.
    method_less = {"/api/v1/admin/makerspace/<int:makerspace_id>/whatsapp-templates/<int:pk>"}
    assert not {op.path for op in operations()} & method_less
    assert {op.path for op in operations()} == {path for path, _name, _callback in walk(get_resolver().url_patterns)} - method_less


def test_every_object_path_operation_has_an_actual_foreign_object_case():
    # A foreign tenant path is useful proof of the admission boundary but does not
    # prove a foreign child object under a valid local parent. Do not conflate them.
    discovered = {(op.key, name) for op in operations() for _converter, name in PARAM.findall(op.path)}
    covered = {(op.key, "pk" if "<int:pk>" in op.path else "product_pk")
               for op in operations() if op.key in OBJECT_HTTP_CASES}
    covered |= {(op.key, name) for op, location, _key in candidates() if location == "path"
                for _converter, name in PARAM.findall(op.path) if name in {"makerspace_id", "makerspace_pk"}}
    covered |= GENERATED_PATH_CASES
    assert covered - discovered == set(), "Stale object HTTP case"
    assert_ratchet("object_path_slots", discovered - covered)  # D07 needs a real foreign object per path slot (unfinished)


def test_every_related_field_declaration_has_a_bound_http_case():
    inventory = source_inventory()
    declarations = set(inventory["related_fields"]) - set(inventory["readonly_related"])
    # ModelSerializer also synthesizes FK fields: the inventory tests enumerate
    # those at runtime. This guard catches declared/custom related fields elsewhere.
    covered = bound_related_declarations()
    assert writes(), "Related-field HTTP probes disappeared"
    assert covered - declarations == set()
    assert_ratchet("related_fields", declarations - covered)  # bind remaining related fields to route/body cases (unfinished)


def test_every_scalar_request_id_read_has_a_bound_foreign_and_missing_http_case():
    discovered = set(source_inventory()["input_id_reads"])
    assert set(SOURCE_INPUT_EXEMPTIONS) - discovered == set(), "Stale scalar-input exemption"
    assert set(SOURCE_INPUT_HTTP_CASES) - discovered == set(), "Stale source input binding"
    assert not (set(SOURCE_INPUT_HTTP_CASES) & set(SOURCE_INPUT_EXEMPTIONS))
    assert all(SOURCE_INPUT_HTTP_CASES.values()), "An input binding must name its proving HTTP case"
    missing = discovered - set(SOURCE_INPUT_HTTP_CASES) - set(SOURCE_INPUT_EXEMPTIONS)
    assert_ratchet("scalar_id_reads", missing)  # unfinished: bind a foreign+missing HTTP case per scalar read


@pytest.mark.django_db
def test_every_runtime_serializer_relation_including_implicit_fks_has_a_route_binding(record_property):
    from tests.census.serializers_census_D07 import (
        bound_runtime_relations, runtime_relations, serializer_types,
    )

    from tests.census.serializers_census_D07 import CONSTRUCTOR_EXEMPTIONS
    assert all(reason.strip() for reason in CONSTRUCTOR_EXEMPTIONS.values())
    relations, errors = runtime_relations()
    covered = bound_runtime_relations()
    record_property("D07_runtime_serializer_classes", len(serializer_types()[0]))
    record_property("D07_runtime_writable_relations", len(relations))
    record_property("D07_serializer_discovery_errors", len(errors))
    assert errors == (), ("Explicit context/constructor adapters are needed", errors)
    assert covered - relations == set(), "Stale runtime relation binding"
    assert_ratchet("runtime_serializer_relations", relations - covered)  # bind to input routes or document response-only use


def test_every_operation_including_non_api_routes_has_a_reviewed_protocol_adapter():
    from tests.census.adapters.d07_protocols import protocol_keys
    live = {op.key for op in operations(api_only=False)}
    covered = ({op.key for op, _location, _key in candidates()} | OBJECT_HTTP_CASES | set(ROLE_HTTP_CASES)
               | {key for key, _selector in GENERATED_PATH_CASES} | protocol_keys()
               | inv_operation_keys() | inv_gate_keys() | inv_lane_set("OPERATION_KEYS"))
    assert set(OPERATION_EXEMPTIONS) - live == set(), "Stale operation exemption"
    assert not (covered & set(OPERATION_EXEMPTIONS)), "An exercised operation needs no exemption"
    assert_ratchet("operation_adapters", live - covered - set(OPERATION_EXEMPTIONS))  # unbound operation: adapter or N/A reason (unfinished)


def test_tenant_and_role_inventory_are_not_mistaken_for_universal_proof():
    tenant_cases = {op.key for op, _location, _key in candidates()}
    live_staff = {op.key for op in operations() if staff(op)}
    assert tenant_cases <= live_staff
    assert set(ROLE_HTTP_CASES) <= live_staff
    assert_ratchet("staff_operation_adapters", live_staff - tenant_cases - OBJECT_HTTP_CASES - {key for key, _name in GENERATED_PATH_CASES}
                   - inv_keys_of("tenantless") - inv_lane_set("OPERATION_KEYS"))  # target-set/tenantless staff routes (unfinished)


def test_record_live_census_counts(record_property):
    from apps.makerspaces.role_catalog import ROLE_CATALOG
    from tests.census.test_roles_census_D07 import ACTIONS
    from tests.census.test_related_census_D07 import relation_cases

    inventory = source_inventory()
    for key, rows in inventory.items():
        record_property("D07_" + key, len(rows))
    record_property("D07_live_api_operations", len(operations()))
    record_property("D07_all_resolver_operations", len(operations(api_only=False)))
    record_property("D07_live_staff_operations", sum(staff(op) for op in operations()))
    record_property("D07_tenant_location_cases", len(tuple(candidates())))
    record_property("D07_foreign_object_cases", len(OBJECT_HTTP_CASES))
    record_property("D07_generated_object_slots", len(GENERATED_PATH_CASES))
    record_property("D07_role_http_cases", len(ROLE_HTTP_CASES))
    record_property("D07_role_kernel_parameters", len(ROLE_CATALOG) * len(ACTIONS))
    record_property("D07_restricted_role_permission_parameters", 2 * len(ROLE_CATALOG))
    record_property("D07_role_http_parameters", 2 * len(ROLE_CATALOG) * len(ROLE_HTTP_CASES))
    record_property("D07_related_http_parameters", 2 * len(relation_cases()))
    assert inventory["related_fields"]
    assert inventory["id_reads"]
