from decimal import Decimal
from urllib.parse import parse_qs, urlsplit

import boto3
import pytest
from botocore.config import Config
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.machines import service_storage, services
from apps.machines.models import (
    Machine, MachineConsumableAdjustment, MachineConsumablePool, MachineServiceRequest,
    MachineType, MakerspaceMachineTypePolicy, MembershipMachineScope, MembershipMachineTypeScope,
    ServiceRequestFile,
)
from apps.machines.serializers_machines import MachineSerializer
from apps.machines.service_errors import MachineRetired
from apps.machines.service_workflow import accept
from apps.makerspaces.models import MakerspaceMembership
from apps.payments.models import Payment
from tests.fixed_roles.helpers import assign_builtin_roles
from tests.machines.eta_helpers import job, running, world
from tests.machines.session_helpers import check_in
from tests.machines.test_job_intake import ACK, admitted, storage, upload  # noqa: F401 - fixture
from tests.payments.test_machine_payments import payment_for
from tests.return_helpers import authenticated_client, make_member
from tests.test_machine_service_api import action_url, list_url


pytestmark = pytest.mark.django_db
Status = MachineServiceRequest.Status


def _refused(response, status, code):
    assert (response.status_code, response.data.get("code")) == (status, code), response.data


def _staff(w, *, machine=None, kind=None):
    user = make_member(f"{w.space.slug}-{'one' if machine else 'type'}", w.space, "machine_manager")
    membership = MakerspaceMembership.staff_tracks.get(user=user, makerspace=w.space)
    if machine is not None:
        MembershipMachineScope.objects.create(membership=membership, machine=machine)
    else:
        MembershipMachineTypeScope.objects.create(membership=membership, machine_type=kind)
    return authenticated_client(user)


def _pool(w, **kwargs):
    return MachineConsumablePool.objects.create(
        makerspace=w.space, material="Blanks", initial_grams=50, remaining_grams=25, **kwargs,
    )


def _pool_locks(queries):
    return [query for query in queries if MachineConsumablePool._meta.db_table in query["sql"]
            and "FOR UPDATE" in query["sql"]]


def _attached(row, filename, content_type, *, legacy=False):
    return ServiceRequestFile.objects.create(
        makerspace=row.makerspace, machine_id=row.bucket.machine_id if row.bucket_id else None,
        service_request=row, queue=row.queue, owner_user_id=row.requester_id, kind="model",
        original_filename=filename, content_type=content_type, object_key=f"private/job-{row.pk}-model",
        size_bytes=20, attached_at=row.created_at, file_policy_name="documents" if legacy else "maker_formats",
    )


@pytest.mark.parametrize(("name", "mime", "ext", "legacy"), [
    ("Bracket v2.STL", "model/stl", "stl", False),
    ("Bracket.3MF", "model/3mf", "3mf", False),
    ("Pattern.SVG", "image/svg+xml", "svg", False),
    ("Bracket.STL", "application/octet-stream", "stl", True),
    ("", "application/xml", "bin", True),
])
def test_job_attachment_url_signs_a_filename_without_changing_the_key(monkeypatch, name, mime, ext, legacy):
    w = world("fx-g-download")
    row = job(w, target=w.machines[0])
    file = _attached(row, name, mime, legacy=legacy)
    signer = boto3.client(
        "s3", region_name="us-east-1", endpoint_url="https://storage.example",
        aws_access_key_id="signer", aws_secret_access_key="test-signing-key",
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )
    monkeypatch.setattr(service_storage, "_public_client", lambda: signer)

    response = authenticated_client(w.staff).get(reverse("admin-machine-service-file-url", args=[file.pk]))

    assert response.status_code == 200, response.data
    url = urlsplit(response.data["url"])
    assert url.path.endswith(f"/{file.object_key}")
    signed = parse_qs(url.query)
    assert signed["X-Amz-Signature"]
    assert signed["response-content-disposition"] == [f'attachment; filename="job-{row.pk}-file-{file.pk}.{ext}"']
    assert signed["response-content-type"] == ["application/octet-stream"]


