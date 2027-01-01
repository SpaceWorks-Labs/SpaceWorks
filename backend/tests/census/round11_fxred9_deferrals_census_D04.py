"""Persisted retry timing for scheduled writes and outbox delivery."""
from datetime import timedelta
from unittest.mock import Mock
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_mk_world_census_D04 import fill, freeze_module, mk_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def asset_deferral(invoke, case, patch):
    from apps.makerspaces.public_page_asset_cleanup import Cleanup

    world, end = seed_world(case.now), case.bounds[1]
    row = fill(Cleanup, {}, owner_kind="makerspace", owner_id=world.space.pk, object_key=f"proof/{uuid4().hex}",
               attempts=2, due_at=end)
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        assert invoke(row) is False
        row.refresh_from_db()
        assert (row.due_at, row.attempts) == (at + timedelta(hours=6), 2)


def state_for(case):
    from apps.space_controls.models import SpaceControlState

    world, end = seed_world(case.now), case.bounds[1]
    return SpaceControlState.objects.create(makerspace=world.space, archive_on=end, scheduled_at=end - timedelta(days=1))


def schedule_runner(invoke, case, patch):
    from apps.audit.models import AuditLog

    row, end = state_for(case), case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        assert invoke(row, at) is None
        row.refresh_from_db()
        assert (row.last_schedule_error_at, row.schedule_retry_at) == (at, at + timedelta(hours=1))
        assert row.reminders_sent == ["blocked"]
    entry = AuditLog.objects.get(makerspace=row.makerspace, action="space_control.schedule_blocked")
    assert entry.meta == {"reason_code": "scheduler_not_active_superadmin"}


def schedule_purge(invoke, case, patch):
    from apps.audit.models import AuditLog
    from tests.hosting_requests.helpers import superadmin

    end = case.bounds[1]
    actor = superadmin()
    for at in (end - EDGE, end, end + EDGE):
        row = state_for(case)
        initial = row.archive_on
        row.purge_grace_days = 7
        assert invoke(row, actor, now=at) is None
        row.refresh_from_db()
        assert (row.archive_on, row.purge_due_at) == (None, at + timedelta(days=7))
        entry = AuditLog.objects.get(makerspace=row.makerspace, action="space_control.archive_schedule_converted")
        assert entry.meta == {"archive_on": initial.isoformat(), "purge_due_at": row.purge_due_at.isoformat()}


def schedule_failure(invoke, case, patch):
    from apps.audit.models import AuditLog

    row, end = state_for(case), case.bounds[1]
    row.schedule_retry_at = end
    row.save(update_fields=["schedule_retry_at"])
    invoke(row, end - EDGE, "archive")
    row.refresh_from_db()
    assert (row.schedule_failures, row.schedule_retry_at) == (0, end)
    for at in (end, end + EDGE):
        invoke(row, at, "archive")
        row.refresh_from_db()
        assert (row.schedule_failures, row.last_schedule_error_at, row.schedule_retry_at) == (
            1, end, end + timedelta(minutes=2))
    entry = AuditLog.objects.get(makerspace=row.makerspace, action="space_control.schedule_failed")
    assert entry.meta == {"step": "archive", "retry_at": row.schedule_retry_at.isoformat()}


def envelope(case):
    from apps.integrations.models_contract import NotificationEnvelope

    world, end = seed_world(case.now), case.bounds[1]
    return fill(NotificationEnvelope, {}, makerspace=world.space, recipient=world.actor,
                feature="census", event="census", audience="staff", source_kind="census",
                dedup_key=f"d04:{uuid4().hex}", available_at=end, processed_at=None)


def defer_envelope(invoke, case, patch):
    row, end = envelope(case), case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        invoke(row, RuntimeError("temporary"))
        row.refresh_from_db()
        assert (row.available_at, row.processed_at) == (at + timedelta(minutes=5), None)
    stale = type(row).objects.get(pk=row.pk)
    type(row).objects.filter(pk=row.pk).update(available_at=end + timedelta(days=1))
    invoke(stale, RuntimeError("another worker committed"))
    row.refresh_from_db()
    assert row.available_at == end + timedelta(days=1)


def deliver_envelope(invoke, case, patch):
    from apps.integrations import notification_cutover, notification_tasks

    row, end = envelope(case), case.bounds[1]
    patch.setattr(notification_cutover, "sending_allowed", lambda: True)
    called = Mock(return_value=None)
    patch.setattr(notification_tasks, "_deliver_ready_envelope", called)
    # A swallowed failure would postpone the row and read as "not due"; let it be seen.
    patch.setattr(notification_tasks, "_defer_failed_envelope", Mock(side_effect=lambda row, exc: (_ for _ in ()).throw(exc)))
    for at, due in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        called.reset_mock()
        freeze(patch, at)
        assert invoke(row.pk) is None
        if due:
            called.assert_called_once()
            assert called.call_args.args[0].pk == row.pk
        else:
            called.assert_not_called()


def renewal_backoff(invoke, case, patch):
    from apps.audit.models import AuditLog

    world, end = mk_world(case), case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        invoke(world.term.pk, at)
        last = AuditLog.objects.filter(makerspace=world.space, action="membership.renewal_processing_deferred",
                                       target_id=str(world.term.pk)).latest("pk")
        assert last.meta == {"attempted_at": at.isoformat(), "retry_at": (at + timedelta(hours=6)).isoformat()}


def procurement_retry(invoke, case, patch):
    from apps.audit import services as audit
    from apps.inventory.models import InventoryProduct
    from apps.procurement import auto_drafts

    world, end = seed_world(case.now), case.bounds[1]
    item = world.objects["product"]
    InventoryProduct.objects.filter(pk=item.pk).update(is_consumable=True, reorder_point=3)
    freeze_module(patch, audit, end - timedelta(minutes=15))
    audit.record(None, "procurement.auto_tobuy_failed", makerspace=world.space, target=item)
    draft = Mock()
    patch.setattr(auto_drafts, "draft_for_product", draft)
    for at, due in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        draft.reset_mock()
        freeze(patch, at)
        invoke(world.space, limit=10)
        if due:
            draft.assert_called_once_with(item.pk)
        else:
            draft.assert_not_called()


CASES = {
    key(module, operation): callable_case(key(module, operation), exercise)
    for module, operation, exercise in (
        ("makerspaces.public_page_asset_cleanup", "_defer_cleanup", asset_deferral),
        ("space_controls.services_schedule", "_runner", schedule_runner),
        ("space_controls.services_schedule", "schedule_purge_after_archive", schedule_purge),
        ("space_controls.tasks", "_record_schedule_failure", schedule_failure),
        ("integrations.notification_tasks", "_defer_failed_envelope", defer_envelope),
        ("integrations.notification_tasks", "deliver_envelope", deliver_envelope),
        ("makerspaces.membership_renewals", "_record_renewal_backoff", renewal_backoff),
        ("procurement.auto_drafts", "sweep_auto_drafts", procurement_retry),
    )
}
DATABASE_CASES = set(CASES)
