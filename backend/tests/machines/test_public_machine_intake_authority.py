"""Decision 142: public intake requires local membership (an open local visit only for a guest pass, 2132)."""
import pytest

from apps.machines.models import MachineServiceRequest, ServiceRequestFile
from apps.makerspaces.waiver_services import accept_waiver, publish_waiver
from tests.machines.eta_helpers import enable, owner, world
from tests.machines.session_helpers import check_in
from tests.rbac_f6_helpers import community_member
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def post_paths(w):
    base = f"/api/v1/public/{w.space.slug}"
    return [
        (f"{base}/machine-jobs/uploads", {"queue_id": w.queue.pk, "filename": "part.stl", "content_type": "model/stl", "kind": "model"}),
        (f"{base}/machine-jobs", {"queue_id": w.queue.pk, "title": "Part", "file_ids": [1], "acknowledgements": {"pickup_policy": True, "failure_policy": True, "own_content": True}}),
        (f"{base}/machine-service-requests", {"machine_id": w.machines[0].pk, "title": "Part"}),
        (f"{base}/machine-service/3d-printer/uploads", {"queue_id": w.queue.pk, "filename": "part.stl", "kind": "stl"}),
        (f"{base}/machine-service/3d-printer/requests", {"queue_id": w.queue.pk, "title": "Part", "file_ids": [1]}),
    ]


@pytest.mark.parametrize("disabled", ["membership", "presence"])
def test_unavailable_precedes_real_upload_or_submit(disabled):
    w = world("intake-off", printing=True, membership=True)
    enable(w.space, "membership", "presence", "printing", off=(disabled,))
    client = authenticated_client(owner("intake-off-owner"))
    discovery = client.get(f"/api/v1/public/{w.space.slug}/machine-jobs/types")
    assert discovery.status_code == 404 and discovery.json()["code"] == "machine_intake_unavailable"
    for path, payload in post_paths(w):
        result = client.post(path, payload, format="json")
        assert result.status_code == 404, (path, result.content)
        assert result.json()["code"] == "machine_intake_unavailable"
    assert not MachineServiceRequest.objects.filter(makerspace=w.space).exists()
    assert not ServiceRequestFile.objects.filter(makerspace=w.space).exists()


def test_active_local_member_asks_for_a_job_without_checking_in_2132(monkeypatch):
    """Decision 2132 (persona-fx-machines F5): a member plans a job from home; no check-in refusal."""
    w = world("intake-visit", printing=True, membership=True)
    enable(w.space, "membership", "presence", "printing")
    membership = community_member(w.space, "intake-member")
    client = authenticated_client(membership.user)
    monkeypatch.setattr("apps.machines.service_storage.presigned_upload", lambda *args: {"url": "https://upload.test"})
    upload, job, machine_request, printer_upload, printer_request = post_paths(w)
    staged = [client.post(path, payload, format="json") for path, payload in (upload, printer_upload)]
    assert [result.status_code for result in staged] == [201, 201], [result.content for result in staged]
    # An upload that does not exist is refused for that reason, and nothing is kept.
    for (path, payload), field in ((job, "file_id"), (printer_request, "file_ids")):
        refused = client.post(path, {**payload, "file_ids": [999_999]}, format="json")
        assert refused.status_code == 400 and field in refused.json(), (path, refused.content)
    assert not MachineServiceRequest.objects.filter(makerspace=w.space).exists()
    material = {"requested_material": "PLA", "requested_color": "Black", "quantity": 1}
    no_file = {key: value for key, value in printer_request[1].items() if key != "file_ids"}
    for path, payload in ((machine_request[0], {**machine_request[1], "capability_payload": material}),
                          (printer_request[0], no_file)):
        created = client.post(path, payload, format="json")
        assert created.status_code == 201, (path, created.content)
        row = MachineServiceRequest.objects.get(public_token=created.json()["public_token"])
        assert (row.makerspace_id, row.member_id, row.status) == (w.space.pk, membership.user.pk, "pending")
    assert client.get(f"/api/v1/public/{w.space.slug}/machine-jobs/types").status_code == 200


def test_foreign_membership_does_not_authorize_local_intake():
    w = world("intake-local", membership=True)
    other = world("intake-foreign", membership=True)
    enable(w.space, "membership", "presence")
    enable(other.space, "membership", "presence")
    membership = community_member(other.space, "foreign")
    check_in(other.space, membership)
    client = authenticated_client(membership.user)
    path, payload = post_paths(w)[0]
    response = client.post(path, payload, format="json")
    assert response.status_code == 403 and response.json()["code"] == "membership_required"
    assert not ServiceRequestFile.objects.filter(makerspace=w.space).exists()