@pytest.mark.parametrize("staff_intake", [False, True])
def test_busy_machine_accepts_pending_work_but_cannot_start_it(staff_intake):
    w = world("fx-g-busy")
    member = admitted(w, "busy-member")
    machine = w.machines[0]
    active = running(w, machine, 20, started_ago=5)
    staff = authenticated_client(w.staff)
    if staff_intake:
        client, url = staff, list_url(w.space)
        extra = {"requester_id": member.pk}
    else:
        client = authenticated_client(member)
        url = reverse("public-machine-service-request-submit", kwargs={"makerspace_slug": w.space.slug})
        extra = {}
    response = client.post(url, {"machine_id": machine.pk, "title": "Waiting job", **extra}, format="json")
    assert (response.status_code, response.data.get("status")) == (201, Status.PENDING), response.data
    row = MachineServiceRequest.objects.get(makerspace=w.space, title="Waiting job")
    assert row.bucket.machine_id == machine.pk
    listed = staff.get(list_url(w.space))
    assert listed.status_code == 200
    assert {item["id"] for item in listed.data["results"]} == {active.pk, row.pk}

    assert staff.post(action_url(row, "accept"), {}, format="json").status_code == 200
    _refused(staff.post(action_url(row, "start"), {"machine_id": machine.pk}, format="json"),
             409, "service_machine_unavailable")
    row.refresh_from_db()
    machine.refresh_from_db()
    assert (row.status, machine.status) == (Status.ACCEPTED, Machine.Status.RUNNING)
    unavailable = w.machines[1]
    for status in (Machine.Status.OFFLINE, Machine.Status.MAINTENANCE):
        unavailable = services.set_status(unavailable, w.staff, status)
        refused = client.post(url, {"machine_id": unavailable.pk, "title": "Unavailable", **extra}, format="json")
        _refused(refused, 409, "service_machine_unavailable")
    assert MachineServiceRequest.objects.filter(makerspace=w.space).count() == 2
    assert staff.post(action_url(active, "complete"), {"actual_minutes": 20}, format="json").status_code == 200
    started = staff.post(action_url(row, "start"), {"machine_id": machine.pk}, format="json")
    assert (started.status_code, started.data.get("status")) == (200, Status.IN_PROGRESS)


def test_bucket_job_cannot_start_on_another_machine_type():
    w = world("fx-g-type")
    intake, sibling = w.machines
    other_type = MachineType.objects.create(makerspace=w.space, slug="mill", name="Mill")
    wrong_machine = Machine.objects.create(makerspace=w.space, machine_type=other_type, name="Mill A")
    row = accept(job(w, target=intake), w.staff)
    client = authenticated_client(w.staff)

    refused = client.post(action_url(row, "start"), {"machine_id": wrong_machine.pk}, format="json")
    _refused(refused, 400, "machine_type_mismatch")
    row.refresh_from_db()
    wrong_machine.refresh_from_db()
    assert (row.status, row.assigned_machine_id, wrong_machine.status) == (Status.ACCEPTED, intake.pk, Machine.Status.IDLE)
    response = client.post(action_url(row, "start"), {"machine_id": sibling.pk}, format="json")
    assert (response.status_code, response.data.get("status")) == (200, Status.IN_PROGRESS)


@pytest.mark.parametrize("pool_case", ["missing", "foreign", "incompatible"])
def test_start_refuses_an_invalid_pool_then_reserves_a_valid_pool_once(pool_case):
    w = world("fx-g-bad-pool")
    machine, sibling = w.machines
    pool = None
    if pool_case == "foreign":
        pool = _pool(world("fx-g-foreign"))
    elif pool_case == "incompatible":
        pool = _pool(w, machine=sibling)
    row = accept(job(w), w.staff)
    client = authenticated_client(w.staff)
    response = client.post(action_url(row, "start"), {
        "machine_id": machine.pk, "consumable_pool_id": pool.pk if pool else 999999999, "planned_grams": "12.50",
    }, format="json")
    _refused(response, 400, "invalid_consumable_pool")
    assert "consumable_pool" in response.data
    row.refresh_from_db()
    machine.refresh_from_db()
    assert (row.status, row.assigned_machine_id, row.run_consumable_pool_id) == (Status.ACCEPTED, None, None)
    assert machine.status == Machine.Status.IDLE
    assert not MachineConsumableAdjustment.objects.filter(service_request=row).exists()
    assert not AuditLog.objects.filter(makerspace=w.space, action="machine_service.started").exists()
    if pool is not None:
        pool.refresh_from_db()
        assert pool.remaining_grams == Decimal("25.00")

    pool = _pool(w, machine_type=w.kind)
    payload = {"machine_id": machine.pk, "consumable_pool_id": pool.pk, "planned_grams": "12.50"}
    response = client.post(action_url(row, "start"), payload, format="json")
    assert (response.status_code, response.data.get("status")) == (200, Status.IN_PROGRESS)
    _refused(client.post(action_url(row, "start"), payload, format="json"), 409, "service_invalid_transition")
    row.refresh_from_db()
    pool.refresh_from_db()
    assert (row.run_consumable_pool_id, row.reserved_grams, pool.remaining_grams) == (
        pool.pk, Decimal("12.50"), Decimal("12.50"),
    )
    assert MachineConsumableAdjustment.objects.get(service_request=row).quantity_delta == Decimal("-12.50")
    assert AuditLog.objects.filter(makerspace=w.space, action="machine_service.started").count() == 1


