"""Lane B signed-device slot probes: adapter command ack and the job ack/progress/report routes (obligation 1, decision 1081 (1)).

An adapter authenticates with the device's signed protocol (`SimAdapter`, the real enrolled key and nonce), and the tenant comes from
the DEVICE, never from the URL. Each case builds two real adapter worlds (home and away: space, enrolled device, bound machine,
queued command or dispatched job through the production writers), runs the HOME step that the route needs (lease, ack) and the
HOME control of the route (200), then replays the same request with the id of the AWAY world's object and with a missing id: both
must be the same typed 4xx (status and body). Committed (transactional) database: the signed nonce claim needs real commits.
Pins: key `lane_b_device` (inv_lane_b_01_D07 recorder); one transport.

Not covered here, with the blocker: media/artifact/kiosk/session routes need a live watch, artifact or kiosk session; enrollment
challenge/complete need a live enrollment token and keypair (their 400 `public_key` came from the sampler, not the flow); label
and printer-job result/telemetry need the label/printer case worlds of tests/devices/helpers_labels.py and printer_helpers.py.
"""
import uuid

import pytest

from tests.census import inv_lane_b_01_D07 as shard
from tests.census.inv_pins_D07 import case_id, qualifying
from tests.census.inventory_census_D07 import operations

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_tenancy, pytest.mark.inv_lane_b,
              pytest.mark.inv_devices]

# route name, selector, the request builder name below
ROUTES = (("device-adapter-command-ack", "pk", "command_ack"),
          ("device-adapter-job-ack", "pk", "job_ack"),
          ("device-adapter-job-progress", "pk", "job_progress"),
          ("device-adapter-job-report", "pk", "job_report"),
          ("device-printer-job-result", "pk", "printer_result"),
          ("device-label-command-result", "pk", "label_result"),
          ("device-integration-job-report", "pk", "integration_report"),
          ("device-enrollment-challenge", "pk", "enroll_challenge"),
          ("device-enrollment-complete", "pk", "enroll_complete"),
          ("device-adapter-kiosk-scan", "sid", "kiosk_scan"),
          ("device-adapter-kiosk-end", "sid", "kiosk_end"),
          ("device-adapter-artifact-complete", "pk", "artifact_complete"),
          ("device-adapter-media-signal", "watch_id", "media_signal"))
VERBS = {"kiosk_end": "DELETE", "media_signal": "GET"}


def U(name):
    """A slug/username unique per case: committed rows of an interrupted run must never collide."""
    return name + "-" + uuid.uuid4().hex[:6]


def operation(name, method="POST"):
    return next(op for op in operations() if op.bare_name.split(":")[-1] == name and op.method == method)


def parameters():
    result = []
    for name, selector, step in ROUTES:
        ident = case_id(operation(name, VERBS.get(step, "POST")), selector)
        if qualifying(lane="b") or ident in shard.pinned_ids("lane_b_device"):
            result.append(pytest.param(step, id=ident))
    return result


def queued_command(case, name="pause"):
    from django.urls import reverse
    url = reverse("devices:admin-adapter-binding-command", args=[case["binding_id"]])
    queued = case["client"].post(url, {"capability": "control", "command": name, "params": {}}, format="json")
    assert queued.status_code == 201, queued.data
    return queued


