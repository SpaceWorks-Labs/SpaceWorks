"""GAP-MACH2B tenancy sweep: signed ADAPTER device-credential routes (decisions 1168/1172).

A FOREIGN device credential addresses a HOME object by id; the answer must be byte-identical to the answer for a missing
id and be the concealed refusal. A control call with the HOME credential on the HOME object proves the route is real.
"""
import time
import uuid

import pytest
from django.core.cache import cache

from apps.devices.models import AdapterCommand
from tests.devices.adapter_named_mfin import call
from tests.flows.sweep_devices_support_gm2x import MISSING, adapter_side, not_concealed, refused_like_missing
from tests.flows.sweep_tenancy_support_gmach import pair
from tests.parity_0120.adapter_api.test_media_label_notify import FRAME

pytestmark = pytest.mark.django_db
NF = (404, "not_found")
BU = (404, "binding_unknown")
LEASE = "x" * 40
NOW = lambda: int(time.time())  # noqa: E731
# (route name, path template over the object ids, body factory(ids), expected refusal)
PATH_CASES = [
    ("device-adapter-command-ack", "commands/{command}/ack", lambda i: {"lease_token": LEASE, "outcome": "succeeded"}, NF),
    ("device-adapter-job-ack", "jobs/{pjob}/ack", lambda i: {"lease_token": LEASE, "external_job_id": "ext-1"}, NF),
    ("device-adapter-job-progress", "jobs/{pjob}/progress", lambda i: {"progress_percent": 10}, NF),
    ("device-adapter-job-report", "jobs/{pjob}/report", lambda i: {"operation_id": str(uuid.uuid4()), "outcome": "completed",
                                                                  "actual_minutes": 1, "consumptions": []}, NF),
    ("device-adapter-session-stop", "sessions/{session}/stop", lambda i: {}, NF),
    ("device-adapter-kiosk-scan", "kiosk/sessions/{sid}/scan", lambda i: {"qr_payload": "x"}, NF),
    ("device-adapter-kiosk-evidence", "kiosk/sessions/{sid}/evidence", lambda i: {"evidence_type": "issue", "content_type": "image/jpeg"}, NF),
    ("device-adapter-kiosk-issue", "kiosk/sessions/{sid}/issue", lambda i: {"qr_payload": "x", "evidence_id": 1}, NF),
    ("device-adapter-kiosk-return", "kiosk/sessions/{sid}/return", lambda i: {"qr_payload": "x", "evidence_id": 1, "remark": "r"}, NF),
    ("device-adapter-media-signal", "media/{watch}/signal", lambda i: {"kind": "offer", "sdp": "v=0"}, NF),
    ("device-adapter-media-snapshot", "media/{watch}/snapshot", lambda i: dict(FRAME), NF),
    ("device-adapter-media-recording", "media/{watch}/recording", lambda i: {"content_type": "video/webm", "size_bytes": 123}, NF),
    ("device-adapter-artifact-complete", "artifacts/{artifact}/complete", lambda i: {}, NF),
]
NO_CONTROL = {"device-adapter-session-start", "device-adapter-kiosk-start", "device-adapter-offline-decisions"}
CRED = {"type": "nfc", "value": "NOPE"}
BODY_CASES = [  # the foreign binding id travels in the body
    ("device-adapter-access", "access/authorize", lambda b: {"binding_id": b, "credential": CRED}, NF),
    ("device-adapter-session-start", "sessions/start", lambda b: {"binding_id": b, "credential": CRED}, NF),
    ("device-adapter-kiosk-start", "kiosk/sessions", lambda b: {"binding_id": b, "credential": CRED}, NF),
    ("device-adapter-usage", "usage", lambda b: {"operation_id": str(uuid.uuid4()), "binding_id": b, "started_at": NOW() - 600,
        "ended_at": NOW() - 60, "active_minutes": 5, "idle_minutes": 1, "outcome": "completed"}, NF),
    ("device-adapter-artifact-request", "artifacts", lambda b: {"operation_id": str(uuid.uuid4()), "binding_id": b,
        "kind": "thumbnail", "content_type": "image/jpeg", "size_bytes": 123}, NF),
    ("device-adapter-events", "events", lambda b: {"events": [{"operation_id": str(uuid.uuid4()), "binding_id": b,
        "type": "adapter.note", "observed_at": NOW(), "data": {"message": "x"}}]}, BU),
    ("device-adapter-offline-decisions", "access/offline-decisions", lambda b: {"decisions": [{"operation_id": str(uuid.uuid4()),
        "binding_id": b, "allowed": True, "decided_at": NOW() - 30}]}, NF),
]


