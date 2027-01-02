"""Write admission for the makerspace rows serialized by core.lock_order.

Integration lock order (paths relative to apps.integrations).

Site | Required levels
------------------------------------------------------ | --------------
notification_destination_events.apply_destination_event, notification_telegram._dm, notification_proofs.revoke | 2 -> 3 -> 6 for destination events, 2 -> 6 for individual endpoint revoke
notification_proofs.start / consume / apply_verified_event | 0 -> 2 -> 3 -> 4 -> 6 for start and consume, add 1 after 0 for WA consume; encrypted proof writes take the tenant write lock at 2 before setting or user rows; combined facts take 1 -> 2 -> 3 before callback
notification_slack_oauth.install_challenge / claim_install / save_install, notification_oauth_verification.verify_oauth | 0 -> 2 -> 3 -> optional 4 -> 6
notification_configuration.configure, notification_platform_rotation.lock_tenants / prepare, messaging.settings_service.sync_platform_sms / sync_platform_whatsapp, messaging.senders.reserve_sender / retire_sender | 2 -> 3, or 3 for a deployment-only sender
reminder_views.save, timing_settings.update_policy, destination_health.disable, notification_wa_meta_templates.sync_templates, notification_wa_twilio_templates.refresh_approvals | 2 -> 3, timing changes may also take 5
recipient_rule_management.replace_recipient_rules, views_firebase_web_settings.patch, platform_credentials.locked_row, org_sender.update_sender | 2 for recipient rules, 3 for platform singletons or organization sender settings
messaging.stops.suppress_recipient / _append_stop_consent, messaging.consent._grant, notification_whatsapp_consent.record_proof_consent | 1 -> 6 for sender suppression, 0 -> 1 -> 2 -> 4 -> 6 for consent, proof consent inherits 0 -> 1 -> 2 -> 3 -> 4
notification_ingress.accept / protect / _process_serialized | 0 -> 1 -> 2 -> 6 for WhatsApp intake and protection replay, serialized application takes the levels of its delegated writer before updating the receipt
notification_ingress_apply.legacy, notification_legacy_ingress.inbound | 2 -> 5 -> 6 for SMS status, 0 -> 1 -> 2 -> 3 -> 4 -> 6 for legacy inbound with proof across admitted tenants
messaging.webhook_processing._protect_status_event / _status, messaging.worker._prepare / complete, messaging.eligibility.reserve_quota | 6 for Twilio SMS protection, 1 -> 2 -> 5 -> 6 for WA legacy writes, SMS omits 1
notification_wa_callback_apply.apply_whatsapp_callback / reserve_pending_fallback | 1 -> 2 -> optional 3 -> 5 -> 6 for status, 2 -> 5 for fallback reservation
notification_callbacks.apply_callback, notification_delivery_result.record_result | 2 -> 5 -> 6, WA results take 1 first
notification_delivery_claim.claim / outgoing_attempt / finish_skipped / release_unsubmitted_probe / prepare_claimed_whatsapp | 2 -> 5 -> optional 6, outgoing takes 1 -> 5, skip takes 5, release takes 1 -> 6, WA preparation takes 1 first
messaging.correlation.claim_probe / confirm_probe / claim_canonical_probe / confirm_canonical_probe | 6 after the caller's sender and delivery locks
messaging.correlation.preserve_legacy_probe_deadline, notification_addressed.prepare_whatsapp / send_sms | 1 -> 5 -> 6 for deadline, 1 -> 2 -> 5 -> 6 for WA prepare, 5 for SMS segment metadata
notification_quotas.reserve | 2 -> 3 -> 5 -> 6
notification_outbox.emit, invite_chat.dispatch_invite_chat, notification_digest.collect_digest, security_purpose.queue | 0 -> 2 -> 5 as needed; multi-tenant callers acquire fences before tenant rows
notification_outbox.mark_processed / ready, notification_tasks._defer_failed_envelope, notification_legacy.dispatch | 2 -> 5 for envelope metadata; no application lock across delivery
accounts.staff_account_policy.staff_write, makerspaces.staff_role_grants.grant_staff_role / role_assignments.set_membership_roles, machines.member_scope_services.set_member_machine_scope | 0 before tenant and membership locks when queuing staff notices
accounts.staff_account_lifecycle.disable_account / lock_standing | 0 -> 2 across notice tenants before the user lock
notification_delivery._ensure_deliveries, dispatch_channels.dispatch_channel | 2 -> 5 as needed, room quota takes 2 -> 6 before logging a new leg
fanout_jobs.enqueue_job / _save / run, notification_legacy.persist / snapshot / dispatch, notify._run_guarded and notify_legs._lock_leg / _mark_leg | 0 before shell creation and snapshot or leg writes, 5 for shell metadata, 2 -> 5/6 for legacy leg dispatch
notification_personal_quiet.defer / release, notification_api_personal.PersonalSelectionView.put | 5 for quiet updates, preferences take 2 -> 3 -> optional 4 first
notification_retention._delete_delivery_candidates / _delete_batch | 5 -> 6 for delivery retention, 6 for ingress retention
notifications.privacy.scrub_account, notifications.tasks._hold_unknown_push, notifications.retention._delete_batch | 6 after parent locks on scrub, 5 -> 6 on recovery, 6 on inbox retention
notifications.notices._locked_notice and notice_sweeps.run_notice_announcements, notifications.views and views_inbox mark-read, views_inbox_snooze.change | 2 -> 5 for notices, 2 -> 6 for inbox and feed updates
notifications.views_browser_alerts and browser_alerts._deliver, views_push register/delete | 2 -> 6 for subscription/device writes and browser delivery counters
notifications.browser_firebase_challenge.confirm, views_browser_firebase.delete, browser_firebase_delivery._claim / _settle | 2 -> 6 for registration, 6 for lease and outcome
notification_media.issue_grant / _consume_locked_sources / cleanup_grants | 2 -> 6, including all discovered attachment scopes
notification_builtin.reserve_email_log / claim_email_attempt / settle_email_attempt, delivery_lease.lease_save, notification_email_source._finish_locked / supersede_email_retry | 0 -> 2 -> 5 -> 6 for reservation, 2 -> 6 for email-only claim/settle and lease writes, 2 -> 5 for finalizing, 6 after 5 for email supersession
document_email_state.decide, document_email_dispatch.reserve_document_log | 0 -> 2 -> 5 (envelope and any delivery) -> 6 for document reservation; 2 -> 5 -> 6 for other intent decisions
broadcasts_worker.broadcast_batch / reconcile, broadcasts_delivery.lock_broadcast_delivery / retry / finished | 2 -> 5 -> 6 as needed
delivery_services.retry_delivery, services.retry_email_log / readmit_platform_slot, dispatch_admit.admit_held_email, dispatch_outbox._create_platform_counted / _reserve_email / _enqueue, reminders_deferred._digest | 0 -> 2 -> 6 for email reservation and readmission, broadcast retries take 5 before 6, enqueue failure updates only 6
tasks._claim_log / _claim_notification_log, push._reserve_staff_attempt, platform_mail_intents.queue | 2 -> 6 for email claim and push quota, 2 -> 5 for room claim, 6 for platform mail
mail_providers.webhooks.observe, email_provider_events.record_provider_event, operation_failure_policy._lock | 0 -> 2 -> 6 for scoped mail feedback and incident notification serialization
"""

