"""Lot E, shard 02: mail, delivery, tenant-migration and space-control limits that need no database."""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.ad_common_census_D04 import DAY, freeze, register
from tests.census.scenarios_census_D04 import EDGE

HOUR, MINUTE = timedelta(hours=1), timedelta(minutes=1)


def _around(case):
    end = case.bounds[1]
    return end - EDGE, end, end + EDGE


def chat_attention(case, patch):
    end = case.bounds[1]
    freeze(patch, end)
    week = end - timedelta(days=7)
    for failed, wanted in ((week - EDGE, False), (week, True), (week + EDGE, True)):
        yield (failed, None), {}, wanted, None
    for sent, wanted in ((end - EDGE, True), (end, True), (end + EDGE, False)):
        yield (end, sent), {}, wanted, None
    yield (None, None), {}, False, None


def probe_cutoff(case, patch):
    end = case.bounds[1]
    for now, wanted in zip(_around(case), (False, True, True)):
        yield (end.isoformat(),), {"now": now}, wanted, None
    yield (None,), {"now": end}, False, None
    yield ("2024-01-01T00:00:00",), {"now": end}, True, None  # no zone: treated as passed


def same_mail(case, patch):
    from apps.integrations import mail_outcome
    store = {}
    patch.setattr(mail_outcome, "cache", NS(add=lambda k, v, t: k not in store and not store.update({k: v}),
                                            get=store.get, delete=store.pop))
    first = case.bounds[1]
    freeze(patch, first)
    sent = {"sent": True, "reason": ""}
    yield ("subject", "A@x.test", lambda: sent), {}, sent, None
    for at in (first + EDGE, first + MINUTE):
        freeze(patch, at)
        yield ("subject", "a@x.test ", lambda: sent), {}, {"sent": False, "reason": "already_sent", "sent_at": first}, None


def waiting(case, patch):
    from datetime import timedelta
    from apps.integrations.stale_pending import STALE_AFTER
    assert STALE_AFTER == timedelta(minutes=20)  # the length itself: a changed number fails
    from apps.integrations.stale_pending import STALE_AFTER
    end = case.bounds[1]

    def row(updated, retry=None):
        return NS(status="pending", updated_at=updated, error="", email_retry_at=retry)

    for updated, wanted in ((end - STALE_AFTER - EDGE, True), (end - STALE_AFTER, True),
                            (end - STALE_AFTER + EDGE, False)):
        yield (row(updated),), {"now": end}, wanted, None
    for retry, wanted in ((end - EDGE, True), (end, True), (end + EDGE, False)):
        yield (row(end - DAY, retry),), {"now": end}, wanted, None


def booked_ahead(case, patch):
    end = case.bounds[1]
    log = NS(event="confirmed", source_kind="bookings.guest_mailbox", source_metadata={"starts_at": end.isoformat()})
    for now, wanted in zip(_around(case), (True, False, False)):
        yield (log,), {"now": now}, wanted, None
    yield (NS(event="pickup_reminder", source_kind="payments.document", source_metadata={}),), {"now": end}, False, None


def age_limit(case, patch):
    from datetime import timedelta
    from apps.integrations.stale_pending import LASTING_LIMIT, SHORT_LIMIT
    assert SHORT_LIMIT == timedelta(hours=6)  # the length itself: a changed number fails
    assert LASTING_LIMIT == timedelta(days=7)  # the length itself: a changed number fails
    from apps.integrations import stale_pending
    from apps.integrations.models import EmailLog, NotificationDeliveryLog
    end = case.bounds[1]
    patch.setattr(stale_pending, "has_retry_content", lambda log: True)
    short, lasting = stale_pending.SHORT_LIMIT, stale_pending.LASTING_LIMIT
    for limit, event in ((short, "some_event"), (lasting, "payment_received")):
        for age, wanted in ((limit - EDGE, False), (limit, False), (limit + EDGE, True)):
            yield (EmailLog(event=event, created_at=end - age),), {"now": end}, wanted, None
    yield (NotificationDeliveryLog(created_at=end - short - EDGE),), {"now": end}, True, None


def sandbox_budget(case, patch):
    from apps.integrations import sandbox_templates as sandbox
    patch.setattr(sandbox, "clock", NS(monotonic=lambda: 100.0))
    budget = sandbox._Budget()
    for now, refused in ((budget.deadline - 0.001, False), (budget.deadline, False), (budget.deadline + 0.001, True)):
        patch.setattr(sandbox, "clock", NS(monotonic=lambda now=now: now))
        try:
            budget.charge()
        except Exception:  # noqa: BLE001 - the sandbox refusal
            assert refused, (case.name, now)
        else:
            assert not refused, (case.name, now)
    patch.setattr(sandbox, "clock", NS(monotonic=lambda: 0.0))
    yield (sandbox._Budget(),), {}, None, None


def grace_row(case, patch):
    start = case.bounds[1]
    for due, wanted in zip(_around(case), (False, True, True)):
        yield (None, None, "41", due, start), {}, wanted, None


