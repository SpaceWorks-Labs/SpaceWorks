"""R17: invitation recovery reserves the current platform path, including after claim."""
import re
import time
from contextlib import ExitStack
from datetime import timedelta
from uuid import uuid4

import pytest
from django.core.mail import EmailMultiAlternatives
from django.db import connection
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.orders_claims import find_claim
from apps.integrations import email
from apps.integrations.dispatch import dispatch_email
from apps.integrations.dispatch_delivery import _deliver
from apps.integrations.mail_providers.outbox import drain
from apps.integrations.models import DailyEmailCounter, EmailLog, PlatformEmailSettings
from apps.integrations.services import EmailRetryError, retry_email_log
from apps.integrations.tasks import _claim_log, deliver_email_task
from apps.managed_hosting.enforcement import monthly_used
from apps.managed_hosting.models import HostingPlan, SpacePlanAssignment, SpaceHostingType
from apps.managed_hosting.platform_limits import platform_used
from apps.operations.models import CloudEmailReservation
from apps.space_controls.write_policy import _permits
from tests.events.invitation_recovery_support_r26 import confirm_not_accepted, frozen, original_intent
from tests.events.orders_helpers import settle_offline
from tests.events.test_released_invitation_quota_r28_cx11a import Rejected
from tests.events.test_settlement_invitation_delivery_r25_cx11a import named_order
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def invitation(kind, settings, monkeypatch, *, outcome="rejected"):
    monkeypatch.setattr(EmailMultiAlternatives, "send", lambda *args, **kwargs: 1)
    world = named_order(kind)
    world.seat = world.order.seats.order_by("pk").first()
    world.order.seats.exclude(pk=world.seat.pk).update(attendee_email="")
    world.seat.attendee_email = "r30-original@example.org"
    world.seat.save(update_fields=["attendee_email"])
    settings.MANAGED_PLANS_ENABLED = True
    settings.PLATFORM_DOMAIN_SUFFIX = ".space-works.test"
    SpaceHostingType.objects.update_or_create(makerspace=world.space, defaults={"hosting_type": "hosted"})
    plan = HostingPlan.objects.create(key="r30-" + uuid4().hex[:12], name="Recovery", limits={"email_monthly": 1000})
    SpacePlanAssignment.objects.create(makerspace=world.space, plan=plan)
    world.space.resource_limit_overrides = {"email": 100, "platform_email_monthly": 100}
    world.space.email_provider, world.space.smtp_from_email = "resend", "own@example.org"
    world.space.set_email_provider_config({"api_key": "own-r30-key"})
    world.space.save(update_fields=["resource_limit_overrides", "email_provider", "smtp_from_email", "email_provider_config"])
    cfg = PlatformEmailSettings.load()
    cfg.email_provider, cfg.from_email = "resend", "platform@example.org"
    cfg.set_email_provider_config({"api_key": "platform-r30-key"})
    cfg.save()
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "free"
    settings.FREE_EMAIL_ACCOUNT_KEY, settings.FREE_EMAIL_PROVIDER = "r30-account", "resend"
    # A free-profile account only funds credentials it lists (budget_config.account_budget): the tenant's OWN key is
    # listed beside the platform's so the first own-provider attempt is a real send, not a credential-scope refusal.
    from apps.integrations.mail_providers.budget_config import credential_fingerprint
    from apps.integrations.mail_providers.selection import stored_config
    settings.FREE_EMAIL_ACCOUNTS = {"r30-account": {
        "provider": "resend", "daily_cap": 1000, "monthly_cap": 1000,
        "credential_fingerprints": [credential_fingerprint(stored_config(cfg)),
                                    credential_fingerprint(stored_config(world.space, tenant=True))]}}
    settings.FREE_EMAIL_DAILY_CAP = settings.FREE_EMAIL_MONTHLY_CAP = 1000
    world.calls, world.accepted = [], []

    def transport(message, **kwargs):
        assert connection.get_autocommit() and not connection.in_atomic_block
        assert _permits.get() == frozenset()
        world.calls.append((message.to, message.body))
        if len(world.calls) == 1 and outcome != "success":
            if outcome == "uncertain":
                raise TimeoutError("Unknown own-provider acceptance")
            raise Rejected("Definite own-provider rejection")
        world.accepted.append((message.to, message.body))
        return 1

    monkeypatch.setattr(EmailMultiAlternatives, "send", transport)
    settle_offline(world.payment, world.staff)
    world.log = EmailLog.objects.get(makerspace=world.space, event="ticket_claim_invite")
    world.intent = frozen(world)
    assert (world.log.status, world.log.attempts, world.log.source_metadata["quota_admission"]) == ("pending", 0, "reserved")
    return world


