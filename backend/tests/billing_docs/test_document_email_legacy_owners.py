"""R8: failed owners and legacy queued workers cannot create replacement attempts."""
from unittest.mock import Mock, patch

import pytest
from django.utils import timezone

from apps.integrations.dispatch import dispatch_email
from apps.integrations.dispatch_delivery import _deliver
from apps.integrations.document_email_dispatch import allow_document_attempt
from apps.integrations.document_email_state import document_identity
from apps.integrations.models import DailyEmailCounter, EmailLog
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.models_document_email import DocumentEmailIntent
from apps.integrations.notification_delivery import ensure_deliveries, fallback_if_exhausted
from apps.integrations.notification_tasks import deliver_envelope
from apps.integrations.tasks import _claim_log, deliver_email_task
from apps.operations.models import CloudEmailBudgetAccount, CloudEmailReservation
from apps.payments.notifications_p2 import notify_document
from tests.billing_docs.test_document_email_producers import no_envelope_bill
from tests.billing_docs.test_email_recovery import set_switch
from tests.billing_docs.test_email_recovery_orderings import DISABLED, business_snapshot

pytestmark = pytest.mark.django_db(transaction=True)


def log_values(document, envelope, kind):
    return dict(makerspace=document.makerspace, recipient_id=document.payment.member_id,
        to_email=document.payment.member.email, subject="Document", text_body="Document issued",
        feature="payments", stream="payments", event="document_issued", audience="requester",
        source_kind=kind, source_id=envelope.pk if kind == "notification.direct" else document.pk,
        source_metadata={"p2_direct": document_identity(document)["intent_key"], "address_owner": True,
                         "document": {"document_id": document.pk, "kind": document.kind}})


def terminal_owner(document, owner):
    intent = DocumentEmailIntent.objects.get(**document_identity(document))
    assert (intent.state, intent.generation, intent.reason, intent.owner_kind, intent.owner_id,
            intent.email_log_id) == ("sent", 0, "", "direct", owner.pk, owner.pk)
    return DocumentEmailIntent.objects.values().get(pk=intent.pk)


