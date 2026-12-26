"""Paused ticket/pass intents cannot bypass any canonical email allowance."""
import re
from datetime import timedelta
from uuid import uuid4

import pytest
from django.core.mail import EmailMultiAlternatives
from django.db import connection
from django.utils import timezone

from apps.events.orders_claims import find_claim
from apps.integrations.models import DailyEmailCounter, EmailLog
from apps.integrations.services import EmailRetryError, retry_email_log
from apps.integrations.tasks import deliver_email_task
from apps.managed_hosting.models import HostingPlan, SpacePlanAssignment, SpaceHostingType
from apps.managed_hosting.platform_limits import platform_used
from apps.space_controls.write_policy import _permits
from tests.events.invitation_recovery_support_r26 import held_invitation, frozen, original_intent

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events,
              pytest.mark.usefixtures("events_rail")]  # the pending order must hold its seat (decision 2144)


@pytest.mark.parametrize("older", [False, True], ids=["this-month", "long-pause"])
@pytest.mark.parametrize("kind", ["tickets", "pass"])
@pytest.mark.parametrize("quota", ["daily", "monthly", "platform"])
@pytest.mark.parametrize("exhausted", [False, True], ids=["zero", "exhausted"])
def test_paused_intent_is_reserved_once_only_after_all_quotas_admit(kind, quota, exhausted, older, settings, monkeypatch):
    monkeypatch.setattr(EmailMultiAlternatives, "send", lambda *a, **k: 1)
    world = held_invitation(kind)
    before = frozen(world)
    if older:
        EmailLog.objects.filter(pk=world.log.pk).update(created_at=timezone.now().replace(day=1) - timedelta(days=1))
    settings.PLATFORM_DOMAIN_SUFFIX = ".space-works.test"
    settings.MANAGED_PLANS_ENABLED = True
    SpaceHostingType.objects.update_or_create(makerspace=world.space, defaults={"hosting_type": "hosted"})
    plan = HostingPlan.objects.create(key="r26-" + uuid4().hex[:12], name="Mail recovery", limits={"email_monthly": 1000})
    SpacePlanAssignment.objects.create(makerspace=world.space, plan=plan)
    counter, _ = DailyEmailCounter.objects.get_or_create(makerspace=world.space, day=timezone.now().date())
    counter.count = 1 if exhausted and quota == "daily" else 0
    counter.save(update_fields=["count"])
    if exhausted and quota in {"monthly", "platform"}:
        EmailLog.objects.create(makerspace=world.space, to_email="already@example.org", subject="Earlier",
                                text_body="Earlier", status="sent", provider_source="platform")
    base_count = counter.count
    if quota == "monthly":
        cap = EmailLog.objects.filter(makerspace=world.space).exclude(status="skipped").exclude(pk=world.log.pk).count() if exhausted else 0
        plan.limits = {"email_monthly": cap}
        plan.save(update_fields=["limits"])
        error = "This space has used the emails this month included in its plan ({cap}).".format(cap=cap)
    elif quota == "platform":
        cap = platform_used(world.space, "platform_email_monthly") if exhausted else 0
        error = "This space has used the emails sent with the platform mail account this month allowed by the platform ({cap}).".format(cap=cap)
    else:
        cap = base_count if exhausted else 0
        error = "Daily email limit reached for this space."
    world.space.resource_limit_overrides = {"email": cap if quota == "daily" else 100,
        "platform_email_monthly": cap if quota == "platform" else 1000}
    world.space.save(update_fields=["resource_limit_overrides"])
    sent = []
    def transport(message, **kwargs):
        assert not connection.in_atomic_block and _permits.get() == frozenset()
        sent.append((message.to, message.body))
        return 1
    monkeypatch.setattr(EmailMultiAlternatives, "send", transport)
    for _ in range(2):
        with pytest.raises(EmailRetryError) as caught:
            retry_email_log(None, world.log)
        assert str(caught.value) == "Email quota or source admission refused."
        deliver_email_task.run(world.log.pk)
        world.log.refresh_from_db()
        counter.refresh_from_db()
        assert (world.log.status, world.log.error, world.log.email_retryable, world.log.email_retry_at,
                world.log.attempts, world.log.provider_source, world.log.source_metadata["quota_admission"]) == (
                    "failed", error, True, None, 0, "", "held")
        assert counter.count == base_count and sent == []
        original_intent(world, before)
    # Restore every allowance, then retry the identical row. Replays neither
    # reserve another daily slot nor call the provider again.
    world.space.resource_limit_overrides = {"email": 100, "platform_email_monthly": 1000}
    world.space.save(update_fields=["resource_limit_overrides"])
    plan.limits = {"email_monthly": 1000}
    plan.save(update_fields=["limits"])
    assert retry_email_log(None, world.log).pk == world.log.pk
    world.log.refresh_from_db()
    counter.refresh_from_db()
    assert (world.log.status, world.log.error, world.log.attempts, world.log.provider_source,
            world.log.source_metadata["quota_admission"], counter.count) == (
                "sent", "", 1, "platform", "reserved", base_count + 1)
    assert world.log.source_metadata["quota_month"] == timezone.now().date().replace(day=1).isoformat()
    assert len(sent) == 1 and sent[0][0] == [world.seat.attendee_email]
    token = re.search(r"/member/ticket-claims/([A-Za-z0-9_-]+)", sent[0][1]).group(1)
    assert find_claim(token).pk == world.seat.pk
    deliver_email_task.run(world.log.pk)
    deliver_email_task.run(world.log.pk)
    counter.refresh_from_db()
    assert counter.count == base_count + 1 and len(sent) == 1
    original_intent(world, before)