@pytest.mark.parametrize("manual_status", [Machine.Status.IDLE, Machine.Status.MAINTENANCE])
def test_running_job_blocks_manual_status_and_retirement_until_completion(manual_status):
    w = world("fx-g-run-guard")
    machine = w.machines[0]
    row = running(w, machine, 20, started_ago=5)
    client = authenticated_client(w.staff)
    status_url = reverse("admin-machine-set-status", args=[machine.pk])
    retire_url = reverse("admin-machine-retire", args=[machine.pk])

    _refused(client.post(status_url, {"status": manual_status}, format="json"), 400, "machine_job_in_progress")
    retired = client.post(retire_url, {}, format="json")
    _refused(retired, 409, "machine_has_live_work")
    assert retired.data["service_request_ids"] == [row.pk]
    machine.refresh_from_db()
    assert (machine.status, machine.is_active) == (Machine.Status.RUNNING, True)
    assert client.post(action_url(row, "complete"), {"actual_minutes": 20}, format="json").status_code == 200
    assert client.post(status_url, {"status": manual_status}, format="json").status_code == 200
    assert client.post(retire_url, {}, format="json").status_code == 200
    machine.refresh_from_db()
    assert (machine.status, machine.is_active) == (Machine.Status.OFFLINE, False)


def test_assignment_revokes_intake_scope_for_job_actions_files_and_payment(monkeypatch):
    w = world("fx-g-reassignment")
    intake, assigned = w.machines
    intake_staff = _staff(w, machine=intake)
    manager = authenticated_client(w.staff)
    row = accept(job(w, target=intake), w.staff)
    payment = payment_for(row, w.staff)
    file = _attached(row, "pattern.svg", "image/svg+xml")
    file_url = reverse("admin-machine-service-file-url", args=[file.pk])
    waive_url = reverse("admin-machine-service-payment-waive", args=[payment.pk])
    monkeypatch.setattr(service_storage, "presigned_get_url", lambda *args: "https://storage.example/download")
    assert intake_staff.get(action_url(row, "detail")).status_code == 200
    assert intake_staff.get(file_url).status_code == 200

    response = manager.post(reverse("admin-machine-job-assign", args=[row.pk]), {"machine_id": assigned.pk}, format="json")
    assert response.status_code == 200, response.data
    _refused(intake_staff.get(file_url), 404, "not_found")
    response = manager.post(action_url(row, "start"), {}, format="json")
    assert (response.status_code, response.data.get("status")) == (200, Status.IN_PROGRESS)
    listed = intake_staff.get(list_url(w.space))
    assert (listed.status_code, listed.data["results"]) == (200, [])
    _refused(intake_staff.get(action_url(row, "detail")), 404, "not_found")
    _refused(intake_staff.get(file_url), 404, "not_found")
    _refused(intake_staff.post(action_url(row, "complete"), {"actual_minutes": 5}, format="json"), 404, "not_found")
    _refused(intake_staff.post(waive_url, {}, format="json"), 404, "not_found")
    assert manager.get(file_url).status_code == 200
    payment.refresh_from_db()
    assert payment.status == Payment.Status.PENDING