def remove_own(world, space=None, *, inherit=False):
    space = world.space if space is None else space
    space.email_provider, space.smtp_host = "inherit" if inherit else "", ""
    space.set_email_provider_config({})
    space.save(update_fields=["email_provider", "smtp_host", "email_provider_config"])


def set_limit(world, limit):
    world.space.resource_limit_overrides["platform_email_monthly"] = limit
    world.space.save(update_fields=["resource_limit_overrides"])


def usage(world):
    return (DailyEmailCounter.objects.get(makerspace=world.space, day=timezone.now().date()).count,
            monthly_used(world.space, "email_monthly"), platform_used(world.space, "platform_email_monthly"))


def snapshot(world):
    return (frozen(world), usage(world), list(world.order.seats.order_by("pk").values()),
            list(type(world.order).objects.filter(pk=world.order.pk).values()),
            list(EmailLog.objects.filter(makerspace=world.space).order_by("pk").values()),
            list(CloudEmailReservation.objects.order_by("pk").values()),
            list(AuditLog.objects.filter(makerspace=world.space).order_by("pk").values()))


def refuse_every_entry(world):
    before = snapshot(world)
    with no_writes():
        with pytest.raises(EmailRetryError) as caught:
            retry_email_log(None, world.log)
        assert str(caught.value) == "Email quota or source admission refused."
        assert _claim_log(world.log.pk) is None
        deliver_email_task.run(world.log.pk)
        _deliver(world.log)
        assert drain(monotonic_deadline=time.monotonic() + 25, cursor=world.log.pk - 1, limit=1)["processed"] == 0
    assert snapshot(world) == before
    original_intent(world, world.intent)


@pytest.mark.parametrize("kind", ["tickets", "pass"])
@pytest.mark.parametrize("limit", [0, 1], ids=["zero", "exhausted"])
@pytest.mark.parametrize("outcome", ["rejected", "uncertain"])
@pytest.mark.parametrize("resume", ["manual", "claim", "task", "direct", "drain"])
def test_own_invitation_failure_cannot_recover_on_platform_without_one_fresh_slot(
        kind, limit, outcome, resume, settings, monkeypatch):
    world = invitation(kind, settings, monkeypatch, outcome=outcome)
    assert drain(monotonic_deadline=time.monotonic() + 25, cursor=world.log.pk - 1, limit=1)["processed"] == 1
    world.log.refresh_from_db()
    assert (world.log.status, world.log.provider_source, world.log.attempts) == ("failed", "own", 1)
    assert len(world.calls) == 1 and world.accepted == [] and usage(world) == (1, 1, 0)
    remove_own(world)
    set_limit(world, limit)
    if limit:
        filler = dispatch_email(to_email="r30-filler@example.org", subject="Reserved slot", text_body="Other mail",
                                makerspace=world.space, sync=False)
        assert (filler.status, filler.provider_source) == ("pending", "platform")
    if resume == "manual":
        remove_own(world, inherit=True)
    EmailLog.objects.filter(pk=world.log.pk).update(email_retry_at=timezone.now() - timedelta(seconds=1))
    world.log.refresh_from_db()
    for _ in range(2):
        refuse_every_entry(world)
        assert usage(world) == (1 + limit, 1 + limit, limit)
        assert len(world.calls) == 1 and world.accepted == []
    set_limit(world, limit + 1)
    if outcome == "uncertain":
        refuse_every_entry(world)
        receipt = CloudEmailReservation.objects.get(log_id=world.log.pk)
        assert receipt.state == "uncertain"
        confirm_not_accepted(receipt, monkeypatch)
    # Neither operator retry nor a worker may bring a future attempt forward.
    # The global drain can advance past a deferred invitation. Defer later fixture
    # mail too, so it stays queued and any filler still consumes its quota slot.
    EmailLog.objects.filter(pk__gte=world.log.pk).update(email_retry_at=timezone.now() + timedelta(hours=1))
    world.log.refresh_from_db()
    refuse_every_entry(world)
    EmailLog.objects.filter(pk=world.log.pk).update(email_retry_at=timezone.now() - timedelta(seconds=1))
    world.log.refresh_from_db()
    if resume == "manual":
        assert retry_email_log(None, world.log).pk == world.log.pk
        world.log.refresh_from_db()
        assert (world.log.status, world.log.provider_source, world.log.attempts) == ("pending", "platform", 1)
        assert usage(world) == (1 + limit, 1 + limit, 1 + limit)
        assert drain(monotonic_deadline=time.monotonic() + 25, cursor=world.log.pk - 1, limit=1)["processed"] == 1
    elif resume == "claim":
        claimed = _claim_log(world.log.pk)
        assert claimed is not None and claimed.pk == world.log.pk and claimed.status == "sending"
        assert usage(world) == (1 + limit, 1 + limit, 1 + limit)
        _deliver(claimed)
    elif resume == "task":
        deliver_email_task.run(world.log.pk)
    elif resume == "direct":
        _deliver(world.log)
    else:
        assert drain(monotonic_deadline=time.monotonic() + 25, cursor=world.log.pk - 1, limit=1)["processed"] == 1
    world.log.refresh_from_db()
    assert (world.log.status, world.log.error, world.log.provider_source, world.log.attempts) == ("sent", "", "platform", 2)
    assert world.log.source_metadata["platform_quota_month"] == timezone.now().date().replace(day=1).isoformat()
    assert usage(world) == (1 + limit, 1 + limit, 1 + limit)
    assert len(world.calls) == 2 and len(world.accepted) == 1
    token = re.search(r"/member/ticket-claims/([A-Za-z0-9_-]+)", world.accepted[0][1]).group(1)
    assert token == re.search(r"/member/ticket-claims/([A-Za-z0-9_-]+)", world.calls[0][1]).group(1)
    assert world.accepted[0][0] == [world.seat.attendee_email] and find_claim(token).pk == world.seat.pk
    assert list(CloudEmailReservation.objects.filter(log_id=world.log.pk).order_by("created_at").values_list(
        "state", flat=True)) == ["released", "accepted"]
    assert AuditLog.objects.filter(makerspace=world.space, action="email.retried",
        target_id=str(world.log.pk)).count() == int(resume == "manual")
    before = snapshot(world)
    for _ in range(2):
        deliver_email_task.run(world.log.pk)
        _deliver(world.log)
        assert snapshot(world) == before and len(world.calls) == 2
        original_intent(world, world.intent)


