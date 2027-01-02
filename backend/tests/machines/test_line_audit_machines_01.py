from unittest.mock import create_autospec
from contextlib import nullcontext
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError as ApiValidationError

from apps.accounts.models import User
from apps.machines import (
    access, consumable_usage, job_charges, job_refunds, job_rules, service_payments, service_workflow_review,
)
from apps.machines import notifications_machine_access as access_notices
from apps.machines.access_grants_services import grant_access, revoke_access
from apps.machines.consumable_profiles import (
    parse_quantity, selected_attributes, validate_attributes, validate_record_by,
)
from apps.machines.low_stock import maybe_flag_low_stock
from apps.machines.models import Machine, MachineAccessGrant, MachineConsumablePool, MachineOperator, MachineType
from apps.machines.permissions import IsActiveRequester
from apps.machines.service_workflow_collect import _check_handover
from apps.makerspaces.guards import SurfaceOff
from apps.makerspaces.models import Makerspace
from apps.makerspaces import platform
from apps.payments.models import Payment
from apps.procurement.models import ToBuyItem
from tests.modules.family_helpers import account, family_space
from tests.parity_0120.machine_access.helpers import machine_manager, world


@pytest.mark.django_db
@pytest.mark.parametrize("account_change", [
    {"is_active": False},
    {"access_status": User.AccessStatus.SUSPENDED},
])
def test_inactive_operator_assignment_disappears_from_machine_scope(account_change):
    w = world()
    MachineOperator.objects.create(
        machine=w.laser, user=w.member, access_level=MachineOperator.AccessLevel.OPERATE,
    )
    assert list(access.scope_machines_for_actor(w.member, Machine.objects.all())) == [w.laser]

    for field, value in account_change.items():
        setattr(w.member, field, value)
    w.member.save(update_fields=list(account_change))

    assert access.operator_level(w.member, w.laser) is None
    assert not access.scope_machines_for_actor(w.member, Machine.objects.all()).exists()


@pytest.mark.django_db
def test_operator_grant_notice_requires_current_membership(monkeypatch):
    from apps.machines import authority_notices

    w = world()
    MachineOperator.objects.create(machine=w.laser, user=w.member, access_level="manage")
    notices = []

    def capture(**payload):
        notices.append(SimpleNamespace(**payload, makerspace_id=w.space.pk, recipient_id=w.member.pk))

    monkeypatch.setattr(authority_notices, "emit", capture)
    authority_notices.changed(w.laser, w.boss, w.member, None, "manage")
    assert len(notices) == 1
    assert authority_notices.eligible(notices[0]) is True

    w.membership.status = "revoked"
    w.membership.save(update_fields=["status"])
    assert authority_notices.eligible(notices[0]) is False


@pytest.mark.django_db
def test_machine_access_writes_use_the_current_module_switch():
    w = world()
    grant = grant_access(w.boss, w.space, w.member, machine=w.laser)
    current = Makerspace.objects.get(pk=w.space.pk)
    current.enabled_modules = [key for key in current.enabled_modules if key != "machines"]
    current.save(update_fields=["enabled_modules"])

    with pytest.raises(SurfaceOff) as create_error:
        grant_access(w.boss, w.space, w.member, machine=w.mill)
    assert create_error.value.status_code == 404
    assert create_error.value.detail["code"] == "module_disabled"
    assert create_error.value.detail["module"] == "machines"
    assert not MachineAccessGrant.objects.filter(machine=w.mill).exists()

    with pytest.raises(SurfaceOff) as revoke_error:
        revoke_access(w.boss, grant)
    assert revoke_error.value.status_code == 404
    assert revoke_error.value.detail["code"] == "module_disabled"
    assert revoke_error.value.detail["module"] == "machines"
    grant.refresh_from_db()
    assert grant.revoked_at is None


def test_template_recorder_rejects_a_json_object_with_a_field_error():
    with pytest.raises(ValidationError) as error:
        validate_record_by(["staff", {"invalid": True}])
    assert set(error.value.error_dict) == {"record_by"}


def test_consumable_attribute_options_use_trimmed_values():
    assert selected_attributes({"material": [" PLA "]}, {"material": " PLA "}) == {"material": "PLA"}
    with pytest.raises(ValidationError) as duplicate:
        validate_attributes({"material": ["PLA", " pla "]})
    assert set(duplicate.value.error_dict) == {"attributes"}
    with pytest.raises(ValidationError) as wrong_type:
        selected_attributes({}, [])
    assert set(wrong_type.value.error_dict) == {"attributes"}


def test_whole_consumable_quantity_is_validated_before_rounding():
    with pytest.raises(ValidationError) as error:
        parse_quantity("1.0004", "piece")
    assert set(error.value.error_dict) == {"quantity"}
    assert parse_quantity("1.0000", "piece") == 1


def test_consumable_report_rejects_a_non_string_key(monkeypatch):
    monkeypatch.setattr(consumable_usage, "definitions", lambda *_: [])
    with pytest.raises(ApiValidationError) as error:
        consumable_usage.parse_entries(None, None, [{"key": ["material"], "quantity": 1}])
    assert error.value.status_code == 400
    assert error.value.detail["code"] == "unknown_consumable_key"


def test_consumable_actual_replay_checks_attributes(monkeypatch):
    definition = SimpleNamespace(pk=1, name="Material")
    existing = SimpleNamespace(definition_id=1, quantity=1, source="staff", attributes={"material": "PLA"})
    request = SimpleNamespace(makerspace=None, queue_id=1, queue=SimpleNamespace(machine_type=None))
    monkeypatch.setattr(consumable_usage.Usage.objects, "filter", lambda **_: [existing])
    monkeypatch.setattr(
        consumable_usage, "parse_entries",
        lambda _, __, entries, **_more: [(definition, 1, {"material": entries[0]})],
    )

    assert consumable_usage.validate_actuals(request, ["PLA"], source="staff") == []
    with pytest.raises(ApiValidationError) as error:
        consumable_usage.validate_actuals(request, ["PETG"], source="staff")
    assert error.value.status_code == 400
    assert error.value.detail["code"] == "consumable_already_recorded"


def test_completion_uses_quoted_currency_after_space_currency_changes(monkeypatch):
    job = SimpleNamespace(prepay=False)
    quoted = SimpleNamespace(total=100, currency="INR")
    actual = SimpleNamespace(total=50, currency="USD")
    monkeypatch.setattr(service_payments, "service_quote", lambda _, **_more: actual)
    monkeypatch.setattr(job_charges, "frozen", lambda _: quoted)
    monkeypatch.setattr(job_charges, "_raise_frozen", lambda *args, **_: args[2])
    monkeypatch.setattr(service_payments, "create_for_completed_request", lambda *_, **_more: actual)

    assert job_charges.charge_completed(job, None) is quoted


def test_non_ascii_pickup_code_keeps_typed_rejection():
    row = SimpleNamespace(pickup_code="ABC234")
    with pytest.raises(ApiValidationError) as error:
        _check_handover(row, "ABÉ234")
    assert error.value.status_code == 400
    assert error.value.detail["code"] == "pickup_code"


def test_pricing_error_does_not_bypass_required_quote(monkeypatch):
    policy = SimpleNamespace(max_job_minutes=0, quote_mode=job_rules.job_policy.Policy.QuoteMode.AUTO)
    job = SimpleNamespace(pk=1, makerspace=None, queue_id=1, queue=SimpleNamespace(machine_type=None),
                          estimated_minutes=60, planned_grams=0)
    monkeypatch.setattr(platform, "feature_enabled", lambda *_: True)
    monkeypatch.setattr(job_rules.job_policy, "feature_enabled", lambda *_: True)
    monkeypatch.setattr(job_rules.job_policy, "charges_tracked", lambda _: True)
    monkeypatch.setattr(job_rules.job_policy, "policy_for", lambda *_: policy)

    def quote_unavailable(*args, **kwargs):
        raise RuntimeError("pricing unavailable")

    monkeypatch.setattr(service_workflow_review, "quote_preview", quote_unavailable)
    with pytest.raises(job_rules.JobRuleRefused) as error:
        job_rules.require_acceptable(job)
    assert error.value.status_code == 409
    assert error.value.detail["code"] == "quote_required"

    policy.quote_mode = job_rules.job_policy.Policy.QuoteMode.OFF
    job_rules.require_acceptable(job)


