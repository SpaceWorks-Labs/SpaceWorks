"""backend-B09-r3 F7 (PostgreSQL): a delivery built before the reader's unit limit is not signed for them."""
import pytest
from django.utils import timezone

from apps.makerspaces.models_member_units import StaffUnitScope
from apps.operations.models import ReportDelivery, ReportSchedule
from apps.operations.report_registry import REPORT_REGISTRY
from apps.operations.report_schedule_reach import built_before_limit
from tests.admin_api.test_member_scope_b15 import World
from tests.operations.test_b10_unit_scope_postgres import _open_everything

pytestmark = pytest.mark.django_db(transaction=True)


def test_a_limit_set_after_the_build_withholds_the_file_from_the_creator():
    world = World("b09r3-delivery")
    _open_everything(world.space)
    schedule = ReportSchedule.objects.create(makerspace=world.space, report_key="revenue-over-time",
                                             cadence="daily", next_run_at=timezone.now(), created_by=world.lead)
    delivery = ReportDelivery.objects.create(schedule=schedule, status="sent", object_key="reports/x.csv")
    definition = REPORT_REGISTRY[schedule.report_key]
    assert built_before_limit(world.lead, schedule, definition, delivery.created_at) is False
    StaffUnitScope.objects.get(makerspace=world.space, membership__user=world.lead).save()
    assert built_before_limit(world.lead, schedule, definition, delivery.created_at) is True
    assert built_before_limit(world.boss, schedule, definition, delivery.created_at) is False
