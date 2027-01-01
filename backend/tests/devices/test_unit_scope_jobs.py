"""unit-scope-4 F4 and S1 (decision 2240): another unit's job, and its files, do not exist for a limited manager."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.devices.models import AdapterArtifact, PrinterJob
from apps.devices.services_adapter_jobs import create_job
from apps.machines import role_scope
from apps.machines.models import MachineServiceRequest
from apps.machines.service_workflow import accept, start, submit
from tests.fixed_roles.helpers import staff_account
from tests.parity_0120.adapter_api.adapter_case import adapter_case
from tests.return_helpers import authenticated_client
from tests.unit_scope_helpers import confine, member_of, units

pytestmark = pytest.mark.django_db(transaction=True)
CAPS = ("status", "job.dispatch", "artifact.upload", "media.snapshot")


@pytest.fixture
def world(monkeypatch):
    monkeypatch.setattr("apps.machines.service_storage.presigned_download_url",
                        lambda *_a, **_k: "https://storage.example.test/file")
    case = adapter_case("us4-jobs", caps=CAPS)
    space = case["space"]
    inside, outside = units(space)
    lead = staff_account(space, "jobs-lead")
    confine(space, lead, inside)
    case["lead"] = authenticated_client(lead)
    # Two jobs in progress on one machine exist only inside a batch run; the one-job guard is not under test here.
    monkeypatch.setattr("apps.machines.service_workflow_start._require_machine_free", lambda *_a: None)
    case["requests"] = {name: _running(case, member_of(space, name, unit).user)
                        for name, unit in (("near", inside), ("far", outside))}
    return case


def _running(case, requester):
    row = submit(case["machine"], requester, requester_name=requester.username, contact_email="r@example.test",
                 contact_phone="123", title="Secret bracket", actor=case["manager"])
    accept(row, case["manager"])
    return start(row, case["manager"], role_scope.EXEMPT, machine_id=case["machine"].pk)


def _file(case, **links):
    return AdapterArtifact.objects.create(
        makerspace=case["space"], binding_id=case["binding_id"], operation_id=uuid4(), kind="thumbnail",
        content_type="image/jpeg", size_bytes=10, object_key=f"adapter-artifacts/{uuid4().hex}", status="ready",
        expires_at=timezone.now() + timedelta(days=1), **links)


def test_dispatch_lists_detail_and_apply_stop_at_the_unit(world):
    lead, boss, requests = world["lead"], world["client"], world["requests"]
    url = reverse("devices:admin-adapter-job-create", args=[world["binding_id"]])
    send = lambda api, pk: api.post(url, {"service_request_id": pk}, format="json")
    far, missing = send(lead, requests["far"].pk), send(lead, 987654321)
    assert (far.status_code, far.json()) == (missing.status_code, missing.json())
    assert not PrinterJob.objects.exists()
    assert send(lead, requests["near"].pk).status_code == 201
    theirs = create_job(world["manager"], world["binding_id"], requests["far"].pk)

    ids = lambda answer: {row["service_request_id"] for row in answer.json()["results"]}
    assert ids(lead.get(url)) == {requests["near"].pk}
    assert ids(boss.get(url)) == {requests["near"].pk, requests["far"].pk}
    listing = reverse("devices:admin-printer-job-list", args=[world["space"].pk])
    assert str(theirs.pk) not in str(lead.get(listing).json()) and str(theirs.pk) in str(boss.get(listing).json())
    detail = reverse("devices:admin-printer-job-detail", args=[theirs.pk])
    apply = reverse("devices:admin-printer-job-apply", args=[theirs.pk])
    assert lead.get(detail).status_code == lead.post(apply, {}, format="json").status_code == 404
    assert boss.get(detail).status_code == 200
    requests["far"].refresh_from_db()
    assert requests["far"].status == MachineServiceRequest.Status.IN_PROGRESS


def test_files_of_another_units_job_are_hidden_and_machine_files_stay(world):
    near, far = (_file(world, service_request_id=world["requests"][name].pk) for name in ("near", "far"))
    removed, of_machine = _file(world, service_request_id=987654321), _file(world)
    listing = reverse("devices:admin-adapter-artifacts", args=[world["binding_id"]])
    ids = lambda api: {row["id"] for row in api.get(listing).json()["results"]}
    assert ids(world["lead"]) == {str(near.pk), str(of_machine.pk)}
    assert ids(world["client"]) == {str(row.pk) for row in (near, far, removed, of_machine)}
    link = lambda row: reverse("devices:admin-adapter-artifact-url", args=[row.pk])
    assert world["lead"].get(link(near)).status_code == 200
    assert world["lead"].get(link(far)).status_code == 404
    assert world["client"].get(link(far)).status_code == 200


def test_a_limited_manager_still_watches_a_shared_machine_and_learns_nothing_about_the_job(world):
    url = reverse("devices:admin-adapter-watch-create", args=[world["binding_id"]])
    watch = world["lead"].post(url, {"reason": "Check the print"}, format="json")
    assert watch.status_code == 201, watch.content
    assert "Secret bracket" not in str(watch.json()) and "far" not in str(watch.json())