def test_single_machine_scope_reads_but_cannot_edit_type_pool():
    w = world("fx-g-type-pool")
    machine = w.machines[0]
    single = _staff(w, machine=machine)
    typed = _staff(w, kind=w.kind)
    pool, own = _pool(w, machine_type=w.kind), _pool(w, machine=machine)
    detail = reverse("admin-machine-service-printer-pool-detail", args=[pool.pk])
    adjustments = reverse("admin-machine-service-printer-pool-adjustments", args=[pool.pk])
    create = reverse("admin-machine-service-printer-pools", args=[w.space.pk])
    correction = {"quantity_delta": "2.00", "reason": "Stocktake"}
    body = {"machine_type_id": w.kind.pk, "material": "Spare blanks", "quantity": "10"}

    assert single.get(detail).status_code == 200
    _refused(single.patch(detail, {"is_public": False}, format="json"), 403, "permission_denied")
    _refused(single.post(adjustments, correction, format="json"), 403, "permission_denied")
    _refused(single.post(create, body, format="json"), 403, "permission_denied")
    pool.refresh_from_db()
    assert (pool.remaining_grams, pool.is_public) == (Decimal("25"), True)
    assert not MachineConsumablePool.objects.filter(makerspace=w.space, material="Spare blanks").exists()
    assert single.post(reverse("admin-machine-service-printer-pool-adjustments", args=[own.pk]),
                       correction, format="json").status_code == 200
    assert typed.patch(detail, {"is_public": False}, format="json").status_code == 200
    assert typed.post(adjustments, correction, format="json").status_code == 200
    assert typed.post(create, body, format="json").status_code == 201


@pytest.mark.parametrize(("blocker", "code"), [
    ("type-pool", "machine_type_pool_unit_conflict"),
    ("machine-pool", "machine_type_pool_unit_conflict"),
    ("job", "machine_type_jobs_in_flight"),
    ("reservation", "machine_type_jobs_in_flight"),
])
def test_custom_type_metering_change_is_blocked_but_rename_takes_no_pool_lock(blocker, code):
    w = world("fx-g-metering")
    config = {"metering_unit": "count", "requires_booking": False}
    w.kind.capability_config = config
    w.kind.save(update_fields=["capability_config"])
    if blocker == "type-pool":
        _pool(w, machine_type=w.kind, unit="count")
    elif blocker == "machine-pool":
        _pool(w, machine=w.machines[0], unit="count")
    elif blocker == "job":
        running(w, w.machines[0], 20, started_ago=1)
    else:
        row = accept(job(w), w.staff)
        MachineServiceRequest.objects.filter(pk=row.pk).update(reserved_quantity=1)
    client = authenticated_client(w.staff)
    url = reverse("admin-machine-type-detail", args=[w.space.pk, w.kind.pk])

    with CaptureQueriesContext(connection) as queries:
        rejected = client.patch(url, {"capability_config": {**config, "metering_unit": "length"}}, format="json")
    _refused(rejected, 400, code)
    assert len(_pool_locks(queries)) == 1
    with CaptureQueriesContext(connection) as queries:
        renamed = client.patch(url, {"name": "Renamed machine type"}, format="json")
    assert renamed.status_code == 200
    assert _pool_locks(queries) == []
    w.kind.refresh_from_db()
    assert (w.kind.name, w.kind.capability_config) == ("Renamed machine type", config)


def test_a_permitted_metering_unit_change_still_locks_the_types_pools():
    w = world("fx-g-metering-compatible")
    w.kind.capability_config = {"metering_unit": "count", "requires_booking": False}
    w.kind.save(update_fields=["capability_config"])
    _pool(w, machine_type=w.kind, unit="millimeters")
    url = reverse("admin-machine-type-detail", args=[w.space.pk, w.kind.pk])
    with CaptureQueriesContext(connection) as queries:
        response = authenticated_client(w.staff).patch(
            url, {"capability_config": {"metering_unit": "length", "requires_booking": False}}, format="json",
        )
    assert response.status_code == 200, response.data
    assert len(_pool_locks(queries)) == 1
    w.kind.refresh_from_db()
    assert w.kind.capability_config["metering_unit"] == "length"


def test_stale_machine_serializer_keeps_a_new_status_and_ignores_status_fields():
    w = world("fx-g-stale-status")
    machine = w.machines[0]
    serializer = MachineSerializer(machine, data={"name": "New name", "status": "idle", "is_active": False}, partial=True)
    serializer.is_valid(raise_exception=True)
    services.set_status(machine, w.staff, Machine.Status.MAINTENANCE)
    saved = serializer.save()
    machine.refresh_from_db()
    assert (saved.name, saved.status, saved.is_active) == (machine.name, machine.status, machine.is_active)
    assert (machine.name, machine.status, machine.is_active) == ("New name", Machine.Status.MAINTENANCE, True)


