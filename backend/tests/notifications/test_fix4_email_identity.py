"""R1-4: canonical mail has one log/key and never repeats unknown acceptance."""
from tests.support.concurrency import _BoundedThreadPoolExecutor as ThreadPoolExecutor
from datetime import timedelta
import smtplib

import pytest
from django.core import mail
from django.core.mail import get_connection
from django.db import close_old_connections, connections, IntegrityError, transaction
from django.utils import timezone

from apps.integrations import dispatch_delivery
from apps.integrations.models_contract import NotificationDelivery
from apps.integrations.models_email import EmailLog
from apps.integrations.notification_builtin import send_builtin
from apps.integrations.notification_delivery import claim, ensure_deliveries, send
from apps.notifications.models_preferences import NotificationPreference
from tests.lock_order_tracker import track_lock_order
from tests.notifications_contract.conftest import contract  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_notifications]


@pytest.fixture
def email_delivery(contract, monkeypatch, settings):
    settings.PII_ENCRYPTION_ENABLED = False
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    monkeypatch.setattr("apps.integrations.notification_outbox.enqueue", lambda *_: None)
    monkeypatch.setattr("apps.integrations.dispatch_outbox._enqueue", lambda *_: None)
    connection = get_connection("django.core.mail.backends.locmem.EmailBackend")
    monkeypatch.setattr("apps.integrations.email.makerspace_mail_connection", lambda *_, **_more: (connection, "sender@example.test"))
    contract.space.enabled_modules = sorted(set(contract.space.enabled_modules) | {"email", "notifications"})
    contract.space.save(update_fields=["enabled_modules"])
    NotificationPreference.objects.create(makerspace=contract.space, user=contract.user,
        category="hardware_requests", channels=["email"], email_fallback=False)
    envelope = contract.envelope()
    ensure_deliveries(envelope)
    return contract, envelope.deliveries.get(channel="email"), connection


def expire(row):
    NotificationDelivery.objects.filter(pk=row.pk).update(claim_until=timezone.now() - timedelta(seconds=1))


def test_sent_log_reconciles_worker_death_without_another_mail(email_delivery):
    c, row, _ = email_delivery
    attempted = claim(row.pk)
    result = send_builtin(attempted, {"subject": "Accepted", "text": "One receipt"})
    log = EmailLog.objects.get(source_kind="notification.envelope")
    assert (result.accepted, log.status, log.attempts, len(mail.outbox)) == (True, "sent", 1, 1)
    expire(row)
    send(row.pk)
    send(row.pk)
    row.refresh_from_db()
    assert (row.state, row.last_error, row.attempt_count, row.provider_id, row.claim_until) == ("sent", "", 1, f"email:{log.pk}", None)
    assert EmailLog.objects.filter(source_kind="notification.envelope").count() == 1
    assert len(mail.outbox) == 1


def test_accepted_receipt_survives_failed_sent_write(email_delivery, monkeypatch):
    _, row, _ = email_delivery
    original = dispatch_delivery.lease_save

    class WorkerDeath(BaseException):
        pass

    def die_before_sent(log, update_fields):
        if (log.source_kind == "notification.envelope"
                and log.status == EmailLog.Status.SENT and "status" in update_fields):
            raise WorkerDeath()
        return original(log, update_fields)

    # Decision 1256 requires canonical sends to run outside a transaction.
    assert transaction.get_autocommit()
    with monkeypatch.context() as patch:
        # FIX-876 finalizes mail with a lease-checked update.
        patch.setattr(dispatch_delivery, "lease_save", die_before_sent)
        with pytest.raises(WorkerDeath):
            send(row.pk)

    log = EmailLog.objects.get(source_kind="notification.envelope")
    assert (log.status, log.source_metadata["canonical_acceptance"], len(mail.outbox)) == (
        EmailLog.Status.SENDING, "accepted", 1)
    expire(row)
    # The dead worker's claim on the mail itself is taken over only once it is stale.
    EmailLog.objects.filter(pk=log.pk).update(updated_at=timezone.now() - timedelta(hours=1))
    send(row.pk)
    row.refresh_from_db()
    log.refresh_from_db()
    assert log.status == EmailLog.Status.SENT
    assert (row.state, row.attempt_count, row.provider_id, row.last_error) == ("sent", 1, f"email:{log.pk}", "")
    assert EmailLog.objects.filter(source_kind="notification.envelope").count() == 1
    assert len(mail.outbox) == 1