def test_prepaid_difference_is_not_calculated_across_currencies(monkeypatch):
    from apps.payments.price_drop import shares

    job = SimpleNamespace(pk=1)
    payment = SimpleNamespace(pk=2, subject_id=1, status=Payment.Status.PAID_OFFLINE, currency="INR")
    monkeypatch.setattr(job_refunds.transaction, "atomic", nullcontext)
    monkeypatch.setattr(job_charges, "prepaid_payment", lambda _: payment)
    monkeypatch.setattr(job_refunds, "_tracking", lambda _: True)
    monkeypatch.setattr(Payment.objects, "prefetch_related", lambda *_: SimpleNamespace(get=lambda **_: payment))
    monkeypatch.setattr(service_payments, "service_quote", lambda *_, **__: SimpleNamespace(total=50, currency="USD"))
    comparisons = []
    monkeypatch.setattr(shares, "frozen_total", lambda _: 100)
    monkeypatch.setattr(shares, "by_total", lambda *_, **kwargs: comparisons.append(kwargs))

    assert job_refunds.open_difference(job, None) is None
    assert comparisons == []


def test_machine_model_clean_rejects_a_foreign_type():
    machine = Machine(makerspace_id=1, machine_type=MachineType(pk=2, makerspace_id=2))
    with pytest.raises(ValidationError) as error:
        machine.clean()
    assert error.value.messages == ["Machine type must be global or belong to this makerspace."]


def test_machine_model_clean_leaves_missing_type_to_field_validation():
    machine = Machine(makerspace_id=1)
    machine.clean()


@pytest.mark.django_db
def test_low_stock_restock_name_fits_the_procurement_field():
    space = family_space("line-audit-long-restock", "machines", "procurement")
    actor = account("line-audit-restock-staff", staff=True)
    pool = MachineConsumablePool.objects.create(
        makerspace=space, material="M" * 100, color="C" * 100, initial_grams=100,
        remaining_grams=5, low_threshold_grams=10,
    )

    item = maybe_flag_low_stock(actor, pool)
    assert item is not None
    assert item.source_pool_id == pool.pk
    assert item.name.startswith("Filament restock: " + pool.material)
    assert len(item.name) == ToBuyItem._meta.get_field("name").max_length


@pytest.mark.django_db
def test_expiry_sweep_does_not_claim_a_renewed_grant(monkeypatch):
    from apps.tenant_migration import gate_runtime

    w = world()
    now = timezone.now()
    renewed_expiry = now + timedelta(days=21)
    grant = grant_access(w.boss, w.space, w.member, machine=w.laser, expires_at=now + timedelta(days=3))
    notices = []
    monkeypatch.setattr(access_notices, "notify_access", lambda row, event: notices.append((row.expires_at, event)))
    real_fanout = gate_runtime.fanout_tenant_write

    def renew_before_claim(*args, **kwargs):
        monkeypatch.setattr(gate_runtime, "fanout_tenant_write", real_fanout)
        grant_access(w.boss, w.space, w.member, machine=w.laser, expires_at=renewed_expiry)
        return real_fanout(*args, **kwargs)

    monkeypatch.setattr(gate_runtime, "fanout_tenant_write", renew_before_claim)
    assert access_notices.notify_expiring(now=now) == 0
    grant.refresh_from_db()
    assert grant.expiry_notice_sent_at is None
    assert access_notices.notify_expiring(now=now + timedelta(days=16)) == 1
    assert notices == [(renewed_expiry, "expiring")]


def test_public_machine_requester_requires_live_account():
    user = SimpleNamespace(is_authenticated=True, is_active=True, access_status=User.AccessStatus.ACTIVE,
                           is_tenant_dump_stub=False)
    request = SimpleNamespace(user=user)
    permission = IsActiveRequester()
    assert permission.has_permission(request, None)
    user.is_active = False
    assert not permission.has_permission(request, None)
    user.is_active = True
    user.is_tenant_dump_stub = True
    assert not permission.has_permission(request, None)


def test_machine_intake_materials_and_public_views_have_openapi_titles():
    from rest_framework.test import APIRequestFactory
    from apps.machines import views_intake, views_materials, views_public_detail, views_public_printer_service

    views = [
        (views_intake.MachineTypeIntakeView, ("get", "put")),
        (views_materials.PublicTypeIntakeView, ("get",)),
        (views_materials.MaterialListView, ("get", "post")),
        (views_materials.MaterialDetailView, ("get", "patch", "delete")),
        (views_public_detail.PublicMachineDetailView, ("get",)),
        (views_public_detail.PublicMachineDetailListView, ("get",)),
        (views_public_printer_service.PublicPrinterQueuesView, ("get",)),
        (views_public_printer_service.PublicPrinterPoolsView, ("get",)),
        (views_public_printer_service.PublicPrinterUploadView, ("post",)),
        (views_public_printer_service.PublicPrinterRequestView, ("post",)),
        (views_public_printer_service.PublicPrinterStatusView, ("get",)),
    ]
    factory = APIRequestFactory()
    for view, methods in views:
        for method in methods:
            schema = getattr(view, method).kwargs["schema"]()
            schema.method = method.upper()
            schema.view = view()
            schema.view.kwargs = {}
            schema.view.request = schema.view.initialize_request(factory.generic(schema.method, "/"))
            assert schema.get_summary(), (view.__name__, method)


@pytest.mark.django_db
def test_restock_preserves_non_printer_machine_and_explicit_zero_threshold():
    from django.db import transaction
    from apps.core.lock_order import lock_makerspaces
    from apps.machines.procurement import move_received_printing

    w = world()
    w.space.filament_low_stock_threshold_grams = 25
    w.space.save(update_fields=["filament_low_stock_threshold_grams"])
    source = MachineConsumablePool.objects.create(
        makerspace=w.space, machine=w.laser, material="Resin", unit="milliliters",
        initial_grams=100, remaining_grams=0, low_threshold_grams=0,
    )

    with transaction.atomic():
        lock_makerspaces((w.space.pk,), role="write", serialize=True)
        result = move_received_printing(
            w.space, w.boss, target="spool", data={"initial_weight_grams": 100},
            machine_type=w.kind, source_pool=source,
        )
    assert result.machine_id == w.laser.pk
    assert result.machine_type_id is None
    assert result.unit == "milliliters"
    assert result.low_threshold_grams == 0


@pytest.mark.django_db
def test_printer_upload_uses_current_job_intake_switch():
    from apps.machines.models import ServiceQueue
    from apps.machines.public_printer_service import stage_upload

    w = world()
    w.space.enabled_features = sorted({*w.space.enabled_features, "machines.job_requests"})
    w.space.save(update_fields=["enabled_features"])
    printer_type = MachineType.objects.get(makerspace__isnull=True, slug="3d_printer")
    queue = ServiceQueue.objects.create(makerspace=w.space, machine_type=printer_type, name="Public")
    current = Makerspace.objects.get(pk=w.space.pk)
    current.enabled_features.remove("machines.job_requests")
    current.save(update_fields=["enabled_features"])

    with pytest.raises(SurfaceOff) as error:
        stage_upload(w.space, {"queue_id": queue.pk, "kind": "stl", "filename": "job.stl"}, w.member)
    assert error.value.status_code == 404
    assert error.value.detail["code"] == "feature_disabled"
    assert error.value.detail["feature"] == "machines.job_requests"


@pytest.mark.django_db
def test_printer_activity_keeps_runs_with_distinct_model_snapshots_and_pickup_states():
    from apps.machines.models import MachineServiceRequest, ServiceQueue
    from apps.machines.public_printer_stats import build_public_printer_stats
    from apps.machines.service_reports import build_printer_service_report

    w = world()
    printer_type = MachineType.objects.get(makerspace__isnull=True, slug="3d_printer")
    printer = Machine.objects.create(makerspace=w.space, machine_type=printer_type, name="Printer")
    queue = ServiceQueue.objects.create(makerspace=w.space, machine_type=printer_type, name="Queue")
    for model, status in (("Old", "uncollected"), ("New", "collected"), ("New", "completed")):
        MachineServiceRequest.objects.create(
            makerspace=w.space, queue=queue, requester=w.member, assigned_machine=printer,
            title="Completed", status=status, completed_at=timezone.now(),
            actual_minutes=60, actual_consumed_grams=5, run_machine_model=model,
        )

    stats = build_public_printer_stats(w.space)
    assert stats["hours_all_time"] == stats["hours_this_month"] == 3
    assert stats["jobs"]["completed"] == 3
    assert stats["jobs"]["status_counts"]["completed"] == 1
    assert len(stats["per_printer"]) == 1
    printer_stats = stats["per_printer"][0]
    assert (printer_stats["jobs"], printer_stats["hours"], printer_stats["grams"]) == (3, 3, 15)
    report = build_printer_service_report(w.space.pk)
    assert {row["model"]: row["completed_hours"] for row in report.records} == {"Old": 1, "New": 2}


