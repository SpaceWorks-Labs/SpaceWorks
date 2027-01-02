"""Decision 246 (lane F8): idempotency and audit conditions for the machine job intake (221e)."""
import pytest

from apps.audit.models import AuditLog
from apps.machines.models import MachineServiceRequest, MakerspaceMachineTypePolicy, ServiceRequestFile
from tests.machines.eta_helpers import world
from tests.machines.test_job_intake import admitted, storage, submit, upload  # noqa: F401
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def _ready(slug):
    w = world(slug)
    return w, authenticated_client(admitted(w, f"{slug}-m"))


def test_a_submitted_job_writes_one_submitted_audit_row_and_one_staged_row_per_file(storage):
    w, client = _ready("f8-221e-aud")
    file_id = upload(client, w).json()["file_id"]
    assert AuditLog.objects.filter(makerspace=w.space, action="machine_service.file_staged").count() == 1
    created = submit(client, w, [file_id])
    assert created.status_code == 201, created.content
    job = MachineServiceRequest.objects.get(public_token=created.json()["public_token"])
    row = AuditLog.objects.get(makerspace=w.space, action="machine_service.submitted")
    assert row.meta["request_id"] == job.pk and row.meta["status"] == "pending"


def test_a_refused_submission_writes_no_submitted_audit_row(storage):
    w, client = _ready("f8-221e-refused")
    file_id = upload(client, w).json()["file_id"]
    assert submit(client, w, [file_id], acknowledgements={}).status_code == 400
    assert not AuditLog.objects.filter(makerspace=w.space, action="machine_service.submitted").exists()
    assert not MachineServiceRequest.objects.filter(makerspace=w.space).exists()


def test_a_repeated_file_id_attaches_once(storage):
    w, client = _ready("f8-221e-dup")
    file_id = upload(client, w).json()["file_id"]
    created = submit(client, w, [file_id, file_id])
    assert created.status_code == 201, created.content
    job = MachineServiceRequest.objects.get(public_token=created.json()["public_token"])
    assert ServiceRequestFile.objects.filter(service_request=job).count() == 1


def test_resubmitting_an_attached_file_never_makes_a_second_job_with_the_open_job_limit_on(storage):
    w, client = _ready("f8-221e-replay")
    MakerspaceMachineTypePolicy.objects.create(makerspace=w.space, machine_type=w.kind, max_open_jobs=1)
    file_id = upload(client, w).json()["file_id"]
    assert submit(client, w, [file_id]).status_code == 201
    again = submit(client, w, [file_id])
    assert again.status_code in (400, 404, 409, 422)
    assert MachineServiceRequest.objects.filter(makerspace=w.space).count() == 1
    assert AuditLog.objects.filter(makerspace=w.space, action="machine_service.submitted").count() == 1


def test_one_members_files_cannot_be_attached_to_another_members_job(storage):
    w, client = _ready("f8-221e-owner")
    other = authenticated_client(admitted(w, "f8-221e-other"))
    file_id = upload(client, w).json()["file_id"]
    refused = submit(other, w, [file_id])
    assert refused.status_code in (400, 403, 404, 409, 422)
    assert not MachineServiceRequest.objects.filter(makerspace=w.space).exists()


@pytest.mark.parametrize("replace_file", [False, True])
def test_resubmission_takes_the_tenant_write_lock_before_the_request_and_queue(storage, replace_file):
    from django.db import connection
    from django.urls import reverse

    from apps.machines.models import ServiceQueue
    from apps.machines.service_workflow_review import request_changes
    from apps.makerspaces.models import Makerspace
    from tests.lock_order_tracker import track_lock_order

    w = world("resubmit-storage-order")
    member = admitted(w, "resubmit-storage-member")
    client = authenticated_client(member)
    original = upload(client, w)
    assert original.status_code == 201
    created = submit(client, w, [original.data["file_id"]])
    assert created.status_code == 201
    row = MachineServiceRequest.objects.get(public_token=created.data["public_token"])
    request_changes(row, w.staff, code="wrong_format", message="Send a new cut file")
    payload = {"note": "Revised"}
    extra = {MachineServiceRequest._meta.db_table: 5, ServiceQueue._meta.db_table: 5}
    if replace_file:
        replacement = upload(client, w, filename="revised.svg")
        assert replacement.status_code == 201
        file_id = replacement.data["file_id"]
        payload["file_ids"] = [file_id]
        extra[ServiceRequestFile._meta.db_table] = 5

    write_locks = []

    def record_write_lock(execute, sql, params, many, context):
        if 'FROM "makerspaces_makerspace"' in sql and "FOR NO KEY UPDATE" in sql:
            write_locks.append(w.space.pk in params)
        return execute(sql, params, many, context)

    with track_lock_order(storage=True, extra_levels=extra) as traces, connection.execute_wrapper(record_write_lock):
        response = client.post(reverse("member-machine-job-resubmit", args=[row.pk]),
                               payload, format="json")
    assert (response.status_code, response.data["status"]) == (200, "pending")
    assert True in write_locks
    expected = [(2, Makerspace._meta.db_table), *((5, table) for table in extra)]
    assert any([entry for entry in trace if entry in expected] == expected for trace in traces)
    if replace_file:
        assert ServiceRequestFile.objects.get(pk=file_id).service_request_id == row.pk
    w.space.refresh_from_db()
    assert w.space.storage_bytes_used == (20 if replace_file else 10)
