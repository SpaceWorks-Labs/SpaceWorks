"""CX9 C6 cell 291 (tenant_migration): imported rows keep authority and immutability; every publication path refuses money drift.

* Publication paths (drift-guarded through the census call graph): every caller of
  ``tenant_dump_publication.publish_tenant_dump`` is pinned. The money-fingerprint recheck lives inside
  that single function, so pinning its callers extends the money_drift refusal (typed code, no
  publication, no debt rewrite; cited) to every publication path.
* Immutability: the only tenant-migration functions that switch an append-only trigger off are the
  dump builder's scratch copy and the empty-target source capture (shared census, pinned with the
  restore and purge paths); a live tenant's audit/evidence/scan rows are never rewritten by import.
* Authority and identity: the authority registry guards, portable role-authority drop, source-local
  audit meta and inert identity references are cited exact proofs.
"""
import ast
from pathlib import Path

import pytest

from tests.census.cited_proofs_cx9_recon import assert_cited
from tests.census.creator_sites_census_D01 import scan
from tests.census.trigger_bypass_cx9_recon import SITES, discover

pytestmark = [pytest.mark.area_tenant_migration]
PUBLICATION = "apps.tenant_migration.tenant_dump_publication"
PUBLISHERS = {"tenant_migration.management.commands.export_portable_tenant_dump::Command.handle"}
TENANT_MIGRATION_BYPASSES = {
    "tenant_migration/tenant_dump_builder.py::build_tenant_dump",
    "tenant_migration/cloud_portable.py::prepare_source_restore",
}
CITED = (
    ("tests/tenant_migration/test_cross_audit_publication_cx9_wp6.py::test_money_drift_records_one_refusal_without_publication_or_debt_rewrite", ()),
    ("tests/tenant_migration/test_cross_audit_publication_cx9_wp6.py::test_unchanged_money_publishes_once_with_or_without_the_optional_rail", ()),
    ("tests/tenant_migration/test_authority_guard.py::test_complete_authority_registry_is_valid", ()),
    ("tests/tenant_migration/test_authority_guard.py::test_mechanically_discovered_authority_inputs_are_explicit", ()),
    ("tests/tenant_migration/test_authority_guard.py::test_fixed_role_and_member_scope_authority_is_dropped_on_portable_import", ()),
    ("tests/tenant_migration/test_authority_dispositions_d8.py::test_literal_section_3a_matrix_covers_every_authority_override_exactly_once", ()),
    ("tests/tenant_migration/test_closure_admission_part12a.py::test_denied_nullable_identity_becomes_an_opaque_inert_reference", ()),
    ("tests/tenant_migration/test_closure_admission_part12a.py::test_portable_runner_refuses_a_blanket_job_without_identity_approval", ()),
    ("tests/tenant_migration/test_reference_registry.py::test_replay_audit_paths_have_exact_portable_or_source_local_dispositions", ()),
    ("tests/tenant_migration/test_reference_registry.py::test_audit_target_registry_is_derived_from_export_model_labels", ()),
    ("tests/tenant_migration/test_organization_link_audit_references.py::test_link_audit_keeps_source_local_organization_id", ()),
    ("tests/tenant_migration/test_guest_pass_intent_portability_r1.py::test_remapped_guest_pass_replays_with_target_identities_and_no_new_audit", ()),
)


def test_every_publication_path_goes_through_the_money_rechecking_publisher():
    _, calls, _ = scan()
    callers = {f"{m.removeprefix('apps.')}::{q}" for m, q in calls.get((PUBLICATION, "publish_tenant_dump"), ())}
    assert callers == PUBLISHERS, "A new publication path must go through publish_tenant_dump's money recheck"
    source = (Path(__file__).resolve().parents[2] / "apps" / "tenant_migration" / "tenant_dump_publication.py").read_text(encoding="utf-8")
    publish = next(node for node in ast.parse(source).body
                   if isinstance(node, ast.FunctionDef) and node.name == "publish_tenant_dump")
    body = ast.unparse(publish)
    assert "money_drift" in body and body.index("money_drift") < body.index("Status.PUBLISHED"), \
        "the money recheck must refuse before the artifact is marked published"


def test_tenant_migration_never_switches_immutability_off_on_a_live_tenant():
    live = discover()
    assert live == set(SITES)
    assert {site for site in live if site.startswith("tenant_migration/")} == TENANT_MIGRATION_BYPASSES


def test_import_authority_identity_and_audit_rules_are_cited():
    for citation, oracles in CITED:
        assert_cited(citation, *oracles)