@pytest.mark.django_db
def test_certification_coverage_query_count_does_not_scale_with_rows():
    from django.db import connection
    from django.test.utils import CaptureQueriesContext
    from apps.machines.models import CertificationGrant, CertificationType
    from apps.machines.reports_certifications import build_certification_coverage

    w = world()
    certification = CertificationType.objects.create(makerspace=w.space, machine_type=w.kind, name="One")
    now = timezone.now()
    for expires in (None, now + timedelta(days=14)):
        CertificationGrant.objects.create(
            certification_type=certification, membership=w.membership, expires_at=expires,
        )
    CertificationGrant.objects.create(certification_type=certification, membership=w.membership, revoked_at=now)
    with CaptureQueriesContext(connection) as one:
        report = build_certification_coverage(w.space.pk)
    stats = report.records[0]
    assert (stats["certified_members"], stats["expiring_30d"], stats["revoked_grants"]) == (1, 1, 1)

    CertificationType.objects.create(makerspace=w.space, machine_type=w.kind, name="Two")
    with CaptureQueriesContext(connection) as two:
        report = build_certification_coverage(w.space.pk)
    assert len(report.records) == 2
    assert len(one) == len(two)


@pytest.mark.django_db
def test_suspended_machine_manager_has_no_list_authority():
    w = world()
    manager = machine_manager(w, w.kind)
    assert list(access.scope_machines_for_actor(manager, Machine.objects.all())) == [w.laser, w.laser2]
    manager.access_status = User.AccessStatus.SUSPENDED
    manager.save(update_fields=["access_status"])

    assert not access.scope_machines_for_actor(manager, Machine.objects.all()).exists()
    assert not access.scope_manageable_machines_for_actor(manager, Machine.objects.all()).exists()


@pytest.mark.django_db
def test_profile_hides_foreign_pool_even_with_another_invalid_field():
    from apps.machines.serializers_consumable_profiles import ConsumableDefinitionSerializer

    w = world()
    other = world("foreign")
    foreign = MachineConsumablePool.objects.create(
        makerspace=other.space, material="Private material", initial_grams=10, remaining_grams=10,
    )

    for pool_id in (foreign.pk, 2**63 - 1):
        serializer = ConsumableDefinitionSerializer(
            data={"consumable_pool": pool_id, "name": ""}, context={"space": w.space},
        )
        with pytest.raises(NotFound) as error:
            serializer.is_valid(raise_exception=True)
        assert error.value.status_code == 404
        assert error.value.get_codes() == "not_found"


def test_public_expected_back_uses_annotated_date_without_lookup():
    from datetime import UTC, date, datetime
    from apps.machines.serializers_public_detail import PublicMachineDetailSerializer

    machine = SimpleNamespace(
        status=Machine.Status.OFFLINE, makerspace=SimpleNamespace(timezone="Asia/Kolkata"),
        open_downtime_expected_back=datetime(2026, 12, 20, 23, 30, tzinfo=UTC),
    )
    assert PublicMachineDetailSerializer().get_expected_back_on(machine) == date(2026, 12, 21)
    machine.open_downtime_expected_back = None
    assert PublicMachineDetailSerializer().get_expected_back_on(machine) is None


def test_job_charges_the_actual_quote_that_passed_the_approved_cap(monkeypatch):
    from apps.payments.pricing import charging

    job = SimpleNamespace(pk=1, prepay=False, assigned_machine_id=1, makerspace=None, member=None, requester=None)
    actor = object()
    frozen = SimpleNamespace(total=100, currency="INR")
    actual = SimpleNamespace(total=60, currency="INR")
    quotes = iter([actual, SimpleNamespace(total=120, currency="INR")])
    monkeypatch.setattr(job_charges, "frozen", lambda _: frozen)
    monkeypatch.setattr(service_payments, "service_quote", lambda *_, **__: next(quotes))
    monkeypatch.setattr(service_payments.transaction, "atomic", nullcontext)
    monkeypatch.setattr(service_payments, "charge_tracking_enabled", lambda *_: True)
    monkeypatch.setattr(Payment.objects, "filter", lambda **_: SimpleNamespace(first=lambda: None))
    monkeypatch.setattr(charging, "raise_priced", lambda priced, **_: priced)
    monkeypatch.setattr(service_payments, "offer_checkout", lambda *_: None)

    assert job_charges.charge_completed(job, actor) is actual


def test_job_consumption_rejects_fractional_ids_and_oversize_quantities():
    from apps.machines.service_consumption import _parse
    from apps.machines.service_errors import ServiceConsumptionInvalid

    with pytest.raises(ServiceConsumptionInvalid, match="machine_consumable_id is required"):
        _parse({"machine_consumable_id": 1.5, "quantity": 1})
    with pytest.raises(ServiceConsumptionInvalid, match="Enter a valid quantity"):
        _parse({"machine_consumable_id": 1, "quantity": "1e100"})


def test_job_duration_refuses_values_outside_storage_range_before_pricing(monkeypatch):
    from apps.machines.service_errors import ServiceConsumptionInvalid
    from apps.machines.service_workflow_helpers import _minutes

    assert _minutes(0, "actual_minutes") == 0
    assert _minutes(2147483647.0, "actual_minutes") == 2147483647
    for value in (2147483648, float("inf"), True, -1):
        with pytest.raises(ServiceConsumptionInvalid, match="actual_minutes must be a non-negative whole number"):
            _minutes(value, "actual_minutes")

    from apps.machines import job_charges
    row = SimpleNamespace(status="pending", makerspace=None, prepay=False)
    monkeypatch.setattr(job_charges, "payment_for", lambda _: None)  # no charge raised for this job yet
    monkeypatch.setattr(service_workflow_review, "_open", lambda _: row)
    monkeypatch.setattr(service_workflow_review, "_lock_scope", lambda _: None)
    monkeypatch.setattr(service_workflow_review.job_policy, "charges_tracked", lambda _: True)
    monkeypatch.setattr(service_workflow_review.transaction, "atomic", nullcontext)

    def unexpected_price(*_, **__):
        raise AssertionError("rejected duration reached the pricing kernel")

    monkeypatch.setattr(service_workflow_review, "quote_preview", unexpected_price)
    with pytest.raises(ServiceConsumptionInvalid, match="estimated_minutes must be a non-negative whole number"):
        service_workflow_review.send_quote(row, object(), estimated_minutes=2147483648)


def test_queue_now_requires_member_approval_even_when_charges_are_off(monkeypatch):
    row = SimpleNamespace(status="quoted", prepay=True, quote_approved_at=None, makerspace=None)
    monkeypatch.setattr(service_workflow_review, "_open", lambda _: row)
    monkeypatch.setattr(service_workflow_review.job_policy, "charges_tracked", lambda _: False)
    monkeypatch.setattr(service_workflow_review.transaction, "atomic", nullcontext)
    monkeypatch.setattr(job_charges, "payment_for", lambda _: None)

    def unexpected_queue(*_, **__):
        raise AssertionError("unapproved quote reached queue admission")

    monkeypatch.setattr(service_workflow_review, "_lock_scope", unexpected_queue)
    assert service_workflow_review.promote_prepaid(row, actor=object()) is None


def test_eta_does_not_assign_a_pinned_job_to_an_idle_sibling():
    from apps.machines.service_queue_eta_core import NO_MACHINE, JobRecord, MachineRecord, ScopeRecord, Timeline

    now = timezone.now()
    group = (1, 2)
    scope = ScopeRecord(("queue", 3), group, True)
    machines = [MachineRecord(1, group, True, "offline"), MachineRecord(2, group, True, "idle")]
    waiting = [
        JobRecord(1, scope.key, "accepted", now, 60, machine_id=1),
        JobRecord(2, scope.key, "accepted", now, 20),
    ]
    timeline = Timeline(now, machines, [scope], [], waiting)

    assert timeline.forecasts[1].finish is None
    assert timeline.forecasts[1].reasons == {NO_MACHINE}
    assert (timeline.forecasts[2].start, timeline.forecasts[2].finish) == (0, 20)