@pytest.mark.parametrize("kind", ["notification.direct", "payments.document"])
@pytest.mark.parametrize("retryable", [False, True])
@pytest.mark.parametrize("evidence", ["disabled_log", "disabled_marker", "failed_only"])
@pytest.mark.parametrize("switch", ["email", "billing.documents"])
def test_failed_legacy_owner_survives_explicit_public_and_worker_reservations(
        document, document_mail, lane, settings, monkeypatch, kind, retryable, evidence, switch,
        django_capture_on_commit_callbacks, mailoutbox):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full" if retryable else "free"
    lane.space.email_provider = "resend"
    lane.space.resource_limit_overrides = {**lane.space.resource_limit_overrides, "email": 10}
    lane.space.save(update_fields=["email_provider", "resource_limit_overrides"])
    envelope = document_mail.route("envelope")
    if kind == "payments.document" and evidence != "disabled_marker":
        with patch("apps.payments.notifications_p2.direct_mail_unless_routed"):
            document = no_envelope_bill(lane, document, django_capture_on_commit_callbacks)
        envelope = None
    values = log_values(document, envelope, kind)
    reason = DISABLED if switch == "email" else "notification_source_disabled"
    if evidence == "disabled_log":
        EmailLog.objects.create(**values, status="skipped", error=reason)
    elif evidence == "disabled_marker":
        envelope.routing_snapshot = {**envelope.routing_snapshot, "_disabled_dispatch": reason}
        envelope.save(update_fields=["routing_snapshot"])
    owner = EmailLog.objects.create(**values, status="failed", error="transport_timeout",
                                    attempts=1, email_retryable=retryable)
    DocumentEmailIntent.objects.filter(document=document).delete()
    counter = DailyEmailCounter.objects.create(makerspace=lane.space, day=timezone.now().date(), count=2)
    if not retryable:
        # A redacted free-profile timeout may be non-retryable despite acceptance
        # still being uncertain. Plenty of quota must not become a fresh budget.
        settings.FREE_EMAIL_ACCOUNT_KEY = "legacy-document-owner"
        settings.FREE_EMAIL_DAILY_CAP = 10
        settings.FREE_EMAIL_MONTHLY_CAP = 100
        account = CloudEmailBudgetAccount.objects.create(key="legacy-document-owner", provider="resend",
                                                       reset_timezone="UTC")
        today = timezone.now().date()
        CloudEmailReservation.objects.create(account=account, log=owner, attempt_key=f"email:{owner.pk}:1",
            provider="resend", day=today, month=today.replace(day=1), recipients=1, state="uncertain")
    receipts = list(CloudEmailReservation.objects.order_by("pk").values())
    history = list(EmailLog.objects.filter(event="document_issued").order_by("pk").values())
    original, queued = business_snapshot(lane.space), list(lane.enqueued)
    smtp = Mock()
    monkeypatch.setattr("apps.integrations.mail_providers.delivery.send", smtp)
    with patch("apps.integrations.dispatch_outbox._enqueue") as enqueue, \
            patch("apps.integrations.transient_mail.queue_email") as transient:
        for _ in range(2):
            document.makerspace.refresh_from_db()
            with django_capture_on_commit_callbacks(execute=True):
                notify_document(document)
                reserved = dispatch_email(**values, sync=False)
            assert reserved.pk == owner.pk
            terminal_owner(document, owner)
            assert allow_document_attempt(owner) is True
            if envelope:
                ensure_deliveries(envelope)
                fallback_if_exhausted(envelope)
                deliver_envelope(envelope.pk)
            if not retryable:
                assert _claim_log(owner.pk) is None
                deliver_email_task(owner.pk)
        enqueue.assert_not_called()
        transient.assert_not_called()
    if envelope:
        assert envelope.deliveries.filter(channel="email").count() == 0
    else:
        assert NotificationEnvelope.objects.filter(source_kind="payments.document", source_id=str(document.pk)).count() == 0
    assert list(EmailLog.objects.filter(event="document_issued").order_by("pk").values()) == history
    assert list(CloudEmailReservation.objects.order_by("pk").values()) == receipts
    counter.refresh_from_db()
    assert counter.count == 2 and DailyEmailCounter.objects.filter(makerspace=lane.space).count() == 1
    assert lane.enqueued == queued and smtp.call_count == 0
    assert mailoutbox == [] and document_mail.rendered == []
    assert business_snapshot(lane.space) == original


@pytest.mark.parametrize("kind", ["notification.direct", "payments.document"])
@pytest.mark.parametrize("switch", ["email", "billing.documents"])
def test_positive_legacy_disabled_skip_without_reserved_owner_still_recovers(
        document, document_mail, lane, settings, kind, switch,
        django_capture_on_commit_callbacks, mailoutbox):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    envelope = document_mail.route("envelope")
    reason = DISABLED if switch == "email" else "notification_source_disabled"
    original_skip = EmailLog.objects.create(**log_values(document, envelope, kind), status="skipped", error=reason)
    DocumentEmailIntent.objects.filter(document=document).delete()
    history = EmailLog.objects.values().get(pk=original_skip.pk)
    original, queued = business_snapshot(lane.space), lane.enqueued.count(envelope.pk)
    set_switch(lane.space, switch, False)
    deliver_email_task(original_skip.pk)
    assert DocumentEmailIntent.objects.filter(document=document).count() == 0
    assert mailoutbox == [] and document_mail.rendered == []
    set_switch(lane.space, switch, True)
    document.makerspace.refresh_from_db()
    with django_capture_on_commit_callbacks(execute=True):
        notify_document(document)
    intent = DocumentEmailIntent.objects.get(document=document)
    assert (intent.state, intent.generation, intent.owner_kind, intent.owner_id) == ("recovery_approved", 1, "", None)
    assert lane.enqueued.count(envelope.pk) == queued + 1
    deliver_envelope(envelope.pk)
    leg = envelope.deliveries.get(channel="email")
    intent.refresh_from_db()
    assert (intent.state, intent.generation, intent.owner_kind, intent.owner_id) == ("sent", 1, "envelope", leg.pk)
    assert (leg.state, leg.last_error, leg.attempt_count, leg.retryable) == ("sent", "", 1, False)
    log = EmailLog.objects.get(source_kind="notification.envelope", source_id=envelope.pk)
    assert (log.status, log.error, log.attempts, log.recipient_id) == ("sent", "", 1, document.payment.member_id)
    assert len(mailoutbox) == 1 and mailoutbox[0].to == [document.payment.member.email]
    assert mailoutbox[0].attachments == [(f"{document.number}.pdf", b"%PDF-1.7\nprivate-payer-document-1", "application/pdf")]
    assert document_mail.rendered == [document.pk]
    assert EmailLog.objects.values().get(pk=original_skip.pk) == history
    assert EmailLog.objects.filter(event="document_issued").count() == 2
    assert business_snapshot(lane.space) == original