@pytest.fixture
def sides():
    return adapter_side("gm2x-sig-home"), adapter_side("gm2x-sig-foreign")


@pytest.mark.parametrize("case", PATH_CASES, ids=lambda c: c[0])
def test_a_foreign_credential_cannot_address_a_home_object_by_id(case, sides):
    home, foreign = sides
    name, path, body, expect = case
    response = lambda side, ids: side.sim.post(path.format(**ids), body(ids))  # noqa: E731
    refused_like_missing(response(foreign, home.ids), response(foreign, MISSING), expect)
    not_concealed(response(home, home.ids), expect)


@pytest.mark.parametrize("case", BODY_CASES, ids=lambda c: c[0])
def test_a_foreign_credential_naming_a_home_binding_gets_the_missing_binding_answer(case, sides):
    home, foreign = sides
    name, path, body, expect = case
    mine, gone = str(home.binding.pk), str(MISSING["binding"])
    f, g = foreign.sim.post(path, body(mine)), foreign.sim.post(path, body(gone))
    same = lambda r, b: (r.status_code, r.content.replace(b.encode(), b"<BINDING>"))  # noqa: E731
    assert same(f, mine) == same(g, gone), ("existence oracle", pair(f), pair(g), f.content[:200], g.content[:200])
    assert pair(f) == expect, (pair(f), f.content[:200])
    if name not in NO_CONTROL:  # the home control answers the same 404: this world's binding lacks the capability or feature
        not_concealed(home.sim.post(path, body(mine)), expect)


def test_a_foreign_status_report_for_a_home_binding_is_unknown_binding_and_writes_nothing(sides):
    from apps.devices.models import AdapterStatus
    home, foreign = sides
    item = lambda b: {"items": [{"binding_id": b, "observed_at": NOW(), "state": "running"}]}  # noqa: E731
    mine, gone = str(home.binding.pk), str(MISSING["binding"])
    status = "devices:device-adapter-status"
    f, g = call(None, status, body=item(mine), sim=foreign.sim), call(None, status, body=item(gone), sim=foreign.sim)
    assert (f.status_code, f.data["results"][0]["result"]) == (g.status_code, g.data["results"][0]["result"]) == (200, "unknown_binding")
    assert not AdapterStatus.objects.filter(binding=home.binding).exists()
    assert call(None, status, body=item(mine), sim=home.sim).data["results"][0]["result"] == "stored"


def test_a_foreign_credential_never_leases_a_home_command(sides):
    """Each tenant queued one command; a lease returns the caller's OWN and leaves the other tenant's queued."""
    home, foreign = sides
    mine, theirs = AdapterCommand.objects.get(pk=home.ids["command"]), AdapterCommand.objects.get(pk=foreign.ids["command"])
    lease = "devices:device-adapter-command-lease"
    leased = call(None, lease, sim=foreign.sim).data["command"]
    assert leased is not None and leased["command_id"] == str(theirs.pk) != str(mine.pk)
    mine.refresh_from_db()
    assert mine.status == AdapterCommand.Status.QUEUED and mine.lease_token_digest is None
    assert call(None, lease, sim=home.sim).data["command"]["command_id"] == str(mine.pk)


def test_a_foreign_credential_cannot_ack_a_home_config_version(sides):
    from django.urls import reverse

    from apps.devices.models import AdapterConfigVersion
    home, foreign = sides
    made = home.client.post(reverse("devices:admin-adapter-config-versions", args=[home.device.pk]),
                            {"config": {"label": "x"}}, format="json")
    assert made.status_code == 201, made.data
    version = AdapterConfigVersion.objects.get(device=home.device).version
    body = lambda v: {"version": v, "outcome": "applied"}  # noqa: E731
    ack = "devices:device-adapter-config-ack"
    refused_like_missing(call(None, ack, body=body(version), sim=foreign.sim), call(None, ack, body=body(999), sim=foreign.sim), NF)
    not_concealed(call(None, ack, body=body(version), sim=home.sim), NF)
    assert AdapterConfigVersion.objects.get(device=home.device).acked_at is not None


def test_a_foreign_hello_never_returns_a_home_binding(sides):
    home, foreign = sides
    declared = foreign.sim.hello(["status"]).data
    assert str(home.binding.pk) not in str(declared["bindings"])
    assert {b["id"] for b in declared["bindings"]} == {str(foreign.binding.pk)}
