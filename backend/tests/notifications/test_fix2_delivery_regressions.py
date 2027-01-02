"""Shared regressions from the 21-batch notification run (602/605/609)."""
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.integrations.models_contract import NotificationDelivery, NotificationEnvelope
from apps.integrations.models_email import EmailLog, EmailTemplate
from apps.integrations.models_notifications import NotificationPreference as TenantPreference
from apps.integrations.notification_delivery import ensure_deliveries, send
from apps.integrations.notification_tasks import deliver_envelope
from apps.integrations.operation_failure_notifications import prepare
from apps.integrations.operation_failure_policy import observe, quota_warning, sweep
from apps.notifications.models_inbox import NotificationInboxRow
from apps.notifications.models_preferences import NotificationPreference
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from tests.notifications_contract.conftest import contract  # noqa: F401
from tests.notifications.test_terminal_failure_escalation import world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_notifications]


@pytest.fixture(autouse=True)
def retain_queued_intents(monkeypatch):
    # Transactional gate proofs commit setup; broker/provider work stays queued.
    monkeypatch.setattr("apps.integrations.notification_outbox.enqueue", lambda *_: None)
    monkeypatch.setattr("apps.integrations.dispatch_outbox._enqueue", lambda *_: None)
    monkeypatch.setattr("apps.integrations.platform_mail_intents._enqueue", lambda *_: None)


@pytest.mark.parametrize("remove_recipient", [False, True])
def test_quiet_check_locks_only_delivery_and_worker_finishes_once(contract, remove_recipient):
    c = contract
    c.space.enabled_modules = sorted(set(c.space.enabled_modules) | {"notifications"})
    c.space.enabled_features = sorted(set(c.space.enabled_features) | {"notifications.member_inbox"})
    c.space.save(update_fields=["enabled_modules", "enabled_features"])
    NotificationPreference.objects.create(makerspace=c.space, user=c.user,
        category="hardware_requests", channels=["in_app"], email_fallback=False)
    envelope = c.envelope()
    ensure_deliveries(envelope)
    delivery = NotificationDelivery.objects.get(envelope=envelope)
    if remove_recipient:
        NotificationEnvelope.objects.filter(pk=envelope.pk).update(recipient=None)
        send(delivery.pk)
    else:
        deliver_envelope(envelope.pk)
    delivery.refresh_from_db()
    assert (delivery.state, delivery.last_error, delivery.attempt_count, delivery.claim_until) == (
        ("skipped", "live_eligibility_changed", 1, None) if remove_recipient else ("sent", "", 1, None))
    assert NotificationInboxRow.objects.filter(makerspace=c.space, user=c.user).count() == int(not remove_recipient)
    send(delivery.pk)
    delivery.refresh_from_db()
    assert delivery.attempt_count == 1
    assert NotificationInboxRow.objects.filter(makerspace=c.space, user=c.user).count() == int(not remove_recipient)
    if not remove_recipient:
        envelope.refresh_from_db()
        assert envelope.processed_at is not None


def test_quota_mail_ignores_optional_choices_but_keeps_suppression_and_authority():
    from apps.integrations.email_preferences import address_hash
    from apps.integrations.models_suppression import EmailSuppression
    from apps.makerspaces.models import MakerspaceMembership

    space, manager = world("fix2-mandatory-quota")
    space.enabled_modules = [key for key in space.enabled_modules if key not in {"email", "notifications"}]
    space.save(update_fields=["enabled_modules"])
    TenantPreference.objects.create(makerspace=space, feature="api_access", channel="email", enabled=False)
    NotificationPreference.objects.create(makerspace=space, user=manager, category="api_access",
        channels=[], event_overrides={"quota_warning": False})
    quota_warning(space, "sms", "2026-11", 80, 100)
    log = EmailLog.objects.get(source_kind="operations.attention")
    assert (log.recipient_id, log.makerspace_id, log.event) == (manager.pk, None, "quota_warning")
    assert prepare(log) is True
    MakerspaceMembership.staff_tracks.filter(makerspace=space, user=manager).update(status="revoked")
    assert prepare(log) is False
    MakerspaceMembership.staff_tracks.filter(makerspace=space, user=manager).update(status="active")
    assert prepare(log) is True
    EmailSuppression.objects.create(makerspace=space,
        address_hash=address_hash(space.pk, manager.email), reason="bounce")
    assert prepare(log) is False
    assert EmailLog.objects.filter(source_kind="operations.attention").count() == 1


def test_escalation_skips_frozen_tenant_and_resumes_exactly_once(monkeypatch):
    space, _ = world("fix2-frozen-attention")
    start = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: start)
    monkeypatch.setattr("apps.audit.services.datetime", SimpleNamespace(now=lambda _: timezone.now()))
    incident = observe(space=space, integration="sms", kind="delivery")
    SourceMigrationGate.objects.create(makerspace=space, state="quiesced", owner_id=uuid4(),
        heartbeat_at=start, lease_expires_at=start + timedelta(days=2))
    monkeypatch.setattr(timezone, "now", lambda: start + timedelta(hours=24))
    assert sweep() == {"skipped": 1}
    assert AuditLog.objects.filter(action="operations.failure_alerted", meta__escalation=True).count() == 0
    SourceMigrationGate.objects.filter(makerspace=space).update(state="open", owner_id=None)
    assert sweep() == {"skipped": 0}
    assert sweep() == {"skipped": 0}
    receipt = AuditLog.objects.get(action="operations.failure_alerted", meta__escalation=True)
    assert receipt.meta["incident_id"] == incident.pk
    root = space.slug + "-root"
    assert list(EmailLog.objects.filter(source_kind="operations.attention", source_id=str(receipt.pk))
        .values_list("recipient__username", "event")) == [(root, "failure_escalated")]


@pytest.mark.parametrize("family,audience", [
    ("reimbursement", "member"), ("reimbursement", "staff"),
    ("payout", "member"), ("payout", "staff"), ("authority", "member"), ("authority", "staff"),
])
def test_private_editors_render_values_instead_of_dictionary_keys(family, audience):
    from apps.integrations.notification_catalog_authority import render as authority_render
    from apps.integrations.notification_catalog_money import render as money_render, template_key

    space, manager = world("fix2-render-" + family + "-" + audience)
    stream, event = {
        ("reimbursement", "member"): ("events", "reimbursement.requested"),
        ("reimbursement", "staff"): ("events", "reimbursement.claim_submitted"),
        ("payout", "member"): ("payments", "event_payout.approved"),
        ("payout", "staff"): ("payments", "event_payout.payee_review_required"),
        ("authority", "member"): ("accounts", "staff_role_changed"),
        ("authority", "staff"): ("accounts", "staff_role_changed"),
    }[(family, audience)]
    EmailTemplate.objects.create(makerspace=space, stream=stream,
        audience="staff" if audience == "staff" else "requester", key=template_key(event),
        subject="Update for {{ makerspace.name }}", text_body="Review this private record.",
        html_body="<p>Review this private record.</p>", is_active=True)
    envelope = SimpleNamespace(makerspace=space, recipient=manager, stream=stream, event=event, audience=audience)
    rendered = authority_render(envelope) if family == "authority" else money_render(envelope, "/member")
    assert rendered == {"subject": "Update for " + space.name, "text": "Review this private record.",
        "html": "<p>Review this private record.</p>",
        "link": f"/m/{space.slug}/admin/staff" if family == "authority" and audience == "staff" else
                f"/m/{space.slug}/admin" if family == "authority" else "/member"}
