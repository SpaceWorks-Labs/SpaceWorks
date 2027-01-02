"""Observe tenant DML in the application paths exercised by backend tests.

Diagnostics run on the same connection and with the same RLS binding. They do
not take locks or consume the application's cursor. An unfamiliar scoped SQL
shape is a finding, rather than an implicit exemption.
"""

import re
import sys
from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import cache, wraps
from unittest.mock import patch

from django.apps import apps
from django.db import connections
from django.db.models.query import ModelIterable
from django.http import HttpRequest

from apps.core import lock_order
from apps.core.makerspace_admission import ARCHIVED_AUTHORITIES, archived_authorities
from apps.tenant_rls.policies import _hops, q
from apps.tenant_rls.scope_registry import ROOT, _direct_paths, predicates
from tests.lock_order_tracker import (
    BEGIN, FINISH, LEXICAL, NAME, SAVEPOINT, _name, _peek, _production_site,
    _statements, _without_comments, observe_test_connections,
)
from tests.write_admission_children import watched_children


WRITE_ROLES = {"write"} | ARCHIVED_AUTHORITIES
ROOT_TABLE = "makerspaces_makerspace"
AUDIT_TABLE = "audit_auditlog"
RUNTIME_COMMANDS = {
    "apps.hardware_requests.management.commands.send_return_reminders",
    "apps.integrations.management.commands.flush_email_outbox",
    "apps.makerspaces.management.commands.recompute_storage",
    "apps.makerspaces.management.commands.reconcile_selfhost_domains",
    "apps.operations.management.commands.run_scheduled_tasks",
    "apps.payments.management.commands.issue_missing_bills",
}
PRODUCTION_ALLOWLIST = {
    **{
        ("core/lock_order.py", helper, "INSERT", table):
            "Admission initializes its own platform control or source-gate row before granting write authority."
        for helper in ("lock_makerspace_rows", "lock_makerspaces")
        for table in ("space_controls_spacecontrolstate", "tenant_migration_sourcemigrationgate")
    },
    ("accounts/channel_activity.py", "_record_web_session_day", "INSERT", "accounts_websessionactivityday"):
        "Deployment-local browser activity is omitted from tenant dumps and records even during migration or read-only.",
    **{
        (path, writer, operation, table): reason
        for path, writer, table, reason in (
            ("accounts/channel_usage.py", "_upsert", "accounts_channelusageday",
             "Deployment-local call counts are omitted from every tenant dump; the flush is source-gate exempt."),
            ("accounts/device_activity.py", "record_device_activity", "accounts_deviceactivityday",
             "Deployment-local grant activity is omitted from tenant dumps and records even during migration or read-only."),
        )
        for operation in ("INSERT", "UPDATE")
    },
    ("apiclients/person_auth.py", "_record_activity", "UPDATE", "apiclients_personalaccesstoken"):
        "Authentication only stamps last use on a deployment-local credential omitted from portable dumps.",
    ("space_controls/superadmin_bypass.py", "allows", "INSERT", AUDIT_TABLE):
        "The gate records a verified superadmin bypass while deciding admission.",
    ("audit/control_log.py", "audit_control_log_entry", "INSERT", AUDIT_TABLE):
        "The LogEntry signal appends an audit receipt for an already authorized control action.",
    ("devices/services_integration_reports.py", "_record_gated_refusal", "INSERT", AUDIT_TABLE):
        "Append-only security receipt for an already refused report; a source freeze is itself a refusal.",
    **{
        (path, function, "INSERT", AUDIT_TABLE):
            "The receipt of finished work reaches a space that was paused or archived meanwhile (core/closing_receipt)."
        for path, function in (("makerspaces/member_register_bulk.py", "_record_summary"),
                               ("makerspaces/membership_admission_bulk.py", "_record_summary"),
                               ("integrations/mail_providers/probe_space.py", "_record_probe"),
                               ("analytics/grafana_live.py", "check_connection"),
                               ("analytics/grafana_live.py", "embed"))
    },
    ("accounts/services_tokens.py", "revoke_device_grant", "UPDATE", "integrations_pushdevice"):
        "Signing a device out ends its notifications, also while one of the person's spaces is stopped or moved.",
    ("accounts/credential_revocation_helpers.py", "revoke_authentication", "UPDATE", "integrations_pushdevice"):
        "Ending every session ends the notifications of those devices, also while a space is stopped or moved.",
    **{
        ("managed_hosting/extra_payments.py", function, "INSERT", AUDIT_TABLE):
            "The platform gives back a hosting payment it holds; the receipt is owed to a paused space as well."
        for function in ("refund_extra_payment", "_finish")
    },
    ("payments/services_refunds.py", "_record_unknown_outcome", "INSERT", AUDIT_TABLE):
        "An already dispatched refund may have moved money; reconciliation needs the receipt during quiescence.",
    **{
        (path, function, operation, table): reason
        for path, function, operation, table, reason in (
            ("accounts/attestation.py", "create_challenge", "INSERT", "accounts_deviceattestationchallenge",
             "A challenge for an app that is not signed in yet belongs to the deployment; it is omitted from every dump."),
            ("accounts/attestation.py", "consume_attestation_challenge", "UPDATE", "accounts_deviceattestationchallenge",
             "Spending a challenge stops its second use, also where the app's space is stopped or moved."),
            ("accounts/anonymous_auth_retention.py", "purge_anonymous_auth_rows", "DELETE",
             "accounts_deviceattestationchallenge", "Long-expired challenges go whatever state the app's space is in."),
            ("accounts/apple_credentials.py", "store_refresh_credential", "INSERT", "accounts_applerefreshcredential",
             "The sign-in key belongs to the person, not to a space, and is needed to revoke it at Apple later."),
            ("accounts/apple_credentials.py", "store_refresh_credential", "UPDATE", "accounts_applerefreshcredential",
             "A newer sign-in replaces the person's own key under the lock of the account."),
            ("accounts/apple_revocation.py", "revoke_one", "DELETE", "accounts_applerefreshcredential",
             "A key that Apple has revoked is removed, also while a space of the person is stopped or moved."),
            ("integrations/messaging/senders.py", "wipe_retired_credentials", "UPDATE",
             "integrations_messagingsendercredential",
             "Secrets retired 14 days ago are wiped in every space, a stopped or moved one included."),
            ("tenant_migration/services_export_job.py", "run_migration_export_job", "UPDATE",
             "tenant_migration_tenantmigrationexportjob",
             "The run that froze the space notes the digest of its own archive; the row is omitted from the export."),
        )
    },
    ("accounts/pii_access.py", "_open", "INSERT", "accounts_platformpiiaccessgrant"):
        "Opening a reauthenticated platform PII window changes deployment authority only.",
    ("accounts/pii_access.py", "_close", "UPDATE", "accounts_platformpiiaccessgrant"):
        "Closing an omitted platform grant must work during quiescence, including lazy expiry on reads.",
    ("accounts/pii_access.py", "_record_opened", "INSERT", AUDIT_TABLE):
        "The platform reveal must leave its required receipt in each affected space.",
    ("accounts/pii_access.py", "_record_closed", "INSERT", AUDIT_TABLE):
        "The platform close or expiry and its tenant-visible receipt must commit together during quiescence.",
    ("accounts/security_not_me_links.py", "_end_invitations", "UPDATE", "accounts_staffinvitation"):
        "Securing an account ends the invitations it sent under the space row lock, also while the space is stopped.",
    ("accounts/security_not_me_links.py", "_end_invitations", "INSERT", AUDIT_TABLE):
        "Records the invitation that securing an account ended in the same locked transaction.",
    **{
        ("accounts/security_not_me_links.py", "_revoke", "UPDATE", table):
            "Securing an account ends what it left behind, row by row; a refused one is kept dead by security_not_me_left."
        for table in (
            "events_membercalendarfeed", "events_personalcalendarfeed", "bookings_bookingcalendarfeed",
            "maintenance_maintenancecalendarfeed", "notifications_browseralertsubscription",
            "notifications_browserfirebaseregistration",
        )
    },
    ("tenant_migration/views_admission_export.py", "get", "INSERT", AUDIT_TABLE):
        "Source-only disclosure and export reads remain auditable while the export holds the tenant frozen.",
    ("tenant_migration/admission.py", "approve_closure", "INSERT", AUDIT_TABLE):
        "The source operator's exact-closure approval is deployment coordination omitted from the export.",
    ("tenant_migration/admission.py", "revoke_approval", "INSERT", AUDIT_TABLE):
        "Revoking a source-only disclosure approval records the operator decision in the same transaction.",
    ("tenant_migration/source_gate_quiesce.py", "mark_quiesced", "UPDATE", "tenant_migration_sourcemigrationgate"):
        "Transitions the drained gate under the exclusive source lock and verified fence.",
    ("tenant_migration/source_gate_quiesce.py", "mark_quiesced", "INSERT", AUDIT_TABLE):
        "Appends the exclusive-lock quiescence receipt.",
    ("tenant_migration/source_gate_release.py", "release_after_copy_capture", "INSERT", AUDIT_TABLE):
        "The copy-capture owner records release of its freeze under the exclusive source lock.",
    ("tenant_migration/source_gate_release.py", "_reopen", "UPDATE", "tenant_migration_sourcemigrationgate"):
        "Reopens the gate row that the failing run itself froze, under the row lock, after its owner and token matched.",
    ("tenant_migration/source_gate_release.py", "release_failed_run", "INSERT", AUDIT_TABLE):
        "A failed run records the end of its own freeze under the exclusive source lock.",
    **{
        (path, function, "INSERT", AUDIT_TABLE): reason
        for path, functions, reason in (
            ("tenant_migration/tenant_dump_capture.py",
             ("request_tenant_dump_capture", "_complete_capture", "_fail_capture"),
             "Capture control receipts are source-only, including completion before the capture freeze is released."),
            ("tenant_migration/tenant_dump_derivation.py", ("_complete_derivation", "_fail_derivation"),
             "The source-only receipt records the outcome of building an artifact from immutable capture bytes."),
            ("tenant_migration/tenant_dump_publication.py",
             ("publish_tenant_dump", "_refuse_locked", "_discard_failed_registration"),
             "The source-only receipt journals publication, refusal or cleanup of the artifact."),
            ("tenant_migration/selfhost_move.py", ("decide", "start_export", "_finish", "discard_artifact"),
             "Source-only platform move coordination includes export outcomes and cleanup after quiescence."),
        )
        for function in functions
    },
    ("tenant_migration/views_selfhost_moves_platform.py", "get", "INSERT", AUDIT_TABLE):
        "The signed archive download appends a source-only receipt while the source is quiesced.",
    **{("data_export/services.py", step, verb, table): "The move's finished archive is handed out under its own freeze."
       for step in ("issue_download_token", "_claim_download")
       for verb, table in (("UPDATE", "data_export_dataexportjob"), ("INSERT", AUDIT_TABLE))},
    **{("data_export/tasks.py", "_retire_export", verb, table): "An expired archive of a frozen or moved space is deleted."
       for verb, table in (("UPDATE", "makerspaces_makerspace"), ("DELETE", "data_export_dataexportjob"),
                           ("DELETE", "tenant_migration_tenantmigrationexportjob"), ("INSERT", AUDIT_TABLE))},
    **{("operations/report_file_closed.py", "retire_closed_file", verb, table):
       "An expired scheduled-report file of a frozen or moved space is deleted."
       for verb, table in (("UPDATE", "operations_reportdelivery"), ("DELETE", "operations_reportfilecleanup"),
                           ("INSERT", AUDIT_TABLE))},
    **{("operations/report_export_closed.py", "retire_closed_export", verb, table):
       "An expired report export of a frozen or moved space is deleted."
       for verb, table in (("DELETE", "operations_reportexportjob"), ("DELETE", "operations_reportfilecleanup"),
                           ("INSERT", AUDIT_TABLE))},
    ("tenant_migration/selfhost_move_notifications.py", "notify_status", "INSERT", "notifications_notification"):
        "The space is told how its move export ended while it is still frozen for the move.",
    ("tenant_migration/selfhost_move_notifications.py", "notify_status", "INSERT", "notifications_notificationinboxrow"):
        "The managers' own copy of that notice follows the commit under the source gate (legacy_inbox, tenant_write), "
        "which refuses a frozen space, and a paused one outside the platform's own control routes.",
    ("tenant_migration/selfhost_move_heartbeat.py", "beat", "UPDATE", "tenant_migration_selfhostmoverequest"):
        "progress time of a running move export: platform move coordination, written while the space is frozen",
    ("tenant_migration/selfhost_move.py", "decide", "UPDATE", "tenant_migration_selfhostmoverequest"):
        "The platform's answer to a move request is source-only coordination, omitted from the export.",
    ("tenant_migration/selfhost_move.py", "discard_artifact", "UPDATE", "tenant_migration_selfhostmoverequest"):
        "Removing an exported file only clears its path on the source-only request, also after the space is closed.",
    ("tenant_migration/admin_selfhost_move.py", "_download", "INSERT", AUDIT_TABLE):
        "The control-panel archive download appends a source-only receipt while the source is quiesced.",
    ("tenant_migration/admission.py", "approve_closure", "INSERT", "tenant_migration_disclosureclosureapproval"):
        "The source operator's exact-closure approval is deployment coordination omitted from the export.",
    ("tenant_migration/admission.py", "revoke_approval", "UPDATE", "tenant_migration_disclosureclosureapproval"):
        "Withdrawing a source-only disclosure approval changes deployment coordination only.",
    **{
        ("tenant_migration/cutover.py", "reopen_source_without_receipt", operation, table):
            "A superadmin reopens a source whose target is gone, under the exclusive source lock (decision 2269)."
        for operation, table in (("UPDATE", ROOT_TABLE), ("UPDATE", "tenant_migration_migratedouthandoff"),
                                 ("INSERT", AUDIT_TABLE))
    },
    **{
        (path, function, operation, table): reason
        for path, function, operation, table, reason in (
            ("backup/space_restore_services.py", "transition", "UPDATE", "backup_makerspacerestoreoperation",
             "The restore moves its own control row between stages, also while the space is paused for it."),
            *(("backup/space_restore_services.py", "request_restore", "INSERT", table,
               "A superadmin asks for a restore of a space that may be paused or archived; the source gate taken "
               "first refuses a frozen one.")
              for table in ("backup_makerspacerestoreoperation", AUDIT_TABLE)),
            ("backup/space_restore_services.py", "confirm_restore", "INSERT", AUDIT_TABLE,
             "A superadmin confirms a restore of a space that may be paused or archived, under its source gate."),
            ("backup/space_restore_services.py", "abort_restore", "INSERT", AUDIT_TABLE,
             "A superadmin cancels a restore of a space in any state; the receipt commits with the stage."),
            ("backup/space_restore_services.py", "fail", "INSERT", AUDIT_TABLE,
             "A failed restore records its end although the space may still be closed for it."),
            ("notifications/emit.py", "write_while_closed", "INSERT", "notifications_notification",
             "The space is told how its restore ended, also when it stays paused."),
            ("backup/services_archives.py", "create_archive", "INSERT", "backup_backuparchive",
             "A backup only reads the space; a paused or archived space is still backed up."),
            ("backup/services_archives.py", "create_archive", "INSERT", AUDIT_TABLE,
             "The backup request is recorded for a paused or archived space too."),
            # The build's own status writes take no source gate on purpose: spaces copied together are already closed
            # when `_claim_archive` runs (`space_pause.together`), a paused space is still backed up, and a failure
            # refused by a move's freeze would leave the archive running for ever. A move omits these rows.
            *(("backup/services_archive_claims.py", step, "UPDATE", "backup_backuparchive",
               "A backup records its own progress while its space is closed for the copy.")
              for step in ("_claim_archive", "_claim_promotion")),
            ("backup/services_archives.py", "_commit_archive_available", "UPDATE", "backup_backuparchive",
             "A backup records its own progress while its space is closed for the copy."),
            ("backup/services_archives.py", "_commit_archive_available", "INSERT", AUDIT_TABLE,
             "A finished backup is recorded whatever state the space is in by then."),
            ("backup/services_archive_failures.py", "_commit_archive_failed", "UPDATE", "backup_backuparchive",
             "A backup refused because its space is closed still records that it failed."),
            ("backup/services_archive_failures.py", "_commit_archive_failed", "INSERT", AUDIT_TABLE,
             "The failure is recorded for a space that is closed, paused or moving."),
            ("backup/services_archive_failures.py", "discard_upload_leftovers", "UPDATE", "backup_backuparchive",
             "A failed backup's own unfinished files are removed and only its own backup row notes it, also for a space that "
             "is closed or has moved out; proved by tests/backup/test_dead_build_sweep.py."),
            ("backup/views_drills.py", "post", "INSERT", AUDIT_TABLE,
             "A drill only reads the space's backup, so its request is recorded for a paused or archived space too; "
             "the view's gate refuses a frozen one."),
            *(("makerspaces/storage_reservation_uploads.py", step, "UPDATE", "makerspaces_storagequotareservation",
               "A purged space has no row left to admit and only its receipt goes on; `_lock_space` admits a living one.")
              for step in ("_claim_upload", "_finish_upload")),
            # Decision 2477. `_purge_archive` is reached only from the daily expiry; nothing a person starts calls it.
            *(("backup/services_access.py", "_purge_archive", operation, table,
               "Retention is a promise: an expired backup ends in a paused, archived, closed or moved-out space too; "
               "a running move waits (_prunable_archives).")
              for operation, table in (("DELETE", "backup_backuparchive"), ("UPDATE", "backup_backuparchive"),
                                       ("INSERT", AUDIT_TABLE))),
            *(("backup/object_restore_cleanup.py", "_delete_locked", operation, table,
               "The seven-day copies of a server restore end in a closed space too, as 2477 says for backups; "
               "a running move or import waits (_clean_row).")
              for operation, table in (("DELETE", "backup_restorerollbackobject"), ("UPDATE", ROOT_TABLE),
                                       ("INSERT", AUDIT_TABLE))),
            ("backup/services_access.py", "_claim_download", "UPDATE", "backup_backuparchive",
             "Spending a download link changes the archive row only, never the space."),
            ("backup/services_access.py", "_claim_download", "INSERT", AUDIT_TABLE,
             "A download of a space archive is recorded whatever state the space is in."),
            # Decisions 2285 and 2302: the organisation's card leaves a closed or migrated-out space, which has
            # no writer to admit (its gate stays shut), and a purge may have only a closed space to leave it in.
            ("card_designs/org_default_home.py", "_save_leaving_closed", "UPDATE", "card_designs_carddesign",
             "Only the card's own row leaves a closed space; its pictures and counts there are not written."),
            ("card_designs/org_default_home.py", "_save_leaving_closed", "UPDATE", "card_designs_carddesignasset",
             "A purge carries the card's pictures out of the space before that space is deleted."),
            ("card_designs/org_default_home.py", "_record_in_closed_space", "INSERT", AUDIT_TABLE,
             "A purge whose only other owned space is closed records the move there."),
            ("data_export/subject_services.py", "record_failure", "INSERT", AUDIT_TABLE,
             "A person's own export works in a paused space (decision 2365), so its failure is recorded there."),
        )
    },
    **{
        (path, function, operation, table): (
            "A superadmin replaces a key also in a suspended, archived or paused space; encryption/rotation_gate "
            "holds the source gate and refuses it during a copy.")
        for path, function, operation, table in (
            ("encryption/rotation.py", "start_dek_rotation", "UPDATE", "encryption_makerspaceencryptionkey"),
            ("encryption/rotation.py", "start_dek_rotation", "INSERT", "encryption_makerspaceencryptionkey"),
            ("encryption/rotation.py", "start_dek_rotation", "INSERT", "encryption_keyrotationjob"),
            ("encryption/rotation.py", "start_dek_rotation", "INSERT", AUDIT_TABLE),
            # The same rotation's key receipt: its call chain is longer than the recorded frames, so it is named here.
            ("encryption/services.py", "_publish_rotation", "INSERT", AUDIT_TABLE),
            ("encryption/rotation.py", "start_search_key_rotation", "INSERT", "encryption_makerspacesearchkey"),
            ("encryption/rotation.py", "start_search_key_rotation", "INSERT", "encryption_keyrotationjob"),
            ("encryption/rotation.py", "start_search_key_rotation", "INSERT", AUDIT_TABLE),
            ("encryption/key_notifications.py", "notify", "INSERT", "notifications_notification"),
            # The background half of the same change; `rekey_tasks.advance_running` holds the source gate for each step.
            ("encryption/rekey_tasks.py", "advance", "UPDATE", "encryption_keyrotationjob"),
            ("encryption/rekey_rows.py", "reencrypt_rows", "UPDATE", "events_eventregistration"),
            ("encryption/rekey_rows.py", "reencrypt_rows", "UPDATE", "hardware_requests_hardwarerequest"),
            ("encryption/rekey_finish.py", "_retire_old_versions", "UPDATE", "encryption_makerspaceencryptionkey"),
            ("encryption/rekey_finish.py", "_retire_old_versions", "INSERT", AUDIT_TABLE),
            ("encryption/rekey_finish.py", "_close", "UPDATE", "encryption_keyrotationjob"),
            ("encryption/rekey_finish.py", "finish", "INSERT", AUDIT_TABLE),
        )
    },
    **{
        ("encryption/publishable_keys.py", "rotate_publishable_key", operation, table): (
            "A leaked browser key is replaced also in a suspended, archived, paused or read-only space; "
            "encryption/rotation_gate holds the source gate and refuses it during a copy or after a move.")
        for operation, table in (
            ("INSERT", "encryption_retiredpublishablekey"),
            ("UPDATE", "makerspaces_makerspace"),
            ("INSERT", AUDIT_TABLE),
        )
    },
    ("encryption/signals.py", "remove_deleted_source_indexes", "DELETE", "encryption_piiblindindex"):
        "Post-delete cleanup removes only the deleted object's derived index entries in the deleting transaction.",
    ("apiclients/telemetry.py", "_bulk_update_observations", "UPDATE", "apiclients_apiclient"):
        "The usage flush only advances deployment-local last-seen telemetry; it grants no client authority.",
    ("hosting_requests/retention.py", "_redact_batch", "UPDATE", "hosting_requests_hostingrequest"):
        "Platform retention erases applicant PII from omitted hosting records, including invitations from frozen spaces.",
    ("integrations/notification_ingress.py", "_journal", "INSERT", "integrations_notificationingress"):
        "Authenticated provider receipts must be committed during a freeze so STOP protection and replay survive it.",
    ("integrations/notification_ingress.py", "_journal", "INSERT", AUDIT_TABLE):
        "Append-only receipt of the authenticated, durably journaled callback; tenant effects replay separately.",
    ("integrations/notification_ingress.py", "_protect_locked", "UPDATE", "integrations_notificationingress"):
        "Persists the sender protection result independently of gated tenant delivery effects.",
    ("integrations/notification_ingress.py", "_process_serialized", "UPDATE", "integrations_notificationingress"):
        "Advances the platform journal's replay state, including recording that tenant admission was refused.",
    ("integrations/notification_ingress.py", "recover", "UPDATE", "integrations_notificationingress"):
        "Records the retry time for an unavailable receipt without applying any tenant effects.",
    ("integrations/notification_retention.py", "_delete_batch", "DELETE", "integrations_notificationingress"):
        "Expires processed deployment-local replay receipts after the retention and reconciliation checks.",
    ("managed_hosting/billing.py", "create_invoice", "INSERT", "managed_hosting_hostinginvoice"):
        "The verified platform operator writes a platform receivable under the space row lock.",
    ("managed_hosting/billing.py", "create_invoice", "INSERT", AUDIT_TABLE):
        "Records the platform invoice's issue in the same platform billing transaction.",
    ("managed_hosting/billing.py", "record_payment", "UPDATE", "managed_hosting_hostinginvoice"):
        "The verified platform operator records offline money already received, including for a stopped space.",
    ("managed_hosting/billing.py", "record_payment", "INSERT", AUDIT_TABLE):
        "Records the verified platform operator's offline receipt in the same locked transaction.",
    ("managed_hosting/billing.py", "void", "UPDATE", "managed_hosting_hostinginvoice"):
        "The verified platform operator voids a locked platform receivable, including for a stopped space.",
    ("managed_hosting/billing.py", "void", "INSERT", AUDIT_TABLE):
        "Records the verified platform operator's void in the same locked transaction.",
    ("managed_hosting/hosting_type.py", "set_type", "INSERT", "managed_hosting_spacehostingtype"):
        "Records the platform hosting classification while holding the referenced space's row lock.",
    ("managed_hosting/hosting_type.py", "set_type", "UPDATE", "managed_hosting_spacehostingtype"):
        "Changes the platform hosting classification while holding the referenced space's row lock.",
    ("managed_hosting/hosting_type.py", "set_type", "INSERT", AUDIT_TABLE):
        "Records a platform hosting classification change in its locked transaction.",
    ("managed_hosting/plans.py", "assign", "INSERT", "managed_hosting_spaceplanassignment"):
        "Assigns a platform hosting plan to an existing space under its row lock, including stopped spaces.",
    ("managed_hosting/plans.py", "assign", "UPDATE", "managed_hosting_spaceplanassignment"):
        "Updates the platform hosting plan under the referenced space's row lock.",
    ("managed_hosting/plans.py", "assign", "INSERT", AUDIT_TABLE):
        "Records the authorized platform plan assignment in the same transaction.",
    ("managed_hosting/plans.py", "unassign", "DELETE", "managed_hosting_spaceplanassignment"):
        "Removes a platform plan assignment under the referenced space's row lock.",
    ("managed_hosting/plans.py", "unassign", "INSERT", AUDIT_TABLE):
        "Records the authorized platform plan removal in the same transaction.",
    ("managed_hosting/limit_services.py", "_apply_overrides", "UPDATE", ROOT_TABLE):
        "The verified platform operator sets hosting limits on the locked space row, including for a stopped space.",
    ("managed_hosting/limit_services.py", "_apply_overrides", "INSERT", AUDIT_TABLE):
        "Records the platform operator's limit change in the same locked transaction.",
    ("space_controls/announcements.py", "create", "INSERT", "space_controls_platformannouncementtarget"):
        "The platform superadmin assigns audience references for a deployment announcement.",
    ("space_controls/schedule_mail.py", "_send_reminder_locked", "UPDATE", "space_controls_spacecontrolstate"):
        "Marks a platform archive or purge reminder on the already locked schedule, including archived spaces.",
    ("space_controls/tasks.py", "_record_schedule_failure", "UPDATE", "space_controls_spacecontrolstate"):
        "Records retry timing on the same unchanged platform lifecycle schedule after a failed step.",
    ("space_controls/tasks.py", "_record_schedule_failure", "INSERT", AUDIT_TABLE):
        "Appends the lifecycle scheduler's failure receipt even when its target is already archived.",
    ("space_controls/services_access.py", "locked_state", "INSERT", "space_controls_spacecontrolstate"):
        "Initializes platform control state after locking the referenced space, including stopped spaces.",
    ("space_controls/services_access.py", "suspend", "UPDATE", ROOT_TABLE):
        "The verified platform operator pauses an active space under its lifecycle lock.",
    ("space_controls/services_access.py", "_clear_suspension", "UPDATE", ROOT_TABLE):
        "The platform lifecycle operation restores a paused space under its row lock.",
    **{
        (path, function, operation, table): reason
        for path, functions, operation, table, reason in (
            ("space_controls/services_access.py", ("suspend", "_clear_suspension", "set_read_only", "lift_read_only"),
             "UPDATE", "space_controls_spacecontrolstate", "Updates locked platform state to apply or lift a restriction."),
            ("space_controls/services_access.py", ("suspend", "unsuspend", "set_read_only", "lift_read_only"),
             "INSERT", AUDIT_TABLE, "Appends the platform's authorized restriction change receipt."),
            ("space_controls/services_schedule.py", ("schedule", "_clear", "_runner", "schedule_purge_after_archive", "run_archive"),
             "UPDATE", "space_controls_spacecontrolstate", "Updates the platform lifecycle schedule under its row lock."),
            ("space_controls/services_schedule.py", ("schedule", "cancel", "_runner", "schedule_purge_after_archive", "run_archive", "run_purge"),
             "INSERT", AUDIT_TABLE, "Appends the lifecycle scheduling decision or outcome for the referenced space."),
        )
        for function in functions
    },
    ("makerspaces/lifecycle_archive.py", "_archive_locked", "UPDATE", ROOT_TABLE):
        "The superadmin's lifecycle operation closes a space under its row lock, also while it is paused.",
    ("makerspaces/lifecycle_archive.py", "_archive_locked", "INSERT", AUDIT_TABLE):
        "Records the authorized archive in the same lifecycle transaction.",
    **{
        ("makerspaces/archive_requests.py", function, operation, table): reason
        for function, operation, table, reason in (
            ("_resolve", "UPDATE", "makerspaces_makerspacearchiverequest",
             "The superadmin decides the request on the locked space, also while it is paused."),
            ("approve", "INSERT", AUDIT_TABLE, "Records the approval in the archive's own transaction."),
            ("direct_archive", "INSERT", AUDIT_TABLE, "Records the approval a direct archive implies, in its transaction."),
            ("decline", "INSERT", AUDIT_TABLE, "Records the superadmin's refusal under the space row lock."),
        )
    },
    **{
        (path, function, "UPDATE", table): "Archiving or unarchiving retires unsent messages under the space row lock."
        for path, function, table in (
            ("space_controls/held_mail.py", "cancel_held_mail", "integrations_emaillog"),
            ("space_controls/held_mail.py", "close_unknown_mail", "integrations_emaillog"),
            ("space_controls/held_notices.py", "_envelopes", "integrations_notificationdelivery"),
            ("space_controls/held_notices.py", "_envelopes", "integrations_notificationenvelope"),
            ("space_controls/held_notices.py", "_room_messages", "integrations_notificationdeliverylog"),
            ("space_controls/held_notices.py", "_browser_wakeups", "notifications_browserfirebaseregistration"),
        )
    },
    **{
        (path, function, "INSERT", AUDIT_TABLE): "Records the retired messages in the same lifecycle transaction."
        for path, function in (
            ("space_controls/held_mail.py", "cancel_held_mail"), ("space_controls/held_mail.py", "close_unknown_mail"),
            ("space_controls/held_notices.py", "cancel_held_notices"),
        )
    },
    ("makerspaces/subdomain_decisions.py", "_decided", "UPDATE", "makerspaces_subdomainrequest"):
        "The superadmin can refuse the request of a closed space; an approval is admitted by its caller.",
    ("makerspaces/subdomain_decisions.py", "reject", "INSERT", AUDIT_TABLE):
        "Records the superadmin's refusal under the space row lock.",
    ("accounts/staff_account_lifecycle.py", "record_in_spaces", "INSERT", AUDIT_TABLE):
        "A platform restriction must be recorded in every space of the person, closed ones included, under their row locks.",
    ("makerspaces/lifecycle_archive.py", "unarchive", "UPDATE", ROOT_TABLE):
        "The superadmin's lifecycle operation brings an archived space back into servability under its row lock.",
    ("space_controls/views_lifecycle.py", "_record_unarchive_cancel", "INSERT", AUDIT_TABLE):
        "Unarchiving cancels the leftover purge schedule; its receipt commits under the same row lock.",
    ("makerspaces/lifecycle_archive.py", "unarchive", "INSERT", AUDIT_TABLE):
        "Records the authorized unarchive in the same lifecycle transaction.",
    ("tenant_migration/cutover.py", "retire_source", "UPDATE", ROOT_TABLE):
        "Exclusive source-gate owner archives the quiesced source as part of signed cutover.",
    ("tenant_migration/cutover.py", "retire_source", "INSERT", AUDIT_TABLE):
        "Records the authorized source cutover and archive under the exclusive source lock.",
    ("tenant_migration/cutover.py", "retire_source", "INSERT", "tenant_migration_migratedouthandoff"):
        "Persists the signed handoff for a quiesced source under the exclusive source lock.",
    ("tenant_migration/cutover.py", "reopen_source", "UPDATE", ROOT_TABLE):
        "Exclusive source-gate owner restores servability only after verifying the target abort receipt.",
    ("tenant_migration/cutover.py", "reopen_source", "INSERT", AUDIT_TABLE):
        "Records the authorized source reopen under the exclusive source lock.",
    ("tenant_migration/cutover.py", "reopen_source", "UPDATE", "tenant_migration_migratedouthandoff"):
        "Binds the verified target abort receipt to the exclusive-lock source handoff.",
    ("tenant_migration/object_promotion.py", "_mark_promoted_and_charge", "UPDATE", ROOT_TABLE):
        "The import counts the file of its own target, which is still importing (require_importing) and locked.",
    ("tenant_migration/object_promotion.py", "_fence_failed_promotion", "UPDATE", ROOT_TABLE):
        "A failed file gives its bytes back to the locked target, which admits no ordinary write.",
    ("tenant_migration/object_import.py", "rollback_import_objects", "UPDATE", ROOT_TABLE):
        "A dead import gives each counted file back once to its locked importing or aborted target.",
    ("tenant_migration/target_cutover.py", "_activate_target_transaction", "UPDATE", ROOT_TABLE):
        "Rotates imported loan authority and publishes the locked target after verifying signed cutover.",
    ("tenant_migration/target_cutover.py", "_abort_target_transaction", "UPDATE", ROOT_TABLE):
        "Marks only the locked importing target aborted before rollback of its objects.",
    ("tenant_migration/target_cutover.py", "_activate_target_transaction", "INSERT", AUDIT_TABLE):
        "Appends the verified target activation receipt in the same transaction.",
    ("tenant_migration/target_cutover.py", "_abort_target_transaction", "INSERT", AUDIT_TABLE):
        "Appends the authorized target abort receipt in the same transaction.",
    ("tenant_migration/cutover_authority.py", "record_command_archive", "UPDATE", "tenant_migration_sourcemigrationgate"):
        "Records a command-line archive under the exclusive source lock and its live owner and fence.",
    ("tenant_migration/cutover_authority.py", "record_command_archive", "INSERT", AUDIT_TABLE):
        "Appends the receipt of a recorded command-line archive in the same transaction.",
    **{
        ("tenant_migration/source_gate.py", function, operation, table): reason
        for function, operation, table, reason in (
            ("claim", "INSERT", "tenant_migration_sourcemigrationgate",
             "Creates the gate while the source lock serializes lease ownership."),
            ("claim", "UPDATE", "tenant_migration_sourcemigrationgate",
             "Claims a new fence under the exclusive source lock before draining."),
            ("claim", "INSERT", AUDIT_TABLE, "Appends the exclusive source gate seizure receipt."),
            ("heartbeat", "UPDATE", "tenant_migration_sourcemigrationgate",
             "Renews the lease only after checking its owner and fencing token."),
            ("mark_migrated_out", "UPDATE", "tenant_migration_sourcemigrationgate",
             "Finalizes a quiesced gate under the exclusive source lock and verified fence."),
            ("mark_migrated_out", "INSERT", AUDIT_TABLE, "Appends the exclusive-lock cutover receipt."),
            ("_open", "UPDATE", "tenant_migration_sourcemigrationgate",
             "Clears an owned gate after exclusive-lock recovery or a verified signed abort."),
            ("_open", "INSERT", AUDIT_TABLE, "Appends the exclusive-lock reopening receipt."),
        )
    },
}
MUTATION = re.compile(
    rf"\b(?P<verb>INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+(?:ONLY\s+)?"
    rf"(?P<target>(?:{NAME}\s*\.\s*)?(?P<table>{NAME}))", re.I,
)
TOKEN = re.compile(rf"{LEXICAL}|[(),=\[\]]|[a-z_]\w*", re.I | re.S)
FIRST_CTE = re.compile(
    rf"WITH\s+{NAME}(?:\s*\(\s*{NAME}(?:\s*,\s*{NAME})*\s*\))?\s+AS\s*(?P<opening>\()\s*", re.I,
)
RLS_PREFIX = re.compile(r"""^(?:SET(?: LOCAL)? ROLE "[a-z_][a-z_0-9]*"|SELECT set_config\('app\.rls_bound',)""", re.I)
SQL_VALUE = re.compile(
    r"""(?:NULL|[-+]?\d+|'(?:[^']|'')*')(?:\s*::\s*[\w." ]+)?""", re.I,
)
TENANT_VALUE = re.compile(r"(NULL|[-+]?\d+)(?:\s*::\s*(?:smallint|integer|bigint))?", re.I)
_application_callback = ContextVar("write_admission_application_callback", default=False)


