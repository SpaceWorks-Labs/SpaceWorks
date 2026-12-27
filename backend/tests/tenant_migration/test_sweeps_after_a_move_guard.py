"""Every scheduled task says what it does in a space that was moved here or restored. No database.

Such a space has rows from another server or from before a backup, and entries may be missing from it. A task that
takes a missing row or log entry as "this step never ran" and then moves money, gives or takes access or sends a
link has to ask `space_history` first (`ASKS`). Any other task names the reason why it need not. A new task, or a
new step in one of the tasks that collect several, fails here until somebody decides.
"""
import ast
import importlib
import inspect
import textwrap

import pytest
from django.conf import settings

from apps.operations.cloud_jobs.catalog import all_declarations

ASKS = "asks space_history"
STEPS = "a collection: every step is listed in COLLECTIONS"
STATE = "acts on rows that are saved together and asks again under the lock; a missing entry decides nothing"
DUE = "a time saved in the row itself has come"
TELLS = "only tells somebody"
FILES = "files, copies, reports, counters or technical data"
SERVER = "about the server or an account, not about a space's money, access or links"

TASKS = {
    STEPS: """
        payments.tasks.rebuild_refund_cases_task makerspaces.tasks_membership.run_membership_renewals_task
        operations.tasks_admissions.sweep_membership_admissions_task events.reminders_payments.sweep_order_checkouts_task
        events.tasks_contributions.sweep_contributor_maintenance_task events.tasks_programme.sweep_admission_deadlines_task
        shop.tasks.sweep_shop_task machines.tasks_jobs.sweep_job_flow_task
        hardware_requests.tasks_loans.sweep_loan_pickups_task""",
    # Bills travel with their charge. An ID card that staff took back travels too and holds the next one back.
    # The provider poll only finds a charge that still has its provider's number, which a move clears.
    STATE: """
        payments.tasks.issue_missing_bills_task payments.tasks.run_gateway_poll_task
        events.tasks_id_cards.reconcile_event_id_cards_task events.staged_forms.tasks.reconcile_stage_forms_task
        managed_hosting.tasks.sweep_managed_hosting_task""",
    DUE: """
        payments.donations.tasks.raise_pledges_task machines.tasks_sessions.sweep_machine_sessions_task
        presence.tasks.expire_presence_sessions_task event_reimbursements.tasks.sweep_deadlines_task
        events.tasks.extend_event_series_task events.programme.broadcast_schedule.resume_scheduled_broadcasts
        makerspaces.tasks_station.purge_expired_operator_leases_task space_controls.tasks.run_space_schedules_task
        accounts.tasks.expire_pii_access_windows_task""",
    TELLS: """
        payments.donations.tasks.remind_perks_task operations.tasks_reminders.run_reminder_sweep_task
        hardware_requests.tasks.send_return_reminders_task integrations.notification_tasks.sweep_notification_outbox
        integrations.tasks_messaging.sweep_messaging_task notifications.tasks.sweep_member_push
        notifications.escalation.escalate_unseen_task events.approval_digest.send_approval_digests_task
        events.tasks_recovery.sweep_judging_notices_task card_designs.tasks.remind_photo_requests
        space_controls.tasks.send_announcement_emails_task managed_hosting.tasks.sweep_limit_thresholds_task
        operations.tasks_platform.run_platform_problem_checks_task devices.tasks.scan_offline_devices_task""",
    FILES: """
        admin_api.tasks.process_bulk_import_job admin_api.tasks.purge_expired_import_payloads
        audit.tasks.run_audit_attestation_task audit.tasks.run_audit_verification
        backup.tasks.cleanup_expired_restore_rollbacks_task backup.tasks.purge_expired_backup_archives_task
        backup.tasks.reconcile_backup_artifacts_task backup.tasks.reencrypt_archives_task
        backup.tasks.run_restore_drill_task backup.tasks.scheduled_deployment_backup_task
        backup.tasks.scheduled_space_backups_task backup.tasks_offsite.push_offsite_backups_task
        backup.tasks_space_restore.resume_space_restores_task
        card_designs.tasks.purge_expired_card_job_results card_designs.tasks.refresh_wallet_passes
        card_designs.tasks.resume_card_jobs data_export.subject_tasks.sweep_subject_exports_task
        data_export.tasks.purge_expired_exports_task data_export.tasks.run_data_export_task
        devices.tasks.adapter_media_sweep_task devices.tasks.adapter_safety_sweep_task
        devices.tasks.adapter_webhook_sweep_task devices.tasks.purge_adapter_recordings_task
        encryption.rekey_tasks.advance_key_jobs_task
        events.certificates.tasks.resume_batches events.certificates.tasks.resume_certificates
        events.staged_forms.tasks.recover_stage_files_task events.staged_forms.tasks.sweep_stage_file_retention_task
        events.submissions.integrity_jobs.sweep_integrity_checks_task
        events.submissions.storage_reconcile.reconcile_event_storage_task
        events.tasks_assets.reconcile_asset_obligations_task events.tasks_assets.sweep_asset_deadlines_task
        events.tasks_assets.sweep_asset_retention_task events.tasks_assets.sweep_asset_work_task
        events.tasks_cloud.cleanup_programme_receipts_task
        events.tasks_cloud.resume_certificates_task
        events.tasks_cloud.sweep_asset_lifecycle_task events.tasks_cloud.sweep_stage_file_retention_task
        events.tasks_recovery.sweep_print_cleanup_task
        evidence.tasks.cleanup_abandoned_evidence_uploads_task evidence.tasks.sweep_evidence_retention_task
        hardware_requests.tasks_replay.cleanup_replay_commands_task inventory.tasks.snapshot_stock_task
        integrations.tasks_messaging.canonical_retention_task
        makerspaces.tasks.cleanup_public_page_assets_task makerspaces.tasks.refresh_github_contributions_task
        operations.tasks.finalize_report_rollups_task operations.tasks_report_schedules.run_report_schedules_task
        operations.cloud_jobs.maintenance.cleanup_staging operations.cloud_jobs.maintenance.refresh_storage
        operations.cloud_jobs.maintenance.sample_storage
        payments.event_payouts.tasks.recover_finance_work_task payments.event_payouts.tasks.sweep_retention_task
        tenant_migration.tasks.cleanup_abandoned_import_objects_task tenant_migration.tasks.cleanup_expired_import_jobs_task
        tenant_migration.tasks.cleanup_refused_tenant_dump_artifacts_task
        tenant_migration.tasks.resume_expired_finalizing_import_jobs_task
        tenant_migration.tasks.run_import_job_task tenant_migration.tasks.run_migration_export_job_task
        tenant_migration.tasks.stage_import_job_task tenant_migration.tasks.sweep_tenant_migration_artifacts_task""",
    SERVER: """
        accounts.saved_details.tasks.process_saved_details accounts.tasks.drain_password_reset_envelopes_task
        accounts.tasks.purge_auth_challenges_task accounts.tasks.purge_deleted_accounts_task
        accounts.tasks_channel_usage.flush_channel_usage_task accounts.tasks_login_security.purge_login_security_task
        accounts.tasks_security_alerts.recover_security_alerts_task apiclients.tasks.flush_api_client_usage_task
        hosting_requests.tasks.sweep_hosting_requests_task integrations.destination_health.disable_dead_destinations_task
        integrations.tasks_messaging_settings.wipe_messaging_credentials_task""",
}