def test_stale_machine_serializer_cannot_undo_retirement():
    w = world("fx-g-stale-retire")
    machine = w.machines[0]
    serializer = MachineSerializer(machine, data={"name": "Stale change"}, partial=True)
    serializer.is_valid(raise_exception=True)
    services.retire_machine(machine, w.staff)
    with pytest.raises(MachineRetired) as refused:
        serializer.save()
    assert (refused.value.status_code, refused.value.detail["code"]) == (409, "machine_retired")
    machine.refresh_from_db()
    assert (machine.name, machine.status, machine.is_active) == ("Laser cutter A", Machine.Status.OFFLINE, False)


def test_submit_key_replays_past_open_job_limit_and_conflicts_for_a_changed_payload(storage):
    w = world("fx-g-submit-key")
    member = admitted(w, "key-member")
    client = authenticated_client(member)
    MakerspaceMachineTypePolicy.objects.create(makerspace=w.space, machine_type=w.kind, max_open_jobs=1)
    staged = upload(client, w)
    assert staged.status_code == 201
    file_id = staged.data["file_id"]
    url = reverse("public-machine-job-submit", kwargs={"makerspace_slug": w.space.slug})
    body = {"queue_id": w.queue.pk, "title": "Coasters", "file_ids": [file_id], "acknowledgements": ACK}
    options = {"format": "json", "HTTP_IDEMPOTENCY_KEY": "client-key-1"}

    created = client.post(url, body, **options)
    assert (created.status_code, created.data.get("status")) == (201, Status.PENDING)
    replayed = client.post(url, body, **options)
    assert (replayed.status_code, replayed.data) == (201, created.data)
    _refused(client.post(url, {**body, "title": "Brackets"}, **options), 409, "idempotency_key_reused")
    assert MachineServiceRequest.objects.filter(makerspace=w.space, member=member).count() == 1
    assert ServiceRequestFile.objects.get(pk=file_id).service_request_id == created.data["id"]
    assert AuditLog.objects.filter(makerspace=w.space, action="machine_service.submitted").count() == 1


def test_submit_key_is_partitioned_by_member_and_makerspace(storage):
    first, second = world("fx-g-key-first"), world("fx-g-key-second")
    member = admitted(first, "scoped-member")
    different = admitted(first, "different-member")
    other_member = admitted(second, "other-member")
    check_in(second.space, assign_builtin_roles(member, second.space, "member"))

    ids = []
    for w, user in ((first, member), (first, different), (second, member), (second, other_member)):
        client = authenticated_client(user)
        uploaded = upload(client, w)
        assert uploaded.status_code == 201
        url = reverse("public-machine-job-submit", kwargs={"makerspace_slug": w.space.slug})
        body = {"queue_id": w.queue.pk, "title": "Another job", "file_ids": [uploaded.data["file_id"]], "acknowledgements": ACK}
        options = {"format": "json", "HTTP_IDEMPOTENCY_KEY": "same-client-key"}
        response = client.post(url, body, **options)
        assert (response.status_code, response.data.get("status")) == (201, Status.PENDING), response.data
        replayed = client.post(url, body, **options)
        assert (replayed.status_code, replayed.data) == (201, response.data)
        ids.append(response.data["id"])
    assert len(set(ids)) == len(ids)


@pytest.mark.parametrize("printer", [False, True])
def test_member_compatibility_intake_replays_the_same_key(printer):
    w = world("fx-g-compat-key", printing=printer)
    client = authenticated_client(admitted(w, "compat-key-member"))
    route = "public-printer-service-request" if printer else "public-machine-service-request-submit"
    url = reverse(route, kwargs={"makerspace_slug": w.space.slug})
    selector = {"queue_id": w.queue.pk} if printer else {"machine_id": w.machines[0].pk}
    body = {"title": "Coasters", **selector}
    options = {"format": "json", "HTTP_IDEMPOTENCY_KEY": "legacy-client-key"}

    created = client.post(url, body, **options)
    assert (created.status_code, created.data.get("status")) == (201, Status.PENDING), created.data
    replayed = client.post(url, body, **options)
    assert (replayed.status_code, replayed.data) == (201, created.data)
    _refused(client.post(url, {**body, "title": "Brackets"}, **options), 409, "idempotency_key_reused")
    assert MachineServiceRequest.objects.filter(makerspace=w.space).count() == 1
