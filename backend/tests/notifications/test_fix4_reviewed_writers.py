"""R1-6: concrete reviewed moves retain admission, audit and storage fences."""
import ast
from pathlib import Path

import pytest
from tests.census.cited_proofs_cx9_recon import assert_cited

pytestmark = pytest.mark.area_notifications
BACKEND = Path(__file__).resolve().parents[2]
REVIEWED = (
    ("apps/accounts/saved_details/assets.py::validate_resume", "audit_only", 602,
     ("account_write", "claim_uuid", "storage.verify_resume", "account.saved_resume_validation_completed"),
     "tests/census/test_completion_resume_flow_D06.py::test_resume_worker_preserves_retry_and_saved_details",
     ('"account.saved_resume_validation_claimed", "account.saved_resume_validation_completed"', '"validating", "storage_unavailable"')),
    ("apps/admin_api/views_assets.py::InventoryAssetDetailView.patch", "audit_only", 602,
     ("require_module_locked", "select_for_update", "ISSUED", "RESERVED", "inventory.asset_updated"),
     "tests/inventory/test_asset_routes_cx9_wp1r3a.py::test_every_unit_method_for_every_registered_role",
     ('"inventory.asset_updated"', 'audit_delta(audits) ==')),
    ("apps/admin_api/views_assets.py::InventoryAssetStatusActionView.post", "audit_only", 602,
     ("require_action", "select_for_update", "availability.move_asset_status", "inventory.asset_needs_fix_"),
     "tests/inventory/test_asset_routes_cx9_wp1r3a.py::test_every_unit_method_for_every_registered_role",
     ('"inventory.asset_needs_fix_shelve"', 'audit_delta(audits) ==')),
    ("apps/admin_api/views_inventory_images.py::InventoryProductImageView.put", "audit_only", 602,
     ("is_safe_object_key", "finalize_upload", "select_for_update", "charge_upload", "release_public_image_on_commit", "inventory.image_attached"),
     "tests/test_public_images.py::test_inventory_image_upload_attach_and_public_serializer",
     ('attached.status_code == 200', 'action="inventory.image_attached"')),
    ("apps/admin_api/views_inventory_images.py::InventoryProductImageView.delete", "audit_only", 602,
     ("select_for_update", "release_public_image_on_commit", "inventory.image_cleared"),
     "tests/test_public_images.py::test_inventory_image_delete_clears_key_and_audits",
     ('response.status_code == 200', 'action="inventory.image_cleared"')),
    ("apps/card_designs/font_fetch.py::fetch_family", "audit_only", 602,
     ("downloads_enabled", "_download", "object_key", "put_bytes", "hashlib.sha256", "CardFont.State.READY"),
     "tests/census/test_completion_misc_flow_D06.py::test_font_worker_retains_unavailable_state_without_artifact_or_audit",
     ('"failed", "catalogue_unreachable"', 'list(AuditLog.objects.order_by("pk").values()) == before')),
    ("apps/storage_capabilities/verification.py::verify_and_save", "audit_only", 602,
     ("storage_probe_inside_transaction", "_check_binding", "_check_history", "select_for_update", "probe_upload_methods", "storage.capabilities_verified"),
     "tests/cloud/storage/test_verification.py::test_durable_verification_records_history_and_audit",
     ('record.history_possible', 'action="storage.capabilities_verified"')),
    ("apps/event_reimbursements/tasks.py::sweep_admitted", "notify", 605,
     ("require_admitted", "prepared_boundary", "declare_private_scope", "advance_deadlines_locked", "expire_locked"),
     "tests/event_reimbursements/test_deadline_admission_r44_cx11a.py::test_deadline_worker_admits_the_borrower_through_private_transitions_then_clears",
     ('"expired", 0', 'entries.filter(kind="release").count() == 1')),
    ("apps/events/services_broadcasts.py::change_admitted", "private_staged", 612,
     ("locked_event", "select_for_update", "authorize", "cancel_locked", "transaction.on_commit", "enqueue"),
     "tests/integrations/test_lane_d_delivery_sources.py::test_quiet_release_rechecks_cancelled_campaign",
     ('assert', 'cancel')),
)


def function_source(identity):
    path, owner = identity.split("::")
    text = (BACKEND / path).read_text(encoding="utf-8-sig")
    node = ast.parse(text)
    for part in owner.split("."):
        node = next(child for child in node.body if isinstance(child,
            (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and child.name == part)
    return ast.get_source_segment(text, node)


@pytest.mark.parametrize("identity,disposition,decision,guards,citation,oracles", REVIEWED)
def test_nine_reviewed_writers_keep_concrete_fences_and_behavioral_citations(identity, disposition, decision, guards, citation, oracles):
    body = function_source(identity)
    assert disposition in {"notify", "audit_only", "private_staged"} and decision in {602, 605, 612}
    assert all(guard in body for guard in guards), identity
    assert_cited(citation, *oracles)


def test_only_the_reviewed_state_helpers_own_the_moved_writes():
    wrappers = {
        "apps/event_reimbursements/tasks.py::sweep_one": "sweep_admitted",
        "apps/events/services_broadcasts.py::change": "change_admitted",
    }
    from tests.census.test_notifications_census_D15_source import manifest
    writers = manifest("writers")
    for identity, helper in wrappers.items():
        assert identity not in writers
        assert identity.rsplit("::", 1)[0] + "::" + helper in writers
        assert helper in function_source(identity)
