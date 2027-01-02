from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.bookings.models import BookableSpace, Booking
from apps.inventory.models import InventoryAsset
from apps.machines.models import MachineOperator
from apps.machines.models_membership_scope import MembershipMachineScope
from apps.maintenance.models import (
    IssueAssignment, IssueReport, MaintenanceSchedule, RoomOutage, SubjectMaintenanceSchedule, WorkOrder,
)
from apps.maintenance import asset_moves, work_orders
from apps.maintenance.repairs import optin, photos, service_state, services_issues, views_outage_impact
from apps.makerspaces.models import MakerspaceMembership
from apps.payments.models_ledger_entries import LedgerEntry
from tests.accounts.account_factories import make_membership
from tests.maintenance.l16_helpers import external, in_house, loan, switch, world
from tests.maintenance.test_public_reporting_routes_cx11b_g3 import contact_world
from tests.refusal_helpers_mod2b import field_error, refused
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def test_room_outages_are_coverage_scoped_and_open_first():
    w = world("audit-room-scope")
    other = BookableSpace.objects.create(makerspace=w.space, name="Uncovered room")
    closed = RoomOutage.objects.create(makerspace=w.space, room=w.room, ended_at=timezone.now())
    current = RoomOutage.objects.create(makerspace=w.space, room=w.room)
    secret = RoomOutage.objects.create(makerspace=w.space, room=other, reason="Uncovered maintenance")
    url = reverse("admin-room-outages", args=[w.space.pk])
    tech = authenticated_client(w.tech)
    uncovered = tech.get(url)
    assert (uncovered.status_code, uncovered.json()) == (200, [])

    in_house(w, coverage=({"kind": "room", "room": w.room},))
    covered = tech.get(url)
    assert covered.status_code == 200
    assert [row["id"] for row in covered.json()] == [current.pk, closed.pk]
    managed = authenticated_client(w.manager).get(url)
    assert managed.status_code == 200
    assert {row["id"] for row in managed.json()} == {closed.pk, current.pk, secret.pk}
    assert managed.json()[-1]["id"] == closed.pk


def test_linked_machine_is_listed_and_earlier_out_of_scope_schedules_do_not_hide_it():
    w = world("audit-linked-machine")
    staff = MakerspaceMembership.staff_tracks.get(makerspace=w.space, user=w.tech)
    MembershipMachineScope.objects.create(membership=staff, machine=w.machine)
    today = timezone.localdate()
    MaintenanceSchedule.objects.bulk_create([
        MaintenanceSchedule(machine=w.other, description="Outside scope", interval_days=7, next_due=today)
        for _ in range(500)
    ])
    schedule = MaintenanceSchedule.objects.create(
        machine=w.machine, description="In scope", interval_days=7, next_due=today + timedelta(days=1),
    )
    order = WorkOrder.objects.create(
        makerspace=w.space, subject_type="machine", machine=w.machine, schedule=schedule, title="Linked machine",
    )
    client = authenticated_client(w.tech)
    due = client.get(reverse("admin-my-maintenance", args=[w.space.pk]))
    assert due.status_code == 200
    assert [row["id"] for row in due.json()["machine_schedules"]] == [schedule.pk]
    machines = client.get(reverse("admin-service-state", args=[w.space.pk]))
    assert machines.status_code == 200
    assert [row["subject_id"] for row in machines.json()] == [w.machine.pk]
    orders = client.get(reverse("admin-work-orders", args=[w.space.pk]))
    assert orders.status_code == 200
    assert [row["id"] for row in orders.json()["results"]] == [order.pk]


def test_work_order_counts_deduplicate_assignees_and_list_only_live_domains():
    w = world("audit-order-counts")
    order = WorkOrder.objects.create(
        pk=2_147_483_648, makerspace=w.space, subject_type="machine", machine=w.machine,
        title="Inspect motor", assignee=w.tech,
    )
    issue = IssueReport.objects.create(
        makerspace=w.space, area="machines", subject_type="machine", machine=w.machine,
        source="staff", state="assigned", title=order.title, work_order=order,
    )
    IssueAssignment.objects.create(issue=issue, person=w.tech)
    IssueAssignment.objects.create(issue=issue, contact=in_house(w))
    standalone = WorkOrder.objects.create(
        makerspace=w.space, subject_type="machine", machine=w.machine, title="Extra inspection", assignee=w.tech,
    )
    client = authenticated_client(w.tech)
    url = reverse("admin-work-orders", args=[w.space.pk])
    for query in ({"id": order.pk}, {"q": f"#{order.pk}"}):
        listed = client.get(url, query)
        assert listed.status_code == 200
        assert listed.json()["status_counts"]["open"] == 1
        assert [row["id"] for row in listed.json()["results"]] == [order.pk]
    for invalid_id in ("0", "9" * 5000):
        field_error(client.get(url, {"id": invalid_id}), "id", "invalid")
    switch(w.space, off=("machines.maintenance", "machines.repairs"))
    hidden = client.get(url)
    assert hidden.status_code == 200
    assert hidden.json()["results"] == []
    assert hidden.json()["status_counts"]["open"] == 0
    assert WorkOrder.objects.filter(pk=standalone.pk).exists()