class UnresolvedWrite(ValueError):
    """The observer cannot determine the affected tenant without replaying a write."""


@cache
def _ownership():
    classified = predicates()
    result = {}
    for model in apps.get_models(include_auto_created=True):
        meta = model._meta
        if meta.proxy or not meta.managed:
            continue
        if meta.label == ROOT:
            result[meta.db_table] = {meta.pk.column: ((),)}
            continue
        predicate = classified.get(meta.label)
        paths = predicate.any_paths if predicate is not None else _direct_paths(model)
        if not paths:
            continue
        owners = {}
        for path in paths:
            if path in {"pk", "id"}:
                owners.setdefault(meta.pk.column, []).append(())
            else:
                hops = _hops(model, path)
                parents = tuple((previous.related_model._meta.db_table, previous.target_field.column, hop.column)
                                for previous, hop in zip(hops, hops[1:]))
                owners.setdefault(hops[0].column, []).append(parents)
        result[meta.db_table] = owners
    return result | watched_children(result)


def _project_owners(owners, values):
    def follow(expression, parents):
        for index, (table, key, column) in enumerate(parents):
            alias = f"admission_parent_{index}"
            expression = (f"(SELECT {alias}.{q(column)} FROM {q(table)} {alias} "
                          f"WHERE {alias}.{q(key)} = {expression})")
        return expression

    return [follow(values[column], hops) for column, paths in owners.items() for hops in paths]


