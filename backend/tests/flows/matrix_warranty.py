"""Edit-flow registry for the `warranty` module (decision 1123). GENERATED-SEED: promote `seen` evidence
into `states`/`roles`/`tenancy` as the FLOW lane reviews it; missing states count as uncovered."""
from tests.flows.matrix_kit import E

EDIT_FLOW_MATRIX = {
    ("admin-machine-warranty", "PUT"): E(
        "generic",
        states={"live": ["tests/test_r1_authz_races.py::test_machine_warranty_put_refuses_when_operator_row_is_removed_after_lookup", "tests/test_warranty.py::test_machine_warranty_operator_type_manager_tenant_and_module_contract", "tests/test_warranty.py::test_machine_warranty_upsert_and_generic_document_endpoints"], "closed_or_archived": ["tests/warranty/test_warranty_gmach3.py::test_put_on_a_retired_machine_still_records_the_warranty_and_audits_it", "tests/warranty/test_warranty_gmach3.py::test_put_on_an_expired_warranty_updates_it_in_place_and_reports_expired"]},
        roles=["tests/test_warranty.py::test_warranty_rbac_status_code_contract"],
        tenancy=["tests/test_warranty.py::test_machine_warranty_operator_type_manager_tenant_and_module_contract"],
    ),
    ("admin-warranty-document-detail", "DELETE"): E(
        "generic",
        states={"closed_or_archived": ["tests/test_r1_authz_races.py::test_document_delete_refuses_when_manager_is_revoked_after_lookup"], "live": ["tests/test_r1_authz_races.py::test_document_lifecycle_still_works_for_a_live_manager", "tests/test_warranty.py::test_machine_warranty_upsert_and_generic_document_endpoints", "tests/test_warranty.py::test_warranty_documents_presign_finalize_url_delete_and_guards"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-warranty-document-detail-DELETE]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-warranty-document-presign", "POST"): E(
        "generic",
        states={"live": ["tests/test_r1_authz_races.py::test_document_lifecycle_still_works_for_a_live_manager", "tests/test_warranty.py::test_machine_warranty_operator_type_manager_tenant_and_module_contract", "tests/test_warranty.py::test_machine_warranty_upsert_and_generic_document_endpoints"], "closed_or_archived": ["tests/test_r1_authz_races.py::test_document_presign_refuses_when_manager_is_revoked_after_lookup"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-warranty-document-presign-POST]"],
        tenancy=["tests/test_warranty.py::test_machine_warranty_operator_type_manager_tenant_and_module_contract"],
    ),
    ("admin-warranty-documents", "POST"): E(
        "generic",
        states={"closed_or_archived": ["tests/test_r1_authz_races.py::test_document_finalize_refuses_when_manager_is_revoked_after_lookup"], "live": ["tests/test_r1_authz_races.py::test_document_lifecycle_still_works_for_a_live_manager", "tests/test_warranty.py::test_machine_warranty_upsert_and_generic_document_endpoints", "tests/test_warranty.py::test_warranty_documents_presign_finalize_url_delete_and_guards"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-warranty-documents-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
}