@pytest.mark.parametrize("kind", ["tickets", "pass"])
@pytest.mark.parametrize("limit", [0, 1], ids=["zero", "exhausted"])
@pytest.mark.parametrize("when", ["after_claim", "connection_selection"])
def test_queued_invitation_rechecks_platform_reservation_after_claim_before_transport(
        kind, limit, when, settings, monkeypatch):
    world = invitation(kind, settings, monkeypatch, outcome="success")
    claimed = _claim_log(world.log.pk)
    assert claimed is not None and claimed.status == "sending"
    set_limit(world, limit)
    if limit:
        # Reserve another log with the platform without changing this queued path.
        own_provider = world.space.email_provider_config
        remove_own(world)
        filler = dispatch_email(to_email="r30-filler@example.org", subject="Other slot", text_body="Other mail",
                                makerspace=world.space, sync=False)
        assert (filler.status, filler.provider_source) == ("pending", "platform")
        world.space.email_provider, world.space.email_provider_config = "resend", own_provider
        world.space.save(update_fields=["email_provider", "email_provider_config"])
    snapshots = []
    with ExitStack() as guards, monkeypatch.context() as timing:
        if when == "after_claim":
            remove_own(world)
            snapshots.append(snapshot(world))
            guards.enter_context(no_writes())
        else:
            original = email.makerspace_mail_connection
            def changed(space):
                remove_own(world, space, inherit=True)
                snapshots.append(snapshot(world))
                guards.enter_context(no_writes())
                return original(space)
            timing.setattr(email, "makerspace_mail_connection", changed)
        _deliver(claimed)
    assert len(snapshots) == 1 and snapshot(world) == snapshots[0]
    assert world.calls == [] and world.accepted == []
    assert usage(world) == (1 + limit, 1 + limit, limit)
    set_limit(world, limit + 1)
    _deliver(claimed)
    world.log.refresh_from_db()
    assert (world.log.status, world.log.error, world.log.provider_source, world.log.attempts) == ("sent", "", "platform", 1)
    assert usage(world) == (1 + limit, 1 + limit, 1 + limit)
    assert len(world.calls) == len(world.accepted) == 1
    token = re.search(r"/member/ticket-claims/([A-Za-z0-9_-]+)", world.accepted[0][1]).group(1)
    assert find_claim(token).pk == world.seat.pk
    assert list(CloudEmailReservation.objects.filter(log_id=world.log.pk).values_list("state", flat=True)) == ["accepted"]
    before = snapshot(world)
    deliver_email_task.run(world.log.pk)
    _deliver(world.log)
    assert snapshot(world) == before and len(world.calls) == 1
    original_intent(world, world.intent)
