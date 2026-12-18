"""Report schedules and area-keyed reports (decision 224(a)) for the area-scoping fixes.

Split out of test_api_area_scoping_0120_fixes.py (300-line ceiling); behaviour and assertions unchanged.
"""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.makerspaces.models import Makerspace
from apps.operations.models_report_schedules import ReportSchedule
from apps.operations.report_registry import REPORT_REGISTRY
from apps.operations.report_schedule_reach import recipient_reaches
from tests.fixed_roles.helpers import staff_account
from tests.machines.certification_helpers import _certification, _machine_type, _space
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db


# Report schedules: a file built with the creator's reach stays with the creator's peers -----

def _reports_space(slug):
    space = make_space(slug)
    Makerspace.objects.filter(pk=space.pk).update(
        enabled_modules=sorted(set(space.enabled_modules or []) | {"reports", "request_workflow"}))
    space.refresh_from_db()
    return space


def test_audit_schedule_is_managed_and_received_only_within_the_creators_reach():
    space = _reports_space("scope0120-sched")
    head = staff_account(space, "scope0120-sched-sm", "space_manager")
    stock = staff_account(space, "scope0120-sched-im", "inventory_manager")
    row = ReportSchedule.objects.create(makerspace=space, created_by=head, report_key="audit-activity",
                                        next_run_at=timezone.now() + timedelta(days=1))
    listed = authenticated_client(stock).get(reverse("report-schedules", args=[space.pk]))
    assert listed.status_code == 200, listed.content
    items = listed.data["results"] if isinstance(listed.data, dict) else listed.data
    assert row.pk not in {item["id"] for item in items}
    assert authenticated_client(stock).post(reverse("report-schedule-run-now", args=[row.pk])).status_code == 404
    assert authenticated_client(stock).patch(reverse("report-schedule-detail", args=[row.pk]),
                                             {"is_active": False}, format="json").status_code == 404
    audit = REPORT_REGISTRY["audit-activity"]
    assert not recipient_reaches(stock, row, audit)
    assert recipient_reaches(head, row, audit)
    # A report that does not narrow by its reader still reaches every holder of its action.
    lending = ReportSchedule.objects.create(makerspace=space, created_by=head, report_key="most-lent",
                                            next_run_at=timezone.now() + timedelta(days=1))
    assert recipient_reaches(stock, lending, REPORT_REGISTRY["most-lent"])
    # The Inventory Manager's own schedule stays theirs, and the Space Manager can manage it.
    # A schedule must name a recipient to be updated through the API (a recipient-less row is refused 400).
    own = ReportSchedule.objects.create(makerspace=space, created_by=stock, report_key="most-lent",
                                        recipient_roles=["inventory_manager"], next_run_at=timezone.now() + timedelta(days=1))
    assert authenticated_client(head).patch(reverse("report-schedule-detail", args=[own.pk]),
                                            {"is_active": False}, format="json").status_code == 200


def test_type_scoped_machine_manager_does_not_receive_a_wider_machine_file():
    space = _space("scope0120-sched-mm", modules=("machines", "reports"))
    laser = _machine_type(space, "Laser")
    head = staff_account(space, "scope0120-sched-mm-sm", "space_manager")
    laser_mgr = staff_account(space, "scope0120-sched-mm-laser", "machine_manager", machine_types=[laser])
    row = ReportSchedule.objects.create(makerspace=space, created_by=head, report_key="machine-usage",
                                        next_run_at=timezone.now() + timedelta(days=1))
    assert not recipient_reaches(laser_mgr, row, REPORT_REGISTRY["machine-usage"])
    own = ReportSchedule.objects.create(makerspace=space, created_by=laser_mgr, report_key="machine-usage",
                                        next_run_at=timezone.now() + timedelta(days=1))
    assert recipient_reaches(head, own, REPORT_REGISTRY["machine-usage"])


# Decision 224(a): reports are keyed to their own area, not to the VIEW_AUDIT default ---------

def _effective(slug):
    from tests.fixed_roles.test_role_screen_scoping import _effective as effective
    return effective(slug)


