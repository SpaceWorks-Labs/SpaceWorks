"""Keyed public loan and machine intake keep one submission and its effects."""
from unittest.mock import Mock

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.encryption.services import get_or_create_active_dek
from apps.hardware_requests.models import HardwareRequest
from apps.machines import job_intake
from apps.machines.models import MachineServiceRequest, MachineType, ServiceRequestFile
from apps.machines.service_storage import ServiceObjectValidationResult
from tests.census.adapters.d02_http import request
from tests.census.adapters.d02_replay import world_for
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.census.inventory_census_D07 import answer
from tests.encryption.conftest import enabled_encryption
from tests.machines.member_support_cx11b_g2 import member_world
from tests.modules.switch_matrix_helpers import live_space
from tests.rbac_f6_helpers import community_member
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract, pytest.mark.area_audit]
CASES = (
    "apps.hardware_requests.public_request_views.RequestSubmitView:POST",
    "apps.machines.views_jobs.PublicJobSubmitView:POST",
    "apps.machines.views_public_printer_service.PublicPrinterRequestView:POST",
    "apps.machines.views_public_service.PublicMachineServiceSubmitView:POST",
)
JOB = "public-machine-job-submit"
PRINTER = "public-printer-service-request"
MACHINE = "public-machine-service-request-submit"


@pytest.mark.parametrize("transport", ["browser", "native"])
@enabled_encryption()
def test_public_loan_replay_keeps_one_request_and_refuses_changed_quantity(transport):
    space = live_space("d02-public-loan", {"public_inventory", "request_workflow", "member_accounts"})
    get_or_create_active_dek(space.pk)
    member = community_member(space).user
    product = make_product(space)
    world = world_for(space, member, product=product)
    submit = request(world, reverse("hardware_requests:request-submit", args=[space.slug]), transport=transport,
                     values={"requested_for": "Workshop tools", "items": [{"product_id": product.pk, "quantity": 2}]})
    changed = submit.changed({("items", 0, "quantity"): 3})
    assert submit.headers == changed.headers and submit.headers["HTTP_IDEMPOTENCY_KEY"]
    rows = HardwareRequest.objects.filter(makerspace=space, requester=member)
    audits = AuditLog.objects.filter(makerspace=space, actor=member, action="request.submitted")
    assert rows.count() == audits.count() == 0

    first = submit.send()
    assert answer(first) == (201, None), first.data
    loan = rows.get()
    assert first.data == {"public_token": str(loan.public_token), "status": "pending_approval"}
    assert (loan.status, loan.requested_for) == (HardwareRequest.Status.PENDING_APPROVAL, "Workshop tools")
    assert len(loan.submission_key_fingerprint) == len(loan.submission_payload_fingerprint) == 64
    line = loan.items.get()
    assert (line.product_id, line.requested_quantity, line.accepted_quantity, line.issued_quantity) == (product.pk, 2, 0, 0)
    assert audits.get().target_id == str(loan.pk)
    product.refresh_from_db()
    assert (product.available_quantity, product.reserved_quantity, product.issued_quantity) == (10, 0, 0)

    before = submit.effects()
    replay = submit.send()
    assert answer(replay) == (201, None) and replay.data == first.data
    unchanged(before)
    conflict = changed.send()
    assert answer(conflict) == (409, "idempotency_key_reused"), conflict.data
    assert rows.count() == audits.count() == 1
    unchanged(before)


@pytest.mark.parametrize("route", [JOB, PRINTER, MACHINE])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_machine_intake_replay_keeps_one_job_and_refuses_changed_title(route, transport, monkeypatch):
    fixture = member_world(False)
    space, member = fixture.space, fixture.member
    world = world_for(space, member, queue=fixture.queue, machine=fixture.machine)
    title = "D02 workshop drawing"
    values = {"title": title}
    staged = None
    validate_object = Mock(side_effect=lambda file: ServiceObjectValidationResult(size=13, content_type=file.content_type))
    monkeypatch.setattr("apps.machines.job_files.validate_job_object", validate_object)
    if route == MACHINE:
        values["machine_id"] = fixture.machine.pk
    else:
        values["queue_id"] = fixture.queue.pk
    if route == PRINTER:
        fixture.queue.machine_type = MachineType.objects.get(makerspace__isnull=True, slug="3d_printer")
        fixture.queue.save(update_fields=["machine_type"])
    if route == JOB:
        staged = ServiceRequestFile.objects.create(
            makerspace=space, queue=fixture.queue, owner_user_id=member.pk, kind="model",
            object_key=f"machine-service/{space.pk}/d02-drawing.svg", original_filename="drawing.svg",
            content_type="image/svg+xml", file_policy_name="maker_formats",
        )
        values.update(file_ids=[staged.pk], acknowledgements=dict.fromkeys(job_intake.ACKNOWLEDGEMENTS, True))

    submit = request(world, reverse(route, args=[space.slug]), transport=transport, values=values)
    changed = submit.changed({"title": "D02 different drawing"})
    assert submit.headers == changed.headers and submit.headers["HTTP_IDEMPOTENCY_KEY"]
    rows = MachineServiceRequest.objects.filter(makerspace=space, member=member)
    audits = AuditLog.objects.filter(makerspace=space, actor=member, action__in=(
        "machine_service.submitted", "machine_service.file_attached"))
    assert rows.count() == audits.count() == 0

    first = submit.send()
    assert answer(first) == (201, None), first.data
    job = rows.get()
    expected = {"public_token": str(job.public_token), "status": "pending"}
    if route == JOB:
        expected["id"] = job.pk
    assert first.data == expected and (job.title, job.status) == (title, "pending")
    assert len(job.submission_key_fingerprint) == len(job.submission_payload_fingerprint) == 64
    if route == MACHINE:
        assert job.bucket.machine_id == fixture.machine.pk
    else:
        assert job.queue_id == fixture.queue.pk
    actions = ["machine_service.submitted"]
    if staged is not None:
        staged.refresh_from_db()
        assert (staged.service_request_id, staged.size_bytes) == (job.pk, 13)
        assert staged.attached_at is not None
        actions.append("machine_service.file_attached")
    assert list(audits.order_by("pk").values_list("action", flat=True)) == actions
    assert audits.get(action="machine_service.submitted").target_id == str(job.pk)
    assert validate_object.call_count == int(staged is not None)

    before = submit.effects()
    replay = submit.send()
    assert answer(replay) == (201, None) and replay.data == first.data
    unchanged(before)
    conflict = changed.send()
    assert answer(conflict) == (409, "idempotency_key_reused"), conflict.data
    assert rows.count() == 1 and audits.count() == len(actions)
    assert validate_object.call_count == int(staged is not None)
    unchanged(before)
