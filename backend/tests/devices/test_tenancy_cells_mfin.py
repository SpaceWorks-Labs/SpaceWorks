"""MACH-FINISH (rule 1215): device routes whose tenancy cell needed a HOME object that makes the route succeed.

Each test builds a home tenant whose object really answers the route (a bound binding with the capability, a calibrated
pointer, a damaged return line, a started job, an open enrollment). A foreign caller addressing the home id is then compared
byte for byte with the same call on a missing id, and the HOME caller proves the route is not simply concealing everything.
"""
import time
import uuid

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from tests.devices.adapter_named_mfin import call
from tests.devices.helpers import create_device, device_space, staff_client
from tests.devices.sim_agent import integrated_case, started_request
from tests.flows.sweep_devices_support_gm2x import not_concealed, refused_like_missing
from tests.parity_0120.adapter_api.adapter_case import adapter_case
from tests.parity_0120.adapter_api.test_job_dispatch import CAPS, dispatched
from tests.parity_0120.adapter_api.test_kiosk_checkout import NFC, kiosk
from tests.parity_0120.adapter_media.test_history_diagnostics_cache_config import CACHE
from tests.shelf_pointer.pointer_case import pointer_case, save_pose

pytestmark = pytest.mark.django_db(transaction=True)
NF = (404, "not_found")
MISSING_UUID = "00000000-0000-4000-8000-00000000dead"
CRED = {"type": "nfc", "value": "NOPE"}
SESSION_CAPS = ("status", "access.authorize", "session.start", "session.stop")


def _named(foreign, home, name, body_for, home_id, control=True):
    """Foreign credential naming the home binding vs a missing binding; then the home credential on its own binding."""
    bad = call(None, name, body=body_for(home_id), sim=foreign["sim"])
    gone = call(None, name, body=body_for(MISSING_UUID), sim=foreign["sim"])
    same = lambda r, b: (r.status_code, r.content.replace(str(b).encode(), b"<BINDING>"))  # noqa: E731
    assert same(bad, home_id) == same(gone, MISSING_UUID), (bad.content[:200], gone.content[:200])
    assert (bad.status_code, bad.data["code"]) == NF, (bad.status_code, bad.data)
    if control:
        not_concealed(call(None, name, body=body_for(home_id), sim=home["sim"]), NF)


def test_session_start_naming_a_home_binding_is_the_missing_answer_and_the_home_adapter_gets_through():
    home, foreign = adapter_case("mfin-ss-h", caps=SESSION_CAPS), adapter_case("mfin-ss-f", caps=SESSION_CAPS)
    for case in (home, foreign):
        space = case["space"]
        space.enabled_features = sorted(set(space.enabled_features) | {"machines.sessions"})
        space.save(update_fields=["enabled_features"])
    _named(foreign, home, "devices:device-adapter-session-start",
           lambda b: {"binding_id": b, "credential": CRED}, home["binding_id"])


def test_kiosk_start_naming_a_home_binding_is_the_missing_answer_and_the_home_kiosk_opens():
    home, foreign = kiosk("mfin-ks-h"), kiosk("mfin-ks-f")
    name = "devices:device-adapter-kiosk-start"
    body = lambda b: {"binding_id": b, "credential": {"type": "nfc", "value": NFC}}  # noqa: E731
    bad = call(None, name, body=body(home["kiosk_binding"]), sim=foreign["sim"])
    gone = call(None, name, body=body(MISSING_UUID), sim=foreign["sim"])
    assert (bad.status_code, bad.content.replace(home["kiosk_binding"].encode(), b"<B>")) == (
        gone.status_code, gone.content.replace(MISSING_UUID.encode(), b"<B>"))
    assert (bad.status_code, bad.data["code"]) == NF, (bad.status_code, bad.data)
    opened = call(None, name, body=body(home["kiosk_binding"]), sim=home["sim"])
    assert (opened.status_code, opened.data["allowed"]) == (201, True), opened.data


def test_offline_decisions_naming_a_home_binding_is_the_missing_answer_and_the_home_adapter_stores_them():
    home, foreign = adapter_case("mfin-od-h", caps=CACHE), adapter_case("mfin-od-f", caps=CACHE)
    body = lambda b: {"decisions": [{"operation_id": str(uuid.uuid4()), "binding_id": b, "allowed": True,  # noqa: E731
                                     "decided_at": int(time.time()) - 30, "digest": "0" * 64}]}
    _named(foreign, home, "devices:device-adapter-offline-decisions", body, home["binding_id"], control=False)
    stored = call(None, "devices:device-adapter-offline-decisions", body=body(home["binding_id"]), sim=home["sim"])
    assert stored.status_code == 200, (stored.status_code, stored.data)


