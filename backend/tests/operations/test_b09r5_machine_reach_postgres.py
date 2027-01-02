"""backend-B09-r5 F2 (PostgreSQL): a machine type taken off a role closes the files built with it."""
import pytest
from django.utils import timezone

from apps.accounts import rbac
from apps.machines import role_scope
from apps.operations.models import ReportDelivery, ReportSchedule
from apps.operations.report_registry import REPORT_REGISTRY
from apps.operations.report_schedule_reach import file_reach, reach_matches
from tests.admin_api.test_member_scope_b15 import World
from tests.fixed_roles.helpers import staff_account
from tests.operations.test_b10_unit_scope_postgres import _open_everything

pytestmark = pytest.mark.django_db(transaction=True)


def test_a_removed_machine_type_leaves_no_link(monkeypatch):
    world = World("b09r5-machines")
    _open_everything(world.space)
    definition = REPORT_REGISTRY["printer-service"]
    lead = staff_account(world.space, "b09r5-machines-manager", "machine_manager")  # no space-wide management
    schedule = ReportSchedule.objects.create(makerspace=world.space, report_key=definition.key,
                                             cadence="daily", next_run_at=timezone.now(), created_by=lead)
    monkeypatch.setattr(role_scope, "manage_scope_for", lambda *_: ({1, 2}, set()))
    built = ReportDelivery.objects.create(schedule=schedule, status="sent", object_key="reports/x.csv",
                                          reach=file_reach(lead, world.space.pk, definition))
    assert not rbac.can(lead, rbac.Action.MANAGE_MAKERSPACE, world.space.pk)
    assert reach_matches(lead, built, definition)
    monkeypatch.setattr(role_scope, "manage_scope_for", lambda *_: ({1}, set()))
    assert not reach_matches(lead, built, definition)
