"""backend-B09-r7 F1 and F3 (PostgreSQL): the ownership rules of a paused schedule."""
import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.notifications.models import Notification
from apps.operations import report_schedule_holders as holders
from apps.operations.models import ReportSchedule
from apps.operations.report_registry import REPORT_DEFINITIONS
from tests.admin_api.test_member_scope_b15 import World
from tests.operations.test_b10_unit_scope_postgres import _open_everything

pytestmark = pytest.mark.django_db(transaction=True)


def test_an_ownerless_schedule_is_announced_and_taken_over_by_a_whole_space_manager():
    world = World("b09r7-take-over")
    _open_everything(world.space)
    definition = next(d for d in REPORT_DEFINITIONS
                      if d.identity_bearing and d.schedulable and d.exportable and not d.platform_only)
    schedule = ReportSchedule.objects.create(
        makerspace=world.space, report_key=definition.key, cadence="daily", next_run_at=timezone.now(),
        created_by=None, recipient_emails=["auditor@example.test", "other@example.test"], is_active=False)
    assert holders.owner_reason(schedule, definition) == holders.LACKS_ACTION
    holders.tell_managers(schedule, holders.LACKS_ACTION)
    holders.tell_managers(schedule, holders.LACKS_ACTION)
    assert Notification.objects.filter(makerspace=world.space, event="reports.schedule_paused").count() == 1
    assert not holders.may_take_over(world.lead, schedule, definition)  # limited to one unit
    assert holders.may_take_over(world.boss, schedule, definition)

    holders.take_over(schedule, world.boss, {"recipient_emails": ["auditor@example.test"]})
    schedule.refresh_from_db()
    assert (schedule.created_by_id, schedule.recipient_emails, schedule.is_active) == (
        world.boss.pk, ["auditor@example.test"], True)
    row = AuditLog.objects.get(action="report_schedule.taken_over", meta__schedule_id=schedule.pk)
    assert row.meta["kept"] == ["email:auditor@example.test"]
    assert row.meta["dropped"] == ["email:other@example.test"]
    holders.tell_managers(schedule, holders.LACKS_ACTION)  # lost again: told again
    assert Notification.objects.filter(makerspace=world.space, event="reports.schedule_paused").count() == 2