def _top_tokens(sql):
    depth = 0
    for match in TOKEN.finditer(sql):
        value = match[0]
        if value in (")", "]"):
            depth -= 1
        if not depth:
            yield match
        if value in ("(", "["):  # ARRAY[...] commas are not value separators
            depth += 1


def _mutation_body(statement, match):
    if match.start() == 0:
        return statement, match
    # The first nonrecursive CTE has no earlier CTEs to materialize or replay.
    # Other embedded shapes remain findings until their SELECT can be proved safe.
    cte = FIRST_CTE.match(statement)
    if cte is None or cte.end() != match.start():
        raise UnresolvedWrite("DML embedded in another statement")
    opening = cte.start("opening")
    closing = next((token for token in _top_tokens(statement[opening:]) if token[0] == ")"), None)
    if closing is None:
        raise UnresolvedWrite("DML embedded in another statement")
    body = statement[cte.end():opening + closing.start()].strip()
    return body, MUTATION.match(body)


def _split_top(sql, separator=","):
    start = 0
    for match in _top_tokens(sql):
        if match[0] == separator:
            yield sql[start:match.start()].strip()
            start = match.end()
    yield sql[start:].strip()


def _clauses(sql, names):
    return {match[0].upper(): match for match in _top_tokens(sql) if match[0].upper() in names}