def test_optional_and_required_query_ids_handle_invalid_digits():
    w = world("audit-query-ids")
    client = authenticated_client(w.manager)
    issue = services_issues.open_issue(w.manager, w.space, subject_type="machine", subject=w.machine, title="Worn")
    queue = client.get(reverse("admin-issues", args=[w.space.pk]), {"machine": "\u00b2"})
    assert queue.status_code == 200
    assert [row["id"] for row in queue.json()["results"]] == [issue.pk]
    history = client.get(reverse("member-issues"), {"makerspace": "\u00b2"})
    assert (history.status_code, history.json()) == (200, [])
    field_error(client.get(reverse("member-issue-loan-items"), {"makerspace": w.space.pk, "loan": "\u00b2"}),
                "loan", "invalid")


def test_machine_repeat_uses_status_locked_in_database(monkeypatch):
    w = world("audit-state-repeat")
    affected = Mock(return_value=[])
    # persona-fx-machines F1: the shared out-of-service hook replaced the page's own copy.
    from apps.machines import out_of_service
    monkeypatch.setattr(out_of_service, "on_status_change", affected)
    for _ in range(2):
        result = service_state.set_state(w.manager, w.space, subject_type="machine", subject=w.machine, in_service=False)
        assert result == {"state": "maintenance", "outage": None, "bookings": []}
    assert affected.call_count == 1


def test_product_service_state_cannot_write_a_unit_issues_history():
    w = world("audit-unit-issue")
    asset = InventoryAsset.objects.create(makerspace=w.space, product=w.product, asset_tag="AUDIT-UNIT")
    issue = services_issues.open_issue(w.manager, w.space, subject_type="inventory_asset", subject=asset, title="Unit")
    response = authenticated_client(w.manager).post(
        reverse("admin-service-state", args=[w.space.pk]),
        {"subject_type": "inventory_product", "subject_id": w.product.pk, "issue_id": issue.pk,
         "in_service": False, "quantity": 1},
        format="json",
    )
    refused(response, 404, "not_found")
    assert list(issue.events.values_list("kind", flat=True)) == ["triaged"]


def test_service_state_refuses_a_unit_missing_from_the_locked_tenant(monkeypatch):
    w = world("audit-moved-unit")
    asset = InventoryAsset.objects.create(makerspace=w.space, product=w.product, asset_tag="AUDIT-MOVED")
    lock = Mock(return_value=None)
    monkeypatch.setattr(asset_moves, "locked_asset_subject", lock)
    response = authenticated_client(w.manager).post(
        reverse("admin-service-state", args=[w.space.pk]),
        {"subject_type": "inventory_asset", "subject_id": asset.pk, "in_service": False},
        format="json",
    )
    refused(response, 403, "out_of_scope")
    lock.assert_called_once_with(w.space.pk, asset.pk)
    asset.refresh_from_db()
    assert asset.status == InventoryAsset.Status.AVAILABLE


@pytest.mark.parametrize(("field", "value"), [("email", "new@example.test"), ("phone", "+919800000099")])
def test_contact_destination_changes_invalidate_previous_opt_in_link(monkeypatch, field, value):
    w = world("audit-contact-proof")
    contact = external(w)
    monkeypatch.setattr(optin, "_email_link", lambda *args: True)
    token = optin.create_link(w.manager, contact)["telegram_start"].split()[-1]
    token_url = reverse("public-technician-opt-in", args=[token])
    assert APIClient().get(token_url).status_code == 200
    changed = authenticated_client(w.manager).patch(
        reverse("admin-technician-detail", args=[contact.pk]), {field: value}, format="json",
    )
    assert changed.status_code == 200
    refused(APIClient().get(token_url), 404, "opt_in_invalid")


