"""Parent-owned repair work orders: every subject x incoming state x requested state."""
from itertools import product

import pytest
from django.core.cache import cache
from rest_framework.exceptions import NotFound, ValidationError

from apps.audit.models import AuditLog
from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.inventory.models import InventoryAsset
from apps.maintenance import work_orders as service
from apps.maintenance.models import MaintenanceLog, WorkOrder
from tests.census.adapters.d10_completion_routes import concrete_path, family_routes
from tests.census.adapters.d10_factory import seeded_world
from tests.census.adapters.d10_factory import prepare
from tests.census.discovery_census_D10 import choices
from tests.census.support_census_D10 import snapshot
from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back

pytestmark = [pytest.mark.django_db, pytest.mark.area_machines, pytest.mark.area_inventory,
              pytest.mark.area_bookings]
OWNER = "apps.maintenance.views_work_orders"
ROUTES = family_routes(OWNER)
EDGES = {"open": {"in_progress", "on_hold", "cancelled"},
         "in_progress": {"on_hold", "done", "cancelled"}, "on_hold": {"in_progress", "cancelled"}}
SUBJECTS = {"machine": "machine", "inventory_product": "product", "inventory_asset": "asset", "bookable_space": "room"}
ACTIONS = {"in_progress": "work_order.started", "on_hold": "work_order.held",
           "done": "work_order.closed", "cancelled": "work_order.cancelled"}


def test_work_order_registries_and_mounts_cannot_gain_unreviewed_states_or_commands():
    assert {str(key): set(map(str, values)) for key, values in service.EDGES.items()} == EDGES
    assert set(choices(WorkOrder)) == {"open", "in_progress", "on_hold", "done", "cancelled"}
    assert set(choices(WorkOrder, "subject_type")) == set(SUBJECTS)
    assert {(r.view_cls.__name__, r.method) for r in ROUTES} == {
        ("WorkOrderListView", "GET"), ("WorkOrderListView", "POST"),
        ("WorkOrderMoveView", "POST"), ("WorkOrderAssignView", "POST")}


def seed(w, subject):
    if "asset" not in w.objects:
        w.objects["asset"] = InventoryAsset.objects.create(makerspace=w.space, product=w.objects["product"], asset_tag="D10 WO")
    return service.create_work_order(w.actor, w.space, subject_type=subject, subject=w.objects[SUBJECTS[subject]],
                                     title="D10 work order")