def _insert_owners(sql, owners):
    groups = iter(_top_tokens(sql))
    opening = next(groups, None)
    closing = next(groups, None)
    if opening is None or closing is None or (opening[0], closing[0]) != ("(", ")"):
        raise UnresolvedWrite("INSERT column list unavailable")
    columns = [_name(column) for column in _split_top(sql[opening.end():closing.start()])]
    if not owners.keys() <= set(columns):
        raise UnresolvedWrite("INSERT ownership column omitted")
    body = sql[closing.end():].strip()
    clauses = _clauses(body, {"ON", "RETURNING"})
    if "ON" in clauses and re.match(r"ON\s+CONFLICT", body[clauses["ON"].start():], re.I):
        conflict = body[clauses["ON"].start():clauses["RETURNING"].start() if "RETURNING" in clauses else None].strip()
        if not re.search(r"\bDO\s+NOTHING$", conflict, re.I):
            raise UnresolvedWrite("INSERT conflict update may change the previous owner")
        # An ignored conflict never writes the existing row. Require admission of
        # the attempted insert owners whenever the statement inserts any rows.
    body = body[:min((clause.start() for clause in clauses.values()), default=len(body))].strip()
    expressions = {column: f'incoming.{q(column)}' for column in owners}
    targets = ", ".join(_project_owners(owners, expressions))
    if re.match(r"SELECT\s+\*\s+FROM\s+UNNEST\s*\(", body, re.I):
        column_sql = ", ".join(map(q, columns))
        return f"SELECT DISTINCT {targets} FROM ({body}) AS incoming ({column_sql})"
    if not re.match(r"VALUES\s*\(", body, re.I):
        raise UnresolvedWrite("INSERT source is not VALUES or Django's UNNEST")
    rows = []
    for row in _split_top(body[6:]):
        if not (row.startswith("(") and row.endswith(")")):
            raise UnresolvedWrite("INSERT values row unavailable")
        values = list(_split_top(row[1:-1]))
        if len(values) != len(columns):
            raise UnresolvedWrite("INSERT columns and values disagree")
        links = dict(zip(columns, values))
        relevant = {column: links[column] for column in owners}
        if any(not SQL_VALUE.fullmatch(value) for value in relevant.values()):
            raise UnresolvedWrite("INSERT ownership expression requires RETURNING")
        rows.append(relevant)
    if not any(hops for paths in owners.values() for hops in paths):
        tenants = set()
        for row in rows:
            for value in row.values():
                match = TENANT_VALUE.fullmatch(value)
                if match is None:
                    raise UnresolvedWrite("INSERT ownership literal requires RETURNING")
                if match[1].upper() != "NULL":
                    tenants.add(int(match[1]))
        return tenants
    projected = ["SELECT " + ", ".join(_project_owners(owners, row)) for row in rows]
    return "SELECT DISTINCT * FROM (" + " UNION ALL ".join(projected) + ") AS incoming"


