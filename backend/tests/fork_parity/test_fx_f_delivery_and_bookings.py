"""Fork parity for bookable space reactivation and queued delivery."""

from datetime import timedelta
from io import StringIO
from unittest.mock import Mock

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.bookings.models import Booking
from apps.integrations import dispatch_outbox
from apps.integrations.destinations import NotificationScope
from apps.integrations.dispatch_channels import dispatch_channel
from apps.integrations.dispatch_channels_delivery import _deliver_notification
from apps.integrations.dispatch_delivery import _deliver
from apps.integrations.models import DailyEmailCounter, EmailLog
from apps.integrations.models_destinations import DestinationCategoryScope
from apps.integrations.services import EmailRetryError, retry_email_log
from apps.integrations.tasks import _claim_log, _claim_notification_log
from apps.inventory.models import Category
from apps.managed_hosting.models import HostingPlan, SpaceHostingType, SpacePlanAssignment
from tests.bookings.admin_api_helpers import booking, client_for, grant, space, tenant, user
from tests.test_notification_destinations import webhook_destination


pytestmark = pytest.mark.django_db


def test_booking_reactivation_is_audited_and_grants_no_access_to_other_tenants():
    maker, outsider = tenant("fx-f-bookings"), tenant("fx-f-bookings-outside")
    manager, other_manager = user("fx-f-booking-manager"), user("fx-f-outside-manager")
    grant(manager, maker)
    grant(other_manager, outsider)
    resource = space(maker, is_active=False)
    previous = booking(resource, status=Booking.Status.CANCELLED)
    url = reverse("admin-bookable-space-reactivate", args=[resource.pk])
    denied = client_for(other_manager).post(url, {}, format="json")
    assert (denied.status_code, denied.data["code"]) == (404, "not_found")
    client = client_for(manager)

    activated = client.post(url, {}, format="json")
    assert (activated.status_code, activated.data["is_active"]) == (200, True)
    previous.refresh_from_db()
    assert previous.status == Booking.Status.CANCELLED
    audit = AuditLog.objects.get(action="booking.space_reactivated", target_id=str(resource.pk))
    assert (audit.makerspace_id, audit.actor_id) == (maker.pk, manager.pk)
    repeated = client.post(url, {}, format="json")
    assert (repeated.status_code, repeated.data["code"]) == (409, "space_already_active")
    maker.enabled_modules = [module for module in maker.enabled_modules if module != "bookings"]
    maker.save(update_fields=["enabled_modules"])
    disabled = client.post(url, {}, format="json")
    assert (disabled.status_code, disabled.data["code"]) == (404, "module_disabled")
    assert AuditLog.objects.filter(action="booking.space_reactivated").count() == 1


@pytest.fixture
def mail_space(settings, monkeypatch):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    settings.MANAGED_PLANS_ENABLED = False
    monkeypatch.setattr("apps.integrations.email.makerspace_mail_connection", lambda *_, **_more: (None, "sender@example.test"))
    return tenant("fx-f-email")


def dispatch(space):
    return dispatch_outbox.dispatch_email(
        to_email="recipient@example.test", subject="Update", text_body="An update", makerspace=space, sync=True,
    )


@pytest.mark.parametrize("kind, cap", [("daily", 0), ("daily", 1), ("monthly", 0)])
def test_capped_email_is_terminal_across_retry_duplicates_and_outbox(
    mail_space, settings, monkeypatch, kind, cap,
):
    transport = Mock()
    enqueue = Mock()
    monkeypatch.setattr("apps.integrations.mail_providers.delivery.send", transport)
    monkeypatch.setattr("apps.integrations.dispatch_outbox._enqueue", enqueue)
    monkeypatch.setattr("apps.integrations.dispatch._enqueue", enqueue)
    if kind == "daily":
        mail_space.resource_limit_overrides = {"email": cap}
        mail_space.save(update_fields=["resource_limit_overrides"])
        if cap:
            assert dispatch(mail_space).status == EmailLog.Status.SENT
        reason = "Daily email limit reached for this space."
    else:
        settings.MANAGED_PLANS_ENABLED = True
        settings.PLATFORM_DOMAIN_SUFFIX = ".space-works.test"
        SpaceHostingType.objects.update_or_create(makerspace=mail_space, defaults={"hosting_type": "hosted"})
        plan = HostingPlan.objects.create(key="fx-f-cap", name="Email cap", limits={"email_monthly": cap})
        SpacePlanAssignment.objects.create(makerspace=mail_space, plan=plan)
        mail_space.resource_limit_overrides = {"platform_email_monthly": 100}
        mail_space.save(update_fields=["resource_limit_overrides"])
        reason = "This space has used the emails this month included in its plan (0)."
    denied = dispatch(mail_space)
    assert (denied.status, denied.error, denied.attempts, denied.email_retryable) == ("failed", reason, 0, False)
    assert denied.source_metadata["quota_refusal"] == f"email_{kind}_limit_reached"
    with pytest.raises(EmailRetryError, match=r"^Email quota or source admission refused\.$"):
        retry_email_log(None, denied)
    assert _claim_log(denied.pk) is None

    later = timezone.now() + timedelta(days=1)
    monkeypatch.setattr(timezone, "now", lambda: later)
    if kind == "monthly":
        plan.limits = {"email_monthly": 10}
        plan.save(update_fields=["limits"])
    call_command("flush_email_outbox", max_age_hours=48, stdout=StringIO())
    _deliver(denied)
    assert _claim_log(denied.pk) is None
    denied.refresh_from_db()
    assert (denied.status, denied.error, denied.attempts) == ("failed", reason, 0)
    assert transport.call_count == cap
    enqueue.assert_not_called()