@pytest.mark.django_db
def test_eta_respects_opening_hours_for_custom_type_with_printer_slug():
    from apps.machines import job_policy
    from apps.machines.models import MachineServiceRequest, ServiceQueue
    from apps.machines.service_queue_eta import queue_snapshot_for
    from tests.machines.eta_helpers import NOW
    from tests.machines.test_job_batches_eta import WEEKDAY_9_TO_17

    w = world()
    w.kind.slug = "3d_printer"
    w.kind.save(update_fields=["slug"])
    w.space.timezone, w.space.opening_hours = "UTC", WEEKDAY_9_TO_17
    w.space.save(update_fields=["timezone", "opening_hours"])
    queue = ServiceQueue.objects.create(makerspace=w.space, machine_type=w.kind, name="Attended queue")
    job = MachineServiceRequest.objects.create(
        makerspace=w.space, queue=queue, requester=w.member, title="Attended run",
        status="accepted", estimated_minutes=60,
    )
    assert job_policy.runs_unattended(w.space, w.kind) is False
    eta = queue_snapshot_for([job], now=NOW).eta(job)
    monday_open = NOW + timedelta(hours=23)
    assert eta["estimated_start_at"] == monday_open
    assert eta["estimated_finish_at"] == monday_open + timedelta(hours=1)


def test_machine_type_serializer_only_converts_validation_failures(monkeypatch):
    from apps.machines import metering
    from apps.machines.serializers_machine_types import MachineTypeCreateSerializer

    serializer = MachineTypeCreateSerializer()
    with pytest.raises(ApiValidationError) as error:
        serializer.validate_capability_config({"metering_unit": "weight"})
    assert (error.value.status_code, error.value.get_codes()) == (400, ["invalid"])

    def unavailable(*_, **__):
        raise RuntimeError("configuration backend unavailable")

    monkeypatch.setattr(metering, "validate_type_config", unavailable)
    with pytest.raises(RuntimeError, match="configuration backend unavailable"):
        serializer.validate_capability_config({})


def test_machine_report_rejects_invalid_calendar_dates():
    from apps.machines.service_reports_views import _date_range

    for query in ({"start": "2026-02-30"}, {"end": "9999-12-31"}):
        with pytest.raises(ApiValidationError) as error:
            _date_range(SimpleNamespace(query_params=query))
        assert error.value.status_code == 400
        assert error.value.get_codes() == {next(iter(query)): "invalid"}


@pytest.mark.django_db
@pytest.mark.parametrize("foreign_space", [False, True])
def test_wrong_attachment_scope_is_rejected_before_storage(foreign_space, monkeypatch):
    from apps.machines import service_storage, service_storage_attach
    from apps.machines.models import MachineServiceRequest, ServiceQueue, ServiceRequestFile

    w = world()
    queue = ServiceQueue.objects.create(makerspace=w.space, machine_type=w.kind, name="Requested queue")
    other = world("other") if foreign_space else w
    other_queue = ServiceQueue.objects.create(makerspace=other.space, machine_type=other.kind, name="Other queue")
    job = MachineServiceRequest.objects.create(makerspace=w.space, queue=queue, requester=w.member, title="Job")
    upload = ServiceRequestFile.objects.create(
        makerspace=other.space, queue=other_queue, owner_user_id=w.member.pk, object_key="private/staged-test",
    )

    def unexpected_storage(*args):
        pytest.fail("An out-of-scope attachment reached object storage")

    monkeypatch.setattr(service_storage_attach, "_validated", unexpected_storage)
    monkeypatch.setattr(service_storage, "cleanup_upload", unexpected_storage)
    with pytest.raises(ApiValidationError) as error:
        service_storage_attach.finalize_file(job, file_id=upload.pk, actor=w.member)
    assert error.value.status_code == 400
    assert error.value.get_codes() == {"file_id": "invalid_attachment"}


@pytest.mark.django_db
def test_machine_job_requires_access_to_the_selected_machine():
    from apps.machines.access_grants import MachineAccessRefused
    from apps.machines.service_workflow import submit

    w = world()
    w.laser.open_to_all_members = False
    w.laser.save(update_fields=["open_to_all_members"])
    grant_access(w.boss, w.space, w.member, machine=w.laser2)
    with pytest.raises(MachineAccessRefused) as error:
        submit(w.laser, w.member, requester_name="", contact_email="", contact_phone="",
               title="Job", actor=w.member, member=w.member)
    assert error.value.status_code == 403
    assert error.value.detail["code"] == "no_machine_access"


def test_guest_job_uses_the_selected_machine_instead_of_touching_the_whole_type(monkeypatch):
    from apps.machines import access_grants, guest_access
    from apps.machines.public_intake_access import require_guest_job

    active = SimpleNamespace(guest_pass=object())
    monkeypatch.setattr(guest_access, "pass_entitlements", lambda _: SimpleNamespace(machines="after_induction_cert"))
    monkeypatch.setattr(access_grants, "can_use_type", lambda *_, **__: (True, None))
    monkeypatch.setattr(access_grants, "can_use", lambda *_, **__: (False, access_grants.NO_ACCESS))
    with pytest.raises(guest_access.GuestMachineRefused) as error:
        require_guest_job(active, object(), object(), object(), machine=object())
    assert error.value.status_code == 403
    assert error.value.detail["code"] == "guest_pass_machine_access_required"


@pytest.mark.django_db
def test_reprint_replay_needs_no_new_job_capacity(monkeypatch):
    from apps.machines.models import MachineServiceRequest, ServiceQueue
    from apps.machines.service_workflow import create_reprint
    from apps.makerspaces import limits

    w = world()
    queue = ServiceQueue.objects.create(makerspace=w.space, machine_type=w.kind, name="Queue")
    root = MachineServiceRequest.objects.create(
        makerspace=w.space, queue=queue, requester=w.member, title="Original",
        status=MachineServiceRequest.Status.FAILED,
    )
    child = MachineServiceRequest.objects.create(
        makerspace=w.space, queue=queue, requester=w.member, title="Reprint",
        status=MachineServiceRequest.Status.ACCEPTED, reprint_of=root,
    )

    def no_capacity(*args, **kwargs):
        pytest.fail("A replay should not request capacity for a new job")

    monkeypatch.setattr(limits, "check_quota", no_capacity)
    assert create_reprint(root, w.boss) == child


@pytest.mark.django_db
def test_failed_weight_run_uses_reported_actual_and_bounds_display_snapshots():
    from apps.machines.models import MachineServiceRequest, ServiceQueue
    from apps.machines.role_scope import EXEMPT
    from apps.machines.service_workflow import fail, start

    w = world()
    w.laser.type_payload = {"model": "X" * 400}
    w.laser.save(update_fields=["type_payload"])
    queue = ServiceQueue.objects.create(makerspace=w.space, machine_type=w.kind, name="Queue")
    job = MachineServiceRequest.objects.create(
        makerspace=w.space, queue=queue, requester=w.member, title="Job",
        status=MachineServiceRequest.Status.ACCEPTED,
    )
    pool = MachineConsumablePool.objects.create(
        makerspace=w.space, material="M" * 100, color="C" * 100, brand="B" * 100, lot_code="L" * 100,
        initial_grams=100, remaining_grams=100,
    )
    started = start(job, w.boss, EXEMPT, machine_id=w.laser.pk,
                    estimated_minutes=60, consumable_pool_id=pool.pk, planned_grams=50)
    assert len(started.run_machine_model) == MachineServiceRequest._meta.get_field("run_machine_model").max_length
    assert len(started.run_consumable_label) == MachineServiceRequest._meta.get_field("run_consumable_label").max_length

    failed = fail(started, w.boss, reason="Interrupted", percent_complete=50, actual_minutes=30,
                  consumptions=[], actual_quantity=7)
    pool.refresh_from_db()
    assert failed.actual_consumed_grams == failed.actual_consumed_quantity == 7
    assert pool.remaining_grams == 93


def test_batch_start_refuses_a_machine_held_by_a_live_session(monkeypatch):
    from apps.machines import service_workflow_start
    from apps.machines.models import MachineServiceRequest
    from apps.machines.service_errors import ServiceMachineUnavailable

    rows = SimpleNamespace(exists=lambda: False)
    rows.exclude = lambda **_: rows
    monkeypatch.setattr(MachineServiceRequest.objects, "filter", lambda **_: rows)
    monkeypatch.setattr(service_workflow_start, "_in_session", lambda _: True)
    job = SimpleNamespace(pk=1)
    machine = SimpleNamespace(pk=1, is_active=True, status=Machine.Status.IDLE)
    batch = SimpleNamespace(pk=2, machine_id=machine.pk)
    with pytest.raises(ServiceMachineUnavailable, match="Machine is not available for this batch"):
        service_workflow_start._require_machine_free(job, machine, batch)