def _change_preview(sql, match, owners):
    operation = match["verb"].split()[0].upper()
    tail = sql[match.end():]
    clauses = _clauses(tail, {"SET", "FROM", "USING", "WHERE", "RETURNING"})
    relevant = {"SET", "FROM", "WHERE", "RETURNING"} if operation == "UPDATE" else {"USING", "WHERE", "RETURNING"}
    boundaries = [(word, token) for word, token in clauses.items() if word in relevant]
    alias_end = boundaries[0][1].start() if boundaries else len(tail)
    alias = tail[:alias_end].strip()
    if alias and not re.fullmatch(rf"(?:AS\s+)?{NAME}", alias, re.I):
        raise UnresolvedWrite("DML target alias unavailable")
    qualifier = alias.split()[-1] if alias else match["table"]
    old = {column: f"{qualifier}.{q(column)}" for column in owners}
    new = dict(old)
    parts = {
        word: tail[token.end():end].strip()
        for (word, token), end in zip(boundaries, [token.start() for _, token in boundaries[1:]] + [len(tail)])
    }
    if operation == "UPDATE":
        if "SET" not in parts:
            raise UnresolvedWrite("UPDATE assignments unavailable")
        for assignment in _split_top(parts["SET"]):
            column, sep, value = assignment.partition("=")
            if not sep or not re.fullmatch(NAME, column.strip(), re.I):
                raise UnresolvedWrite("UPDATE assignment target unavailable")
            column = _name(column.strip())
            if column in new:
                if value.strip().upper() == "DEFAULT":
                    raise UnresolvedWrite("UPDATE ownership default unavailable")
                new[column] = value.strip()
    targets = _project_owners(owners, old)
    if old != new:
        targets += _project_owners(owners, new)
    other = parts.get("FROM") or parts.get("USING")
    sources = f"{match['target']} {alias}" + (f", {other}" if other else "")
    where = f" WHERE {parts['WHERE']}" if "WHERE" in parts else ""
    return f"SELECT DISTINCT {', '.join(targets)} FROM {sources}{where}"


