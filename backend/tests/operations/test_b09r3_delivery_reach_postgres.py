"""backend-B09-r4 (PostgreSQL): a delivery is not signed for a reader whose reach changed since it was built."""
import pytest
from django.utils import timezone

from apps.operations.models import ReportDelivery, ReportSchedule
from apps.operations.report_registry import REPORT_REGISTRY
from apps.operations.report_schedule_reach import member_reach, reach_matches
from tests.admin_api.test_member_scope_b15 import World
from tests.operations.test_b10_unit_scope_postgres import _open_everything

pytestmark = pytest.mark.django_db(transaction=True)


def test_only_the_reach_a_file_was_built_with_may_fetch_it():
    world = World("b09r4-delivery")
    _open_everything(world.space)
    schedule = ReportSchedule.objects.create(makerspace=world.space, report_key="revenue-over-time",
                                             cadence="daily", next_run_at=timezone.now(), created_by=world.lead)
    definition = REPORT_REGISTRY[schedule.report_key]
    old = ReportDelivery.objects.create(schedule=schedule, status="sent", object_key="reports/x.csv")
    mine = ReportDelivery.objects.create(
        schedule=schedule, status="sent", object_key="reports/y.csv",
        reach=member_reach(world.lead, world.space.pk, definition.required_action))
    assert reach_matches(world.lead, mine, definition)
    assert not reach_matches(world.lead, old, definition)
    assert reach_matches(world.boss, old, definition)
