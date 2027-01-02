"""CX9 C6 cell 219 (backup): recovery fidelity per format and immutable tables never rewritten.

* Immutability bypass census (drift-guarded, ``tests/census/trigger_bypass_cx9_recon``): the ONLY
  functions that switch an append-only trigger off are the pinned restore/purge/dump paths; any new
  bypass fails until reviewed. Restore paths replace a scope with an archive's exact rows; nothing
  else may rewrite an audit/evidence/scan/receipt/ledger row.
* Formats (drift-guarded): every archive scope (``BackupArchive.Scope``), restore kind
  (``RestoreOperation.Kind``) and offsite destination kind (``BackupDestination.Kind``) is mapped to
  its exact round-trip / refusal proofs (rows, money, audit and bytes identical; integrity refusals
  never touch the original bytes; purge/retention retries keep what restore history needs).
"""
import pytest

from tests.census.cited_proofs_cx9_recon import assert_cited
from tests.census.trigger_bypass_cx9_recon import SITES, discover

pytestmark = [pytest.mark.area_backup]
FORMATS = {
    ("scope", "makerspace"): (
        "tests/backup/test_space_restore_flow.py::test_restore_round_trip_keeps_audit_money_and_notifies",
        "tests/backup/test_space_restore_flow.py::test_live_drift_after_preview_refuses_and_changes_nothing",
        "tests/backup/test_space_restore_exact_rows.py::test_generic_restore_scope_alone_is_refused_by_the_decision_guard",
        "tests/backup/test_raw_projection.py::test_backup_fixture_preserves_timestamp_and_reconstruction_digest",
    ),
    ("scope", "deployment"): (
        "tests/backup/test_events_programme_deployment_roundtrip.py::test_deployment_restore_preserves_disabled_archived_graph_and_two_key_request",
        "tests/backup/test_restore_drill.py::test_a_drill_rebuilds_the_archive_in_an_isolated_database_and_leaves_nothing",
        "tests/backup/test_raw_projection.py::test_tenant_fixture_bytes_match_the_previous_producer_when_encryption_is_off",
    ),
    ("restore", "rollback_in_place"): (
        "tests/backup/test_object_restore.py::test_unversioned_target_is_journalled_and_copied_before_overwrite",
        "tests/backup/test_object_restore.py::test_versioned_rollback_detects_replacement_written_before_journal",
        "tests/backup/test_restore_services.py::test_supervisor_stage_table_rejects_skipping_destructive_preconditions",
    ),
    ("restore", "disaster"): (
        "tests/backup/test_restore_services.py::test_restore_request_refuses_unsupported_format_before_side_effects",
        "tests/backup/test_recovery.py::test_quarantine_kills_restored_device_authority_even_after_acknowledgement",
    ),
    ("offsite", "s3"): (
        "tests/backup/test_offsite_rehydration.py::test_rehydration_verifies_staging_then_final_and_removes_the_attempt_key",
        "tests/backup/test_offsite_rehydration.py::test_corrupt_offsite_copy_cannot_reach_primary_staging",
        "tests/backup/test_offsite_fetch_validation.py::test_fetch_never_replaces_an_existing_local_file",
    ),
}
PURGE_RETRY = (
    "tests/backup/test_cross_audit_capture_restore_cx9_wp6.py::test_archive_payload_integrity_refusal_never_changes_the_original_bytes",
    "tests/backup/test_cross_audit_capture_restore_cx9_wp6.py::test_staged_capture_restores_final_key_without_changing_source_bytes",
    "tests/backup/test_archive_retention_purge.py::test_staging_cleanup_failure_keeps_the_archive_retryable",
    "tests/backup/test_archive_retention_purge.py::test_expired_rows_kept_for_restore_history_never_starve_newer_ones",
    "tests/backup/test_archive_retention_purge.py::test_rollback_cleanup_storage_failure_keeps_the_journal_for_retry",
)


def test_only_pinned_restore_and_purge_paths_can_switch_immutability_off():
    assert discover() == set(SITES), "A new trigger bypass would let a kept immutable row be rewritten"
    assert all(reason.strip() for reason in SITES.values())


def test_every_recovery_format_has_round_trip_and_refusal_proofs():
    from apps.backup.models import BackupArchive
    from apps.backup.models_offsite import BackupDestination
    from apps.backup.models_restore import RestoreOperation
    live = ({("scope", value) for value in BackupArchive.Scope.values}
            | {("restore", value) for value in RestoreOperation.Kind.values}
            | {("offsite", value) for value in BackupDestination.Kind.values})
    assert live == set(FORMATS), "A new recovery format needs its fidelity proofs"
    for proofs in FORMATS.values():
        assert proofs
        for citation in proofs:
            assert_cited(citation)
    for citation in PURGE_RETRY:
        assert_cited(citation)