def test_unretire_of_an_active_machine_skips_quota_and_audit(monkeypatch):
    from apps.machines import services

    machine = SimpleNamespace(pk=4, makerspace=object(), is_active=True)
    rows = SimpleNamespace(get=lambda **_: machine)
    monkeypatch.setattr(services.access, "can_unretire_machine", lambda *_: True)
    monkeypatch.setattr(services, "require_module_locked", lambda space, _: space)
    monkeypatch.setattr(Machine.objects, "select_for_update", lambda: rows)
    monkeypatch.setattr(services.limits, "check_quota", lambda *_, **__: pytest.fail("No capacity is consumed"))
    monkeypatch.setattr(services, "_audit", lambda *_: pytest.fail("No transition occurred"))

    assert services.unretire_machine.__wrapped__(machine, object()) is machine


def test_session_start_checks_the_grant_for_the_admitted_member(monkeypatch):
    from apps.machines import access_grants, sessions_rules

    machine, member = SimpleNamespace(makerspace_id=1), object()
    reason = next(iter(access_grants.REASON_TEXT))
    monkeypatch.setattr(sessions_rules, "_person", lambda *_: SimpleNamespace(guest_pass=None))
    monkeypatch.setattr(access_grants, "can_use", lambda *_, **__: (False, reason))
    with pytest.raises(sessions_rules.SessionRefused) as error:
        sessions_rules.require_can_start(machine, member)
    assert (error.value.status_code, error.value.detail["code"]) == (403, reason)


def test_session_billing_recovers_when_failure_audit_also_fails(monkeypatch):
    from django.db import IntegrityError

    from apps.machines import sessions_billing

    session = SimpleNamespace(pk=4, machine_id=5, makerspace=object(),
                              billable=True, service_request_id=None, quote_digest="quote")

    def unavailable(*_, **__):
        raise IntegrityError("unavailable")

    monkeypatch.setattr(sessions_billing.transaction, "atomic", nullcontext)
    monkeypatch.setattr(sessions_billing, "billing_active", lambda _: True)
    monkeypatch.setattr(sessions_billing, "payment_for", unavailable)
    monkeypatch.setattr(sessions_billing.audit, "record", unavailable)
    assert sessions_billing.raise_charge(session, minutes=45, member=object(), actor=None) is None


@pytest.mark.django_db
def test_session_sweep_stops_at_original_checkout_even_after_reentry():
    from apps.machines.sessions_sweep import _check_out
    from tests.machines.session_helpers import check_in, open_session, session_world

    w = session_world("lineaudit-reentry", checked_in=False)
    first = check_in(w.space, w.membership, minutes_ago=60, ended_minutes_ago=20)
    row = open_session(w, minutes_ago=50)
    check_in(w.space, w.membership, minutes_ago=10)
    assert _check_out(row, timezone.now()) == first.ended_at


def test_document_validation_closes_provider_stream_on_read_failure(monkeypatch):
    from io import BytesIO

    from apps.machines import storage

    class FailedBody(BytesIO):
        def read(self, *_):
            raise OSError("read failed")

    body = FailedBody(b"%PDF")
    monkeypatch.setattr(storage, "object_size", lambda _: 4)
    monkeypatch.setattr(storage, "_client", lambda: SimpleNamespace(get_object=lambda **_: {"Body": body}))
    with pytest.raises(storage.StorageUnavailable):
        storage.validate_machine_object("machines/1/sample.pdf")
    assert body.closed


def test_service_file_validation_closes_provider_stream(monkeypatch):
    from io import BytesIO

    from apps.machines import service_storage
    from apps.machines.service_file_policies import get_policy

    class FailedBody(BytesIO):
        def read(self, *_):
            raise OSError("read failed")

    data = b"%PDF-1.7\n"
    good, broken = BytesIO(data), FailedBody(data)
    bodies = iter([good, broken])
    upload = SimpleNamespace(object_key="machine/1/2/service/file", original_filename="sample.pdf")
    policy = get_policy("documents", 1)
    monkeypatch.setattr(service_storage, "object_size", lambda _: len(data))
    monkeypatch.setattr(service_storage, "_client", lambda: SimpleNamespace(
        get_object=lambda **_: {"Body": next(bodies), "ContentType": "application/pdf"},
    ))

    result = service_storage.validate_service_object(upload, policy)
    assert (result.size, result.content_type) == (len(data), "application/pdf")
    assert good.closed
    with pytest.raises(service_storage.StorageUnavailable):
        service_storage.validate_service_object(upload, policy)
    assert broken.closed


def test_downtime_summary_rejects_empty_window():
    from apps.machines import downtime

    with pytest.raises(ValueError, match="days must be positive"):
        downtime.summary(None, days=0)


@pytest.mark.django_db
def test_downtime_summary_counts_only_time_inside_window(monkeypatch):
    from apps.machines import downtime
    from apps.machines.models import MachineDowntime

    w = world()
    now = timezone.now()
    for start, end in ((-28, -24), (-26, -22), (-4, 2), (3, 4)):
        with monkeypatch.context() as clock:
            clock.setattr(timezone, "now", lambda: now + timedelta(hours=start))
            MachineDowntime.objects.create(
                makerspace=w.space, machine=w.laser, kind="maintenance", ended_at=now + timedelta(hours=end),
            )

    assert downtime.summary(w.laser, days=1, now=now) == {
        "days": 1, "periods": 2, "uptime_percent": 75.0, "mean_hours_to_repair": 4.0,
    }
    assert downtime.summary(w.laser2, days=1, now=now) == {
        "days": 1, "periods": 0, "uptime_percent": 100.0, "mean_hours_to_repair": None,
    }


@pytest.mark.django_db
def test_tag_out_rechecks_the_current_capability_before_creating_a_hold():
    from apps.machines import tagout
    from apps.machines.models import MachineDowntime
    from apps.makerspaces.models import Makerspace
    from tests.machines.test_tagout_c3 import space_with_tagout

    w = space_with_tagout("lineaudit-tagout")
    machine = w.machines[0]
    _ = machine.makerspace
    Makerspace.objects.filter(pk=w.space.pk).update(enabled_features=[])

    with pytest.raises(NotFound) as error:
        tagout.tag_out(machine, w.staff, "Guard cracked")
    assert (error.value.status_code, error.value.detail["code"]) == (404, "capability_disabled")
    assert not MachineDowntime.objects.filter(machine=machine, kind=tagout.KIND).exists()


def test_machine_celery_autodiscovery_loads_the_session_sweep():
    from celery import current_app

    current_app.autodiscover_tasks(["apps.machines"], force=True)
    assert "apps.machines.tasks_sessions.sweep_machine_sessions_task" in current_app.tasks


def test_machine_template_rejects_noninteger_versions_and_nonlist_intake():
    from apps.machines.template_spec import validate_spec

    for version in (True, 1.0):
        with pytest.raises(ValidationError) as error:
            validate_spec({"version": version})
        assert set(error.value.message_dict) == {"spec"}
    for fields in ({}, "", False, None):
        with pytest.raises(ValidationError):
            validate_spec({"version": 1, "intake_fields": fields})


@pytest.mark.django_db
def test_applying_template_preserves_intake_added_after_type_was_loaded():
    from apps.machines.template_apply import apply_template
    from apps.machines.template_spec import builtin_templates

    w = world()
    kind = MachineType.objects.create(makerspace=w.space, slug="custom", name="Custom")
    schema = {"version": 1, "fields": [{"key": "remarks", "label": "Notes", "type": "text"}]}
    MachineType.objects.filter(pk=kind.pk).update(intake_schema=schema)
    key = next(key for key, row in builtin_templates().items() if row["spec"].get("intake_fields"))

    apply_template(w.boss, w.space, key, machine_type=kind)
    kind.refresh_from_db()
    assert kind.intake_schema == schema