def test_transport_failure_can_retry_using_its_reserved_slot(mail_space, monkeypatch):
    mail_space.resource_limit_overrides = {"email": 1}
    mail_space.save(update_fields=["resource_limit_overrides"])
    transport = Mock(side_effect=[OSError("temporary provider failure"), None])
    monkeypatch.setattr("apps.integrations.mail_providers.delivery.send", transport)
    log = dispatch(mail_space)
    assert (log.status, log.error, log.attempts) == ("failed", "email_delivery_failed:OSError", 1)
    with pytest.MonkeyPatch.context() as patcher:
        patcher.setattr("apps.integrations.dispatch_outbox._enqueue", Mock())
        patcher.setattr("apps.integrations.dispatch._enqueue", Mock())
        assert retry_email_log(None, log).status == EmailLog.Status.PENDING
    _deliver(_claim_log(log.pk))
    log.refresh_from_db()
    assert (log.status, log.error, log.attempts) == ("sent", "", 2)
    assert transport.call_count == 2
    assert DailyEmailCounter.objects.get(makerspace=mail_space).count == 1


def test_outbox_insert_failure_rolls_back_quota_reservation(mail_space, monkeypatch):
    mail_space.resource_limit_overrides = {"email": 1}
    mail_space.save(update_fields=["resource_limit_overrides"])
    with pytest.MonkeyPatch.context() as patcher:
        patcher.setattr(dispatch_outbox, "_create_email_log", Mock(side_effect=RuntimeError("insert failed")))
        with pytest.raises(RuntimeError, match="^insert failed$"):
            dispatch(mail_space)
    assert not DailyEmailCounter.objects.filter(makerspace=mail_space).exists()
    monkeypatch.setattr("apps.integrations.mail_providers.delivery.send", Mock())
    assert dispatch(mail_space).status == EmailLog.Status.SENT
    assert DailyEmailCounter.objects.get(makerspace=mail_space).count == 1


@pytest.mark.parametrize("change, state, reason", [
    ("deactivate", "skipped", "notification_destination_inactive"),
    ("narrow", "skipped", "notification_destination_out_of_scope"),
    ("delete", "skipped", "notification_destination_unavailable"),
    ("none", "sent", ""),
])
def test_queued_room_rechecks_current_destination(change, state, reason, settings, monkeypatch):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    maker = tenant("fx-f-notification-room")
    maker.set_slack_webhook_url("https://hooks.example/general")
    maker.save()
    room = webhook_destination(maker, "slack", "Workshop")
    original = Category.objects.create(makerspace=maker, name="Original", slug="original")
    other = Category.objects.create(makerspace=maker, name="Other", slug="other")
    link = DestinationCategoryScope.objects.create(destination=room, category=original)
    sender = Mock(return_value=True)
    monkeypatch.setattr("apps.integrations.webhooks.send_webhook", sender)
    [queued] = dispatch_channel(
        makerspace=maker, channel="slack", feature="maintenance", event="logged",
        text_body="Room notice", scope=NotificationScope(category=original), sync=False,
    )
    assert (queued.status, queued.destination_id) == ("pending", room.pk)
    claimed = _claim_notification_log(queued.pk)
    assert claimed.destination.is_active
    if change == "deactivate":
        room.is_active = False
        room.save(update_fields=["is_active"])
    elif change == "narrow":
        link.delete()
        DestinationCategoryScope.objects.create(destination=room, category=other)
    elif change == "delete":
        room.delete()
    _deliver_notification(claimed)
    queued.refresh_from_db()
    assert (queued.status, queued.error) == (state, reason)
    if change == "none":
        sender.assert_called_once_with(maker, channel="slack", text="Room notice", destination=room)
    else:
        sender.assert_not_called()
    assert _claim_notification_log(queued.pk) is None


@pytest.mark.parametrize("manual", [False, True])
def test_stale_email_claim_takeover_audits_uncertainty_once(mail_space, manual):
    log = EmailLog.objects.create(
        makerspace=mail_space, to_email="recipient@example.test", subject="Message",
        text_body="Private body", attempts=2,
    )
    first = _claim_log(log.pk)
    assert _claim_log(log.pk) is None
    assert not AuditLog.objects.filter(action="email.delivery_uncertain").exists()
    claimed_at = timezone.now() - timedelta(hours=1)
    EmailLog.objects.filter(pk=log.pk).update(updated_at=claimed_at)
    if manual:
        claimed = retry_email_log(None, first)
        assert claimed.status == EmailLog.Status.PENDING
        retry = AuditLog.objects.get(action="email.retried", target_id=str(log.pk))
        assert (retry.meta["previous_status"], retry.meta["attempts"]) == ("sending", 2)
    else:
        claimed = _claim_log(log.pk)
        assert claimed.status == EmailLog.Status.SENDING
    assert claimed.lease_token != first.lease_token
    entry = AuditLog.objects.get(action="email.delivery_uncertain", target_id=str(log.pk))
    assert entry.makerspace_id == mail_space.pk
    assert entry.meta == {"attempt": 3, "previous_claim_at": claimed_at.isoformat(), "previous_status": "sending"}
