from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.area_scope import scope_audit_rows
from apps.audit.models import AuditLog
from apps.audit.presentation import project
from apps.inventory.models import InventoryProduct, TrackingMode
from apps.machines import job_charges, role_scope, service_payments, services
from apps.machines.models import (
    Machine, MachineConsumableAdjustment, MachineServiceRequest, MachineUsageEntry,
    MakerspaceMachineTypePolicy, MakerspaceMachineTypePricing, MembershipMachineScope,
    MembershipMachineTypeScope, ServiceQueue, ServiceRequestConsumption,
)
from apps.machines.public_printer_service import public_queues
from apps.machines.service_consumable_pools import create_pool, retire_pool
from apps.machines.service_errors import MachineRetired
from apps.machines.service_manual_usage import log_typed_manual_usage
from apps.machines.service_workflow import accept, start
from apps.machines.services_consumables import link_consumable
from apps.makerspaces.folded_capabilities import MACHINES_TOBUY, capability_on
from apps.makerspaces.models import MakerspaceMembership
from apps.procurement.models import ToBuyItem
from tests.machines.eta_helpers import interleave, job, running, world
from tests.return_helpers import authenticated_client, make_member, make_product
from tests.test_machine_service_api import action_url


pytestmark = pytest.mark.django_db
Status = MachineServiceRequest.Status
PUBLIC_QUEUE_NAME = "Public Requests"


def _refused(response, status, code):
    assert (response.status_code, response.data.get("code")) == (status, code), response.data


def _features(space, *keys):
    space.enabled_features = sorted({*space.enabled_features, *keys})
    space.save(update_fields=["enabled_features"])


def _priced(w, unit, rate="2.00"):
    w.kind.capability_config = {"metering_unit": unit, "requires_booking": False}
    w.kind.save(update_fields=["capability_config"])
    _features(w.space, "charges.enabled", "charges.machines")
    MakerspaceMachineTypePricing.objects.create(
        makerspace=w.space, machine_type=w.kind, payment_enabled=True, rate_per_unit=Decimal(rate),
    )


def _manual_url(w):
    return reverse("admin-machine-service-printer-typed-manual-usage", args=[w.space.pk])


def _queue_url(w):
    return reverse("admin-machine-service-public-printer-queue", args=[w.space.pk])


def _audit(w, action, target):
    return AuditLog.objects.filter(makerspace=w.space, action=action, target_id=str(target.pk))


@pytest.mark.parametrize("stage", ["completed", "completed_frozen", "price_resolution"])
def test_t1_completion_survives_a_charge_failure_with_an_audit(monkeypatch, caplog, stage):
    w = world("fx-h-charge-failure")
    row = running(w, w.machines[0], 30, started_ago=30)
    _priced(w, "minutes")

    def fail_charge(*args, **kwargs):
        raise RuntimeError("forced charge failure")

    if stage == "completed_frozen":
        from apps.payments import services as payment_services

        row.actual_minutes = 5
        row.quote_snapshot = service_payments.service_quote(row).to_snapshot()
        row.save(update_fields=["quote_snapshot"])
        monkeypatch.setattr(payment_services, "create_payment", fail_charge)
    elif stage == "price_resolution":
        monkeypatch.setattr(service_payments, "service_quote", fail_charge)
    else:
        monkeypatch.setattr(service_payments, "create_payment", fail_charge)

    response = authenticated_client(w.staff).post(action_url(row, "complete"), {"actual_minutes": 30}, format="json")
    assert (response.status_code, response.data.get("status")) == (200, Status.COMPLETED), response.data
    assert job_charges.payment_for(row) is None
    event = _audit(w, "machine_service_request.charge_failed", row).get()
    assert event.actor == w.staff
    expected_stage = "completed" if stage == "price_resolution" else stage
    assert event.meta["stage"] == expected_stage
    assert event.meta["actual_minutes"] == 30
    visible = project(event)
    assert visible.action_label == "Machine job charge could not be recorded"
    assert visible.meta["stage"] == expected_stage
    scoped = make_member(f"{w.space.slug}-auditor", w.space, "machine_manager")
    membership = MakerspaceMembership.staff_tracks.get(user=scoped, makerspace=w.space)
    MembershipMachineScope.objects.create(membership=membership, machine=w.machines[1])
    assert not scope_audit_rows(scoped, AuditLog.objects.filter(pk=event.pk)).exists()
    MembershipMachineScope.objects.create(membership=membership, machine=w.machines[0])
    assert scope_audit_rows(scoped, AuditLog.objects.filter(pk=event.pk)).exists()
    if stage != "price_resolution":
        assert Decimal(event.meta["amount"]) == (10 if stage == "completed_frozen" else 60)
        assert event.meta["currency"]
        assert event.meta["quote_digest"]
    assert any(record.message == "machine_service_charge_not_recorded" and record.stage == expected_stage
               for record in caplog.records)