@pytest.mark.django_db
def test_machine_type_document_cannot_reuse_a_legacy_machine_document_key(monkeypatch):
    from apps.machines import storage, type_documents
    from apps.machines.models import MachineDocument

    w = world()
    key = f"machines/{w.space.pk}/legacy.pdf"
    MachineDocument.objects.create(
        machine=w.laser, doc_type=MachineDocument.DocType.MANUAL, object_key=key,
        original_filename="legacy.pdf", size_bytes=12, content_type="application/pdf",
    )
    monkeypatch.setattr(storage, "finalize_upload", lambda *_: pytest.fail("Stop before touching storage"))
    with pytest.raises(ApiValidationError) as error:
        type_documents.attach(w.boss, w.space, w.kind, object_key=key, title="Manual",
                              original_filename="legacy.pdf")
    assert (error.value.status_code, error.value.detail["object_key"].code) == (400, "invalid")


def test_booking_defaults_read_after_taking_the_tenant_lock(monkeypatch):
    from apps.machines import type_setup

    observed = []
    monkeypatch.setattr(type_setup, "lock_makerspaces", create_autospec(type_setup.lock_makerspaces, side_effect=lambda *_, **__: observed.append("locked")))

    def defaults(*_):
        assert observed == ["locked"]
        return {}

    monkeypatch.setattr(type_setup, "booking_defaults", defaults)
    with pytest.raises(ApiValidationError) as error:
        type_setup.apply_booking_defaults.__wrapped__(None, SimpleNamespace(pk=1), SimpleNamespace(pk=2))
    assert (error.value.status_code, error.value.detail["detail"].code) == (400, "invalid")


def test_supervised_use_rejects_a_restricted_previously_admitted_account(monkeypatch):
    from apps.hardware_requests import lending_privacy
    from apps.machines import supervised

    instructor = SimpleNamespace(is_active=True, access_status="active")
    session = SimpleNamespace(makerspace=object(), makerspace_id=1, closed_at=None, instructor=instructor, machine=object())
    monkeypatch.setattr(supervised, "may_instruct", lambda *_: True)  # the instructor keeps the right
    user, manager, leader = (SimpleNamespace(pk=pk, is_active=True, access_status="restricted") for pk in (1, 2, 3))
    monkeypatch.setattr(lending_privacy, "may_see_rules", lambda viewer, _: viewer is manager)
    monkeypatch.setattr(supervised, "_locked", lambda value: value)
    monkeypatch.setattr(supervised, "require_supervised", lambda _: None)
    monkeypatch.setattr(supervised, "_lead", lambda *_: None)
    monkeypatch.setattr(supervised, "require_member_account", lambda _: None)
    monkeypatch.setattr(supervised.SupervisedParticipant.objects, "filter",
                        lambda **_: SimpleNamespace(exists=lambda: True))
    with pytest.raises(ApiValidationError) as error:
        supervised.start_use.__wrapped__(session, user, actor=manager)
    assert (error.value.status_code, error.value.detail["user_id"].code) == (400, "invalid")
    with pytest.raises(lending_privacy.LendingRulesNotMet):  # decision 2408: a leader without member management
        supervised.start_use.__wrapped__(session, user, actor=leader)


def test_consumable_profile_serializer_uses_the_precomputed_usage_flag():
    from apps.machines.serializers_consumable_profiles import ConsumableDefinitionSerializer

    assert ConsumableDefinitionSerializer().get_in_use(SimpleNamespace(usage_recorded=False)) is False


@pytest.mark.django_db
def test_consumable_profile_create_fails_if_the_live_machine_module_is_off():
    from apps.machines import consumable_profile_services
    from apps.machines.models import MachineTypeConsumable
    from apps.makerspaces.models import Makerspace

    w = world()
    Makerspace.objects.filter(pk=w.space.pk).update(enabled_modules=[])
    with pytest.raises(NotFound) as error:
        consumable_profile_services.create(w.boss, w.space, w.kind, {"key": "sheet", "name": "Sheet", "unit": "sheet"})
    assert (error.value.status_code, error.value.detail["code"]) == (404, "module_disabled")
    assert not MachineTypeConsumable.objects.filter(makerspace=w.space, key="sheet").exists()


def test_member_actual_consumables_recheck_the_module_in_the_transaction(monkeypatch):
    from apps.machines import views_job_consumables, views_service_cancel
    from apps.makerspaces.guards import module_off

    row = SimpleNamespace(pk=1, makerspace_id=2, makerspace=object())
    monkeypatch.setattr(views_service_cancel, "_require_owner_session", lambda request: request.user)
    monkeypatch.setattr(views_service_cancel, "_owned", lambda *_: row)
    monkeypatch.setattr(views_job_consumables, "require_module", lambda *_: None)
    monkeypatch.setattr(views_job_consumables.transaction, "atomic", nullcontext)

    def locked(space_id, module):
        assert (space_id, module) == (2, "machine_service")
        raise module_off(module)

    monkeypatch.setattr(views_job_consumables, "require_module_locked", locked)
    request = SimpleNamespace(user=SimpleNamespace(pk=3), data=[{"key": "sheet", "quantity": "1"}])
    with pytest.raises(NotFound) as error:
        views_job_consumables.MemberJobConsumablesView().post(request, 1)
    assert (error.value.status_code, error.value.detail["code"]) == (404, "module_disabled")


def test_member_job_list_handles_numeric_lookalikes_and_out_of_range_ids(monkeypatch):
    from apps.machines import views_jobs

    class Rows(list):
        def order_by(self, *fields):
            assert fields == ("-created_at", "-pk")
            return self

        def none(self):
            return Rows()

    monkeypatch.setattr(views_jobs, "_require_owner_session", lambda request: request.user)
    monkeypatch.setattr(views_jobs, "_member_rows", lambda _: Rows([{"id": 1}]))
    monkeypatch.setattr(views_jobs, "_render", lambda rows, _, many=False: rows)
    for value, expected in (("²", [{"id": 1}]), ("9" * 6000, [])):
        request = SimpleNamespace(user=object(), query_params={"makerspace": value})
        response = views_jobs.MemberJobListView().get(request)
        assert (response.status_code, response.data, response["Cache-Control"]) == (200, expected, "no-store")


def test_job_upload_fails_if_service_was_disabled_before_staging(monkeypatch):
    from apps.machines import views_jobs
    from apps.makerspaces.guards import module_off

    monkeypatch.setattr(views_jobs, "_space", lambda _: SimpleNamespace(pk=3))
    monkeypatch.setattr(views_jobs.transaction, "atomic", nullcontext)

    def require_locked(space_id, module):
        assert (space_id, module) == (3, "machine_service")
        raise module_off(module)

    monkeypatch.setattr(views_jobs, "require_module_locked", require_locked)
    request = SimpleNamespace(user=object(), data={
        "queue_id": 12, "filename": "design.stl", "content_type": "model/stl", "kind": "model",
    })
    with pytest.raises(NotFound) as error:
        views_jobs.PublicJobUploadView().post(request, "test")
    assert (error.value.status_code, error.value.detail["code"]) == (404, "module_disabled")


def test_material_write_rechecks_catalogue_before_saving(monkeypatch):
    from apps.machines import views_materials
    from apps.makerspaces.guards import feature_off

    space = SimpleNamespace(pk=4)
    monkeypatch.setattr(views_materials, "require_module_locked", lambda *_: space)

    def require_feature(locked, feature):
        assert (locked, feature) == (space, "machines.material_catalogue")
        raise feature_off(feature)

    monkeypatch.setattr(views_materials, "require_feature", require_feature)
    serializer = SimpleNamespace(context={"space": space}, save=lambda **_: pytest.fail("Catalogue is off"))
    with pytest.raises(NotFound) as error:
        views_materials.MaterialListView.perform_create.__wrapped__(object(), serializer)
    assert (error.value.status_code, error.value.detail["code"]) == (404, "feature_disabled")


def test_supervised_picker_normalizes_nul_before_enforcing_minimum(monkeypatch):
    from apps.machines import views_supervised_people as views

    monkeypatch.setattr(views, "_session", lambda *_: SimpleNamespace(instructor_id=7, closed_at=None))
    request = SimpleNamespace(user=SimpleNamespace(pk=7), query_params={"q": "a\x00"})
    with pytest.raises(ApiValidationError) as error:
        views.SupervisedPeoplePickerView().get(request, 3)
    assert (error.value.status_code, error.value.detail["q"].code) == (400, "invalid")


