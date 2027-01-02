"""D01: the four signed device writes that take no fields. The signature covers the body, so each body is signed here.

The adapter routes ignore a body on purpose (an adapter may send none, or an old one) but never text the database
cannot store. The printer route takes an empty object only.
"""
from django.urls import reverse
import pytest

from apps.audit.models import AuditLog
from apps.devices.models import AdapterCommand
from apps.devices.models_commands import DeviceCommand
from tests.devices.adapter_named_mfin import call
from tests.devices.printer_helpers import printer_case, signed_post
from tests.devices.test_artifact_reserved_signer_wp_prodfix1 import real_artifact
from tests.parity_0120.adapter_api.adapter_case import adapter_case
from tests.parity_0120.adapter_api.test_job_dispatch import dispatched

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_devices]
UNSTORABLE = ({"note": "a\x00b"}, {"note": "\ud800"}, {"a\x00": 1}, ["\x00"])
IGNORED = {"note": "ignored", "list": [1]}


def refused_unchanged(case, name, args, rows, audit):
    """Every unstorable body is a typed 400 before the work starts: the row and the audit log keep still."""
    before = list(rows.values())
    for body in UNSTORABLE:
        answer = call(case, name, args, body)
        assert (answer.status_code, answer.data["code"]) == (400, "invalid_payload"), (body, answer.data)
    assert list(rows.values()) == before and not AuditLog.objects.filter(action=audit).exists()


def test_the_adapter_command_lease_refuses_unstorable_text_and_ignores_the_rest():
    case = adapter_case("d01-lease")
    queued = case["client"].post(reverse("devices:admin-adapter-binding-command", args=[case["binding_id"]]),
                                 {"capability": "control", "command": "pause", "params": {}}, format="json")
    assert queued.status_code == 201, queued.data
    name, audit = "devices:device-adapter-command-lease", "devices.adapter_command_leased"
    refused_unchanged(case, name, (), AdapterCommand.objects.order_by("pk"), audit)
    leased = call(case, name, body=IGNORED)
    assert leased.status_code == 200 and leased.data["command"]["command"] == "pause"
    assert AuditLog.objects.filter(action=audit).count() == 1


def test_the_adapter_job_lease_refuses_unstorable_text_and_ignores_the_rest():
    case = dispatched("d01-job")
    name, audit = "devices:device-adapter-job-lease", "devices.command_leased"
    refused_unchanged(case, name, (), DeviceCommand.objects.order_by("pk"), audit)
    leased = call(case, name, body=IGNORED)
    assert leased.status_code == 200 and leased.data["job"], leased.data
    assert AuditLog.objects.filter(action=audit).count() == 1


def test_the_artifact_completion_refuses_unstorable_text_and_ignores_the_rest(settings, monkeypatch):
    case, _, _, row, *_ = real_artifact(settings, monkeypatch, ready=False)
    name, audit = "devices:device-adapter-artifact-complete", "devices.adapter_artifact_stored"
    refused_unchanged(case, name, [row.pk], type(row).objects.order_by("pk"), audit)
    done = call(case, name, [row.pk], IGNORED)
    assert (done.status_code, done.data["status"]) == (200, "ready"), done.data
    assert AuditLog.objects.filter(action=audit).count() == 1


def test_the_printer_command_lease_takes_an_empty_object_only():
    case = printer_case("d01-printer")
    target, rows = reverse("devices:device-command-lease"), DeviceCommand.objects.order_by("pk")
    before = list(rows.values())
    for body, field in (({"unknown": 1}, "unknown"), ([1], "non_field_errors")):
        answer = signed_post(case, target, body)
        assert answer.status_code == 400 and field in answer.data, (body, answer.status_code, answer.data)
    for body in UNSTORABLE:
        assert signed_post(case, target, body).status_code == 400, body
    assert list(rows.values()) == before and not AuditLog.objects.filter(action="devices.command_leased").exists()
    leased = signed_post(case, target, {})
    assert leased.status_code == 200 and leased.data["command"]["command_id"] == str(case["job"].command_id)
    assert AuditLog.objects.filter(action="devices.command_leased").count() == 1


SIGNED = {
    ("devices:device-adapter-command-lease", "POST"): test_the_adapter_command_lease_refuses_unstorable_text_and_ignores_the_rest,
    ("devices:device-adapter-job-lease", "POST"): test_the_adapter_job_lease_refuses_unstorable_text_and_ignores_the_rest,
    ("devices:device-adapter-artifact-complete", "POST"):
        test_the_artifact_completion_refuses_unstorable_text_and_ignores_the_rest,
    ("devices:device-command-lease", "POST"): test_the_printer_command_lease_takes_an_empty_object_only,
}