@pytest.mark.parametrize("change", [{"is_archived": True}, {"tracking_mode": TrackingMode.INDIVIDUAL}])
def test_t2_dead_count_link_refuses_both_logging_and_completion(change):
    w = world("fx-h-stale-consumable")
    machine = w.machines[0]
    product = make_product(w.space)
    link = link_consumable(machine, w.staff, measurement="count", product=product)
    row = running(w, machine, 30, started_ago=10)
    InventoryProduct.objects.filter(pk=product.pk).update(**change)
    client = authenticated_client(w.staff)

    listing = client.get(reverse("admin-machine-consumables", args=[machine.pk]))
    assert listing.status_code == 200, listing.data
    assert [(item["id"], item["can_log"], item["available"]) for item in listing.data] == [(link.pk, False, None)]
    logged = client.post(reverse("admin-machine-consumption-log", args=[machine.pk, link.pk]),
                         {"quantity": 1}, format="json")
    _refused(logged, 400, "consumable_product_unavailable")
    finished = client.post(action_url(row, "complete"), {
        "actual_minutes": 10, "consumptions": [{"machine_consumable_id": link.pk, "quantity": 1}],
    }, format="json")
    _refused(finished, 400, "consumable_product_unavailable")
    row.refresh_from_db()
    machine.refresh_from_db()
    product.refresh_from_db()
    assert (row.status, machine.status, product.available_quantity) == (Status.IN_PROGRESS, Machine.Status.RUNNING, 10)
    assert not ServiceRequestConsumption.objects.filter(service_request=row).exists()
    assert not _audit(w, "machine_service.completed", row).exists()


@pytest.mark.parametrize(("unit", "action", "measurements", "grams"), [
    ("count", "complete", {"actual_quantity": "3.00"}, Decimal("0")),
    ("count", "fail", {"actual_quantity": "3.00"}, Decimal("0")),
    ("weight", "complete", {"actual_grams": "3.00"}, Decimal("3")),
])
def test_t4_unpooled_measurements_are_saved_and_priced(unit, action, measurements, grams):
    w = world("fx-h-unpooled-measurement")
    row = running(w, w.machines[0], 20, started_ago=20)
    _priced(w, unit)
    payload = {"actual_minutes": 20, **measurements}
    if action == "fail":
        MakerspaceMachineTypePolicy.objects.create(
            makerspace=w.space, machine_type=w.kind, member_fault_charge="material_only",
        )
        payload.update(reason="File problem", code="file_problem", fault="member", percent_complete=25)
    response = authenticated_client(w.staff).post(action_url(row, action), payload, format="json")
    expected = Status.COMPLETED if action == "complete" else Status.FAILED
    assert (response.status_code, response.data.get("status")) == (200, expected), response.data
    row.refresh_from_db()
    assert (row.run_consumable_pool_id, row.metering_unit, row.actual_consumed_quantity, row.actual_consumed_grams) == (
        None, unit, Decimal("3"), grams,
    )
    payment = job_charges.payment_for(row)
    assert payment.amount == Decimal("6.00")
    [line] = payment.pricing_snapshot["lines"]
    assert (line["component"], Decimal(line["quantity"])) == ("material", Decimal("3"))