def other_worlds(step, settings=None, monkeypatch=None):
    """Routes whose signed caller is not the adapter SimAdapter: (send(id, body), body, home id, away id)."""
    if step == "printer_result":
        from tests.devices.printer_helpers import printer_case, result_payload, signed_post
        home, away = printer_case(U("d07b-pj-home"), leased=True), printer_case(U("d07b-pj-away"), leased=True)
        return (lambda ident, body: signed_post(home, f"/api/v1/device/printer-jobs/{ident}/result", body),
                result_payload(home), home["job"].pk, away["job"].pk)
    if step == "artifact_complete":
        # Real reserved signing and promotion (only the SDK is doubled), then a second tenant's pending artifact.
        from uuid import uuid4
        from apps.devices.models import AdapterBinding
        from tests.devices.test_artifact_reserved_signer_wp_prodfix1 import real_artifact
        from tests.parity_0120.adapter_api.adapter_case import adapter_case
        home, _body, _first, row, *_rest = real_artifact(settings, monkeypatch, ready=False)
        away = adapter_case(U("d07b-art-away"), caps=("status", "artifact.upload", "media.stream", "media.audio", "diagnostics"))
        return (lambda ident, payload: home["sim"].post(f"artifacts/{ident}/complete"), {}, row.pk, row.pk,
                lambda ident, payload: away["sim"].post(f"artifacts/{ident}/complete"))
    if step == "media_signal":
        from tests.census.inventory_census_D07 import clients_for
        from tests.census.test_inv_lane_b_07_D07 import world as watch_world
        home, member, watch, request, *_rest = watch_world(U("d07b-ms-home"))
        _away, other, other_watch, other_request, *_rest = watch_world(U("d07b-ms-away"))
        # The job owner starts a silent watch; one already open with sound is refused as `watch_already_open`.
        watch.__class__.objects.filter(pk__in=[watch.pk, other_watch.pk]).update(audio=False, talk=False)
        started = []
        for who, space, req in ((member, home["space"], request), (other, _away["space"], other_request)):
            response = clients_for(who, space)["browser"].post(f"/api/v1/member/adapter-watch/requests/{req.pk}", {},
                                                               format="json")
            assert response.status_code == 201, response.data
            started.append(response.data.get("watch_id") or response.data.get("id"))
        return (lambda ident, payload: home["sim"].get(f"media/{ident}/signal"), {}, started[0], started[1])
    if step in {"kiosk_scan", "kiosk_end"}:
        from tests.parity_0120.adapter_api.test_kiosk_checkout import kiosk, start
        home, away = kiosk(U("d07b-ks-home")), kiosk(U("d07b-ks-away"))
        mine, theirs = start(home).data["session_id"], start(away).data["session_id"]
        if step == "kiosk_scan":
            return (lambda ident, payload: home["sim"].post(f"kiosk/sessions/{ident}/scan", payload),
                    {"qr_payload": home["qr"].payload}, mine, theirs)

        def end(ident, payload):
            target = f"/api/v1/device/adapter/v1/kiosk/sessions/{ident}"
            return home["sim"].client.generic("DELETE", target, **home["sim"]._headers(target, method="DELETE"))
        return end, {}, mine, theirs
    if step == "enroll_challenge":
        from django.urls import reverse
        from rest_framework.test import APIClient
        from apps.ed25519 import encode_key, generate_keypair
        from tests.devices.helpers import create_device, device_space, staff_client
        grants = []
        for tag in ("home", "away"):
            space = device_space(U("d07b-en-" + tag))
            _manager, staff = staff_client(space, U("d07b-en-mgr-" + tag))
            grants.append(create_device(staff, space)["enrollment"])
        _private, raw_public = generate_keypair()
        body = {"token": grants[0]["token"], "public_key": encode_key(raw_public)}
        return (lambda ident, payload: APIClient().post(reverse("devices:device-enrollment-challenge", args=[ident]), payload,
                                                        format="json"),
                body, grants[0]["enrollment_id"], grants[1]["enrollment_id"])
    if step == "enroll_complete":
        from django.urls import reverse
        from rest_framework.test import APIClient
        from apps import ed25519
        from apps.devices import protocol
        from apps.devices.models import DeviceEnrollment
        from tests.devices.helpers import create_device, device_space, staff_client
        grants = []
        for tag in ("home", "away"):
            space = device_space(U("d07b-ec-" + tag))
            _manager, staff = staff_client(space, U("d07b-ec-mgr-" + tag))
            grants.append(create_device(staff, space)["enrollment"])
        private, raw_public = ed25519.generate_keypair()
        public = ed25519.encode_key(raw_public)
        api = APIClient()
        challenge = api.post(reverse("devices:device-enrollment-challenge", args=[grants[0]["enrollment_id"]]),
                             {"token": grants[0]["token"], "public_key": public}, format="json")
        assert challenge.status_code == 200, challenge.data
        row = DeviceEnrollment.objects.get(pk=grants[0]["enrollment_id"])
        message = protocol.enrollment_message(
            enrollment_id=row.pk, makerspace_id=row.makerspace_id, device_id=row.device_id, purpose=row.purpose,
            fingerprint=ed25519.fingerprint_public_key(public), challenge=protocol.b64url_decode(
                challenge.data["challenge"], label="challenge"))
        body = {"token": grants[0]["token"], "public_key": public, "challenge": challenge.data["challenge"],
                "signature": ed25519.encode_key(ed25519.sign_bytes(message, private))}
        return (lambda ident, payload: api.post(reverse("devices:device-enrollment-complete", args=[ident]), payload,
                                                format="json"),
                body, grants[0]["enrollment_id"], grants[1]["enrollment_id"])
    if step == "label_result":
        from tests.devices.helpers_labels import label_case, signed_call
        home, away = label_case(U("d07b-lb-home"), acknowledged=True), label_case(U("d07b-lb-away"), acknowledged=True)
        body = {"operation_id": str(uuid.uuid4()), "outcome": "succeeded", "result_code": "ok"}
        return (lambda ident, payload: signed_call(home, "devices:device-label-command-result", body=payload, pk=ident),
                body, home["label"].pk, away["label"].pk)
    from tests.devices.sim_agent import accepted_request, integrated_case, started_request
    home, away = integrated_case(U("d07b-ig-home")), integrated_case(U("d07b-ig-away"))
    mine, theirs = started_request(home), started_request(away)
    body = {"event": "started", "external_job_id": "run-d07b"}
    return (lambda ident, payload: home["agent"].report(ident, **payload), body, mine.pk, theirs.pk)


