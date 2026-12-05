"""Active quota refusals retain one unadmitted invitation across every recovery path."""
import re
import time
from uuid import uuid4

import pytest
from django.core.mail import EmailMultiAlternatives
from django.db import connection
from django.utils import timezone

from apps.events.orders_claims import find_claim
from apps.integrations.dispatch_delivery import _deliver
from apps.integrations.mail_providers.outbox import drain
from apps.integrations.models import DailyEmailCounter, EmailLog, PlatformEmailSettings
from apps.integrations.services import EmailRetryError, retry_email_log
from apps.integrations.tasks import _claim_log, deliver_email_task
from apps.managed_hosting.models import HostingPlan, SpacePlanAssignment, SpaceHostingType
from apps.managed_hosting.enforcement import monthly_used, _month_start
from apps.managed_hosting.platform_limits import platform_used
from apps.space_controls.write_policy import _permits
from tests.events.invitation_recovery_support_r26 import frozen, original_intent
from tests.events.orders_helpers import settle_offline
from tests.events.test_settlement_invitation_delivery_r25_cx11a import named_order

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("kind", ["tickets", "pass"])
@pytest.mark.parametrize("quota", ["daily", "monthly", "platform"])
@pytest.mark.parametrize("exhausted", [False, True], ids=["zero", "exhausted"])
def test_active_invitation_requires_one_canonical_reservation_before_retry_claim_drain_or_delivery(
        kind, quota, exhausted, settings, monkeypatch):
    monkeypatch.setattr(EmailMultiAlternatives, "send", lambda *args, **kwargs: 1)
    world = named_order(kind)
    world.seat = world.order.seats.order_by("pk").first()
    world.order.seats.exclude(pk=world.seat.pk).update(attendee_email="")
    world.seat.attendee_email = "active-r27@example.org"
    world.seat.save(update_fields=["attendee_email"])
    settings.MANAGED_PLANS_ENABLED = True
    settings.PLATFORM_DOMAIN_SUFFIX = ".space-works.test"
    SpaceHostingType.objects.update_or_create(makerspace=world.space, defaults={"hosting_type": "hosted"})
    if exhausted and quota in {"monthly", "platform"}:
        EmailLog.objects.create(makerspace=world.space, to_email="prior@example.org", subject="Earlier",
            status="sent", provider_source="platform")
    cap = (EmailLog.objects.filter(makerspace=world.space).exclude(status="skipped").count()
           if exhausted and quota == "monthly" else int(exhausted))
    if quota == "platform":
        cap = platform_used(world.space, "platform_email_monthly") if exhausted else 0
    plan = HostingPlan.objects.create(key="r27-" + uuid4().hex[:12], name="Active quota",
        limits={"email_monthly": cap if quota == "monthly" else 1000})
    SpacePlanAssignment.objects.create(makerspace=world.space, plan=plan)
    counter, _ = DailyEmailCounter.objects.get_or_create(makerspace=world.space, day=timezone.now().date())
    counter.count = int(exhausted) if quota == "daily" else 0
    counter.save(update_fields=["count"])
    base_count = counter.count
    world.space.resource_limit_overrides = {"email": cap if quota == "daily" else 100,
        "platform_email_monthly": cap if quota == "platform" else 1000}
    world.space.save(update_fields=["resource_limit_overrides"])
    sent = []
    def transport(message, **kwargs):
        assert connection.get_autocommit() and not connection.in_atomic_block
        assert _permits.get() == frozenset()
        sent.append((message.to, message.body))
        return 1
    monkeypatch.setattr(EmailMultiAlternatives, "send", transport)
    settle_offline(world.payment, world.staff)
    world.log = EmailLog.objects.get(makerspace=world.space, event="ticket_claim_invite")
    before = frozen(world)
    def usage():
        held = EmailLog.objects.filter(makerspace=world.space, source_kind="events.ticket_claim",
            source_metadata__quota_admission="held", created_at__gte=_month_start()).count()
        return (monthly_used(world.space, "email_monthly") - held,
                platform_used(world.space, "platform_email_monthly"))
    base_usage = usage()
    assert world.space.lifecycle_state == "active"
    error = ("Daily email limit reached for this space." if quota == "daily" else
        "This space has used the emails this month included in its plan ({cap}).".format(cap=cap))
    if quota == "platform":
        error = "This space has used the emails sent with the platform mail account this month allowed by the platform ({cap}).".format(cap=cap)
    cfg = PlatformEmailSettings.load()
    cfg.email_provider, cfg.from_email = "resend", "mail@example.org"
    cfg.set_email_provider_config({"api_key": "r27-provider-key"})
    cfg.save()
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "free"
    settings.FREE_EMAIL_ACCOUNT_KEY = "r27-account"
    settings.FREE_EMAIL_PROVIDER = "resend"
    settings.FREE_EMAIL_ACCOUNTS = {}
    settings.FREE_EMAIL_DAILY_CAP = settings.FREE_EMAIL_MONTHLY_CAP = 1000
    for _ in range(2):
        world.log.refresh_from_db()
        assert (world.log.status, world.log.error, world.log.email_retryable, world.log.email_retry_at,
            world.log.attempts, world.log.source_metadata["quota_admission"]) == ("failed", error, True, None, 0, "held")
        assert "quota_month" not in world.log.source_metadata
        with pytest.raises(EmailRetryError) as caught:
            retry_email_log(None, world.log)
        assert str(caught.value) == "Email quota or source admission refused."
        assert _claim_log(world.log.pk) is None
        deliver_email_task.run(world.log.pk)
        _deliver(world.log)
        assert drain(monotonic_deadline=time.monotonic() + 25, cursor=world.log.pk - 1, limit=1)["processed"] == 0
        world.log.refresh_from_db()
        counter.refresh_from_db()
        assert (world.log.status, world.log.error, world.log.attempts, counter.count, sent) == (
            "failed", error, 0, base_count, [])
        assert usage() == base_usage
        original_intent(world, before)
    world.space.resource_limit_overrides = {"email": 100, "platform_email_monthly": 1000}
    world.space.save(update_fields=["resource_limit_overrides"])
    plan.limits = {"email_monthly": 1000}
    plan.save(update_fields=["limits"])
    assert retry_email_log(None, world.log).pk == world.log.pk
    world.log.refresh_from_db()
    assert (world.log.status, world.log.source_metadata["quota_admission"]) == ("pending", "reserved")
    counter.refresh_from_db()
    assert counter.count == base_count + 1
    assert usage() == (base_usage[0] + 1, base_usage[1] + 1)
    assert drain(monotonic_deadline=time.monotonic() + 25, cursor=world.log.pk - 1, limit=1)["processed"] == 1
    world.log.refresh_from_db()
    assert (world.log.status, world.log.error, world.log.attempts) == ("sent", "", 1)
    counted = DailyEmailCounter.objects.get(pk=counter.pk).count
    messages = [(addresses, body) for addresses, body in sent if addresses == [world.seat.attendee_email]]
    assert len(messages) == 1
    assert world.log.source_metadata["quota_month"] == timezone.now().date().replace(day=1).isoformat()
    token = re.search(r"/member/ticket-claims/([A-Za-z0-9_-]+)", messages[0][1]).group(1)
    assert find_claim(token).pk == world.seat.pk
    assert counted == base_count + 1
    deliver_email_task.run(world.log.pk)
    _deliver(world.log)
    assert DailyEmailCounter.objects.get(pk=counter.pk).count == counted
    assert usage() == (base_usage[0] + 1, base_usage[1] + 1)
    assert len([(addresses, body) for addresses, body in sent if addresses == [world.seat.attendee_email]]) == 1
    original_intent(world, before)