@pytest.mark.parametrize(("unit", "rate", "typed", "minutes", "quantity", "amount"), [
    ("count", "2.00", "120.00", 30, "3.00", "120.00"),
    ("count", "2.00", None, 30, "3.00", "6.00"),
    ("minutes", "2.00", None, 20, None, "40.00"),
    ("count", "0.01", None, 30, "0.01", "0.00"),
    ("count", "2.00", "0.00", 30, "3.00", "0.00"),
])
def test_t8_manual_usage_records_and_audits_staff_or_kernel_price(unit, rate, typed, minutes, quantity, amount):
    w = world("fx-h-manual-price")
    _priced(w, unit, rate)
    payload = {"machine_id": w.machines[0].pk, "outcome": "success", "duration_minutes": minutes}
    if typed is not None:
        payload["price"] = typed
    if quantity is not None:
        payload["quantity"] = quantity
    response = authenticated_client(w.staff).post(_manual_url(w), payload, format="json")

    assert (response.status_code, response.data.get("price")) == (201, amount), response.data
    row = MachineUsageEntry.objects.get(pk=response.data["id"])
    assert (row.price, row.metering_unit, row.consumed_quantity) == (Decimal(amount), unit, Decimal(quantity or 0))
    assert _audit(w, "machine.typed_usage_logged", row).get().meta["price"] == amount


def _machine_manager(w, *, type_scope):
    user = make_member(f"{w.space.slug}-{'type' if type_scope else 'machine'}", w.space, "machine_manager")
    membership = MakerspaceMembership.staff_tracks.get(user=user, makerspace=w.space)
    if type_scope:
        MembershipMachineTypeScope.objects.create(membership=membership, machine_type=w.kind)
    else:
        MembershipMachineScope.objects.create(membership=membership, machine=w.machines[0])
    return authenticated_client(user)


@pytest.mark.parametrize("existing", [False, True])
def test_t9_printer_queue_setup_creates_or_activates_once(existing):
    w = world("fx-h-queue", printing=True, machines=0)
    queue = ServiceQueue.objects.create(makerspace=w.space, machine_type=w.kind, name=PUBLIC_QUEUE_NAME,
                                        is_active=False) if existing else None
    client = _machine_manager(w, type_scope=True)
    url = _queue_url(w)
    before = client.get(url)
    assert (before.status_code, before.data) == (200, {"id": queue.pk if queue else None, "enabled": False})
    first = client.post(url, {}, format="json")
    assert (first.status_code, first.data.get("enabled")) == (200, True), first.data
    again = client.post(url, {"enabled": True}, format="json")
    assert (again.status_code, again.data) == (200, first.data), again.data
    row = ServiceQueue.objects.get(makerspace=w.space, name=PUBLIC_QUEUE_NAME)
    assert (row.pk, row.machine_type_id, row.is_active) == (first.data["id"], w.kind.pk, True)
    assert public_queues(w.space).filter(pk=row.pk).exists()
    if queue:
        assert row.pk == queue.pk
    events = _audit(w, "machine_service_queue.public_queue_changed", row)
    assert events.get().meta == {"created": not existing, "is_active": True}
    disabled = client.post(url, {"enabled": False}, format="json")
    assert (disabled.status_code, disabled.data) == (200, {"id": row.pk, "enabled": False})
    assert events.filter(meta__is_active=False).count() == 1
    assert not public_queues(w.space).filter(pk=row.pk).exists()


def test_t9_printer_queue_conflict_and_authority_are_typed():
    w = world("fx-h-printer-authority", printing=True)
    machine_manager = _machine_manager(w, type_scope=False)
    other = world("fx-h-printer-outside")
    _refused(machine_manager.get(_queue_url(w)), 403, "permission_denied")
    _refused(machine_manager.post(_queue_url(w), {}, format="json"), 403, "permission_denied")
    _refused(authenticated_client(other.staff).post(_queue_url(w), {}, format="json"), 404, "not_found")

    kind = other.kind.__class__.objects.create(makerspace=w.space, slug="laser", name="Laser")
    conflicting = ServiceQueue.objects.create(makerspace=w.space, machine_type=kind, name=PUBLIC_QUEUE_NAME)
    response = authenticated_client(w.staff).post(_queue_url(w), {}, format="json")
    _refused(response, 409, "public_printer_queue_name_conflict")
    conflicting.refresh_from_db()
    assert conflicting.machine_type_id == kind.pk
    assert not _audit(w, "machine_service_queue.public_queue_changed", conflicting).exists()