def test_member_machine_document_response_is_marked_no_store(monkeypatch):
    from apps.machines import views_member_type_guide as views

    space = SimpleNamespace(pk=2)
    row = SimpleNamespace(makerspace_id=space.pk)
    monkeypatch.setattr(views, "get_object_or_404", lambda *_, **__: row)
    monkeypatch.setattr(views, "active_membership", lambda *_: SimpleNamespace(makerspace=space))
    monkeypatch.setattr(views, "require_module", lambda *_: None)
    monkeypatch.setattr(views.type_documents, "signed_url", lambda _: "https://storage.test/document")
    response = views.MemberTypeDocumentUrlView().get(SimpleNamespace(user=object()), 1)
    assert (response.status_code, response["Cache-Control"]) == (200, "no-store")


def test_session_payment_projection_rejects_a_cross_tenant_payment(monkeypatch):
    from apps.machines import views_sessions_member as views
    from apps.payments.models import Payment

    class Charges(list):
        def order_by(self, *_):
            return self

    def payment_rows(**filters):
        assert filters["subject_id__in"] == {1: 2, 3: 4}
        assert filters["makerspace_id__in"] == {2, 4}
        return Charges([SimpleNamespace(subject_id=1, makerspace_id=4), SimpleNamespace(subject_id=3, makerspace_id=4)])

    monkeypatch.setattr(Payment.objects, "filter", payment_rows)
    monkeypatch.setattr(views, "MemberSessionSerializer", lambda *_, context=None, **__: SimpleNamespace(data=context))
    rows = [SimpleNamespace(pk=1, makerspace_id=2, billable=True, ended_at=True),
            SimpleNamespace(pk=3, makerspace_id=4, billable=True, ended_at=True)]
    assert set(views._render(rows, many=True)["payments"]) == {3}


@pytest.mark.django_db
def test_uncollected_job_keeps_its_maintenance_hours_and_job_count():
    from apps.machines.job_policy import UNCOLLECTED_AFTER_DAYS
    from apps.machines.models import MachineServiceRequest, ServiceQueue
    from apps.machines.service_reports import build_machine_service_report, report_sections
    from apps.machines.service_workflow_collect import mark_uncollected
    from apps.maintenance import meters
    from apps.maintenance.models import MaintenanceSchedule

    w = world()
    now = timezone.now()
    queue = ServiceQueue.objects.create(makerspace=w.space, machine_type=w.kind, name="Queue")
    job = MachineServiceRequest.objects.create(
        makerspace=w.space, queue=queue, assigned_machine=w.laser, requester=w.member, title="Done",
        status=MachineServiceRequest.Status.COMPLETED, completed_at=now, actual_minutes=90,
    )
    schedule = MaintenanceSchedule.objects.create(
        machine=w.laser, trigger="usage", usage_hours=1, description="Clean",
        interval_days=7, next_due=now.date(), meter_started_at=now - timedelta(days=1),
    )
    before = meters.readings(schedule)
    job = mark_uncollected(job, w.boss, now=now + timedelta(days=UNCOLLECTED_AFTER_DAYS))
    assert job.status == MachineServiceRequest.Status.UNCOLLECTED
    assert before == meters.readings(schedule) == {"hours": Decimal("1.5"), "jobs": 1}
    machine_stats = report_sections(build_machine_service_report(w.space.pk))["machines"]
    assert [(row["machine_id"], row["completed_count"], row["completed_hours"]) for row in machine_stats] == [
        (w.laser.pk, 1, 1.5),
    ]


@pytest.mark.django_db
def test_staff_cannot_mark_job_uncollected_without_a_completion_time():
    from django.urls import reverse

    from apps.machines.models import MachineServiceRequest, ServiceQueue
    from tests.return_helpers import authenticated_client

    w = world()
    queue = ServiceQueue.objects.create(makerspace=w.space, machine_type=w.kind, name="Queue")
    job = MachineServiceRequest.objects.create(
        makerspace=w.space, queue=queue, assigned_machine=w.laser, requester=w.member, title="Legacy run",
        status=MachineServiceRequest.Status.COMPLETED,
    )
    response = authenticated_client(w.boss).post(reverse("admin-machine-job-uncollected", args=[job.pk]))
    assert (response.status_code, response.data["code"]) == (409, "service_invalid_transition")
    job.refresh_from_db()
    assert job.status == MachineServiceRequest.Status.COMPLETED
    assert job.uncollected_at is None


@pytest.mark.django_db
def test_incident_notice_rechecks_recipient_area_and_action_retry_keeps_original_time():
    from apps.audit.models import AuditLog
    from apps.maintenance.incidents import notify, services
    from tests.maintenance.test_incident_register_l3a import _world

    w = _world("lineaudit-incident")
    other = services.report(w.member, w.space, title="Other area")
    delivery = SimpleNamespace(
        makerspace=w.space, makerspace_id=w.space.pk, recipient=w.machines_mgr, recipient_id=w.machines_mgr.pk,
        source_id=other.pk, event=notify.EVENT, audience="staff", revision=notify._version(other),
    )
    assert notify.eligible(delivery) is False
    delivery.recipient, delivery.recipient_id = w.head, w.head.pk
    assert notify.eligible(delivery) is True
    action = services.add_action(w.head, other, description="Review")
    old = services.set_action_done(w.head, action, done=True)
    assert services.set_action_done(w.head, old, done=True).done_at == old.done_at
    assert AuditLog.objects.filter(action="incident.action_done", target_id=str(old.pk)).count() == 1


def test_maintenance_currency_and_due_time_keep_typed_errors():
    from datetime import datetime, timezone as datetime_timezone

    from apps.maintenance import ledger, recurrence

    with pytest.raises(ApiValidationError) as currency:
        ledger.clean_currency(None, "éur")
    assert (currency.value.status_code, currency.value.detail["cost_currency"].code) == (400, "invalid")
    space = SimpleNamespace(timezone="Pacific/Kiritimati")
    schedule = SimpleNamespace(machine=SimpleNamespace(makerspace=space))
    with pytest.raises(ApiValidationError) as due:
        recurrence.next_due_after_completion(schedule, datetime.max.replace(tzinfo=datetime_timezone.utc))
    assert (due.value.status_code, due.value.detail["interval_days"].code) == (400, "invalid")


def test_repair_dispatch_rejects_non_string_channels_and_sends_each_channel_once(monkeypatch):
    from apps.maintenance.repairs import dispatch

    with pytest.raises(ApiValidationError) as error:
        dispatch.dispatch(None, None, contact_ids=[1], channel_names=[{"sms": True}])
    assert (error.value.status_code, error.value.detail["channels"].code) == (400, "invalid")
    contact = SimpleNamespace(email="", person=None, phone="+123", sms_opted_in_at=True)
    assert dispatch._plan([contact], ["sms", "sms"]) == [(contact, ["sms"])]


def test_technician_email_outbox_does_not_claim_pending_delivery(monkeypatch):
    from apps.integrations import dispatch
    from apps.integrations.models_email import EmailLog
    from apps.maintenance.repairs import channels

    monkeypatch.setattr(dispatch, "dispatch_email", lambda **_: SimpleNamespace(pk=2, status="pending", Status=EmailLog.Status))
    contact = SimpleNamespace(email="contractor@example.test", person_id=None)
    outcome = channels._email(object(), contact, "Repair", "Text")
    assert (outcome.delivered, outcome.queued, outcome.failure_code, outcome.message_id) == (False, True, "", "email:2")


def test_technician_consent_replay_does_not_rewrite_the_original_grant(monkeypatch):
    from apps.maintenance.repairs import optin

    first = timezone.now()
    contact = SimpleNamespace(phone="+123", channels=["email", "sms"], sms_opted_in_at=first)
    monkeypatch.setattr(optin, "contact_for_token", lambda *_, **__: contact)
    monkeypatch.setattr(optin.audit, "record", lambda *_, **__: pytest.fail("Consent did not change"))
    assert optin.accept.__wrapped__("proof", ["sms", "sms"]).sms_opted_in_at == first
    with pytest.raises(ApiValidationError) as error:
        optin.accept.__wrapped__("proof", [{"sms": True}])
    assert (error.value.status_code, error.value.detail["channels"].code) == (400, "invalid")


def test_repair_photo_attach_refuses_a_foreign_key_before_quota(monkeypatch):
    from apps.core import lock_order
    from apps.maintenance.repairs import photos

    monkeypatch.setattr(lock_order, "lock_makerspace", create_autospec(lock_order.lock_makerspace, side_effect=lambda *_, **__: SimpleNamespace(pk=2)))
    with pytest.raises(ApiValidationError) as error:
        photos.attach(SimpleNamespace(makerspace_id=2), [("repairs/3/upload.jpg", 10, "image/jpeg")], "work", None)
    assert (error.value.status_code, error.value.detail["photos"].code) == (400, "invalid")
    with pytest.raises(ApiValidationError) as malformed:
        photos.validate(SimpleNamespace(pk=2), {}, "user:9")
    assert (malformed.value.status_code, malformed.value.detail["photos"].code) == (400, "invalid")


