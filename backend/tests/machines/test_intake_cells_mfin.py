"""MACH-FINISH: roles, tenancy and closed-queue cells of the member job intake routes, with exact outcomes."""
from unittest.mock import Mock

import pytest
from rest_framework.test import APIClient

from apps.machines import service_storage
from apps.machines.models import MachineServiceRequest, ServiceQueue, ServiceRequestFile
from tests.machines.member_support_cx11b_g2 import member_world
from tests.machines.route_support_cx11b_g2 import command

pytestmark = [pytest.mark.django_db, pytest.mark.area_machines, pytest.mark.area_machine_service]
ACKS = {"pickup_policy": True, "failure_policy": True, "own_content": True}
ROUTES = ["public-machine-job-upload", "public-machine-job-submit"]


@pytest.fixture
def w(monkeypatch):
    world = member_world(False)
    monkeypatch.setattr(service_storage, "presigned_upload", Mock(return_value={"url": "https://upload.example.test/job"}))
    monkeypatch.setattr("apps.machines.job_files.validate_job_object", lambda file:
                        service_storage.ServiceObjectValidationResult(size=13, content_type=file.content_type))
    world.foreign_queue = ServiceQueue.objects.create(makerspace=world.other, machine_type=world.kind, name="Foreign queue")
    return world


def _body(w, name, queue_id):
    if name == "public-machine-job-upload":
        return {"queue_id": queue_id, "filename": "design.svg", "content_type": "image/svg+xml", "kind": "model"}
    staged = ServiceRequestFile.objects.create(makerspace=w.space, queue=w.queue, owner_user_id=w.member.pk, kind="model",
        object_key=f"machine-service/{w.space.pk}/mfin-{ServiceRequestFile.objects.count()}.svg",
        original_filename="design.svg", content_type="image/svg+xml", file_policy_name="maker_formats")
    return {"queue_id": queue_id, "title": "Drawing", "file_ids": [staged.pk], "acknowledgements": ACKS}


def _post(client, w, name, queue_id):
    return command(client, name, "post", [w.space.slug], _body(w, name, queue_id))


def _pair(response):
    data = getattr(response, "data", None)
    code = data.get("code") if isinstance(data, dict) else None
    return response.status_code, code


def _bad_queue(response):
    detail = response.data["queue_id"]
    assert (response.status_code, list(response.data), str(detail), detail.code) == (
        400, ["queue_id"], "Choose a machine type that is taking job requests.", "invalid")


def _rows():
    return MachineServiceRequest.objects.count(), ServiceRequestFile.objects.count()


@pytest.mark.parametrize("name", ROUTES)
def test_anonymous_and_a_person_of_another_space_are_refused_before_any_write(name, w):
    before = _rows()
    anon = _post(APIClient(), w, name, w.queue.pk)
    assert _pair(anon) == (401, "not_authenticated"), (anon.status_code, anon.data)
    other_space = _post(w.foreign, w, name, w.queue.pk)
    assert _pair(other_space) == (403, "membership_required"), (other_space.status_code, other_space.data)
    # the staged file this test builds for a job body is the only new row
    assert MachineServiceRequest.objects.count() == before[0]
    assert ServiceRequestFile.objects.count() <= before[1] + 2


@pytest.mark.parametrize("name", ROUTES)
def test_a_foreign_queue_is_refused_exactly_like_a_missing_one_and_the_home_queue_works(name, w):
    foreign = _post(w.client, w, name, w.foreign_queue.pk)
    missing = _post(w.client, w, name, 2_147_000_000)
    assert (foreign.status_code, foreign.content) == (missing.status_code, missing.content), (foreign.content, missing.content)
    _bad_queue(foreign)
    assert MachineServiceRequest.objects.count() == 0
    home = _post(w.client, w, name, w.queue.pk)
    assert home.status_code == 201, (home.status_code, home.data)


@pytest.mark.parametrize("name", ROUTES)
def test_a_deactivated_queue_refuses_on_the_queue_field_and_reactivating_restores_it(name, w):
    ServiceQueue.objects.filter(pk=w.queue.pk).update(is_active=False)
    closed = _post(w.client, w, name, w.queue.pk)
    _bad_queue(closed)
    assert MachineServiceRequest.objects.count() == 0
    ServiceQueue.objects.filter(pk=w.queue.pk).update(is_active=True)
    assert _post(w.client, w, name, w.queue.pk).status_code == 201




OTHER = ["public-machine-service-request-submit", "public-printer-service-request", "public-printer-service-upload"]


def _other_body(w, name):
    if name == "public-machine-service-request-submit":
        return {"machine_id": w.machine.pk, "title": "Restored drawing"}
    if name == "public-printer-service-upload":
        return {"queue_id": w.queue.pk, "filename": "part.stl", "content_type": "model/stl", "kind": "stl"}
    return {"queue_id": w.queue.pk, "title": "Restored drawing"}


@pytest.mark.parametrize("name", OTHER)
def test_a_closed_target_refuses_the_other_intake_routes_and_reopening_it_restores_them(name, w):
    from apps.machines.models import Machine, MachineType
    if name != "public-machine-service-request-submit":
        w.queue.machine_type = MachineType.objects.get(makerspace__isnull=True, slug="3d_printer")
        w.queue.save(update_fields=["machine_type"])
    close = ((lambda: Machine.objects.filter(pk=w.machine.pk).update(is_active=False))
             if name == "public-machine-service-request-submit"
             else (lambda: ServiceQueue.objects.filter(pk=w.queue.pk).update(is_active=False)))
    reopen = ((lambda: Machine.objects.filter(pk=w.machine.pk).update(is_active=True))
              if name == "public-machine-service-request-submit"
              else (lambda: ServiceQueue.objects.filter(pk=w.queue.pk).update(is_active=True)))
    close()
    refused = command(w.client, name, "post", [w.space.slug], _other_body(w, name))
    if name == "public-machine-service-request-submit":
        assert (refused.status_code, refused.data["code"]) == (404, "not_found"), refused.data
    else:
        assert refused.status_code == 400 and {k: str(v) for k, v in refused.data.items()} == {
            "queue_id": "Select an active public printer queue."}, (refused.status_code, refused.data)
    assert MachineServiceRequest.objects.count() == 0
    reopen()
    assert command(w.client, name, "post", [w.space.slug], _other_body(w, name)).status_code == 201