@pytest.mark.django_db(transaction=True)
def test_t9_concurrent_setup_returns_one_queue_and_one_audit():
    w = world("fx-h-queue-race", printing=True, machines=0)

    def enable():
        return authenticated_client(w.staff).post(_queue_url(w), {"enabled": True}, format="json")

    first, second = interleave(enable, enable)
    assert (first.status_code, second.status_code) == (200, 200)
    queue = ServiceQueue.objects.get(makerspace=w.space, name=PUBLIC_QUEUE_NAME)
    assert first.data == second.data == {"id": queue.pk, "enabled": True}
    assert _audit(w, "machine_service_queue.public_queue_changed", queue).count() == 1


def test_t11_retired_pool_never_creates_a_restock_flag():
    w = world("fx-h-retire-restock")
    _features(w.space, MACHINES_TOBUY)
    assert capability_on(w.space, MACHINES_TOBUY)
    pool = create_pool(w.space, w.staff, material="PLA", initial_grams=50, low_threshold_grams=10)
    retired = retire_pool(pool, w.staff, reason="Material discontinued")
    assert (retired.is_active, retired.remaining_grams) == (False, Decimal("0"))
    assert not ToBuyItem.objects.filter(source_pool=pool).exists()
    assert not AuditLog.objects.filter(makerspace=w.space, action="procurement.low_stock_flagged").exists()


@pytest.mark.parametrize(("unit", "terminal"), [("grams", "complete"), ("count", "complete"), ("grams", "cancel")])
def test_t14_retired_pool_cannot_be_corrected_used_or_credited(unit, terminal):
    w = world("fx-h-retire-settlement")
    machine = w.machines[0]
    if unit == "count":
        w.kind.capability_config = {"metering_unit": "count", "requires_booking": False}
        w.kind.save(update_fields=["capability_config"])
    pool = create_pool(w.space, w.staff, material="Material", initial_grams=50, machine=machine, unit=unit)
    row = accept(job(w), w.staff, estimated_minutes=20)
    measure = "grams" if unit == "grams" else "quantity"
    start(row, w.staff, role_scope.EXEMPT, machine_id=machine.pk, consumable_pool_id=pool.pk,
          **{f"planned_{measure}": 30})
    retire_pool(pool, w.staff, reason="Bad batch")
    client = authenticated_client(w.staff)

    adjustment = reverse("admin-machine-service-printer-pool-adjustments", args=[pool.pk])
    _refused(client.post(adjustment, {"quantity_delta": "2.00", "reason": "Write back"}, format="json"),
             400, "consumable_pool_retired")
    _refused(client.post(_manual_url(w), {"machine_id": machine.pk, "consumable_pool_id": pool.pk,
                                        "duration_minutes": 5, "outcome": "success"}, format="json"),
             400, "consumable_pool_retired")
    assert not MachineUsageEntry.objects.filter(machine=machine).exists()

    payload = {"actual_minutes": 20, f"actual_{measure}": "10.00"} if terminal == "complete" else {"consumed_quantity": "10.00"}
    response = client.post(action_url(row, terminal), payload, format="json")
    expected = Status.COMPLETED if terminal == "complete" else Status.CANCELLED
    assert (response.status_code, response.data.get("status")) == (200, expected), response.data
    pool.refresh_from_db()
    row.refresh_from_db()
    assert (pool.is_active, pool.remaining_grams) == (False, Decimal("0"))
    assert (row.actual_consumed_quantity, row.reserved_quantity) == (Decimal("10"), Decimal("0"))
    assert not MachineConsumableAdjustment.objects.filter(consumable_pool=pool, kind="reconcile").exists()
    audit = _audit(w, "machine_consumable_pool.reconcile_clamped", row).get()
    assert Decimal(audit.meta["requested_delta"]) == 20
    assert Decimal(audit.meta["applied_delta"]) == 0