def test_revocation_expiry_and_current_waiver_are_checked_before_staging(monkeypatch):
    w = world("intake-recheck", membership=True)
    enable(w.space, "membership", "presence")
    membership = community_member(w.space, "local")
    client = authenticated_client(membership.user)
    path, payload = post_paths(w)[0]
    publish_waiver(w.staff, w.space, "Liability terms", "v1")
    check_in(w.space, membership)
    denied = client.post(path, payload, format="json")
    assert denied.status_code == 403 and denied.json()["code"] == "waiver_acceptance_required"
    accept_waiver(membership)
    membership.status = "revoked"
    membership.save(update_fields=["status"])
    denied = client.post(path, payload, format="json")
    assert denied.status_code == 403 and denied.json()["code"] == "membership_required"
    membership.status = "active"
    membership.save(update_fields=["status"])
    from apps.presence.models import PresenceSession
    from django.utils import timezone
    PresenceSession.objects.filter(member=membership.user, makerspace=w.space).update(expires_at=timezone.now())
    # Decision 2132: an ended visit no longer refuses a member's job intake.
    monkeypatch.setattr("apps.machines.service_storage.presigned_upload", lambda *args: {"url": "https://upload.test"})
    admitted = client.post(path, payload, format="json")
    assert admitted.status_code == 201, admitted.content
    assert ServiceRequestFile.objects.filter(pk=admitted.json()["file_id"], owner_user_id=membership.user.pk).exists()


def test_printer_upload_uses_job_capability_before_storage(monkeypatch):
    w = world("intake-printer-switch", printing=True, membership=True)
    enable(w.space, "membership", "presence", "printing")
    membership = community_member(w.space, "printer")
    check_in(w.space, membership)
    w.space.enabled_features = [key for key in w.space.enabled_features if key != "machines.job_requests"]
    w.space.save(update_fields=["enabled_features"])
    calls = []
    monkeypatch.setattr("apps.machines.service_storage.presigned_upload", lambda *args: calls.append(args))
    path, payload = post_paths(w)[3]
    response = authenticated_client(membership.user).post(path, payload, format="json")
    assert response.status_code == 404 and response.json()["code"] == "feature_disabled"
    assert response.json()["feature"] == "machines.job_requests"
    assert calls == [] and not ServiceRequestFile.objects.filter(makerspace=w.space).exists()


def test_job_requests_off_refuses_every_intake_before_presence():
    """Decision 221e: print, per-machine and job intake all sit behind `machines.job_requests`."""
    w = world("intake-jobs-off", printing=True, membership=True)
    enable(w.space, "membership", "presence", "printing")
    w.space.enabled_features = [key for key in w.space.enabled_features if key != "machines.job_requests"]
    w.space.save(update_fields=["enabled_features"])
    membership = community_member(w.space, "not-checked-in")
    client = authenticated_client(membership.user)
    base = f"/api/v1/public/{w.space.slug}"
    for path in (f"{base}/machine-jobs/types", f"{base}/machine-service/3d-printer/queues",
                 f"{base}/machine-service/3d-printer/consumable-pools"):
        result = client.get(path)
        assert result.status_code == 404, (path, result.content)
        assert result.json()["code"] == "feature_disabled" and result.json()["feature"] == "machines.job_requests"
    for path, payload in post_paths(w):
        result = client.post(path, payload, format="json")
        assert result.status_code == 404, (path, result.content)
        assert result.json()["code"] == "feature_disabled" and result.json()["feature"] == "machines.job_requests"
    assert not MachineServiceRequest.objects.filter(makerspace=w.space).exists()
    assert not ServiceRequestFile.objects.filter(makerspace=w.space).exists()


def test_valid_member_can_stage_a_legacy_printer_upload(monkeypatch):
    w = world("intake-printer-yes", printing=True, membership=True)
    enable(w.space, "membership", "presence", "printing")
    membership = community_member(w.space, "printer")
    check_in(w.space, membership)
    monkeypatch.setattr("apps.machines.service_storage.presigned_upload", lambda *args: {"url": "https://upload.test"})
    path, payload = post_paths(w)[3]
    response = authenticated_client(membership.user).post(path, payload, format="json")
    assert response.status_code == 201, response.content
    assert ServiceRequestFile.objects.filter(pk=response.json()["file_id"], owner_user_id=membership.user.pk).exists()