def _application_frame():
    """Find a request, task, or serving-deployment command on the live stack."""
    from celery import Task
    from celery.local import Proxy

    if _application_callback.get():
        return True
    frame = sys._getframe(1)
    while frame is not None:
        module = frame.f_globals.get("__name__", "")
        name = frame.f_code.co_name
        if module.startswith(("django.core.handlers.", "celery.app.trace")):
            return True
        if name == "handle" and module in RUNTIME_COMMANDS:
            return True
        if (module == "rest_framework.views" and name == "dispatch"
                or module in {"celery.app.task", "apps.tenant_migration.task_gate"} and name == "__call__"):
            return True
        if module.startswith("apps."):
            if isinstance(frame.f_locals.get("request"), HttpRequest):
                return True
            task = frame.f_globals.get(name)
            # Some tests run a Celery task synchronously through task.run().
            if issubclass(type(task), (Task, Proxy)):
                runner = getattr(task, "run", None)
                if getattr(runner, "__code__", None) is frame.f_code:
                    return True
        frame = frame.f_back
    return False


@dataclass
class _Transaction:
    driver: object
    authorities: dict = field(default_factory=dict)
    savepoints: dict = field(default_factory=dict)

    def control(self, sql):
        if match := SAVEPOINT.match(sql):
            name = _name(match["name"])
            operation = match["operation"].split()[0].upper()
            if operation == "SAVEPOINT":
                self.savepoints[name] = self.authorities.copy()
            elif name in self.savepoints:
                scopes = list(self.savepoints)
                offset = scopes.index(name)
                if operation == "ROLLBACK":
                    self.authorities = self.savepoints[name].copy()
                    offset += 1
                for scope in scopes[offset:]:
                    del self.savepoints[scope]