def test_timeout_is_held_and_never_reported_as_failure_or_recovery(email_delivery, monkeypatch):
    _, row, connection = email_delivery
    calls, incidents = [], []
    def unknown(messages):
        calls.append(messages[0])
        raise TimeoutError()
    monkeypatch.setattr(connection, "send_messages", unknown)
    monkeypatch.setattr("apps.integrations.operation_failure_hooks.safely", lambda **kwargs: incidents.append(kwargs))
    send(row.pk)
    send(row.pk)
    row.refresh_from_db()
    log = EmailLog.objects.get(source_kind="notification.envelope")
    assert (row.state, row.last_error, row.retryable, row.attempt_count, row.next_attempt_at) == (
        "held", "unknown_provider_outcome", False, 1, None)
    assert (log.source_metadata["canonical_acceptance"], log.email_retryable, len(calls), incidents) == ("unknown", False, 1, [])
    from apps.integrations.tasks import _claim_log
    assert _claim_log(log.pk) is None
    assert EmailLog.objects.filter(source_kind="notification.envelope").count() == 1


def test_only_proven_nonacceptance_retries_the_same_log(email_delivery, monkeypatch):
    _, row, connection = email_delivery
    original = connection.send_messages
    calls = []
    def rejected_once(messages):
        calls.append(messages[0].spaceworks_idempotency_key)
        if len(calls) == 1:
            raise smtplib.SMTPRecipientsRefused({"owner@example.test": (450, "try later")})
        return original(messages)
    monkeypatch.setattr(connection, "send_messages", rejected_once)
    send(row.pk)
    log = EmailLog.objects.get(source_kind="notification.envelope")
    assert (log.source_metadata["canonical_acceptance"], log.attempts) == ("rejected", 1)
    NotificationDelivery.objects.filter(pk=row.pk).update(next_attempt_at=None)
    send(row.pk)
    row.refresh_from_db(); log.refresh_from_db()
    assert (row.state, row.last_error, log.status, log.attempts, len(calls), len(mail.outbox)) == ("sent", "", "sent", 2, 2, 1)
    assert calls[0] == calls[1]
    assert EmailLog.objects.filter(source_kind="notification.envelope").count() == 1


def test_duplicate_workers_and_database_uniqueness_keep_one_log(email_delivery):
    _, row, _ = email_delivery
    def worker(_):
        close_old_connections()
        try:
            send(row.pk)
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(worker, range(2), timeout=30))
    row.refresh_from_db()
    log = EmailLog.objects.get(source_kind="notification.envelope")
    assert (row.state, row.attempt_count, log.status, len(mail.outbox)) == ("sent", 1, "sent", 1)
    with pytest.raises(IntegrityError), transaction.atomic():
        EmailLog.objects.create(source_kind="notification.envelope", source_id=log.source_id,
            source_metadata={"delivery_id": row.pk}, makerspace=log.makerspace,
            recipient=log.recipient, to_email="", subject="Duplicate")
    assert EmailLog.objects.filter(source_kind="notification.envelope").count() == 1


def test_direct_email_reservation_enters_fence_before_quota_lock(email_delivery):
    from apps.integrations.dispatch_outbox import _reserve_email

    contract, _, _ = email_delivery
    values = {"makerspace": contract.space, "connection_kind": "makerspace",
              "to_email": contract.user.email, "subject": "Direct mail", "source_metadata": {}}
    with track_lock_order(pii=True) as traces:
        log = _reserve_email(values)
    assert traces[0][:3] == [(0, "pii_global"), (0, f"pii_tenant:{contract.space.pk}"),
                             (2, "makerspaces_makerspace")]
    assert (log.status, log.error) == ("pending", "")