def test_t18_typed_usage_service_refuses_a_machine_retired_since_the_caller_read_it():
    w = world("fx-h-retired-machine")
    machine = w.machines[0]
    services.retire_machine(machine, w.staff)
    assert machine.is_active  # the caller still holds the pre-retirement instance
    with pytest.raises(MachineRetired) as error:
        log_typed_manual_usage(machine, w.staff, duration_minutes=5, outcome="success", percent_complete=100)
    assert (error.value.status_code, error.value.detail["code"]) == (409, "machine_retired")
    _refused(authenticated_client(w.staff).post(_manual_url(w), {
        "machine_id": machine.pk, "duration_minutes": 5, "outcome": "success",
    }, format="json"), 409, "machine_retired")
    assert not MachineUsageEntry.objects.filter(machine=machine).exists()


def test_t19_terminal_run_supersedes_linked_hours_in_staff_and_public_totals():
    from apps.machines.usage_totals import annotate_machine_usage

    w = world("fx-h-usage-totals")
    machine, hidden = w.machines
    machine.is_public = True
    machine.save(update_fields=["is_public"])
    w.space.public_site_enabled = True
    w.space.public_inventory_enabled = True
    w.space.save(update_fields=["public_site_enabled", "public_inventory_enabled"])
    _features(w.space, "machines.public_detail")
    row = running(w, machine, 90, started_ago=90)
    log_typed_manual_usage(machine, w.staff, duration_minutes=120, outcome="success", percent_complete=100,
                           service_request=row)
    services.log_usage(machine, w.staff, Decimal("0.25"))
    services.log_usage(hidden, w.staff, Decimal("8.00"))
    client = authenticated_client(w.staff)
    response = client.post(action_url(row, "complete"), {"actual_minutes": 90}, format="json")
    assert (response.status_code, response.data.get("status")) == (200, Status.COMPLETED), response.data
    row.refresh_from_db()

    with CaptureQueriesContext(connection) as queries:
        totals = dict(annotate_machine_usage(Machine.objects.filter(makerspace=w.space)).values_list("pk", "usage_total"))
    assert len(queries) == 1
    assert totals == {machine.pk: Decimal("1.75"), hidden.pk: Decimal("8.00")}
    assert annotate_machine_usage(Machine.objects.filter(pk=machine.pk), start=row.completed_at,
                                  end=row.completed_at + timedelta(days=1)).get().usage_total == Decimal("1.50")

    staff_list = client.get(reverse("admin-machines", args=[w.space.pk]))
    assert staff_list.status_code == 200, staff_list.data
    assert {item["id"]: Decimal(str(item["usage_hours"])) for item in staff_list.data["results"]} == totals
    scoped_list = _machine_manager(w, type_scope=False).get(reverse("admin-machines", args=[w.space.pk]))
    assert scoped_list.status_code == 200, scoped_list.data
    assert [(item["id"], Decimal(str(item["usage_hours"]))) for item in scoped_list.data["results"]] == [(machine.pk, Decimal("1.75"))]
    staff_detail = client.get(reverse("admin-machine-detail", args=[machine.pk]))
    assert (staff_detail.status_code, Decimal(str(staff_detail.data["usage_hours"]))) == (200, Decimal("1.75"))
    public = APIClient().get(reverse("public-machines", args=[w.space.slug]))
    assert public.status_code == 200, public.data
    assert [(item["name"], item["usage_hours"]) for item in public.data["results"]] == [(machine.name, "1.75")]
    public_detail = APIClient().get(reverse("public-machine-detail", args=[w.space.slug, machine.pk]))
    assert (public_detail.status_code, public_detail.data.get("usage_hours")) == (200, "1.75"), public_detail.data