def test_quote_persists_all_three_decimal_places():
    w = world("audit-quote-amount")
    issue = services_issues.open_issue(w.manager, w.space, subject_type="machine", subject=w.machine, title="Motor")
    response = authenticated_client(w.manager).post(
        reverse("admin-issue-quote", args=[issue.pk]), {"amount": "1.255", "currency": "kwd"}, format="json",
    )
    assert response.status_code == 200
    issue.refresh_from_db()
    assert (issue.quote_amount, issue.quote_currency) == (Decimal("1.255"), "kwd")
    assert issue.events.get(kind="quote").amount == Decimal("1.255")


def test_outage_preview_uses_the_same_expected_back_validation_as_write():
    w = world("audit-outage-window")
    response = authenticated_client(w.manager).get(
        reverse("admin-room-outage-impact", args=[w.space.pk]),
        {"room_id": w.room.pk, "expected_back_at": (timezone.now() - timedelta(days=1)).isoformat()},
    )
    # The same body as the write's refusal (tests/machines/test_fp_e_expected_back.py).
    assert response.status_code == 400 and response.data["code"] == ["expected_back_not_future"], response.data


def test_outage_impact_count_includes_bookings_beyond_preview_cap(monkeypatch):
    w = world("audit-outage-count")
    monkeypatch.setattr(views_outage_impact, "MAX_ROWS", 1)
    starts_at = timezone.now() + timedelta(days=1)
    first = Booking.objects.create(
        space=w.room, member=w.manager, starts_at=starts_at, ends_at=starts_at + timedelta(hours=1),
        status="confirmed", name="First booker", email=w.manager.email,
    )
    Booking.objects.create(
        space=w.room, member=w.manager, starts_at=starts_at + timedelta(hours=1),
        ends_at=starts_at + timedelta(hours=2), status="confirmed", name="Second booker", email=w.manager.email,
    )
    response = authenticated_client(w.manager).get(
        reverse("admin-room-outage-impact", args=[w.space.pk]), {"room_id": w.room.pk},
    )
    assert response.status_code == 200
    assert response.json()["booking_count"] == 2
    assert [row["id"] for row in response.json()["bookings"]] == [first.pk]


def test_subject_schedule_patch_checks_authority_before_validating():
    w = world("audit-subject-patch")
    schedule = SubjectMaintenanceSchedule.objects.create(
        makerspace=w.space, subject_type="inventory_product", product=w.product,
        description="Review tips", interval_days=7, next_due=timezone.localdate(),
    )
    response = authenticated_client(w.tech).patch(
        reverse("admin-subject-maintenance-detail", args=[schedule.pk]), {"interval_days": 0}, format="json",
    )
    refused(response, 403, "permission_denied")
    schedule.refresh_from_db()
    assert schedule.interval_days == 7


def test_operate_only_machine_access_is_refused_before_schedule_run_validation():
    w = world("audit-schedule-operate")
    make_membership(w.tech, w.space)
    MachineOperator.objects.create(machine=w.machine, user=w.tech, access_level=MachineOperator.AccessLevel.OPERATE)
    schedule = MaintenanceSchedule.objects.create(
        machine=w.machine, description="Clean filter", interval_days=7, next_due=timezone.localdate(),
    )
    response = authenticated_client(w.tech).post(
        reverse("admin-machine-maintenance-run", args=[schedule.pk]), {"summary": ""}, format="json",
    )
    refused(response, 403, "permission_denied")
    assert not w.machine.maintenance_logs.exists()


def test_public_report_checks_its_area_switch_before_touching_storage(monkeypatch):
    w = contact_world("loan", False)
    switch(w.space, off=("inventory.issue_reporting",))
    validate = Mock(side_effect=AssertionError("Disabled report touched object storage"))
    monkeypatch.setattr(photos, "validate", validate)
    response = w.client.post(
        reverse("public-issue-report", args=[w.space.slug]), {**w.body, "photos": ["unused"]}, format="json",
    )
    refused(response, 404, "capability_disabled")
    validate.assert_not_called()