def test_quota_recovery_reserves_again_without_a_second_log(email_delivery, monkeypatch):
    _, row, _ = email_delivery
    from apps.integrations import dispatch_outbox
    original = dispatch_outbox._reserve_email
    reservations = []
    def quota(values):
        reservations.append(values.get("held_intent"))
        if len(reservations) == 1:
            return dispatch_outbox._create_email_log(**values, status="failed", error="limit_reached")
        return original(values)
    monkeypatch.setattr(dispatch_outbox, "_reserve_email", quota)
    from apps.integrations.models_contract import NotificationEnvelope
    levels = {NotificationEnvelope._meta.db_table: 5, NotificationDelivery._meta.db_table: 5}
    with track_lock_order(pii=True, extra_levels=levels) as admission:
        send(row.pk)
    log = EmailLog.objects.get(source_kind="notification.envelope")
    assert (log.status, log.error, log.source_metadata["canonical_admission"], len(mail.outbox)) == (
        "failed", "limit_reached", "held", 0,
    )
    NotificationDelivery.objects.filter(pk=row.pk).update(next_attempt_at=None)
    with track_lock_order(pii=True, extra_levels=levels) as readmission:
        send(row.pk)
    for traces in (admission, readmission):
        reservations_under_fence = [trace for trace in traces if (0, f"pii_tenant:{row.makerspace_id}") in trace
                                    and (5, NotificationDelivery._meta.db_table) in trace]
        assert reservations_under_fence
        assert reservations_under_fence[0][0] == (0, "pii_global")
    log.refresh_from_db(); row.refresh_from_db()
    assert reservations[0] is None and reservations[1].pk == log.pk
    assert (log.status, row.state, len(mail.outbox)) == ("sent", "sent", 1)
    assert EmailLog.objects.filter(source_kind="notification.envelope").count() == 1


@pytest.mark.parametrize("state", ["sent", "delivered", "read"])
def test_proved_mail_acceptance_never_regresses_progress(email_delivery, state):
    _, row, _ = email_delivery
    send(row.pk)
    NotificationDelivery.objects.filter(pk=row.pk).update(state=state)
    send(row.pk)
    row.refresh_from_db()
    assert (row.state, row.attempt_count, len(mail.outbox)) == (state, 1, 1)


def test_free_retry_hook_cannot_rearm_uncertain_canonical_mail(email_delivery):
    from apps.integrations.mail_providers.outbox import failed_delivery
    log = EmailLog(source_kind="notification.envelope", source_metadata={"canonical_acceptance": "unknown"},
        email_retryable=True, email_retry_at=timezone.now())
    failed_delivery(log, TimeoutError())
    assert (log.email_retryable, log.email_retry_at) == (False, None)


def test_reusing_mail_log_keeps_the_four_attempt_budget(email_delivery, monkeypatch):
    _, row, connection = email_delivery
    calls = []
    def rejected(messages):
        calls.append(messages[0].spaceworks_idempotency_key)
        raise smtplib.SMTPRecipientsRefused({"owner@example.test": (450, "try later")})
    monkeypatch.setattr(connection, "send_messages", rejected)
    for _ in range(6):
        NotificationDelivery.objects.filter(pk=row.pk).update(next_attempt_at=None)
        send(row.pk)
    row.refresh_from_db()
    log = EmailLog.objects.get(source_kind="notification.envelope")
    assert (row.state, row.retryable, row.attempt_count, log.status, log.attempts, log.email_retryable) == (
        "failed", False, 4, "failed", 4, False)
    assert len(calls) == 4 and len(set(calls)) == 1 and len(mail.outbox) == 0
    from apps.integrations.tasks import _claim_log
    assert _claim_log(log.pk) is None