def test_job_lease_never_hands_a_foreign_adapter_the_home_job():
    home = dispatched("mfin-jl-h")
    foreign = adapter_case("mfin-jl-f", caps=CAPS)
    empty = call(foreign, "devices:device-adapter-job-lease")
    assert (empty.status_code, empty.data["job"]) == (200, None)
    leased = call(home, "devices:device-adapter-job-lease")
    assert leased.status_code == 200 and leased.data["job"]["job_id"] == home["job_id"]


def test_shelf_show_on_a_foreign_space_is_the_missing_answer_and_a_calibrated_home_pointer_shows():
    home, foreign = pointer_case("mfin-sh-h"), pointer_case("mfin-sh-f")
    resistors = home["products"]["Resistors"]
    save_pose(home, "Shelf A")
    body = {"target_type": "item", "target_id": str(resistors.pk), "mode": "point"}
    bad = home["client"].post(reverse("devices:admin-shelf-show", args=[foreign["space"].pk]), body, format="json")
    gone = home["client"].post(reverse("devices:admin-shelf-show", args=[2_147_000_000]), body, format="json")
    assert (bad.status_code, bad.content) == (gone.status_code, gone.content), (bad.content, gone.content)
    assert (bad.status_code, bad.data["code"]) == NF
    shown = home["client"].post(reverse("devices:admin-shelf-show", args=[home["space"].pk]), body, format="json")
    assert (shown.status_code, shown.data), shown.data
    assert shown.status_code == 201 and shown.data == {"sent": 1}


def test_a_foreign_agent_reporting_a_home_job_gets_the_missing_answer_and_the_home_agent_attaches_the_run():
    from apps.audit.models import AuditLog

    home, foreign = integrated_case("mfin-ir-h"), integrated_case("mfin-ir-f")
    row = started_request(home)
    path = lambda pk: reverse("devices:device-integration-job-report", args=[pk])  # noqa: E731
    body = {"event": "started", "external_job_id": "run-1"}
    audits = AuditLog.objects.count()
    bad, gone = foreign["agent"].post(path(row.pk), body), foreign["agent"].post(path(row.pk + 90_000), body)
    assert (bad.status_code, bad.content) == (gone.status_code, gone.content), (bad.content, gone.content)
    # 4b226822e services_integration_reports.py:114-117 uses this reply for an unknown request.
    assert (bad.status_code, str(bad.data["code"])) == (409, "job_unknown"), (bad.status_code, bad.data)
    # The agent's own space keeps one refusal record each; nothing is recorded in the home space.
    refusals = list(AuditLog.objects.order_by("pk")[audits:])
    assert [(entry.action, entry.makerspace_id) for entry in refusals] == [
        ("machine_service.agent_report_refused", foreign["space"].pk)] * 2
    assert [entry.meta["code"] for entry in refusals] == ["job_unknown"] * 2
    attached = home["agent"].post(path(row.pk), body)
    assert (attached.status_code, attached.data["state"]) == (200, "awaiting"), attached.data
    early = home["agent"].post(path(row.pk), {"event": "completed", "external_job_id": "other-run", "actual_minutes": 3,
                                              "consumptions": [], "operation_id": str(uuid.uuid4())})
    assert early.status_code == 409, (early.status_code, early.data)


def test_enrollment_challenge_and_complete_answer_a_wrong_secret_like_an_unknown_enrollment():
    space = device_space("mfin-enr")
    _manager, client = staff_client(space, "mfin-enr-mgr")
    created = create_device(client, space)
    enrollment = created["enrollment"]
    from apps.ed25519 import encode_key, generate_keypair, sign_bytes
    private, raw = generate_keypair()
    key = encode_key(raw)
    anon = APIClient()
    challenge = lambda pk, token: anon.post(reverse("devices:device-enrollment-challenge", args=[pk]),  # noqa: E731
                                            {"token": token, "public_key": key}, format="json")
    wrong, unknown = challenge(enrollment["enrollment_id"], "nope"), challenge(MISSING_UUID, "nope")
    assert (wrong.status_code, wrong.content) == (unknown.status_code, unknown.content), (wrong.content, unknown.content)
    assert wrong.status_code == 403, wrong.data
    home = challenge(enrollment["enrollment_id"], enrollment["token"])
    assert home.status_code == 200 and home.data["challenge"], home.data
    complete = lambda pk: anon.post(reverse("devices:device-enrollment-complete", args=[pk]),  # noqa: E731
                                    {"token": "nope", "public_key": key, "challenge": home.data["challenge"],
                                     "signature": encode_key(sign_bytes(b"not the enrollment message", private))}, format="json")
    refused, missing = complete(enrollment["enrollment_id"]), complete(MISSING_UUID)
    assert (refused.status_code, refused.content) == (missing.status_code, missing.content), (refused.content, missing.content)
    assert refused.status_code == 403, refused.data
