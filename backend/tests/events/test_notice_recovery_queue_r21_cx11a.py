"""Bounded recovery filters owning switches before selecting its oldest page."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events import tasks_contributions
from apps.events.contributions import notifications as contribution
from tests.events.notice_switch_support_r21_cx11a import assert_delivered, envelopes, notice_world, subject
from tests.events.test_notice_inflight_switch_r21_cx11a import switch_off

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


def retained_notice(row):
    return (type(row).objects.filter(pk=row.pk).values().get(),
        list(AuditLog.objects.filter(target_type=row._meta.label_lower, target_id=str(row.pk))
             .order_by("pk").values()), list(envelopes(row).order_by("pk").values()))


def select_only(world, kinds):
    for kind, row in world.rows.items():
        if kind not in kinds:
            row.available_at = timezone.now() + timedelta(days=1)
            row.save(update_fields=["available_at"])


@pytest.mark.parametrize("consumer", ["sweep", "installed_task"])
@pytest.mark.parametrize("enabled_kind", ["signup", "booking"])
def test_small_page_skips_older_disabled_subject_and_restores_original_id(
        settings, monkeypatch, consumer, enabled_kind):
    world = notice_world(settings, monkeypatch)
    select_only(world, {"signup", "booking"})
    disabled_kind = "booking" if enabled_kind == "signup" else "signup"
    disabled, _, feature, _ = subject(world, disabled_kind)
    enabled = world.rows[enabled_kind]
    disabled.available_at = timezone.now() - timedelta(days=1)
    disabled.save(update_fields=["available_at"])
    field, original_features = switch_off(world, feature)
    before = retained_notice(disabled)
    attempts = []
    original_delivery = contribution.deliver_one
    def deliver(notice_id):
        attempts.append(notice_id)
        return original_delivery(notice_id)
    monkeypatch.setattr(contribution, "deliver_one", deliver)
    monkeypatch.setattr(tasks_contributions, "batch", lambda limit: 1)
    def run():
        if consumer == "sweep":
            assert contribution.sweep(limit=1) == 1
        else:
            assert tasks_contributions.sweep_contributor_maintenance_task() == {
                "processed": 1, "failed": 0, "skipped": 0}
    run()
    assert attempts == [enabled.pk]
    assert_delivered(world, enabled_kind, 1)
    # assert_delivered's explicit replay also reaches the wrapped entry point.
    assert attempts == [enabled.pk, enabled.pk]
    assert retained_notice(disabled) == before
    setattr(world.space, field, original_features)
    world.space.save(update_fields=[field])
    attempts.clear()
    run()
    assert attempts == [disabled.pk]
    assert_delivered(world, disabled_kind, 1)
    assert attempts == [disabled.pk, disabled.pk]


@pytest.mark.parametrize("consumer", ["sweep", "installed_task"])
@pytest.mark.parametrize("kind", ["signup", "booking", "help"])
@pytest.mark.parametrize("off", ["capability", "module"])
def test_mixed_tenant_page_skips_disabled_owners_without_consuming_them(
        settings, monkeypatch, consumer, kind, off):
    older = notice_world(settings, monkeypatch)
    newer = notice_world(settings, monkeypatch)
    select_only(older, {kind})
    select_only(newer, {kind})
    disabled, worker, feature, _ = subject(older, kind)
    enabled = newer.rows[kind]
    field, original_features = switch_off(older, feature if off == "capability" else "events")
    before = retained_notice(disabled)
    original_delivery, attempts = worker.deliver_one, []
    arg = "intent_id" if kind == "help" else "notice_id"
    def deliver(*args, **kwargs):
        pk = args[0] if args else kwargs[arg]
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
    run()
    assert attempts == [enabled.pk]
    assert retained_notice(disabled) == before
    assert_delivered(newer, kind, 1)
    setattr(older.space, field, original_features)
    older.space.save(update_fields=[field])
    attempts.clear()
    run()
    assert attempts == [disabled.pk]
    assert_delivered(older, kind, 1)


@pytest.mark.parametrize("kind", ["signup", "help"])
@pytest.mark.parametrize("consumer", ["sweep", "installed_task"])
def test_enabled_notice_failure_is_isolated_per_item(settings, monkeypatch, kind, consumer):
    older = notice_world(settings, monkeypatch)
    newer = notice_world(settings, monkeypatch)
    select_only(older, {kind})
    select_only(newer, {kind})
    failed, worker, _, _ = subject(older, kind)
    delivered = newer.rows[kind]
    before = retained_notice(failed)
    attempts, original_delivery = [], worker.deliver_one
    arg = "intent_id" if kind == "help" else "notice_id"
    def deliver(*args, **kwargs):
        pk = args[0] if args else kwargs[arg]
        attempts.append(pk)
        if pk == failed.pk:
            raise TimeoutError("one unavailable notice")
        return original_delivery(pk)
    monkeypatch.setattr(worker, "deliver_one", deliver)
    if consumer == "sweep":
        assert worker.sweep(limit=2) == 1
    else:
        monkeypatch.setattr(tasks_contributions, "batch", lambda limit: 2)
        assert tasks_contributions.sweep_contributor_maintenance_task() == {
            "processed": 1, "failed": 1, "skipped": 0}
    assert attempts == [failed.pk, delivered.pk]
    assert retained_notice(failed) == before
    assert_delivered(newer, kind, 1)