def home_and_away(step):
    """(home case, away case, path template, body, the home id, the away id) after the home steps the route needs."""
    from tests.parity_0120.adapter_api.adapter_case import adapter_case
    from tests.parity_0120.adapter_api.test_job_dispatch import dispatched, lease_and_ack
    if step == "command_ack":
        home, away = adapter_case(U("d07b-dev-home")), adapter_case(U("d07b-dev-away"))
        queued_command(home)
        queued_command(away)
        leased = home["sim"].post("commands/lease").data["command"]
        foreign = away["sim"].post("commands/lease").data["command"]
        body = {"lease_token": leased["lease_token"], "outcome": "succeeded"}
        return home, away, "commands/{}/ack", body, leased["command_id"], foreign["command_id"]
    home, away = dispatched(U("d07b-job-home")), dispatched(U("d07b-job-away"))
    if step == "job_ack":
        leased = home["sim"].post("jobs/lease").data["job"]
        body = {"lease_token": leased["lease_token"], "external_job_id": "vendor-d07b"}
        return home, away, "jobs/{}/ack", body, leased["job_id"], away["job_id"]
    job = lease_and_ack(home)
    if step == "job_progress":
        return home, away, "jobs/{}/progress", {"progress_percent": 40}, job["job_id"], away["job_id"]
    body = {"operation_id": str(uuid.uuid4()), "outcome": "completed", "actual_minutes": 12, "consumptions": []}
    return home, away, "jobs/{}/report", body, job["job_id"], away["job_id"]


@pytest.mark.parametrize("step", parameters())
def test_lane_b_device_route_conceals_a_foreign_and_missing_id(step, settings, monkeypatch):
    if step in {"printer_result", "label_result", "integration_report", "enroll_challenge", "enroll_complete", "kiosk_scan", "kiosk_end", "artifact_complete", "media_signal"}:
        send, body, local, foreign, *rest = other_worlds(step, settings, monkeypatch)
        refuse = rest[0] if rest else send  # a probe may send the refused requests as ANOTHER tenant's device
        control = send(local, body)
        assert 200 <= control.status_code < 300, (step, control.status_code, getattr(control, "data", None))
        missing = 987654321 if step == "integration_report" else "d07-missing-session" if step.startswith("kiosk") else uuid.UUID(int=987654321)
        refused = [refuse(foreign, body), refuse(missing, body)]
        assert all(400 <= row.status_code < 500 for row in refused), [row.status_code for row in refused]
        assert refused[0].status_code == refused[1].status_code and refused[0].data == refused[1].data, [
            (row.status_code, row.data) for row in refused]
        return
    home, _away, template, body, local, foreign = home_and_away(step)
    control = home["sim"].post(template.format(local), body)
    assert control.status_code == 200, (step, control.status_code, getattr(control, "data", None))
    refused = [home["sim"].post(template.format(target), body) for target in (foreign, uuid.UUID(int=987654321))]
    assert all(400 <= row.status_code < 500 for row in refused), [row.status_code for row in refused]
    assert refused[0].status_code == refused[1].status_code, [row.status_code for row in refused]
    assert refused[0].data == refused[1].data, [row.data for row in refused]