#: The functions that run several steps, and why each step may run (`ASKS`: the function named in `ASKING`).
COLLECTIONS = {
    "payments.tasks.rebuild_refund_cases_task": {
        "rebuild_missed_refund_cases": ASKS,
        # Staff approved it, the provider sees one key per refund, and a move clears the wish to send it.
        "resume_refund_dispatches": STATE},
    "payments.refund_case_sweeper.rebuild_missed_refund_cases": {
        "sweep_missing_loan_charges": ASKS, "_release_cancelled_charges": ASKS, "retry_term_ends": ASKS,
        "sweep_paid_donations": ASKS, "missed_admission_cases": ASKS, "_open_late_membership_cases": ASKS,
        "_rebuild_registration_cases": ASKS, "_repeat_steps": ASKS, "order_steps": ASKS, "programme_steps": ASKS,
        "job_steps": ASKS, "missed_membership_cases": ASKS,
        "sweep_auto_drafts": "a draft of a purchase; staff order it"},
    "makerspaces.tasks_membership.run_membership_renewals_task": {
        "run_membership_renewals": DUE, "_run_related_sweeps": STEPS},
    "makerspaces.tasks_membership._run_related_sweeps": {
        "run_guest_pass_sweeps": STEPS, "run_sweep": FILES, "run_freeze_resumes": DUE, "send_join_followups": TELLS,
        "send_open_notices": TELLS, "send_details_reminders": TELLS, "run_warranty_notices": TELLS,
        "run_notice_announcements": TELLS},
    "makerspaces.guest_pass_sweeps.run_guest_pass_sweeps": {
        "ended_invites": DUE, "expire_due_passes": DUE, "sweep_missed": ASKS, "send_expiring_notices": TELLS,
        "record_outstanding_at_pass_end": TELLS, "reconcile_space": ASKS},
    "makerspaces.membership_admission_payments.sweep_admissions": {
        "close_admission": DUE, "_complete_paid_admission": STATE, "resume_after_payment": STATE,
        "_keep_for_payer": STATE, "_release_stranded": STATE, "after_the_sweep": STATE, "sweep_join_order": DUE},
    "events.reminders_payments.sweep_order_checkouts_task": {
        "due_expiries": DUE, "expire": DUE, "due": DUE, "missed_settlements": STATE, "settle_paid_order": STATE,
        "due_seats": STATE, "retry_seat": STATE, "due_reminders": TELLS, "remind": TELLS},
    "events.tasks_contributions.maintain_tenant": {
        "resend_unsent_offers": ASKS, "expire": DUE, "escalate": TELLS, "contribution": TELLS, "help_notice": TELLS,
        "contribution_candidates": TELLS, "help_candidates": TELLS},
    "events.tasks_programme.sweep_admission_deadlines_task": {
        "_close_offers": DUE, "freeze_closed_applications": DUE, "renew_missed_offers": DUE, "expire_due": DUE,
        "resume_waitlist": STATE},
    "shop.tasks.sweep_shop_task": {
        "due_lapses": DUE, "lapse": DUE, "missed_settlements": STATE, "settle_paid_order": STATE,
        "due_reminders": TELLS, "remind": TELLS, "_record_sweep_failure": TELLS, "sweep_sale_costs": FILES},
    "machines.tasks_jobs.sweep_job_flow_task": {"run_job_flow_sweep": DUE, "reevaluate_held_heads": TELLS},
    "hardware_requests.tasks_loans.sweep_loan_pickups_task": {
        "expire_due_requests": DUE, "remind_expiring_pickups": TELLS},
}
#: What a collection uses besides its steps.
TOOLS = set("""
    admission_enabled app_is_tombstoned assess batch bounded fanout_tenant_write feature_enabled here_since _in_turn
    live_space_ids lock_makerspace module_enabled note_failure open_admission_refund open_due_case orders_seating pay_window rbac
    refund_sweep rotation runtime_active servable_queryset shared_task step_failed sweep_since timezone transaction
    _attempt Q""".split())

