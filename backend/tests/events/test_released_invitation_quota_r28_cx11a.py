"""R16: a definitively rejected invitation reacquires only its released platform slot."""
import re
import time
from datetime import timedelta
from uuid import uuid4

import pytest
from django.core.mail import EmailMultiAlternatives
from django.db import connection
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.orders_claims import find_claim
from apps.integrations.dispatch import dispatch_email
from apps.integrations.dispatch_delivery import _deliver
from apps.integrations.mail_providers.outbox import drain
from apps.integrations.mail_providers.budget import settle
from apps.integrations.models import DailyEmailCounter, EmailLog, PlatformEmailSettings
from apps.integrations.services import EmailRetryError, retry_email_log
from apps.integrations.tasks import _claim_log, deliver_email_task
from apps.managed_hosting.models import HostingPlan, SpacePlanAssignment, SpaceHostingType
from apps.managed_hosting.enforcement import monthly_used
from apps.managed_hosting.platform_limits import platform_used
from apps.operations.models import CloudEmailReservation
from apps.space_controls.write_policy import _permits
from tests.events.invitation_recovery_support_r26 import frozen, original_intent
from tests.events.orders_helpers import settle_offline
from tests.events.test_settlement_invitation_delivery_r25_cx11a import named_order

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


class Rejected(Exception):
    status_code = 429


