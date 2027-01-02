"""Lane B member viewer routes of the device adapter watch (obligation 1, decision 1081 (1)).

`member-adapter-watch-end|frame|signal` address an AdapterWatch the signed-in MEMBER owns. Two real adapter worlds (home, away: space,
enrolled device, bound machine through `adapter_case`) each hold one live watch of their own plain member; the home member's HOME
request is admitted (2xx), then the id is replaced by the AWAY member's watch and by a missing uuid: both must be the same typed 4xx
(status and body). Both transports. Committed database (the adapter enrollment commits).
Pins: key `lane_b_watch` (inv_lane_b_01_D07 recorder).

Not covered, with the blocker: `-talk`/`-signal POST` need a negotiated media session body, `member-adapter-artifact-url` needs a stored artifact object.
"""
import uuid
from datetime import timedelta

import pytest

from tests.census import inv_lane_b_01_D07 as shard
from tests.census.inv_pins_D07 import case_id, qualifying
from tests.census.inventory_census_D07 import clients_for, operations

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_tenancy, pytest.mark.inv_lane_b,
              pytest.mark.inv_devices]

ROUTES = (("member-adapter-watch-end", "DELETE", "/api/v1/member/adapter-watch/{}"),
          ("member-adapter-watch-frame", "GET", "/api/v1/member/adapter-watch/{}/frame"),
          ("member-adapter-watch-signal", "GET", "/api/v1/member/adapter-watch/{}/signal"),
          ("member-adapter-watch-start", "POST", "/api/v1/member/adapter-watch/requests/{}"),
          # CEN-BF resume: the viewer's signal POST (an SDP offer) and talk POST (a press on a watch that has a talk channel), and the job
          # owner's artifact URL (a READY owner-visible artifact of the member's own in-progress job; the URL is signed locally, no network).
          ("member-adapter-watch-signal", "POST", "/api/v1/member/adapter-watch/{}/signal"),
          ("member-adapter-watch-talk", "POST", "/api/v1/member/adapter-watch/{}/talk"),
          ("member-adapter-artifact-url", "GET", "/api/v1/member/adapter-artifacts/{}/url"))
BODIES = {"member-adapter-watch-signal": {"kind": "offer", "sdp": "v=0 d07 lane b"}, "member-adapter-watch-talk": {"active": True}}
CAPS = ("status", "events", "control", "media.stream", "media.snapshot")
TRANSPORTS = ["browser", "native"]  # decision 1112: the native xfail XPASSed (see DEFECTS-INV-E) and is removed


def operation(name, method):
    return next(op for op in operations() if op.bare_name.split(":")[-1] == name and op.method == method)


def parameters():
    result = []
    for name, method, template in ROUTES:
        ident = case_id(operation(name, method), "request_id" if name == "member-adapter-watch-start" else "pk")  # the start route's real slot
        if qualifying(lane="b") or ident in shard.pinned_ids("lane_b_watch"):
            result.append(pytest.param(name, method, template, id=ident))
    return result


def world(slug):
    from django.utils import timezone
    from apps.devices.models import AdapterBinding, AdapterWatch
    from tests.parity_0120.adapter_api.adapter_case import adapter_case, plain_member
    case = adapter_case(slug, caps=CAPS)
    member = plain_member(slug + "-viewer", case["space"])
    binding = AdapterBinding.objects.get(pk=case["binding_id"])
    watch = AdapterWatch.objects.create(
        makerspace=case["space"], binding=binding, viewer=member, expires_at=timezone.now() + timedelta(minutes=5),
        audio=True, talk=True, audio_notice_ack=True,
        signals=[{"n": 1, "from": "adapter", "kind": "answer", "sdp": "v=0 retained", "candidate": ""}])
    from apps.machines.models import MachineServiceRequest, ServiceQueue
    queue = ServiceQueue.objects.create(makerspace=case["space"], machine_type=case["machine"].machine_type,
                                        name="D07 lane B queue")
    request = MachineServiceRequest.objects.create(
        queue=queue, makerspace=case["space"], requester=member, member=member, assigned_machine=case["machine"],
        title="D07 lane B run", status="in_progress", started_at=timezone.now() - timedelta(minutes=5))
    from apps.audit import services as audit
    # `start_for_job_owner` ties the watch to its job with this record; without it the viewer must be staff
    audit.record(member, "devices.adapter_watch_viewed", makerspace=case["space"], target=binding.device,
                 meta={"watch_id": str(watch.pk), "service_request_id": request.pk})
    from apps.devices.models import AdapterArtifact
    artifact = AdapterArtifact.objects.create(
        makerspace=case["space"], binding=binding, operation_id=uuid.uuid4(), kind="thumbnail", content_type="image/jpeg", size_bytes=4,
        object_key=f"adapter/{case['space'].pk}/d07b-{uuid.uuid4().hex[:8]}.jpg", status="ready", service_request_id=request.pk,
        expires_at=timezone.now() + timedelta(days=1))
    return case, member, watch, request, artifact


@pytest.mark.parametrize("name,method,template", parameters())
@pytest.mark.parametrize("transport", TRANSPORTS)
def test_lane_b_member_watch_route_conceals_a_foreign_and_missing_id(name, method, template, transport):
    home, member, watch, request, artifact = world("d07b-watch-home-" + uuid.uuid4().hex[:6])
    _away, _other, foreign_watch, foreign_request, foreign_artifact = world("d07b-watch-away-" + uuid.uuid4().hex[:6])
    local, foreign = {"member-adapter-watch-start": (request.pk, foreign_request.pk),
                      "member-adapter-artifact-url": (artifact.pk, foreign_artifact.pk)}.get(name, (watch.pk, foreign_watch.pk))
    missing = 987654321 if name == "member-adapter-watch-start" else uuid.UUID(int=987654321)
    if name == "member-adapter-watch-start":
        # The job owner starts a silent watch; one already open with sound is refused as `watch_already_open`.
        watch.__class__.objects.filter(pk=watch.pk).update(audio=False, talk=False)
    client = clients_for(member, home["space"])[transport]
    extra = {"data": BODIES.get(name, {}), "format": "json"} if method == "POST" else {}
    call = lambda ident: getattr(client, method.lower())(template.format(ident), **extra)  # noqa: E731
    control = call(local)
    assert 200 <= control.status_code < 300, (method, template, control.status_code, getattr(control, "data", None))
    refused = [call(foreign), call(missing)]
    assert all(400 <= row.status_code < 500 for row in refused), [row.status_code for row in refused]
    assert refused[0].status_code == refused[1].status_code and refused[0].data == refused[1].data, [
        (row.status_code, row.data) for row in refused]