#: Where the question is asked.
ASKING = """
    payments.refund_case_sweeper.rebuild_missed_refund_cases payments.refund_membership_term.retry_term_ends
    payments.donations.tasks.sweep_paid_donations hardware_requests.tasks_loans.sweep_missing_loan_charges
    makerspaces.guest_pass_sponsoring.sweep_missed events.guest_pass_reconcile.reconcile_space
    events.transfer_resend.resend_unsent_offers events.charge_sweep.missed_steps events.refund_sweep.cancelled_events
""".split()


def _find(path):
    module, _, name = f"apps.{path}".rpartition(".")
    module = importlib.import_module(module)
    return module, inspect.unwrap(getattr(getattr(module, name), "run", getattr(module, name)))


def _names(path):
    """The functions of this project that `path` uses: its imports, those of its module, and its neighbours."""
    module, function = _find(path)
    function = getattr(function, "__func__", function)
    tree = ast.parse(textwrap.dedent(inspect.getsource(function)))
    outer = ast.parse(inspect.getsource(module)).body
    known = {node.name for node in outer if isinstance(node, ast.FunctionDef)}
    modules = set()
    for node in [*outer, *ast.walk(tree)]:
        if isinstance(node, ast.ImportFrom):
            names = {alias.asname or alias.name for alias in node.names}
            known |= names
            modules |= names & {"orders_seating", "pay_window", "refund_sweep"}
    used = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)} & known
    used |= {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)
             and isinstance(node.value, ast.Name) and node.value.id in modules}
    return {name for name in used if name in TOOLS or not name[0].isupper()} - TOOLS - {function.__name__}


def test_every_scheduled_task_says_why_it_may_run_in_a_moved_space():
    decided = [path for paths in TASKS.values() for path in paths.split()]
    scheduled = {task.path for task in all_declarations()} | {
        entry["task"] for entry in settings.CELERY_BEAT_SCHEDULE.values()}
    assert len(decided) == len(set(decided))
    assert {f"apps.{path}" for path in decided} == scheduled


@pytest.mark.parametrize("path", COLLECTIONS)
def test_every_step_of_a_collection_says_why_it_may_run_in_a_moved_space(path):
    assert _names(path) == set(COLLECTIONS[path])


@pytest.mark.parametrize("path", ASKING)
def test_a_step_that_repeats_a_lost_one_asks_when_the_space_came_here(path):
    _module, function = _find(path)
    source = inspect.getsource(function)
    assert "here_since(space)" in source or "only_from_here(" in source


def test_each_asking_step_is_covered():
    asking = {path.rpartition(".")[2] for path in ASKING}
    inside = {name for name, why in COLLECTIONS["payments.refund_case_sweeper.rebuild_missed_refund_cases"].items()
              if why == ASKS}  # these get the moment from the collection itself
    others = {name for path, steps in COLLECTIONS.items() for name, why in steps.items() if why == ASKS} - inside
    assert others <= asking