@pytest.mark.parametrize("kind", ["tickets", "pass"])
@pytest.mark.parametrize("outcome", ["rejected", "uncertain"])
def test_released_platform_slot_requires_fresh_admission_at_every_invitation_recovery_entry(kind, outcome, settings, monkeypatch):
    monkeypatch.setattr(EmailMultiAlternatives, "send", lambda *args, **kwargs: 1)
    world = named_order(kind)
    world.seat = world.order.seats.order_by("pk").first()
    world.order.seats.exclude(pk=world.seat.pk).update(attendee_email="")
    world.seat.attendee_email = "released-r28@example.org"
    world.seat.save(update_fields=["attendee_email"])
    settings.MANAGED_PLANS_ENABLED = True
    settings.PLATFORM_DOMAIN_SUFFIX = ".space-works.test"
    SpaceHostingType.objects.update_or_create(makerspace=world.space, defaults={"hosting_type": "hosted"})
    plan = HostingPlan.objects.create(key="r28-" + uuid4().hex[:12], name="Released quota", limits={"email_monthly": 1000})
    SpacePlanAssignment.objects.create(makerspace=world.space, plan=plan)
    world.space.resource_limit_overrides = {"email": 100, "platform_email_monthly": 1}
    world.space.save(update_fields=["resource_limit_overrides"])
    cfg = PlatformEmailSettings.load()
    cfg.email_provider, cfg.from_email = "resend", "mail@example.org"
    cfg.set_email_provider_config({"api_key": "r28-provider-key"})
    cfg.save()
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "free"
    settings.FREE_EMAIL_ACCOUNT_KEY = "r28-account"
    settings.FREE_EMAIL_PROVIDER = "resend"
    settings.FREE_EMAIL_ACCOUNTS = {}
    settings.FREE_EMAIL_DAILY_CAP = settings.FREE_EMAIL_MONTHLY_CAP = 1000
    calls, accepted = [], []
    def transport(message, **kwargs):
        assert connection.get_autocommit() and not connection.in_atomic_block
        assert _permits.get() == frozenset()
        calls.append((message.to, message.body))
        if len(calls) == 1:
            if outcome == "uncertain":
                raise TimeoutError("Unknown provider acceptance")
            raise Rejected("Explicit retryable provider rejection")
        accepted.append((message.to, message.body))
        return 1
    monkeypatch.setattr(EmailMultiAlternatives, "send", transport)
    settle_offline(world.payment, world.staff)
    world.log = EmailLog.objects.get(makerspace=world.space, event="ticket_claim_invite")
    before = frozen(world)
    def domain_rows():
        return (list(type(world.order).objects.filter(pk=world.order.pk).values()),
                list(world.order.seats.order_by("pk").values()))
    domain = domain_rows()
    def unchanged():
        original_intent(world, before)
        assert domain_rows() == domain
    counter = DailyEmailCounter.objects.get(makerspace=world.space, day=timezone.now().date())
    def usage():
        counter.refresh_from_db()
        return (counter.count, monthly_used(world.space, "email_monthly"),
                platform_used(world.space, "platform_email_monthly"))
    assert (world.log.status, world.log.attempts, world.log.source_metadata["quota_admission"], len(calls)) == (
        "pending", 0, "reserved", 0)
    assert usage() == (1, 1, 1)
    assert drain(monotonic_deadline=time.monotonic() + 25, cursor=world.log.pk - 1, limit=1)["processed"] == 1
    world.log.refresh_from_db()
    assert (world.log.status, world.log.attempts, world.log.email_retryable,
            world.log.source_metadata["quota_admission"], len(calls), accepted) == ("failed", 1, True, "reserved", 1, [])
    assert usage() == (1, 1, 0)
    assert list(CloudEmailReservation.objects.filter(log_id=world.log.pk).values_list("state", flat=True)) == ["released" if outcome == "rejected" else "uncertain"]
    unchanged()
    other = dispatch_email(to_email="other-r28@example.org", subject="Other admitted mail", text_body="Other mail",
                           makerspace=world.space, sync=False)
    assert (other.status, other.provider_source, len(calls)) == ("pending", "platform", 1)
    assert usage() == (2, 2, 1)
    claimed = _claim_log(other.pk)
    assert claimed is not None and claimed.pk == other.pk
    _deliver(claimed)
    other.refresh_from_db()
    assert (other.status, other.attempts, len(calls), len(accepted)) == ("sent", 1, 2, 1)
    assert usage() == (2, 2, 1)
    EmailLog.objects.filter(pk=world.log.pk).update(email_retry_at=timezone.now() - timedelta(seconds=1))
    world.log.refresh_from_db()
    failed = EmailLog.objects.filter(pk=world.log.pk).values().get()
    reservations = list(CloudEmailReservation.objects.order_by("pk").values())
    for _ in range(2):
        with pytest.raises(EmailRetryError) as error:
            retry_email_log(None, world.log)
        assert str(error.value) == "Email quota or source admission refused."
        assert _claim_log(world.log.pk) is None
        deliver_email_task.run(world.log.pk)
        _deliver(world.log)
        assert drain(monotonic_deadline=time.monotonic() + 25, cursor=world.log.pk - 1, limit=1)["processed"] == 0
        assert EmailLog.objects.filter(pk=world.log.pk).values().get() == failed
        assert list(CloudEmailReservation.objects.order_by("pk").values()) == reservations
        assert usage() == (2, 2, 1) and len(calls) == 2 and len(accepted) == 1
        assert AuditLog.objects.filter(makerspace=world.space, action="email.retried", target_id=str(world.log.pk)).count() == 0
        unchanged()
    world.space.resource_limit_overrides["platform_email_monthly"] = 2
    world.space.save(update_fields=["resource_limit_overrides"])
    if outcome == "uncertain":
        with pytest.raises(EmailRetryError) as error:
            retry_email_log(None, world.log)
        assert str(error.value) == "Email quota or source admission refused."
        assert _claim_log(world.log.pk) is None
        _deliver(world.log)
        assert EmailLog.objects.filter(pk=world.log.pk).values().get() == failed
        assert usage() == (2, 2, 1) and len(calls) == 2
        # Explicit provider reconciliation proves nonacceptance before a new attempt.
        receipt = CloudEmailReservation.objects.get(log_id=world.log.pk)
        settle(receipt, "released", log=world.log)
    assert retry_email_log(None, world.log).pk == world.log.pk
    world.log.refresh_from_db()
    assert (world.log.status, world.log.attempts, world.log.source_metadata["quota_admission"],
            world.log.source_metadata["platform_quota_month"]) == (
        "pending", 1, "reserved", timezone.now().date().replace(day=1).isoformat())
    assert usage() == (2, 2, 2) and len(calls) == 2
    assert drain(monotonic_deadline=time.monotonic() + 25, cursor=world.log.pk - 1, limit=1)["processed"] == 1
    world.log.refresh_from_db()
    assert (world.log.status, world.log.error, world.log.attempts) == ("sent", "", 2)
    assert usage() == (2, 2, 2) and len(calls) == 3 and len(accepted) == 2
    messages = [(addresses, body) for addresses, body in accepted if addresses == [world.seat.attendee_email]]
    assert len(messages) == 1
    token = re.search(r"/member/ticket-claims/([A-Za-z0-9_-]+)", messages[0][1]).group(1)
    failed_token = re.search(r"/member/ticket-claims/([A-Za-z0-9_-]+)", calls[0][1]).group(1)
    assert token == failed_token and find_claim(token).pk == world.seat.pk
    assert list(CloudEmailReservation.objects.filter(log_id=world.log.pk).order_by("created_at").values_list(
        "state", flat=True)) == ["released", "accepted"]
    assert AuditLog.objects.filter(makerspace=world.space, action="email.retried", target_id=str(world.log.pk)).count() == 1
    for _ in range(2):
        deliver_email_task.run(world.log.pk)
        _deliver(world.log)
        assert usage() == (2, 2, 2) and len(calls) == 3
        assert CloudEmailReservation.objects.filter(log_id=world.log.pk).count() == 2
        unchanged()