@pytest.mark.parametrize("key,action", [
    ("fablab-health", "manage_machines"), ("printer-service", "manage_machines"),
    ("certification-coverage", "manage_machines"), ("member-activity", "manage_members"),
    ("membership-growth", "manage_members"), ("member-retention", "manage_members"),
    ("community-engagement", "manage_members"), ("join-funnel", "manage_members"),
])
def test_area_reports_need_their_own_area_action(key, action):
    from apps.operations.report_types import definition_actions
    assert set(definition_actions(REPORT_REGISTRY[key])) == {action}
    assert action in _effective("space_manager")  # the Space Manager sees all
    assert action not in _effective("inventory_manager")


def test_report_catalog_lists_each_role_only_its_own_areas_reports():
    space = _reports_space("scope224-catalog")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"membership", "machines", "printing", "events", "bookings"})
    space.save(update_fields=["enabled_modules"])
    stock = staff_account(space, "scope224-im", "inventory_manager")
    machines = staff_account(space, "scope224-mm", "machine_manager")
    head = staff_account(space, "scope224-sm", "space_manager")

    def listed(user):
        response = authenticated_client(user).get(f"/api/v1/admin/makerspace/{space.pk}/reports/catalog")
        assert response.status_code == 200, response.content
        return {row["key"] for row in response.json()["results"]}

    area_keys = {"member-activity", "membership-growth", "member-retention", "community-engagement", "join-funnel",
                 "fablab-health", "printer-service", "certification-coverage"}
    assert not area_keys & listed(stock)
    assert "fablab-health" in listed(machines)
    # Decision 329(b): certification-coverage is retired history, listed only for a space that has
    # certification records.
    assert "certification-coverage" not in listed(machines)
    _certification(space, _machine_type(space, "Laser"))
    assert "certification-coverage" in listed(machines)
    assert not {"member-activity", "membership-growth", "join-funnel"} & listed(machines)
    assert {"member-activity", "membership-growth", "fablab-health"} <= listed(head)
    # Direct requests are refused with 403 as well as hidden from the list.
    for key in ("fablab-health", "member-activity"):
        assert authenticated_client(stock).get(
            f"/api/v1/admin/makerspace/{space.pk}/analytics/{key}").status_code == 403
        assert authenticated_client(stock).get(
            f"/api/v1/admin/makerspace/{space.pk}/reports/{key}/export").status_code == 403
    # Decision 248 / IN8 supersedes 224(a) for the accountability page: the Inventory Manager reads the
    # overdue and repeat-damage rows read-only, while restrictions and problem reports stay manage_members'.
    stock_view = authenticated_client(stock).get(f"/api/v1/admin/makerspace/{space.pk}/accountability")
    assert stock_view.status_code == 200, stock_view.content
    assert stock_view.json()["restrictions"] == [] and stock_view.json()["problem_reports"] == []
    # Neither manage_members nor view_inventory: staff without the base action get 403 (decisions 593/1069; 404 is
    # only for a role that holds the action but whose area does not reach the object).
    assert authenticated_client(machines).get(f"/api/v1/admin/makerspace/{space.pk}/accountability").status_code == 403
    assert authenticated_client(head).get(f"/api/v1/admin/makerspace/{space.pk}/accountability").status_code == 200


def test_scheduled_fablab_health_reaches_only_holders_of_the_machines_action():
    from apps.operations.report_schedule_rules import recipient_emails
    space = _reports_space("scope224-recipients")
    head = staff_account(space, "scope224-r-sm", "space_manager")
    stock = staff_account(space, "scope224-r-im", "inventory_manager")
    row = ReportSchedule.objects.create(makerspace=space, created_by=head, report_key="fablab-health",
                                        recipient_roles=["inventory_manager", "space_manager"],
                                        next_run_at=timezone.now() + timedelta(days=1))
    emails = recipient_emails(row, REPORT_REGISTRY["fablab-health"])
    assert head.email in emails and stock.email not in emails