class WriteAdmissionTracker:
    def __init__(self):
        self.transactions = {}
        self.findings = []

    @contextmanager
    def observe(self, *, enforce=False):
        with patch.object(lock_order, "_write_admission_observer", self), observe_test_connections(self):
            yield self
        if enforce and self.findings:
            raise AssertionError(self.findings)

    def install(self, db, stack):
        stack.enter_context(db.execute_wrapper(self))
        on_commit = db.on_commit

        def observe_callback(func, robust=False):
            if not callable(func) or not _application_frame():
                return on_commit(func, robust=robust)

            @wraps(func)
            def run():
                token = _application_callback.set(True)
                try:
                    return func()
                finally:
                    _application_callback.reset(token)

            return on_commit(run, robust=robust)

        stack.enter_context(patch.object(db, "on_commit", observe_callback))

    @staticmethod
    def _outside_transaction(db):
        return db.connection.info.transaction_status == 0 or (
            db.atomic_blocks and all(block._from_testcase for block in db.atomic_blocks)
        )

    def _state(self, db):
        if self._outside_transaction(db):
            self.transactions.pop(db, None)
            return None
        state = self.transactions.get(db)
        if state is None or state.driver is not db.connection:
            state = self.transactions[db] = _Transaction(db.connection)
        return state

    def record(self, using, role, tenants):
        db = connections[using]
        if db.vendor != "postgresql":
            return
        state = self._state(db)
        if state is not None:
            scoped = archived_authorities(using)
            kinds = role if isinstance(role, Mapping) else dict.fromkeys(tenants, role)
            state.authorities.update({pk: kinds[pk] for pk in tenants if pk not in scoped and kinds[pk] in WRITE_ROLES})

    def watch_rows(self, using, role, rows):
        """Observe a lazy canonical lock only once its rows actually arrive."""
        roles = {role} if isinstance(role, str) else set(role.values())
        if not WRITE_ROLES.intersection(roles):
            return
        tracker = self
        db = connections[using]
        expected = self._state(db)

        class AdmissionRows(ModelIterable):
            def __iter__(self):
                for row in super().__iter__():
                    if expected is not None and tracker._state(db) is expected:
                        tracker.record(using, role, (row.pk,))
                    yield row

        rows._iterable_class = AdmissionRows

    def __call__(self, execute, wire_sql, params, many, context):
        db = context["connection"]
        state = self._state(db)
        sql = wire_sql.as_string(db.connection) if hasattr(wire_sql, "as_string") else wire_sql
        if isinstance(sql, bytes):
            sql = sql.decode("utf-8")
        if not isinstance(sql, str):
            return execute(wire_sql, params, many, context)
        if not MUTATION.search(sql):
            result = execute(wire_sql, params, many, context)
            control = sql.strip().rstrip(";")
            if match := SAVEPOINT.match(control):
                if state is not None:
                    state.control(match[0])
            elif BEGIN.match(control) or FINISH.match(control):
                self.transactions.pop(db, None)
            return result
        if db.connection.info.transaction_status == 3 or not _application_frame():
            return execute(wire_sql, params, many, context)
        if many:
            params = list(params)
        admitted = set(state.authorities) | archived_authorities(db.alias).keys() if state is not None else set()
        writes = self._preview(db, sql, params, many)
        result = execute(wire_sql, params, many, context)
        for operation, table, tenants, error, site, last_statement, new_tenant in writes:
            if last_statement and context["cursor"].rowcount == 0:
                continue
            if new_tenant:
                if last_statement and not many and (current := self._state(db)) is not None:
                    created, _ = self._returning(table, context["cursor"].cursor, None)
                    current.authorities.update(dict.fromkeys(created, "write"))
                continue
            if error and last_statement and operation == "INSERT" and len(writes) == 1 and not many:
                tenants, error = self._returning(table, context["cursor"].cursor, error)
            if error:
                self._finding(db, operation, table, None, error, site)
            else:
                for tenant in sorted(tenants - admitted):
                    self._finding(db, operation, table, tenant, "missing_write_admission", site)
        return result

    def _finding(self, db, operation, table, tenant, error, site):
        self.findings.append({"database": db.alias, "operation": operation, "table": table,
                              "tenant": tenant, "error": error, "site": site})

    def _preview(self, db, sql, params, many):
        site = _production_site()
        plans = []
        with db.connection.cursor() as cursor:
            for values in params if many else (params,):
                bound = cursor.mogrify(sql, values).decode("utf-8") if values else sql
                prefix = []
                statements = [clean for part in _statements(bound) if (clean := _without_comments(part))]
                for index, statement in enumerate(statements):
                    if RLS_PREFIX.match(statement):
                        prefix.append(statement)
                        continue
                    candidates = [match for token in TOKEN.finditer(statement)
                                  if token[0].upper() in {"INSERT", "UPDATE", "DELETE"}
                                  and (match := MUTATION.match(statement, token.start()))]
                    top_level = {token.start() for token in _top_tokens(statement)} if candidates else set()
                    for match in candidates:
                        operation = match["verb"].split()[0].upper()
                        table = _name(match["table"])
                        owners = _ownership().get(table)
                        if not owners or self._exempt(operation, table, site):
                            continue
                        last_statement = index == len(statements) - 1 and match.start() in top_level
                        if table == ROOT_TABLE and operation == "INSERT" and match.start() == 0 and "ON CONFLICT" not in statement.upper():
                            # A fresh root and its same-transaction bootstrap have no existing tenant to admit.
                            plans.append((operation, table, set(), None, site, last_statement, True))
                            continue
                        tenants, error = set(), None
                        try:
                            body, mutation = _mutation_body(statement, match)
                            projection = (_insert_owners(body[mutation.end():].strip(), owners)
                                          if operation == "INSERT" else _change_preview(body, mutation, owners))
                            tenants = (projection if isinstance(projection, set)
                                       else self._read(db, cursor, "; ".join((*prefix, projection))))
                        except UnresolvedWrite as exc:
                            error = f"unresolved_tenant: {exc}"
                        plans.append((operation, table, tenants, error, site, last_statement, False))
        return plans

    @staticmethod
    def _read(db, cursor, sql):
        # Discard the diagnostic scope, including its RLS settings and locks.
        # A raw cursor keeps diagnostic SQL out of the wrappers and query counts.
        if any(token[0].lower() in {"nextval", "setval"} or token[0].lower().startswith("pg_advisory_")
               for token in TOKEN.finditer(sql)):
            raise UnresolvedWrite("ownership SELECT would repeat a stateful expression")
        read_only = db.autocommit and db.connection.info.transaction_status == 0
        if read_only:
            cursor.execute("BEGIN READ ONLY")
        else:
            cursor.execute("SAVEPOINT write_admission_preview")
        try:
            cursor.execute(sql)
            return {value for row in cursor.fetchall() for value in row if value is not None}
        except db.Database.Error as exc:
            raise UnresolvedWrite(f"ownership SELECT failed ({type(exc).__name__})") from None
        finally:
            if read_only:
                cursor.execute("ROLLBACK")
            else:
                cursor.execute("ROLLBACK TO SAVEPOINT write_admission_preview")
                cursor.execute("RELEASE SAVEPOINT write_admission_preview")

    @staticmethod
    def _returning(table, cursor, original_error):
        if original_error and ("DML embedded" in original_error or "conflict update" in original_error):
            return set(), original_error
        owners = _ownership()[table]
        columns = {column[0]: index for index, column in enumerate(cursor.description or ())}
        if not owners.keys() <= columns.keys() or any(hops for paths in owners.values() for hops in paths):
            return set(), original_error
        rows = _peek(cursor, cursor.rowcount)
        return {row[columns[column]] for row in rows for column in owners if row[columns[column]] is not None}, None

    @staticmethod
    def _exempt(operation, table, site):
        return any((path, function, operation, table) in PRODUCTION_ALLOWLIST
                   for path, _, function in (frame.rsplit(":", 2) for frame in site))