from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar


ROLES = frozenset({"write", "pii_write", "lock_only"})
ARCHIVED_AUTHORITIES = frozenset({"purge", "archived_cleanup"})
_admitted = ContextVar("makerspace_admitted_row_locks", default=frozenset())
_archived_authority = ContextVar("makerspace_archived_write_authority", default=())
_paused_outbox_retry_tenant = ContextVar("makerspace_paused_outbox_retry_tenant", default=None)


def archived_authority(makerspace_id, using="default"):
    return archived_authorities(using).get(makerspace_id)


def archived_authorities(using):
    return {pk: kind for db, block, pk, kind in _archived_authority.get()
            if db.alias == using and block in db.atomic_blocks}


@contextmanager
def archived_write_authority(space, kind, *, using="default"):
    """Inherit a verified archive operation under the caller's locked tenant row."""
    from django.db import connections

    db = connections[using]
    closed = space.archived_at is not None and space.lifecycle_state == space.LifecycleState.ACTIVE
    # A space whose import was aborted never opened. It can only be purged (decision 2305).
    closed = closed or (kind == "purge" and space.lifecycle_state == space.LifecycleState.ABORTED)
    if kind not in ARCHIVED_AUTHORITIES or not db.atomic_blocks or space._state.db != using or not closed:
        raise ValueError("Archived write authority requires a locked archived makerspace.")
    if kind == "purge":
        with db.cursor() as cursor:
            cursor.execute("SELECT current_setting('app.tenant_purge_makerspace_id', true)")
            if cursor.fetchone()[0] != str(space.pk):
                raise ValueError("Purge authority requires the exact tenant purge guard.")
    token = _archived_authority.set((*_archived_authority.get(), (db, db.atomic_blocks[-1], space.pk, kind)))
    try:
        yield
    finally:
        _archived_authority.reset(token)


