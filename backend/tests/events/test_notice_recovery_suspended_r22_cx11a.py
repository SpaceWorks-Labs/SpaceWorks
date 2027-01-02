"""Paused tenants retain notices without occupying active recovery pages."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events import tasks_contributions
from apps.events.contributions.models_notices import EventContributorNotice
from apps.events.mentoring.models_rounds import MentorNotificationIntent
from apps.integrations.models import EmailLog
from apps.integrations.models_contract import NotificationDelivery, NotificationEnvelope
from apps.makerspaces.models import Makerspace
from apps.makerspaces.scheduled_scope import source_configured
from tests.events.notice_switch_support_r21_cx11a import assert_delivered, notice_world, subject
from tests.events.test_notice_recovery_queue_r21_cx11a import retained_notice, select_only

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


def tenant_rows(space):
    """Full notice/lease and messaging/audit rows, including other notice subjects."""
    return {model._meta.label: list(model.objects.filter(makerspace=space).order_by("pk").values())
        for model in (EventContributorNotice, MentorNotificationIntent, AuditLog,
                      NotificationEnvelope, NotificationDelivery, EmailLog)}


@pytest.mark.parametrize("consumer", ["sweep", "installed_task"])
@pytest.mark.parametrize("kind", ["signup", "booking", "help"])
def test_one_item_page_skips_suspended_tenant_and_recovers_original_notice(
        settings, monkeypatch, consumer, kind):
    older = notice_world(settings, monkeypatch)
    newer = notice_world(settings, monkeypatch)
    select_only(older, {kind})
    select_only(newer, {kind})
    suspended, worker, _, _ = subject(older, kind)
    active = newer.rows[kind]
    now = timezone.now()
    suspended.available_at = now - timedelta(days=1)
    suspended.save(update_fields=["available_at"])
    active.available_at = now - timedelta(minutes=1)
    active.save(update_fields=["available_at"])
    assert suspended.available_at < active.available_at
    # Configuration remains fully enabled: only canonical tenant admission differs.
    for world in (older, newer):
        world.space.refresh_from_db()
        assert source_configured(world.space, ("events", "events.volunteering", "events.mentoring")) is True
    assert newer.space.lifecycle_state == Makerspace.LifecycleState.ACTIVE
    older.space.lifecycle_state = Makerspace.LifecycleState.SUSPENDED
    older.space.save(update_fields=["lifecycle_state"])
    before_notice, before_tenant = retained_notice(suspended), tenant_rows(older.space)
    attempts, original_delivery = [], worker.deliver_one
    argument = "intent_id" if kind == "help" else "notice_id"

    def deliver(*args, **kwargs):
        pk = args[0] if args else kwargs[argument]
        attempts.append(pk)
        return original_delivery(pk)

    monkeypatch.setattr(worker, "deliver_one", deliver)
    monkeypatch.setattr(tasks_contributions, "batch", lambda limit: 1)

    def run():
        if consumer == "sweep":
            assert worker.sweep(limit=1) == 1
        else:
            assert tasks_contributions.sweep_contributor_maintenance_task() == {
                "processed": 1, "failed": 0, "skipped": 0}

    # Repeat while suspended to prove it is not attempted on the following page.
    run()
    assert attempts == [active.pk]
    assert_delivered(newer, kind, 1)
    assert attempts == [active.pk, active.pk]  # The helper also proves inert replay.
    attempts.clear()
    if consumer == "sweep":
        assert worker.sweep(limit=1) == 0
    else:
        assert tasks_contributions.sweep_contributor_maintenance_task() == {
            "processed": 0, "failed": 0, "skipped": 0}
    assert attempts == []
    assert retained_notice(suspended) == before_notice
    assert tenant_rows(older.space) == before_tenant
    suspended.refresh_from_db()
    assert (suspended.delivered_at, suspended.claim_uuid, suspended.claim_until, suspended.attempts) == (
        None, None, None, 0)

    older.space.lifecycle_state = Makerspace.LifecycleState.ACTIVE
    older.space.save(update_fields=["lifecycle_state"])
    run()
    assert attempts == [suspended.pk]
    assert_delivered(older, kind, 1)
    assert attempts == [suspended.pk, suspended.pk]