@pytest.mark.parametrize("photo_already_attached", [False, True])
def test_report_replay_after_initial_probe_returns_existing_report(monkeypatch, photo_already_attached):
    w = world("audit-report-replay")
    request, borrower = loan(w)
    client = authenticated_client(borrower)
    url = reverse("member-issues")
    body = {"makerspace_id": w.space.pk, "loan_id": request.pk, "title": "Loose handle",
            "description": "Handle wobbles"}
    first = client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY="audit")
    assert first.status_code == 201
    real_lookup = services_issues.replayed_report
    missed_initial_lookup = False

    # The first read can miss just before another request commits the report.
    def lookup_once_then_read(*args):
        nonlocal missed_initial_lookup
        if not missed_initial_lookup:
            missed_initial_lookup = True
            return None
        return real_lookup(*args)

    monkeypatch.setattr(services_issues, "replayed_report", lookup_once_then_read)
    if photo_already_attached:
        validate = Mock(side_effect=ValidationError({"photos": "Already attached"}))
        monkeypatch.setattr(photos, "validate", validate)
    replay = client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY="audit")
    assert (replay.status_code, replay.json()) == (200, first.json())
    assert IssueReport.objects.filter(makerspace=w.space, reporter=borrower).count() == 1


def test_notify_only_issue_cannot_start_or_record_money_while_repairs_are_disabled():
    w = world("audit-repair-switch")
    request, borrower = loan(w)
    switch(w.space, off=("inventory.repairs",))
    issue = services_issues.file_report(
        w.space, reporter=borrower, source="loan", origin=request, subject_type="inventory_product",
        subject=w.product, title="Loose handle", description="Handle wobbles", validated=[],
    )
    issue = services_issues.triage(w.manager, issue)
    assert issue.work_order_id is None
    client = authenticated_client(w.manager)
    refused(client.post(reverse("admin-issue-start", args=[issue.pk]), {}, format="json"), 404, "capability_disabled")
    refused(client.post(reverse("admin-issue-unassign", args=[issue.pk]), {"assignment_id": 1}, format="json"),
            404, "capability_disabled")
    switch(w.space, on=("inventory.repairs",))
    assert client.post(reverse("admin-issue-quote", args=[issue.pk]), {"amount": "12.00", "currency": "usd"},
                       format="json").status_code == 200
    approve_url = reverse("admin-issue-approve", args=[issue.pk])
    switch(w.space, off=("inventory.repairs",))
    refused(client.post(approve_url, {"approve": True}, format="json"), 404, "capability_disabled")
    switch(w.space, on=("inventory.repairs",))
    assert client.post(approve_url, {"approve": True}, format="json").status_code == 200
    switch(w.space, off=("inventory.repairs",))
    refused(client.post(reverse("admin-issue-payout", args=[issue.pk]), {"amount": "12.00", "method": "cash"},
                        format="json"), 404, "capability_disabled")
    assert not LedgerEntry.objects.filter(makerspace=w.space, source_kind="repairs.payout").exists()


def test_work_order_service_reports_model_validation_as_a_field_error():
    w = world("audit-order-validation")
    with pytest.raises(ValidationError) as caught:
        work_orders.create_work_order(
            w.manager, w.space, subject_type="machine", subject=w.machine, title="Inspect",
            priority="unconfigured",
        )
    assert caught.value.status_code == 400
    assert caught.value.get_codes() == {"priority": ["invalid"]}


def test_assigned_technician_can_finish_work_order_without_general_machine_access():
    w = world("audit-assigned-log")
    order = work_orders.create_work_order(
        w.manager, w.space, subject_type="machine", subject=w.machine, title="Inspect belt",
    )
    order = work_orders.assign(w.manager, order, w.tech)
    client = authenticated_client(w.tech)
    generic_log_url = reverse("admin-maintenance-log-list-create", args=[w.space.pk, w.machine.pk])
    refused(client.post(generic_log_url, {"summary": "Unassigned work"}, format="json"), 403, "permission_denied")

    move_url = reverse("admin-work-order-status", args=[order.pk])
    assert client.post(move_url, {"status": "in_progress"}, format="json").status_code == 200
    done = client.post(
        move_url, {"status": "done", "resolution": "Belt inspected", "cost": "3.50"}, format="json",
    )
    assert done.status_code == 200, done.content
    order.refresh_from_db()
    assert (order.status, order.log.machine_id, order.log.performed_by_id) == ("done", w.machine.pk, w.tech.pk)
    assert LedgerEntry.objects.get(
        makerspace=w.space, source_kind="maintenance.log", source_id=str(order.log_id),
    ).amount == Decimal("3.50")