@contextmanager
def paused_outbox_retry_write(makerspace_id):
    """Admit an envelope's retry schedule through the normal source gate."""
    from apps.space_controls.write_policy import SUSPENDED, permitted
    from apps.tenant_migration.gate_runtime import http_boundary_tenant_write

    token = _paused_outbox_retry_tenant.set(makerspace_id)
    try:
        with permitted({SUSPENDED}), http_boundary_tenant_write(makerspace_id):
            yield
    finally:
        _paused_outbox_retry_tenant.reset(token)


@contextmanager
def retain_admission(writes):
    """Nested writers inherit a live admission while its row locks are held."""
    token = _admitted.set(_admitted.get() | frozenset(writes))
    try:
        yield
    finally:
        _admitted.reset(token)


def pending_writes(ids, role, using):
    writes = write_ids(ids, role)
    retained = _admitted.get() if using == "default" else frozenset()
    archived = archived_authorities(using)
    return [pk for pk in writes if pk not in retained and pk not in archived]


def tenant_roles(ids, *, write_tenants, pii_tenants):
    """Declare domain writes, private-data dependencies and ordinary references."""
    writes, private = set(write_tenants), set(pii_tenants)
    ids = set(ids) - {None}
    if not (writes | private) <= ids:
        raise ValueError("Tenant roles must belong to the makerspace lock set.")
    return {pk: "write" if pk in writes else "pii_write" if pk in private else "lock_only" for pk in ids}


def write_ids(ids, role):
    if isinstance(role, Mapping):
        if role.keys() != set(ids) or not set(role.values()) <= ROLES:
            raise ValueError("Declare one valid role for every locked makerspace.")
        return sorted(pk for pk in ids if role[pk] == "write")
    if role not in ROLES:
        raise ValueError("Unknown makerspace lock role.")
    return sorted(ids) if role == "write" else []


@contextmanager
def admission_scope(pk):
    from apps.tenant_migration.gate_errors import SourceMigrationGateError
    from apps.tenant_rls.context import tenant_context
    from rest_framework.exceptions import NotFound

    try:
        with tenant_context(pk, label="lock_order.write_admission"):
            yield
    except (NotFound, SourceMigrationGateError) as exc:
        exc.admission_tenant_id = pk
        raise


def existing_writes(writes, using):
    """Resolve IDs before constructing PostgreSQL's signed int32 advisory keys."""
    from apps.makerspaces.models import Makerspace
    from apps.tenant_migration.gate_runtime import has_tenant_lock_key
    from rest_framework.exceptions import NotFound

    # IDs outside bigint cannot name a database row. Keep them out of the query.
    spaces = Makerspace.objects.using(using).in_bulk(pk for pk in writes if type(pk) is int and 0 < pk < 2**63)
    for pk in writes:
        if pk not in spaces:
            error = NotFound()
            error.admission_tenant_id = pk
            raise error
        with admission_scope(pk):
            has_tenant_lock_key(pk)
    return spaces


def assert_gates(writes):
    if not writes:
        return
    from apps.tenant_migration.gate_runtime import assert_write_allowed

    for pk in writes:
        with admission_scope(pk):
            assert_write_allowed(pk)


def require_servable(spaces, writes, *, paid_settlement=False, archived_cleanup=(), control_repair=False):
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.servability import is_servable
    from apps.space_controls.write_policy import archived_settlement_permitted, paused_cleanup_permitted
    from rest_framework.exceptions import NotFound

    allow_archived = paid_settlement or archived_settlement_permitted()
    allow_paused_retention = paused_cleanup_permitted()
    paused_outbox_retry_tenant = _paused_outbox_retry_tenant.get()
    for pk in writes:
        space = spaces.get(pk)
        if space is not None and (
            is_servable(space, allow_archived=allow_archived)
            or ((allow_paused_retention or pk == paused_outbox_retry_tenant)
                and space.lifecycle_state == Makerspace.LifecycleState.SUSPENDED
                and space.archived_at is None)
            or (pk in archived_cleanup and space.archived_at is not None
                and (space.lifecycle_state == Makerspace.LifecycleState.ACTIVE
                     # Only /control/ passes control_repair: it also repairs a space that is paused as well.
                     or (control_repair and space.lifecycle_state == Makerspace.LifecycleState.SUSPENDED)))
        ):
            continue
        error = NotFound()
        error.admission_tenant_id = pk
        raise error
