"""INTERNAL writer families: no user-facing state change of their own (reason derived from the module's source)."""
RULES = (
    ("tenant-migration", r"^apps/tenant_migration/", "tenant dump/restore/cutover machinery: operator-run bookkeeping; failures alert through the 605(f) operator notice sites"),
    ("backup", r"^apps/backup/", "backup/restore/offsite/archive-key machinery: operator-run bookkeeping; failures alert through backup.operator_notice (605(f))"),
    ("tenant-rls", r"^apps/tenant_rls/", "row-level-security role/sync bookkeeping, no domain state"),
    ("encryption", r"^apps/encryption/", "key/rekey/search-index bookkeeping; completion/failure alerts are the operator notice sites"),
    ("audit", r"^apps/audit/", "the audit log's own signing/rotation/verification bookkeeping"),
    ("analytics", r"^apps/analytics/", "reporting database/telemetry provisioning, no member-facing state"),
    ("data-export", r"^apps/data_export/", "subject/data export job bookkeeping; the requester sees the download, not a notice transition"),
    ("storage-capabilities", r"^apps/storage_capabilities/", "object-storage capability probes/verification bookkeeping"),
    ("separability", r"^apps/separability/", "app-tombstone bridge helper, no domain state"),
    ("maker-formats", r"^apps/maker_formats/", "format error bookkeeping"),
    ("cloud-runtime", r"^apps/operations/(cloud_jobs|cloud_quotas|cloud_runtime|scheduler_telemetry|report_rollups|backfill|serializers_report)", "scheduler/quota/rollup runtime bookkeeping; threshold alerts are the 605(f) quota notice site"),
    ("management-commands", r"^apps/[a-z_]+/management/commands/", "operator CLI / seed / showcase fixtures run by an operator, not a member transition"),
    ("integration-pipeline", r"^apps/integrations/", "notification/delivery pipeline's own state (consent, leases, provider results, suppression, templates); notifying on it would recurse - failures escalate via operation_failure_policy (605(f))"),
    ("notification-pipeline", r"^apps/notifications/", "the member's own inbox/push/browser state and delivery leases"),
    ("device-adapters", r"^apps/devices/", "device-adapter protocol bookkeeping (enrolment, jobs, media, webhooks); user-visible outcomes go through the owning machine/loan workflow"),
    ("presence-signage", r"^apps/presence/", "signage/display pairing and presence privacy bookkeeping"),
    ("card-design-pipeline", r"^apps/card_designs/", "card artwork/print-job/wallet bookkeeping; design review decisions are the direct notify rows"),
    ("account-lifecycle-machinery", r"^apps/accounts/(account_purge|services_challenge_purge|services_password_reset_(drain|maintenance|confirmation|\.)|saved_details/|password_breach|pii_access|audit_events|oidc_browser|github_browser|apple_|passkeys/native_login|credential_revocation|account_merge|account_deletion|account_restore|services_tokens|services_claim|services_locale|services_native_apps|mfa_grace|mfa_reset|transition_services|ip_guard|views_social|views_platform_(oidc|native_apps))", "account/security-token/session machinery performed by or for the account holder in the same request; 605(a) mandatory security mail is produced by the security_purpose/authority sites, not by these helpers"),
    ("evidence-pipeline", r"^apps/evidence/", "evidence presign/finalise/retention bookkeeping: attached rows are immutable and the lifecycle is audit-only (INVARIANTS evidence)"),
    ("replay-bookkeeping", r"^apps/hardware_requests/replay_", "station replay claim/failure/recovery bookkeeping; the replayed loan command is the notifying row"),
    ("purge-delete", r"^apps/event_reimbursements/purge\.py|^apps/bookings/notification_owner_mailbox\.py", "retention purge / notification mailbox bookkeeping, no member-facing state"),
    ("protocol-proof-mail", r"^apps/(hardware_requests/contact_verification\.py::issue_code|hosting_requests/(workflow\.py::(create_invitation|resend_link)|verification\.py::resend_expired_confirmation)|bookings/services_staff_grants\.py::_send_invite|accounts/views_password\.py::_confirm_legacy_link)", "fixed-protocol proof/invitation mail or own-credential step: the code/link mail IS the effect and is never a catalogue event (NOTIF-IMPL-3: verification, invitation and bearer-link mail keep their fixed protocol)"),
    ("held-mail", r"^apps/space_controls/(held_mail|held_notices)\.py", "archiving a space retires its unsent mail and notices: the delivery pipeline's own state, a notice about it would be retired too"),
    ("report-files", r"^apps/operations/(report_delivery_retention\.py::_finish_cleanup|report_delivery_mail\.py::give_up|report_export_jobs\.py::_run_locked_export)$", "report file, link and build bookkeeping: the person who asked reads the state on the export or schedule screen"),
    ("problem-digest", r"^apps/operations/problem_digest\.py::_send$", "the daily problem mail to the platform's operators is the effect itself; the row only records that it left"),
    ("sweep-retries", r"^apps/(events/venue_fee_retry\.py::_record_failure|maintenance/repairs/dispatch_sweep\.py::_(give_up|record_answer)|maintenance/repairs/channels\.py::_mail_finished|operations/stocktake_discipline\.py::_advance_failed_schedule|shop/tasks\.py::_record_sweep_failure|member_answers/hooks\.py::copy_request_answers|procurement/signals\.py::delete_to_buy_receipt_object\.delete_after_commit)$", "a background step records its own failed or finished attempt; nothing another person decided has changed"),
    ("closed-checkout", r"^apps/payments/unplaced_checkout\.py::_forget$", "clears the handles of a payment page the provider confirmed closed; the charge stays pending for the same amount, and losing the place was told by the registration change"),
    ("reminder-claim", r"^apps/operations/reminder_services\.py::release_claim$", "gives back a claim that handed nothing to the sender: the reminder stays pending and its notice goes out at the retry time"),
    ("account-secured-links", r"^apps/accounts/(security_not_me_links\.py|guest_record\.py::_let_go)", "clean-up behind a decision that is already told: the owner secured the account, or every space erased the guest"),
    ("tagout-adapter-cleanup", r"^apps/machines/tagout\.py::_hold_adapters$", "writes only the trail of an adapter clean-up that failed, which the safety sweep reads to try it again; the tag-out itself is told by tag_out"),
    ("moved-space-money", r"^apps/payments/unbooked_money\.py::report_moved$", "records a provider event that a moved space refused and mails this server's operator through operator_notice, which is no catalogue event (decision 2464)"),
)

from tests.census.families_events_audit_census_D15 import INTERNAL as _EVENTS  # noqa: E402  (decision 626)

RULES = RULES + _EVENTS