def incoming(w, row, status):
    """Build terminal provenance and machine logs through the real workflow."""
    row.refresh_from_db()
    assert row.status == "open"
    if status == "done":
        row = service.move(w.actor, row, "in_progress")
    if status != "open":
        row = service.move(w.actor, row, status)
    assert row.status == status
    return row


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("subject", choices(WorkOrder, "subject_type"))
@pytest.mark.parametrize("route", [r for r in ROUTES if r.view_cls.__name__ == "WorkOrderMoveView"], ids=lambda r: r.key)
def test_work_order_move_from_every_live_pair(native, subject, route):
    w = seeded_world(native)
    audits = AuditLog.objects.count()
    row = seed(w, subject)
    assert (row.status, row.subject_type, row.created_by_id) == ("open", subject, w.actor.pk)
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == ["work_order.created"]
    path = concrete_path(route, w.space, pk=row.pk)
    for source, target in product(choices(WorkOrder), repeat=2):
        with rolled_back():
            row = incoming(w, row, source)
            started = row.started_at
            before, audits, logs = snapshot(authenticated_read=True), AuditLog.objects.count(), MaintenanceLog.objects.count()
            response = w.client.post(path, {"status": target, "resolution": "D10 resolved"}, format="json")
            if target == "open" or target not in EDGES.get(source, set()):
                assert response_pair(response) == (400, None)
                message = ('"open" is not a valid choice.' if target == "open" else
                           f"A {source} work order cannot become {target}.")
                if target == "open":
                    assert response.data == {"status": [message]}
                    assert [value.code for value in response.data["status"]] == ["invalid_choice"]
                else:
                    assert response.data == {"status": message}
                    assert response.data["status"].code == "invalid"
                if target == "open":
                    # HTTP rejects this at its ChoiceField. Also reach the service's
                    # own refused state guard, so input rejection earns no such credit.
                    with pytest.raises(ValidationError) as failure:
                        service.move(w.actor, row, target)
                    assert failure.value.get_codes() == {"status": "invalid"}
                    assert failure.value.detail == {"status": f"A {source} work order cannot become open."}
                    assert response_pair(workflow_exception_handler(failure.value, {})) == (400, None)
                assert snapshot(authenticated_read=True) == before
                continue
            assert response_pair(response) == (200, None)
            saved = WorkOrder.objects.get(pk=row.pk)
            assert (saved.status, response.data["status"], response.data["id"]) == (target, target, row.pk)
            if started is not None or target != "in_progress":
                assert saved.started_at == started
            else:
                assert saved.started_at is not None
            terminal = target in {"done", "cancelled"}
            assert (saved.closed_at is not None, saved.closed_by_id, saved.resolution) == (
                terminal, w.actor.pk if terminal else None, "D10 resolved" if terminal else "")
            machine_log = subject == "machine" and target == "done"
            assert MaintenanceLog.objects.count() == logs + int(machine_log)
            if machine_log:
                assert (saved.log.machine_id, saved.log.summary, saved.log.performed_by_id) == (
                    w.objects["machine"].pk, "D10 resolved", w.actor.pk)
            expected = (["maintenance.logged"] if machine_log else []) + [ACTIONS[target]]
            assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == expected
            after = snapshot(authenticated_read=True)
            replay = w.client.post(path, {"status": target}, format="json")
            assert response_pair(replay) == (400, None)
            assert replay.data == {"status": f"A {target} work order cannot become {target}."}
            assert replay.data["status"].code == "invalid"
            assert snapshot(authenticated_read=True) == after


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("subject", choices(WorkOrder, "subject_type"))
@pytest.mark.parametrize("route", [r for r in ROUTES if r.view_cls.__name__ == "WorkOrderAssignView"], ids=lambda r: r.key)
def test_work_order_assignment_from_every_live_state(native, subject, route):
    w = seeded_world(native)
    row = seed(w, subject)
    path = concrete_path(route, w.space, pk=row.pk)
    for state in choices(WorkOrder):
        with rolled_back():
            row = incoming(w, row, state)
            before, audits = snapshot(authenticated_read=True), AuditLog.objects.count()
            response = w.client.post(path, {"assignee_id": w.actor.pk}, format="json")
            if state not in {"open", "in_progress", "on_hold"}:
                assert response_pair(response) == (400, None)
                assert response.data == {"status": "Only an open work order can be reassigned."}
                assert response.data["status"].code == "invalid"
                assert snapshot(authenticated_read=True) == before
            else:
                assert response_pair(response) == (200, None)
                saved = WorkOrder.objects.get(pk=row.pk)
                assert (saved.status, saved.assignee_id, response.data["assignee_id"]) == (state, w.actor.pk, w.actor.pk)
                assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == ["work_order.assigned"]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("subject", choices(WorkOrder, "subject_type"))
@pytest.mark.parametrize("route", [r for r in ROUTES if r.view_cls.__name__ == "WorkOrderListView"
                                 and r.method == "POST"], ids=lambda r: r.key)
def test_work_order_creation_for_every_live_subject(native, subject, route):
    w = seeded_world(native)
    # The domain constructor prepares all four valid subjects. Its own opening
    # audit precedes this HTTP baseline and is not credited to the HTTP write.
    seed(w, subject)
    path = concrete_path(route, w.space)
    case = prepare(w, path, values={"subject_type": subject,
        "subject_id": w.objects[SUBJECTS[subject]].pk, "title": "D10 HTTP order"})
    assert case.input_kind == "fields"
    count, audits = WorkOrder.objects.count(), AuditLog.objects.count()
    response = case.send()
    assert response_pair(response) == (201, None)
    saved = WorkOrder.objects.get(pk=response.data["id"])
    assert (saved.status, saved.subject_type, saved.subject.pk, saved.title, saved.created_by_id) == (
        "open", subject, w.objects[SUBJECTS[subject]].pk, "D10 HTTP order", w.actor.pk)
    assert WorkOrder.objects.count() == count + 1
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == ["work_order.created"]


@pytest.mark.parametrize("subject", choices(WorkOrder, "subject_type"))
def test_work_order_parent_capability_off_refuses_and_on_restores_the_same_retained_order(subject):
    w = seeded_world(False)
    row = seed(w, subject)
    original = list(w.space.enabled_features)
    key = service.FEATURES[subject]
    w.space.enabled_features = [value for value in original if value != key]
    w.space.save(update_fields=["enabled_features"])
    cache.clear()
    before = snapshot()
    with pytest.raises(NotFound) as failure:
        service.move(w.actor, row, "in_progress")
    response = workflow_exception_handler(failure.value, {})
    assert response_pair(response) == (404, "capability_disabled")
    assert response.data == {"detail": f"{key} is switched off for this makerspace.", "code": "capability_disabled"}
    assert snapshot() == before
    w.space.enabled_features = original
    w.space.save(update_fields=["enabled_features"])
    cache.clear()
    audits = AuditLog.objects.count()
    restored = service.move(w.actor, row, "in_progress")
    assert (restored.pk, restored.status) == (row.pk, "in_progress")
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == ["work_order.started"]