def superseded_refusal(case, patch):
    from apps.audit import services as audit
    patch.setattr(audit, "record", lambda *a, **k: None)
    now, earlier = case.bounds[1], case.bounds[0]
    freeze(patch, now)

    def row(failed_at):
        return NS(failed_at=failed_at, makerspace=None, channel="sms", save=lambda **kwargs: None, state="")

    result = NS(error_code="refused", error="", dispatched=True)
    from apps.integrations import notification_delivery_result as module
    patch.setattr(module, "safe_error", lambda result: "refused")
    for failed_at, wanted in ((None, now), (earlier, earlier)):
        yield (row(failed_at), result), {}, wanted, lambda got: got.failed_at


def freeze_left(case, patch):
    from apps.tenant_migration import cutover_authority as cutover
    end = case.bounds[1]
    patch.setattr(cutover, "manifest_authority", lambda manifest: ("owner", 1))
    gate = NS(owner_id="owner", fencing_token=1, state="quiesced", lease_expires_at=end)
    job = NS(status=cutover.DataExportJob.Status.AVAILABLE, manifest={},
             makerspace=NS(source_migration_gate=gate))
    second = timedelta(seconds=1)
    for now, wanted in ((end - second, ("held", 1)), (end - EDGE, ("held", 0)), (end, ("expired", None)),
                        (end + EDGE, ("expired", None))):
        yield (job,), {"now": now}, wanted, None


def export_deadline(case, patch):
    from apps.data_export.models import DataExportJob
    end, codes = case.bounds[1], DataExportJob.FailureCode
    for at, wanted in zip(_around(case), (codes.INTERNAL_ERROR, codes.DEADLINE_EXCEEDED, codes.DEADLINE_EXCEEDED)):
        freeze(patch, at)
        yield (NS(deadline_at=end),), {}, wanted, lambda got: got[0]


def dead_import(case, patch):
    from apps.tenant_migration.import_rollback import Status
    end = case.bounds[1]
    space = NS(lifecycle_state="aborted")
    from apps.tenant_migration import import_rollback
    patch.setattr(import_rollback, "DEAD_SPACES", {"aborted"})
    job = NS(target_makerspace=space, status=Status.PENDING if hasattr(Status, "PENDING") else "waiting",
             expires_at=end)
    for now, wanted in zip(_around(case), (False, True, True)):
        yield (job, now), {}, wanted, None


def kept_longer(case, patch):
    from django.conf import settings
    now = case.bounds[1]
    freeze(patch, now)
    wanted = now + timedelta(seconds=settings.DATA_EXPORT_RETENTION_SECONDS)
    for had, expected in ((now, wanted), (wanted - EDGE, wanted), (wanted + EDGE, wanted + EDGE)):
        job = NS(expires_at=had)

        def pick(_result, job=job):
            return job.expires_at

        yield (job,), {}, expected, pick


def moved_schedule(case, patch):
    from apps.space_controls import services_schedule as schedule
    moved = case.bounds[1]
    patch.setattr(schedule.moved_out_notice, "moved_out", lambda space: {"moved_at": moved})
    patch.setattr(schedule, "_clear", lambda state: None)
    patch.setattr(schedule.audit, "record", lambda *a, **k: None)
    for scheduled, dropped in zip(_around(case) + (None,), (True, False, False, True)):
        yield ("space", NS(scheduled_at=scheduled)), {}, dropped, None


def stuck_claim(case, patch):
    from datetime import timedelta
    from apps.space_controls.announcement_claims import STUCK_AFTER
    assert STUCK_AFTER == timedelta(hours=1)  # the length itself: a changed number fails
    from apps.space_controls import announcement_claims as claims
    now = case.bounds[1]
    limit = now - claims.STUCK_AFTER
    for claimed, resent in ((limit - EDGE, True), (limit, True), (limit + EDGE, False)):
        claim = NS(sent_at=None, claimed_at=claimed, retried=False, recipient_id=5, save=lambda **kwargs: None)
        patch.setattr(claims, "_locked_claims", lambda row, claim=claim: {"5": claim})
        yield (None, now, lambda: {"5": "a@x.test"}), {}, [("5", "a@x.test")] if resent else [], None


CASES = register((
    ("integrations.health_chat", "_failure_needs_attention", chat_attention),
    ("integrations.messaging.legacy_probe", "_cutoff_passed", probe_cutoff),
    ("integrations.mail_outcome", "send_once", same_mail),
    ("integrations.stale_pending", "is_stale", waiting),
    ("integrations.stale_pending", "_stays_true", booked_ahead),
    ("integrations.stale_pending", "too_late", age_limit),
    ("integrations.sandbox_templates", "_Budget.charge", sandbox_budget),
    ("integrations.reminder_nudges", "_grace_covers", grace_row),
    ("integrations.notification_delivery_result", "_record_superseded_refusal", superseded_refusal),
    ("tenant_migration.cutover_authority", "source_freeze", freeze_left),
    ("tenant_migration.export_failure", "failure_of", export_deadline),
    ("tenant_migration.import_rollback", "_is_dead", dead_import),
    ("tenant_migration.services_import_run", "extend_import_retention", kept_longer),
    ("space_controls.services_schedule", "_dropped_for_move", moved_schedule),
    ("space_controls.announcement_claims", "stuck", stuck_claim),
))