@pytest.mark.parametrize("kind", ["notification.direct", "payments.document"])
@pytest.mark.parametrize("switch", ["email", "billing.documents"])
def test_legacy_queued_owner_is_admitted_before_disabled_worker_skip(
        document, document_mail, lane, settings, monkeypatch, kind, switch,
        django_capture_on_commit_callbacks, mailoutbox):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    envelope = document_mail.route("envelope")
    if kind == "payments.document":
        # Exercise the actual no-envelope producer representation, with requester
        # selection intentionally absent. Do not reserve any mail during setup.
        with patch("apps.payments.notifications_p2.direct_mail_unless_routed"):
            document = no_envelope_bill(lane, document, django_capture_on_commit_callbacks)
        envelope = None
    values = log_values(document, envelope, kind)
    owner = EmailLog.objects.create(**values, status="pending")
    DocumentEmailIntent.objects.filter(document=document).delete()
    assert DocumentEmailIntent.objects.filter(document=document).count() == 0
    original, queued = business_snapshot(lane.space), list(lane.enqueued)
    counter_history = list(DailyEmailCounter.objects.filter(makerspace=lane.space).values())
    smtp = Mock()
    monkeypatch.setattr("apps.integrations.mail_providers.delivery.send", smtp)
    reason = DISABLED if switch == "email" else "notification_source_disabled"
    set_switch(lane.space, switch, False)
    # The real task claims PENDING -> SENDING before calling the early-off path.
    deliver_email_task(owner.pk)
    owner.refresh_from_db()
    assert (owner.status, owner.error, owner.attempts) == ("skipped", reason, 0)
    saved_intent = terminal_owner(document, owner)  # Assert before any later bootstrap.
    history = EmailLog.objects.values().get(pk=owner.pk)
    set_switch(lane.space, switch, True)
    with patch("apps.integrations.dispatch_outbox._enqueue") as enqueue, \
            patch("apps.integrations.transient_mail.queue_email") as transient:
        for _ in range(2):
            document.makerspace.refresh_from_db()
            with django_capture_on_commit_callbacks(execute=True):
                notify_document(document)
                reserved = dispatch_email(**values, sync=False)
            assert reserved.pk == owner.pk
            assert _claim_log(owner.pk) is None
            deliver_email_task(owner.pk)
            _deliver(EmailLog.objects.get(pk=owner.pk))
            if envelope:
                ensure_deliveries(envelope)
                fallback_if_exhausted(envelope)
                deliver_envelope(envelope.pk)
                assert envelope.deliveries.filter(channel="email").count() == 0
        enqueue.assert_not_called()
        transient.assert_not_called()
    assert DocumentEmailIntent.objects.values().get(document=document) == saved_intent
    assert EmailLog.objects.values().get(pk=owner.pk) == history
    assert EmailLog.objects.filter(event="document_issued").count() == 1
    assert list(DailyEmailCounter.objects.filter(makerspace=lane.space).values()) == counter_history
    assert lane.enqueued == queued and smtp.call_count == 0
    assert mailoutbox == [] and document_mail.rendered == []
    if envelope is None:
        assert NotificationEnvelope.objects.filter(source_kind="payments.document", source_id=str(document.pk)).count() == 0
    assert business_snapshot(lane.space) == original