def test_repair_serializer_bounds_and_directory_consent():
    from apps.core.ascii_int import MAX_BIGINT
    from apps.maintenance.repairs.serializers_actions import IssueOpenSerializer, RepairQuoteSerializer
    from apps.maintenance.repairs.serializers_contacts import TechnicianContactSerializer

    subject = IssueOpenSerializer(data={"subject_type": "machine", "subject_id": MAX_BIGINT + 1, "title": "Repair"})
    with pytest.raises(ApiValidationError) as overflow:
        subject.is_valid(raise_exception=True)
    assert (overflow.value.status_code, overflow.value.detail["subject_id"][0].code) == (400, "max_value")
    quote = RepairQuoteSerializer(data={"amount": "25", "currency": "éur"})
    with pytest.raises(ApiValidationError) as currency:
        quote.is_valid(raise_exception=True)
    assert (currency.value.status_code, currency.value.detail["currency"][0].code) == (400, "invalid")

    contact = SimpleNamespace(email="", person=None, phone="", telegram_opted_in_at=None,
                              whatsapp_opted_in_at=True, sms_opted_in_at=True)
    assert TechnicianContactSerializer().get_consent(contact) == dict.fromkeys(("email", "telegram", "whatsapp", "sms"), False)


def test_room_outage_notice_has_local_time_and_follows_booking_capability(monkeypatch):
    from datetime import datetime, timezone as datetime_timezone

    from apps.maintenance.repairs import room_outage_notices as notices

    space = SimpleNamespace(timezone="Asia/Kolkata")
    outage = SimpleNamespace(makerspace=space, expected_back_at=datetime(2026, 1, 1, 23, 30, tzinfo=datetime_timezone.utc))
    assert "2026-01-02 05:00" in notices._back(outage)
    monkeypatch.setattr(notices, "is_servable", lambda _: True)
    monkeypatch.setattr(notices, "module_enabled", lambda _, key: key == "bookings")
    monkeypatch.setattr(notices, "feature_enabled", lambda _, key: key != "bookings.room_maintenance")
    assert notices._on(space) is False


def test_stock_picker_never_offers_archived_or_asset_tracked_products(monkeypatch):
    from apps.inventory.models import InventoryProduct, TrackingMode
    from apps.machines import views_consumable_stock as views

    class Items(list):
        def order_by(self, *fields):
            assert fields == ("name", "id")
            return self

    def stock_filter(**fields):
        assert fields == {"name__icontains": "sheet", "is_archived": False, "tracking_mode": TrackingMode.QUANTITY}
        return Items([SimpleNamespace(pk=4, name="Sheets")])

    space, kind = SimpleNamespace(pk=1), object()
    monkeypatch.setattr(views.profiles, "space_and_type", lambda *_, **__: (space, kind))
    monkeypatch.setattr(views.profiles, "pools_for", lambda *_: SimpleNamespace(order_by=lambda *_: []))
    monkeypatch.setattr(views.rbac, "can", lambda *_: True)
    monkeypatch.setattr(views.rbac, "scope_verified_tenant", lambda *_, **_more: SimpleNamespace(filter=stock_filter))
    monkeypatch.setattr(InventoryProduct.objects, "all", lambda: None)
    request = SimpleNamespace(user=object(), query_params={"q": " sheet "})
    response = views.TypeConsumableStockOptionsView().get(request, 1, 2)
    assert (response.status_code, response.data) == (200, {"pools": [], "products": [{"id": 4, "name": "Sheets"}]})


@pytest.mark.django_db
def test_profile_draw_audits_shortfall_for_unavailable_stock_link(monkeypatch):
    from apps.inventory import availability
    from apps.machines import consumable_stock, service_metering
    from tests.return_helpers import make_product

    w, other = world(), world("stock-other")
    foreign_product = make_product(other.space)
    archived_product = make_product(w.space, is_archived=True)
    wrong_type_pool = MachineConsumablePool.objects.create(
        makerspace=w.space, machine_type=w.other, material="Stock", initial_grams=10, remaining_grams=10,
    )
    job = SimpleNamespace(pk=1, makerspace_id=w.space.pk, run_consumable_pool_id=None)
    shortages = []
    monkeypatch.setattr(consumable_stock, "_short", lambda *args: shortages.append(args))

    def unexpected_draw(*_, **__):
        raise AssertionError("Unavailable stock reached the quantity ledger")

    monkeypatch.setattr(availability, "consume_available", unexpected_draw)
    monkeypatch.setattr(service_metering, "_apply", unexpected_draw)
    for product in (foreign_product, archived_product):
        definition = SimpleNamespace(pk=1, name="Sheets", unit="piece", consumable_pool_id=None, product_id=product.pk)
        assert consumable_stock.draw(job, w.boss, definition, Decimal("2")) is None
        assert shortages[-1] == (w.boss, job, definition, Decimal("2"))
    definition = SimpleNamespace(pk=2, name="Material", unit="g", machine_type_id=w.kind.pk,
                                 consumable_pool_id=wrong_type_pool.pk, product_id=None)
    assert consumable_stock.draw(job, w.boss, definition, Decimal("2")) is None
    assert shortages[-1] == (w.boss, job, definition, Decimal("2"))
    assert len(shortages) == 3


@pytest.mark.django_db
def test_dual_role_reporter_cannot_link_someone_elses_loan_on_member_route():
    from rest_framework.exceptions import PermissionDenied

    from apps.maintenance.incidents import services
    from apps.makerspaces.models import MakerspaceMembership, MakerspaceRole
    from tests.maintenance.l16_helpers import loan, switch
    from tests.maintenance.l16_helpers import world as repair_world

    w = repair_world("incident-own")
    switch(w.space, on=("safety.incidents",))
    borrowed, _ = loan(w)
    reporter = w.im
    member_role = MakerspaceRole.objects.get(makerspace=w.space, slug="member")
    MakerspaceMembership.objects.get_or_create(
        makerspace=w.space, user=reporter, defaults={"role": MakerspaceMembership.Role.CUSTOM, "assigned_role": member_role},
    )
    assert services.can_record(reporter, w.space)
    with pytest.raises(PermissionDenied) as error:
        services.report(reporter, w.space, title="Incident", loan=borrowed, as_member=True)
    assert (error.value.status_code, error.value.detail.code) == (403, "permission_denied")


@pytest.mark.django_db
def test_repair_reports_do_not_include_machines_where_the_manager_only_operates():
    from apps.makerspaces.models import MakerspaceMembership, MakerspaceRole
    from apps.maintenance.models import IssueReport, WorkOrder
    from apps.maintenance.repairs import authority, report_scope

    w = world()
    actor = machine_manager(w, w.kind)
    member_role = MakerspaceRole.objects.get(makerspace=w.space, slug="member")
    MakerspaceMembership.objects.get_or_create(
        makerspace=w.space, user=actor, defaults={"role": MakerspaceMembership.Role.CUSTOM, "assigned_role": member_role},
    )
    MachineOperator.objects.create(machine=w.mill, user=actor, access_level=MachineOperator.AccessLevel.OPERATE)
    assert access.can_operate_machine(actor, w.mill) and not access.can_manage_machine(actor, w.mill)
    w.space.enabled_features = sorted(set(w.space.enabled_features) | {
        "machines.issue_reporting", "machines.repairs", "machines.maintenance",
    })
    w.space.save(update_fields=["enabled_features"])
    own = WorkOrder.objects.create(makerspace=w.space, subject_type="machine", machine=w.laser, title="Managed")
    WorkOrder.objects.create(makerspace=w.space, subject_type="machine", machine=w.mill, title="Operate only")
    issue = IssueReport.objects.create(makerspace=w.space, area="machines", subject_type="machine", machine=w.laser,
                                       source=IssueReport.Source.STAFF, title="Managed", work_order=own)
    IssueReport.objects.create(makerspace=w.space, area="machines", subject_type="machine", machine=w.mill,
                               source=IssueReport.Source.STAFF, title="Operate only")

    assert list(report_scope.visible_work_orders(actor, w.space)) == [own]
    assert list(authority.visible_issues(actor, w.space)) == [issue]
